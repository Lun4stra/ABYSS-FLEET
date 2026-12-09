#!/usr/bin/env python3
"""Exercise the v0.4 renderer with real authorized Rust game events.

No outcome is fabricated: the API deploys fleets, earns points, passes turns and
executes attacks. The isolated renderer page avoids coupling this geometry and
timing test to menu selectors or to an in-progress native frontend build.
"""
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'scene-v04'
game.OUT = OUT
checks, errors = [], []


def check(condition, text):
    assert condition, text
    checks.append(text)
    print('PASS', text, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with game.RunningServer('scene-v04'), sync_playwright() as pw:
        sessions = game.setup_match()
        host, rival, target = sessions[:3]
        game.endpoint(host, 'start')
        browser = pw.chromium.launch(**game.browser_options())
        context = browser.new_context(viewport={'width': 1600, 'height': 850}, device_scale_factor=1)
        pages, views = {}, {}

        def make_page(session):
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#07131d}canvas{display:block;width:1600px;height:850px}</style><canvas id="scene"></canvas>')
            page.add_script_tag(path=str(ROOT / 'web/scene.js'))
            page.evaluate("""() => {
              window.callbacks=[];
              window.scene=new BattleScene(document.querySelector('canvas'),{
                onLaunch:(key,options)=>callbacks.push({type:'launch',key,options,time:performance.now()}),
                onRelease:(key,options)=>callbacks.push({type:'release',key,options,time:performance.now()}),
                onImpact:(key,hit,options)=>callbacks.push({type:'impact',key,hit,options,time:performance.now()})
              });scene.reduced=false;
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
        check(remote['cannonOrigin']['kind'] == 'incoming' and remote['cannonOrigin']['shipCells'] is None
              and remote['cannonOrigin']['world'] is None, 'An observer never receives or reconstructs the firing hull coordinate')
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
        event_id = outgoing['id']
        check(outgoing['aircraft']['direction'] == 1 and incoming['aircraft']['direction'] == -1,
              'The same real aircraft attack flies left-to-right for its owner and right-to-left for the target')
        check(outgoing['aircraft']['start']['x'] < -150 and outgoing['aircraft']['end']['x'] > 1750,
              'Outgoing aircraft route begins and finishes completely outside the viewport')
        check(incoming['aircraft']['start']['x'] > 1750 and incoming['aircraft']['end']['x'] < -150,
              'Incoming aircraft route also spans the full viewport')
        check(all(p['fallDuration'] == 1000 and p['impactAt'] - p['releaseAt'] == 1000 for p in outgoing['payloads']),
              'Every bomber payload has one full second between release and impact')
        mine_response = effect(own, 'mine')
        trigger = next(p for p in outgoing['impactSchedule'] if p['cell'] == mine_cell)
        check(mine_response['causedBy'] == outgoing['id'] and
              mine_response['startedAt'] + min(p['at'] for p in mine_response['impactSchedule']) >=
              outgoing['startedAt'] + trigger['at'] + 175,
              'A real mine counterstrike waits until its triggering bomber payload has hit the water')
        first = min(p['releaseAt'] for p in outgoing['payloads'])
        wait_elapsed(own, event_id, first + 450)
        mid = effect(own, 'bomber', event_id)
        check(any(p['visible'] for p in mid['payloads']) and len(mid['pendingCells']) == len(outgoing['pendingCells']),
              'Released bombs are visible while all first impact cells remain masked')
        own.screenshot(path=str(OUT / 'bomber-midfall.png'))
        enemy.screenshot(path=str(OUT / 'incoming-bomber.png'))
        wait_elapsed(own, event_id, first + 1150)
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
        check(payload['fallDuration'] == 3000 and payload['impactAt'] - payload['releaseAt'] == 3000,
              'The nuclear payload falls for exactly three seconds')
        check(payload['vertical'] and payload['detonateAt'] - payload['impactAt'] == 320,
              'The payload drops vertically, then creates a water depression before the flash')
        check(own.evaluate('scene.snapshot.pendingDuration') > payload['impactAt'],
              'Pending duration includes the whole long flight, fall and finishing effect')
        wait_elapsed(own, event_id, payload['releaseAt'] + 350)
        early = effect(own, 'nuke', event_id)['payloads'][0]
        own.screenshot(path=str(OUT / 'nuclear-release.png'))
        wait_elapsed(own, event_id, payload['releaseAt'] + 1750)
        middle = effect(own, 'nuke', event_id)['payloads'][0]
        check(early['visible'] and middle['visible'] and early['position']['x'] == middle['position']['x']
              and middle['position']['y'] > early['position']['y'], 'The nuclear bomb visibly descends over one fixed release point')
        own.screenshot(path=str(OUT / 'nuclear-midfall.png'))
        wait_elapsed(own, event_id, payload['impactAt'] + 130)
        hole = effect(own, 'nuke', event_id)
        check(hole['phase'] == 'water-impact' and len(hole['pendingCells']) == len(nuclear['pendingCells']),
              'The water impact happens before the explosion and does not reveal damage early')
        own.screenshot(path=str(OUT / 'nuclear-water-depression.png'))
        wait_elapsed(own, event_id, payload['detonateAt'] + 420)
        check(not effect(own, 'nuke', event_id)['pendingCells'], 'The nuclear wave reveals its footprint after detonation')
        own.screenshot(path=str(OUT / 'nuclear-wave.png'))
        check(own.evaluate('scene.snapshot.camera') == baseline, 'No shot, flight, sinking or detonation moved the camera')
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
        report = {'checks': checks, 'errors': errors, 'cannon_origins': origins,
                  'outgoing_bomber': outgoing, 'incoming_bomber': incoming, 'nuclear': nuclear,
                  'third_party_bomber': third_flight, 'spectator_bomber': spectator_flight,
                  'focused_bomber': focused,
                  'snapshot': own.evaluate('scene.snapshot'),
                  'callbacks': own.evaluate('callbacks')}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        context.close()
        browser.close()
        print('ALL', len(checks), 'SCENE CHECKS PASSED', flush=True)


if __name__ == '__main__':
    main()
