#!/usr/bin/env python3
"""Visual UI fixtures for Elo badges; no rating rules or thresholds are changed."""
import copy, hashlib, io, json, pathlib, sys, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
OUT=ROOT/'artifacts'/'rating-badges-v060';OUT.mkdir(parents=True,exist_ok=True)
PROFILE=dict(id='visual-profile',nickname='МЕРИДИАН',rating=1000,games=12,wins=4)
VALUES=[100,1000,2200]
STATS={k:0 for k in ['shots','hits','damage','sunk','kills','accuracy','radars','mines_triggered','interceptions','turns','points_earned','points_spent']}
PLAYERS=[dict(id='p'+str(i),name=name,alive=True,bot=False,ready=True,fleet_complete=True,remaining_ships=10,remaining_decks=20,stats=STATS.copy(),inventory={},combat_points=0,board={'cells':['unknown']*100,'ships':[]},rating={'profile_id':'rated-'+str(i),'value':value,'before':value,'after':None,'delta':None,'games':12,'wins':4}) for i,(name,value) in enumerate(zip(['НОВИЧОК','МЕРИДИАН','АДМИРАЛ'],VALUES))]
STATE=dict(id='visual-rating-room',name='Учебная эскадра',mode='classic',format='free_for_all',phase='battle',revision=1,round=1,turn_index=0,current_player_id='p0',you='p0',role='player',host_id='p0',players=PLAYERS,spectators=[],events=[],pending_action=None,reveal_all=False,rating={'rated':True,'status':'active'})
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'web'),**kwargs)
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(server.server_port)
def route(route):
 path=route.request.url.split('/api/',1)[-1]
 if path=='health':result={'ok':True,'version':'0.6.0','engine':'rust','server_id':'badge-fixture','rating_available':True}
 elif path=='profiles':result={'profile_id':PROFILE['id'],'profile_token':'visual-fixture-only','profile':PROFILE}
 elif path=='profiles/me':result=PROFILE
 elif path=='leaderboard':result={'players':[dict(PROFILE,id='rated-'+str(i),nickname=p['name'],rating=value,position=i+1) for i,(p,value) in enumerate(zip(PLAYERS,VALUES))]}
 elif path=='rooms' and route.request.method=='GET':result={'rooms':[]}
 elif path=='rooms':result={'room_id':STATE['id'],'player_id':'p0','token':'visual-fixture-only'}
 elif path.endswith('/state'):
  result=copy.deepcopy(STATE);result.update(server_time_ms=int(time.time()*1000),turn_deadline_ms=int(time.time()*1000)+60000)
 elif path.endswith('/latency'):result={'ping_ms':12}
 else:result={'ok':True}
 route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
checks=[];errors=[]
def check(value,name):
 checks.append({'name':name,'ok':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True);assert value,name
def inspect_badges(page,context):
 metrics=page.locator('.skill-level').evaluate_all('''elements=>elements.map(e=>{const frame=e.querySelector('.skill-level-frame'),path=frame.querySelector('path'),b=e.querySelector('b'),r=e.getBoundingClientRect(),f=frame.getBoundingClientRect(),range=document.createRange();range.selectNodeContents(b);const text=range.getBoundingClientRect(),style=getComputedStyle(e);return {level:e.dataset.level,closed:/Z\\s*$/i.test(path.getAttribute('d')),stroke:getComputedStyle(path).strokeWidth,clip:style.clipPath,frameFits:Math.abs(r.width-f.width)<.1&&Math.abs(r.height-f.height)<.1,textFits:text.left>=r.left+2&&text.right<=r.right-2&&text.top>=r.top&&text.bottom<=r.bottom,center:Math.abs((text.left+text.right-r.left-r.right)/2)<1.5,color:style.color}})''')
 check(bool(metrics) and all(m['closed'] and m['stroke']=='2px' and m['clip']=='none' and m['frameFits'] for m in metrics),context+' badges use a closed, unclipped SVG frame')
 check(all(m['textFits'] and m['center'] for m in metrics),context+' enlarged one- and two-digit levels stay centered inside the frame')
 # Sample the eight side midpoints in the actual rendered badge, including
 # diagonal corners that the old rectangular inset shadow did not draw.
 for badge in page.locator('.skill-level').all():
  badge.scroll_into_view_if_needed();png=badge.screenshot();im=Image.open(io.BytesIO(png)).convert('RGB');color=badge.evaluate('e=>getComputedStyle(e).color');rgb=tuple(int(x) for x in color.removeprefix('rgb(').removesuffix(')').split(','));pixels=im.load();w,h=im.size
  for x,y in [(26,2),(43.5,8.5),(50,26),(43.5,43.5),(26,50),(8.5,43.5),(2,26),(8.5,8.5)]:
   cx,cy=round(x*w/52),round(y*h/52)
   found=any(max(abs(pixels[ix,iy][i]-rgb[i]) for i in range(3))<45 for ix in range(max(0,cx-2),min(w,cx+3)) for iy in range(max(0,cy-2),min(h,cy+3)))
   assert found,(context,badge.get_attribute('data-level'),'missing frame segment',x,y)
 check(True,context+' rendered contour contains all eight connected sides')
 return metrics
report={'mock_api':True,'purpose':'Visual Elo fixtures only','checks':checks,'errors':errors,'source_sha256':{name:hashlib.sha256((ROOT/'web'/name).read_bytes()).hexdigest() for name in ['app.js','v05.css','rating.js']},'contexts':{}}
with sync_playwright() as pw:
 browser=pw.chromium.launch(**ds.browser_options());page=browser.new_page(viewport={'width':1366,'height':768},locale='ru-RU');page.on('pageerror',lambda error:errors.append(str(error)));page.route('**/api/**',route)
 try:
  page.goto(base,wait_until='domcontentloaded');page.wait_for_selector('#menu-settings');page.evaluate('base=>abyss.connect(base,"МЕРИДИАН")',base)
  for value,level in zip(VALUES,[1,4,10]):
   PROFILE['rating']=value;page.evaluate('abyss.showProfile()');page.wait_for_selector('.rating-card [data-level="'+str(level)+'"]');page.wait_for_timeout(200)
   key='profile-level-'+str(level);report['contexts'][key]=inspect_badges(page,key);page.locator('.rating-card').screenshot(path=str(OUT/(key+'.png')));page.keyboard.press('Escape')
  PROFILE['rating']=1000;page.evaluate('abyss.showRating()');page.wait_for_selector('.rating-ladder [data-level="10"]');page.wait_for_timeout(200)
  report['contexts']['leaderboard']=inspect_badges(page,'leaderboard');page.locator('.rating-ladder').screenshot(path=str(OUT/'leaderboard-1-4-10.png'));page.keyboard.press('Escape')
  page.evaluate('abyss.createRoom({mode:"classic"})');page.wait_for_selector('#battle-canvas');page.evaluate('abyss.showResults()');page.wait_for_selector('.rating-result [data-level="10"]')
  report['contexts']['results']=inspect_badges(page,'results');page.locator('.results-table-wrap').screenshot(path=str(OUT/'results-1-4-10.png'))
  page.set_viewport_size({'width':844,'height':390});report['contexts']['results-landscape']=inspect_badges(page,'results-landscape');page.locator('.results-table-wrap').screenshot(path=str(OUT/'results-landscape-1-4-10.png'))
  check(not errors,'Rating badges render without JavaScript errors')
 finally:
  (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));browser.close();server.shutdown()
