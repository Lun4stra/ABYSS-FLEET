#!/usr/bin/env python3
"""Observe real canvas typography and resize anchors, including landscape HUD space."""
import base64
import hashlib
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts' / 'scene-readability-v060'
CHECKS, ERRORS, CASES = [], [], []


def check(condition, message):
    assert condition, message
    CHECKS.append(message)
    print('PASS', message, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**browser_options())
        page = browser.new_page(viewport={'width': 1920, 'height': 850}, device_scale_factor=1)
        page.on('pageerror', lambda error: ERRORS.append(str(error)))
        page.set_content('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#07131d}canvas{display:block;width:100vw;height:100vh}</style><canvas></canvas>')
        fonts = [{'family': family, 'weight': weight, 'data': base64.b64encode((ROOT / 'web/assets' / filename).read_bytes()).decode()}
                 for family, weight, filename in [('Interface', '400', 'interface-regular.ttf'), ('Interface', '600', 'interface-semibold.ttf'), ('Terminal', '400', 'terminal-regular.ttf')]]
        page.evaluate('''async fonts=>{for(const f of fonts){const face=new FontFace(f.family,'url(data:font/ttf;base64,'+f.data+')',{weight:f.weight});await face.load();document.fonts.add(face);}}''', fonts)
        for name in ['models3d.js', 'models3d-objects.js', 'scene.js']:
            page.add_script_tag(path=str(ROOT / 'web' / name))
        page.evaluate('''()=>{
          window.scene=new BattleScene(document.querySelector('canvas'));cancelAnimationFrame(scene.raf);
          const names=['КАПИТАН','МАКСИМАЛЬНО ДЛИННЫЙ НИКНЕЙМ','ПРИБОЙ','РИФ','БАКЕН','ШТИЛЬ','ФАРВАТЕР'];
          window.state={id:'readability',revision:1,phase:'battle',format:'free_for_all',you:'p0',current_player_id:'p1',events:[],players:names.map((name,i)=>({id:'p'+i,name,alive:true,allied:i===0,remaining_ships:10,remaining_decks:20,ping_ms:i*17+27,connected:true,board:{cells:Array(100).fill('unknown'),ships:[]}}))};
          scene.setState(state);window.labels=[];window.drawingBoard=null;
          const drawLabels=scene.drawBoardLabels.bind(scene);scene.drawBoardLabels=(c,b,turn)=>{drawingBoard=b.id;drawLabels(c,b,turn);drawingBoard=null;};
          const fill=scene.ctx.fillText.bind(scene.ctx);scene.ctx.fillText=(text,x,y,...args)=>{
            if(drawingBoard&&text){const m=scene.ctx.getTransform(),box=scene.ctx.measureText(text),font=Number(scene.ctx.font.match(/([0-9.]+)px/)[1]);
              labels.push({board:drawingBoard,text,fontPx:font*Math.hypot(m.a,m.b)/scene.dpr,name:scene.ctx.font.includes('Interface'),
                left:(m.a*(x-box.actualBoundingBoxLeft)+m.e)/scene.dpr,right:(m.a*(x+box.actualBoundingBoxRight)+m.e)/scene.dpr,
                top:(m.d*(y-box.actualBoundingBoxAscent)+m.f)/scene.dpr,bottom:(m.d*(y+box.actualBoundingBoxDescent)+m.f)/scene.dpr});}
            return fill(text,x,y,...args);
          };
          window.capture=()=>{labels=[];scene.draw(1);return {labels,snapshot:scene.snapshot};};
        }''')

        for width, height, count, label in [(1920, 850, 7, 'desktop-1920'), (1366, 528, 7, 'desktop-1366'),
                                           (844, 172, 4, 'landscape-172'), (844, 210, 4, 'landscape-210'),
                                           (1024, 640, 2, 'duel-large'), (1920, 850, 7, 'desktop-restored')]:
            page.set_viewport_size({'width': width, 'height': height})
            page.evaluate('n=>{scene.setState({...structuredClone(state),revision:scene.state.revision+1,players:state.players.slice(0,n)});scene.resize();}', count)
            measured = page.evaluate('capture()')
            labels, snap = measured['labels'], measured['snapshot']
            names = [item for item in labels if item['name']]
            check(len(names) == count and all(item['fontPx'] >= 17.99 for item in names),
                  label + ': every visible fleet has an actual canvas name font of at least 18 CSS px')
            check(all(item['fontPx'] >= 12.99 for item in labels if not item['name']),
                  label + ': axes, ping, status and fleet counts remain at least 13 CSS px')
            check(all(item['left'] >= -1 and item['top'] >= -1 and item['right'] <= width + 1 and item['bottom'] <= height + 1 for item in labels),
                  label + ': all measured text bounds stay inside the resized canvas')
            check(all(not (item['left'] < b['screen']['x'] + b['screen']['size'] and item['right'] > b['screen']['x']
                           and item['top'] < b['screen']['y'] + b['screen']['size'] and item['bottom'] > b['screen']['y'])
                      for b in snap['boards'] for item in labels),
                  label + ': labels do not cover any playable grid cell')
            check(all(a['board'] != b['board'] or a is b or a['right'] <= b['left'] + .1 or b['right'] <= a['left'] + .1
                      or a['bottom'] <= b['top'] + .1 or b['bottom'] <= a['top'] + .1 for a in labels for b in labels),
                  label + ': names, ping, status, axes and counters do not overlap one another')
            page.screenshot(path=str(OUT / (label + '.png')))
            CASES.append({'name': label, 'viewport': {'width': width, 'height': height}, 'boards': count, 'labels': labels})
            if label in ['landscape-172', 'desktop-restored']:
                focused = page.evaluate('scene.focusBoard("p0");capture().labels.filter(p=>p.board==="p0")')
                check(all(item['left'] >= -1 and item['top'] >= -1 and item['right'] <= width + 1 and item['bottom'] <= height + 1 for item in focused),
                      label + ': focusing a field also reserves the enlarged header and footer')

        page.evaluate('scene.zoom(.1);capture()')
        check(page.evaluate('labels.every(p=>p.fontPx>=(p.name?17.99:12.99))'),
              'Zooming out preserves the same readable screen font minimums')

        # A resize mid-flight must preserve clocks and both public board anchors.
        page.evaluate('''()=>{scene.fit();window.before=structuredClone(scene.state);scene.addEffect({id:900,kind:'attack',weapon:'cannon',actor_id:'p2',target_id:'p3',x:4,y:4,cells:[44],hits:[]},before);
          window.flightBefore={start:scene.effects[0].start,blockingAt:scene.effects[0].blockingAt};}''')
        page.set_viewport_size({'width': 844, 'height': 210})
        page.evaluate('scene.resize()')
        check(page.evaluate('''()=>{const f=scene.effects[0],actor=scene.boards.find(b=>b.id==='p2'),target=scene.boards.find(b=>b.id==='p3');return f.start===flightBefore.start&&f.blockingAt===flightBefore.blockingAt&&f.actor===actor&&f.target===target&&Math.abs(f.launch.x-actor.x-160)<.01&&Math.abs(f.launch.y-actor.y-160)<.01&&Math.abs(f.center.x-target.x-144)<.01&&Math.abs(f.center.y-target.y-144)<.01;}'''),
              'Resizing during a shot preserves its clock and re-anchors the correct actor and target fields')
        page.evaluate('''()=>{scene.effects=[];for(const [i,weapon] of ['bomber','fighter','nuke'].entries())scene.addEffect({id:901+i,kind:'attack',weapon,actor_id:i===1?'p2':'p0',target_id:'p3',x:4,y:4,cells:abyssFootprint(weapon,4,4),hits:[]},before);
          window.airBefore=scene.effects.map(f=>({id:f.id,start:f.start,blockingAt:f.blockingAt,impacts:f.impacts.map(p=>({i:p.i,at:p.at})),direction:f.direction}));}''')
        page.set_viewport_size({'width': 1366, 'height': 528})
        page.evaluate('scene.resize()')
        check(page.evaluate('''scene.effects.every(f=>{const before=airBefore.find(p=>p.id===f.id),target=scene.boards.find(b=>b.id==='p3');return before.start===f.start&&before.blockingAt===f.blockingAt&&before.direction===f.direction&&JSON.stringify(before.impacts)===JSON.stringify(f.impacts.map(p=>({i:p.i,at:p.at})))&&f.target===target&&Math.abs(f.center.x-target.x-144)<.01&&Math.abs(f.center.y-target.y-144)<.01;})'''),
              'Aircraft resize preserves every authoritative contact time and its target-board projection')
        check(page.evaluate('''scene.snapshot.effects.every(f=>Math.min(f.aircraft.start.x,f.aircraft.end.x)<0&&Math.max(f.aircraft.start.x,f.aircraft.end.x)>scene.viewport.width)'''),
              'Resized own and foreign aircraft still traverse the complete viewport in their original directions')
        check(not ERRORS, 'Readability, zoom and live-effect resize produce no JavaScript errors')
        (OUT / 'report.json').write_text(json.dumps({'count': len(CHECKS), 'checks': CHECKS, 'errors': ERRORS,
              'scene_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest(),
              'scope': 'Client fixture using bundled production fonts and measured CanvasRenderingContext2D bounds.',
              'cases': CASES}, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    print('READABILITY PASS', len(CHECKS), flush=True)


if __name__ == '__main__':
    main()
