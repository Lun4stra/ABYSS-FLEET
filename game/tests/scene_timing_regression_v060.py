#!/usr/bin/env python3
"""Real host/renderer action-clock, rejoin and aiming checks for 0.6.0.

No game state, animation time or server clock is fabricated. Delayed viewers
request an ordinary current projection after waiting real time. Canvas hooks
only observe callbacks, masks and routes.
"""
import hashlib
import json
import os
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'scene-timing-regression-v060'
game.OUT = OUT
game.BASE = "http://127.0.0.1:8933"
checks, errors, cases = [], [], []


def check(condition, message):
    assert condition, message
    checks.append(message)
    print('PASS', message, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('RATING_FILE', str(OUT / 'ratings.json'))
    with game.RunningServer('scene-timing-regression-v060') as server, sync_playwright() as pw:
        check(server.health['version'] == '0.6.0', 'Timing checks use the real 0.6.0 Rust host')
        options = game.browser_options()
        options['args'] += ['--disable-background-timer-throttling', '--disable-renderer-backgrounding']
        browser = pw.chromium.launch(**options)
        context = browser.new_context(viewport={'width': 1600, 'height': 850}, device_scale_factor=1)

        def fresh_page(width=1600, height=850):
            page = context.new_page()
            page.set_viewport_size({'width': width, 'height': height})
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#07131d}canvas{display:block;width:100vw;height:100vh;touch-action:none}</style><canvas></canvas>')
            for name in ['models3d.js', 'models3d-objects.js', 'scene.js']:
                page.add_script_tag(path=str(ROOT / 'web' / name))
            page.evaluate("""()=>{
              window.resetScene=()=>{
                window.scene?.destroy();window.calls=[];window.frames=[];
                window.scene=new BattleScene(document.querySelector('canvas'),{
                  onLaunch:(key,options)=>calls.push({type:'launch',key,options,time:performance.now()}),
                  onImpact:(key,hit,options)=>calls.push({type:'impact',key,hit,options,time:performance.now()}),
                  onRelease:(key,options)=>calls.push({type:'release',key,options,time:performance.now()}),
                  onTap:hit=>calls.push({type:'tap',hit,time:performance.now()}),
                  onInvalidTap:hit=>calls.push({type:'invalid',hit,time:performance.now()})
                });
                const draw=scene.draw.bind(scene);scene.draw=t=>{draw(t);const s=scene.snapshot;
                  frames.push({time:performance.now(),blocking:s.hasBlockingAnimation,remaining:s.blockingDuration,
                    effects:s.effects.map(f=>({id:f.id,elapsed:f.elapsed,pending:f.pendingCells.length,aircraft:f.aircraft,payloads:f.payloads}))});
                  if(frames.length>1800)frames.shift();
                };
              };resetScene();
            }""")
            return page

        sessions = game.setup_match(3, name='Общие часы атаки')
        host, defender, observer = sessions
        game.endpoint(defender, 'fleet', {'ships': game.fleet(0), 'mines': [], 'aa': []})
        game.endpoint(defender, 'ready', {'ready': True})
        game.endpoint(host, 'start')
        pages = [fresh_page(), fresh_page(1120, 720), fresh_page(1440, 760)]
        views = [game.getstate(session) for session in sessions]
        for page, view in zip(pages, views):
            page.evaluate('s=>scene.setState(s)', view)
        late = fresh_page(1280, 740)

        def sync(index, fresh=False):
            previous = views[index]
            view = game.getstate(sessions[index])
            ids = {e['id'] for e in previous['events']}
            events = [] if fresh else [e for e in view['events'] if e['id'] not in ids]
            pages[index].evaluate('v=>scene.setState(v.state,v.previous,v.events)',
                                  {'state': view, 'previous': previous, 'events': events})
            views[index] = view
            return view

        def sync_all(fresh=False):
            return [sync(i, fresh) for i in range(3)]

        def fx(page, event_id):
            return page.evaluate('id=>scene.snapshot.effects.find(f=>f.id===String(id))', event_id)

        def wait_elapsed(page, event_id, elapsed):
            page.wait_for_function('v=>scene.snapshot.effects.some(f=>f.id===String(v.id)&&f.elapsed>=v.elapsed)',
                                   arg={'id': event_id, 'elapsed': elapsed}, timeout=12000)

        def raw_action(session, target, cell):
            return game.endpoint(session, 'action', {'weapon': 'cannon', 'target_id': target['player_id'],
                                                    'x': cell % 10, 'y': cell // 10})

        # First shot is a sink, so both a combo and its free perimeter are timed.
        response = game.direct_action(host, 'cannon', defender, 49)
        attack = next(e for e in response['events'][::-1] if e['kind'] == 'attack')
        action_id = attack['animation']['action_id']
        check(attack['animation']['ends_at_ms'] - attack['animation']['started_at_ms'] == 850,
              'A basic cannon event ends at 850 ms, excluding separately required perimeter contacts')
        sync_all()
        check(all(v['current_player_id'] == host['player_id'] and v['pending_action']['action_id'] == action_id for v in views),
              'All viewers retain the firing player while the cannon and perimeter are pending')
        check(all(p.evaluate('scene.hasBlockingAnimation') for p in pages),
              'The scene exposes a blocking action on every client')
        point = pages[0].evaluate('id=>scene.projectCell(id,30)', defender['player_id'])
        pages[0].mouse.click(point['x'], point['y'])
        check(not pages[0].evaluate('calls.some(c=>c.type==="tap")'),
              'A canvas click cannot launch another attack during the existing flight')
        try:
            raw_action(host, defender, 30)
            rejected = False
        except game.ApiError:
            rejected = True
        check(rejected and game.getstate(host)['revision'] == response['revision'],
              'The real host also rejects an early combo shot without changing revision')
        wait_elapsed(pages[0], attack['id'], 720)
        check(game.getstate(host)['pending_action'] is not None and pages[0].evaluate('scene.hasBlockingAnimation'),
              'A sunk-ship perimeter keeps the turn until its final required contact')
        ready = game.wait_action_ready(host)
        sync_all()
        check(ready['current_player_id'] == host['player_id'] and not ready['pending_action']
              and not pages[0].evaluate('scene.hasBlockingAnimation'),
              'The cannon hit combo becomes available only after the authoritative deadline')

        # A sink and its perimeter must not produce selectable ordinary targets.
        cleared = next(i for i, kind in enumerate(game.player(ready, defender['player_id'])['board']['cells'])
                       if kind == 'cleared_water')
        for cell, label in [(49, 'sunk hull'), (cleared, 'cleared perimeter')]:
            point = pages[0].evaluate('v=>scene.projectCell(v.id,v.cell)', {'id': defender['player_id'], 'cell': cell})
            pages[0].mouse.move(point['x'], point['y'])
            hit = pages[0].evaluate('p=>scene.hitTest(p.x,p.y)', point)
            snap = pages[0].evaluate('scene.snapshot')
            check(not hit['valid'] and hit['reason'] and not snap['previewCells']
                  and snap['focusId'] == defender['player_id'],
                  f'Ordinary aiming rejects the {label} but still focuses the chosen field')
        taps = pages[0].evaluate('calls.filter(c=>c.type==="tap").length')
        pages[0].mouse.click(point['x'], point['y'])
        check(pages[0].evaluate('calls.filter(c=>c.type==="tap").length') == taps,
              'Clicking cleared water does not dispatch the attack callback')
        before_revision = ready['revision']
        try:
            raw_action(host, defender, cleared)
            rejected = False
        except game.ApiError:
            rejected = True
        check(rejected and game.getstate(host)['revision'] == before_revision,
              'Cleared water is also rejected by the host after the animation gate unlocks')
        game.direct_action(host, 'cannon', defender, 0)
        game.wait_action_ready(host)
        sync_all()
        hit = pages[0].evaluate('id=>scene.cellValidity(id,0)', defender['player_id'])
        check(not hit['valid'] and hit['cellKind'] == 'hit', 'A surviving hit cell cannot be fired at again')
        game.direct_action(host, 'cannon', defender, 30)
        check(game.getstate(host)['current_player_id'] == host['player_id'], 'A miss holds the actor until its visual deadline')
        ready = game.wait_action_ready(host)
        sync_all()
        check(ready['current_player_id'] == defender['player_id']
              and not pages[0].evaluate('id=>scene.cellValidity(id,30).valid', defender['player_id']),
              'After the miss completes, the next player owns the turn and used water is invalid')
        camera = pages[0].evaluate('scene.snapshot.camera')
        pages[0].mouse.move(point['x'], point['y'])
        pages[0].mouse.wheel(0, -180)
        pages[0].mouse.down(button='right')
        pages[0].mouse.move(point['x'] + 35, point['y'] + 20, steps=3)
        pages[0].mouse.up(button='right')
        check(pages[0].evaluate('scene.snapshot.camera') != camera,
              'Invalid aiming never disables real wheel zoom or right-drag camera movement')

        # Earn points through ordinary hits, including eliminating an opponent.
        # The eliminated third participant remains a real spectator projection.
        game.rotate_to(sessions, host)
        for cell in [i for ship in game.fleet(2) for i in ship]:
            game.direct_action(host, 'cannon', observer, cell)
        game.wait_action_ready(host)
        sync_all(fresh=True)
        check(not game.player(views[0], observer['player_id'])['alive'],
              'The third aircraft viewer is an eliminated player with no privileged enemy hulls')
        for i, page in enumerate(pages):
            page.mouse.move(400, 360)
            page.mouse.wheel(0, [-120, 100, -260][i])
        baselines = [page.evaluate('scene.snapshot.camera') for page in pages]
        response = game.direct_action(host, 'bomber', defender, 44)
        attack = next(e for e in response['events'][::-1] if e['kind'] == 'attack' and e['weapon'] == 'bomber')
        sync_all()
        effects = [fx(page, attack['id']) for page in pages]
        check(all(f['aircraft']['duration'] == 2200 and f['blockingAt'] == 2200 for f in effects),
              'Bomber duration and its action endpoint are identical at three different viewports and zoom levels')
        check([f['aircraft']['direction'] for f in effects] == [1, -1, -1],
              'Own aircraft fly left to right and both foreign projections fly right to left')
        for i, f in enumerate(effects):
            air = f['aircraft']
            check(all(p['fallDuration'] == 500 and p['releaseAt'] == 650 and p['impactAt'] == 1150
                      and abs(p['releasePosition']['x'] - p['impactPosition']['x']) > 1 for p in f['payloads']),
                  f'Aircraft viewer {i + 1}: every bomb has the shared half-second diagonal fall')
            width = pages[i].viewport_size['width']
            check(min(air['start']['x'], air['end']['x']) < 0 and max(air['start']['x'], air['end']['x']) > width,
                  f'Aircraft viewer {i + 1}: the continuous route starts and finishes outside the viewport')
        wait_elapsed(pages[0], attack['id'], 780)
        # A current server projection arrives after release but before impact.
        delayed = game.getstate(observer)
        joined = late.evaluate('v=>{scene.setState(v.state);const f=scene.effects.find(f=>f.id===String(v.id)),cells=scene.visualCells(f.target);return {effect:scene.snapshot.effects.find(f=>f.id===String(v.id)),mask:f.impacts.every(p=>cells[p.i]===f.beforeCells[p.i]),differences:f.impacts.filter(p=>cells[p.i]!==f.beforeCells[p.i]).map(p=>({cell:p.i,actual:cells[p.i],before:f.beforeCells[p.i]})),calls:[...calls]};}', {'state': delayed, 'id': attack['id']})
        resumed = joined['effect']
        check(resumed['initialElapsed'] >= 700 and resumed['initialElapsed'] < 1150
              and resumed['pendingCells'] and any(p['visible'] for p in resumed['payloads']),
              'A joining viewer resumes falling payloads at the real shared progress')
        calls = joined['calls']
        launch = next(c for c in calls if c['type'] == 'launch')
        check(not any(c['type'] in ['release', 'impact'] for c in calls)
              and abs(launch['options']['duration'] * 1000 - (2200 - resumed['initialElapsed'])) < 2,
              'Late joining does not replay the release and starts only the remaining engine loop')
        (OUT / 'late-join-mask.json').write_text(json.dumps(joined, ensure_ascii=False, indent=2) + '\n')
        check(joined['mask'], 'Initial pending restoration hides fresh damage before the remaining contacts')
        wait_elapsed(pages[0], attack['id'], 1300)
        late.evaluate('resetScene()')
        delayed = game.getstate(observer)
        late.evaluate('s=>scene.setState(s)', delayed)
        resumed = fx(late, attack['id'])
        check(resumed['initialElapsed'] >= 1200 and not resumed['pendingCells']
              and resumed['skippedImpacts'] == len(attack['cells'])
              and not late.evaluate('calls.some(c=>c.type==="impact"||c.type==="release")'),
              'Joining after all contacts restores results without replaying old impacts or hiding them again')
        check(game.getstate(host)['current_player_id'] == host['player_id'] and all(page.evaluate('scene.hasBlockingAnimation') for page in pages),
              'The bomber keeps the original actor locked after impact until the aircraft has exited')
        pages[0].screenshot(path=str(OUT / '01-shared-aircraft-timeline.png'))
        game.wait_action_ready(host)
        sync_all()
        check(all(not page.evaluate('scene.hasBlockingAnimation') for page in pages)
              and all(page.evaluate('scene.snapshot.camera') == camera for page, camera in zip(pages, baselines)),
              'The deadline releases all viewer gates without changing any camera')
        calls_before = late.evaluate('calls.length')
        late.evaluate('v=>scene.setState(v.state,null,[v.event])', {'state': game.getstate(observer), 'event': attack})
        check(late.evaluate('calls.length') == calls_before, 'A duplicate completed event cannot restart audio or animation')
        cases.append({'weapon': 'bomber', 'duration_ms': 2200, 'late_elapsed_ms': resumed['initialElapsed'],
                      'impact_cells': len(attack['cells']), 'views': 3})

        # A separate real nuclear action exercises the longer release/drop and
        # the distinction between its 3.2-second lock and cosmetic smoke tail.
        while game.getstate(host)['round'] < 4:
            current = game.getstate(host)['current_player_id']
            game.direct_action(next(s for s in sessions if s['player_id'] == current), 'pass')
        game.rotate_to(sessions, host)
        sync_all(fresh=True)
        check(game.player(views[0], host['player_id'])['combat_points'] >= 30,
              'Nuclear points come from real preceding hits and sinks')
        response = game.direct_action(host, 'nuke', defender, 66)
        attack = next(e for e in response['events'][::-1] if e['kind'] == 'attack' and e['weapon'] == 'nuke')
        sync_all()
        effects = [fx(page, attack['id']) for page in pages]
        check(all(f['aircraft']['duration'] == 3200 and f['payloads'][0]['fallDuration'] == 1500
                  and f['payloads'][0]['releaseAt'] == 650 and f['payloads'][0]['impactAt'] == 2150
                  and f['payloads'][0]['detonateAt'] == 2370 for f in effects),
              'The nuclear aircraft and 1.5-second diagonal payload follow identical server times for every viewer')
        wait_elapsed(pages[0], attack['id'], 1700)
        check(all(fx(page, attack['id'])['pendingCells'] for page in pages)
              and game.getstate(host)['current_player_id'] == host['player_id'],
              'Nuclear damage and the next turn remain unavailable while the payload falls')
        pages[0].screenshot(path=str(OUT / '02-nuclear-sequence.png'))
        game.wait_action_ready(host)
        sync_all()
        check(not pages[0].evaluate('scene.hasBlockingAnimation')
              and pages[0].evaluate('scene.pendingDuration') > 0,
              'Cosmetic nuclear smoke can linger without blocking a completed primary attack')
        cases.append({'weapon': 'nuke', 'duration_ms': 3200, 'drop_ms': 1500, 'views': 3})
        check(not errors, 'No JavaScript errors occurred in action timing, delayed joining or aiming scenarios')
        report = {'version': '0.6.0', 'preview_only': True, 'count': len(checks), 'checks': checks,
                  'errors': errors, 'cases': cases, 'server_binary_sha256': server.binary_sha256,
                  'scene_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest(),
                  'screenshots': sorted(p.name for p in OUT.glob('*.png')),
                  'scope': 'Debug Rust host with real HTTP actions, three authorized renderer views, real elapsed time, ordinary/rejoin action gates and invalid cannon aiming.'}
        (OUT / 'failure.json').unlink(missing_ok=True)
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    print('SCENE TIMING PASS', len(checks), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / 'failure.json').write_text(json.dumps({'error': str(error), 'checks': checks, 'errors': errors}, ensure_ascii=False, indent=2) + '\n')
        raise
