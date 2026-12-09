#!/usr/bin/env python3
"""Shared, real-server helpers for interaction checks and optional recording.

Every game mutation goes through the public HTTP API. The only fixtures are
ordinary fleet deployments; no debug endpoints or in-memory edits are used.
Bearer tokens stay in process memory and are never included in the reports.
"""
from __future__ import annotations

import json
import hashlib
import os
import pathlib
import shutil
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
PREVIEW = os.environ.get("ABYSS_PREVIEW_ALLOW_STALE") == "1"
OUT = ROOT / "artifacts" / ("recording-v041-preview" if PREVIEW else "recording-v041")
BASE = "http://127.0.0.1:8787"
VERSION = tomllib.loads((ROOT / "Cargo.toml").read_text())["workspace"]["package"]["version"]
FIXTURE = [[0, 1, 2, 3], [6, 7, 8], [20, 21, 22], [25, 26],
           [40, 41], [44, 45], [49], [63], [67], [89]]
NAMES = ["КАПИТАН", "МАЯК", "ПРИБОЙ", "РИФ", "БАКЕН", "ШТИЛЬ", "ФАРВАТЕР"]


class ApiError(RuntimeError):
    def __init__(self, status, payload, method, path):
        self.status, self.payload = status, payload
        super().__init__(f"{method} {path}: HTTP {status}: {payload}")


def request(method, path, body=None, session=None):
    headers = {"Content-Type": "application/json"}
    if session:
        headers["Authorization"] = "Bearer " + session["token"]
    data = None if method == "GET" else json.dumps(body or {}).encode()
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    for attempt in range(10):
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            payload = json.load(error)
            if error.code == 429 and attempt < 9:
                time.sleep(.25)
                continue
            raise ApiError(error.code, payload, method, path) from None


def endpoint(session, suffix, body=None, method="POST"):
    return request(method, f'/api/rooms/{session["room_id"]}/{suffix}', body, session)


def getstate(session):
    return endpoint(session, "state", method="GET")


def player(view, player_id):
    return next(p for p in view["players"] if p["id"] == player_id)


def wait_action_ready(session, timeout=45):
    """Wait for the real host's animation lock, without advancing any clock.

    Tests that intentionally exercise an early action must call ``endpoint`` or
    ``request`` directly. Ordinary fixture actions use this helper so they obey
    the same public gate as game clients. Server timestamps, rather than the
    machine's wall clock, determine the remaining wait.
    """
    deadline = time.monotonic() + timeout
    while True:
        state = getstate(session)
        pending = state.get('pending_action')
        if not pending:
            return state
        if time.monotonic() >= deadline:
            raise AssertionError('The authoritative pending action did not finish in time')
        remaining = max(0, pending['ends_at_ms'] - state['server_time_ms']) / 1000
        # A short poll also lets the GET settle an elapsed pending action. Never
        # sleep until a locally guessed Date.now(), which could have clock skew.
        time.sleep(min(.25, max(.025, remaining + .015)))


def direct_action(session, weapon, target=None, index=0, expected_revision=None):
    wait_action_ready(session)
    action = {"weapon": weapon, "target_id": (target or session)["player_id"],
              "x": index % 10, "y": index // 10}
    if expected_revision is not None:
        action["expected_revision"] = expected_revision
    return endpoint(session, "action", action)


def transform(index, variant):
    x, y = index % 10, index // 10
    return [y * 10 + x, y * 10 + 9 - x, 99 - index, x * 10 + y,
            (9 - y) * 10 + x, x * 10 + 9 - y, (9 - x) * 10 + y,
            (9 - x) * 10 + 9 - y][variant % 8]


def fleet(variant=0):
    return [[transform(cell, variant) for cell in ship] for ship in FIXTURE]


def setup_match(count=7, mode="advanced", host=None, name="Операция «Архипелаг»"):
    host = host or request("POST", "/api/rooms", {
        "name": name, "nickname": NAMES[0], "mode": mode, "bots": 0})
    sessions = [host]
    for i in range(1, count):
        sessions.append(request("POST", f'/api/rooms/{host["room_id"]}/join',
                                {"nickname": NAMES[i] if i < len(NAMES) else f"КАПИТАН-{i + 1}"}))
    for i, session in enumerate(sessions):
        endpoint(session, "fleet", {"ships": fleet(i), "mines": [], "aa": []})
        endpoint(session, "ready", {"ready": True})
    return sessions


def rotate_to(sessions, desired, delay=0, callback=None):
    """Use ordinary pass actions until the requested living player owns the turn."""
    state = wait_action_ready(sessions[0])
    for _ in range(len(sessions) + 1):
        if state["current_player_id"] == desired["player_id"]:
            return state
        active = next(s for s in sessions if s["player_id"] == state["current_player_id"])
        state = direct_action(active, "pass")
        if callback:
            callback(state)
        if delay:
            time.sleep(delay)
        state = wait_action_ready(sessions[0])
    raise AssertionError("Turn rotation did not reach the requested player")


def remaining_cells(session):
    view = getstate(session)
    return [i for i, cell in enumerate(player(view, session["player_id"])["board"]["cells"])
            if cell == "ship"]


def footprint(index, radius):
    x, y = index % 10, index // 10
    return [yy * 10 + xx for yy in range(max(0, y - radius), min(10, y + radius + 1))
            for xx in range(max(0, x - radius), min(10, x + radius + 1))]


def best_blast(session, radius, exclude=()):
    remaining = set(remaining_cells(session)) - set(exclude)
    return max(range(100), key=lambda cell: (len(remaining.intersection(footprint(cell, radius))),
                                            -abs(cell % 10 - 4.5) - abs(cell // 10 - 4.5)))


def public_hulls_only(view):
    return all(p["inventory"] is None and p.get("combat_points") is None
               and all(ship["sunk"] and all(p["board"]["cells"][idx] == "sunk"
                                            for idx in ship["cells"])
                       for ship in p["board"]["ships"])
               and not {"ship", "mine", "aa", "contact", "scanned_water"} & set(p["board"]["cells"])
               for p in view["players"])


def browser_options():
    local = ROOT.parent / "chromium-local/usr/lib/chromium/chromium-headless-shell"
    executable = os.environ.get("CHROMIUM_PATH") or (str(local) if local.exists() else None)
    executable = executable or shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        raise RuntimeError("Install Chromium or set CHROMIUM_PATH")
    env = os.environ.copy()
    lib = ROOT.parent / "chromium-local/usr/lib/x86_64-linux-gnu"
    if lib.exists():
        env["LD_LIBRARY_PATH"] = str(lib) + ":" + env.get("LD_LIBRARY_PATH", "")
    return {"headless": True, "executable_path": executable, "env": env,
            "args": ["--no-sandbox", "--disable-dev-shm-usage", "--single-process", "--no-zygote"]}


class RunningServer:
    """Server and browser must share this process's network namespace."""
    def __init__(self, label="test"):
        self.label = label

    def __enter__(self):
        OUT.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env.update(BIND_ADDR=urllib.parse.urlsplit(BASE).netloc, PUBLIC_URL=BASE,
                   SERVER_NAME="ABYSS / DEMO HOST", TURN_SECONDS="600", BOT_DELAY_MS="1200",
                   RATING_FILE=str(OUT / f"{self.label}-ratings.json"))
        binary = os.environ.get("ABYSS_SERVER_BINARY", str(ROOT / "target/release/abyss-server"))
        self.binary_sha256 = hashlib.sha256(pathlib.Path(binary).read_bytes()).hexdigest()
        self.log = (OUT / f"{self.label}-server.log").open("w")
        self.process = subprocess.Popen([binary], env=env, stdout=self.log, stderr=self.log)
        for _ in range(100):
            try:
                self.health = request("GET", "/api/health")
                return self
            except OSError:
                if self.process.poll() is not None:
                    raise RuntimeError(f"Rust host exited; see {self.label}-server.log")
                time.sleep(.1)
        raise RuntimeError("Rust host did not become ready")

    def __exit__(self, *_):
        self.process.terminate()
        try:
            self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.log.close()


def wait_revision(page, session, timeout=10000):
    revision = getstate(session)["revision"]
    page.wait_for_function("(rev)=>window.abyss.state?.revision>=rev", arg=revision, timeout=timeout)
    return revision


def cell_point(page, target, index):
    point = page.evaluate("v=>abyss.projectCell(v.id,v.index)",
                          {"id": target["player_id"], "index": index})
    assert point and point["size"] > 0, "Scene cell must be rendered"
    return point


def mouse_cell(page, target, index, click=True, edge=False):
    point = cell_point(page, target, index)
    x, y = point["x"], point["y"]
    if edge:
        x -= point["size"] / 2 - 1.5
        y -= point["size"] / 2 - 1.5
    page.mouse.move(x, y, steps=8)
    if click:
        page.mouse.click(x, y)
    return point


def route_preview_assets(context):
    """Use working static assets only in explicitly labelled preview runs.

    All API calls still reach the real Rust host. Release checks must instead
    prove that the binary embeds the exact frozen sources.
    """
    if not PREVIEW:
        return
    web = (ROOT / 'web').resolve()

    def route_local(route):
        path = urllib.parse.urlsplit(route.request.url).path
        candidate = (web / ('index.html' if path == '/' else path.lstrip('/'))).resolve()
        if route.request.method == 'GET' and candidate.is_relative_to(web) and candidate.is_file():
            route.fulfill(path=str(candidate))
        else:
            route.continue_()

    context.route(BASE + '/**', route_local)


def static_assets():
    return sorted(path for path in (ROOT / 'web').rglob('*') if path.is_file())


def wait_audio_loaded(page):
    expected = set(json.loads((ROOT / 'web/audio/manifest.json').read_text())['assets'])
    page.wait_for_function('(count)=>abyss.audio.unlocked&&abyss.audio.loaded.length===count',
                           arg=len(expected), timeout=20000)
    assert set(page.evaluate('abyss.audio.loaded')) == expected
    return expected


def exercise_camera(page, session, target, check, visible=False, index=44):
    """Use actual mouse, keyboard and buttons; never assign camera state."""
    baseline = page.evaluate(LAYOUT_JS)
    before_revision = getstate(session)['revision']
    anchor = mouse_cell(page, target, index, click=False)
    # Native wheel events quantize clientX/Y to CSS pixels. Anchor the test to
    # that actual cursor point rather than the fractional center of a cell.
    cursor_x, cursor_y = round(anchor['x']), round(anchor['y'])
    page.mouse.move(cursor_x, cursor_y)
    pause = 500 if visible else 100
    page.mouse.wheel(0, -580)
    page.wait_for_timeout(pause)
    zoomed = page.evaluate(LAYOUT_JS)
    current_anchor = cell_point(page, target, index)
    ratio = zoomed['camera']['scale'] / baseline['camera']['scale']
    expected_x = cursor_x + (anchor['x'] - cursor_x) * ratio
    expected_y = cursor_y + (anchor['y'] - cursor_y) * ratio
    anchor_error = ((expected_x - current_anchor['x']) ** 2 +
                    (expected_y - current_anchor['y']) ** 2) ** .5
    check(zoomed['camera']['scale'] > baseline['camera']['scale'] * 1.8,
          'Mouse wheel enlarges the shared game world')
    check(anchor_error < .1, 'Wheel zoom preserves the exact cell under the pointer')
    page.keyboard.down('Space')
    page.mouse.down()
    page.mouse.move(cursor_x - 125, cursor_y + 85, steps=18)
    page.mouse.up()
    page.keyboard.up('Space')
    page.wait_for_timeout(pause)
    panned = page.evaluate(LAYOUT_JS)
    check(abs(panned['camera']['x'] - zoomed['camera']['x'] + 125) < 1 and
          abs(panned['camera']['y'] - zoomed['camera']['y'] - 85) < 1,
          'Space plus left drag moves the whole map without changing zoom')
    point = cell_point(page, target, index)
    hit = page.evaluate('(p)=>abyss.hitTest(p.x,p.y)', point)
    check(hit and hit['playerId'] == target['player_id'] and hit['index'] == index,
          'Cell hitboxes remain aligned after zooming and panning')
    page.mouse.move(point['x'], point['y'])
    page.mouse.down(button='right')
    page.mouse.move(point['x'] + 90, point['y'] - 45, steps=12)
    page.mouse.up(button='right')
    page.wait_for_timeout(pause)
    right_panned = page.evaluate(LAYOUT_JS)
    check(abs(right_panned['camera']['x'] - panned['camera']['x'] - 90) < 1 and
          abs(right_panned['camera']['y'] - panned['camera']['y'] + 45) < 1,
          'Right-button drag also pans the map')
    check(getstate(session)['revision'] == before_revision,
          'Wheel and both map drags send no accidental shots or game actions')
    page.keyboard.press('f')
    page.wait_for_timeout(pause)
    check(page.evaluate(LAYOUT_JS) == baseline, 'F restores the exact original all-fields overview')
    page.locator('#camera-zoom-in').click()
    page.wait_for_timeout(pause)
    check(page.evaluate('abyss.scene.camera.scale') > baseline['camera']['scale'],
          'The visible plus button enlarges the shared game world')
    page.locator('#camera-zoom-out').click()
    page.wait_for_timeout(pause)
    check(abs(page.evaluate('abyss.scene.camera.scale') - baseline['camera']['scale']) < .001,
          'The visible minus button reverses the explicit zoom step')
    page.locator('#camera-fit').click()
    page.wait_for_timeout(pause)
    check(page.evaluate(LAYOUT_JS) == baseline and getstate(session)['revision'] == before_revision,
          'The all-fields button restores the overview without a game action')
    mouse_cell(page, target, index, click=False)
    page.locator('#camera-focus').click()
    page.wait_for_timeout(1000 if visible else 100)
    focused = page.evaluate(LAYOUT_JS)
    check(focused['camera']['scale'] > baseline['camera']['scale']
          and len(focused['boards']) == len(baseline['boards']),
          'Explicit focus enlarges a chosen field while retaining every fleet in the game world')
    if visible:
        page.screenshot(path=str(OUT / 'manual-camera-closeup.png'))
    page.keyboard.press('f')
    page.wait_for_timeout(pause)
    check(page.evaluate(LAYOUT_JS) == baseline and getstate(session)['revision'] == before_revision,
          'F also exits the detailed focus view without an accidental shot')
    return {'wheel': zoomed['camera'], 'space_drag': panned['camera'],
            'right_drag': right_panned['camera'], 'restored': baseline['camera'],
            'focused': focused['camera'], 'anchor_error_px': anchor_error, 'revision_unchanged': True}


def exercise_interface_feedback(page, check, opener='#battle-menu'):
    """Observe real opacity frames and actual audio accepts from pointer events."""
    page.mouse.move(15, 110)
    page.wait_for_timeout(200)
    before = page.evaluate('abyss.audio.played')
    box = page.locator(opener).bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    page.mouse.move(x, y)
    page.wait_for_timeout(130)
    page.mouse.move(x + min(3, box['width'] / 8), y)
    page.wait_for_timeout(130)
    hover = page.evaluate('abyss.audio.played')
    check(hover.get('ui_hover', 0) - before.get('ui_hover', 0) == 1,
          'Pointer entry plays one soft hover cue without repeating over button children')
    page.mouse.move(15, 110)
    page.wait_for_timeout(180)
    left = page.evaluate('abyss.audio.played')
    check(left.get('ui_leave', 0) - before.get('ui_leave', 0) == 1,
          'Leaving a button plays one separate soft departure cue')
    layout = page.evaluate(LAYOUT_JS) if page.evaluate('!!abyss.scene') else None
    page.evaluate('''() => {
      window.__modalFeedbackFrames=[]; window.__modalFeedbackRunning=true;
      const sample=()=>{if(!window.__modalFeedbackRunning)return;
        const modal=document.querySelector('.modal-backdrop');
        if(modal)window.__modalFeedbackFrames.push({phase:modal.dataset.transition,
          opacity:Number(getComputedStyle(modal).opacity),animations:modal.getAnimations().length});
        requestAnimationFrame(sample);}; requestAnimationFrame(sample);
    }''')
    page.locator(opener).click()
    page.wait_for_function('document.querySelector(".modal-backdrop")?.dataset.transition==="open"')
    page.wait_for_timeout(100)
    page.locator('.modal-close').click()
    page.locator('.modal-backdrop').wait_for(state='detached')
    frames = page.evaluate('() => {window.__modalFeedbackRunning=false; return window.__modalFeedbackFrames;}')
    opening = [f['opacity'] for f in frames if f['phase'] == 'opening']
    closing = [f['opacity'] for f in frames if f['phase'] == 'closing']
    check(len(opening) >= 2 and max(opening) - min(opening) > .2,
          'A real modal opening fades through multiple intermediate opacity frames')
    check(len(closing) >= 2 and max(closing) - min(closing) > .2,
          'A real modal closing fades through intermediate frames before node removal')
    check(any(f['animations'] > 0 for f in frames), 'The game uses real running interface animations')
    after = page.evaluate('abyss.audio.played')
    check(after.get('click', 0) - left.get('click', 0) == 2,
          'Opening and closing each play one click cue, without duplicated click sounds')
    if layout:
        check(page.evaluate(LAYOUT_JS) == layout,
              'Opening and closing the menu never moves or rescales the game fields')
    return {'opening_opacity': opening, 'closing_opacity': closing,
            'hover_delta': hover.get('ui_hover', 0) - before.get('ui_hover', 0),
            'leave_delta': left.get('ui_leave', 0) - before.get('ui_leave', 0),
            'click_delta': after.get('click', 0) - left.get('click', 0)}


EFFECT_SNAPSHOT_JS = """() => {
 const s=abyss.scene;return s?{effects:s.effects,particles:s.particles,
   pendingDuration:s.pendingDuration,burningShips:s.burningShips,fps:s.fps,
   frames:s.renderedFrames,viewport:s.viewport}:null;
}"""


def drain_effects(page, samples=None, label=None, min_ms=180, timeout_ms=20000):
    """Observe real effect lifetimes; never truncate a flight at a fixed delay."""
    started = time.monotonic()
    while True:
        snap = page.evaluate(EFFECT_SNAPSHOT_JS)
        elapsed = (time.monotonic() - started) * 1000
        if samples is not None and snap:
            samples.append({'label': label, 't': round(elapsed, 2), **snap})
        if elapsed >= min_ms and (not snap or snap['pendingDuration'] <= 0):
            return snap
        if elapsed > timeout_ms:
            raise AssertionError(f'Effect did not finish in {timeout_ms} ms: {label}')
        page.wait_for_timeout(90)


LAYOUT_JS = """() => {
 const s=abyss.scene;
 return {camera:s.camera,viewport:s.viewport,boards:s.boards.map(b=>({id:b.id,world:b.world,screen:b.screen}))};
}"""
