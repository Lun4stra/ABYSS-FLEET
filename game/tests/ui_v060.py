#!/usr/bin/env python3
"""Browser checks for in-place UI, appearance drafts and team action composition.
The server contract is stubbed here; authoritative rules are covered separately.
"""
import copy, hashlib, json, pathlib, sys, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
OUT=ROOT/'artifacts'/'ui-v060'
OUT.mkdir(parents=True,exist_ok=True)
FLEET=[[0,1,2,3],[20,21,22],[40,41,42],[60,61],[64,65],[68,69],[80],[82],[84],[86]]
WEAPONS=['radar','bomber','fighter','torpedo','nuke','mine','aa','improved','multishot','decoy','jammer']
STATS={k:0 for k in ['shots','hits','damage','sunk','kills','accuracy','radars','mines_triggered','interceptions','turns','points_earned','points_spent']}
def player(i,team=1):
 return dict(id='p'+str(i),name=['ШТОРМ','ГОРИЗОНТ','ВЕКТОР','ПРИБОЙ'][i-1],bot=False,alive=True,ready=False,fleet_complete=True,team_id=team,allied=team==1,planned=False,jammer_active=False,cursor_color='#d5bd80',remaining_ships=10,remaining_decks=20,stats=STATS.copy(),inventory={key:1 if key=='nuke' else 2 for key in WEAPONS},combat_points=100,board={'cells':['unknown']*100,'ships':[{'cells':ship,'sunk':False} for ship in FLEET] if team==1 else []},place=None)
state=dict(id='ui_v060_room',name='Проверка интерфейса',mode='advanced',format='teams',phase='lobby',revision=1,round=4,turn_index=0,current_player_id='p1',current_team_id=1,winner_id=None,winner_team_id=None,you='p1',role='player',host_id='p1',players=[player(1),player(2),player(3,2),player(4,2)],spectators=[],events=[],pending_action=None,reveal_all=False,teams=[{'id':i,'name':'СЕВЕР' if i==1 else 'ЮГ','combat_points':100 if i==1 else None,'reserved_points':0,'ready_count':0,'required_count':2} for i in [1,2]],planning={'active':True,'epoch':1,'submitted':[],'required':['p1','p2'],'plans':[]})
state['players'][2]['board']['cells'][99]='water'
requests=[]
state_reads=[]
release_pending_at=None
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'web'),**kwargs)
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
base='http://127.0.0.1:'+str(server.server_port)
def route(route):
 path=route.request.url.split('/api/',1)[-1]
 body=route.request.post_data_json if route.request.post_data else {}
 requests.append((route.request.method,path,body))
 result=None
 if path=='health':result={'ok':True,'version':'0.6.0','engine':'rust','rating_available':False}
 elif path=='rooms' and route.request.method=='GET':result={'rooms':[]}
 elif path=='rooms' or path.endswith('/join'):result={'room_id':state['id'],'player_id':'p1','token':'ui-test-only'}
 elif path.endswith('/state'):
  now=int(time.time()*1000);state_reads.append(now)
  if release_pending_at and now>=release_pending_at and state.get('pending_action'):
   state['pending_action']=None;state['revision']+=1
  result=state
 elif path.endswith('/appearance'):
  state['players'][0]['cursor_color']=body['cursor_color'];state['revision']+=1;result={'ok':True,'cursor_color':body['cursor_color'],'server_time_ms':int(time.time()*1000)}
 elif path.endswith('/fleet'):
  state['players'][0]['board']['ships']=[{'cells':ship,'sunk':False} for ship in body['ships']];state['players'][0]['fleet_complete']=len(body['ships'])==10;state['revision']+=1;result=state
 elif path.endswith('/shuffle'):
  state['players'][0]['board']['ships']=[{'cells':ship,'sunk':False} for ship in FLEET];state['players'][0]['fleet_complete']=True;state['revision']+=1;result=state
 elif path.endswith('/bots/remove'):
  state['players']=[p for p in state['players'] if not p['bot']];state['revision']+=1;result=state
 elif path.endswith('/bots'):
  bot=copy.deepcopy(player(4,2));bot.update(id='b1',name='БРИЗ',bot=True,ready=True);state['players'].append(bot);state['revision']+=1;result=state
 elif path.endswith('/plan/cancel'):
  state['planning']['plans']=[];state['planning']['submitted']=[];state['players'][0]['planned']=False;state['teams'][0].update(reserved_points=0,ready_count=0);state['revision']+=1;result=state
 elif path.endswith('/plan'):
  cost=len(body.get('targets',[]))*(len(body.get('targets',[]))+1) if body['weapon']=='multishot' else 0
  state['planning']['plans']=[dict(player_id='p1',action=body,cost=cost)];state['planning']['submitted']=['p1'];state['players'][0]['planned']=True;state['teams'][0].update(reserved_points=cost,ready_count=1);state['revision']+=1;result=state
 elif path.endswith('/latency'):result={'ping_ms':12}
 elif path.endswith('/presence'):result={'ok':True}
 else: result=state
 if result is state:
  result=copy.deepcopy(state);result['server_time_ms']=int(time.time()*1000);result['turn_deadline_ms']=result['server_time_ms']+45000
 route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
checks=[]
def check(value,name):
 checks.append({'ok':bool(value),'name':name});print(('PASS ' if value else 'FAIL ')+name,flush=True)
 assert value,name
with sync_playwright() as pw:
 browser=pw.chromium.launch(**ds.browser_options())
 page=browser.new_page(viewport={'width':1600,'height':1000},locale='ru-RU');errors=[]
 page.on('pageerror',lambda error:errors.append(str(error)))
 page.route('**/api/**',route)
 try:
  page.goto(base,wait_until='domcontentloaded');page.wait_for_selector('#menu-settings')
  page.evaluate('window.nicknameInput=document.querySelector("#connect-nickname");window.menuCanvas=document.querySelector("#menu-canvas")')
  page.locator('[data-network-mode="local"]').click()
  check(page.evaluate('nicknameInput===document.querySelector("#connect-nickname")&&menuCanvas===document.querySelector("#menu-canvas")'),'Switching connection tabs preserves the menu and nickname input')
  page.locator('#menu-settings').click();page.wait_for_timeout(200)
  page.evaluate('window.settingsPanel=document.querySelector(".modal");window.soundControl=document.querySelector("#settings-sound")')
  page.locator('#settings-sound').click();page.locator('#settings-motion').click()
  check(page.evaluate('settingsPanel===document.querySelector(".modal")&&soundControl===document.querySelector("#settings-sound")&&settingsPanel.getAnimations().length===0'),'Settings actions preserve existing controls without replaying entrance animation')
  page.keyboard.press('Escape');page.locator('#menu-profile').click();page.wait_for_timeout(200)
  page.evaluate('window.profilePanel=document.querySelector(".modal");window.appearance=document.querySelector(".appearance-settings");window.cursorBefore=getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")')
  page.locator('[data-cursor-color="#61e5c4"]').click();page.locator('[data-profile-filter="practice"]').click()
  check(page.evaluate('profilePanel===document.querySelector(".modal")&&appearance===document.querySelector(".appearance-settings")&&abyss.profile.draft.color==="#61e5c4"&&abyss.profile.cursor_color!=="#61e5c4"&&cursorBefore===getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")'),'Profile filters preserve draft color, modal and actual unapplied cursor')
  page.locator('.modal-close').click()
  check(page.locator('#profile-unsaved button').count()==2,'Dirty profile close offers exactly apply-and-close or discard-and-close')
  page.locator('#profile-discard-close').click();page.locator('#menu-profile').click()
  page.locator('[data-cursor-color="#61e5c4"]').click();page.locator('#apply-appearance').click()
  check(page.evaluate('abyss.profile.cursor_color==="#61e5c4"&&!abyss.profile.use_cursor_color&&cursorBefore===getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")'),'Applied allied color keeps own cursor standard when the local checkbox is off')
  page.locator('#use-cursor-color').check();page.locator('#cursor-color').focus();page.keyboard.press('Escape')
  check(page.locator('#profile-unsaved').count()==1,'Escape from focused input cannot silently discard appearance changes')
  page.locator('#profile-apply-close').click();page.wait_for_function('!document.querySelector(".modal")')
  check(page.evaluate('abyss.profile.use_cursor_color&&cursorBefore!==getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")'),'Apply-and-close saves the local cursor flag and activates the chosen cursor')
  page.locator('#menu-profile').click();page.locator('[data-cursor-color="#bc93d2"]').click();page.evaluate('abyss.showSettings()');page.locator('#profile-discard-close').click()
  check(page.locator('#settings-sound').count()==1,'Opening another window routes through the unsaved-profile choice')
  page.keyboard.press('Escape');page.evaluate('abyss.showCreateRoom()');page.locator('[data-format="teams"]').click()
  check(page.locator('#bot-count').count()==0 and 'СОВМЕСТНОЕ' in page.locator('#operation-summary').inner_text(),'Creation clearly selects teams without a bot quantity input')
  page.keyboard.press('Escape')
  page.evaluate('(base)=>abyss.connect(base,"ШТОРМ")',base);page.evaluate('abyss.createRoom({format:"teams"})');page.wait_for_selector('#clear-fleet')
  check(page.locator('#add-bot-count').count()==0 and page.locator('#remove-bot').count()==1 and page.locator('canvas[data-ship-model]').count()==10,'Lobby provides single add/remove buttons and ten actual ship preview canvases')
  page.locator('#add-bots').click();page.wait_for_function('abyss.state.players.some(p=>p.bot)');page.locator('#remove-bot').click();page.wait_for_function('!abyss.state.players.some(p=>p.bot)')
  check(any(path.endswith('/bots') and body=={} for _,path,body in requests) and any(path.endswith('/bots/remove') and body=={} for _,path,body in requests),'Each bot button makes one add/remove command')
  page.locator('#clear-fleet').click();check(page.locator('#ready-button').is_disabled(),'An empty fleet cannot confirm readiness')
  page.locator('#save-fleet').click();page.wait_for_function('abyss.state.players[0].board.ships.length===0')
  check(any(path.endswith('/fleet') and body.get('ships')==[] for _,path,body in requests),'Cleared fleet can be saved as an empty partial layout')
  page.locator('#shuffle-fleet').click();page.wait_for_function('abyss.state.players[0].fleet_complete');check(not page.locator('#ready-button').is_disabled(),'Ready returns after all ten ships are placed')
  state['phase']='battle';state['revision']+=1
  page.evaluate('abyss.refresh()');page.wait_for_selector('#battle-canvas');page.wait_for_timeout(300)
  check('СЕВЕР' in page.locator('#turn-name').inner_text() and 'КОМАНДЫ' in page.locator('#combat-points>span').inner_text(),'Team turn banner and shared point wallet are explicit')
  check(not page.locator('#event-readout').count() and page.locator('#pass-turn').count()==1,'The per-shot HUD log is removed while the pass action remains')
  page.evaluate('abyss.selectWeapon("multishot");abyss.setMultiCount(6)')
  check('42 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Six multishot projectiles display the escalating total of 42 points')
  for pid,index in [('p3',0),('p3',1),('p3',2),('p4',0),('p4',1),('p4',2)]:
   point=page.evaluate('([id,index])=>abyss.projectCell(id,index)',[pid,index]);page.mouse.click(point['x'],point['y'])
  check(page.evaluate('abyss.multiTargets.length===6&&new Set(abyss.multiTargets.map(t=>t.target_id)).size===2'),'Multishot composes six unique targets across two enemy boards')
  page.locator('#touch-confirm').click();page.wait_for_function('abyss.state.players[0].planned')
  plan=[body for method,path,body in requests if path.endswith('/plan')][-1]
  check(plan['weapon']=='multishot' and len(plan['targets'])==6 and plan['planning_epoch']==1,'Confirmed multishot sends one team plan with all targets and planning epoch')
  page.locator('#cancel-team-plan').click();page.wait_for_function('!abyss.state.players[0].planned')
  check(any(path.endswith('/plan/cancel') for _,path,_ in requests),'A committed team plan can be cancelled while waiting for allies')
  before=sum(path.endswith('/plan') or path.endswith('/action') for _,path,_ in requests)
  for weapon in ['cannon','improved','fighter','bomber','torpedo','nuke','radar','multishot']:
   error=page.evaluate('async weapon=>{try{await abyss.action({weapon,target_id:"p3",x:9,y:9,targets:weapon==="multishot"?[{target_id:"p3",x:9,y:9}]:undefined});return "";}catch(e){return e.message}}',weapon)
   check(bool(error),'Resolved target rejected client-side for '+weapon)
  check(before==sum(path.endswith('/plan') or path.endswith('/action') for _,path,_ in requests),'Resolved targets never issue an attack or plan request')
  page.locator('#battle-profile').click();page.locator('[data-cursor-color="#bc93d2"]').click();page.locator('#apply-appearance').click();page.wait_for_function('abyss.state.players[0].cursor_color==="#bc93d2"')
  check(any(path.endswith('/appearance') and body=={'cursor_color':'#bc93d2'} for _,path,body in requests),'Applied profile color publishes during battle without sending the local-only cursor flag')
  page.screenshot(path=str(OUT/'profile.png'));page.keyboard.press('Escape')
  page.screenshot(path=str(OUT/'battle-desktop.png'))
  page.set_viewport_size({'width':844,'height':390});page.wait_for_timeout(200);page.screenshot(path=str(OUT/'battle-landscape.png'))
  check(page.locator('#battle-canvas').bounding_box()['height']>170,'Landscape mobile layout retains usable board space')
  me=state['players'][0];me['alive']=False;me['remaining_ships']=0;me['remaining_decks']=0
  for ship in me['board']['ships']:
   ship['sunk']=True
   for cell in ship['cells']:me['board']['cells'][cell]='sunk'
  state['role']='spectator';state['current_player_id']='p2';state['planning']['required']=['p2'];state['teams'][0]['required_count']=1;state['revision']+=1
  page.evaluate('abyss.refresh()');page.wait_for_function('!abyss.state.players[0].alive')
  check(page.locator('#turn-status').inner_text()=='ПЛАНИРОВАНИЕ КОМАНДЫ' and 'СЕВЕР' in page.locator('#turn-name').inner_text(),'Eliminated ally sees a neutral planning caption beside the actual active allied team name')
  check(not page.evaluate('abyss.canAct'),'Eliminated ally remains a spectator while their surviving team plans')
  # End between the normal 400 ms heartbeats. One deadline refresh should
  # retrieve the authoritative release without an extra polling-period tail.
  prior_reads=len(state_reads)
  while len(state_reads)==prior_reads:page.wait_for_timeout(15)
  end_at=state_reads[-1]+500;release_pending_at=end_at
  state['pending_action']={'action_id':'deadline-refresh','started_at_ms':int(time.time()*1000),'ends_at_ms':end_at};state['revision']+=1
  page.evaluate('abyss.refresh()');page.wait_for_function('abyss.state.pending_action?.action_id==="deadline-refresh"')
  page.wait_for_function('!abyss.state.pending_action')
  release_read=min(t for t in state_reads if t>=end_at)
  check(release_read-end_at<150,'The authoritative action deadline refreshes immediately between regular state polls')
  end_at=int(time.time()*1000)+180;release_pending_at=end_at+800
  state['pending_action']={'action_id':'server-still-locked','started_at_ms':int(time.time()*1000),'ends_at_ms':end_at};state['revision']+=1
  page.evaluate('abyss.refresh()');page.wait_for_timeout(500)
  check(page.evaluate('abyss.actionLocked&&abyss.state.pending_action.action_id==="server-still-locked"'),'The client never guesses that an expired timer unlocked an authoritative pending action')
  check(sum(t>=end_at for t in state_reads)<=3,'An action deadline refresh runs once without a rapid retry loop')
  state['pending_action']=None;state['revision']+=1;release_pending_at=None;page.evaluate('abyss.refresh()')
  check(not errors,'No JavaScript errors occurred through settings, deployment and combat planning')
 finally:
  if errors:print('BROWSER ERRORS',errors,flush=True)
  page.screenshot(path=str(OUT/'last-state.png'))
  (OUT/'report.json').write_text(json.dumps({'version':'0.6.0','source_sha256':{name:hashlib.sha256((ROOT/'web'/name).read_bytes()).hexdigest() for name in ['app.js','profile.js','v05.css']},'mock_api':True,'checks':checks,'errors':errors},ensure_ascii=False,indent=2))
  browser.close();server.shutdown()
