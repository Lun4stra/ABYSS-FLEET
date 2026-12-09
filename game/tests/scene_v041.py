#!/usr/bin/env python3
"""Exercise the v0.4.1 renderer with real authorized Rust game events.

No outcome is fabricated: the API deploys fleets, earns points, passes turns and
executes attacks. The isolated renderer page avoids coupling this geometry and
timing test to menu selectors or to an in-progress native frontend build.
"""
import base64
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'scene-v041'
game.OUT = OUT
checks, errors = [], []


def check(condition, text):
    assert condition, text
    checks.append(text)
    print('PASS', text, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with game.RunningServer('scene-v041'), sync_playwright() as pw:
        sessions = game.setup_match()
        host, rival, target = sessions[:3]
        game.endpoint(host, 'start')
        browser = pw.chromium.launch(**game.browser_options())
        context = browser.new_context(viewport={'width': 1600, 'height': 850}, device_scale_factor=1)
        pages, views = {}, {}

        def make_page(session):
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#07131d}canvas{display:block;width:1600px;height:850px;touch-action:none}</style><canvas id="scene"></canvas>')
            if (ROOT / 'web/models3d.js').exists():
                page.add_script_tag(path=str(ROOT / 'web/models3d.js'))
                page.add_script_tag(path=str(ROOT / 'web/models3d-objects.js'))
            page.add_script_tag(path=str(ROOT / 'web/scene.js'))
            page.evaluate("""() => {
              window.callbacks=[];
              window.scene=new BattleScene(document.querySelector('canvas'),{
                onTap:(cell,touch)=>callbacks.push({type:'tap',cell,touch,time:performance.now()}),
                onLaunch:(key,options)=>callbacks.push({type:'launch',key,options,time:performance.now()}),
                onRelease:(key,options)=>callbacks.push({type:'release',key,options,time:performance.now()}),
                onImpact:(key,hit,options)=>callbacks.push({type:'impact',key,hit,options,time:performance.now()})
              });scene.reduced=false;
              window.waterFrame=null;
              const drawFrame=scene.draw.bind(scene);
              scene.draw=time=>{drawFrame(time);const fx=scene.snapshot.effects.find(f=>f.weapon==='nuke'&&f.phase==='water-impact');
                if(fx&&!waterFrame)waterFrame={effect:fx,png:scene.canvas.toDataURL('image/png')};};
              window.planeDraws=[];
              const drawPlane=scene.drawPlane.bind(scene);
              scene.drawPlane=(c,x,y,key,time,alpha,direction,renderScale)=>{
                const m=c.getTransform();
                planeDraws.push({key,direction,alpha,screenX:(m.a*x+m.c*y+m.e)/scene.dpr,time:performance.now()});
                if(planeDraws.length>2400)planeDraws.shift();
                return drawPlane(c,x,y,key,time,alpha,direction,renderScale);
              };
            }""")
            state = game.getstate(session)
            page.evaluate('state=>scene.setState(state)', state)
            pages[session['player_id']] = page
            views[session['player_id']] = state
            return page

        own = make_page(host)
        enemy = make_page(target)
        baseline = own.evaluate('scene.snapshot.camera')

        def refresh(session):
            page = pages[session['player_id']]
            previous = views[session['player_id']]
            state = game.getstate(session)
            seen = {e['id'] for e in previous['events']}
            fresh = [e for e in state['events'] if e['id'] not in seen]
            page.evaluate('v=>scene.setState(v.state,v.previous,v.events)',
                          {'state': state, 'previous': previous, 'events': fresh})
            views[session['player_id']] = state
            return state

        def effect(page, weapon, event_id=None):
            return page.evaluate("arg=>scene.snapshot.effects.filter(f=>f.weapon===arg.weapon&&(!arg.id||f.id===String(arg.id))).at(-1)",
                                 {'weapon': weapon, 'id': event_id})

        def wait_elapsed(page, event_id, elapsed):
            page.wait_for_function("arg=>scene.snapshot.effects.some(f=>f.id===String(arg.id)&&f.elapsed>=arg.elapsed)",
                                   arg={'id': event_id, 'elapsed': elapsed}, timeout=18000)

        def diagonal(page, fx, label):
            payloads = fx['payloads']
            check(payloads and all(not p['vertical'] and
                                   (p['impactPosition']['x'] - p['releasePosition']['x']) * p['direction'] > 35
                                   and p['impactPosition']['y'] > p['releasePosition']['y']
                                   for p in payloads), label + ' has visible forward-and-down diagonal payload routes')
            for p in payloads:
                cell = page.evaluate('v=>scene.projectCell(v.id,v.cell)', {'id': fx['targetId'], 'cell': p['cell']})
                assert abs(cell['x'] - p['impactPosition']['x']) < .001
                assert abs(cell['y'] - p['impactPosition']['y']) < .001
            check(True, label + ' payload endpoints exactly match their target cell centers')

        def impact_callbacks(page, fx, label):
            calls = page.evaluate("id=>callbacks.filter(c=>c.type==='impact'&&c.options.eventId===id)", fx['id'])
            wanted = {p['cell']: p['at'] for p in fx['impactSchedule']}
            check(len(calls) == len(wanted) and {c['options']['cellIndex'] for c in calls} == set(wanted),
                  label + ' emits exactly one sound callback per affected cell')
            check(sum(c['options']['first'] for c in calls) == 1 and sum(c['options']['last'] for c in calls) == 1
                  and all(c['options']['totalCells'] == len(wanted) for c in calls),
                  label + ' identifies its first and final impacts without dropping simultaneous cells')
            check(all(c['time'] >= fx['startedAt'] + wanted[c['options']['cellIndex']] - 2 for c in calls),
                  label + ' sound callbacks wait for each corresponding visual contact')
            events = page.evaluate('scene.state.events')
            event = next(e for e in events if str(e['id']) == fx['id'])
            check(all(c['hit'] == (c['options'].get('collisionOnly', False)
                                   or c['options']['cellIndex'] in event.get('hits', [])) for c in calls),
                  label + ' distinguishes authoritative fresh hits and explicit cosmetic obstacle contacts')
            return calls

        # Sink three of our hulls through ordinary enemy shots before checking
        # the random muzzle selection. The remaining seven are all legal sources.
        game.direct_action(host, 'pass')
        for ship in game.fleet(0)[:3]:
            for cell in ship:
                game.direct_action(rival, 'cannon', host, cell)
        game.rotate_to(sessions, host)
        refresh(host)
        own.wait_for_timeout(1950)
        living = [set(ship['cells']) for ship in game.player(game.getstate(host), host['player_id'])['board']['ships'] if not ship['sunk']]
        check(len(living) == 7, 'Three own ships are genuinely sunk before choosing cannon muzzles')
        origins = []
        for ship in game.fleet(1)[:3]:
            for cell in ship:
                game.direct_action(host, 'cannon', rival, cell)
                refresh(host)
                fx = effect(own, 'cannon')
                origin = fx['cannonOrigin']
                check(origin['kind'] == 'own_ship' and set(origin['shipCells']) in living,
                      'Cannon launches from one of the currently living own hulls')
                origins.append(origin['shipCells'])
                own.wait_for_timeout(65)
        check(all(a != b for a, b in zip(origins, origins[1:])), 'Random cosmetic muzzles vary between living ships without immediate repeats')
        own.screenshot(path=str(OUT / 'cannon-living-ship.png'))
        refresh(target)
        remote = effect(enemy, 'cannon')
        source_board = next(b for b in enemy.evaluate('scene.snapshot.boards') if b['id'] == host['player_id'])
        check(remote['cannonOrigin']['kind'] == 'public_board' and remote['cannonOrigin']['shipCells'] is None
              and remote['cannonOrigin']['boardId'] == host['player_id']
              and remote['cannonOrigin']['world'] == {'x': source_board['world']['x'] + 160, 'y': source_board['world']['y'] + 160},
              'An observer uses the public actor-board centre without reconstructing the firing hull')
        own.wait_for_timeout(1900)
        check(game.player(game.getstate(host), host['player_id'])['combat_points'] >= 14,
              'Bomber points were earned by real ordinary hits')

        index = game.best_blast(target, 1)
        # A mine response must wait for the bomb that actually triggers it.
        game.rotate_to(sessions, target)
        for cell in game.fleet(0)[3]:
            game.direct_action(target, 'cannon', host, cell)
        mine_view = game.player(game.getstate(target), target['player_id'])
        mine_cell = next(cell for cell in game.footprint(index, 1)
                         if mine_view['board']['cells'][cell] == 'unknown')
        game.direct_action(target, 'mine', target, mine_cell)
        game.rotate_to(sessions, host)
        refresh(host)
        refresh(target)
        own.wait_for_timeout(1950)
        third_party = sessions[5]
        third_page = make_page(third_party)
        late = game.request('POST', f'/api/rooms/{host["room_id"]}/join', {'nickname': 'НАБЛЮДАТЕЛЬ'})
        spectator_page = make_page(late)
        game.direct_action(host, 'bomber', target, index)
        refresh(host)
        refresh(target)
        refresh(third_party)
        refresh(late)
        outgoing, incoming = effect(own, 'bomber'), effect(enemy, 'bomber')
        third_flight, spectator_flight = effect(third_page, 'bomber'), effect(spectator_page, 'bomber')
        check(third_flight['aircraft']['direction'] == -1,
              'A third player watching two opponents sees their aircraft fly right-to-left')
        check(spectator_flight['aircraft']['direction'] == -1,
              'A late spectator sees every foreign aircraft fly right-to-left')
        check(all(flight['aircraft']['start']['x'] > 1750 and flight['aircraft']['end']['x'] < -150
                  for flight in [third_flight, spectator_flight]),
              'Third-party and spectator trajectories both cross the entire viewport')
        third_page.close()
        spectator_page.close()
        own.bring_to_front()
        event_id = outgoing['id']
        check(outgoing['aircraft']['direction'] == 1 and incoming['aircraft']['direction'] == -1,
              'The same real aircraft attack flies left-to-right for its owner and right-to-left for the target')
        check(outgoing['aircraft']['start']['x'] < -150 and outgoing['aircraft']['end']['x'] > 1750,
              'Outgoing aircraft route begins and finishes completely outside the viewport')
        check(incoming['aircraft']['start']['x'] > 1750 and incoming['aircraft']['end']['x'] < -150,
              'Incoming aircraft route also spans the full viewport')
        check(all(p['fallDuration'] == 500 and p['impactAt'] - p['releaseAt'] == 500 for p in outgoing['payloads']),
              'Every bomber payload falls for exactly half a second')
        diagonal(own, outgoing, 'Outgoing bomber')
        diagonal(enemy, incoming, 'Incoming bomber')
        mine_response = effect(own, 'mine')
        check(mine_response['mine']['transferDuration'] == 0 and mine_response['mine']['arrivalAt'] is None
              and mine_response['mine']['position'] is None and not mine_response['mine']['targetVisible']
              and mine_response['mine']['counterstrikeAt'] - mine_response['mine']['detonateAt'] == 60,
              'A bomber-triggered mine retaliates directly without an inter-board flight or arrival object')
        trigger = next(p for p in outgoing['impactSchedule'] if p['cell'] == mine_cell)
        check(mine_response['causedBy'] == outgoing['id'] and
              mine_response['startedAt'] + min(p['at'] for p in mine_response['impactSchedule']) >=
              outgoing['startedAt'] + trigger['at'] + 175,
              'A real mine counterstrike waits until its triggering bomber payload has hit the water')
        first = min(p['releaseAt'] for p in outgoing['payloads'])
        wait_elapsed(own, event_id, first + 200)
        mid = effect(own, 'bomber', event_id)
        check(any(p['visible'] for p in mid['payloads']) and len(mid['pendingCells']) == len(outgoing['pendingCells']),
              'Released bombs are visible while all first impact cells remain masked')
        own.screenshot(path=str(OUT / 'bomber-midfall.png'))
        enemy.screenshot(path=str(OUT / 'incoming-bomber.png'))
        wait_elapsed(own, event_id, first + 650)
        check(len(effect(own, 'bomber', event_id)['pendingCells']) < len(outgoing['pendingCells']),
              'Bomber cells reveal only after the actual fall and visual impact')
        own.screenshot(path=str(OUT / 'bomber-impact.png'))
        own.wait_for_function('t=>performance.now()>=t',
                              arg=outgoing['startedAt'] + outgoing['aircraft']['duration'] + 50)
        drawn = own.evaluate("planeDraws.filter(f=>f.key==='bomber'&&f.direction===1)")
        check(drawn and max(frame['screenX'] for frame in drawn) > 1650,
              'The aircraft remains rendered through its offscreen exit instead of fading at the target')
        check(all(frame['alpha'] == 1 for frame in drawn),
              'The actual aircraft drawing has no spawn or disappearance opacity animation')
        own.wait_for_timeout(2200)
        releases = own.evaluate("callbacks.filter(c=>c.type==='release'&&c.key==='bomber').length")
        check(releases == 1, 'A bomber pass requests one quiet release cue, without stacked duplicate sounds')
        bomber_calls = impact_callbacks(own, outgoing, 'Bomber')
        check(any(c['hit'] for c in bomber_calls) and any(not c['hit'] for c in bomber_calls),
              'The bomber fixture really exercises both metal hits and water misses')

        # The rival already earned enough points by sinking our three ships.
        game.rotate_to(sessions, rival)
        game.direct_action(rival, 'bomber', host, game.best_blast(host, 1))
        refresh(host)
        check(effect(own, 'bomber')['aircraft']['direction'] == -1, 'A real attack against the local player uses the incoming flight direction')
        own.wait_for_timeout(900)
        own.screenshot(path=str(OUT / 'incoming-from-right.png'))

        game.rotate_to(sessions, host)
        for other in sessions[3:]:
            for cell in game.remaining_cells(other):
                if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 30:
                    break
                game.direct_action(host, 'cannon', other, cell)
            if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 30:
                break
        while game.getstate(host)['round'] < 4:
            game.direct_action(host, 'pass')
            game.rotate_to(sessions, host)
        refresh(host)
        own.wait_for_timeout(9000)
        nuclear_target = sessions[6]
        index = game.best_blast(nuclear_target, 2)
        game.direct_action(host, 'nuke', nuclear_target, index)
        refresh(host)
        nuclear = effect(own, 'nuke')
        event_id = nuclear['id']
        payload = nuclear['payloads'][0]
        check(payload['fallDuration'] == 1500 and payload['impactAt'] - payload['releaseAt'] == 1500,
              'The nuclear payload falls for exactly one and a half seconds')
        check(not payload['vertical'] and payload['detonateAt'] - payload['impactAt'] == 320,
              'The payload drops diagonally, then creates a water depression before the flash')
        diagonal(own, nuclear, 'Nuclear bomb')
        check(own.evaluate('scene.snapshot.pendingDuration') > payload['impactAt'],
              'Pending duration includes the whole long flight, fall and finishing effect')
        wait_elapsed(own, event_id, payload['releaseAt'] + 350)
        early = effect(own, 'nuke', event_id)['payloads'][0]
        own.screenshot(path=str(OUT / 'nuclear-release.png'))
        wait_elapsed(own, event_id, payload['releaseAt'] + 1050)
        middle = effect(own, 'nuke', event_id)['payloads'][0]
        check(early['visible'] and middle['visible'] and early['position']['x'] < middle['position']['x']
              and middle['position']['y'] > early['position']['y'], 'The nuclear bomb visibly descends forward along its diagonal trajectory')
        dx = payload['impactPosition']['x'] - payload['releasePosition']['x']
        dy = payload['impactPosition']['y'] - payload['releasePosition']['y']
        check(all(abs((p['position']['x'] - payload['releasePosition']['x']) * dy -
                      (p['position']['y'] - payload['releasePosition']['y']) * dx) < .001
                  for p in [early, middle]), 'The nuclear fall stays on one straight diagonal rather than a vertical or curved path')
        own.screenshot(path=str(OUT / 'nuclear-midfall.png'))
        wait_elapsed(own, event_id, payload['impactAt'] + 130)
        own.wait_for_function('waterFrame!==null', timeout=3000)
        captured_water = own.evaluate('waterFrame')
        hole = captured_water['effect']
        check(hole['phase'] == 'water-impact' and len(hole['pendingCells']) == len(nuclear['pendingCells']),
              'The water impact happens before the explosion and does not reveal damage early')
        (OUT / 'nuclear-water-depression.png').write_bytes(base64.b64decode(captured_water['png'].split(',', 1)[1]))
        wait_elapsed(own, event_id, payload['detonateAt'] + 420)
        check(not effect(own, 'nuke', event_id)['pendingCells'], 'The nuclear wave reveals its footprint after detonation')
        own.screenshot(path=str(OUT / 'nuclear-wave.png'))
        nuclear_calls = impact_callbacks(own, nuclear, 'Nuclear blast')
        check(own.evaluate('scene.snapshot.camera') == baseline, 'No shot, flight, sinking or detonation moved the camera')

        # A torpedo traverses its authoritative prefix. Movement audio ends at
        # the collision (or the right-side exit for an unobstructed row).
        game.rotate_to(sessions, host)
        game.direct_action(host, 'torpedo', sessions[4], 55)
        refresh(host)
        torpedo = effect(own, 'torpedo')
        launch = own.evaluate("id=>callbacks.find(c=>c.type==='launch'&&c.options.eventId===id)", torpedo['id'])
        check(launch['key'] == 'torpedo' and abs(launch['options']['duration'] * 1000 + torpedo['initialElapsed'] - torpedo['torpedo']['duration']) <= 1
              and launch['options']['toPan'] > launch['options']['pan'],
              'The outgoing torpedo sound covers its remaining authoritative underwater path with stereo motion')
        wait_elapsed(own, torpedo['id'], torpedo['torpedo']['duration'] * .45)
        own.screenshot(path=str(OUT / 'torpedo-travel.png'))
        wait_elapsed(own, torpedo['id'], torpedo['torpedo']['duration'] + 80)
        torpedo_calls = impact_callbacks(own, torpedo, 'Torpedo')
        check(len(torpedo_calls) == len(torpedo['impactSchedule'])
              and all(c['options']['cellIndex'] in torpedo['torpedo']['trajectory']['cells'] for c in torpedo_calls)
              and all(a['options']['pan'] < b['options']['pan'] for a, b in zip(torpedo_calls, torpedo_calls[1:])),
              'Torpedo contacts are spatially ordered and never continue beyond the authoritative stop')

        game.rotate_to(sessions, host)
        game.direct_action(host, 'fighter', sessions[5], 44)
        refresh(host)
        fighter = effect(own, 'fighter')
        check(all(p['fallDuration'] == 500 for p in fighter['payloads']), 'Every fighter payload also takes exactly half a second')
        diagonal(own, fighter, 'Fighter')
        wait_elapsed(own, fighter['id'], max(p['at'] for p in fighter['impactSchedule']) + 100)
        fighter_calls = impact_callbacks(own, fighter, 'Fighter')

        # Use actual multi-touch input. Releasing one pinch finger must not leave
        # an old drag origin that jumps the whole map on the next finger move.
        touch = context.new_cdp_session(own)
        touch.send('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 5})
        own.evaluate('scene.fit()')
        touch.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'id': 1, 'x': 500, 'y': 400}, {'id': 2, 'x': 700, 'y': 400}]})
        pinch_before = own.evaluate('scene.snapshot.camera')
        touch.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'id': 1, 'x': 460, 'y': 380}, {'id': 2, 'x': 820, 'y': 420}]})
        own.wait_for_timeout(80)
        pinch_after = own.evaluate('scene.snapshot.camera')
        wx, wy = (600 - pinch_before['x']) / pinch_before['scale'], (400 - pinch_before['y']) / pinch_before['scale']
        check(abs(pinch_after['x'] + wx * pinch_after['scale'] - 640) < .1 and
              abs(pinch_after['y'] + wy * pinch_after['scale'] - 400) < .1,
              'Moving two-finger pinch keeps the world anchor under the actual gesture midpoint')
        touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': [{'id': 2, 'x': 820, 'y': 420}]})
        touch.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'id': 1, 'x': 480, 'y': 395}]})
        own.wait_for_timeout(80)
        continued = own.evaluate('scene.snapshot.camera')
        check(abs(continued['x'] - pinch_after['x'] - 20) < .1 and abs(continued['y'] - pinch_after['y'] - 15) < .1,
              'Pinch-to-one-finger continuation pans by the actual movement without a camera jump')
        touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        check(own.evaluate("callbacks.filter(c=>c.type==='tap').length") == 0,
              'Pinch and one-finger continuation never become accidental attack taps')
        touch.send('Emulation.setTouchEmulationEnabled', {'enabled': False})
        own.evaluate('scene.fit()')
        check(own.evaluate('scene.snapshot.camera') == baseline, 'The overview is restored exactly after manual multi-touch inspection')
        # Explicit close focus leaves real airspace above the first row as well.
        # Earn a second bomber if the nuclear footprint did not return its price.
        game.rotate_to(sessions, host)
        for other in sessions[3:]:
            for cell in game.remaining_cells(other):
                if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 14:
                    break
                game.direct_action(host, 'cannon', other, cell)
            if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 14:
                break
        refresh(host)
        own.wait_for_timeout(4700)
        own.evaluate('id=>scene.focusBoard(id)', nuclear_target['player_id'])
        focused_camera = own.evaluate('scene.snapshot.camera')
        game.direct_action(host, 'bomber', nuclear_target, 0)
        refresh(host)
        focused = effect(own, 'bomber')
        check(focused['aircraft']['start']['y'] - focused['aircraft']['wingHalfHeight'] >= 10,
              'A focused first-row strike keeps the entire aircraft wings above the grid and inside the viewport')
        check(focused['aircraft']['start']['x'] < -150 and focused['aircraft']['end']['x'] > 1750,
              'The explicit close focus still has a full offscreen-to-offscreen aircraft route')
        own.wait_for_timeout(1400)
        own.screenshot(path=str(OUT / 'focused-first-row-aircraft.png'))
        check(own.evaluate('scene.snapshot.camera') == focused_camera,
              'The chosen focus remains fixed while its first-row aircraft attack plays')
        check(not errors, 'No JavaScript errors occurred in actual game animation scenarios')
        report = {'version': '0.4.1', 'checks': checks, 'errors': errors, 'cannon_origins': origins,
                  'outgoing_bomber': outgoing, 'incoming_bomber': incoming, 'nuclear': nuclear,
                  'third_party_bomber': third_flight, 'spectator_bomber': spectator_flight,
                  'focused_bomber': focused,
                  'snapshot': own.evaluate('scene.snapshot'),
                  'callbacks': own.evaluate('callbacks'), 'torpedo': torpedo, 'fighter': fighter,
                  'per_cell_callbacks': {'bomber': len(bomber_calls), 'nuclear': len(nuclear_calls), 'torpedo': len(torpedo_calls), 'fighter': len(fighter_calls)}}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        context.close()
        browser.close()
        print('ALL', len(checks), 'SCENE CHECKS PASSED', flush=True)


if __name__ == '__main__':
    main()
