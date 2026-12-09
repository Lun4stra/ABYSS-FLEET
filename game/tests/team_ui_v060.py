#!/usr/bin/env python3
"""Two independent browsers against the real embedded Rust server, no UI/API stubs."""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, socket, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
FLEET=[[0,1,2,3],[20,21,22],[40,41,42],[60,61],[64,65],[68,69],[80],[82],[84],[86]]

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--binary',type=pathlib.Path,default=ROOT/'target/release/abyss-server');parser.add_argument('--preview',action='store_true');args=parser.parse_args()
 out=ROOT/'artifacts'/('team-ui-v060-preview' if args.preview else 'team-ui-v060');out.mkdir(parents=True,exist_ok=True)
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 base='http://127.0.0.1:'+str(port)
 ds.BASE=base;ds.PREVIEW=args.preview
 def request(method,path,body=None,token=None):
  headers={'Content-Type':'application/json'}
  if token:headers['Authorization']='Bearer '+token
  req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers,method=method)
  try:
   with urllib.request.urlopen(req,timeout=12) as res:return json.load(res)
  except urllib.error.HTTPError as error:raise RuntimeError(f'{method} {path}: {error.code} {error.read().decode()}') from error
 def cmd(session,command,body=None):return request('POST','/api/rooms/'+session['room_id']+'/'+command,{} if body is None else body,session['token'])
 def get(session):return request('GET','/api/rooms/'+session['room_id']+'/state',token=session['token'])
 log=(out/'server.log').open('w');env=os.environ.copy();rating=out/('ratings-'+str(int(time.time()*1000))+'.json')
 env.update(BIND_ADDR='127.0.0.1:'+str(port),PUBLIC_URL=base,SERVER_NAME='UI 0.6.0 VALIDATION',TURN_SECONDS='600',RATING_FILE=str(rating))
 process=subprocess.Popen([str(args.binary.resolve())],env=env,stdout=log,stderr=log)
 checks=[];errors=[];pages=[];report={'binary_sha256':hashlib.sha256(args.binary.read_bytes()).hexdigest(),'source_sha256':{name:hashlib.sha256((ROOT/'web'/name).read_bytes()).hexdigest() for name in ['app.js','profile.js','v05.css','scene.js']},'checks':checks,'errors':errors,'mocked':False,'source_preview':args.preview}
 def check(value,name):
  checks.append({'name':name,'ok':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True);assert value,name
 def wait(predicate,timeout=12):
  deadline=time.time()+timeout
  while time.time()<deadline:
   value=predicate()
   if value:return value
   if args.preview and pages:pages[0].wait_for_timeout(180)
   else:time.sleep(.18)
  raise AssertionError('Timed out waiting for real server state')
 try:
  health=wait(lambda:request('GET','/api/health') if process.poll() is None else None) if False else None
  for _ in range(120):
   try:health=request('GET','/api/health');break
   except OSError:
    if process.poll() is not None:raise RuntimeError('Rust server exited; see '+str(out/'server.log'))
    time.sleep(.1)
  check(health['version']=='0.6.0','Actual Rust server reports version 0.6.0')
  if not args.preview:
   for file in ['app.js','profile.js','v05.css']:
    with urllib.request.urlopen(base+'/'+file) as res:data=res.read()
    check(data==(ROOT/'web'/file).read_bytes(),'Embedded '+file+' exactly matches the current source')
  with sync_playwright() as pw:
   browsers=[pw.chromium.launch(**ds.browser_options()) for _ in range(2)];contexts=[browser.new_context(viewport={'width':1500,'height':930},locale='ru-RU') for browser in browsers]
   for context in contexts:ds.route_preview_assets(context)
   pages=[context.new_page() for context in contexts]
   for i,page in enumerate(pages):
    page.on('pageerror',lambda error,i=i:errors.append(str(i)+': '+str(error)));page.goto(base,wait_until='domcontentloaded');page.wait_for_function('!!window.abyss');page.evaluate('([base,name])=>abyss.connect(base,name)',[base,['СЕВЕРНЫЙ','ГОРИЗОНТ'][i]])
   host,ally=pages
   host.locator('#new-operation').click();host.locator('[data-format="teams"]').click();host.locator('#room-name').fill('Согласованный залп');host.locator('#create-room').click();host.wait_for_function('abyss.state?.phase==="lobby"')
   hs=json.loads(host.evaluate('sessionStorage.getItem("abyss_session")'))
   ally.evaluate('id=>abyss.joinRoom(id,"ГОРИЗОНТ")',hs['room_id']);ally.wait_for_function('abyss.state?.phase==="lobby"');as_=json.loads(ally.evaluate('sessionStorage.getItem("abyss_session")'))
   host.wait_for_function('abyss.state.players.length===2')
   host.locator('[data-assign-team="'+as_['player_id']+'"]').select_option('1')
   wait(lambda:get(hs)['players'][1]['team_id']==1)
   enemies=[request('POST','/api/rooms/'+hs['room_id']+'/join',{'nickname':name}) for name in ['ПРИБОЙ','РИФ']]
   for enemy in enemies:cmd(hs,'team',{'player_id':enemy['player_id'],'team_id':2});cmd(enemy,'fleet',{'ships':FLEET,'mines':[],'aa':[]});cmd(enemy,'ready',{'ready':True})
   host.evaluate('abyss.refresh()');ally.evaluate('abyss.refresh()')
   check(host.evaluate('abyss.state.format==="teams"&&abyss.state.players.filter(p=>p.team_id===1).length===2&&abyss.state.players.filter(p=>p.team_id===2).length===2'),'Menu creation and lobby assignment produce two actual teams of two')
   host.locator('#lobby-profile').click();host.locator('[data-cursor-color="#61e5c4"]').click()
   check(not host.locator('#use-cursor-color').is_checked(),'Own cursor color opt-in is off for a new profile')
   initial_cursor=host.evaluate('getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")')
   host.locator('#apply-appearance').click();host.wait_for_function('abyss.profile.cursor_color==="#61e5c4"')
   check(host.evaluate('getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")')==initial_cursor,'Publishing allied color does not color the local pointer without opt-in')
   host.keyboard.press('Escape')
   for page in pages:page.locator('#ready-button').click()
   host.wait_for_function('abyss.state.players.every(p=>p.ready)');host.locator('#start-battle').click()
   for page in pages:page.wait_for_function('abyss.state?.phase==="battle"')
   check(host.evaluate('abyss.state.players.filter(p=>p.team_id===1).every(p=>p.board.ships.length===10)&&abyss.state.players.filter(p=>p.team_id===2).every(p=>p.board.ships.length===0)'),'Server reveals ally fleets while enemy live ship geometry stays hidden')
   check(get(enemies[0])['players'][0]['board']['ships']==[],'The opposing team cannot see the allies private fleets')
   cursor_point=host.evaluate('id=>abyss.projectCell(id,11)',enemies[0]['player_id']);host.mouse.move(cursor_point['x'],cursor_point['y'])
   ally.wait_for_function('(id)=>abyss.state.team_intents?.some(p=>p.player_id===id&&p.cursor_color==="#61e5c4"&&p.cursor)',arg=hs['player_id'])
   check(True,'Fast presence delivers the applied profile color and actual cursor to the ally')
   ep=request('GET','/api/rooms/'+hs['room_id']+'/presence',token=enemies[0]['token'])
   check(not any(p['player_id']==hs['player_id'] for p in ep['team_intents']),'Enemy presence response excludes opposing cursors and attack previews')
   before=get(hs);host.mouse.move(cursor_point['x']+8,cursor_point['y']+4);host.wait_for_timeout(250);after=get(hs)
   check(before['revision']==after['revision'] and before['turn_deadline_ms']==after['turn_deadline_ms'],'Cursor movement does not change combat revision or the planning deadline')
   host.locator('#battle-profile').click();host.locator('[data-cursor-color="#bc93d2"]').click();host.locator('#use-cursor-color').check()
   host.wait_for_timeout(250);check(get(hs)['players'][0]['cursor_color']=='#61e5c4','An unapplied profile draft is never published')
   host.locator('[data-profile-filter="network"]').click();host.keyboard.press('Escape');host.locator('#profile-apply-close').click();host.wait_for_function('abyss.profile.cursor_color==="#bc93d2"&&abyss.profile.use_cursor_color')
   check(host.evaluate('getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")')!=initial_cursor,'Apply-and-close activates own custom color and keeps live game session')
   cursor_point=host.evaluate('id=>abyss.projectCell(id,11)',enemies[0]['player_id']);host.mouse.move(cursor_point['x'],cursor_point['y']);ally.wait_for_function('(id)=>abyss.state.team_intents?.some(p=>p.player_id===id&&p.cursor_color==="#bc93d2")',arg=hs['player_id'])
   check(True,'Changing color during battle updates the ally cursor after Apply')
   def aim(page,target,index):
    pt=page.evaluate('([id,index])=>abyss.projectCell(id,index)',[target,index]);page.mouse.click(pt['x'],pt['y']);page.wait_for_function('!!abyss.touchSelection')
   def cycle_enemy():
    view=wait(lambda:(v if v.get('current_team_id')==2 and not v.get('pending_action') else None) if (v:=get(enemies[0])) else None)
    for enemy in enemies:cmd(enemy,'plan',{'weapon':'pass','target_id':enemy['player_id'],'x':0,'y':0,'planning_epoch':view['planning']['epoch']})
    wait(lambda:(v if v.get('current_team_id')==1 and not v.get('pending_action') else None) if (v:=get(hs)) else None)
    for page in pages:page.evaluate('abyss.refresh()');page.wait_for_function('abyss.canAct')
   for index in range(3):
    for page,enemy in zip(pages,enemies):aim(page,enemy['player_id'],index)
    snapshot=get(hs);check(not snapshot.get('pending_action'),'Choosing targets only previews until the team confirms (stage '+str(index+1)+')')
    host.locator('#touch-confirm').click();host.wait_for_function('abyss.state.players.find(p=>p.id===abyss.state.you).planned')
    waiting=get(hs)
    check(waiting['phase']=='battle' and waiting['current_team_id']==1 and not waiting.get('pending_action') and len(waiting['planning']['submitted'])==1,'First committed ally waits without firing (stage '+str(index+1)+')')
    ally.locator('#touch-confirm').click();wait(lambda:get(hs).get('pending_action'))
    check(True,'Last ally commit launches a synchronized server batch (stage '+str(index+1)+')')
    wait(lambda:(v if v.get('current_team_id')==2 and not v.get('pending_action') else None) if (v:=get(hs)) else None)
    check(get(hs)['teams'][0]['combat_points']==2*(index+1),'Confirmed hits accumulate shared team points (stage '+str(index+1)+')')
    if index==0:
     for page in pages:page.evaluate('abyss.refresh()')
     point=host.evaluate('id=>abyss.projectCell(id,44)',enemies[0]['player_id']);sent_after=int(time.time()*1000);host.mouse.move(point['x'],point['y'])
     ally.wait_for_function('([id,after])=>abyss.state.team_intents?.some(p=>p.player_id===id&&p.cursor&&p.updated_at_ms>=after)',arg=[hs['player_id'],sent_after])
     check(True,'Inactive team members still publish their real cursor while the enemy plans')
     opened=time.monotonic();host.locator('#battle-profile').click()
     ally.wait_for_function('(id)=>!abyss.state.team_intents?.some(p=>p.player_id===id&&p.cursor)',arg=hs['player_id'])
     check(time.monotonic()-opened<1.5,'Opening a profile explicitly clears the ally cursor without waiting for presence expiry')
     host.keyboard.press('Escape')
    cycle_enemy()
   for page in pages:page.evaluate('abyss.refresh()')
   host.evaluate('abyss.selectWeapon("multishot");abyss.setMultiCount(2)')
   for enemy in enemies:
    pt=host.evaluate('id=>abyss.projectCell(id,20)',enemy['player_id']);host.mouse.click(pt['x'],pt['y'])
   host.locator('#touch-confirm').click();wait(lambda:len(get(hs)['planning']['submitted'])==1)
   reserved=get(hs)
   check(reserved['teams'][0]['reserved_points']==6,'A real two-projectile plan reserves six shared points')
   host.locator('#cancel-team-plan').click();wait(lambda:len(get(hs)['planning']['submitted'])==0)
   check(get(hs)['teams'][0]['reserved_points']==0,'Cancelling a real plan releases reserved points')
   host.screenshot(path=str(out/'teams-shared-fields.png'))
   # Eliminate a real teammate through ordinary legal enemy plans. Their token
   # remains connected, unlike surrender/leave, so it tests the actual observer.
   host_cells=[cell for ship in next(p for p in get(hs)['players'] if p['id']==hs['player_id'])['board']['ships'] for cell in ship['cells']]
   for offset in range(0,len(host_cells),2):
    phase=get(hs)
    for friendly in [hs,as_]:cmd(friendly,'plan',{'weapon':'pass','target_id':friendly['player_id'],'x':0,'y':0,'planning_epoch':phase['planning']['epoch']})
    phase=wait(lambda:(v if v.get('current_team_id')==2 and not v.get('pending_action') else None) if (v:=get(enemies[0])) else None)
    for enemy,cell in zip(enemies,host_cells[offset:offset+2]):cmd(enemy,'plan',{'weapon':'cannon','target_id':hs['player_id'],'x':cell%10,'y':cell//10,'planning_epoch':phase['planning']['epoch']})
    wait(lambda:(v if v.get('current_team_id')==1 and not v.get('pending_action') else None) if (v:=get(hs)) else None)
   for page in pages:page.evaluate('abyss.refresh()')
   host.wait_for_function('!abyss.state.players.find(p=>p.id===abyss.state.you).alive')
   check(not host.evaluate('abyss.canAct') and host.locator('#turn-status').inner_text()=='ПЛАНИРОВАНИЕ КОМАНДЫ','A real eliminated ally observes surviving teammates planning with the correct neutral caption')
   point=host.evaluate('id=>abyss.projectCell(id,55)',enemies[0]['player_id']);sent_after=int(time.time()*1000);host.mouse.move(point['x'],point['y'])
   ally.wait_for_function('([id,after])=>abyss.state.team_intents?.some(p=>p.player_id===id&&p.cursor&&p.cursor_color==="#bc93d2"&&p.updated_at_ms>=after)',arg=[hs['player_id'],sent_after])
   check(True,'An eliminated allied player still shares their applied-color cursor with the surviving ally')
   check(not host.locator('#event-readout').count(),'The combat HUD contains no per-shot event log above the pass control')
   for page in pages:page.locator('#battle-menu').click();page.locator('#pause-settings').click();page.locator('#settings-sound').click();page.locator('#settings-motion').click();page.keyboard.press('Escape')
   check(not errors,'Two independent real-server clients complete the flow without JavaScript errors')
   report['state']={k:get(hs)[k] for k in ['format','phase','teams','planning','revision']}
   for browser in browsers:browser.close()
 finally:
  (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));process.terminate()
  try:process.wait(timeout=4)
  except subprocess.TimeoutExpired:process.kill()
  log.close()
if __name__=='__main__':main()
