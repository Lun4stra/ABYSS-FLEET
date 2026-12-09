#!/usr/bin/env python3
"""One focused fighter renderer regression and visual preview for 0.6.3.

Loads the real renderer and object meshes. A deterministic projection fixture
supplies the documented server timestamps; this is not a network/server test.
"""
import hashlib
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts' / 'fighter-burst-v063'
CHECKS, ERRORS = [], []


def check(ok, description):
    assert ok, description
    CHECKS.append(description)
    print('PASS', description, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**browser_options())
        page = browser.new_page(viewport={'width': 1500, 'height': 900}, device_scale_factor=1)
        page.on('pageerror', lambda error: ERRORS.append(str(error)))
        page.set_content('''<!doctype html><meta charset="utf-8"><style>
          html,body{margin:0;background:#07131d}canvas{display:block;width:1500px;height:900px}
          </style><canvas id="battle"></canvas>''')
        for name in ['models3d.js', 'models3d-objects.js', 'scene.js']:
            page.add_script_tag(path=str(ROOT / 'web' / name))
        page.evaluate('''() => {
          window.calls=[];window.scene=new BattleScene(document.querySelector('canvas'),{
            onBurst:(weapon,data)=>calls.push({kind:'burst',weapon,data}),
            onImpact:(weapon,hit,data)=>calls.push({kind:'impact',weapon,hit,data})});
          cancelAnimationFrame(scene.raf);scene.resizeObserver.disconnect();
          const player=(id,name,allied=false)=>({id,name,allied,alive:true,remaining_ships:10,remaining_decks:20,
            connected:true,board:{cells:Array(100).fill('unknown'),ships:allied?[{cells:[20,21,22,23],sunk:false}]:[]}});
          window.base={id:'fighter-v063',revision:1,phase:'battle',mode:'advanced',you:'me',current_player_id:'me',
            players:[player('me','КАПИТАН',true),player('enemy','ПРИБОЙ'),player('third','ФАРВАТЕР')],events:[]};
          window.clock=100000;scene.serverNow=()=>clock;
          window.nextId=1;
          window.createFighter=(options={})=>{
            const {actor='me',target='enemy',scale=1,x=4,y=4,elapsed=0,omitted=[],intercept=false,fallback=false}=options;
            calls=[];clock=100000+elapsed;scene.effects=[];scene.particles=[];scene.ripples=[];scene.blasts=[];
            scene.setState({...structuredClone(base),revision:scene.state?.revision+1||1});
            const board=scene.boards.find(b=>b.id===target);
            scene.camera={scale,x:1500*.57-(board.x+160)*scale,y:900*.5-(board.y+160)*scale};
            const all=abyssFootprint('fighter',x,y),cells=intercept?[]:all.filter((_,i)=>!omitted.includes(i));
            const left=Math.max(0,Math.min(4,x-2)),top=Math.min(y,8);
            const event={id:nextId++,kind:intercept?'intercepted':'attack',weapon:'fighter',actor_id:actor,target_id:target,x,y,cells,hits:cells.filter((_,i)=>i===2||i===8)};
            if(!fallback)event.animation={action_id:nextId,started_at_ms:100000,ends_at_ms:100000+(intercept?1150:2200),flight_ms:2200,
              release_ms:710,drop_ms:140,burst_end_ms:828,dive_start_ms:430,dive_end_ms:1010,
              ...(intercept?{intercept_ms:850}:{}),impact_offsets_ms:cells.map(i=>({cell:i,at_ms:850+(i%10-left)*22+(Math.floor(i/10)-top)*8}))};
            for(const i of all)board.player.board.cells[i]=event.hits.includes(i)?'hit':'water';
            const previous=structuredClone(base);for(const n of omitted)previous.players.find(p=>p.id===target).board.cells[all[n]]='water';
            scene.addEffect(event,elapsed?null:previous);return scene.effects[0];
          };
          window.advance=ms=>{clock=100000+ms;scene.update(16,performance.now());scene.draw(ms/1000);};
        }''')

        metrics = page.evaluate('''() => {
          const result={cases:0,forwardMinimum:Infinity,advanceError:0,anchorError:0,monotone:true,continuous:true,
            dive:true,schedules:true,origins:true,largestDive:0,smallestDive:Infinity,largestAngle:0};
          for(const scale of [.055,.25,1,2.4])for(const actor of ['me','third'])for(const [x,y] of [[0,0],[4,4],[9,9]]){
            const f=createFighter({scale,actor,x,y}),sign=actor==='me'?1:-1;
            result.cases++;result.schedules&&=f.flight===2200&&f.releaseAt===710&&f.burstEndAt===828&&f.impacts.length===12;
            const release=f.impacts.map(p=>p.release),impact=f.impacts.map(p=>p.at);
            result.schedules&&=Math.min(...release)===710&&Math.max(...release)===828&&Math.min(...impact)===850&&Math.max(...impact)===968;
            const left=Math.max(0,Math.min(4,x-2)),edge=f.target.x+(sign===1?left:left+6)*32;
            result.anchorError=Math.max(result.anchorError,Math.abs((edge-scene.planeXAt(f,710))*scale*sign-106));
            result.advanceError=Math.max(result.advanceError,Math.abs((scene.planeXAt(f,828)-scene.planeXAt(f,710))*scale*sign-40));
            for(const p of f.impacts){
              const destination=f.target.x+(p.i%10+.5)*32,muzzle=scene.fighterMuzzleAt(f,p.release,p.i);
              result.forwardMinimum=Math.min(result.forwardMinimum,(destination-p.releaseX)*scale*sign);
              result.origins&&=Math.hypot(muzzle.x-p.releaseX,muzzle.y-p.releaseY)<1e-8&&p.at-p.release===140;
            }
            let previous=scene.planeXAt(f,0);
            for(let t=5;t<=2200;t+=5){const pose=scene.planePoseAt(f,t);result.monotone&&=(pose.x-previous)*sign>0;previous=pose.x;result.largestAngle=Math.max(result.largestAngle,Math.abs(pose.angle));}
            for(const t of [710,828]){const e=.01,at=scene.planeXAt(f,t),before=(at-scene.planeXAt(f,t-e))/e,after=(scene.planeXAt(f,t+e)-at)/e;result.continuous&&=Math.abs(before-after)<.001*Math.max(1,Math.abs(before),Math.abs(after));}
            const y0=scene.planeYAt(f,430),y1=scene.planeYAt(f,710),y2=scene.planeYAt(f,828),y3=scene.planeYAt(f,1010),depth=(y1-y0)*scale;
            result.largestDive=Math.max(result.largestDive,depth);result.smallestDive=Math.min(result.smallestDive,depth);
            result.dive&&=depth>0&&depth<=18.000001&&Math.abs(y1-y2)<1e-8&&Math.abs(y0-y3)<1e-8&&scene.planeYAt(f,580)>y0&&scene.planeYAt(f,920)<y1;
            for(const t of [430,710,828,1010]){const e=.01;result.dive&&=Math.abs((scene.planeYAt(f,t+e)-scene.planeYAt(f,t-e))*scale/(e*2))<.001;}
          }
          return result;
        }''')
        check(metrics['cases'] == 24 and metrics['schedules'], '24 direction/scale/edge scenarios retain twelve 140 ms tracers and the 710..828 ms burst')
        check(metrics['forwardMinimum'] > 0 and metrics['origins'], 'Every tracer starts at the real gun tip and travels forward, including reverse flights and extreme zoom')
        check(metrics['anchorError'] < 1e-7 and metrics['advanceError'] < 1e-7, 'Aircraft stays 106 px before the near footprint edge at release and advances only 40 px during the burst')
        check(metrics['monotone'] and metrics['continuous'], 'Four route nodes preserve smooth forward motion without jumps or a reverse segment')
        check(metrics['dive'], 'Small descent and ascent are smooth at 430/710/828/1010 ms for every direction and zoom')

        render = page.evaluate('''() => {
          const results=[];
          for(const actor of ['me','third']){
            const f=createFighter({actor,scale:1.25}),c=scene.ctx,draw=scene.drawPlane,lineTo=c.lineTo,drawImage=c.drawImage;
            let actualPose,points=[],flashes=[];
            scene.drawPlane=function(...args){actualPose={x:args[1],y:args[2],angle:args[8]};return draw.apply(this,args);};
            c.lineTo=function(x,y){const m=this.getTransform();points.push({x:m.a*x+m.c*y+m.e,y:m.b*x+m.d*y+m.f});return lineTo.call(this,x,y);};
            c.drawImage=function(...args){if(args[0]===scene.sprites.hot&&args[3]===14)flashes.push({x:args[1]+7,y:args[2]+7});return drawImage.apply(this,args);};
            f.elapsed=770;scene.draw(.77);const pose=scene.planePoseAt(f,770),muzzles=[44,54].map(i=>scene.fighterMuzzleAt(f,770,i));
            const gunError=Math.max(...muzzles.map(p=>Math.min(...points.map(q=>Math.hypot(q.x-(p.x*scene.camera.scale+scene.camera.x),q.y-(p.y*scene.camera.scale+scene.camera.y))))));const rendered=gunError<.01;
            const attached=flashes.length>0&&flashes.every(p=>muzzles.some(q=>Math.hypot(p.x-q.x,p.y-q.y)<1e-6));
            results.push({rendered,attached,gunError,sharedPose:Math.hypot(pose.x-actualPose.x,pose.y-actualPose.y)<1e-8&&pose.angle===actualPose.angle});
            f.elapsed=580;scene.draw(.58);results.at(-1).tiltMatches=actualPose.angle===scene.planePoseAt(f,580).angle&&Math.abs(actualPose.angle)>0;
            scene.drawPlane=draw;c.lineTo=lineTo;c.drawImage=drawImage;
          }
          return results;
        }''')
        print('RENDER', json.dumps(render), flush=True)
        check(all(all(v for k,v in case.items() if k != 'gunError') for case in render), 'Actual canvas gun endpoints, current muzzle flashes, model descent and release pose agree in both directions')

        counts = page.evaluate('''() => {createFighter();advance(700);advance(835);advance(980);advance(1200);return {bursts:calls.filter(c=>c.kind==='burst').map(c=>c.data.cellIndex),impacts:calls.filter(c=>c.kind==='impact').map(c=>c.data.cellIndex)};}''')
        check(len(counts['bursts']) == len(set(counts['bursts'])) == 12 and len(counts['impacts']) == len(set(counts['impacts'])) == 12,
              'Twelve separate firing and impact callbacks survive a frame skipping over the whole burst without duplication')
        late = page.evaluate('''() => {const f=createFighter({elapsed:900});const skipped=f.triggered.size,released=f.bursts.size;advance(980);return {skipped,released,bursts:calls.filter(c=>c.kind==='burst').length,impacts:calls.filter(c=>c.kind==='impact').length};}''')
        check(late['released'] == 12 and late['bursts'] == 0 and late['impacts'] + late['skipped'] == 12,
              'Late join restores the same route clock and suppresses already played firing/contact cues')
        sparse = page.evaluate('''() => {const f=createFighter({omitted:[0,11],actor:'third'});advance(980);return {cells:f.impacts.map(p=>p.i),bursts:calls.filter(c=>c.kind==='burst').length,impacts:calls.filter(c=>c.kind==='impact').length,forward:f.impacts.every(p=>(f.target.x+(p.i%10+.5)*32-p.releaseX)*f.direction>0)};}''')
        check(len(sparse['cells']) == sparse['bursts'] == sparse['impacts'] == 10 and sparse['forward'],
              'Already resolved cells omitted by the server receive neither new tracers nor sounds')
        reflow = page.evaluate('''() => {const f=createFighter({actor:'third'});advance(770);const before={elapsed:f.elapsed,start:f.animation.started_at_ms,end:f.animation.ends_at_ms};scene.viewport.width=1080;scene.viewport.height=720;scene.reflow();const same=before.elapsed===f.elapsed&&before.start===f.animation.started_at_ms&&before.end===f.animation.ends_at_ms;const aligned=f.impacts.every(p=>{const m=scene.fighterMuzzleAt(f,p.release,p.i);return Math.hypot(m.x-p.releaseX,m.y-p.releaseY)<1e-8&&(f.target.x+(p.i%10+.5)*32-p.releaseX)*f.direction>0});scene.resize();return {same,aligned};}''')
        check(reflow['same'] and reflow['aligned'], 'Viewport reflow reanchors route, model and gun origins together while preserving authoritative time')
        intercepted = page.evaluate('''() => {createFighter({intercept:true});advance(900);return {bursts:calls.filter(c=>c.kind==='burst').length,aa:calls.filter(c=>c.kind==='impact'&&c.weapon==='aa').length,shots:scene.effects[0].impacts.length};}''')
        check(intercepted == {'bursts': 0, 'aa': 1, 'shots': 0}, 'AA interception still stops the fighter before any gunfire or target contacts')
        fallback = page.evaluate('''() => {const f=createFighter({fallback:true});return [Math.min(...f.impacts.map(p=>p.release)),Math.max(...f.impacts.map(p=>p.release)),f.burstEndAt,f.flight];}''')
        check(fallback == [710, 828, 828, 2200], 'Compatibility fallback uses the same compact timing when animation metadata is absent')

        for actor, label in [('me', 'own-left-to-right'), ('third', 'foreign-right-to-left')]:
            page.evaluate('options=>{createFighter(options);advance(580);}', {'actor': actor, 'scale': 1.25})
            page.screenshot(path=str(OUT / f'{label}-approach.png'))
            page.evaluate('advance(800)')
            page.screenshot(path=str(OUT / f'{label}-burst.png'))
        check(not ERRORS, 'Focused preview has no browser runtime errors')
        browser.close()

    report = {'version': '0.6.3', 'scope': 'focused renderer fixture, not network integration',
              'passed': len(CHECKS), 'checks': CHECKS, 'metrics': metrics, 'render': render,
              'errors': ERRORS, 'source_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest()}
    (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'passed': len(CHECKS), 'report': str(OUT / 'report.json')}), flush=True)


if __name__ == '__main__':
    main()
