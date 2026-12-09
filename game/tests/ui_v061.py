#!/usr/bin/env python3
"""Focused hotfix UI checks using real static assets and a controlled API.
Authoritative price/refund rules have independent Rust and real-server tests.
"""
import copy, hashlib, json, pathlib, sys, threading, time, xml.etree.ElementTree as ET
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
OUT=ROOT/'artifacts'/'ui-v061'; OUT.mkdir(parents=True,exist_ok=True)
FLEET=[[0,1,2,3],[20,21,22],[40,41,42],[60,61],[64,65],[68,69],[80],[82],[84],[86]]
WEAPONS=['radar','bomber','fighter','torpedo','nuke','mine','aa','improved','multishot','decoy','jammer']
STATS={k:0 for k in ['shots','hits','damage','sunk','kills','accuracy','radars','mines_triggered','interceptions','turns','points_earned','points_spent']}
def player(i):
 return dict(id='p'+str(i),name=['СЕВЕР','ПОЛЮС','РИФ','ПРИБОЙ'][i-1],bot=False,alive=True,ready=True,fleet_complete=True,team_id=None,allied=i==1,planned=False,jammer_active=False,cursor_color='#61e5c4',remaining_ships=10,remaining_decks=20,stats=STATS.copy(),inventory={key:1 if key=='nuke' else 2 for key in WEAPONS},combat_points=2,board={'cells':['unknown']*100,'ships':[{'cells':ship,'sunk':False} for ship in FLEET] if i==1 else []},place=None)
state=dict(id='ui_v061_room',name='Проверка обновления',mode='advanced',format='free_for_all',phase='battle',revision=1,round=4,turn_index=0,current_player_id='p1',current_team_id=None,winner_id=None,winner_team_id=None,you='p1',role='player',host_id='p1',players=[player(i) for i in range(1,5)],spectators=[],events=[],pending_action=None,reveal_all=False,teams=[],planning={'active':False,'epoch':1,'submitted':[],'required':[],'plans':[]})
requests=[]; health_version='0.6.1'; checks=[]; errors=[]
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'web'),**kwargs)
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
base='http://127.0.0.1:'+str(server.server_port)
def route(route):
 path=route.request.url.split('/api/',1)[-1];body=route.request.post_data_json if route.request.post_data else {}
 requests.append((route.request.method,path,body)); result=None
 if path=='health':result={'ok':True,'version':health_version,'engine':'rust','rating_available':False}
 elif path=='rooms' and route.request.method=='GET':result={'rooms':[]}
 elif path=='rooms' or path.endswith('/join'):result={'room_id':state['id'],'player_id':'p1','token':'controlled-ui-test'}
 elif path.endswith('/appearance'):
  state['players'][0]['cursor_color']=body['cursor_color'];state['revision']+=1;result={'ok':True,'cursor_color':body['cursor_color'],'server_time_ms':int(time.time()*1000)}
 elif path.endswith('/presence'):
  result={'team_intents':[],'planning_epoch':state['planning']['epoch'],'server_time_ms':int(time.time()*1000)} if route.request.method=='GET' else {'ok':True}
 elif path.endswith('/latency'):result={'ping_ms':12}
 elif path.endswith('/plan'):
  cost=len(body['targets'])+1 if body['weapon']=='multishot' else 0
  state['planning']['plans']=[dict(player_id='p1',action=body,cost=cost)];state['planning']['submitted']=['p1'];state['players'][0]['planned']=True;state['teams'][0].update(reserved_points=cost,ready_count=1);state['revision']+=1;result=state
 else:result=state
 if result is state:
  result=copy.deepcopy(state);result['server_time_ms']=int(time.time()*1000);result['turn_deadline_ms']=result['server_time_ms']+45000
 route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
def check(value,name):
 checks.append({'name':name,'ok':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True);assert value,name
sources=['app.js','profile.js','v05.css','cursors.js','index.html','cursors/bibata/left_ptr.svg','cursors/bibata/hand2.svg']
start_hash={n:hashlib.sha256((ROOT/'web'/n).read_bytes()).hexdigest() for n in sources}
try:
 with sync_playwright() as pw:
  browser=pw.chromium.launch(**ds.browser_options());page=browser.new_page(viewport={'width':1600,'height':1000},locale='ru-RU');page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/api/**',route)
  page.goto(base,wait_until='domcontentloaded');page.wait_for_selector('#menu-profile')
  check(page.evaluate('abyss.profile.cursor_color==="#61e5c4"&&!abyss.profile.use_cursor_color&&getComputedStyle(document.documentElement).getPropertyValue("--cursor-color").trim()==="#61e5c4"'),'Fresh shared and local default use the second mint swatch')
  for kind,name in [('default','left_ptr.svg'),('pointer','hand2.svg')]:
   paths=[dict(p.attrib) for p in ET.fromstring((ROOT/'web/cursors/bibata'/name).read_text()) if p.tag.endswith('path')]
   check(page.evaluate('kind=>AbyssCursor.geometry[kind].paths',kind)==paths,'Runtime '+kind+' geometry exactly matches the retained upstream Bibata SVG')
  check(page.evaluate('JSON.stringify(AbyssCursor.hotspot())==="[7,2]"&&JSON.stringify(AbyssCursor.hotspot("pointer"))==="[14,2]"'),'Native arrow and hand use the scaled upstream hotspots')
  check(page.evaluate('getComputedStyle(document.documentElement).cursor===AbyssCursor.css("#61e5c4")'),'Ordinary cursor uses the shared Bibata SVG')
  page.locator('#menu-profile').hover()
  check(page.evaluate('getComputedStyle(document.querySelector("#menu-profile")).cursor===AbyssCursor.css("#61e5c4","pointer")'),'Enabled button uses the Bibata hand cursor')
  page.locator('#menu-profile').click();page.wait_for_selector('#profile-cursor-preview svg')
  check(page.locator('.cursor-swatch.active').get_attribute('data-cursor-color')=='#61e5c4','Second profile swatch is selected by default')
  check(page.evaluate('getComputedStyle(document.querySelector("#use-cursor-color")).cursor===AbyssCursor.css("#61e5c4","pointer")'),'Profile checkbox uses the Bibata hand rather than a text caret')
  page.screenshot(path=str(OUT/'profile-bibata-mint.png'))
  page.evaluate('window.cursorBefore=getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")')
  page.locator('[data-cursor-color="#bc93d2"]').click();page.locator('#use-cursor-color').check()
  check(page.evaluate('abyss.profile.draft.color==="#bc93d2"&&abyss.profile.cursor_color==="#61e5c4"&&cursorBefore===getComputedStyle(document.documentElement).getPropertyValue("--game-cursor")'),'Unapplied color and checkbox remain a draft without changing the actual cursor')
  page.keyboard.press('Escape');check(page.locator('#profile-unsaved button').count()==2,'Dirty profile offers the two existing save-or-discard choices')
  page.locator('#profile-discard-close').click();page.locator('#menu-profile').click();page.locator('[data-cursor-color="#bc93d2"]').click();page.locator('#apply-appearance').click()
  check(page.evaluate('abyss.profile.cursor_color==="#bc93d2"&&!abyss.profile.use_cursor_color&&getComputedStyle(document.documentElement).getPropertyValue("--cursor-color").trim()==="#61e5c4"'),'Applying a shared color keeps standard local cursor mint when opt-in is off')
  page.locator('#use-cursor-color').check();page.locator('#apply-appearance').click()
  check(page.evaluate('abyss.profile.use_cursor_color&&getComputedStyle(document.documentElement).getPropertyValue("--cursor-color").trim()==="#bc93d2"'),'Apply with local opt-in colors the same Bibata geometry')
  page.keyboard.press('Escape');page.reload(wait_until='domcontentloaded');page.wait_for_selector('#menu-profile')
  check(page.evaluate('abyss.profile.cursor_color==="#bc93d2"&&abyss.profile.use_cursor_color'),'Chosen color and local opt-in persist after reload')
  health_version='0.6.0';old_error=page.evaluate('base=>abyss.connect(base,"СЕВЕР").then(()=>"",e=>e.message)',base)
  check('0.6.1' in old_error and page.evaluate('abyss.session===null'),'Client rejects the old-price 0.6.0 server before joining')
  health_version='0.6.1';page.evaluate('base=>abyss.connect(base,"СЕВЕР")',base);page.evaluate('abyss.createRoom()');page.wait_for_selector('#battle-canvas')
  def refresh():
   state['revision']+=1;page.evaluate('abyss.refresh()');page.wait_for_function('rev=>abyss.state.revision===rev',arg=state['revision'])
  def budget(points):state['players'][0]['combat_points']=points;refresh()
  check(page.locator('[data-weapon="multishot"]').is_disabled(),'Two points do not enable a three-point salvo')
  budget(3);page.locator('[data-weapon="multishot"]').click()
  check(page.evaluate('abyss.multiCount===2') and '3 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Exactly three points immediately select two shots for three points')
  check(page.locator('#multishot-minus').is_disabled() and page.locator('#multishot-plus').is_disabled(),'At the minimum budget neither one-shot nor unaffordable third-shot selection is possible')
  budget(4);page.locator('#multishot-plus').click()
  check(page.evaluate('abyss.multiCount===3') and '4 ОЧК.' in page.locator('#multishot-cost').inner_text(),'One plus adds one shot and one point to the total')
  page.locator('#multishot-minus').click();check(page.evaluate('abyss.multiCount===2') and page.locator('#multishot-minus').is_disabled(),'Minus stops at the two-shot minimum')
  budget(7)
  for _ in range(4):page.locator('#multishot-plus').click()
  check(page.evaluate('abyss.multiCount===6') and '7 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Six-shot salvo costs seven points')
  for index in range(6):
   point=page.evaluate('index=>abyss.projectCell("p3",index)',index);page.mouse.click(point['x'],point['y'])
  check(page.evaluate('abyss.multiTargets.length===6') and not page.locator('#touch-confirm').is_disabled(),'Six distinct board clicks produce a confirmable six-shot volley')
  budget(3)
  check(page.evaluate('abyss.multiCount===2&&abyss.multiTargets.length===2') and '3 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Budget decrease clamps stale selection and previews to two affordable shots')
  before=sum(p.endswith('/action') or p.endswith('/plan') for _,p,_ in requests)
  error=page.evaluate('abyss.action({weapon:"multishot",target_id:"p3",x:8,y:8,targets:[{target_id:"p3",x:8,y:8}]}).then(()=>"",e=>e.message)')
  check('от 2 до 20' in error and before==sum(p.endswith('/action') or p.endswith('/plan') for _,p,_ in requests),'Malformed one-shot salvo is stopped before an API command')
  budget(2);check(page.locator('#touch-confirm').is_disabled(),'An unaffordable current selection cannot be confirmed after a budget update')
  # Team replacement includes this player's own reservation, but never an ally's.
  state['format']='teams';state['current_team_id']=1
  for p in state['players']:p['team_id']=1 if p['id'] in ['p1','p2'] else 2;p['allied']=p['team_id']==1
  state['teams']=[dict(id=1,name='СЕВЕР',combat_points=5,reserved_points=5,ready_count=1,required_count=2),dict(id=2,name='ЮГ',combat_points=None,reserved_points=None,ready_count=0,required_count=2)]
  state['planning']={'active':True,'epoch':2,'submitted':['p1'],'required':['p1','p2'],'plans':[dict(player_id='p1',cost=3,action={'weapon':'multishot','targets':[{'target_id':'p3','x':0,'y':0},{'target_id':'p3','x':1,'y':0}]})]};refresh()
  page.evaluate('abyss.selectWeapon("multishot")')
  check(not page.locator('[data-weapon="multishot"]').is_disabled() and page.evaluate('abyss.multiCount===2') and page.locator('#multishot-plus').is_disabled(),'Own three-point reservation can replace its plan without spending allied reserved points')
  state['teams'][0]['combat_points']=6;refresh();page.locator('#multishot-plus').click()
  check(page.evaluate('abyss.multiCount===3') and '4 ОЧК.' in page.locator('#multishot-cost').inner_text(),'Team replacement grows by exactly one available shared point')
  page.screenshot(path=str(OUT/'team-salvo-three-for-four.png'))
  state['teams'][0]['combat_points']=25;state['teams'][0]['reserved_points']=0;state['planning']['plans']=[];refresh();page.evaluate('abyss.setMultiCount(20)')
  check(page.evaluate('abyss.multiCount===20') and '21 ОЧК.' in page.locator('#multishot-cost').inner_text() and page.locator('#multishot-plus').is_disabled(),'Twenty-shot limit is preserved with the new twenty-one-point total')
  page.evaluate('abyss.showGuide()');check('2 выстрела за 3 очка' in page.locator('.modal-body').inner_text() and 'N×(N+1)' not in page.locator('.modal-body').inner_text(),'Guide explains the new base price without the obsolete quadratic formula')
  check(not errors,'Hotfix interfaces render without JavaScript errors')
  browser.close()
finally:
 end_hash={n:hashlib.sha256((ROOT/'web'/n).read_bytes()).hexdigest() for n in sources}
 report={'version':'0.6.1','mock_api':True,'scope':'Controlled API, real static UI and pointer gestures; authoritative prices tested separately.','checks':checks,'errors':errors,'source_sha256':end_hash,'source_sha256_at_start':start_hash,'source_unchanged':start_hash==end_hash}
 (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));server.shutdown()
