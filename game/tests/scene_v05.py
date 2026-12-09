#!/usr/bin/env python3
"""Validate turn frames, sinking water, staged mines and final fleet reveal.

All game state comes from normal HTTP actions on the Rust host. The isolated
canvas loads the current renderer directly, so UI work can proceed separately.
"""
import json
import os
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'scene-v05'
game.OUT = OUT
checks, errors = [], []


def check(condition, message):
    assert condition, message
    checks.append(message)
    print('PASS', message, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / '04-mine-transfer.png').unlink(missing_ok=True)
    os.environ.setdefault('RATING_FILE', str(OUT / 'ratings.json'))
    with game.RunningServer('scene-v05') as server, sync_playwright() as pw:
        sessions = game.setup_match(3, name='Проверка обновления сцены')
        host, rival, target = sessions
        game.endpoint(host, 'start')
        initial = game.getstate(host)
        check('reveal_all' in initial, 'The running Rust host exposes the new reveal contract')
        browser = pw.chromium.launch(**game.browser_options())
        context = browser.new_context(viewport={'width': 1600, 'height': 850}, device_scale_factor=1)
        pages, views = {}, {}

        def make_page(session):
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#07131d}canvas{display:block;width:1600px;height:850px;touch-action:none}</style><canvas id="scene"></canvas>')
            for name in ['models3d.js', 'models3d-objects.js', 'scene.js']:
                page.add_script_tag(path=str(ROOT / 'web' / name))
            page.evaluate("""() => {
              window.callbacks=[];
              window.scene=new BattleScene(document.querySelector('canvas'),{
                onImpact:(key,hit,options)=>callbacks.push({type:'impact',key,hit,options,time:performance.now()}),
                onPerimeterClear:options=>callbacks.push({type:'perimeter',options,time:performance.now()}),
                onMineTrigger:options=>callbacks.push({type:'mine',options,time:performance.now()}),
                onActionChange:action=>callbacks.push({type:'action',action,time:performance.now()})
              });scene.reduced=false;
              window.drawnLabels=[];
              const originalText=scene.ctx.fillText.bind(scene.ctx);
              scene.ctx.fillText=(text,...args)=>{if(text==='ХОДИТ')drawnLabels.push(text);return originalText(text,...args);};
            }""")
            state = game.getstate(session)
            page.evaluate('state=>scene.setState(state)', state)
            page.wait_for_timeout(120)
            pages[session['player_id']] = page
            views[session['player_id']] = state
            return page

        page = make_page(host)

        def sync(session, animate=True):
            previous = views[session['player_id']]
            state = game.getstate(session)
            seen = {e['id'] for e in previous['events']}
            events = [e for e in state['events'] if e['id'] not in seen] if animate else []
            pages[session['player_id']].evaluate('v=>scene.setState(v.state,v.previous,v.events)',
                                                {'state': state, 'previous': previous, 'events': events})
            views[session['player_id']] = state
            return state, events

        def effect(kind):
            return page.evaluate('kind=>scene.snapshot.effects.filter(f=>f.kind===kind).at(-1)', kind)

        def wait_elapsed(fx, ms):
            page.wait_for_function('v=>scene.snapshot.effects.some(f=>f.id===v.id&&f.elapsed>=v.ms)',
                                   arg={'id': fx['id'], 'ms': ms}, timeout=16000)

        def wait_clear():
            page.wait_for_function('scene.pendingDuration<=0', timeout=20000)

        def board(player_id):
            return page.evaluate('id=>scene.snapshot.boards.find(b=>b.id===id)', player_id)

        baseline = page.evaluate('scene.snapshot.camera')
        page.evaluate('id=>scene.setFocus(id)', rival['player_id'])
        check(board(host['player_id'])['currentTurn'] and board(host['player_id'])['turnBorder'] == '#7ed6dc',
              'Current turn belongs to a separately cyan-framed board')
        check(board(rival['player_id'])['targetBorder'] == '#d5bc7b' and not board(rival['player_id'])['currentTurn'],
              'A different selected target retains its gold frame')
        page.wait_for_timeout(120)
        check(page.evaluate("drawnLabels.length>0"), 'The current board actually draws a readable turn label')
        # Inspect the rendered edge, not only the diagnostics flag.
        cyan_pixels = page.evaluate("""id=>{const b=scene.snapshot.boards.find(b=>b.id===id),s=scene.camera.scale;
          const x=Math.round(b.screen.x-10*s),y=Math.round(b.screen.y+35*s),h=Math.round(230*s);
          const data=scene.ctx.getImageData(x-3,y,7,h).data;let count=0;
          for(let i=0;i<data.length;i+=4)if(data[i+1]>data[i]+35&&data[i+2]>data[i]+35&&data[i+1]>120)count++;
          return count;}""", host['player_id'])
        check(cyan_pixels > 70, 'The current-turn frame is visibly cyan in the rendered canvas pixels')
        page.screenshot(path=str(OUT / '01-turn-versus-target.png'))

        # A real one-cell hull at the field edge generates automatic adjacent water.
        edge_ship = game.fleet(1)[6][0]
        game.direct_action(host, 'cannon', rival, edge_ship)
        state, fresh = sync(host)
        perimeter_event = next(e for e in fresh if e['kind'] == 'sunk_perimeter')
        attack_event = next(e for e in fresh if e['kind'] == 'attack')
        perimeter, shot = effect('sunk_perimeter'), effect('attack')
        check(perimeter_event['cause_event_id'] == attack_event['id'] and perimeter['causedBy'] == shot['id'],
              'Sunk perimeter is linked to its real causing shot')
        expected = set(perimeter_event['cells'])
        check(len(expected) == 5, 'The edge hull clears exactly five in-bounds neighbouring water cells')
        check(not expected.intersection(board(rival['player_id'])['clearedWater']),
              'Automatic water marks stay hidden while the final shell is still flying')
        check(not board(rival['player_id'])['visibleHulls'], 'The enemy hull is not drawn before its sinking impact')
        check(perimeter['startedAt'] + min(p['at'] for p in perimeter['impactSchedule']) >=
              shot['startedAt'] + max(p['at'] for p in shot['impactSchedule']) + 115,
              'Neighbouring splashes start only after the actual sinking contact')
        wait_elapsed(perimeter, max(p['at'] for p in perimeter['impactSchedule']) + 40)
        clear_calls = page.evaluate('id=>callbacks.filter(c=>c.type==="perimeter"&&c.options.eventId===id)', perimeter['id'])
        check({c['options']['cellIndex'] for c in clear_calls} == expected and len(clear_calls) == len(expected),
              'Every newly cleared neighbouring cell receives exactly one separate splash callback')
        check(not page.evaluate('id=>callbacks.some(c=>c.type==="impact"&&c.options.eventId===id)', perimeter['id']),
              'Free water clearing never produces normal combat impact callbacks')
        stats = game.player(state, host['player_id'])['stats']
        check(stats['shots'] == 1 and stats['hits'] == 1 and stats['sunk'] == 1,
              'Automatic perimeter clearing adds no shots, hits or rewards')
        check(expected.issubset(set(board(rival['player_id'])['clearedWater'])),
              'Confirmed empty neighbours remain visibly marked after the splashes')
        page.screenshot(path=str(OUT / '02-sunk-perimeter.png'))
        wait_clear()

        # A missed shot retains its actor until the authoritative animation deadline.
        game.direct_action(host, 'cannon', rival, 54)
        state, _ = sync(host)
        action = page.evaluate('scene.activeAction')
        check(state['current_player_id'] == host['player_id'] and state['pending_action']
              and action['actorId'] == host['player_id']
              and action['targetId'] == rival['player_id'],
              'The pending shot retains the same current and visible firing actor')
        check(board(host['player_id'])['currentTurn'], 'Cyan frame remains on the firing actor during its flight')
        wait_clear()
        check(page.evaluate('scene.activeAction===null'), 'The attack descriptor clears when its visible action ends')
        game.wait_action_ready(host)
        sync(host)
        check(board(rival['player_id'])['currentTurn'], 'Cyan frame advances after the completed primary action')

        # Earn a mine honestly and place it in previously cleared, unshot water.
        game.direct_action(rival, 'cannon', host, 49)
        game.direct_action(rival, 'cannon', host, 0)
        mine_cell = edge_ship + 1
        check(mine_cell in expected, 'The mine fixture is inside the automatically cleared perimeter')
        game.direct_action(rival, 'mine', rival, mine_cell)
        game.rotate_to(sessions, host)
        # Ordinary fire now rejects cleared water. A real paid bomber can still
        # trigger a hidden defense inside its broader footprint.
        for ship in sorted(game.fleet(2), key=len):
            if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 14:
                break
            for cell in ship:
                game.direct_action(host, 'cannon', target, cell)
        game.wait_action_ready(host)
        sync(host, animate=False)
        late = game.request('POST', f'/api/rooms/{host["room_id"]}/join', {'nickname': 'НАБЛЮДАТЕЛЬ'})
        observer = make_page(late)
        page.bring_to_front()
        check(game.player(views[host['player_id']], rival['player_id'])['board']['cells'][mine_cell] == 'cleared_water',
              'The hidden mine does not leak through the known-water marker')
        game.direct_action(host, 'bomber', rival, mine_cell)
        _, events = sync(host)
        sync(late)
        mine = effect('mine')
        trigger = effect('attack')
        check(mine['causedBy'] == trigger['id'], 'The surfaced mine is tied to the exact triggering shot')
        check(not mine['mine']['sourceVisible'] and not mine['mine']['targetVisible'],
              'No mine model appears before the triggering aircraft payload arrives')
        check(mine['startedAt'] + mine['mine']['emergeAt'] >= trigger['startedAt'] + trigger['impactSchedule'][0]['at'] + 65,
              'Mine emergence waits for the real trigger contact')
        wait_elapsed(mine, mine['mine']['emergeAt'] + 130)
        emerge = effect('mine')
        check(emerge['mine']['sourceVisible'] and len(emerge['pendingCells']) == len(mine['impactSchedule']),
              'The mine first becomes visible on its original owner field with counterstrike damage still hidden')
        page.screenshot(path=str(OUT / '03-mine-emerges.png'))
        check(mine['mine']['transferDuration'] == 0 and mine['mine']['transferAt'] is None
              and mine['mine']['arrivalAt'] is None and mine['mine']['position'] is None,
              'The mine has no inter-board projectile or arrival model')
        check(mine['mine']['counterstrikeAt'] - mine['mine']['detonateAt'] == 60,
              'The direct counterblast follows source detonation with a fixed delay')
        wait_elapsed(mine, mine['mine']['counterstrikeAt'] + 90)
        direct = effect('mine')
        check(direct['mine']['counterstrikeVisible'] and not direct['mine']['targetVisible']
              and not direct['mine']['transferVisible'] and not direct['mine']['sourceVisible'],
              'The attacker field shows the counterblast without a flying or arriving mine')
        page.screenshot(path=str(OUT / '04-direct-counterblast.png'))
        wait_elapsed(mine, max(p['at'] for p in mine['impactSchedule']) + 60)
        mine_calls = page.evaluate('id=>callbacks.filter(c=>c.type==="impact"&&c.options.eventId===id)', mine['id'])
        check(len(mine_calls) == len(mine['impactSchedule']) and len({c['options']['cellIndex'] for c in mine_calls}) == len(mine_calls),
              'The counterstrike emits one genuine impact per newly struck cell')
        cues = page.evaluate('id=>callbacks.filter(c=>c.type==="mine"&&c.options.eventId===id)', mine['id'])
        check([c['options']['phase'] for c in cues] == ['reveal', 'detonate', 'counterstrike']
              and cues[0]['time'] <= cues[1]['time'] <= cues[2]['time'] <= min(c['time'] for c in mine_calls),
              'Mine source cues precede one direct counterblast cue and its per-cell contacts')
        page.screenshot(path=str(OUT / '05-mine-counterstrike.png'))
        wait_clear()
        check(page.evaluate('scene.snapshot.camera') == baseline, 'Turns, sinking and the mine sequence never reposition the camera')

        # A forfeited fleet must remain private until the entire match finishes.
        game.endpoint(rival, 'leave')
        sync(host, animate=False)
        check(all(s['sunk'] for s in board(rival['player_id'])['visibleHulls']),
              'A forfeited opponent still does not expose intact ships while battle continues')
        game.rotate_to(sessions, host)
        remaining = game.remaining_cells(target)
        for cell in remaining[:-1]:
            game.direct_action(host, 'cannon', target, cell)
        sync(host, animate=False)
        sync(late, animate=False)
        game.direct_action(host, 'cannon', target, remaining[-1])
        final, _ = sync(host)
        sync(late)
        check(final['phase'] == 'battle' and final['reveal_all'] is False and final['pending_action'],
              'The last hit keeps final hidden geometry private while its animation is pending')
        check(page.evaluate('scene.beginReveal()') is False,
              'A premature reveal request is rejected while the final impact effects remain pending')
        check(all(s['sunk'] for s in board(rival['player_id'])['visibleHulls']),
              'Finished payload geometry stays visually hidden until the explicit overview gate')
        wait_clear()
        game.wait_action_ready(host)
        final, _ = sync(host)
        sync(late)
        check(final['phase'] == 'finished' and final['reveal_all'] is True
              and len(game.player(final, rival['player_id'])['board']['ships']) == 10,
              'The settled finished projection authorizes the intact forfeited fleet')
        check(page.evaluate('scene.beginReveal()') is True, 'Reveal opens after the last visible final-strike effect')
        observer.bring_to_front()
        observer.wait_for_function('scene.pendingDuration<=0', timeout=20000)
        check(observer.evaluate('scene.beginReveal()') is True, 'A spectator can reveal the same final fleet overview')
        page.bring_to_front()
        page.wait_for_timeout(350)
        check(all(len(b['visibleHulls']) == 10 for b in page.evaluate('scene.snapshot.boards')),
              'The final overview draws every ship on every field')
        check(any(not s['sunk'] for s in board(rival['player_id'])['visibleHulls']),
              'Unhit and surviving opponent ships are visible in the final overview')
        check(all(len(b['visibleHulls']) == 10 for b in observer.evaluate('scene.snapshot.boards')),
              'Final reveal also works for an independent spectator view')
        check(page.evaluate('scene.snapshot.camera') == baseline, 'Opening final reveal itself preserves user camera position')
        page.screenshot(path=str(OUT / '06-final-all-fleets.png'))
        check(not errors, 'No JavaScript errors occurred in the rendered scenarios')
        report = {'version': '0.5.0', 'checks': checks, 'count': len(checks), 'errors': errors,
                  'server_binary_sha256': server.binary_sha256,
                  'server_version': server.health.get('version'),
                  'screenshots': sorted(p.name for p in OUT.glob('*.png')),
                  'scope': 'Actual Rust HTTP actions, current standalone scene.js; full UI countdown is tested separately.'}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        browser.close()
    print('SCENE V0.5 PASS', len(checks), flush=True)


if __name__ == '__main__':
    main()
