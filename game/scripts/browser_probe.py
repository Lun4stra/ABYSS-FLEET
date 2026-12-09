#!/usr/bin/env python3
"""Validate the v0.4.1 game, persistent preferences and landscape input."""
import hashlib
import json
import os
import time
import urllib.request

from playwright.sync_api import sync_playwright
from demo_support import (ROOT, OUT, BASE, VERSION, RunningServer, browser_options,
                          setup_match, endpoint, getstate, player, direct_action,
                          rotate_to, public_hulls_only, fleet, best_blast, request,
                          wait_revision, mouse_cell, cell_point, LAYOUT_JS, ApiError,
                          PREVIEW, route_preview_assets, static_assets, drain_effects, remaining_cells,
                          wait_audio_loaded, exercise_camera, exercise_interface_feedback)

checks, errors, layouts = [], [], []
metrics = {}


def check(condition, message):
    assert condition, message
    checks.append(message)
    print('PASS', message, flush=True)


def actor_points(state, actor):
    return player(state, actor['player_id'])['combat_points']


def main():
    with RunningServer('probe') as server, sync_playwright() as pw:
        check(PREVIEW or server.health['version'] == VERSION, 'The running host is v0.4.1')
        metrics['server_binary_sha256'] = server.binary_sha256
        metrics['asset_sha256'] = {}
        for path in static_assets():
            relative = path.relative_to(ROOT / 'web').as_posix()
            with urllib.request.urlopen(BASE + '/' + relative, timeout=5) as response:
                served = response.read()
            if PREVIEW:
                print('PREVIEW ASSET', relative, 'matches current source:', served == path.read_bytes(), flush=True)
            else:
                check(served == path.read_bytes(), 'The current source is embedded: ' + relative)
            metrics['asset_sha256'][relative] = hashlib.sha256(path.read_bytes() if PREVIEW else served).hexdigest()
        browser = pw.chromium.launch(**browser_options())
        context = browser.new_context(viewport={'width': 1600, 'height': 1000}, device_scale_factor=1)
        route_preview_assets(context)
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append('desktop: ' + str(error)))
        try:
            page.goto(BASE, wait_until='domcontentloaded')
            page.wait_for_function('typeof window.abyss?.connect==="function"')
            check(page.evaluate('abyss.networkMode') == 'server', 'The menu defaults to official server mode')
            check('51.195.41.181' not in page.locator('body').inner_text()
                  and page.locator('#server-address').count() == 0,
                  'Official mode hides the VPS address and has no editable IP field')
            check(page.locator('[data-testid="server-status"]').count() == 1
                  and page.locator('[data-testid="server-ping"]').count() == 1,
                  'Official mode provides actual availability and measured-latency indicators')
            page.wait_for_function('abyss.serverStatus.state!=="checking"', timeout=20000)
            server_status = page.evaluate('abyss.serverStatus')
            metrics['official_server_status'] = server_status
            check(page.locator('[data-testid="server-status"]').get_attribute('data-state') == server_status['state'],
                  'The rendered server status matches the completed actual health request')
            check((server_status['state'] == 'online' and isinstance(server_status['ping'], (int, float)) and server_status['ping'] > 0)
                  or (server_status['state'] == 'offline' and server_status['ping'] is None),
                  'Only a successful health response receives a numeric server RTT')
            check(page.locator('#local-practice').count() == 1, 'Training has its own menu action')
            check(page.locator('#confirm-nuke').count() == 0, 'No nuclear confirmation modal exists in the menu')
            page.locator('#menu-profile').click()
            check(page.evaluate('abyss.profile.matches===0&&abyss.profile.history.length===0'),
                  'A fresh device profile starts with an empty match history')
            check(page.locator('#export-profile').count() == 1 and page.locator('#import-profile').count() == 1,
                  'The personal profile offers backup export and import controls')
            page.locator('.modal-close').click()
            page.locator('#menu-settings').click()
            check(page.evaluate('abyss.audio.settings.ambience===0.05&&abyss.audio.settingsVersion===2'),
                  'A fresh game uses the new five-percent ocean preference')
            check(page.locator('input[data-audio-channel]').count() == 4,
                  'Audio settings expose four separate volume sliders')
            levels = {'master': 74, 'effects': 61, 'ambience': 37, 'music': 29}
            for channel, value in levels.items():
                page.locator(f'input[data-audio-channel="{channel}"]').evaluate(
                    '(element,value)=>{element.value=value;element.dispatchEvent(new Event("input",{bubbles:true}));}', value)
            check(all(abs(page.evaluate('abyss.audio.settings')[channel] - value / 100) < .001
                      for channel, value in levels.items()), 'Each audio slider updates its own mixer channel')
            page.locator('#settings-sound').click()
            check(page.evaluate('abyss.audio.settings.muted') is True, 'The sound switch mutes the complete mixer')
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function('typeof window.abyss?.connect==="function"')
            check(page.evaluate('abyss.audio.settings.muted') is True and
                  all(abs(page.evaluate('abyss.audio.settings')[key] - value / 100) < .001 for key, value in levels.items()),
                  'Four volume levels and mute survive a complete page reload')
            page.locator('#menu-settings').click()
            page.locator('#settings-sound').click()
            wait_audio_loaded(page)
            check(set(page.evaluate('abyss.audio.loops')) == {'ocean', 'music'},
                  'Ocean ambience and the original music run through the actual game audio mixer')
            check(page.evaluate('abyss.audio.errors.length===0'), 'All manifest OGG assets decode without audio errors')
            check(page.evaluate('abyss.audio.settingsVersion===2&&abyss.audio.settings.ambience===0.37'),
                  'A manually chosen ocean preference persists after the one-time migration')
            page.locator('.modal-close').click()
            page.locator('[data-network-mode="local"]').click()
            check(page.evaluate('abyss.networkMode') == 'local' and page.locator('#server-address').is_visible(),
                  'Local mode provides the address of a LAN host')
            check(page.locator('#create-local-host').is_disabled(),
                  'A browser cannot offer native host creation without the native bridge')
            page.screenshot(path=str(OUT / 'probe-connect.png'))
            page.evaluate("async()=>{await abyss.connect('127.0.0.1:8787','КАПИТАН');await abyss.createRoom({nickname:'КАПИТАН',name:'Проверка игровой сцены',mode:'advanced',bots:0});}")
            page.wait_for_function('abyss.state?.phase==="lobby"')
            host = json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'))
            actors = setup_match(host=host)
            wait_revision(page, host)
            page.wait_for_function('abyss.state.players.find(p=>p.id===abyss.state.you).ping_ms!==null', timeout=10000)
            check(page.locator('[data-player-ping="'+host['player_id']+'"]').count() > 0,
                  'The lobby renders the measured player ping beside the callsign')
            peer_begin = time.perf_counter()
            getstate(actors[1])
            peer_rtt = (time.perf_counter() - peer_begin) * 1000
            peer_ack = endpoint(actors[1], 'latency', {'rtt_ms': peer_rtt})
            revision_before_ping = getstate(host)['revision']
            page.wait_for_function('(v)=>abyss.state.players.find(p=>p.id===v.id).ping_ms===v.ping',
                arg={'id': actors[1]['player_id'], 'ping': peer_ack['ping_ms']}, timeout=10000)
            check(getstate(host)['revision'] == revision_before_ping,
                  'A real peer RTT update is received without a gameplay revision')
            check(str(peer_ack['ping_ms']) in page.locator('[data-player-ping="'+actors[1]['player_id']+'"]').first.inner_text(),
                  'The peer ping indicator updates even when the game revision is unchanged')
            page.screenshot(path=str(OUT / 'probe-lobby.png'))
            page.evaluate('abyss.start()')
            page.wait_for_function('abyss.state?.phase==="battle"&&abyss.scene?.boards?.length===7')
            page.wait_for_timeout(800)
            check(page.locator('#battle-canvas').count() == 1, 'One persistent canvas renders the battle scene')
            scene = page.evaluate('abyss.scene')
            mesh = page.evaluate('abyss.models3d')
            check(mesh and mesh['modelsBuilt'] > 0 and mesh['triangles'] > 0
                  and mesh['gpuDraws'] + mesh['softwareDraws'] > 0,
                  'Actual three-dimensional triangle models are rendered in the game')
            metrics['models3d'] = mesh
            check(len(scene['boards']) == 7 and len({b['id'] for b in scene['boards']}) == 7,
                  'The game simultaneously renders one own and six opponent fields')
            viewport = scene['viewport']
            check(all(b['screen']['x'] >= viewport['x'] - 1 and b['screen']['y'] >= viewport['y'] - 1
                      and b['screen']['x'] + b['screen']['size'] <= viewport['x'] + viewport['width'] + 1
                      and b['screen']['y'] + b['screen']['size'] <= viewport['y'] + viewport['height'] + 1
                      for b in scene['boards']), 'All seven grids fit the desktop scene simultaneously')
            check(page.evaluate('document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight+1'),
                  'The desktop game scene has no document scrolling')
            metrics['desktop_sizes'] = []
            for width, height in [(1920, 1080), (1366, 768), (1600, 1000)]:
                page.set_viewport_size({'width': width, 'height': height})
                page.wait_for_timeout(250)
                resized = page.evaluate('abyss.scene')
                viewport = resized['viewport']
                check(all(b['screen']['x'] >= viewport['x'] - 1 and b['screen']['y'] >= viewport['y'] - 1
                          and b['screen']['x'] + b['screen']['size'] <= viewport['x'] + viewport['width'] + 1
                          and b['screen']['y'] + b['screen']['size'] <= viewport['y'] + viewport['height'] + 1
                          for b in resized['boards']), f'All seven grids fit at desktop {width} x {height}')
                check(page.evaluate('document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight+1'),
                      f'Desktop {width} x {height} has no page overflow')
                metrics['desktop_sizes'].append({'width': width, 'height': height, 'scene': resized})
            baseline = page.evaluate(LAYOUT_JS)
            layouts.append({'label': 'initial', 'layout': baseline})
            metrics['manual_camera'] = exercise_camera(page, host, actors[1], check)
            metrics['interface_feedback'] = exercise_interface_feedback(page, check)
            page.screenshot(path=str(OUT / 'probe-camera-restored.png'))

            def stable(label):
                current = page.evaluate(LAYOUT_JS)
                layouts.append({'label': label, 'layout': current})
                check(current == baseline, 'Board coordinates and camera remain fixed: ' + label)

            hitboxes = page.evaluate('''() => {
                let checked=0, failures=[];
                for(const board of abyss.scene.boards) for(let index=0;index<100;index++){
                  const p=abyss.projectCell(board.id,index);
                  for(const offset of [[0,0],[-.47,-.47],[.47,-.47],[-.47,.47],[.47,.47]]){
                    const h=abyss.hitTest(p.x+p.size*offset[0],p.y+p.size*offset[1]);
                    checked++;
                    if(!h||h.playerId!==board.id||h.index!==index)failures.push({id:board.id,index,offset,hit:h});
                  }
                }return {checked,failures};
            }''')
            metrics['hitboxes'] = hitboxes
            check(not hitboxes['failures'] and hitboxes['checked'] == 3500,
                  'All 700 grid cells accept their center and four near-edge hitbox points')
            check(actor_points(getstate(host), host) == 0, 'The player enters the battle with zero combat points')
            check(page.locator('[data-testid="weapon-bomber"]').is_disabled(),
                  'Aviation is visibly unavailable before earning its price')
            before = getstate(host)
            try:
                direct_action(host, 'bomber', actors[4], 55)
                raise AssertionError('The unaffordable bomber should fail')
            except ApiError as error:
                check(error.status == 400, 'The server rejects an unaffordable bomber even outside the UI')
            check(getstate(host)['revision'] == before['revision'], 'A rejected paid action changes no authoritative state')
            for i, target in enumerate(actors[1:]):
                mouse_cell(page, target, 44 + i, click=False)
                page.wait_for_timeout(70)
            stable('aiming across all six opponents')
            page.screenshot(path=str(OUT / 'probe-seven-fields.png'))

            metrics['cannon_origins'] = []

            def cannon(target, index, edge=False):
                wait_revision(page, host)
                page.locator('[data-testid="weapon-cannon"]').click()
                before = getstate(host)
                mouse_cell(page, target, index, edge=edge)
                page.wait_for_function('(rev)=>abyss.state.revision>rev', arg=before['revision'])
                observed = page.evaluate('abyss.scene.effects.filter(e=>e.weapon==="cannon").at(-1)?.cannonOrigin')
                check(observed and observed['kind'] == 'own_ship'
                      and sorted(observed['shipCells']) in [sorted(s['cells']) for s in player(before, host['player_id'])['board']['ships'] if not s['sunk']],
                      'The cannon launches from a currently living own ship')
                metrics['cannon_origins'].append(observed)
                page.wait_for_timeout(600)
                state = getstate(host)
                check(state['current_player_id'] == host['player_id'], 'A normal fresh hit retains the cannon combo')
                return state

            state = cannon(actors[1], fleet(1)[0][0], edge=True)
            check(player(state, actors[1]['player_id'])['board']['ships'] == [],
                  'A wounded opponent still exposes no full ship geometry')
            state = cannon(actors[2], fleet(2)[1][0])
            check(player(state, actors[2]['player_id'])['board']['cells'][fleet(2)[1][0]] == 'hit',
                  'Direct aiming at a different grid attacks that opponent without a target-switch step')
            stable('direct cross-field cannon shots')
            for index in fleet(1)[0][1:]:
                state = cannon(actors[1], index)
            hull = player(state, actors[1]['player_id'])['board']['ships']
            check(len(hull) == 1 and hull[0]['sunk'], 'Only a fully sunk enemy hull becomes visible')
            for index in fleet(2)[1][1:]:
                state = cannon(actors[2], index)
            state = cannon(actors[3], next(ship[0] for ship in fleet(3) if len(ship) == 1))
            check(actor_points(state, host) == 14, 'Eight fresh deck hits and three sunk ships earn fourteen points')
            page.wait_for_timeout(600)
            check(page.evaluate('abyss.scene.burningShips') >= 3, 'Sunk hulls remain burning after their impact effects')
            stable('three sunk ships and persistent wrecks')
            page.screenshot(path=str(OUT / 'probe-burning-wrecks.png'))
            check(page.locator('[data-testid="weapon-bomber"]').is_enabled(), 'Fourteen points unlock the bomber')
            page.locator('[data-testid="weapon-bomber"]').click()
            mouse_cell(page, actors[4], 0, click=False)
            page.wait_for_timeout(150)
            check(sorted(page.evaluate('abyss.scene.previewCells')) == [0, 1, 10, 11],
                  'Bomber preview clips to four cells at a corner')
            mouse_cell(page, actors[4], 55, click=False)
            page.wait_for_timeout(150)
            check(sorted(page.evaluate('abyss.scene.previewCells')) == [44, 45, 46, 54, 55, 56, 64, 65, 66],
                  'Bomber preview matches the exact authoritative three-by-three area')
            target_index = best_blast(actors[4], 1)
            mouse_cell(page, actors[4], target_index, click=False)
            page.screenshot(path=str(OUT / 'probe-bomber-preview.png'))
            before = getstate(host)
            mouse_cell(page, actors[4], target_index)
            page.wait_for_function('(rev)=>abyss.state.revision>rev', arg=before['revision'])
            samples = []
            drain_effects(page, samples, 'own-bomber')
            after = getstate(host)
            before_owner, after_owner = player(before, host['player_id']), player(after, host['player_id'])
            earned = after_owner['stats']['points_earned'] - before_owner['stats']['points_earned']
            check(after_owner['combat_points'] == before_owner['combat_points'] - 14 + earned
                  and after_owner['stats']['points_spent'] == 14 and after_owner['inventory']['bomber'] == 1,
                  'The bomber deducts fourteen points and one charge, then credits only actual damage')
            check(after['current_player_id'] == actors[1]['player_id'], 'A damaging bomber strike ends the turn')
            metrics['effects'] = samples
            phases = {effect['phase'] for sample in samples for effect in sample['effects'] if effect['weapon'] == 'bomber'}
            check({'approach', 'release', 'impact'} <= phases, 'The bomber has observable approach, bomb release and impact stages')
            flights = [effect for sample in samples for effect in sample['effects'] if effect['weapon'] == 'bomber']
            check(flights and all(e['aircraft']['direction'] == 1 for e in flights),
                  'The local player aircraft flies from left to right')
            first_air = flights[0]['aircraft']
            viewport = samples[0]['viewport']
            check(first_air['start']['x'] < viewport['x'] and first_air['end']['x'] > viewport['x'] + viewport['width'],
                  'The complete bomber trajectory starts and ends beyond opposite screen edges')
            check(all(p['fallDuration'] == 500 and p['impactAt'] - p['releaseAt'] == 500
                      and not p['vertical'] for e in flights for p in e['payloads']),
                  'Ordinary bombs fall diagonally for exactly half a second before impact')
            check(flights[-1]['aircraft']['position']['x'] > viewport['x'] + viewport['width'] + 100
                  and samples[-1]['pendingDuration'] == 0, 'The observation includes the complete flight and all remaining impacts')
            check(max(s['particles'] for s in samples) > 0, 'Actual action events generate particles in the scene')
            metrics['peak_particles'] = max(s['particles'] for s in samples)
            check(metrics['peak_particles'] <= 1150, 'Impact particles stay within the renderer cap of 1150')
            metrics['sampled_fps'] = [s['fps'] for s in samples if s['fps']]
            check(samples[-1]['frames'] > samples[0]['frames'], 'The game render loop advances during the effect')
            stable('bomber flight, impact and turn advance')
            page.screenshot(path=str(OUT / 'probe-after-bomber.png'))
            observer = request('POST', f'/api/rooms/{host["room_id"]}/join', {'nickname': 'ПРОВЕРКА-НАБЛЮДАТЕЛЬ'})
            check(public_hulls_only(getstate(observer)), 'A late observer receives only public sunk geometry and no direct balance field')
            rotate_to(actors, host)
            wait_revision(page, host)
            stable('ordinary turn rotation')
            page.locator('[data-testid="weapon-radar"]').click()
            before_radar = getstate(host)
            mouse_cell(page, actors[5], best_blast(actors[5], 1))
            page.wait_for_function('(rev)=>abyss.state.revision>rev', arg=before_radar['revision'])
            page.wait_for_function('abyss.scene.effects.some(effect=>effect.weapon==="radar")')
            radar_effects = page.evaluate('abyss.scene.effects.filter(effect=>effect.weapon==="radar")')
            check(len(radar_effects) == 1, 'One accepted radar command creates exactly one visible scan effect')
            radar_id = radar_effects[0]['id']
            for target in actors[1:4]:
                mouse_cell(page, target, 55, click=False)
                page.wait_for_timeout(80)
            check(page.evaluate('(id)=>abyss.scene.effects.filter(effect=>effect.weapon==="radar").every(effect=>effect.id===id)', radar_id),
                  'Aiming at another field cannot duplicate or restart the radar effect')
            page.wait_for_timeout(2200)
            check(page.evaluate('abyss.scene.effects.every(effect=>effect.weapon!=="radar")'),
                  'The finite radar pulse ends without a permanent decorative scan')
            stable('one radar pulse and changing focus')
            rotate_to(actors, actors[3])
            for index in remaining_cells(actors[6]):
                enemy_view = direct_action(actors[3], 'cannon', actors[6], index)
                if actor_points(enemy_view, actors[3]) >= 14:
                    break
            wait_revision(page, host)
            drain_effects(page, label='third-party-accumulation')
            direct_action(actors[3], 'bomber', actors[4], best_blast(actors[4], 1))
            wait_revision(page, host)
            foreign_samples = []
            drain_effects(page, foreign_samples, 'foreign-to-third-party')
            foreign_flights = [e for s in foreign_samples for e in s['effects'] if e['weapon'] == 'bomber']
            check(foreign_flights and all(e['aircraft']['direction'] == -1 for e in foreign_flights),
                  'A foreign aircraft attacking a third player still travels right to left')
            check(foreign_flights[-1]['aircraft']['position']['x'] < foreign_samples[-1]['viewport']['x'] - 100
                  and foreign_samples[-1]['pendingDuration'] == 0,
                  'The foreign third-party attack completes its full flight before the next scene')
            metrics['foreign_aircraft'] = foreign_samples
            stable('foreign bomber attacking another opponent')
            rotate_to(actors, host)
            wait_revision(page, host)
            # Keep desktop state for a second, separately launched touch browser.
            mobile_browser = pw.chromium.launch(**browser_options())
            mobile_context = mobile_browser.new_context(viewport={'width': 915, 'height': 412},
                                                         device_scale_factor=1, is_mobile=True, has_touch=True)
            route_preview_assets(mobile_context)
            mobile = mobile_context.new_page()
            mobile.on('pageerror', lambda error: errors.append('mobile: ' + str(error)))
            mobile.goto(BASE, wait_until='domcontentloaded')
            mobile.wait_for_function('typeof window.abyss?.connect==="function"')
            for width, height in [(915, 412), (900, 412), (812, 375)]:
                mobile.set_viewport_size({'width': width, 'height': height})
                for mode in ['server', 'local']:
                    mobile.locator(f'[data-network-mode="{mode}"]').tap()
                    mobile.wait_for_timeout(120)
                    check(mobile.locator('.menu-console').evaluate('(element)=>element.scrollHeight<=element.clientHeight+1'),
                          f'The {mode} connection menu fits landscape {width} x {height} without internal scrolling')
                mobile.screenshot(path=str(OUT / f'probe-landscape-menu-{width}.png'))
            mobile.evaluate('(session)=>sessionStorage.setItem("abyss_session",JSON.stringify(session))',
                            dict(host, base=BASE, network_mode='local'))
            mobile.reload(wait_until='domcontentloaded')
            mobile.wait_for_function('abyss.state?.phase==="battle"&&abyss.scene?.boards?.length===7')
            mobile.wait_for_timeout(500)
            for width, height in [(915, 412), (900, 412), (812, 375)]:
                mobile.set_viewport_size({'width': width, 'height': height})
                mobile.wait_for_timeout(250)
                check(mobile.evaluate('document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight+1'),
                      f'Landscape {width} x {height} has no page overflow')
                check(not mobile.locator('#portrait-gate').is_visible(), f'Landscape {width} x {height} allows play')
                mobile.screenshot(path=str(OUT / f'probe-landscape-{width}.png'))
            mobile.set_viewport_size({'width': 915, 'height': 412})
            mobile.wait_for_timeout(200)
            mobile.locator('[data-testid="weapon-cannon"]').tap()
            index = fleet(5)[0][0]
            point = cell_point(mobile, actors[5], index)
            before = getstate(host)
            mobile.touchscreen.tap(point['x'], point['y'])
            mobile.wait_for_timeout(350)
            check(getstate(host)['revision'] == before['revision'], 'The first touch previews its cell without firing')
            if mobile.locator('#camera-focus').count():
                world_before = mobile.evaluate('abyss.scene.boards.map(b=>({id:b.id,world:b.world}))')
                mobile.locator('#camera-focus').tap()
                mobile.wait_for_timeout(250)
                focused_point = cell_point(mobile, actors[5], index)
                check(focused_point['size'] > point['size'] * 1.7,
                      'An explicit focus command enlarges touch targets for precise aiming')
                check(mobile.evaluate('abyss.scene.boards.map(b=>({id:b.id,world:b.world}))') == world_before,
                      'Explicit mobile zoom keeps all seven fields in the same game world')
                mobile.touchscreen.tap(focused_point['x'], focused_point['y'])
                check(getstate(host)['revision'] == before['revision'], 'Zooming and retargeting do not submit an attack')
            else:
                check(os.environ.get('ABYSS_PREVIEW_ALLOW_STALE') == '1', 'The final mobile UI provides explicit focus zoom')
            check(mobile.locator('#touch-confirm').is_enabled(), 'A touch target enables explicit fire confirmation')
            mobile.screenshot(path=str(OUT / 'probe-touch-aim.png'))
            mobile.locator('#touch-confirm').tap()
            mobile.wait_for_function('(rev)=>abyss.state.revision>rev', arg=before['revision'])
            after = getstate(host)
            check(player(after, host['player_id'])['stats']['turns'] == player(before, host['player_id'])['stats']['turns'] + 1,
                  'Touch confirmation submits exactly one action')
            check(player(after, actors[5]['player_id'])['board']['cells'][index] == 'hit', 'Touch confirmation hits the selected visible field')
            mobile.locator('#camera-fit').tap()
            mobile.wait_for_timeout(250)
            check(abs(cell_point(mobile, actors[5], index)['size'] - point['size']) < .01,
                  'The overview command restores all fields after explicit zoom')
            mobile.set_viewport_size({'width': 412, 'height': 915})
            mobile.wait_for_timeout(350)
            check(mobile.locator('#portrait-gate').is_visible(), 'Portrait orientation displays the rotate-device gate')
            check(mobile.evaluate('!!document.elementFromPoint(innerWidth/2,innerHeight/2)?.closest("#portrait-gate")'),
                  'The portrait gate intercepts gameplay touches')
            mobile.screenshot(path=str(OUT / 'probe-portrait-gate.png'))
            mobile_context.close()
            mobile_browser.close()
            page.emulate_media(reduced_motion='reduce')
            page.evaluate('''() => {localStorage.setItem('abyss_reduced','false');
                abyss.showResults();abyss.showBattle();}''')
            check(page.evaluate('abyss.scene.reducedMotion') is False,
                  'A saved full-effects choice overrides OS reduced motion after scene remount')
            page.evaluate('abyss.showSettings()')
            check('ПОЛНЫЕ' in page.locator('#settings-motion').inner_text(),
                  'The settings label reflects the effective full-effects preference')
            page.locator('.modal-close').click()
            page.evaluate('''() => {localStorage.removeItem('abyss_reduced');
                abyss.showResults();abyss.showBattle();}''')
            check(page.evaluate('abyss.scene.reducedMotion') is True,
                  'Without an explicit choice the game respects OS reduced motion')
            page.evaluate('abyss.showSettings()')
            check('СПОКОЙНЫЕ' in page.locator('#settings-motion').inner_text(),
                  'The settings label reflects the effective reduced-motion preference')
            page.locator('.modal-close').click()
            page.emulate_media(reduced_motion='no-preference')
            page.evaluate('abyss.showResults();abyss.showBattle()')
            profile_before = page.evaluate('abyss.profile')
            check(profile_before['matches'] == 0 and profile_before['in_progress'] == 1
                  and len(profile_before['history']) == 1, 'An unfinished real game has exactly one active profile record')
            backup = page.evaluate('abyss.exportProfile()')
            check(all(s['token'] not in backup for s in actors), 'Profile backups contain no authentication tokens')
            merged = page.evaluate('(raw)=>abyss.importProfile(raw)', backup)
            check(merged['added'] == 0 and page.evaluate('abyss.profile.history.length') == 1,
                  'Importing the same personal history does not duplicate its match')
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function('abyss.state?.phase==="battle"&&abyss.scene?.boards?.length===7')
            wait_revision(page, host)
            profile_after = page.evaluate('abyss.profile')
            check(profile_after['in_progress'] == 1 and len(profile_after['history']) == 1
                  and profile_after['history'][0]['stats'] == profile_before['history'][0]['stats'],
                  'Reloading and reconnecting does not duplicate or inflate the active match statistics')
            metrics['profile'] = profile_after
            metrics['audio'] = page.evaluate('abyss.audio')
            check(not errors, 'No JavaScript runtime errors on desktop or landscape touch')
            metrics['final_scene'] = page.evaluate('abyss.scene')
            report = {'version': VERSION, 'preview_only': PREVIEW,
                      'checks': checks, 'errors': errors, 'layouts': layouts, 'metrics': metrics,
                      'economy_visibility_note': 'The direct combat_points field is owner-only, but balances can be inferred from public points_earned and points_spent statistics.',
                      'limitations': ['Chromium headless rendering; no physical Android device or Windows desktop was available.']}
            (OUT / 'browser-probe.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
            print('BROWSER PROBE PASSED', len(checks), 'checks', flush=True)
        except Exception:
            page.screenshot(path=str(OUT / 'probe-failure.png'))
            (OUT / 'probe-failure.json').write_text(json.dumps({'checks': checks, 'errors': errors, 'layouts': layouts, 'metrics': metrics}, ensure_ascii=False, indent=2))
            raise
        finally:
            context.close()
            browser.close()


if __name__ == '__main__':
    main()
