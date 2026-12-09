#!/usr/bin/env python3
"""Real three-profile integration scenario and desktop capture for ABYSS FLEET 0.5.0.

Every game mutation uses the public Rust HTTP API or real UI controls. Fleet
fixtures are ordinary deployments. The page instrumentation only reads state,
captures the actual AudioContext, and adds a time code in discarded calibration
intervals. It never sets a game outcome, a rating, or a scene animation clock.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import threading
import time
import urllib.request

from playwright.sync_api import sync_playwright
import playwright as playwright_package

import demo_support as ds

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION = "0.5.0"
BASE = "http://127.0.0.1:8895"
NAMES = ["МЕРИДИАН", "ПОЛЮС", "АТОЛЛ"]


class IsolatedServer:
    def __init__(self, out: pathlib.Path, preview: bool):
        self.out, self.preview = out, preview

    def __enter__(self):
        binary = pathlib.Path(os.environ.get("ABYSS_SERVER_BINARY", str(
            ROOT / ("target/debug/abyss-server" if self.preview else "target/release/abyss-server"))))
        self.binary_sha256 = hashlib.sha256(binary.read_bytes()).hexdigest()
        self.rating_path = self.out / "ratings.json"
        if self.rating_path.exists():
            self.rating_path.unlink()
        env = os.environ.copy()
        env.update(BIND_ADDR="127.0.0.1:8895", PUBLIC_URL=BASE,
                   SERVER_NAME="ABYSS / 0.5.0 INTEGRATION", TURN_SECONDS="600",
                   BOT_DELAY_MS="1200", RATING_FILE=str(self.rating_path))
        self.log = (self.out / "server.log").open("w")
        self.process = subprocess.Popen([str(binary)], env=env, stdout=self.log, stderr=self.log)
        for _ in range(120):
            try:
                self.health = ds.request("GET", "/api/health")
                if self.health["version"] != VERSION:
                    raise AssertionError(f"Unexpected server version: {self.health['version']}")
                return self
            except OSError:
                if self.process.poll() is not None:
                    raise RuntimeError(f"Rust host exited; see {self.out / 'server.log'}")
                time.sleep(.1)
        raise RuntimeError("Rust host did not become ready")

    def __exit__(self, *_):
        self.process.terminate()
        try:
            self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.log.close()


CALIBRATION_JS = r"""() => {
  document.querySelector('#capture-clock')?.remove();
  const c=document.createElement('canvas');c.id='capture-clock';c.width=528;c.height=64;
  c.style.cssText='position:fixed;left:8px;top:8px;width:528px;height:64px;z-index:2147483647;pointer-events:none';
  document.body.append(c);const x=c.getContext('2d');
  const draw=()=>{if(!c.isConnected)return;const ms=Math.round(performance.now());
    x.fillStyle='#ff00ff';x.fillRect(0,0,528,64);x.fillStyle='#000';x.fillRect(4,4,520,56);
    for(let i=0;i<24;i++){x.fillStyle=ms&(1<<i)?'#fff':'#000';x.fillRect(16+i*20,16,16,32);}
    requestAnimationFrame(draw);
  };draw();return performance.now()/1000;
}"""

FINAL_TRACE_JS = r"""() => {
  window.__v05FinalTrace=[];
  window.__v05FinalTimer=setInterval(()=>{
    if(!window.abyss||abyss.state?.phase!=='finished')return;
    const scene=abyss.scene,review=abyss.finalReview;
    window.__v05FinalTrace.push({at:performance.now(),view:abyss.view,review,
      pending:scene?.pendingDuration??0,reveal:scene?.reveal||null,
      visible:document.visibilityState==='visible'&&!document.querySelector('.modal-backdrop'),
      hulls:scene?.boards.map(b=>({id:b.id,own:b.own,hulls:b.visibleHulls}))||null});
  },40);
}"""


def write_ui_review_proof(report, out):
    trace=report['metrics']['final_review_trace']
    visible=[sample for sample in trace if sample['review']['stage']=='revealing']
    duration=next(check['evidence'] for check in report['assertions']
                  if check['name']=='Results appear only after ten uninterrupted visible review seconds')
    proof={'version':VERSION,'recording':False,'video_created':False,'audio_export_created':False,
        'server_binary_sha256':report['metrics']['binary_sha256'],
        'embedded_asset_count':len(report['metrics'].get('embedded_assets_sha256',{})),
        'required_visible_seconds':10,'observed_review_seconds':duration,
        'visible_trace_samples':len(visible),'all_trace_samples_visible':all(sample['visible'] for sample in visible),
        'all_players_ten_hulls':all(len(player['hulls'])==10 for sample in visible for player in sample['hulls']),
        'intact_foreign_hulls_revealed':any(any(not hull['sunk'] for hull in player['hulls'])
            for sample in visible for player in sample['hulls'] if not player['own']),
        'no_reveal_while_final_effects_pending':all(not sample['reveal']['enabled']
            for sample in trace if sample['review']['stage']=='waiting' and sample['reveal']),
        'statistics_cannot_skip':[check for check in report['assertions'] if 'statistics button' in check['name']],
        'source_evidence':'report.json / metrics.final_review_trace and related assertions'}
    (out/'final-review-proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))


def run(*, record=False, preview=False):
    label = "recording-v05" if record else "ui-v05"
    out = ROOT / "artifacts" / (label + ("-preview" if preview else ""))
    out.mkdir(parents=True, exist_ok=True)
    ds.BASE, ds.OUT, ds.PREVIEW, ds.VERSION = BASE, out, preview, VERSION
    if record:
        # Use the installed VP8-capable ffmpeg in an isolated tool cache. This
        # avoids a network download and does not change any system-wide file.
        registry=json.loads((pathlib.Path(playwright_package.__file__).parent/'driver/package/browsers.json').read_text())
        revision=next(item['revision'] for item in registry['browsers'] if item['name']=='ffmpeg')
        tool_cache=ROOT.parent/'playwright-capture-tools'
        encoder=tool_cache/('ffmpeg-'+revision)/'ffmpeg-linux'
        encoder.parent.mkdir(parents=True,exist_ok=True)
        if not encoder.exists():
            encoder.symlink_to(shutil.which('ffmpeg'))
        os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(tool_cache)
    assertions, errors, scenes, segments = [], [], [], []
    metrics = {"effect_samples": [], "actual_audio_segments": [], "calibration_intervals": []}
    telemetry_stop = threading.Event()
    telemetry_worker = None
    report = {"version": VERSION, "preview_only": preview, "recording": record,
              "assertions": assertions, "errors": errors, "scenes": scenes,
              "segments": segments, "metrics": metrics}

    def check(value, message, evidence=None):
        entry = {"ok": bool(value), "name": message}
        if evidence is not None:
            entry["evidence"] = evidence
        assertions.append(entry)
        print(("PASS " if value else "FAIL ") + message, flush=True)
        if not value:
            raise AssertionError(message)

    with IsolatedServer(out, preview) as server, sync_playwright() as playwright:
        check(server.health["version"] == VERSION, "The real Rust host reports version 0.5.0")
        check(server.health.get("rating_available"), "The isolated server has durable rating storage")
        metrics["binary_sha256"] = server.binary_sha256
        metrics["health"] = server.health
        if not preview:
            hashes = {}
            for path in ds.static_assets():
                relative = path.relative_to(ROOT / "web").as_posix()
                url = BASE + ("/" if relative == "index.html" else "/" + relative)
                with urllib.request.urlopen(url, timeout=15) as response:
                    content = response.read()
                check(content == path.read_bytes(), "Embedded static asset matches frozen source: " + relative)
                hashes[relative] = hashlib.sha256(content).hexdigest()
            metrics["embedded_assets_sha256"] = hashes
        browser = playwright.chromium.launch(**ds.browser_options())
        options = {"viewport": {"width": 1600, "height": 1000}, "device_scale_factor": 1,
                   "locale": "ru-RU", "reduced_motion": "no-preference"}
        if record:
            options.update(record_video_dir=str(out / "raw"),
                           record_video_size={"width": 1600, "height": 1000})
        context = browser.new_context(**options)
        ds.route_preview_assets(context)
        if record:
            context.add_init_script(path=str(ROOT / "scripts/capture_audio.js"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        started = time.monotonic()
        page_clock_offset = 0.0
        raw_video = page.video if record else None
        rating_backup = out / 'ratings-before-write-failure.json'
        rating_failure_active = False

        def stop_telemetry():
            telemetry_stop.set()
            if telemetry_worker is not None:
                telemetry_worker.join(timeout=3)

        def restore_rating_store():
            nonlocal rating_failure_active
            if not rating_failure_active:
                return
            server.rating_path.rmdir()
            rating_backup.replace(server.rating_path)
            rating_failure_active = False

        def clock():
            return time.monotonic() - started

        def pause(ms):
            page.wait_for_timeout(ms if record else min(ms, 250))

        def mark(name, caption):
            entry = {"name": name, "t": round(clock(), 4), "caption": caption}
            scenes.append(entry)
            return entry

        def begin(name, caption):
            segment = {"name": name, "start": round(clock(), 4)}
            segments.append(segment)
            mark(name, caption)
            return segment

        def end(segment):
            segment["end"] = round(clock(), 4)

        def calibrate(label):
            if not record:
                return
            mark_time = page.evaluate(CALIBRATION_JS)
            interval = {"label": label, "start": clock(), "page_start": mark_time,
                        "page_clock_offset": page_clock_offset}
            page.wait_for_timeout(2400)
            page.evaluate("document.querySelector('#capture-clock')?.remove()")
            interval["end"] = clock()
            metrics["calibration_intervals"].append(interval)
            page.wait_for_timeout(200)

        def flush_audio(label):
            if not record:
                return
            captures = page.evaluate("window.__finishActualAudioCapture()")
            check(len(captures) == 1 and captures[0]["bytes"] > 1000,
                  "Captured the real game AudioContext for " + label)
            audio = captures[0]
            data = base64.b64decode(audio.pop("base64"))
            if record:
                path = out / ("actual-game-audio-" + label + ".webm")
                path.write_bytes(data)
                audio["path"] = str(path)
            audio["raw_video_start_seconds"] = page_clock_offset + audio.pop("startedAt")
            metrics["actual_audio_segments"].append(audio)

        def sync(host):
            revision = ds.getstate(host)["revision"]
            page.wait_for_function("rev=>abyss.state?.revision>=rev", arg=revision)
            return ds.getstate(host)

        def observe(label, minimum=150):
            samples = []
            since = time.monotonic()
            while True:
                current = page.evaluate("({t:performance.now()/1000,scene:abyss.scene,view:abyss.view,actionLabel:document.querySelector('#visual-action-label')?.textContent})")
                current["t"] += page_clock_offset
                samples.append(current)
                if current["scene"] is None or (not current["scene"]["pendingDuration"] and (time.monotonic()-since)*1000 >= minimum):
                    break
                if time.monotonic() - since > 25:
                    raise AssertionError("Effects did not finish: " + label)
                page.wait_for_timeout(75)
            metrics["effect_samples"].extend({"label": label, **sample} for sample in samples)
            return samples

        def shot(host, target, cell, weapon="cannon"):
            before = ds.getstate(host)["revision"]
            if page.evaluate("abyss.weapon") != weapon:
                page.locator('[data-weapon="' + weapon + '"]').click()
            ds.mouse_cell(page, target, cell)
            page.wait_for_function("rev=>abyss.state?.revision>rev", arg=before)
            return ds.getstate(host)

        def deployed_cell(index):
            box = page.locator('[data-testid="deployment-board"]').bounding_box()
            return {"x": box["x"]+(index % 10+.5)*box["width"]/10,
                    "y": box["y"]+(index // 10+.5)*box["height"]/10}

        def move_cell(index, steps=14):
            point = deployed_cell(index)
            page.mouse.move(point["x"], point["y"], steps=steps)

        try:
            page.goto(BASE, wait_until="domcontentloaded")
            page.wait_for_selector('#menu-settings')
            before = time.monotonic()
            performance_seconds = page.evaluate('performance.now()/1000')
            page_clock_offset = (before + time.monotonic()) / 2 - started - performance_seconds
            metrics["initial_page_clock_offset"] = page_clock_offset
            calibrate("opening")
            segment = begin("game-menus", "ABYSS FLEET 0.5.0 / Три командира. Реальный сетевой матч без ботов.")
            check('51.195.41.181' not in page.locator('body').inner_text(),
                  "The official server address is hidden in the game menu")
            page.screenshot(path=str(out / "01-menu.png"))
            pause(1500)
            page.locator('#menu-settings').click()
            ds.wait_audio_loaded(page)
            check(page.evaluate('abyss.audio.settings.ambience===0.05'), "Ocean ambience remains at five percent")
            pause(1900)
            page.locator('.modal-close').click()
            page.locator('[data-network-mode="local"]').click()
            page.locator('[data-testid="server-address"]').fill('127.0.0.1:8895')
            page.locator('[data-testid="connect-nickname"]').fill(NAMES[0])
            page.locator('[data-testid="connect-server"]').click()
            page.wait_for_selector('#new-operation')
            check(page.evaluate('abyss.rating.available&&abyss.rating.profile.rating===1000'),
                  "Connecting creates and stores a genuine initial server rating profile")
            page.locator('#new-operation').click()
            page.locator('[data-testid="room-name"]').fill('Операция «Меридиан»')
            page.locator('[data-testid="bot-count"]').fill('0')
            page.locator('[data-testid="create-room"]').click()
            page.wait_for_function('abyss.state?.phase==="lobby"')
            host = json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'))
            actors = [host]
            credentials = []
            for nickname in NAMES[1:]:
                identity = ds.request('POST', '/api/profiles', {'nickname': nickname})
                credentials.append(identity)
                actors.append(ds.request('POST', f'/api/rooms/{host["room_id"]}/join',
                    {'nickname': nickname, 'profile_id': identity['profile_id'],
                     'profile_token': identity['profile_token']}))
            for number, actor in enumerate(actors):
                ds.endpoint(actor, 'fleet', {'ships': ds.fleet(number), 'mines': [], 'aa': []})
                if actor is not host:
                    ds.endpoint(actor, 'ready', {'ready': True})
            metrics['peer_latency_samples'] = []

            def measure_peer_latency():
                while not telemetry_stop.is_set():
                    for actor in actors[1:]:
                        if telemetry_stop.is_set():
                            break
                        measured_at = time.perf_counter()
                        try:
                            ds.getstate(actor)
                            elapsed = (time.perf_counter()-measured_at)*1000
                            accepted = ds.endpoint(actor,'latency',{'rtt_ms':elapsed})
                            metrics['peer_latency_samples'].append({'player_id':actor['player_id'],
                                'measured_rtt_ms':round(elapsed,3),'accepted_ping_ms':accepted['ping_ms']})
                        except (OSError,ds.ApiError) as error:
                            metrics['peer_latency_samples'].append({'player_id':actor['player_id'],'error':type(error).__name__})
                    telemetry_stop.wait(5.2)

            telemetry_worker = threading.Thread(target=measure_peer_latency,daemon=True)
            telemetry_worker.start()
            sync(host)
            page.wait_for_function('abyss.deployment?.ships[0]?.[0]===0')
            end(segment)

            segment = begin("drag-placement", "Зажмите корабль. Перетащите. R плавно поворачивает его; обводка показывает место.")
            pause(1700)
            page.evaluate("window.__deploymentBoard=document.querySelector('[data-testid=deployment-board]')")
            move_cell(0)
            page.mouse.down()
            move_cell(60)
            page.wait_for_function('abyss.deployment?.dragging')
            check(page.evaluate("window.__deploymentBoard===document.querySelector('[data-testid=deployment-board]')"),
                  "Dragging directly starts editing without replacing the deployment board")
            check(page.locator('#save-fleet').is_enabled() is False,
                  "Saving is disabled while a ship is held")
            pause(900)
            page.keyboard.press('r')
            page.wait_for_timeout(75)
            rotation = page.evaluate('abyss.deployment.animation')
            check(rotation and 0 < rotation['progress'] < 1 and rotation['from'] != rotation['to'],
                  "R produces an actual intermediate ship rotation frame", rotation)
            page.screenshot(path=str(out / '02-rotation.png'))
            page.wait_for_timeout(260)
            preview_state = page.evaluate('abyss.deployment.preview')
            check(preview_state['valid'] and preview_state['cells'] == [60,70,80,90],
                  "The rotated footprint matches the exact valid final grid cells")
            pause(1100)
            page.mouse.up()
            page.wait_for_timeout(320)
            edited = page.evaluate('abyss.deployment.ships')
            check(edited[0] == [60,70,80,90], "Valid dragging commits the rotated ship locally")
            pause(1000)

            mark('invalid-placement', 'Красная обводка объясняет ошибку. Некорректный сброс возвращает корабль на место.')
            move_cell(6)
            page.mouse.down()
            move_cell(20)
            page.wait_for_timeout(150)
            rejected = page.evaluate('abyss.deployment.preview')
            check(not rejected['valid'] and rejected['code'] == 'overlap' and rejected['reason'],
                  "Overlapping placement has a red invalid preview and a specific reason", rejected)
            check(rejected['reason'] in page.locator('#placement-status').inner_text(),
                  "The placement error is visible beside the real board")
            page.screenshot(path=str(out / '03-invalid-placement.png'))
            pause(1800)
            page.mouse.up()
            page.wait_for_timeout(350)
            check(page.evaluate('abyss.deployment.ships') == edited,
                  "An invalid drop restores every ship to the previous placement")
            pause(850)
            move_cell(60)
            page.mouse.down()
            move_cell(99)
            page.wait_for_timeout(120)
            outside = page.evaluate('abyss.deployment.preview')
            check(not outside['valid'] and outside['code'] == 'outside',
                  "The preview rejects a ship extending beyond the ten-by-ten field")
            pause(950)
            page.keyboard.press('Escape')
            page.mouse.up()
            page.wait_for_timeout(300)
            check(page.evaluate('abyss.deployment.ships') == edited and not page.evaluate('abyss.deployment.dragging'),
                  "Escape cancels a held ship and restores its exact cells")
            pause(700)
            page.locator('#save-fleet').click()
            page.wait_for_function('abyss.state.players.find(p=>p.id===abyss.state.you).board.ships[0].cells[0]===60')
            check([ship['cells'] for ship in ds.player(ds.getstate(host),host['player_id'])['board']['ships']] == edited,
                  "Save sends the actual changed fleet to the authoritative Rust server")
            page.screenshot(path=str(out / '04-deployment-saved.png'))
            pause(1600)
            end(segment)

            segment = begin('current-turn', 'Голубая рамка и крупная плашка показывают ход. Золотая рамка отмечает выбранную цель.')
            page.locator('#ready-button').click()
            page.wait_for_function('abyss.state.players.every(p=>p.ready)')
            check(page.evaluate('abyss.deployment.enabled===false'), "Ready players cannot drag their fleet")
            pause(1000)
            page.locator('#start-battle').click()
            page.wait_for_function('abyss.state?.phase==="battle"&&abyss.scene?.boards.length===3')
            page.wait_for_timeout(550)
            initial = page.evaluate('abyss.scene')
            check(len([b for b in initial['boards'] if b['currentTurn'] and b['turnBorder']=='#7ed6dc']) == 1,
                  "Exactly the active player receives the cyan turn frame")
            check(NAMES[0] in page.locator('#turn-name').inner_text(), "The large turn banner names the active player")
            check(all(not b['visibleHulls'] for b in initial['boards'] if not b['own']),
                  "All living opponent hulls remain hidden before combat")
            check(ds.getstate(host)['rating']['status']=='active', "The three-human match is rated when combat starts")
            ds.mouse_cell(page, actors[1], 62, click=False)
            pause(2300)
            page.screenshot(path=str(out / '05-current-turn.png'))
            end(segment)

            segment = begin('sunk-perimeter', 'Потопленный корабль раскрывается красным. Свободные клетки вокруг него отмечаются всплесками.')
            pause(1100)
            sunk_state = shot(host,actors[1],62)
            perimeter_events = [e for e in sunk_state['events'] if e['kind']=='sunk_perimeter']
            check(bool(perimeter_events), "The server emits a real perimeter event when a ship sinks")
            sunk_samples = observe('sunk-perimeter')
            perimeter_effects = [e for s in sunk_samples for e in (s['scene'] or {}).get('effects',[]) if e['weapon']=='perimeter']
            check(perimeter_effects and max(e['clearCallbacks'] for e in perimeter_effects)>0,
                  "Perimeter cells generate delayed visible splash callbacks")
            ring = set(perimeter_events[-1]['cells'])
            enemy = ds.player(sunk_state,actors[1]['player_id'])
            check(all(enemy['board']['cells'][i]=='cleared_water' for i in ring),
                  "The authoritative board marks cleared water without ordinary extra hits")
            scene_after = page.evaluate('abyss.scene')
            enemy_scene = next(b for b in scene_after['boards'] if b['id']==actors[1]['player_id'])
            check(ring.issubset(set(enemy_scene['clearedWater'])) and enemy_scene['visibleHulls']==[{'cells':[62],'sunk':True}],
                  "Only the sunk enemy hull and its cleared perimeter become visible")
            page.screenshot(path=str(out / '06-perimeter.png'))
            pause(1500)
            shot(host,actors[1],9)
            observe('point-for-mine')
            check(ds.player(ds.getstate(host),host['player_id'])['combat_points']==4,
                  "Ordinary successful shots earned exactly the four points required for a mine")
            pause(1000)
            end(segment)

            segment = begin('staged-mine', 'Мина появляется в месте попадания, взрывается и возвращает удар на поле атакующего.')
            page.locator('[data-weapon="mine"]').click()
            ds.mouse_cell(page,host,55,click=False)
            pause(1300)
            shot(host,host,55,weapon='mine')
            observe('mine-deployment')
            check(ds.getstate(host)['current_player_id']==actors[1]['player_id'],
                  "Placing a mine spends points and passes the turn")
            pause(1500)
            ds.direct_action(actors[1],'cannon',host,55)
            sync(host)
            page.wait_for_function('abyss.scene.effects.some(e=>e.kind==="mine")')
            mine_samples = observe('mine-counterattack')
            fx = [e for s in mine_samples for e in (s['scene'] or {}).get('effects',[]) if e['kind']=='mine']
            check(fx and all(e['actorId']==host['player_id'] and e['targetId']==actors[1]['player_id'] for e in fx),
                  "The mine sequence travels from its owner to the actual attacking player")
            check(any(e['mine']['sourceVisible'] for e in fx) and any(e['mine']['transferVisible'] for e in fx)
                  and any(e['mine']['targetVisible'] for e in fx),
                  "The recorded mine has separate source, transfer and arrival stages")
            check(all(e['mine']['emergeAt']<e['mine']['detonateAt']<e['mine']['transferAt']<e['mine']['arrivalAt']<e['mine']['counterstrikeAt'] for e in fx),
                  "Mine emergence, explosion, flight and counterstrike occur in the required order")
            actions = [(s['scene'] or {}).get('activeAction') for s in mine_samples]
            check(any(a and a['actorId']==actors[1]['player_id'] and a['kind']=='attack' for a in actions),
                  "The visual shooter remains the previous attacker after the turn advances")
            check(any(a and a['actorId']==host['player_id'] and a['kind']=='mine' for a in actions),
                  "The active action label switches to the mine owner during retaliation")
            check(NAMES[2] in page.locator('#turn-name').inner_text(),
                  "The turn banner independently names the next player throughout retaliation")
            pause(1700)
            page.screenshot(path=str(out / '07-after-mine.png'))
            end(segment)

            # Repeated accumulation is an ordinary sequence of authenticated hits,
            # omitted from the edited demonstration but included in test evidence.
            ds.rotate_to(actors,host)
            for cell in [10,32,36]:
                ds.direct_action(host,'cannon',actors[2],cell)
            sync(host)
            observe('omitted-point-accumulation')
            check(ds.player(ds.getstate(host),host['player_id'])['combat_points']>=14,
                  "The bomber is unlocked only after earned combat points")
            segment = begin('continuous-flight', 'Самолёт проходит всю сцену. Каждая бомба падает по диагонали и озвучивается отдельно.')
            page.locator('[data-weapon="bomber"]').click()
            ds.mouse_cell(page,actors[2],78,click=False)
            pause(1500)
            check(len(page.evaluate('abyss.scene.previewCells'))==9, "Aircraft aiming previews all nine affected cells")
            flight_state = shot(host,actors[2],78,'bomber')
            flight_samples = observe('bomber')
            aircraft = [e for s in flight_samples for e in (s['scene'] or {}).get('effects',[]) if e['weapon']=='bomber']
            check(aircraft and all(e['aircraft']['direction']==1 for e in aircraft),
                  "The local bomber crosses continuously from left to right")
            check(all(p['fallDuration']==500 and p['impactAt']-p['releaseAt']==500 and not p['vertical'] for e in aircraft for p in e['payloads']),
                  "Every normal aircraft bomb falls diagonally for exactly half a second")
            check(max(e['impactCallbacks'] for e in aircraft)==9,
                  "All nine fresh bomber cells receive their own impact callback")
            check(flight_state['current_player_id']==actors[1]['player_id'],
                  "A damaging aircraft attack still passes the turn to the next player")
            pause(2000)
            end(segment)

            # Preserve a living foreign winner so final reveal demonstrates
            # previously hidden intact enemy hulls, not just already-known wrecks.
            for cell in ds.remaining_cells(actors[2]):
                ds.direct_action(actors[1],'cannon',actors[2],cell)
            after_elimination = ds.getstate(host)
            check(not ds.player(after_elimination,actors[2]['player_id'])['alive']
                  and after_elimination['current_player_id']==actors[1]['player_id'],
                  "Eliminating a whole fleet with an ordinary hit preserves the shooting combo")
            remaining_host = ds.remaining_cells(host)
            final_cell = 89
            check(final_cell in remaining_host, "The finishing shot is a real surviving deck")
            for cell in remaining_host:
                if cell != final_cell:
                    ds.direct_action(actors[1],'cannon',host,cell)
            sync(host)
            observe('omitted-closing-salvo')
            before_finish = page.evaluate('abyss.scene')
            winner_before = next(b for b in before_finish['boards'] if b['id']==actors[1]['player_id'])
            check(all(s['sunk'] for s in winner_before['visibleHulls']) and len(winner_before['visibleHulls'])<10,
                  "Intact winner hulls remain hidden immediately before the final shot")
            if not record:
                # Exercise a genuine durable-write failure in this test's
                # isolated store. An occupied destination filename makes the
                # atomic replacement fail, even when the runner is root.
                # The exact prior file is restored before retrying settlement.
                server.rating_path.replace(rating_backup)
                server.rating_path.mkdir()
                rating_failure_active = True
            segment = begin('final-reveal-and-results', 'Последний выстрел. После завершения эффектов все корабли открываются на полные 10 секунд.')
            ds.mouse_cell(page,host,final_cell,click=False)
            pause(2200)
            page.evaluate(FINAL_TRACE_JS)
            final = ds.direct_action(actors[1],'cannon',host,final_cell)
            sync(host)
            check(final['phase']=='finished' and final['winner_id']==actors[1]['player_id'],
                  "The real server completes the match with another player's surviving fleet")
            if not record:
                check(final['rating']['status']=='pending',
                      "A real isolated rating-file write failure produces pending settlement")
            page.wait_for_function('abyss.finalReview.stage==="waiting"')
            early = page.evaluate('({review:abyss.finalReview,scene:abyss.scene})')
            check(early['scene']['pendingDuration']>0 and not early['scene']['reveal']['enabled'],
                  "Server completion does not reveal ships before the final visual attack finishes")
            page.locator('#battle-stats').click()
            check(page.evaluate('abyss.view==="battle"&&abyss.finalReview.stage==="waiting"'),
                  "The statistics button cannot skip the final impact effects")
            page.wait_for_function('abyss.finalReview.stage==="revealing"',timeout=20000)
            reveal_started = page.evaluate('abyss.scene.reveal.startedAt')
            review_scene = page.evaluate('abyss.scene')
            check(all(len(b['visibleHulls'])==10 for b in review_scene['boards']),
                  "The final review reveals all ten hulls of every player")
            revealed_winner = next(b for b in review_scene['boards'] if b['id']==actors[1]['player_id'])
            check(any(not s['sunk'] for s in revealed_winner['visibleHulls']),
                  "Previously hidden intact foreign ships are visibly included in the reveal")
            page.wait_for_timeout(1600)
            page.locator('#battle-stats').click()
            check(page.evaluate('abyss.view==="battle"&&abyss.finalReview.stage==="revealing"'),
                  "The statistics button also cannot bypass the ten-second review")
            page.screenshot(path=str(out / '08-all-fleets-revealed.png'))
            page.wait_for_selector('[data-testid="results-table"]',timeout=20000)
            trace = page.evaluate('clearInterval(window.__v05FinalTimer);window.__v05FinalTrace')
            metrics['final_review_trace'] = trace
            results_at = page.evaluate('performance.now()')
            completed = next((sample for sample in trace if sample['view']=='results'),None)
            elapsed = ((completed or {'at':results_at})['at']-reveal_started)/1000
            check(elapsed>=9.98 and elapsed<11.5, "Results appear only after ten uninterrupted visible review seconds", elapsed)
            check(all(sample['visible'] for sample in trace if sample['review']['stage']=='revealing'),
                  "The entire ten-second review remains visible and unobstructed in the browser")
            check(all(not sample['reveal']['enabled'] for sample in trace if sample['review']['stage']=='waiting' and sample['reveal']),
                  "No trace sample reveals live enemy hulls while final effects are pending")
            check(page.locator('[data-testid="results-table"] tbody tr').count()==3,
                  "The final statistics table contains all three commanders")
            check(page.locator('[data-testid="results-table"] .best').count()>0,
                  "Best combat statistics retain their visual highlight")
            if not record:
                check(page.evaluate('abyss.state.rating.status==="pending"')
                      and 'сохраняется' in page.locator('.results-rating-note').inner_text(),
                      "The results screen visibly reports pending rating persistence")
                pending_revision=page.evaluate('abyss.state.revision')
                restore_rating_store()
            page.wait_for_function('abyss.state.rating.status==="settled"')
            if not record:
                check(page.evaluate('abyss.state.revision')==pending_revision
                      and 'сохранён' in page.locator('.results-rating-note').inner_text(),
                      "Results update from pending to settled without a core game revision change")
            final = ds.getstate(host)
            ratings = {p['name']:p['rating'] for p in final['players']}
            check([ratings[name]['delta'] for name in NAMES]==[0,16,-16],
                  "Three equal human profiles receive the authoritative place deltas 0, +16, -16",
                  {name:{k:v for k,v in value.items() if k!='profile_id'} for name,value in ratings.items()})
            check(all(value['games']==1 for value in ratings.values()), "All three rating profiles count exactly one completed match")
            page.screenshot(path=str(out / '09-results-rating.png'))
            pause(6500)
            end(segment)

            segment = begin('server-rating', 'Рейтинг хранится у сервера: победитель +16, второе место 0, третье -16.')
            page.locator('#results-menu').click()
            page.locator('#pause-profile').click()
            page.wait_for_selector('#profile-rating')
            pause(1400)
            page.locator('#profile-rating').click()
            page.wait_for_selector('[data-testid="rating-table"] tbody tr')
            ladder_before = ds.request('GET','/api/leaderboard')
            check(page.locator('[data-testid="rating-table"] tbody tr').count()==3,
                  "The real server leaderboard displays all three rated human profiles")
            check([p['rating'] for p in ladder_before['players']]==[1016,1000,984],
                  "The leaderboard ranks winner, runner-up and third place by saved rating")
            profile_before = page.evaluate('abyss.profile')
            check(profile_before['matches']==1 and len(profile_before['history'])==1,
                  "Local history records exactly one match alongside the server rating")
            page.screenshot(path=str(out / '10-server-leaderboard.png'))
            pause(4900)
            end(segment)
            metrics['audio_before_reload'] = page.evaluate('abyss.audio')
            check(not metrics['audio_before_reload']['errors'], "No game audio asset failed to load during the match")
            flush_audio('match')
            calibrate('before-reload')

            # Reload is deliberately excluded from the movie. It legitimately
            # starts another full review, which must not be bypassed in the test.
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function('abyss.state?.phase==="finished"')
            before = time.monotonic()
            performance_seconds = page.evaluate('performance.now()/1000')
            page_clock_offset = (before+time.monotonic())/2-started-performance_seconds
            page.wait_for_selector('[data-testid="results-table"]',timeout=20000)
            page.locator('#results-menu').click()
            page.locator('#pause-profile').click()
            ds.wait_audio_loaded(page)
            profile_after = page.evaluate('abyss.profile')
            ladder_after = ds.request('GET','/api/leaderboard')
            check(ladder_before==ladder_after, "A full reload cannot settle the rating a second time")
            check(profile_after['matches']==1 and len(profile_after['history'])==1,
                  "A full reload keeps one personal match without duplicate statistics")
            segment = begin('rating-after-reload', 'После повторного входа рейтинг и история сохранены. Повторного начисления нет.')
            page.locator('#profile-rating').click()
            page.wait_for_selector('[data-testid="rating-table"] tbody tr')
            page.screenshot(path=str(out / '11-rating-restored.png'))
            pause(5000)
            end(segment)
            flush_audio('reload')
            calibrate('ending')
            metrics['rating_before_reload'] = ladder_before
            metrics['rating_after_reload'] = ladder_after
            metrics['profile_before_reload'] = profile_before
            metrics['profile_after_reload'] = profile_after
            check(not errors, "No JavaScript runtime errors during the integrated desktop scenario", errors)
            report['players'] = [{'name':p['name'],'stats':p['stats'],'rating':p['rating'],'place':p.get('place')}
                                 for p in final['players']]
            report['notes'] = [
                'Three independent human rating identities and ordinary authenticated HTTP actions.',
                'No debug game-state mutation or fabricated game outcomes.',
                'The final review exposes every fleet only after pending combat effects and counts ten visible seconds.',
            ] + ([
                'Repeated accumulation and closing salvos are omitted from edited footage; retained effects run at normal speed.',
                'Audio is the captured game AudioContext output; no replacement sounds are added.',
                'Calibration overlays occur only in discarded intervals, never in the published game frame.',
                'Desktop-only footage. Android landscape placement is validated separately.',
            ] if record else [
                'No video, MediaRecorder, audio export or AV calibration is used in this UI-only run.',
                'An occupied filename in the isolated test rating store forces a real persistence failure; restoring the original file verifies pending-to-settled recovery.',
                'Desktop browser UI is exercised against the Rust server; this is not a physical Windows, Android or VPN session.',
            ])
            stop_telemetry()
            context.close()
            if record:
                report['main_video'] = str(raw_video.path())
            browser.close()
            (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
            if not record:
                write_ui_review_proof(report,out)
            print(f"COMPLETE {len(assertions)} checks; {out/'report.json'}",flush=True)
            return report
        except Exception:
            stop_telemetry()
            restore_rating_store()
            try:
                page.screenshot(path=str(out/'failure.png'))
                report['failure_state'] = page.evaluate('({state:abyss.state,scene:abyss.scene,deployment:abyss.deployment,review:abyss.finalReview,rating:abyss.rating})')
                context.close()
                if record:
                    report['main_video'] = str(raw_video.path())
                browser.close()
            except Exception:
                pass
            (out/'failure.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
            raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview',action='store_true',help='Explicitly route current web files; never use for final deliverables')
    parser.add_argument('--test-only',action='store_true')
    args = parser.parse_args()
    run(record=not args.test_only,preview=args.preview)


if __name__=='__main__':
    main()
