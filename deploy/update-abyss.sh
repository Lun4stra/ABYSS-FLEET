#!/usr/bin/env bash
# Update an existing systemd installation. Run as the ubuntu user.
set -Eeuo pipefail
cd /home/ubuntu
unit=abyss-fleet.service
binary=/home/ubuntu/abyss-server
asset=ABYSS-FLEET-Server-Linux-x64.tar.gz
health=${ABYSS_HEALTH_URL:-http://127.0.0.1:8787/api/health}
[[ $(uname -m) == x86_64 && -x "$binary" ]] || { echo "Ожидается сервер x86_64 в $binary" >&2; exit 1; }
exec 9>.abyss-update.lock
flock -n 9 || { echo "Обновление уже выполняется" >&2; exit 1; }
exec_start=$(systemctl show "$unit" -p ExecStart --value)
[[ "$exec_start" == *"path=$binary ;"* ]] || { echo "Проверьте ExecStart службы $unit: $exec_start" >&2; exit 1; }
tmp=$(mktemp -d "$PWD/.abyss-update.XXXXXXXX")
swapped=0
cleanup() {
    rc=$?
    trap - EXIT INT TERM
    if ((swapped)); then
        echo 'Восстанавливаю предыдущий сервер' >&2
        sudo mv -fT "$tmp/previous" "$binary" && sudo systemctl restart "$unit" || rc=1
    fi
    rm -rf -- "$tmp"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
base=https://github.com/Lun4stra/ABYSS-FLEET/releases
# Resolve latest once so both downloads refer to the same immutable tag.
url=$(curl -fsSL --retry 3 -o /dev/null -w '%{url_effective}' "$base/latest")
tag=${url##*/}
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
cd "$tmp"
for file in "$asset" "$asset.sha256"; do
    curl -fLsS --retry 3 -o "$file" "$base/download/$tag/$file"
done
digest=$(awk 'NR==1 {print $1}' "$asset.sha256")
[[ "$digest" =~ ^[[:xdigit:]]{64}$ ]]
printf '%s  %s\n' "$digest" "$asset" | sha256sum --check --status
tar -xOzf "$asset" abyss-server > new
chmod 755 new
if cmp -s new "$binary"; then echo "$tag уже установлен"; exit 0; fi
sudo -v
cp --preserve=mode,timestamps "$binary" previous
# Both paths are on the server filesystem. Replace the executable atomically.
swapped=1
sudo mv -fT "$tmp/new" "$binary"
sudo systemctl restart "$unit"
for attempt in {1..20}; do
    if systemctl is-active --quiet "$unit" && curl -fsS --max-time 2 "$health" >/dev/null; then
        swapped=0
        echo "Сервер обновлён до $tag"
        exit 0
    fi
    sleep 1
done
echo 'Сервер не прошёл проверку /api/health' >&2
exit 1

