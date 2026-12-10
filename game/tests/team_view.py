"""Exercise the actual menu, coordinate transforms and two independent cameras."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
art = root / 'artifacts' / 'v078'
art.mkdir(parents=True, exist_ok=True)
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('BROWSER_EXE'), args=['--enable-unsafe-swiftshader'])
    pages=[]
    for width,height in [(1280,800),(960,640)]:
        page=browser.new_page(viewport={'width':width,'height':height})
        page.on('pageerror',lambda e: errors.append(str(e)))
        def assets(route):
            from urllib.parse import urlparse
            path=urlparse(route.request.url).path.strip('/') or 'index.html'
            file=root/'web'/path
            if file.is_file():route.fulfill(path=file)
            else:route.fulfill(status=404,body='')
        page.route('http://fleet.test/**',assets)
        page.route('http://51.195.41.181:8787/**',lambda route:route.abort())
        page.goto('http://fleet.test/')
        page.wait_for_selector('#connect-server')
        page.wait_for_function('NavalModels3D.snapshot().modelsBuilt>=3',timeout=20000)
        if not pages:
            assert page.locator('#connect-server').bounding_box()['x']<width*.3
            page.screenshot(path=str(art/'harbor.png'))
            assert not page.locator('.menu-more').count()
            assert page.locator('#menu-guide').is_visible()
            page.locator('#menu-guide').click()
            page.wait_for_selector('.modal')
        page.evaluate("""() => {
            document.body.innerHTML='<canvas id="surface" style="width:100vw;height:100vh;display:block"></canvas>';
            window.s=new BattleScene(document.querySelector('#surface'));cancelAnimationFrame(s.raf);s.reduced=true;
            window.roster=(you,n)=>{const players=Array.from({length:n},(_,i)=>({id:'p'+i, name:'Флот '+(i+1),team_id:1+i%2,allied:i%2===you%2,alive:true,connected:true,remaining_ships:2,
                board:{cells:Array(100).fill('unknown'),ships:i%2===you%2?[{cells:[20,21,22,23],sunk:false},{cells:[55,65],sunk:false}]:[]}}));
                s.setState({id:'qa'+n,revision:1,phase:'battle',format:'teams',mode:'advanced',you:'p'+you,current_player_id:'p0',current_team_id:1,players,events:[],planning:{active:true,submitted:[]}});};
        }""")
        pages.append(page)
    for count in (4,5,8):
        for i,page in enumerate(pages):
            page.evaluate("([i,n])=>roster(i,n)",[i*2,count])
            for mode in ('2d','3d'):
                assert page.evaluate("""mode=>{s.setViewMode(mode);s.draw(0);const mid=s.toView(s.teamLayout.mid,0).x;
                    if(mode==='3d'){
                        if(!s.perspectiveActive)throw Error('Missing perspective renderer');
                        s.fit();const board=s.boards[0],x=board.x+160,y=board.y+160;
                        s.focusBoard(board.id);s.orbit(67,-150,{x,y});
                        const p=s.projectCell(board.id,56),hit=s.hitTest(p.x,p.y);
                        return s.orbitPitch<.16 && hit?.index===56 && hit.playerId===board.id;
                    }
                    return s.boards.every(b=>Math.abs(s.toView(b.x,b.y).y-s.toView(b.x+320,b.y).y)<.001) && s.boards.every(b=>[[0,0],[0,320],[320,0],[320,320]].every(([x,y])=>b.allied?s.toView(b.x+x,b.y+y).x<mid:s.toView(b.x+x,b.y+y).x>mid));
                }""",mode)
    for page in pages: page.evaluate("()=>roster(0,4)")
    pages[0].evaluate("()=>{s.setViewMode('2d');s.zoom(1.7);s.pan(-42,73)}")
    position=pages[0].evaluate("""()=>{const p=s.projectCell('p1',37);return s.cursorAt(p.x,p.y)}""")
    assert position['board_id']=='p1' and abs(position['x']-7.5)<.0001
    assert pages[1].evaluate("""cursor=>{s.setViewMode('3d');s.focusBoard('p1');s.zoom(.9);s.pan(14,-17);
        s.setTeamIntents([{player_id:'p2',nickname:'Союзник',cursor:{...cursor,screen_x:.03,screen_y:.95}}]);
        const original=AbyssCursor;let anchor=null;
        window.AbyssCursor={...original,draw(ctx,...args){anchor=ctx.getTransform();original.draw(ctx,...args)}};
        s.draw(0);window.AbyssCursor=original;
        const b=s.boards.find(b=>b.id==='p1'),p=s.toView(b.x+7.5*32,b.y+3.5*32);
        return anchor && Math.abs(anchor.e-s.dpr*p.x)<.001 && Math.abs(anchor.f-s.dpr*p.y)<.001;
    }""",position)
    pages[1].evaluate("()=>{s.fit();s.draw(0)}")
    assert pages[1].evaluate("""()=>{const c=document.createElement('canvas');c.width=320;c.height=200;
        const ctx=c.getContext('2d');FleetOcean.draw(ctx,320,200,0,false,s.camera,s.viewMatrix());
        const a=ctx.getImageData(0,0,320,200).data;FleetOcean.draw(ctx,320,200,3,false,s.camera,s.viewMatrix());
        const b=ctx.getImageData(0,0,320,200).data;
        const plate=s.boardSprite(true).getContext('2d').getImageData(88,88,1,1).data;
        let delta=0,peak=0,edges=0;for(let i=0;i<b.length;i+=4){delta+=Math.abs(a[i+1]-b[i+1]);peak=Math.max(peak,b[i+1]);if(i>=1280 && Math.abs(b[i+1]-b[i-1279])>4)edges++;}
        return delta>320*200 && peak<52 && edges>12 && plate[3]<80;
    }""")
    assert pages[0].evaluate("""()=>{
        let id=80;
        for(const weapon of ['fighter','bomber','nuke'])for(const kind of ['attack','intercepted'])for(const actor of ['p0','p1']){
            s.addEffect({id:++id,actor_id:actor,target_id:'p1',kind,weapon,x:4,y:4,cells:[44,45],hits:[]},s.state);
            const fx=s.effects.at(-1),anchor=fx.planeAnchorAt;
            if(Math.abs(s.planeXAt(fx,anchor)-fx.planeAnchorX)>.001)return false;
            const times=[0,anchor-100,anchor,anchor+100,fx.flight-100];
            if(times.some(t=>{const a=s.planePoseAt(fx,t),b=s.planePoseAt(fx,t+100);
                return Math.abs(Math.hypot(b.x-a.x,b.y-a.y)-36)>.001;}))return false;
        }
        return true;
    }""")
    pages[1].screenshot(path=str(art/'teams.png'))
    print('PASS menu, volume rendering, 2v2, 3v2, 4v4, and cursor between independent cameras')
    assert not errors,errors
    browser.close()


