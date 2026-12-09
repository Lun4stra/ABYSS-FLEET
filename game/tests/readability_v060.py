#!/usr/bin/env python3
"""Readable DOM type and contained layouts at desktop and landscape sizes.
--preview explicitly serves working static assets against a real Rust API.
"""
import argparse, hashlib, json, os, pathlib, socket, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
SIZES=[(1920,1080),(1366,768),(844,390),(667,375)]
FONT_SCAN=r'''minimum=>{
 const bad=[],sizes=[],walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 while(walker.nextNode()){
  const node=walker.currentNode,text=node.textContent.trim(),el=node.parentElement;if(!text||!el||!el.getClientRects().length)continue;
  const style=getComputedStyle(el);if(style.visibility==='hidden'||style.display==='none')continue;
  const size=parseFloat(style.fontSize);sizes.push(size);
  if(size<minimum-.05)bad.push({tag:el.tagName,id:el.id,class:el.className,text:text.slice(0,75),size});
 }
 return {minimum:Math.min(...sizes),violations:bad,textNodes:sizes.length,documentWidth:document.documentElement.scrollWidth,viewport:innerWidth};
}'''

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--preview',action='store_true');parser.add_argument('--binary',type=pathlib.Path,default=ROOT/'target/release/abyss-server');args=parser.parse_args()
 out=ROOT/'artifacts'/('readability-v060-preview' if args.preview else 'readability-v060');out.mkdir(parents=True,exist_ok=True)
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 base='http://127.0.0.1:'+str(port);ds.BASE=base;ds.PREVIEW=args.preview
 env=os.environ.copy();env.update(BIND_ADDR='127.0.0.1:'+str(port),PUBLIC_URL=base,TURN_SECONDS='600',RATING_FILE=str(out/('ratings-'+str(int(time.time()*1000))+'.json')))
 log=(out/'server.log').open('w');process=subprocess.Popen([str(args.binary.resolve())],env=env,stdout=log,stderr=log)
 report={'version':'0.6.0','source_preview':args.preview,'binary_sha256':hashlib.sha256(args.binary.read_bytes()).hexdigest(),'source_sha256':{name:hashlib.sha256((ROOT/'web'/name).read_bytes()).hexdigest() for name in ['app.js','profile.js','v05.css','scene.js']},'checks':[],'fonts':{},'board_geometry':{},'errors':[]}
 def check(value,name):
  report['checks'].append({'name':name,'ok':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True)
  if not value:raise AssertionError(name)
 try:
  for _ in range(120):
   try:
    with urllib.request.urlopen(base+'/api/health') as res:health=json.load(res)
    break
   except OSError:
    if process.poll() is not None:raise RuntimeError('Rust host exited')
    time.sleep(.1)
  with sync_playwright() as pw:
   browser=pw.chromium.launch(**ds.browser_options());context=browser.new_context(viewport={'width':1920,'height':1080},locale='ru-RU');ds.route_preview_assets(context);page=context.new_page();page.on('pageerror',lambda error:report['errors'].append(str(error)));page.goto(base,wait_until='domcontentloaded');page.wait_for_selector('#menu-settings')
   def inspect(screen,width,height):
    page.wait_for_timeout(200)
    minimum=13 if height>600 else 11
    data=page.evaluate(FONT_SCAN,minimum);report['fonts'][screen+'-'+str(width)+'x'+str(height)]=data
    if data['violations']:print(json.dumps(data['violations'],ensure_ascii=False),flush=True)
    check(not data['violations'],screen+' '+str(width)+'x'+str(height)+' has no visible text below '+str(minimum)+' px')
    check(data['documentWidth']<=width+1,screen+' '+str(width)+'x'+str(height)+' stays within the viewport')
    overflow=page.evaluate('''()=>[...document.querySelectorAll('.battle-hud,.battle-bottom,.game-screen-header')].filter(e=>e.getClientRects().length&&e.scrollWidth>e.clientWidth+2).map(e=>({class:e.className,width:e.clientWidth,scroll:e.scrollWidth}))''')
    check(not overflow,screen+' '+str(width)+'x'+str(height)+' fixed controls remain contained')
    page.screenshot(path=str(out/(screen+'-'+str(width)+'x'+str(height)+'.png')))
   for width,height in SIZES:
    page.set_viewport_size({'width':width,'height':height});inspect('menu',width,height)
    page.evaluate('abyss.showSettings()');inspect('settings',width,height);page.keyboard.press('Escape')
    page.evaluate('abyss.showProfile()');inspect('profile',width,height);page.keyboard.press('Escape')
    page.evaluate('abyss.showCreateRoom()');inspect('create',width,height);page.keyboard.press('Escape')
   page.set_viewport_size({'width':1920,'height':1080});page.evaluate('base=>abyss.connect(base,"МЕРИДИАН")',base);page.evaluate('abyss.createRoom({name:"Северный архипелаг",mode:"advanced",bots:6})');page.wait_for_selector('#ready-button')
   for width,height in SIZES:page.set_viewport_size({'width':width,'height':height});inspect('lobby',width,height)
   page.set_viewport_size({'width':1920,'height':1080});page.locator('#ready-button').click();page.wait_for_function('abyss.state.players.every(p=>p.ready)');page.locator('#start-battle').click();page.wait_for_selector('#battle-canvas')
   for width,height in SIZES:
    page.set_viewport_size({'width':width,'height':height});inspect('battle',width,height)
    canvas=page.locator('#battle-canvas').bounding_box();controls=page.locator('.camera-controls').bounding_box();h=canvas['height'];report['board_geometry'][str(width)+'x'+str(height)]={'canvas':canvas,'camera_controls':controls}
    check(h>=195 if width<760 else h>=210 if height<600 else h>=400,'Battle board retains useful height at '+str(width)+'x'+str(height))
    if height<600:check(controls['x']>=canvas['x']+canvas['width'],'Camera controls never cover a landscape player board at '+str(width)+'x'+str(height))
    check(page.locator('#event-readout').count()==0,'Per-shot event log stays absent at '+str(width)+'x'+str(height))
   page.set_viewport_size({'width':1920,'height':1080});page.evaluate('abyss.showResults()');page.wait_for_selector('.stats-table')
   for width,height in SIZES:page.set_viewport_size({'width':width,'height':height});inspect('stats',width,height)
   check(not report['errors'],'All enlarged interfaces render without JavaScript errors')
   browser.close()
 finally:
  (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));process.terminate()
  try:process.wait(timeout=4)
  except subprocess.TimeoutExpired:process.kill()
  log.close()
if __name__=='__main__':main()
