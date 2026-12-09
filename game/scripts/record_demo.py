#!/usr/bin/env python3
"""Record real v0.4.1 desktop gameplay from seven authenticated player sessions.

Only ordinary HTTP actions and actual scene pointer input change the game.
The edit omits repetitive point accumulation/closing salvos and preserves all
shown effects at normal speed. Mobile checks belong to browser_probe.py.
"""
import base64
import hashlib
import json
import os
import threading
import time
import urllib.request

from playwright.sync_api import sync_playwright
import demo_support
from demo_support import (ROOT, OUT, BASE, VERSION, RunningServer, browser_options,
                          setup_match, endpoint, getstate, player, direct_action,
                          rotate_to, public_hulls_only, fleet, footprint, best_blast,
                          remaining_cells, request, wait_revision, mouse_cell,
                          cell_point, LAYOUT_JS, ApiError, route_preview_assets,
                          static_assets, drain_effects, EFFECT_SNAPSHOT_JS,
                          wait_audio_loaded, exercise_camera)

assertions, scenes, errors, segments = [], [], [], []
metrics = {'layouts': [], 'economy': [], 'effect_samples': [], 'previews': [],
           'cannon_origins': [], 'actual_audio_segments': [], 'cell_audio': [], 'peer_latency_samples': []}
PREVIEW = os.environ.get('ABYSS_PREVIEW_ALLOW_STALE') == '1'
if PREVIEW:
    OUT = ROOT / 'artifacts' / 'recording-v041-preview'
    demo_support.OUT = OUT


def check(condition, message):
    assert condition, message
    assertions.append(message)
    print('PASS', message, flush=True)


def main():
    with RunningServer('recording') as server, sync_playwright() as pw:
        check(PREVIEW or server.health['version'] == VERSION, 'The recorded Rust server reports v0.4.1')
        metrics['server_binary_sha256'] = server.binary_sha256
        metrics['embedded_assets'] = {}
        for path in static_assets():
            relative = path.relative_to(ROOT / 'web').as_posix()
            with urllib.request.urlopen(BASE + '/' + relative, timeout=5) as response:
                served = response.read()
            if PREVIEW:
                print('PREVIEW ASSET', relative, 'matches current source:', served == path.read_bytes(), flush=True)
            else:
                check(served == path.read_bytes(), 'Recording uses the current embedded ' + relative)
            metrics['embedded_assets'][relative] = hashlib.sha256(path.read_bytes() if PREVIEW else served).hexdigest()
        browser = pw.chromium.launch(**browser_options())
        context = browser.new_context(viewport={'width': 1600, 'height': 1000}, device_scale_factor=1,
                                      record_video_dir=str(OUT / 'raw'),
                                      record_video_size={'width': 1600, 'height': 1000})
        route_preview_assets(context)
        context.add_init_script(path=str(ROOT / 'scripts' / 'capture_audio.js'))
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        start = time.monotonic()
        telemetry_stop = threading.Event()
        telemetry_worker = None

        def stop_peer_telemetry():
            telemetry_stop.set()
            if telemetry_worker is not None:
                telemetry_worker.join(timeout=3)
        try:
            page.goto(BASE, wait_until='domcontentloaded')
            page.wait_for_function('typeof window.abyss?.connect==="function"')
            clock_before = time.monotonic()
            performance_seconds = page.evaluate('performance.now()/1000')
            page_clock_offset = (clock_before + time.monotonic()) / 2 - start - performance_seconds

            def pause(ms=800):
                page.wait_for_timeout(ms)

            def timestamp():
                return round(time.monotonic() - start, 3)

            def scene(name, text):
                scenes.append({'name': name, 't': timestamp(), 'caption': text})
                print('SCENE', name, flush=True)

            def begin_segment(name):
                segment = {'name': name, 'start': timestamp()}
                segments.append(segment)
                return segment

            def end_segment(segment):
                segment['end'] = timestamp()

            def flush_actual_audio(label):
                captured = page.evaluate('window.__finishActualAudioCapture()')
                check(len(captured) == 1 and captured[0]['bytes'] > 1000,
                      'Actual game audio is captured without replacement sounds: ' + label)
                audio = captured[0]
                audio_path = OUT / f'actual-game-audio-{label}.webm'
                audio_path.write_bytes(base64.b64decode(audio.pop('base64')))
                audio['path'] = str(audio_path)
                audio['raw_video_start_seconds'] = page_clock_offset + audio.pop('startedAt')
                metrics['actual_audio_segments'].append(audio)

            def observe_effects(label, min_ms=180):
                samples = []
                capture_start = time.monotonic() - start
                drain_effects(page, samples, label, min_ms=min_ms)
                metrics['effect_samples'].extend({'weapon': label, 't': round(capture_start + s['t'] / 1000, 3), 'scene': s} for s in samples)
                return samples

            def check_flight(samples, weapon, direction, interrupted=False):
                effects = [e for s in samples for e in s['effects'] if e['weapon'] == weapon]
                check(effects and all(e['aircraft']['direction'] == direction for e in effects),
                      f'{weapon}: aircraft direction follows the viewing player identity ({direction})')
                air = effects[0]['aircraft']
                viewport = samples[0]['viewport']
                check(min(air['start']['x'], air['end']['x']) < viewport['x']
                      and max(air['start']['x'], air['end']['x']) > viewport['x'] + viewport['width'],
                      f'{weapon}: the flight crosses the full visible scene')
                check(all((b['aircraft']['position']['x'] - a['aircraft']['position']['x']) * direction >= -.1
                          for a, b in zip(effects, effects[1:])), f'{weapon}: the trajectory moves continuously in one direction')
                if not interrupted:
                    last_x = effects[-1]['aircraft']['position']['x']
                    offscreen = last_x > viewport['x'] + viewport['width'] + 100 if direction == 1 else last_x < viewport['x'] - 100
                    check(offscreen and samples[-1]['pendingDuration'] == 0,
                          f'{weapon}: the recording retains the full flight through its offscreen exit')
                if weapon in ['bomber', 'fighter'] and not interrupted:
                    check(all(p['fallDuration'] == 500 and p['impactAt'] - p['releaseAt'] == 500
                              and not p['vertical'] for e in effects for p in e['payloads']),
                          'Ordinary bomber payloads fall diagonally for exactly half a second')
                if weapon == 'nuke':
                    check(all(p['fallDuration'] == 1500 and not p['vertical'] and p['detonateAt'] - p['impactAt'] == 320
                              for e in effects for p in e['payloads']),
                          'The nuclear bomb falls diagonally for one and a half seconds, then depresses water before detonation')
                    check(any(e['phase'] == 'water-impact' for e in effects), 'The nuclear water collision is visible before the blast')
                return effects

            menus = begin_segment('game-menus')
            scene('game-menu', 'ABYSS FLEET 0.4.1 / Общий сервер и локальная сеть. Тренировка запускается отдельно.')
            page.screenshot(path=str(OUT / '01-game-menu.png'))
            pause(1200)
            check(page.locator('#server-address').count() == 0
                  and '51.195.41.181' not in page.locator('body').inner_text(),
                  'Official mode hides the configured VPS address and exposes only connection status')
            check(page.locator('[data-testid="server-status"]').count() == 1,
                  'The recorded menu contains the actual server availability indicator')
            page.locator('#menu-settings').click()
            scene('sound-mixer', 'Океан на 5%. Отдельные уровни эффектов, океана и музыки сохраняются на устройстве.')
            check(page.locator('input[data-audio-channel]').count() == 4, 'The recorded settings expose all four volume channels')
            wait_audio_loaded(page)
            check(page.evaluate('abyss.audio.settings.ambience===0.05&&abyss.audio.settingsVersion===2'),
                  'The recording uses the new five-percent ocean default')
            pause(1800)
            page.locator('.modal-close').click()
            page.locator('[data-network-mode="local"]').click()
            # Use the actual connection and room controls, not a fictional menu overlay.
            page.locator('[data-testid="server-address"]').fill('127.0.0.1:8787')
            page.locator('[data-testid="connect-nickname"]').fill('КАПИТАН')
            page.locator('[data-testid="connect-server"]').click()
            page.wait_for_selector('#new-operation')
            page.locator('#new-operation').click()
            page.wait_for_selector('[data-testid="room-name"]')
            page.locator('[data-testid="room-name"]').fill('Операция «Архипелаг»')
            page.locator('[data-testid="bot-count"]').fill('0')
            page.locator('[data-testid="create-room"]').click()
            page.wait_for_function('abyss.state?.phase==="lobby"')
            host = json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'))
            actors = setup_match(host=host)

            def measure_peer_latency():
                while not telemetry_stop.is_set():
                    for actor in actors[1:]:
                        if telemetry_stop.is_set():
                            break
                        measured_at = time.perf_counter()
                        try:
                            getstate(actor)
                            elapsed = (time.perf_counter() - measured_at) * 1000
                            accepted = endpoint(actor, 'latency', {'rtt_ms': elapsed})
                            metrics['peer_latency_samples'].append({'player_id': actor['player_id'],
                                'measured_rtt_ms': round(elapsed, 3), 'accepted_ping_ms': accepted['ping_ms']})
                        except (OSError, ApiError) as error:
                            metrics['peer_latency_samples'].append({'player_id': actor['player_id'], 'error': type(error).__name__})
                    telemetry_stop.wait(5.2)

            telemetry_worker = threading.Thread(target=measure_peer_latency, daemon=True)
            telemetry_worker.start()
            wait_revision(page, host)
            scene('deployment', 'Семь капитанов в одной комнате. Каждый видит только собственный живой флот.')
            page.screenshot(path=str(OUT / '02-deployment.png'))
            pause(1400)
            page.locator('[data-testid="start-battle"]').click()
            page.wait_for_function('abyss.state?.phase==="battle"&&abyss.scene?.boards?.length===7')
            pause(700)
            end_segment(menus)
            check(len({session['token'] for session in actors}) == 7,
                  'The match has seven independent authenticated player sessions')
            check(len(getstate(host)['players']) == 7, 'Seven actual fleets participate in the server match')
            baseline = page.evaluate(LAYOUT_JS)
            metrics['models3d'] = page.evaluate('abyss.models3d')
            check(metrics['models3d']['triangles'] > 0
                  and metrics['models3d']['gpuDraws'] + metrics['models3d']['softwareDraws'] > 0,
                  'The actual recorded game draws real three-dimensional triangle models')

            def stable(label):
                layout = page.evaluate(LAYOUT_JS)
                metrics['layouts'].append({'label': label, 'layout': layout})
                check(layout == baseline, 'All board and camera positions remain fixed: ' + label)

            def sync():
                return wait_revision(page, host)

            def choose(weapon):
                sync()
                page.locator(f'[data-testid="weapon-{weapon}"]').click()

            def cannon(target, index, wait=800, edge=False):
                choose('cannon')
                before = getstate(host)
                mouse_cell(page, target, index, edge=edge)
                page.wait_for_function('(rev)=>abyss.state.revision>rev', arg=before['revision'])
                origin = page.evaluate('abyss.scene?.effects.filter(e=>e.weapon==="cannon").at(-1)?.cannonOrigin')
                check(origin and origin['kind'] == 'own_ship'
                      and sorted(origin['shipCells']) in [sorted(s['cells']) for s in player(before, host['player_id'])['board']['ships'] if not s['sunk']],
                      'A recorded cannon shot launches from a living own ship')
                metrics['cannon_origins'].append(origin)
                pause(wait)
                return getstate(host)

            def return_to_host(visible=False):
                state = rotate_to(actors, host, delay=.35 if visible else .02,
                                  callback=(lambda _: sync()) if visible else None)
                sync()
                pause(250)
                return state

            def points():
                return player(getstate(host), host['player_id'])['combat_points']

            def paid(weapon, target, index, wait=180):
                choose(weapon)
                before = getstate(host)
                audio_before = page.evaluate('abyss.audio')
                mouse_cell(page, target, index, click=False)
                pause(120)
                x, y = index % 10, index // 10
                if weapon == 'torpedo':
                    expected_preview = [y * 10 + xx for xx in range(10)]
                elif weapon == 'fighter':
                    expected_preview = sorted(yy * 10 + xx for xx, yy in
                                              [(x, y), (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)]
                                              if 0 <= xx < 10 and 0 <= yy < 10)
                else:
                    expected_preview = footprint(index, 2 if weapon == 'nuke' else
                                                 1 if weapon in ['bomber', 'radar'] else 0)
                visible_preview = sorted(page.evaluate('abyss.scene.previewCells'))
                check(visible_preview == expected_preview, weapon + ': the visible aim mask matches its real footprint')
                metrics['previews'].append({'weapon': weapon, 'index': index, 'cells': visible_preview})
                mouse_cell(page, target, index)
                page.wait_for_function('(rev)=>abyss.state.revision>rev', arg=before['revision'])
                if weapon == 'nuke':
                    check(page.locator('#confirm-nuke').count() == 0 and page.locator('.modal-backdrop').count() == 0,
                          'The selected nuclear strike launches directly without an extra confirmation modal')
                samples = observe_effects(weapon, min_ms=wait)
                if weapon in ['bomber', 'fighter', 'nuke']:
                    check_flight(samples, weapon, 1)
                after = getstate(host)
                if weapon in ['bomber', 'fighter', 'torpedo', 'nuke']:
                    audio_after = page.evaluate('abyss.audio')
                    event = next(e for e in reversed(after['events'])
                                 if e['actor_id'] == host['player_id'] and e['target_id'] == target['player_id']
                                 and e['weapon'] == weapon and e['kind'] == 'attack')
                    entries = [e for e in audio_after['recentEffects']
                               if str(e.get('eventId')) == str(event['id']) and e['name'] in ['hit', 'miss']]
                    check(len(entries) == len(event['cells'])
                          and len({e['cellIndex'] for e in entries}) == len(event['cells']),
                          weapon + ': exactly one distinct audible impact is accepted for every affected cell')
                    check(audio_after['impactCounts']['total'] - audio_before['impactCounts']['total'] == len(event['cells']),
                          weapon + ': no cell impact sound is skipped or duplicated')
                    metrics['cell_audio'].append({'weapon': weapon, 'event_id': event['id'],
                                                   'expected_cells': event['cells'], 'effects': entries})
                    if weapon == 'torpedo':
                        travel = [e for e in audio_after['recentEffects']
                                  if str(e.get('eventId')) == str(event['id']) and e['name'] == 'torpedo']
                        check(len(travel) == 1 and travel[0]['duration'] > 1
                              and travel[0]['pan'] != travel[0]['toPan'],
                              'The torpedo has one continuous spatial underwater travel sound')
                    if weapon == 'nuke':
                        blasts = [e for e in audio_after['recentEffects']
                                  if str(e.get('eventId')) == str(event['id']) and e['name'] == 'nuke']
                        check(len(blasts) == 1,
                              'The nuclear blast has one base sound plus distinct cell impacts, not repeated full blasts')
                before_p, after_p = player(before, host['player_id']), player(after, host['player_id'])
                cost = before['economy']['costs'][weapon]
                earned = after_p['stats']['points_earned'] - before_p['stats']['points_earned']
                check(after_p['combat_points'] == before_p['combat_points'] - cost + earned,
                      f'{weapon}: authoritative price is deducted and only real damage is rewarded')
                check(after_p['inventory'][weapon] == before_p['inventory'][weapon] - 1,
                      f'{weapon}: exactly one lifetime charge is spent')
                check(after['current_player_id'] != host['player_id'], f'{weapon}: the special ends the turn')
                metrics['economy'].append({'weapon': weapon, 'before': before_p['combat_points'],
                                           'price': cost, 'earned': earned,
                                           'after': after_p['combat_points'], 'stock': after_p['inventory'][weapon]})
                stable(weapon + ' animation and turn advance')
                return after

            first = begin_segment('opening-and-economy')
            scene('all-fields', 'Шесть противников и свой флот на одной карте. Наведи прицел на любое поле.')
            stable('initial overview')
            page.screenshot(path=str(OUT / '03-seven-active-fields.png'))
            for i, target in enumerate(actors[1:]):
                mouse_cell(page, target, 44 + i, click=False)
                pause(300)
            pause(700)
            check(points() == 0, 'The visible player starts with zero combat points')
            check(page.locator('[data-testid="weapon-bomber"]').is_disabled(),
                  'The bomber starts locked by its fourteen-point price')
            scene('sound-miss', 'Промах: отдельный всплеск воды. Океан остаётся тихим фоном.')
            occupied = {cell for ship in fleet(1) for cell in ship}
            miss_index = next(i for i in [55, 54, 56] + list(range(100)) if i not in occupied)
            state = cannon(actors[1], miss_index, 1800)
            check(state['current_player_id'] != host['player_id'], 'The sound comparison uses a genuine cannon miss')
            return_to_host()
            scene('sound-hit', 'Попадание: удар в металлический корпус. Звук отличается от всплеска при промахе.')
            state = cannon(actors[1], fleet(1)[0][0], wait=1900, edge=True)
            check(player(state, actors[1]['player_id'])['board']['ships'] == [],
                  'The first wound reveals a hit without revealing the enemy hull')
            scene('earn-points', 'Орудие стреляет с разных живых кораблей. Очки для авиации заработаны настоящими попаданиями.')
            state = cannon(actors[2], fleet(2)[1][0])
            check(state['current_player_id'] == host['player_id'],
                  'A direct cannon shot at another visible field preserves the combo')
            for index in fleet(1)[0][1:]:
                state = cannon(actors[1], index)
            scene('burning-hull', 'Только уничтоженный корабль раскрывает корпус. На обломках остаются огонь и дым.')
            check(len(player(state, actors[1]['player_id'])['board']['ships']) == 1,
                  'The exact fully sunk hull is public after the final hit')
            pause(2000)
            page.screenshot(path=str(OUT / '04-persistent-burning-hull.png'))
            scene('manual-camera', '3D-модели крупным планом. Колесо - масштаб, перетаскивание - карта, F - все поля.')
            metrics['manual_camera'] = exercise_camera(page, host, host, check, visible=True, index=0)
            scene('further-earned-points', 'Продолжаем ту же партию. За попадания и потопления начисляются боевые очки.')
            for index in fleet(2)[1][1:]:
                state = cannon(actors[2], index)
            state = cannon(actors[3], next(ship[0] for ship in fleet(3) if len(ship) == 1))
            check(points() == 14, 'Eight fresh deck hits and three sunk ships earn exactly fourteen points')
            check(len({tuple(origin['shipCells']) for origin in metrics['cannon_origins']}) > 1,
                  'Successive own cannon launches visibly use different living ships')
            check(page.evaluate('abyss.scene.burningShips') >= 3, 'Three destroyed hulls have persistent burning effects')
            stable('cross-field cannon combo and three sinkings')
            scene('bomber-preview', 'Накоплено 14 очков. Наведение показывает точную область бомбового удара.')
            choose('bomber')
            mouse_cell(page, actors[4], 0, click=False)
            pause(500)
            check(sorted(page.evaluate('abyss.scene.previewCells')) == [0, 1, 10, 11],
                  'The bomber aim mask clips to the board boundary')
            bomber_index = best_blast(actors[4], 1)
            mouse_cell(page, actors[4], bomber_index, click=False)
            pause(1100)
            page.screenshot(path=str(OUT / '05-bomber-footprint.png'))
            scene('bomber', 'Бомбы падают по диагонали за 0,5 секунды. На каждую клетку приходится свой звук удара.')
            paid('bomber', actors[4], bomber_index)
            page.screenshot(path=str(OUT / '06-after-bombing.png'))
            check(points() < 14, 'Damage rewards from this bombing do not fund an immediate second bomber')
            scene('turn-rotation', 'Спецоружие завершает ход. Поля остаются на своих местах при смене игроков.')
            return_to_host(visible=True)
            pause(700)
            scene('radar', 'Радар: -5 очков. Один импульс после команды; разведданные доступны только владельцу.')
            paid('radar', actors[5], best_blast(actors[5], 1), 1900)
            check(any(cell == 'contact' for cell in player(getstate(host), actors[5]['player_id'])['board']['cells']),
                  'The real radar finds private contacts')
            watcher = request('POST', f'/api/rooms/{host["room_id"]}/join', {'nickname': 'НАБЛЮДАТЕЛЬ'})
            check(public_hulls_only(getstate(watcher)), 'A late observer receives no live hulls, inventory, direct balance field or private radar contacts')
            pause(900)
            end_segment(first)

            # Ordinary accumulation is omitted from the final cut. Leave one deck
            # on the first enemy for an on-screen elimination + cross-field combo.
            return_to_host()
            for index in remaining_cells(actors[2]):
                direct_action(host, 'cannon', actors[2], index)
                pause(90)
            first_remaining = remaining_cells(actors[1])
            for index in first_remaining[:-1]:
                direct_action(host, 'cannon', actors[1], index)
                pause(90)
            sync()
            observe_effects('omitted-accumulation')
            second = begin_segment('elimination-and-weapons')
            scene('later-same-match', 'Позже в том же матче: очки накоплены обычными попаданиями. Обломки остаются на карте.')
            pause(2200)
            scene('elimination-combo', 'Последний корабль противника уничтожен. Комбо орудия продолжается на другом поле.')
            state = cannon(actors[1], first_remaining[-1], 1200)
            check(not player(state, actors[1]['player_id'])['alive'] and state['current_player_id'] == host['player_id'],
                  'A fleet elimination by ordinary cannon keeps the active player')
            check(len(page.evaluate('abyss.scene.boards')) == 7, 'Defeated fleets remain in their original places on the map')
            defeated = getstate(actors[1])
            check(defeated['role'] == 'spectator' and public_hulls_only(defeated),
                  'The defeated captain becomes an observer with public-only state')
            fresh = remaining_cells(actors[3])[0]
            state = cannon(actors[3], fresh, 1000)
            check(state['current_player_id'] == host['player_id'], 'The retained combo attacks a different visible fleet directly')
            stable('elimination and another target')
            page.screenshot(path=str(OUT / '07-fleet-eliminated-stable-map.png'))
            pause(1400)
            scene('torpedo', 'Торпеда слышна во время движения под водой. Каждая клетка ряда звучит отдельно.')
            target = actors[4]
            remaining = remaining_cells(target)
            row = max(range(10), key=lambda y: sum(index // 10 == y for index in remaining))
            paid('torpedo', target, row * 10 + 5)
            return_to_host()
            scene('fighter', 'Штурмовик: -10 очков. Прицел показывает крест из пяти клеток.')
            remaining = set(remaining_cells(actors[5]))
            def cross(index):
                x, y = index % 10, index // 10
                return {yy * 10 + xx for xx, yy in [(x, y), (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)]
                        if 0 <= xx < 10 and 0 <= yy < 10}
            index = max(range(100), key=lambda cell: len(remaining & cross(cell)))
            paid('fighter', actors[5], index)
            end_segment(second)

            # A different authenticated captain earns a bomber through real hits.
            check(getstate(host)['current_player_id'] == actors[3]['player_id'],
                  'The first incoming raid follows the authoritative living-player order')
            for index in remaining_cells(actors[5]):
                view = direct_action(actors[3], 'cannon', actors[5], index)
                pause(90)
                if player(view, actors[3]['player_id'])['combat_points'] >= 14:
                    break
            check(player(getstate(actors[3]), actors[3]['player_id'])['combat_points'] >= 14,
                  'The incoming captain genuinely earns the first bomber price')
            sync()
            observe_effects('omitted-opponent-accumulation')
            incoming_segment = begin_segment('incoming-flight-and-defenses')
            scene('incoming-flight', 'Чужая авиация летит справа налево. Бомбы движутся по диагонали и падают за 0,5 секунды.')
            before_incoming = getstate(host)
            enemy_before = player(getstate(actors[3]), actors[3]['player_id'])
            direct_action(actors[3], 'bomber', host, 11)
            sync()
            incoming = observe_effects('incoming-bomber')
            check_flight(incoming, 'bomber', -1)
            enemy_after = player(getstate(actors[3]), actors[3]['player_id'])
            incoming_reward = enemy_after['stats']['points_earned'] - enemy_before['stats']['points_earned']
            check(enemy_after['combat_points'] == enemy_before['combat_points'] - 14 + incoming_reward
                  and enemy_after['inventory']['bomber'] == 1,
                  'The full incoming raid spends fourteen real enemy points and the first of two charges')
            check(player(getstate(host), host['player_id'])['remaining_decks'] < player(before_incoming, host['player_id'])['remaining_decks'],
                  'The incoming bomber damages the real own fleet at its payload impacts')
            page.screenshot(path=str(OUT / '08-incoming-raid.png'))
            return_to_host()
            scene('mine', 'Мина: -4 очка. Установка на своём поле; попадание врага вызывает ответный взрыв.')
            own_cells = player(getstate(host), host['player_id'])['board']['cells']
            enemy_cells = set(remaining_cells(actors[3]))
            candidates = [i for i, cell in enumerate(own_cells) if cell == 'unknown']
            mine_index = max(candidates, key=lambda cell: len(enemy_cells.intersection(footprint(cell, 1))))
            paid('mine', host, mine_index)
            check(getstate(host)['current_player_id'] == actors[3]['player_id'], 'The next living opponent receives the turn')
            direct_action(actors[3], 'cannon', host, mine_index)
            sync()
            mine_samples = observe_effects('mine-counterstrike')
            mine_effects = [e for s in mine_samples for e in s['effects'] if e.get('causedBy')]
            check(mine_effects, 'The defensive mine response is linked to the real triggering impact')
            check(player(getstate(host), host['player_id'])['stats']['mines_triggered'] == 1,
                  'An actual enemy shot detonates the purchased mine and triggers its counterstrike')
            page.screenshot(path=str(OUT / '08-mine-counterstrike.png'))
            return_to_host()
            scene('aa-deployment', 'ПВО: -4 очка. Защита размещается на свободной клетке своего поля.')
            own_cells = player(getstate(host), host['player_id'])['board']['cells']
            aa_index = next(i for i in [55, 56, 65, 66] + list(range(100)) if own_cells[i] == 'unknown')
            paid('aa', host, aa_index)
            end_segment(incoming_segment)

            # Another real player earns the price for a demonstration of interception.
            check(getstate(host)['current_player_id'] == actors[3]['player_id'], 'The interceptor setup follows the real turn order')
            enemy_budget = player(getstate(actors[3]), actors[3]['player_id'])['combat_points']
            for index in remaining_cells(actors[6]):
                view = direct_action(actors[3], 'cannon', actors[6], index)
                enemy_budget = player(view, actors[3]['player_id'])['combat_points']
                pause(90)
                if enemy_budget >= 14:
                    break
            check(enemy_budget >= 14, 'The attacking opponent earns the bomber price through genuine cannon hits')
            sync()
            observe_effects('omitted-second-enemy-accumulation')
            third = begin_segment('interception-and-nuke')
            scene('interception', 'ПВО перехватывает оплаченный налёт. Расход очков и боезапаса проверяет сервер.')
            before_aa = getstate(host)
            direct_action(actors[3], 'bomber', host, aa_index)
            sync()
            aa_samples = observe_effects('intercepted-bomber')
            check_flight(aa_samples, 'bomber', -1, interrupted=True)
            after_aa = getstate(host)
            check(player(after_aa, host['player_id'])['stats']['interceptions'] == 1,
                  'The real bomber is intercepted by the purchased AA defense')
            check(player(after_aa, host['player_id'])['remaining_decks'] == player(before_aa, host['player_id'])['remaining_decks'],
                  'An intercepted bomber causes no fleet damage')
            check(player(getstate(actors[3]), actors[3]['player_id'])['inventory']['bomber'] == 0,
                  'The enemy bomber cap is exhausted after exactly two accepted raids')
            return_to_host()
            check(getstate(host)['round'] >= 4 and points() >= 30, 'The nuclear strike is earned and its round-four gate is satisfied')
            scene('nuke-preview', 'Ядерный удар: -30 очков, один раз за матч. Выбираем клетку и запускаем одним нажатием.')
            choose('nuke')
            index = best_blast(actors[6], 2)
            mouse_cell(page, actors[6], index, click=False)
            pause(1400)
            page.screenshot(path=str(OUT / '09-nuclear-footprint.png'))
            scene('nuclear-strike', 'Ядерная бомба падает по диагонали за 1,5 секунды. Затем воронка, мягкая вспышка и волна.')
            paid('nuke', actors[6], index)
            check(player(getstate(host), host['player_id'])['inventory']['nuke'] == 0,
                  'The single nuclear charge is exhausted')
            page.screenshot(path=str(OUT / '10-after-nuclear-strike.png'))
            # Retain the genuine nuclear sound tail, not only its visual wave.
            page.wait_for_function('abyss.audio.voices===0', timeout=10000)
            pause(350)
            end_segment(third)

            # Close the same real game; omit the repetitive finishing salvo.
            return_to_host()
            final = getstate(host)
            last_target = next(target for target in reversed(actors[1:])
                               if player(final, target['player_id'])['alive'])
            winning_cell = None
            for target in actors[1:]:
                remaining = remaining_cells(target)
                if target is last_target:
                    winning_cell = remaining[-1]
                    remaining = remaining[:-1]
                for index in remaining:
                    final = direct_action(host, 'cannon', target, index)
                    pause(75)
            sync()
            observe_effects('omitted-finishing-salvo')
            last = begin_segment('victory-and-server-results')
            scene('last-fleet', 'Последний вражеский корабль. Побеждает единственный уцелевший флот.')
            mouse_cell(page, last_target, winning_cell, click=False)
            pause(900)
            final = cannon(last_target, winning_cell, 1000)
            check(final['phase'] == 'finished' and final['winner_id'] == host['player_id'],
                  'The recorded match reaches an actual server-computed victory')
            page.wait_for_selector('[data-testid="results-table"]', timeout=15000)
            pause(1000)
            scene('results', 'Итоги всех семи игроков. Лучшие показатели выделены; очки и расходы рассчитаны сервером.')
            check(page.locator('[data-testid="results-table"] tbody tr').count() == 7,
                  'The final statistics table contains every one of the seven players')
            check(page.locator('[data-testid="results-table"] .best').count() > 0,
                  'Best statistics are visibly highlighted in the actual game table')
            page.screenshot(path=str(OUT / '11-results-seven-players.png'))
            pause(4200)
            end_segment(last)
            profile_before = page.evaluate('abyss.profile')
            host_stats = player(final, host['player_id'])['stats']
            check(profile_before['matches'] == 1 and profile_before['wins'] == 1
                  and len(profile_before['history']) == 1 and profile_before['history'][0]['result'] == 'won',
                  'The actual server victory is saved exactly once in the personal profile')
            check(all(profile_before[key] == host_stats[key] for key in ['shots', 'hits', 'sunk', 'kills', 'points_earned', 'points_spent']),
                  'Personal profile totals match the authoritative statistics of this completed match')
            profile_segment = begin_segment('persistent-personal-profile')
            scene('profile', 'Личное дело сохраняет победу и показатели матча. Резервную копию можно перенести на другое устройство.')
            page.locator('#results-menu').click()
            page.locator('#pause-profile').click()
            page.screenshot(path=str(OUT / '12-profile-saved.png'))
            pause(3500)
            with page.expect_download() as downloaded:
                page.locator('#export-profile').click()
            backup_path = OUT / 'profile-backup.json'
            downloaded.value.save_as(str(backup_path))
            backup = backup_path.read_text()
            check(all(actor['token'] not in backup for actor in actors),
                  'The exported backup contains personal match data without session authentication tokens')
            page.locator('#profile-file').set_input_files(str(backup_path))
            page.wait_for_timeout(500)
            check(page.evaluate('abyss.profile.matches===1&&abyss.profile.history.length===1'),
                  'Reimporting the actual backup merges the existing result without duplication')
            end_segment(profile_segment)
            metrics['audio_before_reload'] = page.evaluate('abyss.audio')
            check(not metrics['audio_before_reload']['errors']
                  and set(metrics['audio_before_reload']['loops']) == {'ocean', 'music'},
                  'The actual recording includes the game ocean and music loops without audio load errors')
            flush_actual_audio('match')
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function('abyss.state?.phase==="finished"')
            clock_before = time.monotonic()
            performance_seconds = page.evaluate('performance.now()/1000')
            page_clock_offset = (clock_before + time.monotonic()) / 2 - start - performance_seconds
            page.wait_for_selector('[data-testid="results-table"]', timeout=15000)
            page.locator('#results-menu').click()
            page.locator('#pause-profile').click()
            wait_audio_loaded(page)
            restored = begin_segment('profile-after-reload')
            scene('profile-reload', 'После перезапуска: та же одна победа и история. Повторное подключение не удваивает статистику.')
            profile_after = page.evaluate('abyss.profile')
            check(all(profile_after[key] == profile_before[key] for key in ['matches', 'wins', 'shots', 'hits', 'sunk', 'kills', 'points_earned', 'points_spent'])
                  and len(profile_after['history']) == 1, 'A complete reload preserves one match and does not double its statistics')
            metrics['profile_before_reload'] = profile_before
            metrics['profile_after_reload'] = profile_after
            page.screenshot(path=str(OUT / '13-profile-after-reload.png'))
            pause(3500)
            end_segment(restored)
            check(not errors, 'No JavaScript runtime errors during the actual desktop recording')
            flush_actual_audio('reload')
            stop_peer_telemetry()
            raw_video = page.video
            # Closing the context flushes the actual Chromium recorder.
            context.close()
            video_path = str(raw_video.path())
            browser.close()
            report = {'version': VERSION, 'preview_only': PREVIEW, 'assertions': assertions, 'errors': errors, 'scenes': scenes,
                      'economy_visibility_note': 'The direct combat_points field is owner-only, but balances can be inferred from public points_earned and points_spent statistics.',
                      'segments': segments, 'main_video': video_path, 'metrics': metrics,
                      'players': [{'name': p['name'], 'stats': p['stats']} for p in final['players']],
                      'notes': ['Seven independent authenticated sessions, ordinary fleet deployments and public HTTP actions.',
                                'No client-side fake outcomes or engine-memory edits were used.',
                                'Repetitive accumulation, closing salvos and the page-reload wait are omitted; retained effects play at normal speed.',
                                'Audio is the captured game AudioContext output; no replacement effects or music are added.',
                                'Captions are added below the game frame, without obscuring its controls.',
                                'Desktop-only footage; Android landscape behavior is validated separately.']}
            (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
            print('RECORDED', len(assertions), 'checks; desktop footage ready', flush=True)
        except Exception:
            stop_peer_telemetry()
            try:
                page.screenshot(path=str(OUT / 'recording-failure.png'))
                context.close()
                browser.close()
            except Exception:
                pass
            (OUT / 'recording-failure.json').write_text(json.dumps({'assertions': assertions, 'errors': errors,
                                                                 'scenes': scenes, 'segments': segments,
                                                                 'metrics': metrics}, ensure_ascii=False, indent=2))
            raise


if __name__ == '__main__':
    main()
