#!/usr/bin/env python3
"""Real FFA economy, defenses and renderer integration, using public APIs/UI only."""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, socket, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
FLEET=[[0,1,2,3],[20,21,22],[40,41,42],[60,61],[64,65],[68,69],[80],[82],[84],[86]]

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--binary',type=pathlib.Path,default=ROOT/'target/release/abyss-server');args=parser.parse_args()
 out=ROOT/'artifacts'/'arsenal-renderer-v060';out.mkdir(parents=True,exist_ok=True)
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 base='http://127.0.0.1:'+str(port)
 def request(method,path,body=None,token=None):
  headers={'Content-Type':'application/json'}
  if token:headers['Authorization']='Bearer '+token
  try:
   with urllib.request.urlopen(urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers,method=method),timeout=12) as res:return json.load(res)
  except urllib.error.HTTPError as error:raise RuntimeError(f'{method} {path}: {error.code} {error.read().decode()}') from error
 def cmd(session,command,body=None):return request('POST','/api/rooms/'+session['room_id']+'/'+command,{} if body is None else body,session['token'])
 def get(session):return request('GET','/api/rooms/'+session['room_id']+'/state',token=session['token'])
 def player(view,session):return next(p for p in view['players'] if p['id']==session['player_id'])
 def action(session,weapon,target=None,x=0,y=0,**extra):
  view=get(session);return cmd(session,'action',dict(weapon=weapon,target_id=(target or session)['player_id'],x=x,y=y,expected_revision=view['revision'],**extra))
 checks=[];errors=[];traces={};report={'binary_sha256':hashlib.sha256(args.binary.read_bytes()).hexdigest(),'checks':checks,'errors':errors,'mocked':False,'fixture':'Four players. Two earn points through ordinary cannon hits against two legal fleets.'}
 def check(value,name):
  checks.append({'name':name,'ok':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True);assert value,name
 def wait(predicate,timeout=12):
  end=time.time()+timeout
  while time.time()<end:
   value=predicate()
   if value:return value
   # The live browser already polls this token. Keep fixture observation below
   # the production read quota, including the client's action-deadline refresh.
   time.sleep(.25)
  raise AssertionError('Timed out waiting for authoritative server state')
 log=(out/'server.log').open('w');env=os.environ.copy();env.update(BIND_ADDR='127.0.0.1:'+str(port),PUBLIC_URL=base,SERVER_NAME='ARSENAL RENDERER VALIDATION',TURN_SECONDS='600',RATING_FILE=str(out/('ratings-'+str(int(time.time()*1000))+'.json')))
 process=subprocess.Popen([str(args.binary.resolve())],env=env,stdout=log,stderr=log);page=None
 try:
  health=None
  for _ in range(120):
   try:health=request('GET','/api/health');break
   except OSError:
    if process.poll() is not None:raise RuntimeError('Rust server exited')
    time.sleep(.1)
  check(health['version']=='0.6.0','Actual Rust server is version 0.6.0')
  for file in ['app.js','scene.js','profile.js']:
   with urllib.request.urlopen(base+'/'+file) as res:data=res.read()
   check(data==(ROOT/'web'/file).read_bytes(),'Embedded '+file+' matches the tested source')
  with sync_playwright() as pw:
   browser=pw.chromium.launch(**ds.browser_options());page=browser.new_page(viewport={'width':1600,'height':1000},locale='ru-RU');page.on('pageerror',lambda error:errors.append(str(error)))
   page.goto(base,wait_until='domcontentloaded');page.wait_for_function('!!window.abyss');page.evaluate('base=>abyss.connect(base,"СЕВЕР")',base);page.evaluate('abyss.createRoom({name:"Арсенал: проверка",mode:"advanced",format:"free_for_all",bots:0})');page.wait_for_function('abyss.state?.phase==="lobby"')
   p0=json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'))
   sessions=[p0]+[request('POST','/api/rooms/'+p0['room_id']+'/join',{'nickname':name}) for name in ['ПРИБОЙ','ПОЛЮС','РИФ']];p0,p1,p2,p3=sessions
   for session in sessions:cmd(session,'fleet',{'ships':FLEET,'mines':[],'aa':[]});cmd(session,'ready',{'ready':True})
   cmd(p0,'start');page.wait_for_selector('#battle-canvas');page.evaluate('abyss.setMuted(false)');page.locator('#battle-sound').click();page.locator('#battle-sound').click()
   def unlocked(session):return wait(lambda:(v if not v.get('pending_action') else None) if (v:=get(session)) else None)
   def ownturn():
    view=unlocked(p0)
    if view['current_player_id']==p1['player_id']:action(p1,'pass');unlocked(p0)
    page.evaluate('abyss.refresh()');page.wait_for_function('abyss.canAct')
   # No scores, hit markers, clocks or game objects are injected into the client.
   # These forty legal shots keep ordinary hit combos until both sacrificial fleets sink.
   for shooter,victim in [(p0,p2),(p1,p3)]:
    for number,index in enumerate(sum(FLEET,[]),1):
     action(shooter,'cannon',victim,index%10,index//10);unlocked(shooter)
     if number%5==0:print('SETUP '+player(get(shooter),shooter)['name']+' '+str(number)+'/20 legal hits',flush=True)
    check(player(get(shooter),shooter)['combat_points']==43,'Twenty normal hits and ten sinkings yield 43 points for '+player(get(shooter),shooter)['name'])
    check(not player(get(shooter),victim)['alive'],'The scored fixture fleet is eliminated through real attacks')
    if shooter is p0:action(p0,'pass');unlocked(p1)
   page.evaluate('abyss.refresh()')
   def trace_start():
    page.evaluate('()=>{clearInterval(window.__arsenalTraceTimer);window.__arsenalTrace=[];window.__arsenalTraceTimer=setInterval(()=>{if(abyss.scene)window.__arsenalTrace.push({at:performance.now(),locked:abyss.actionLocked,effects:abyss.scene.effects});},30)}')
   def trace_stop(name):
    values=page.evaluate('()=>{clearInterval(window.__arsenalTraceTimer);return window.__arsenalTrace}');traces[name]=values;return [effect for sample in values for effect in sample['effects']]
   def click_target(weapon,target,index):
    page.evaluate('weapon=>abyss.selectWeapon(weapon)',weapon);point=page.evaluate('([id,index])=>abyss.projectCell(id,index)',[target['player_id'],index]);page.mouse.click(point['x'],point['y'])
   # First radar is wholly consumed by a global jammer on the target fleet.
   action(p1,'jammer');unlocked(p0);page.evaluate('abyss.refresh()');page.wait_for_function('abyss.canAct')
   trace_start();before=get(p0);click_target('radar',p1,88);wait(lambda:any(e['kind']=='jammed' for e in get(p0)['events']));unlocked(p0);page.wait_for_timeout(250);effects=trace_stop('jammed-radar');after=get(p0)
   jammed=[e for e in after['events'] if e['kind']=='jammed'][-1]
   check(jammed['weapon']=='radar','The real server emits jammed radar event kind consumed by the renderer')
   check(not {'contact','scanned_water'}&set(player(after,p1)['board']['cells']),'Jammed radar exposes neither contacts nor scanned water')
   check(not player(get(p1),p1)['jammer_active'] and player(get(p1),p1)['inventory']['jammer']==1,'One hostile radar consumes the previously paid jammer')
   check(player(after,p0)['inventory']['radar']==1 and player(after,p0)['combat_points']==38,'Jammed scan still spends its radar charge and five earned points')
   check(any(e['kind']=='jammed' and e['interference']['scope']=='whole_board' and e['interference']['visualClip']=='radar_disc' and e['interference']['contactCells']==[] for e in effects),'Actual jammed event draws clipped interference without ship-revealing contacts')
   # The second scan encounters a real decoy in otherwise empty water.
   action(p1,'decoy',p1,9,9);unlocked(p0);page.evaluate('abyss.refresh()');page.wait_for_function('abyss.canAct');trace_start();click_target('radar',p1,88);wait(lambda:player(get(p0),p0)['inventory']['radar']==0);unlocked(p0);page.wait_for_timeout(200);effects=trace_stop('decoy-radar');after=get(p0)
   check(player(after,p1)['board']['cells'][99]=='contact','A legal decoy appears as an indistinguishable radar contact')
   check(any(e['kind']=='radar' and e['weapon']=='radar' for e in effects),'The successful decoy scan reaches the real radar renderer')
   check(player(get(p1),p1)['inventory']['decoy']==1,'Decoy deployment spends one use')
   # Fighter first: columns C-H in rows 1-2, two hits on an intact battleship.
   ownturn();before=get(p0);trace_start();click_target('fighter',p1,4);wait(lambda:player(get(p0),p0)['inventory']['fighter']==1);unlocked(p0);page.wait_for_timeout(300);effects=trace_stop('fighter');after=get(p0)
   fighter=[e for e in after['events'] if e.get('weapon')=='fighter' and e['kind']=='attack'][-1]
   check(len(fighter['cells'])==12,'A real fighter attack resolves the complete shifted 6x2 region')
   real_fighter=[e for e in effects if e['weapon']=='fighter' and e['kind']=='attack']
   check(bool(real_fighter) and all(e['payloads']==[] for e in real_fighter) and any(len(e['machinegun']['projectiles'])==12 and all(p['kind']=='bullet' for p in e['machinegun']['projectiles']) for e in real_fighter),'Fighter renderer receives twelve machinegun projectiles and no bomb payloads')
   check(any(e['aircraft']['direction']==1 and e['aircraft']['visible'] for e in real_fighter),'Own aircraft traverses the actual scene left to right')
   check(player(after,p0)['stats']['points_spent']-player(before,p0)['stats']['points_spent']==10,'Fighter deducts ten genuinely earned points')
   check(max((e['impactCallbacks'] for e in real_fighter),default=0)==12,'Twelve fighter cell impacts reach individual impact callbacks')
   # Enhanced cannon has five independent cells and a cannon-origin trace.
   ownturn();before=get(p0);trace_start();click_target('improved',p1,21);wait(lambda:player(get(p0),p0)['inventory']['improved']==1);unlocked(p0);page.wait_for_timeout(250);effects=trace_stop('improved');after=get(p0)
   improved=[e for e in after['events'] if e.get('weapon')=='improved' and e['kind']=='attack'][-1]
   check(set(improved['cells'])=={11,20,21,22,31},'Improved gun resolves the five-cell plus via the real server')
   check(any(e['weapon']=='improved' and e['cannonOrigin']['boardId']==p0['player_id'] for e in effects),'Improved shot animates from the attacking fleet through the gun renderer')
   check(player(after,p0)['stats']['points_spent']-player(before,p0)['stats']['points_spent']==6,'Improved gun costs six points and one of its two uses')
   # A three-shell salvo selects actual cells and commits once.
   ownturn();before=get(p0);page.evaluate('abyss.selectWeapon("multishot");abyss.setMultiCount(3)')
   for index in [0,1,80]:
    point=page.evaluate('([id,index])=>abyss.projectCell(id,index)',[p1['player_id'],index]);page.mouse.click(point['x'],point['y'])
   check(page.evaluate('abyss.multiTargets.length===3') and '12 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Real UI composes three unique shells for 2+4+6 points')
   trace_start();page.locator('#touch-confirm').click();wait(lambda:player(get(p0),p0)['inventory']['multishot']==1);unlocked(p0);page.wait_for_timeout(250);effects=trace_stop('multishot');after=get(p0)
   multi=[e for e in after['events'] if e.get('weapon')=='multishot' and e['kind']=='attack']
   check(len(multi)==3 and {cell for e in multi for cell in e['cells']}=={0,1,80},'One multishot command emits three authoritative single-cell attacks')
   check(len({e['id'] for e in effects if e['weapon']=='multishot'})==3,'Renderer receives and animates each authoritative multishot projectile')
   check(player(after,p0)['stats']['points_spent']-player(before,p0)['stats']['points_spent']==12,'Three-shell salvo spends the escalating total of twelve points')
   check(not errors,'New real defense and weapon event kinds render without JavaScript errors')
   page.screenshot(path=str(out/'after-new-arsenal.png'));report['economy']={k:player(after,p0)[k] for k in ['combat_points','inventory','stats']};report['trace_frames']={key:len(value) for key,value in traces.items()}
   browser.close()
 finally:
  if page:
   try:page.screenshot(path=str(out/'last-state.png'))
   except Exception:pass
  (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));(out/'traces.json').write_text(json.dumps(traces,ensure_ascii=False));process.terminate()
  try:process.wait(timeout=4)
  except subprocess.TimeoutExpired:process.kill()
  log.close()
if __name__=='__main__':main()
