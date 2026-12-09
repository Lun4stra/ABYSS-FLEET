#!/usr/bin/env python3
"""Focused host lobby layout/copy check; optional explicitly labelled CSS preview."""
import argparse,hashlib,json,os,pathlib,socket,subprocess,sys,tempfile,time,urllib.request
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as game
from local_addresses_ui_v05 import FIXTURE
from responsive_v05 import GEOMETRY,EXPECTED_SHA
PREVIEW_CSS_SHA='dfa1cb9490617662001210a22141cdd789aed95657bf9f4eeddcfd9c2041b9b9'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--preview-css',action='store_true');parser.add_argument('--binary',type=pathlib.Path,default=ROOT/'target/release/abyss-server');parser.add_argument('--binary-sha',default=EXPECTED_SHA)
    args=parser.parse_args()
    out=ROOT/'artifacts/responsive-v05'/('host-panel-css-preview' if args.preview_css else 'local-host-lobby')
    out.mkdir(parents=True,exist_ok=True)
    sha=hashlib.sha256(args.binary.read_bytes()).hexdigest();assert sha==args.binary_sha
    css=(ROOT/'web/v05.css').read_bytes();css_sha=hashlib.sha256(css).hexdigest()
    if args.preview_css:assert css_sha==PREVIEW_CSS_SHA
    with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
    game.BASE=f'http://127.0.0.1:{port}';fixture={**FIXTURE,'url':game.BASE}
    requested=[(812,375)] if args.preview_css else [(812,375),(1366,768)]
    report={'version':'0.5.0','binary_sha256':sha,'native_enumeration_is_mocked':True,
            'real_radmin_or_windows_network_test':False,'original_embedded_ui':not args.preview_css,
            'css_preview_only':args.preview_css,'css_sha256':css_sha,
            'asset_overrides':['v05.css'] if args.preview_css else [],'viewports':[],'errors':[]}
    with tempfile.TemporaryDirectory(prefix='abyss-host-lobby-') as runtime:
        env=os.environ.copy();env.update(BIND_ADDR=f'127.0.0.1:{port}',TURN_SECONDS='600',RATING_FILE=str(pathlib.Path(runtime)/'ratings.json'))
        with (out/'server.log').open('w') as log:
            process=subprocess.Popen([str(args.binary)],env=env,stdout=log,stderr=log)
            try:
                for _ in range(100):
                    try:game.request('GET','/api/health');break
                    except OSError:time.sleep(.1)
                if not args.preview_css:
                    with urllib.request.urlopen(game.BASE+'/v05.css',timeout=10) as response:served_css=response.read()
                    report['embedded_css_sha256']=hashlib.sha256(served_css).hexdigest()
                    assert report['embedded_css_sha256']==css_sha,'Embedded CSS differs from the frozen source'
                with sync_playwright() as pw:
                    for width,height in requested:
                        browser=pw.chromium.launch(**game.browser_options())
                        context=browser.new_context(viewport={'width':width,'height':height},has_touch=height<400,is_mobile=height<400,device_scale_factor=1,locale='ru-RU')
                        context.grant_permissions(['clipboard-read','clipboard-write'],origin=game.BASE)
                        if args.preview_css:context.route('**/v05.css',lambda route:route.fulfill(status=200,content_type='text/css',body=css))
                        context.add_init_script('window.__nativeAddressFixture='+json.dumps(fixture)+';'+r'''
                          window.__TAURI__={core:{invoke:async(command,args={})=>{
                            if(command==='local_host_status')return structuredClone(window.__nativeAddressFixture);
                            if(command==='api_request'){
                              const headers={Accept:'application/json'};
                              if(args.body!==null&&args.body!==undefined)headers['Content-Type']='application/json';
                              if(args.token)headers.Authorization='Bearer '+args.token;
                              const response=await fetch(args.base+args.path,{method:args.method,headers,body:args.body===null||args.body===undefined?undefined:JSON.stringify(args.body)});
                              return {status:response.status,body:await response.text()};
                            }
                            throw Error('Unsupported mock command: '+command);
                          }}};
                        ''')
                        page=context.new_page();label=f'{width}x{height}'
                        page.on('pageerror',lambda error,label=label:report['errors'].append({'viewport':label,'error':str(error)}))
                        try:
                            page.goto(game.BASE,wait_until='domcontentloaded');page.wait_for_function('window.abyss')
                            page.locator('[data-network-mode="local"]').click()
                            page.evaluate('base=>abyss.connect(base,"ШТУРМАН")',game.BASE)
                            page.evaluate('abyss.createRoom({name:"Локальный хост",mode:"advanced",bots:0})')
                            room=page.evaluate('abyss.session.room_id');profile=game.request('POST','/api/profiles',{'nickname':'ЛУНА'})
                            guest=game.request('POST',f'/api/rooms/{room}/join',{'nickname':'ЛУНА','profile_id':profile['profile_id'],'profile_token':profile['profile_token']})
                            game.endpoint(guest,'ready',{'ready':True})
                            page.wait_for_function('abyss.state?.players.length===2&&document.querySelectorAll(".host-adapter-row").length===2')
                            page.evaluate('async()=>{await document.fonts.ready}');page.wait_for_timeout(250)
                            def metrics():
                                result={selector:page.locator(selector).evaluate(GEOMETRY) for selector in ['#ready-button','#start-battle','.crew-area','.local-host-panel','[data-adapter-kind="radmin"]','[data-adapter-kind="lan"]']}
                                result['scroll']=page.evaluate('''()=>{const el=document.querySelector('.crew-area');return {top:el.scrollTop,clientHeight:el.clientHeight,scrollHeight:el.scrollHeight,overflowY:getComputedStyle(el).overflowY,bodyTop:document.body.scrollTop,documentTop:document.documentElement.scrollTop}}''')
                                return result
                            def accessible(value):return value['displayed'] and value['inViewport'] and value['centerUnobscured'] and not value['clippedBy']
                            grid=page.locator('.host-addresses-inline').evaluate('el=>({display:getComputedStyle(el).display,columns:getComputedStyle(el).gridTemplateColumns,flow:getComputedStyle(el).gridAutoFlow})')
                            initial=metrics();board_before=page.locator('.deployment-frame').bounding_box();ships_before=page.evaluate('abyss.deployment.ships')
                            page.screenshot(path=str(out/f'{label}-lobby-initial.png'))
                            crew=page.locator('.crew-area').bounding_box();x=crew['x']+crew['width']/2
                            page.mouse.move(x,crew['y']+100);page.mouse.wheel(0,800);page.wait_for_timeout(220)
                            after_wheel=metrics();wheel_worked=after_wheel['scroll']['top']>0 or initial['scroll']['scrollHeight']<=initial['scroll']['clientHeight']+1
                            copies=[]
                            for kind,address in [('radmin','26.24.12.8:8787'),('lan','192.168.10.5:8787')]:
                                selector=f'[data-adapter-kind="{kind}"] [data-copy-address]';geometry=page.locator(selector).evaluate(GEOMETRY)
                                address_text=page.locator(f'[data-adapter-kind="{kind}"] code').evaluate('''el=>{
                                  const code=el.getBoundingClientRect(),button=el.closest('.host-adapter-row').querySelector('[data-copy-address]').getBoundingClientRect();
                                  const range=document.createRange();range.selectNodeContents(el);const text=range.getBoundingClientRect();
                                  const rect=r=>({x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom});
                                  return {value:el.textContent,code:rect(code),text:rect(text),copyButton:rect(button),
                                    codeScrollWidth:el.scrollWidth,codeClientWidth:el.clientWidth,
                                    fullTextFits:el.scrollWidth<=el.clientWidth+1&&text.left>=code.left-1&&text.right<=code.right+1,
                                    textDoesNotOverlapCopy:text.right<=button.left-1,
                                    codeDoesNotOverlapCopy:code.right<=button.left-1};
                                }''')
                                address_text['entire_expected_address']=address_text['value']==address
                                copied=None;error=None
                                if accessible(geometry):
                                    try:
                                        page.locator(selector).click(timeout=1500);copied=page.evaluate('navigator.clipboard.readText()')
                                    except Exception as problem:error=str(problem)
                                copies.append({'kind':kind,'expected':address,'copied':copied,'ok':copied==address,'button_geometry':geometry,'address_text':address_text,'error':error})
                            page.screenshot(path=str(out/f'{label}-addresses-after-scroll.png'))
                            board_after=page.locator('.deployment-frame').bounding_box();ships_after=page.evaluate('abyss.deployment.ships')
                            board_stable=all(abs(board_before[k]-board_after[k])<.5 for k in board_before) and ships_before==ships_after
                            page.mouse.move(x,crew['y']+100);page.mouse.wheel(0,-800);page.wait_for_timeout(220)
                            touch_scroll=None
                            if height<400:
                                cdp=context.new_cdp_session(page)
                                start_y=min(height-30,crew['y']+crew['height']-35);end_y=crew['y']+45
                                cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':start_y,'id':1}]})
                                for step in range(1,9):
                                    cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':start_y+(end_y-start_y)*step/8,'id':1}]});page.wait_for_timeout(25)
                                cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]});page.wait_for_timeout(250)
                                touch_metrics=metrics();touch_scroll=touch_metrics['scroll']['top']>0
                                page.screenshot(path=str(out/f'{label}-addresses-after-touch-swipe.png'))
                                page.mouse.move(x,crew['y']+100);page.mouse.wheel(0,-800);page.wait_for_timeout(220)
                            before_ready=metrics();ready_click=False;start_trial=False;interaction_error=None
                            if accessible(before_ready['#ready-button']):
                                try:
                                    page.locator('#ready-button').click(timeout=1500)
                                    page.wait_for_function('abyss.state.players.every(p=>p.ready)',timeout=3000)
                                    ready_click=True;page.locator('#start-battle').click(trial=True,timeout=1500);start_trial=True
                                except Exception as error:interaction_error=str(error)
                            result={'width':width,'height':height,'initial':initial,'after_actual_wheel':after_wheel,
                                    'ready_visible_initially':accessible(initial['#ready-button']),'start_visible_initially':accessible(initial['#start-battle']),
                                    'address_grid':grid,'single_grid_column':grid['display']=='grid' and len(grid['columns'].split())==1,
                                    'wheel_reaches_addresses':wheel_worked,'clipboard_checks':copies,'touch_swipe_scrolls':touch_scroll,
                                    'entire_addresses_visible_without_copy_overlap':all(c['address_text']['fullTextFits'] and c['address_text']['textDoesNotOverlapCopy'] and c['address_text']['codeDoesNotOverlapCopy'] and c['address_text']['entire_expected_address'] for c in copies),
                                    'board_geometry_unchanged':board_stable,'board_before':board_before,'board_after':board_after,
                                    'ready_click_worked':ready_click,'start_click_trial_worked':start_trial,'interaction_error':interaction_error}
                            report['viewports'].append(result)
                            print(label,'wheel',wheel_worked,'copies',[c['ok'] for c in copies],'touch',touch_scroll,'grid',grid,'address_text_fits',result['entire_addresses_visible_without_copy_overlap'],'board_stable',board_stable,'ready',ready_click,'start',start_trial,flush=True)
                        finally:context.close();browser.close()
            finally:
                process.terminate()
                try:process.wait(timeout=4)
                except subprocess.TimeoutExpired:process.kill();process.wait()
                report['all_primary_controls_accessible']=len(report['viewports'])==len(requested) and all(r['ready_click_worked'] and r['start_click_trial_worked'] for r in report['viewports'])
                report['passed']=report['all_primary_controls_accessible'] and not report['errors'] and all(r['single_grid_column'] and r['wheel_reaches_addresses'] and r['entire_addresses_visible_without_copy_overlap'] and all(c['ok'] for c in r['clipboard_checks']) and r['board_geometry_unchanged'] and r['touch_swipe_scrolls'] is not False for r in report['viewports'])
                (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    if not report['passed']:raise SystemExit(1)

if __name__=='__main__':main()
