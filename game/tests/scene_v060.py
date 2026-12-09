#!/usr/bin/env python3
"""Focused 0.6 renderer and pointer-placement scenarios.

These are deterministic client projection fixtures, not a server integration
claim. HTTP authorization, costs, privacy, and planning are covered by the
separate authoritative integration suite. No testing branches exist in the game.
"""
import hashlib
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts' / 'scene-v060'
CHECKS, ERRORS = [], []
FLEET = [[0, 1, 2, 3], [6, 7, 8], [20, 21, 22], [25, 26],
         [40, 41], [44, 45], [49], [63], [67], [89]]


def check(condition, message):
    assert condition, message
    CHECKS.append(message)
    print('PASS', message, flush=True)


def scripts(page, names):
    page.on('pageerror', lambda error: ERRORS.append(str(error)))
    for name in names:
        page.add_script_tag(path=str(ROOT / 'web' / name))


def placement(context):
    page = context.new_page()
    page.set_content('''<!doctype html><meta charset="utf-8"><style>
      body{margin:0;background:#081c28;color:#b8caca;font:14px Arial}
      main{display:flex;gap:40px;padding:45px}#board{position:relative;width:420px;height:420px;
      background:#153642;outline:1px solid #5b7c86;display:grid;grid-template-columns:repeat(10,1fr)}
      .grid-cell{border:0;border-bottom:1px solid #537d8a44;border-right:1px solid #537d8a44;background:none}
      #palette{width:260px;display:grid;gap:3px}.fleet-piece{display:flex;align-items:center;justify-content:space-between;
      padding:1px 9px;background:#102d38;border:1px solid #35535d;color:#aac2bd}
      .fleet-piece.selected{border-color:#d3bc7d}small{width:40px;font-size:10px}
      </style><main><section><div id="board"></div><p id="status"></p></section><section id="palette" class="fleet-selection"></section></main>''')
    page.add_style_tag(path=str(ROOT / 'web' / 'deployment.css'))
    scripts(page, ['models3d.js', 'deployment.js'])
    page.evaluate('''ships=>{
      const board=document.querySelector('#board'),palette=document.querySelector('#palette');
      board.innerHTML=Array.from({length:100},(_,i)=>'<button class="grid-cell" data-cell="'+i+'"></button>').join('')+'<canvas id="ships"></canvas>';
      palette.innerHTML=FleetDeployment.lengths.map((length,index)=>'<button class="fleet-piece" data-ship-index="'+index+'"><span>'+String(index+1).padStart(2,'0')+'</span><canvas data-ship-model></canvas><small>'+length+' ПАЛ.</small></button>').join('');
      window.changes=[];window.editor=new FleetDeployment({board,canvas:document.querySelector('#ships'),ships,
        paletteRoot:palette,statusElement:document.querySelector('#status'),onChange:(ships,meta)=>changes.push({ships,meta})});
    }''', FLEET)
    page.wait_for_function('editor.snapshot.renderedFrames>0')
    check(page.evaluate('editor.complete'), 'A full imported fleet reports complete')
    page.evaluate('editor.clear()')
    snap = page.evaluate('editor.snapshot')
    check(not snap['complete'] and snap['ships'] == [] and len(snap['slots']) == 10,
          'Clear empties the board while preserving ten stable palette slots')
    check([s['length'] for s in snap['slots']] == [4, 3, 3, 2, 2, 2, 1, 1, 1, 1],
          'Empty slots retain the required ship lengths')
    check(page.evaluate('''[...document.querySelectorAll('[data-ship-model]')].every(c=>{
      const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
      return c.dataset.renderer==='3d'&&data.some((v,i)=>i%4===3&&v>0);
    })'''), 'All palette canvases contain shaded original 3D ship meshes')

    def point(cell):
        return page.evaluate('''cell=>{const r=document.querySelector('#board').getBoundingClientRect();return {x:r.x+(cell%10+.5)*r.width/10,y:r.y+(Math.floor(cell/10)+.5)*r.height/10};}''', cell)

    def drag(index, cell, release=True):
        rect = page.locator(f'[data-ship-index="{index}"]').bounding_box()
        page.mouse.move(rect['x'] + rect['width'] / 2, rect['y'] + rect['height'] / 2)
        page.mouse.down()
        p = point(cell)
        page.mouse.move(p['x'], p['y'], steps=8)
        if release:
            page.mouse.up()
            page.wait_for_function('!editor.snapshot.busy')

    drag(0, 0, False)
    check(page.evaluate('editor.snapshot.preview.valid&&editor.snapshot.preview.cells.join(",")==="0,1,2,3"'),
          'Dragging an unplaced battleship previews four exact deck cells')
    check(page.locator('.fleet-drag-model').count() == 1,
          'The 3D dragged model follows the pointer across palette and board')
    page.mouse.up()
    page.wait_for_function('!editor.snapshot.busy')
    drag(2, 20)
    snap = page.evaluate('editor.snapshot')
    check(not snap['slots'][1]['placed'] and snap['slots'][2]['cells'] == [20, 21, 22],
          'Placing the second cruiser does not consume the first cruiser slot')
    check(len(snap['ships']) == 2 and not snap['complete'],
          'An incomplete fleet exports only placed ships and cannot report ready')
    drag(3, 1, False)
    check(page.evaluate('editor.snapshot.preview.code==="overlap"&&!editor.snapshot.preview.valid'),
          'Palette dragging onto another hull shows an overlap reason')
    page.mouse.up()
    check(page.evaluate('!editor.getSlots()[3].placed&&!editor.snapshot.busy'),
          'Rejecting an unplaced ship leaves its palette identity available')
    drag(4, 40, False)
    page.keyboard.press('r')
    page.wait_for_timeout(60)
    snap = page.evaluate('editor.snapshot')
    check(snap['animation'] and 0 < snap['animation']['progress'] < 1 and snap['preview']['cells'] == [40, 50],
          'R smoothly rotates a palette ship and updates its valid footprint')
    page.wait_for_timeout(190)
    page.mouse.up()
    page.wait_for_function('!editor.snapshot.busy')
    check(page.evaluate('editor.getSlots()[4].cells.join(",")==="40,50"'),
          'A rotated palette drag commits the visible vertical position')
    page.screenshot(path=str(OUT / 'deployment-partial.png'))
    page.evaluate('editor.clear()')
    for index, cells in enumerate(FLEET):
        drag(index, cells[0])
    check(page.evaluate('editor.complete&&editor.getShips().length===10'),
          'Placing every required ship restores the complete fleet state')
    check(page.evaluate('editor.getShips()') == FLEET,
          'Ten independent palette drags preserve exact legal grid geometry')
    check(page.evaluate('!/[c]rosshair|wait|progress|grabbing|grab/.test(getComputedStyle(document.querySelector("#board")).cursor)'),
          'The placement surface uses an ordinary pointer cursor')
    check(page.locator('.fleet-drag-model').count() == 0,
          'All drag model overlays are removed after release')
    page.close()


def scene_cases(context):
    page = context.new_page()
    page.set_content('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#061822}canvas{display:block;width:1500px;height:900px}</style><canvas id="battle"></canvas>''')
    scripts(page, ['models3d.js', 'models3d-objects.js', 'scene.js'])
    page.evaluate('''()=>{
      window.callbacks=[];window.scene=new BattleScene(document.querySelector('canvas'),{
        onTap:p=>callbacks.push({kind:'tap',p}),onCursor:p=>callbacks.push({kind:'cursor',p}),
        onLaunch:(weapon,data)=>callbacks.push({kind:'launch',weapon,data}),
        onBurst:(weapon,data)=>callbacks.push({kind:'burst',weapon,data}),
        onImpact:(weapon,hit,data)=>callbacks.push({kind:'impact',weapon,hit,data})});
      cancelAnimationFrame(scene.raf);
      const player=(id,name,team_id,allied,cells=[])=>({id,name,team_id,allied,alive:true,remaining_ships:10,remaining_decks:20,
        cursor_color:'#88cacc',connected:true,ping_ms:27,board:{cells:Array.from({length:100},(_,i)=>cells.includes(i)?'ship':'unknown'),ships:allied?[{cells,sunk:false}]:[]}});
      window.base={id:'render-test',revision:1,phase:'battle',format:'teams',mode:'advanced',you:'me',current_player_id:'me',current_team_id:1,
        players:[player('me','КАПИТАН',1,true,[0,1,2,3]),player('a','ТАЙФУН',1,true,[10,11,12]),player('b','КОМЕТА',1,true,[20,21]),
        player('enemy','ПРИБОЙ',2,false),player('enemy2','ФАРВАТЕР',2,false)],events:[],planning:{active:true,required:3,submitted:0},team_intents:[]};
      scene.setState(structuredClone(base));scene.draw(1);
      window.resetScene=()=>{scene.effects=[];scene.particles=[];scene.ripples=[];scene.blasts=[];scene.seenAnimations.clear();scene.setSelection(null);scene.setMultiTargets([]);scene.setState({...structuredClone(base),revision:scene.state.revision+1});callbacks=[];};
      window.step=ms=>{const now=performance.now()+ms;for(const f of scene.effects)f.lastFrameAt=now;scene.update(16,now);scene.draw(now/1000);};
      window.eventFor=(weapon,id,cells,extra={})=>({id,kind:'attack',weapon,actor_id:'me',target_id:'enemy',x:4,y:4,cells,hits:[],...extra});
    }''')
    snap = page.evaluate('scene.snapshot')
    check(len(snap['boards']) == 5, 'All team and opposing boards remain visible simultaneously')
    check(len(next(b for b in snap['boards'] if b['id'] == 'a')['visibleHulls']) == 1,
          'An ally projected fleet is drawn in full')
    check(not next(b for b in snap['boards'] if b['id'] == 'enemy')['visibleHulls'],
          'Hidden opposing hulls remain absent from the renderer')
    check(page.evaluate('abyssFootprint("improved",4,4).sort((a,b)=>a-b).join(",")==="34,43,44,45,54"'),
          'Improved cannon previews a centered five-cell plus')
    check(page.evaluate('''[[0,0],[9,9],[4,4]].every(([x,y])=>{const p=abyssFootprint('fighter',x,y);return p.length===12&&new Set(p.map(c=>c%10)).size===6&&new Set(p.map(c=>Math.floor(c/10))).size===2;})'''),
          'Fighter previews an exact 6 by 2 area even against board edges')

    page.evaluate('''()=>{const state=structuredClone(scene.state);state.revision++;const enemy=state.players.find(p=>p.id==='enemy');
      ['hit','sunk','water','cleared_water'].forEach((kind,i)=>enemy.board.cells[40+i]=kind);scene.setState(state);}''')
    for weapon in ['cannon', 'improved', 'multishot', 'fighter', 'bomber', 'nuke', 'torpedo', 'radar']:
        check(page.evaluate('weapon=>[40,41,42,43].every(i=>!scene.cellValidity("enemy",i,weapon).valid)', weapon),
              f'{weapon}: all previously resolved cell kinds reject targeting')
    page.evaluate('scene.setWeapon("fighter")')
    p = page.evaluate('scene.projectCell("enemy",42)')
    page.mouse.move(p['x'], p['y'])
    page.evaluate('scene.draw(1)')
    snap = page.evaluate('scene.snapshot')
    check(snap['hover'] and not snap['hover']['valid'] and snap['aimColor'] == '#f18b7e',
          'Hovering a resolved anchor retains a visible red invalid aim')
    check(not snap['previewCells'], 'An invalid area anchor never marks fresh cells attackable')
    page.mouse.click(p['x'], p['y'])
    check(page.evaluate('!callbacks.some(c=>c.kind==="tap")'),
          'Clicking a red aim cannot emit an attack request')
    check(page.evaluate('!/[c]rosshair|wait|progress|grabbing/.test(getComputedStyle(scene.canvas).cursor)'),
          'The battle canvas never selects a loading or crosshair OS cursor')
    page.evaluate('scene.setWeapon("improved");scene.setSelection({playerId:"enemy",x:4,y:4});scene.hover=null')
    snap = page.evaluate('scene.snapshot')
    check(43 not in snap['previewCells'] and 43 in snap['blockedPreviewCells'],
          'Resolved points inside a valid improved-shot area remain blocked')
    page.evaluate('scene.setWeapon("multishot");scene.setMultiTargets([{target_id:"enemy",x:4,y:4},{target_id:"enemy2",x:2,y:2}]);scene.draw(1)')
    check(len(page.evaluate('scene.snapshot.multiTargets')) == 2,
          'A multishot draft simultaneously previews targets on different enemy boards')

    page.evaluate('''()=>{resetScene();const state=structuredClone(scene.state);state.revision++;
      state.team_intents=[{player_id:'a',nickname:'ТАЙФУН',cursor_color:'#66cfb2',cursor:{board_id:'enemy',x:4.2,y:4.6},target_id:'enemy',weapon:'fighter',x:4,y:4,committed:false},
      {player_id:'b',nickname:'КОМЕТА',cursor_color:'#d39ce6',cursor:{board_id:'enemy',x:4.4,y:4.9},target_id:'enemy',weapon:'improved',x:4,y:4,committed:true},
      {player_id:'enemy',nickname:'HIDDEN',cursor_color:'#ff0000',cursor:{board_id:'me',x:1,y:1},target_id:'me',weapon:'cannon',x:1,y:1}];
      scene.setState(state);window.labels=[];const fill=scene.ctx.fillText.bind(scene.ctx);scene.ctx.fillText=(text,x,y,...args)=>{const m=scene.ctx.getTransform();labels.push({text,x:m.a*x+m.c*y+m.e,y:m.b*x+m.d*y+m.f});return fill(text,x,y,...args);};scene.draw(1);
    }''')
    check(len(page.evaluate('scene.snapshot.teamIntents')) == 2,
          'Only allied teammate intents reach the cooperative renderer')
    labels = page.evaluate('labels.filter(p=>["ТАЙФУН","КОМЕТА"].includes(p.text))')
    check(any(a['text'] != b['text'] and abs(a['x'] - b['x']) < 1 and 22 < abs(a['y'] - b['y']) < 28
              for a in labels for b in labels),
          'Allies aiming the same cell are listed as distinct vertical table rows')
    before = page.evaluate('scene.remotePointerAt(scene.remotePointers.get("a"))')
    page.evaluate('''()=>{const intents=structuredClone(scene.teamIntents);intents[0].cursor.x=8.2;scene.setTeamIntents(intents);}''')
    page.wait_for_timeout(45)
    middle = page.evaluate('scene.remotePointerAt(scene.remotePointers.get("a"))')
    check(before['x'] < middle['x'] < 8.2,
          'Network cursor movement interpolates between received positions')
    page.wait_for_timeout(90)
    check(abs(page.evaluate('scene.remotePointerAt(scene.remotePointers.get("a")).x') - 8.2) < .02,
          'The interpolated cursor reaches its authoritative position')
    page.evaluate('''()=>{const intents=structuredClone(scene.teamIntents);intents[0].cursor.board_id='enemy2';scene.setTeamIntents(intents);}''')
    check(page.evaluate('scene.remotePointers.get("a").previous.board_id==="enemy"&&scene.remotePointers.get("a").to.board_id==="enemy2"'),
          'Changing a cursor board crossfades locally instead of flying across the screen')
    page.wait_for_timeout(160)
    page.evaluate('scene.draw(1)')
    page.screenshot(path=str(OUT / 'team-planning.png'))

    page.evaluate('''()=>{resetScene();scene.addEffect(eventFor('fighter',100,abyssFootprint('fighter',4,4)),base);}''')
    snap = page.evaluate('scene.snapshot.effects[0]')
    check(len(snap['machinegun']['projectiles']) == 12 and not snap['payloads'],
          'The fighter emits twelve machinegun projectiles and no falling bombs')
    check(all(p['fallDuration'] == 140 for p in snap['machinegun']['projectiles']),
          'Every fighter tracer has a short 140 ms ballistic flight')
    check(sorted(p['at'] for p in snap['impactSchedule']) == sorted(850 + x * 180 + y * 35 for x in range(6) for y in range(2)),
          'The fighter uses the server column and row contact cadence')
    check(snap['aircraft']['direction'] == 1, 'Own fighter route crosses the whole scene from left to right')
    page.evaluate('step(1850)')
    check(page.evaluate('callbacks.filter(c=>c.kind==="burst").length===12&&callbacks.filter(c=>c.kind==="impact").length===12'),
          'All machinegun cells emit separate firing and impact cues through an ordinary frame hitch')
    page.evaluate('''()=>{resetScene();scene.addEffect(eventFor('fighter',101,abyssFootprint('fighter',4,4),{actor_id:'a',target_id:'enemy2'}),base);}''')
    check(page.evaluate('scene.snapshot.effects[0].aircraft.direction===-1'),
          'Every other player aircraft uses a right to left route even against a third player')

    page.evaluate('''()=>{resetScene();const now=scene.serverNow();
      scene.addEffect(eventFor('multishot',200,[44],{animation:{action_id:8,started_at_ms:now,ends_at_ms:now+1210,launch_ms:360,impact_offsets_ms:[{cell:44,at_ms:1010}]}}),base);
    }''')
    snap = page.evaluate('scene.snapshot.effects[0]')
    check(snap['cannon']['launchAt'] == 360 and snap['cannon']['duration'] == 650 and not snap['cannon']['visible'],
          'Multishot ordinal delay postpones launch while preserving the original 650 ms projectile speed')
    check(page.evaluate('callbacks.filter(c=>c.kind==="launch").length===0'),
          'A queued multishot projectile cannot play its firing sound early')
    page.evaluate('step(400)')
    check(page.evaluate('scene.snapshot.effects[0].cannon.visible&&callbacks.filter(c=>c.kind==="launch").length===1'),
          'The multishot projectile and its launch sound start at the shared scheduled time')
    page.evaluate('step(1100)')
    check(page.evaluate('callbacks.filter(c=>c.kind==="launch").length===1&&callbacks.filter(c=>c.kind==="impact").length===1'),
          'Multishot launch and impact cues are emitted exactly once')

    page.evaluate('''()=>{resetScene();scene.addEffect(eventFor('torpedo',300,[40,41],{y:4,x:0,trajectory:{cells:[40,41,42],stop_cell:42,stop_reason:'hull'}}),base);}''')
    check(page.evaluate('scene.snapshot.effects[0].torpedo.trajectory.stopCell===42&&!scene.snapshot.effects[0].impactSchedule.some(p=>p.cell===42)'),
          'A known resolved hull stops a torpedo without creating a second explosion at that hull')
    page.evaluate('''()=>{resetScene();scene.addEffect(eventFor('radar',301,[],{kind:'jammed'}),base);step(700);}''')
    check(page.evaluate('scene.snapshot.effects[0].interference.scope==="whole_board"&&scene.snapshot.effects[0].interference.contactCells.length===0'),
          'A consumed jammer obscures the whole board without a revealing contact area')
    check(page.evaluate('scene.snapshot.effects[0].interference.visualClip==="radar_disc"'),
          'Jammer distortion appears inside a board-centred radar lens')
    check(page.evaluate('''()=>{const f=scene.effects[0],canvas=document.createElement('canvas');canvas.width=canvas.height=400;
      const c=canvas.getContext('2d');c.translate(40-f.target.x,40-f.target.y);scene.drawInterference(c,f,1);
      const data=c.getImageData(0,0,400,400).data,radius=320*.43;let inside=0,outside=0;
      for(let y=0;y<400;y++)for(let x=0;x<400;x++)if(data[(y*400+x)*4+3]>0){if(Math.hypot(x+.5-200,y+.5-200)>radius+1)outside++;else inside++;}
      return inside>20000&&outside===0;
    }'''), 'Radar glitch pixels remain strictly clipped and cannot flash other fields or the interface')
    check(page.evaluate('''()=>{scene.reduced=true;const f=scene.effects[0],canvas=document.createElement('canvas');canvas.width=canvas.height=400;
      const c=canvas.getContext('2d');c.translate(40-f.target.x,40-f.target.y);scene.drawInterference(c,f,1);const first=canvas.toDataURL();
      c.setTransform(1,0,0,1,0,0);c.clearRect(0,0,400,400);c.translate(40-f.target.x,40-f.target.y);scene.drawInterference(c,f,5);const same=canvas.toDataURL()===first;scene.reduced=false;return same;
    }'''), 'Reduced motion freezes scanner distortion without removing the blocked-signal feedback')
    page.evaluate('scene.focusBoard("enemy");scene.draw(1)')
    page.screenshot(path=str(OUT / 'jammed-radar.png'))
    check(page.evaluate('NavalModels3D.getObject("decoy").image.width>0&&NavalModels3D.getObject("jammer").image.width>0'),
          'Decoy buoy and jammer devices render as closed shaded 3D meshes')

    page.evaluate('''()=>{resetScene();const state=structuredClone(base),target=state.players.find(p=>p.id==='enemy');
      target.board.ships=[{cells:[44,45],sunk:true}];target.board.cells[44]=target.board.cells[45]='sunk';state.revision=scene.state.revision+1;scene.setState(state);
      scene.addEffect(eventFor('multishot',401,[44],{hits:[44]}),base);scene.addEffect(eventFor('multishot',402,[45],{x:5,hits:[45]}),base);
      scene.effects[0].triggered.add(44);
    }''')
    check(page.evaluate('''()=>{const cells=scene.visualCells(scene.boards.find(b=>b.id==='enemy'));return cells[44]==='hit'&&cells[45]==='unknown';}'''),
          'A simultaneous volley reveals each animated hit before the remaining ship decks resolve')
    page.evaluate('scene.destroy()')
    page.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    source_hashes = {key + '_sha256': hashlib.sha256((ROOT / 'web' / filename).read_bytes()).hexdigest()
                     for key, filename in [('scene', 'scene.js'), ('deployment', 'deployment.js'), ('deployment_css', 'deployment.css')]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**browser_options())
        context = browser.new_context(viewport={'width': 1500, 'height': 900}, device_scale_factor=1)
        placement(context)
        scene_cases(context)
        check(not ERRORS, 'No JavaScript exceptions occur during placement or battle rendering')
        browser.close()
    report = {'version': '0.6.0', 'scope': 'client projection fixtures and real pointer gestures',
              'checks': CHECKS, 'count': len(CHECKS), 'errors': ERRORS, **source_hashes,
              'scene_end_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest()}
    (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'passed': len(CHECKS), 'errors': ERRORS}), flush=True)


if __name__ == '__main__':
    main()
