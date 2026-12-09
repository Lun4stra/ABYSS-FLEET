#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export BIND_ADDR="${BIND_ADDR:-127.0.0.1:8787}"
export PUBLIC_URL="${PUBLIC_URL:-http://127.0.0.1:8787}"
printf '%s\n' "Open $PUBLIC_URL after the server starts."
exec cargo run --locked -p abyss-server --release
