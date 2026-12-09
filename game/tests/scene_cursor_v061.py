#!/usr/bin/env python3
"""Verify allied Bibata artwork, hotspot, color and existing movement semantics."""
import hashlib
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts/scene-cursor-v061'
REPORT = {'version': '0.6.1', 'scope': 'Real production Canvas renderer and Bibata Path2D artwork against controlled private team projections.', 'checks': [], 'errors': []}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(ok, name):
    REPORT['checks'].append({'name': name, 'ok': bool(ok)})
    print(('PASS ' if ok else 'FAIL ') + name, flush=True)
    assert ok, name


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    REPORT['source_sha256_at_start'] = {name: sha(ROOT / 'web' / name) for name in ['scene.js', 'cursors.js']}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**browser_options())
            context = browser.new_context(viewport={'width': 1200, 'height': 820}, device_scale_factor=1)
            page = context.new_page()
            page.on('pageerror', lambda error: REPORT['errors'].append(str(error)))
            page.set_content('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#061822}canvas#battle{display:block;width:1200px;height:720px}</style><canvas id="battle"></canvas>''')
            for name in ['cursors.js', 'models3d.js', 'models3d-objects.js', 'scene.js']:
                page.add_script_tag(path=str(ROOT / 'web' / name))
            page.evaluate('''() => {
              window.scene=new BattleScene(document.querySelector('#battle'));
              cancelAnimationFrame(scene.raf);
              const player=(id,name,team_id,allied,cells=[])=>({id,name,team_id,allied,alive:true,remaining_ships:10,remaining_decks:20,
                cursor_color:'#61e5c4',connected:true,ping_ms:27,board:{cells:Array.from({length:100},(_,i)=>cells.includes(i)?'ship':'unknown'),ships:allied?[{cells,sunk:false}]:[]}});
              scene.setState({id:'cursor-test',revision:1,phase:'battle',format:'teams',mode:'advanced',you:'me',current_player_id:'me',current_team_id:1,
                players:[player('me','КАПИТАН',1,true,[0,1,2,3]),player('ally','СЕВЕР',1,true,[10,11,12]),player('enemy','ПРИБОЙ',2,false)],events:[],planning:{active:true,required:2,submitted:0},team_intents:[]});
              window.intent={player_id:'ally',nickname:'СЕВЕР',cursor_color:'#61e5c4',weapon:null,target_id:'',x:0,y:0,targets:[],committed:false,cursor:{board_id:'enemy',x:4.5,y:5.5}};
              scene.setTeamIntents([structuredClone(intent)]);
              window.comparePointer=(scale,color)=>{
                const actual=document.createElement('canvas'),expected=document.createElement('canvas');actual.width=expected.width=140;actual.height=expected.height=100;
                const a=actual.getContext('2d'),e=expected.getContext('2d'),board=scene.boards.find(b=>b.id==='enemy'),old=scene.camera.scale;
                scene.camera.scale=scale;
                a.setTransform(scale,0,0,scale,20-(board.x+intent.cursor.x*32)*scale,20-(board.y+intent.cursor.y*32)*scale);
                scene.drawAllyPointer(a,intent.cursor,{...intent,cursor_color:color},1);
                AbyssCursor.draw(e,20,20,color,28);scene.camera.scale=old;
                const aa=a.getImageData(0,0,64,48).data,bb=e.getImageData(0,0,64,48).data;let different=0,painted=0,lastRow=-1,premulError=0,alphaError=0;
                const bounds=()=>({left:64,top:48,right:-1,bottom:-1}),ab=bounds(),eb=bounds();
                for(let i=0;i<aa.length;i+=4){
                  for(let j=0;j<4;j++)if(aa[i+j]!==bb[i+j])different++;
                  for(let j=0;j<3;j++)premulError+=Math.abs(aa[i+j]*aa[i+3]/255-bb[i+j]*bb[i+3]/255);
                  alphaError+=Math.abs(aa[i+3]-bb[i+3]);
                  const x=(i/4)%64,y=Math.floor(i/4/64);
                  for(const [pixels,b]of[[aa,ab],[bb,eb]])if(pixels[i+3]>4){b.left=Math.min(b.left,x);b.right=Math.max(b.right,x);b.top=Math.min(b.top,y);b.bottom=Math.max(b.bottom,y);}
                  if(bb[i+3]>0){painted++;lastRow=Math.max(lastRow,y);}
                }
                const tag=a.getImageData(22,50,1,1).data;
                return {different,painted,lastRow,labelBelow:tag[3]>0,hotspot:AbyssCursor.hotspot('default',28),
                  premulError:premulError/(64*48*3),alphaError:alphaError/(64*48),boundsMatch:JSON.stringify(ab)===JSON.stringify(eb)};
              };
            }''')
            check(page.evaluate('AbyssCursor.DEFAULT_COLOR==="#61e5c4"'), 'The shared default cursor is the second mint profile swatch')
            for scale in [.25, 1, 2.4]:
                result = page.evaluate('scale=>comparePointer(scale,"#61e5c4")', scale)
                REPORT.setdefault('comparisons', {})[str(scale)] = result
                # Matrix multiplication at fractional scales produces tiny
                # antialiasing differences even for the same Path2D geometry.
                check(result['premulError'] < .2 and result['alphaError'] < .2 and result['boundsMatch'] and result['painted'] > 200,
                      'Allied cursor matches shared Bibata geometry and hotspot within rasterization tolerance at scale ' + str(scale))
            result = page.evaluate('comparePointer(.7,"#83a8ff")')
            check(result['premulError'] < .2 and result['alphaError'] < .2 and result['boundsMatch'] and result['painted'] > 200, 'An applied custom ally color renders through the same Bibata artwork')
            check(result['lastRow'] < 49 and result['labelBelow'], 'The ally nickname is placed below the complete cursor rather than over its body')
            page.evaluate('scene.setTeamIntents([{...structuredClone(intent),cursor_color:"bad-color"},{...structuredClone(intent),player_id:"enemy",nickname:"HIDDEN"}])')
            check(page.evaluate('scene.teamIntents.length===1&&scene.teamIntents[0].cursor_color==="#61e5c4"'), 'Fallback color is mint and opposing pointer payloads are still excluded')
            page.evaluate('''()=>{scene.remotePointers.clear();scene.setTeamIntents([{...structuredClone(intent),cursor:{board_id:'enemy',x:2,y:3}}]);scene.setTeamIntents([{...structuredClone(intent),cursor:{board_id:'enemy',x:8,y:7}}]);}''')
            movement = page.evaluate('''()=>{const p=scene.remotePointers.get('ally');return {start:scene.remotePointerAt(p,p.at),middle:scene.remotePointerAt(p,p.at+55),end:scene.remotePointerAt(p,p.at+110)};}''')
            REPORT['movement'] = movement
            check(movement['start']['x'] == 2 and movement['middle']['x'] == 5 and movement['end']['x'] == 8, 'The replacement cursor preserves smooth 110 ms movement without an initial jump')
            check(movement['start']['y'] == 3 and movement['middle']['y'] == 5 and movement['end']['y'] == 7, 'Cursor interpolation preserves both coordinates')
            page.evaluate('scene.setTeamIntents([structuredClone(intent)])');page.wait_for_timeout(170);page.evaluate('scene.draw(performance.now()/1000)')
            page.screenshot(path=str(OUT / 'allied-bibata-mint.png'))
            page.evaluate('scene.setTeamIntents([{...structuredClone(intent),cursor_color:"#83a8ff"}])');page.wait_for_timeout(170);page.evaluate('scene.draw(performance.now()/1000)')
            page.screenshot(path=str(OUT / 'allied-bibata-custom.png'))
            check(not REPORT['errors'], 'Allied Bibata rendering and movement complete without JavaScript errors')
            page.evaluate('scene.destroy()');browser.close()
    finally:
        REPORT['source_sha256'] = {name: sha(ROOT / 'web' / name) for name in ['scene.js', 'cursors.js']}
        REPORT['count'] = len(REPORT['checks'])
        (OUT / 'report.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2) + '\n')
    assert REPORT['source_sha256'] == REPORT['source_sha256_at_start'], 'Source changed during cursor rendering run'
    print('ALL',len(REPORT['checks']),'CHECKS PASSED',flush=True)


if __name__ == '__main__':
    main()
