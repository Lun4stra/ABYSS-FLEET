#!/usr/bin/env python3
"""ABYSS FLEET v0.7.1 release fix. Applied to the unpacked v0.7.0 source."""
from pathlib import Path
import sys
root = Path(sys.argv[1]).resolve()

def swap(filename, old, new):
    path = root / filename
    data = path.read_text(encoding="utf-8")
    if old not in data:
        if new in data:
            return
        raise RuntimeError(f"Cannot patch {filename}: expected original content not found")
    if data.count(old) != 1:
        raise RuntimeError(f"Ambiguous patch for {filename}: {data.count(old)} occurrences")
    path.write_text(data.replace(old, new, 1), encoding="utf-8")

swap("web/app.js",
    "const compatibleServerVersion = version => { const match = /^0\\.6\\.(\\d+)$/.exec(version || ''); return !!match && Number(match[1]) >= 3; };".replace("\\\\","\\"),
    "const compatibleServerVersion = version => /^0\\.7\\.\\d+$/.test(String(version || '')); // 0.7.x maintenance versions".replace("\\\\","\\"))

swap("web/app.js",
    "throw Error('Версия сервера ' + (health.version || 'неизвестна') + ' несовместима. Обновите сервер до 0.7.0.');",
    "throw Error('Версия сервера ' + (health.version || 'неизвестна') + ' несовместима. Нужен сервер серии 0.7.x.');")

swap("web/app.js",
    "const mismatch = Error('Обновите сервер до 0.7.0. Сохранённый сеанс использовал несовместимую версию ' + (health.version || 'сервера') + '.');",
    "const mismatch = Error('Требуется сервер серии 0.7.x. Сохранённый сеанс использовал несовместимую версию ' + (health.version || 'сервера') + '.');")

swap("web/app.js",
    """        $('#menu-profile').onclick = () => showProfile();
        $('#menu-rating').onclick = showRating;
        $('#menu-guide').onclick = showGuide;
        $('#menu-settings').onclick = showSettings;""",
    """        $('#menu-profile')?.addEventListener('click', showProfile);
        $('#menu-rating')?.addEventListener('click', showRating);
        $('#menu-guide')?.addEventListener('click', showGuide);
        $('#menu-settings')?.addEventListener('click', showSettings);""")

swap("web/app.js",
    "    function toast(message, error = false, duration = 3600) { const el = document.createElement('div'); el.className = 'toast' + (error ? ' error' : ''); el.textContent = message; $('#toast-region').append(el); setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 250); }, duration); }",
    "    function toast(message, error = false, duration = 3600) { const region = $('#toast-region'); if (!region) return; for (const old of region.querySelectorAll('.toast:not(.out)')) if (old.textContent === String(message)) return; const el = document.createElement('div'); el.className = 'toast' + (error ? ' error' : ''); el.textContent = message; region.append(el); setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 250); }, duration); }")

swap("web/app.js",
    "ctx.translate(w * .29, h * .57 + Math.sin(now * .00135) * 4); ctx.rotate(-.53 + Math.sin(now * .0009) * .009); const scale = Math.min(w / 1250, h / 670) * 4.3; ctx.scale(scale, scale); ctx.globalAlpha = .58; renderer.drawShip(ctx, { x: -64, y: -16 }, { cells: [0, 1, 2, 3] }, false, [], 0); ctx.globalAlpha = .28; renderer.drawShip(ctx, { x: -90, y: 65 }, { cells: [0, 1, 2] }, false, [], 0); renderer.drawShip(ctx, { x: 20, y: -85 }, { cells: [0, 1] }, false, [], 0);",
    "ctx.translate(w * .29, h * .57); ctx.rotate(-.53); const scale = Math.min(w / 1250, h / 670) * 4.3; ctx.scale(scale, scale); const seconds = now / 1000; renderer.reduced = reducedMotionPreference(); ctx.globalAlpha = .58; renderer.drawShip(ctx, { id: 'menu-flagship', x: -64, y: -16 }, { cells: [0, 1, 2, 3] }, false, [], seconds); ctx.globalAlpha = .28; renderer.drawShip(ctx, { id: 'menu-escort', x: -90, y: 65 }, { cells: [0, 1, 2] }, false, [], seconds); renderer.drawShip(ctx, { id: 'menu-scout', x: 20, y: -85 }, { cells: [0, 1] }, false, [], seconds);")

motion = """
        // Independent, damped buoyancy springs for each ship; board cells never move.
        shipWavePose(b, ship, time, sunk) {
            if (this.reduced || sunk || !Number.isFinite(time)) return { heave: 0, sway: 0, roll: 0 };
            if (!this.shipMotionStates) this.shipMotionStates = new Map();
            const key = String(b.id ?? 'menu') + ':' + ship.cells.join(',');
            let motion = this.shipMotionStates.get(key);
            if (!motion) {
                let seed = 2166136261;
                for (let i = 0; i < key.length; i++) seed = Math.imul(seed ^ key.charCodeAt(i), 16777619) >>> 0;
                const phase = hash(seed * .00013 + 19) * TAU;
                const mass = Math.max(1, ship.cells.length);
                motion = {
                    last: time, phase,
                    speed: .68 + hash(seed * .00023 + 31) * .53,
                    stiffness: 11 / (1 + mass * .21),
                    damping: 3.2 + mass * .34,
                    amplitude: .72 + (4 - mass) * .09,
                    heave: 0, sway: 0, roll: 0, heaveV: 0, swayV: 0, rollV: 0
                };
                this.shipMotionStates.set(key, motion);
            }
            const dt = Math.min(.09, Math.max(0, time - motion.last));
            motion.last = time;
            const wave = (t) => {
                const a = t * motion.speed + motion.phase;
                return {
                    heave: (Math.sin(a) + .29 * Math.sin(a * 1.53 + motion.phase * .7)) * motion.amplitude,
                    sway: Math.sin(a * .69 + motion.phase * 1.9) * .40,
                    roll: (Math.sin(a * .85 + .8) + .23 * Math.sin(a * 1.35 + motion.phase)) * (.0065 + (4 - ship.cells.length) * .0013)
                };
            };
            if (!motion.initialized) {
                const target = wave(time);
                Object.assign(motion, target);
                motion.initialized = true;
            } else if (dt) {
                const n = Math.ceil(dt / .025), step = dt / n;
                for (let j = 0; j < n; j++) {
                    const target = wave(time - dt + step * (j + 1));
                    for (const k of ['heave', 'sway', 'roll']) {
                        const velocity = k + 'V';
                        motion[velocity] += ((target[k] - motion[k]) * motion.stiffness - motion[velocity] * motion.damping) * step;
                        motion[k] += motion[velocity] * step;
                    }
                }
            }
            return motion;
        }
"""
swap("web/scene.js", "        drawShip(c, b, ship, sunk, cells, time) {",
     motion + "        drawShip(c, b, ship, sunk, cells, time) {")
swap("web/scene.js",
     "            const bob=this.reduced?0:Math.sin(time*1.14+hash(ship.cells[0])*6.28)*.85;c.translate(cx,cy+bob);",
     "            const motion = this.shipWavePose(b, ship, time, sunk);\n            c.translate(cx + motion.sway, cy + motion.heave);\n            c.rotate(motion.roll);")
for rel in [
    "Cargo.toml", "crates/core/Cargo.toml", "crates/server/Cargo.toml",
    "Cargo.lock", "desktop/Cargo.toml", "desktop/Cargo.lock",
    "desktop/tauri.conf.json", "web/config.json", "launcher/Cargo.toml",
    "launcher/tauri.conf.json", "launcher-ui/app.js", "desktop/package.json",
    "desktop/package-lock.json"
]:
    path = root / rel
    data = path.read_text(encoding="utf-8")
    path.write_text(data.replace("0.7.0", "0.7.1"), encoding="utf-8")
path = root / "web/app.js"
data = path.read_text(encoding="utf-8")
if 'class="build-number">0.7.0</span>' not in data: raise RuntimeError('Missing build label')
path.write_text(data.replace('class="build-number">0.7.0</span>', 'class="build-number">0.7.1</span>'), encoding="utf-8")
print("Applied ABYSS FLEET v0.7.1 hotfix")
