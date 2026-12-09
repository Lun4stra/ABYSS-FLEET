#!/usr/bin/env python3
"""Verify direct mine retaliation for cannon/torpedo and reduced motion.

Every game result comes from the Rust HTTP host. Frame hooks only observe the
real canvas, public effect timing and visual damage masks; no clock is altered.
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

OUT = ROOT / 'artifacts' / ('scene-mine-hitch-v060' if os.environ.get('ABYSS_MINE_HITCH') == '1' else 'scene-mine-regression-v060')
game.OUT = OUT
game.BASE = "http://127.0.0.1:8932"
checks, errors, cases = [], [], []


def check(condition, message):
    assert condition, message
    checks.append(message)
    print('PASS', message, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('RATING_FILE', str(OUT / 'ratings.json'))
    with game.RunningServer('scene-mine-regression-v060') as server, sync_playwright() as pw:
        check(server.health['version'] == '0.6.0', 'The focused mine test uses the real 0.6.0 host')
        browser = pw.chromium.launch(**game.browser_options())
        page = browser.new_page(viewport={'width': 1600, 'height': 850}, device_scale_factor=1)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0}canvas{display:block;width:1600px;height:850px;touch-action:none}</style><canvas id="scene"></canvas>')
        for name in ['models3d.js', 'models3d-objects.js', 'scene.js']:
            page.add_script_tag(path=str(ROOT / 'web' / name))
        page.evaluate("""()=>{
          window.calls=[];window.frames=[];window.mineDraws=[];
          window.scene=new BattleScene(document.querySelector('canvas'),{
            onImpact:(key,hit,options)=>calls.push({type:'impact',key,hit,options,time:performance.now()}),
            onMineTrigger:options=>calls.push({type:'mine',options,time:performance.now()})
          });
          const mine=scene.drawMine.bind(scene);scene.drawMine=(ctx,x,y,time)=>{
            const fx=scene.effects.find(f=>f.event.kind==='mine');if(fx){
              const m=ctx.getTransform(),r=scene.canvas.getBoundingClientRect();
              const position={x:r.x+(m.a*x+m.c*y+m.e)/scene.dpr,y:r.y+(m.b*x+m.d*y+m.f)/scene.dpr};
              mineDraws.push({id:fx.id,elapsed:fx.elapsed,boardId:scene.hitTest(position.x,position.y)?.playerId||null,position});
            }return mine(ctx,x,y,time);
          };
          const draw=scene.draw.bind(scene);scene.draw=time=>{draw(time);for(const fx of scene.effects.filter(f=>f.event.kind==='mine')){
            const view=scene.snapshot.effects.find(f=>f.id===fx.id),cells=scene.visualCells(fx.target);
            frames.push({id:fx.id,elapsed:fx.elapsed,phase:fx.phase,mine:view.mine,
              pending:view.pendingCells.length,total:view.impactSchedule.length,
              masked:fx.impacts.every(p=>cells[p.i]===fx.beforeCells[p.i])});
          }};
        }""")
        for index, (weapon, reduced) in enumerate([('cannon', False), ('torpedo', False), ('cannon', True), ('torpedo', True)]):
            label = weapon + ('-reduced' if reduced else '-normal')
            if os.environ.get('ABYSS_MINE_CASE') and os.environ['ABYSS_MINE_CASE'] != label:
                continue
            sessions = game.setup_match(3, name='Мина / ' + label)
            host, defender, donor = sessions
            game.endpoint(host, 'start')
            if weapon == 'torpedo':
                for cell in [i for ship in sorted(game.fleet(2), key=len) for i in ship]:
                    if game.player(game.getstate(host), host['player_id'])['combat_points'] >= 12:
                        break
                    game.direct_action(host, 'cannon', donor, cell)
            game.rotate_to(sessions, defender)
            for cell in [49, 40]:
                game.direct_action(defender, 'cannon', host, cell)
            game.direct_action(defender, 'mine', defender, 32)
            game.rotate_to(sessions, host)
            before = game.wait_action_ready(host)
            page.evaluate('v=>{scene.reduced=v.reduced;scene.setState(v.state);calls=[];frames=[];mineDraws=[];}',
                          {'state': before, 'reduced': reduced})
            page.mouse.move(800, 425)
            page.mouse.wheel(0, [-90, 90, -120, 120][index])
            page.wait_for_timeout(40)
            baseline = page.evaluate('scene.snapshot.camera')
            state = game.direct_action(host, weapon, defender, 37 if weapon == 'torpedo' else 32)
            seen = {e['id'] for e in before['events']}
            events = [e for e in state['events'] if e['id'] not in seen]
            effects = page.evaluate('v=>{scene.setState(v.state,v.before,v.events);return scene.snapshot.effects;}',
                                    {'state': state, 'before': before, 'events': events})
            trigger = next(f for f in effects if f['kind'] == 'attack' and f['weapon'] == weapon)
            mine = next(f for f in effects if f['kind'] == 'mine')
            if os.environ.get('ABYSS_MINE_HITCH') == '1':
                page.evaluate('f=>setTimeout(()=>{const end=performance.now()+280;while(performance.now()<end){};window.hitchCompleted=performance.now();},Math.max(0,f.startedAt+f.mine.counterstrikeAt-25-performance.now()))', mine)
            delta = 35 if reduced else 60
            mine_event = next(e for e in events if str(e['id']) == mine['id'])
            check(mine['impactSchedule'] == [{'cell': p['cell'], 'at': p['at_ms'], 'collisionOnly': bool(p.get('collision_only', False))}
                                              for p in mine_event['animation']['impact_offsets_ms']],
                  label + ': every direct counterstrike contact preserves the exact authoritative offset')
            check(mine['targetId'] == host['player_id'] and mine['mine']['sourceId'] == defender['player_id']
                  and mine['causedBy'] == trigger['id'], label + ': the mine belongs to the defender and retaliates on the attacker field')
            check(mine['mine']['counterstrikeAt'] - mine['mine']['detonateAt'] == delta
                  and mine['mine']['counterstrikeDelay'] == delta,
                  label + ': counterblast uses a short fixed delay independent of board distance and zoom')
            check(mine['mine']['transferDuration'] == 0 and mine['mine']['transferAt'] is None
                  and mine['mine']['arrivalAt'] is None and mine['mine']['position'] is None,
                  label + ': there is no moving mine path, travel duration or arrival stage')
            finish = max(p['at'] for p in mine['impactSchedule']) + 110
            page.wait_for_function('v=>scene.snapshot.effects.some(f=>f.id===v.id&&f.elapsed>=v.finish)',
                                   arg={'id': mine['id'], 'finish': finish}, timeout=8000)
            observed = page.evaluate('id=>({frames:frames.filter(f=>f.id===id),draws:mineDraws.filter(f=>f.id===id),calls:calls.filter(c=>c.options.eventId===id)})', mine['id'])
            if os.environ.get('ABYSS_MINE_HITCH') == '1':
                check(page.evaluate('Number.isFinite(window.hitchCompleted)'),
                      label + ': the real 280 ms main-thread hitch completed across the counterstrike')
            (OUT / (label + '-observed.json')).write_text(json.dumps({'mine': mine, 'observed': observed}, ensure_ascii=False, indent=2) + '\n')
            early = [f for f in observed['frames'] if f['elapsed'] < mine['mine']['counterstrikeAt']]
            check(early and all(f['masked'] and f['pending'] == f['total'] for f in early),
                  label + ': all counterstrike cells stay visually masked before the direct explosion')
            check(any(f['mine']['sourceVisible'] for f in observed['frames'])
                  and all(not f['mine']['transferVisible'] and not f['mine']['targetVisible']
                          and f['phase'] not in ['mine-transfer', 'mine-arrival'] for f in observed['frames']),
                  label + ': frames show the original mine but never a flying or arriving object')
            check(observed['draws'] and all(d['boardId'] == defender['player_id']
                                           and d['elapsed'] < mine['mine']['detonateAt'] for d in observed['draws']),
                  label + ': actual mine-model drawing stays only on the source field before detonation')
            cues = [c for c in observed['calls'] if c['type'] == 'mine']
            hits = [c for c in observed['calls'] if c['type'] == 'impact']
            check([c['options']['phase'] for c in cues] == ['reveal', 'detonate', 'counterstrike']
                  and cues[1]['time'] <= cues[2]['time']
                  and cues[2]['time'] >= mine['startedAt'] + mine['mine']['counterstrikeAt'] - 2,
                  label + ': source cues are followed once by the direct attacker-field explosion cue')
            check(cues[2]['options']['pan'] < cues[1]['options']['pan'],
                  label + ': the counterblast sound comes from the attacker field')
            expected = {p['cell'] for p in mine['impactSchedule']}
            check(len(hits) == len(expected) and {c['options']['cellIndex'] for c in hits} == expected
                  and all(c['time'] >= mine['startedAt'] + next(p['at'] for p in mine['impactSchedule'] if p['cell'] == c['options']['cellIndex']) - 2 for c in hits),
                  label + ': every authoritative counterstrike cell impacts once at its own scheduled contact')
            if weapon == 'torpedo':
                torpedo_calls = page.evaluate('id=>calls.filter(c=>c.type==="impact"&&c.options.eventId===id)', trigger['id'])
                check(trigger['torpedo']['trajectory']['cells'] == [30, 31, 32]
                      and {c['options']['cellIndex'] for c in torpedo_calls} == {30, 31, 32},
                      label + ': the direct mine response does not extend the torpedo past its stop')
            check(page.evaluate('scene.snapshot.camera') == baseline, label + ': the mine sequence preserves the user camera')
            cases.append({'name': label, 'counterstrike_delay_ms': delta,
                          'source_target_distance_px': abs(mine['mine']['sourcePosition']['x'] - mine['mine']['targetPosition']['x']),
                          'impact_callbacks': len(hits), 'mine_model_draws': len(observed['draws'])})
            if label == 'torpedo-normal':
                page.screenshot(path=str(OUT / 'direct-counterblast.png'))
        check(not errors, 'No JavaScript errors occurred in any direct mine scenario')
        report = {'version': '0.6.0', 'preview_only': True, 'checks': checks, 'count': len(checks), 'errors': errors, 'cases': cases,
                  'server_binary_sha256': server.binary_sha256,
                  'scene_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest(),
                  'scope': 'Real HTTP cannon and torpedo mine triggers, normal/reduced, actual mine-model draw calls and damage masks.'}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    print('DIRECT MINE PASS', len(checks), flush=True)


if __name__ == '__main__':
    main()
