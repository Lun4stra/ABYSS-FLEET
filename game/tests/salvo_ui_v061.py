#!/usr/bin/env python3
"""Earn exactly three points and launch a two-shot salvo through the real UI.
Uses the final embedded frontend and the actual Rust API, no state injection.
"""
import argparse, hashlib, json, os, pathlib, socket, subprocess, sys, time, urllib.error, urllib.request
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
FLEET=[[0,1,2,3],[20,21,22],[40,41,42],[60,61],[64,65],[68,69],[80],[82],[84],[86]]

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--binary',type=pathlib.Path,default=ROOT/'target/release/abyss-server');args=parser.parse_args()
 out=ROOT/'artifacts'/'salvo-ui-v061';out.mkdir(parents=True,exist_ok=True)
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 base='http://127.0.0.1:'+str(port)
 def request(method,path,body=None,token=None):
  headers={'Content-Type':'application/json'}
  if token:headers['Authorization']='Bearer '+token
  try:
   with urllib.request.urlopen(urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers,method=method),timeout=10) as res:return json.load(res)
  except urllib.error.HTTPError as error:raise RuntimeError(f'{method} {path}: {error.code} {error.read().decode()}') from error
 def cmd(session,command,body=None):return request('POST','/api/rooms/'+session['room_id']+'/'+command,{} if body is None else body,session['token'])
 checks=[];errors=[];sources=['app.js','profile.js','v05.css','cursors.js','index.html','scene.js']
 report={'version':'0.6.1','binary_sha256':hashlib.sha256(args.binary.read_bytes()).hexdigest(),'source_sha256':{n:hashlib.sha256((ROOT/'web'/n).read_bytes()).hexdigest() for n in sources},'source_preview':False,'mock_api':False,'checks':checks,'errors':errors,'scope':'Two actual human sessions, real fleets and cannon hits earn exact budgets of three then four points; UI launches two- and three-shot salvos.'}
 def check(value,name):
  checks.append({'name':name,'ok':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True);assert value,name
 log=(out/'server.log').open('w');env=os.environ.copy();env.update(BIND_ADDR='127.0.0.1:'+str(port),PUBLIC_URL=base,TURN_SECONDS='600',RATING_FILE=str(out/('ratings-'+str(int(time.time()*1000))+'.json')))
 process=subprocess.Popen([str(args.binary.resolve())],env=env,stdout=log,stderr=log);page=None
 try:
  health=None
  for _ in range(120):
   try:health=request('GET','/api/health');break
   except OSError:
    if process.poll() is not None:raise RuntimeError('Rust host exited')
    time.sleep(.1)
  check(health['version']=='0.6.1','Actual Rust host is version 0.6.1')
  for name in sources:
   with urllib.request.urlopen(base+'/'+name) as response:data=response.read()
   check(data==(ROOT/'web'/name).read_bytes(),'Final embedded '+name+' matches the tested source')
  with sync_playwright() as pw:
   browser=pw.chromium.launch(**ds.browser_options());page=browser.new_page(viewport={'width':1600,'height':1000},locale='ru-RU');page.on('pageerror',lambda e:errors.append(str(e)));page.add_init_script('localStorage.setItem("abyss_muted","true")')
   page.goto(base,wait_until='domcontentloaded');page.wait_for_selector('#menu-profile');page.evaluate('base=>abyss.connect(base,"СЕВЕР")',base);page.evaluate('abyss.createRoom({name:"Два выстрела за три очка",mode:"advanced",format:"free_for_all",bots:0})');page.wait_for_function('abyss.state?.phase==="lobby"')
   owner=json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'));enemy=request('POST','/api/rooms/'+owner['room_id']+'/join',{'nickname':'ПОЛЮС'})
   for s in [owner,enemy]:cmd(s,'fleet',{'ships':FLEET,'mines':[],'aa':[]});cmd(s,'ready',{'ready':True})
   cmd(owner,'start');page.wait_for_selector('#battle-canvas');page.wait_for_function('abyss.canAct')
   check(page.evaluate('abyss.state.players.find(p=>p.id===abyss.state.you).cursor_color==="#61e5c4"'),'New mint profile color reaches the real authenticated player projection')
   def target(index):
    point=page.evaluate('([id,index])=>abyss.projectCell(id,index)',[enemy['player_id'],index]);page.mouse.click(point['x'],point['y'])
   for i in [0,1]:
    target(i);page.wait_for_function('hits=>abyss.state.players.find(p=>p.id===abyss.state.you).stats.hits===hits&&abyss.canAct',arg=i+1)
   check(page.evaluate('abyss.state.players.find(p=>p.id===abyss.state.you).combat_points===2') and page.locator('[data-weapon="multishot"]').is_disabled(),'Two genuine cannon hits earn two points and leave the three-point salvo disabled')
   target(2);page.wait_for_function('abyss.state.players.find(p=>p.id===abyss.state.you).combat_points===3&&abyss.canAct')
   page.locator('[data-weapon="multishot"]').click()
   check(page.evaluate('abyss.multiCount===2') and '3 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Exactly three genuinely earned points select the minimum two-shot salvo')
   check(page.locator('#multishot-minus').is_disabled() and page.locator('#multishot-plus').is_disabled(),'Minimum-budget controls cannot choose one shot or an unaffordable third shot')
   target(90);check(page.locator('#touch-confirm').is_disabled(),'One selected target is insufficient to fire a salvo')
   target(91);check(not page.locator('#touch-confirm').is_disabled() and page.evaluate('abyss.multiTargets.length===2&&!abyss.state.pending_action'),'Two fresh targets enable a single explicit launch')
   page.screenshot(path=str(out/'two-targets-three-points.png'))
   page.locator('#touch-confirm').click();page.wait_for_function('abyss.state.players.find(p=>p.id===abyss.state.you).inventory.multishot===1&&!abyss.state.pending_action')
   after=page.evaluate('abyss.state');me=next(p for p in after['players'] if p['id']==owner['player_id']);other=next(p for p in after['players'] if p['id']==enemy['player_id']);events=[e for e in after['events'] if e.get('weapon')=='multishot' and e['kind']=='attack']
   check(me['combat_points']==0 and me['stats']['points_spent']==3,'Rust charges exactly three points for the two-shot UI command')
   check(me['inventory']['multishot']==1 and me['stats']['shots']==5,'One salvo use produces exactly two additional shots')
   check(len(events)==2 and {cell for e in events for cell in e['cells']}=={90,91},'Server emits two independent authoritative shell events for the chosen cells')
   check(other['board']['cells'][90]=='water' and other['board']['cells'][91]=='water','Both actual fresh water targets resolve visibly')
   check(after['current_player_id']==enemy['player_id'],'The salvo hands the turn to the next player after resolution')
   report['first_salvo']={'combat_points':me['combat_points'],'points_spent':me['stats']['points_spent'],'shots':me['stats']['shots'],'salvo_events':len(events)}
   page.screenshot(path=str(out/'after-two-shot-salvo.png'))
   # The second real turn earns four points without sinking either cruiser.
   enemy_state=request('GET','/api/rooms/'+enemy['room_id']+'/state',token=enemy['token'])
   cmd(enemy,'action',{'weapon':'pass','target_id':enemy['player_id'],'x':0,'y':0,'expected_revision':enemy_state['revision']});page.wait_for_function('abyss.canAct')
   for hits,index in enumerate([20,21,40,41],4):
    target(index);page.wait_for_function('hits=>abyss.state.players.find(p=>p.id===abyss.state.you).stats.hits===hits&&abyss.canAct',arg=hits)
   check(page.evaluate('abyss.state.players.find(p=>p.id===abyss.state.you).combat_points===4'),'Four more unsunk cannon hits earn an exact four-point second budget')
   page.locator('[data-weapon="multishot"]').click();page.locator('#multishot-plus').click()
   check(page.evaluate('abyss.multiCount===3') and '4 ОЧК.' in page.locator('#multishot-cost').inner_text() and page.locator('#multishot-plus').is_disabled(),'One real plus click changes two shots for three points into three shots for four points')
   for index in [92,93,94]:target(index)
   page.screenshot(path=str(out/'three-targets-four-points.png'));page.locator('#touch-confirm').click();page.wait_for_function('abyss.state.players.find(p=>p.id===abyss.state.you).inventory.multishot===0&&!abyss.state.pending_action')
   after=page.evaluate('abyss.state');me=next(p for p in after['players'] if p['id']==owner['player_id']);events=[e for e in after['events'] if e.get('weapon')=='multishot' and e['kind']=='attack']
   check(me['combat_points']==0 and me['stats']['points_spent']==7 and me['inventory']['multishot']==0,'Second real salvo spends four points and the remaining use, total spent seven')
   check(me['stats']['shots']==12 and len(events)==5 and {cell for e in events for cell in e['cells']}=={90,91,92,93,94},'Two real UI salvos produce exactly five independently targeted shells')
   check(not errors,'Actual embedded frontend handles both new prices without JavaScript errors')
   report['outcome']={'combat_points':me['combat_points'],'points_spent':me['stats']['points_spent'],'shots':me['stats']['shots'],'salvo_events':len(events)}
   page.screenshot(path=str(out/'after-three-shot-salvo.png'));browser.close()
 finally:
  report['source_sha256_at_end']={n:hashlib.sha256((ROOT/'web'/n).read_bytes()).hexdigest() for n in sources}
  report['source_unchanged']=report['source_sha256']==report['source_sha256_at_end']
  (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));process.terminate()
  try:process.wait(timeout=5)
  except subprocess.TimeoutExpired:process.kill()
  log.close()

if __name__=='__main__':main()
