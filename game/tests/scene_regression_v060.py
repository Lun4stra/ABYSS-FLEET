#!/usr/bin/env python3
"""Focused renderer checks against real v0.6.0 Rust HTTP actions.

No game results or animation clocks are fabricated. Three separate canvases
receive their own authorized projection. The full-app audio check is separate.
"""
import hashlib
import json
import os
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'scene-regression-v060'
game.OUT = OUT
game.BASE = "http://127.0.0.1:8931"
checks, errors, cases = [], [], []


def check(condition, message):
    assert condition, message
    checks.append(message)
    print('PASS', message, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('RATING_FILE', str(OUT / 'ratings.json'))
    with game.RunningServer('scene-regression-v060') as server, sync_playwright() as pw:
        check(server.health['version'] == '0.6.0', 'Tests use the real 0.6.0 authoritative host')
        options = game.browser_options()
        options['args'] += ['--disable-background-timer-throttling', '--disable-renderer-backgrounding']
        browser = pw.chromium.launch(**options)
        context = browser.new_context(viewport={'width': 1600, 'height': 850}, device_scale_factor=1)

        def clients(sessions, reduced=False):
            game.wait_action_ready(sessions[0])
            result = []
            for session in sessions:
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#07131d}canvas{display:block;width:1600px;height:850px;touch-action:none}</style><canvas id="scene"></canvas>')
                for name in ['models3d.js', 'models3d-objects.js', 'scene.js']:
                    page.add_script_tag(path=str(ROOT / 'web' / name))
                page.evaluate("""reduced=>{
                  window.callbacks=[];window.tracers=[];window.mineFrames=[];
                  window.scene=new BattleScene(document.querySelector('canvas'),{
                    onLaunch:(key,options)=>callbacks.push({type:'launch',key,options,time:performance.now()}),
                    onImpact:(key,hit,options)=>callbacks.push({type:'impact',key,hit,options,time:performance.now()}),
                    onMineTrigger:options=>callbacks.push({type:'mine',options,time:performance.now()})
                  });scene.reduced=reduced;
                  const ctx=scene.ctx,arc=ctx.arc.bind(ctx),fill=ctx.fill.bind(ctx);let lastArc;
                  ctx.arc=(x,y,r,...args)=>{lastArc={x,y,r};return arc(x,y,r,...args);};
                  ctx.fill=(...args)=>{if(ctx.fillStyle==='#fff7d1'&&lastArc?.r===1.8){
                    const m=ctx.getTransform();tracers.push({x:(m.a*lastArc.x+m.c*lastArc.y+m.e)/scene.dpr,y:(m.b*lastArc.x+m.d*lastArc.y+m.f)/scene.dpr,time:performance.now()});
                  }return fill(...args);};
                  const draw=scene.draw.bind(scene);scene.draw=time=>{draw(time);
                    for(const f of scene.snapshot.effects.filter(f=>f.kind==='mine'))mineFrames.push({id:f.id,elapsed:f.elapsed,sourceVisible:f.mine.sourceVisible,pending:f.pendingCells.length,total:f.impactSchedule.length});
                  };
                }""", reduced)
                view = game.getstate(session)
                page.evaluate('state=>scene.setState(state)', view)
                result.append({'session': session, 'context': context, 'page': page, 'view': view})
            return result

        def sync(client):
            previous = client['view']
            view = game.getstate(client['session'])
            seen = {e['id'] for e in previous['events']}
            events = [e for e in view['events'] if e['id'] not in seen]
            client['last_frame'] = client['page'].evaluate('v=>{scene.setState(v.state,v.previous,v.events);const snapshot=scene.snapshot;return {snapshot,originHits:snapshot.effects.filter(f=>f.cannonOrigin?.screen).map(f=>({id:f.id,hit:scene.hitTest(f.cannonOrigin.screen.x,f.cannonOrigin.screen.y)}))};}',
                                    {'state': view, 'previous': previous, 'events': events})
            client['view'] = view
            return events

        def effect(page, weapon, kind='attack'):
            return page.evaluate('v=>scene.snapshot.effects.filter(f=>f.weapon===v.weapon&&f.kind===v.kind).at(-1)',
                                 {'weapon': weapon, 'kind': kind})

        def wait_elapsed(page, fx, milliseconds):
            page.bring_to_front()
            # A reduced-motion effect can already have completed while the
            # other two clients are inspected. Its real monotonic timestamp
            # remains valid after the renderer removes the finished object.
            page.wait_for_function('v=>performance.now()>=v.startedAt+v.ms',
                                   arg={'startedAt': fx['startedAt'], 'ms': milliseconds}, timeout=12000)

        def close_clients(group):
            for client in group:
                client['page'].close()

        # A mine eliminates the shooter in the authoritative response. Its own
        # muzzle still belongs to the living ship in the previous projection.
        sessions = game.setup_match(3, name='Орудие после передачи хода')
        host, defender, observer = sessions
        game.endpoint(host, 'start')
        game.direct_action(host, 'pass')
        for ship in game.fleet(0):
            if ship != [89]:
                for cell in ship:
                    game.direct_action(defender, 'cannon', host, cell)
        game.direct_action(defender, 'mine', defender, 89)
        game.rotate_to(sessions, host)
        group = clients(sessions)
        previous = group[0]['view']
        check([s['cells'] for s in game.player(previous, host['player_id'])['board']['ships'] if not s['sunk']] == [[89]],
              'The cannon fixture has exactly one genuinely living source hull before firing')
        game.direct_action(host, 'cannon', defender, 89)
        for client in group:
            sync(client)
        page = group[2]['page']
        shot = next(f for f in group[2]['last_frame']['snapshot']['effects'] if f['weapon'] == 'cannon')
        fixed_world = shot['launchOrigin']['world']
        page.mouse.move(800, 420)
        page.mouse.wheel(0, -180)
        page.mouse.down(button='right')
        page.mouse.move(840, 445, steps=1)
        page.mouse.up(button='right')
        moved = effect(page, 'cannon')
        check(moved is not None, 'Camera input is delivered during the live authoritative cannon effect')
        hit = page.evaluate('p=>scene.hitTest(p.x,p.y)', moved['launchOrigin']['screen'])
        check(moved['launchOrigin']['world'] == fixed_world and hit['playerId'] == host['player_id']
              and moved['launchOrigin']['screen'] != shot['launchOrigin']['screen'],
              'Real wheel and drag input move the camera while the origin stays attached to the actor in world space')
        check(not game.player(group[0]['view'], host['player_id'])['alive']
              and group[0]['view']['current_player_id'] == host['player_id']
              and group[0]['view']['pending_action']['actor_id'] == host['player_id'],
              'The real mine response eliminates the actor while the action lock retains its firing identity')
        for index, client in enumerate(group):
            page = client['page']
            shot = next(f for f in client['last_frame']['snapshot']['effects'] if f['weapon'] == 'cannon')
            origin = shot['cannonOrigin']
            board = next(b for b in client['last_frame']['snapshot']['boards'] if b['id'] == host['player_id'])
            hit = next(p['hit'] for p in client['last_frame']['originHits'] if p['id'] == shot['id'])
            check(origin['boardId'] == host['player_id'] and hit['playerId'] == host['player_id'],
                  f'Client {index + 1}: cannon origin belongs to the event actor field throughout the pending response')
            if index == 0:
                check(origin['kind'] == 'own_ship' and origin['shipCells'] == [89],
                      'The owner selects the previous living hull even when the response has already sunk it')
            else:
                check(origin['kind'] == 'public_board' and origin['shipCells'] is None
                      and origin['world'] == {'x': board['world']['x'] + 160, 'y': board['world']['y'] + 160},
                      f'Client {index + 1}: foreign origin is the public board centre with no hidden ship coordinates')
        for index, client in enumerate(group):
            drawn = client['page'].evaluate('tracers')
            check(bool(drawn), f'Client {index + 1}: the actual canvas paints the cannon tracer')
        page.screenshot(path=str(OUT / '01-public-cannon-origin.png'))
        close_clients(group)

        for label, row, expected_cell, reason, setup, reduced in [
            ('early-hull', 0, 0, 'hull', None, False),
            ('late-hull', 8, 89, 'hull', None, False),
            ('empty-row', 3, 39, 'edge', None, False),
            ('known-wreck', 8, 89, 'hull', 'wreck', False),
            ('known-damaged-hull', 8, 88, 'hull', 'damaged', False),
            ('mine-stop', 3, 32, 'mine', 'mine', False),
            ('aa-stop', 3, 34, 'aa', 'aa', False),
            ('reduced-early-hull', 0, 0, 'hull', None, True),
        ]:
            sessions = game.setup_match(3, name='Торпеда / ' + label)
            host, defender, donor = sessions
            target_fleet = game.fleet(0)
            if setup == 'damaged':
                target_fleet[5] = [88, 89]
                target_fleet[9] = [94]
            game.endpoint(defender, 'fleet', {'ships': target_fleet, 'mines': [], 'aa': []})
            game.endpoint(defender, 'ready', {'ready': True})
            game.endpoint(host, 'start')
            for cell in [i for ship in sorted(game.fleet(2), key=len) for i in ship]:
                if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 12:
                    break
                game.direct_action(host, 'cannon', donor, cell)
            if setup in ['wreck', 'damaged']:
                game.direct_action(host, 'cannon', defender, expected_cell)
            if setup in ['mine', 'aa']:
                game.rotate_to(sessions, defender)
                for cell in [49, 40]:
                    game.direct_action(defender, 'cannon', host, cell)
                game.direct_action(defender, setup, defender, expected_cell)
                game.rotate_to(sessions, host)
            group = clients(sessions, reduced)
            baselines = [client['page'].evaluate('scene.snapshot.camera') for client in group]
            state = game.direct_action(host, 'torpedo', defender, row * 10 + 7)
            event = next(e for e in reversed(state['events']) if e['kind'] == 'attack' and e['weapon'] == 'torpedo')
            wanted = list(range(row * 10, expected_cell + 1))
            check(event['trajectory'] == {'cells': wanted, 'stop_cell': expected_cell, 'stop_reason': reason},
                  f'{label}: the actual server supplies the exact visited prefix and stop reason')
            for client in group:
                sync(client)
            views = [effect(client['page'], 'torpedo') for client in group]
            for index, (client, fx) in enumerate(zip(group, views)):
                torpedo = fx['torpedo']
                check(torpedo['direction'] == 1 and torpedo['trajectory']['authoritative']
                      and torpedo['trajectory']['cells'] == wanted,
                      f'{label}, client {index + 1}: the same authoritative A-J path is used by every viewer')
                endpoint = client['page'].evaluate('v=>scene.projectCell(v.id,v.cell)',
                                                    {'id': defender['player_id'], 'cell': expected_cell})
                if reason == 'edge':
                    check(torpedo['end']['x'] > endpoint['x'],
                          f'{label}, client {index + 1}: an unobstructed torpedo exits beyond J')
                else:
                    check(abs(torpedo['end']['x'] - endpoint['x']) < .001
                          and abs(torpedo['end']['y'] - endpoint['y']) < .001,
                          f'{label}, client {index + 1}: the model stops exactly at the obstacle cell')
                launch = client['page'].evaluate('id=>callbacks.find(c=>c.type==="launch"&&c.options.eventId===id)', fx['id'])
                check(abs(torpedo['duration'] - (torpedo['worldEnd']['x'] - torpedo['worldStart']['x']) / torpedo['speed'] * 1000) <= .51
                      and abs(launch['options']['duration'] * 1000 + fx['initialElapsed'] - torpedo['duration']) <= 1,
                      f'{label}, client {index + 1}: constant speed and audio duration end at the same endpoint')
            page, fx = group[0]['page'], views[0]
            if reduced:
                check(not fx['torpedo']['visible'] and fx['torpedo']['duration'] == event['animation']['travel_ms'],
                      'Reduced motion hides continuous travel while preserving the authoritative collision time')
            if setup == 'mine':
                mine = effect(page, 'mine', 'mine')
                check(mine['causedBy'] == fx['id'] and mine['mine']['sourceId'] == defender['player_id']
                      and abs(mine['startedAt'] + mine['mine']['triggerAt'] - fx['startedAt'] - fx['torpedo']['duration']) <= 2,
                      'A mined stop links its emergence to the actual torpedo collision, not the selected H cell')
                frames = page.evaluate('id=>mineFrames.filter(f=>f.id===id)', mine['id'])
                early = [frame for frame in frames if frame['elapsed'] < mine['mine']['triggerAt']]
                check(early and all(not frame['sourceVisible'] and frame['pending'] == frame['total'] for frame in early),
                      'Mine appearance and counterstrike damage remain masked before torpedo contact')
                wait_elapsed(page, mine, mine['mine']['emergeAt'] + 80)
                surfaced = page.evaluate('id=>mineFrames.filter(f=>f.id===id&&f.sourceVisible)', mine['id'])
                check(surfaced and all(frame['elapsed'] >= mine['mine']['emergeAt'] for frame in surfaced)
                      and mine['mine']['transferDuration'] == 0 and mine['mine']['arrivalAt'] is None
                      and mine['mine']['position'] is None and not mine['mine']['targetVisible']
                      and mine['mine']['counterstrikeAt'] - mine['mine']['detonateAt'] == 60,
                      'The mine visibly emerges before a direct counterblast without any flight or arrival model')
                page.screenshot(path=str(OUT / '03-mine-stop.png'))
            elif not reduced:
                wait_elapsed(page, fx, min(fx['torpedo']['duration'] * .5, fx['torpedo']['duration'] - 20))
                if label == 'late-hull':
                    page.screenshot(path=str(OUT / '02-late-torpedo-travel.png'))
            wait_elapsed(page, fx, fx['torpedo']['duration'] + 90)
            calls = page.evaluate('id=>callbacks.filter(c=>c.type==="impact"&&c.options.eventId===id)', fx['id'])
            contacts = [c['options']['cellIndex'] for c in calls]
            collision_only = [c for c in calls if c['options']['collisionOnly']]
            check(contacts == sorted(set(contacts)) and all(cell <= expected_cell and cell in wanted for cell in contacts)
                  and len(calls) == len(fx['impactSchedule']),
                  f'{label}: every actual contact sounds once in order and none occurs past the stop')
            check(all(c['time'] >= fx['startedAt'] + next(p['at'] for p in fx['impactSchedule'] if p['cell'] == c['options']['cellIndex']) - 2 for c in calls),
                  f'{label}: no impact callback precedes its visual contact')
            after = effect(page, 'torpedo')
            check(after is None or not after['torpedo']['visible'], f'{label}: model and wake end with travel')
            if setup in ['wreck', 'damaged']:
                check(not collision_only and all(c['options']['cellIndex'] != expected_cell for c in calls)
                      and expected_cell not in event['cells'] and not event['hits'],
                      f'{label}: an existing hull stops the torpedo without repeated explosion or sound')
            else:
                check(not collision_only, f'{label}: fresh contacts need no duplicate collision callback')
            if setup == 'damaged':
                public = game.player(group[0]['view'], defender['player_id'])['board']
                check(public['cells'][89] == 'unknown' and not any(89 in ship['cells'] for ship in public['ships']),
                      'The intact cell behind an already damaged obstacle remains private')
            if setup == 'mine':
                mine = effect(page, 'mine', 'mine')
                wait_elapsed(page, mine, max(p['at'] for p in mine['impactSchedule']) + 100)
                mine_calls = page.evaluate('id=>callbacks.filter(c=>c.type==="impact"&&c.options.eventId===id)', mine['id'])
                check(len(mine_calls) == len(mine['impactSchedule'])
                      and min(c['time'] for c in mine_calls) >= mine['startedAt'] + mine['mine']['counterstrikeAt'] - 2,
                      'The stopped torpedo preserves per-cell contacts of the direct counterblast')
            check(all(client['page'].evaluate('scene.snapshot.camera') == baseline for client, baseline in zip(group, baselines)),
                  f'{label}: weapon effects do not move any client camera')
            cases.append({'name': label, 'trajectory': event['trajectory'], 'fresh_cells': event['cells'],
                          'duration_ms': fx['torpedo']['duration'], 'speed': fx['torpedo']['speed'],
                          'impact_callbacks': len(calls), 'cosmetic_collisions': len(collision_only)})
            close_clients(group)

        check(not errors, 'No JavaScript errors occurred in any of the three-client scenarios')
        report = {'version': '0.6.0', 'preview_only': True, 'checks': checks, 'count': len(checks), 'errors': errors,
                  'server_version': server.health['version'], 'server_binary_sha256': server.binary_sha256,
                  'scene_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest(),
                  'cases': cases, 'screenshots': sorted(p.name for p in OUT.glob('*.png')),
                  'scope': 'Real Rust HTTP actions with three independently projected renderer clients. Full-app WebAudio is checked separately.'}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    print('SCENE V0.6.0 PASS', len(checks), flush=True)


if __name__ == '__main__':
    main()
