#!/usr/bin/env python3
"""Narrow responsive smoke of the frozen v0.5.0 release, without asset overrides."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'responsive-v05'
BINARY = ROOT / 'target' / 'release' / 'abyss-server'
EXPECTED_SHA = '7b54b050a775a866938f125c804e1403fbae39a0406c4fd3c734879a0ba023c9'
VIEWPORTS = [(915, 412, True), (812, 375, True), (1366, 768, False)]

GEOMETRY = r'''el => {
  const r=el.getBoundingClientRect(),style=getComputedStyle(el);
  const x=r.x+r.width/2,y=r.y+r.height/2,hit=document.elementFromPoint(x,y);
  const blockers=[];
  for(let parent=el.parentElement;parent;parent=parent.parentElement){
    const s=getComputedStyle(parent),b=parent.getBoundingClientRect();
    if(/hidden|auto|scroll|clip/.test(s.overflowX)&&(r.left<b.left-1||r.right>b.right+1))blockers.push({tag:parent.id||parent.className,axis:'x'});
    if(/hidden|auto|scroll|clip/.test(s.overflowY)&&(r.top<b.top-1||r.bottom>b.bottom+1))blockers.push({tag:parent.id||parent.className,axis:'y'});
  }
  return {x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom,right:r.right,
    displayed:style.display!=='none'&&style.visibility!=='hidden'&&r.width>0&&r.height>0,
    inViewport:r.left>=-1&&r.top>=-1&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1,
    centerUnobscured:!!hit&&(hit===el||el.contains(hit)),clippedBy:blockers,
    text:el.innerText||el.getAttribute('aria-label')||'',
    clientWidth:el.clientWidth,scrollWidth:el.scrollWidth};
}'''


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    actual_sha = hashlib.sha256(BINARY.read_bytes()).hexdigest()
    assert actual_sha == EXPECTED_SHA, 'Release binary hash differs from requested frozen build'
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        port = reserve.getsockname()[1]
    game.BASE = f'http://127.0.0.1:{port}'
    report = {'version':'0.5.0','binary_sha256':actual_sha,'expected_binary_sha256':EXPECTED_SHA,
              'embedded_assets_only':True,'asset_overrides':False,'port':port,
              'scope':'Browser layout and interaction smoke, not physical Android or Windows execution.',
              'viewport_results':[],'javascript_errors':[],'checks':[],'screenshots':[]}

    def check(ok, name, **details):
        entry={'ok':bool(ok),'name':name,**details};report['checks'].append(entry)
        print(('PASS ' if ok else 'FAIL ')+name,flush=True)
        return bool(ok)

    def screenshot(page, label, stage):
        name=f'{label}-{stage}.png';page.screenshot(path=str(OUT/name))
        report['screenshots'].append(name)

    def control(page, label, stage, selector, allow_scroll=False):
        locator=page.locator(selector)
        if locator.count()!=1:
            return check(False,f'{label} {stage}: {selector} exists exactly once',count=locator.count())
        initial=locator.evaluate(GEOMETRY)
        if allow_scroll and initial['displayed']:
            locator.scroll_into_view_if_needed(timeout=3000)
        metrics=locator.evaluate(GEOMETRY)
        ok=metrics['displayed'] and metrics['inViewport'] and metrics['centerUnobscured'] and not metrics['clippedBy']
        return check(ok,f'{label} {stage}: {selector} is visible and unobscured',
                     scroll_into_view_allowed=allow_scroll,metrics=metrics)

    def overflow(page,label,stage,selectors=()):
        values=page.evaluate('''selectors=>{
          const roots=[['document',document.documentElement],['body',document.body],['main',document.querySelector('#main-content')]];
          for(const selector of selectors){const el=document.querySelector(selector);if(el)roots.push([selector,el]);}
          return roots.filter(([,el])=>el).map(([name,el])=>({name,clientWidth:el.clientWidth,scrollWidth:el.scrollWidth,
            x:el.getBoundingClientRect().x,right:el.getBoundingClientRect().right,overflowX:getComputedStyle(el).overflowX}));
        }''',list(selectors))
        invalid=[v for v in values if v['scrollWidth']>v['clientWidth']+2]
        return check(not invalid,f'{label} {stage}: no horizontal overflow',regions=values)

    def profile(name):
        created=game.request('POST','/api/profiles',{'nickname':name})
        return {'profile_id':created['profile_id'],'profile_token':created['profile_token']}

    def seed_leaderboard():
        first=game.request('POST','/api/rooms',{'name':'Контроль рейтинга','nickname':'ВЕТЕР','mode':'classic','bots':0,**profile('ВЕТЕР')})
        second=game.request('POST',f'/api/rooms/{first["room_id"]}/join',{'nickname':'ПРОЛИВ',**profile('ПРОЛИВ')})
        for session in [first,second]:game.endpoint(session,'ready',{'ready':True})
        game.endpoint(first,'start');game.endpoint(second,'leave')
        settled=game.getstate(first)
        check(settled['rating']['status']=='settled','Real two-profile result populates the rating table without state injection')

    with tempfile.TemporaryDirectory(prefix='abyss-responsive-v05-') as runtime:
        env=os.environ.copy();env.update(BIND_ADDR=f'127.0.0.1:{port}',PUBLIC_URL=game.BASE,
            SERVER_NAME='RESPONSIVE CHECK',TURN_SECONDS='600',RATING_FILE=str(pathlib.Path(runtime)/'ratings.json'))
        with (OUT/'server.log').open('w') as log:
            process=subprocess.Popen([str(BINARY)],env=env,stdout=log,stderr=log)
            try:
                for _ in range(100):
                    if process.poll() is not None:raise RuntimeError('Isolated server exited')
                    try:
                        health=game.request('GET','/api/health')
                        break
                    except OSError:time.sleep(.1)
                else:raise RuntimeError('Isolated server did not start')
                check(health['version']=='0.5.0' and health['rating_persistent'],'Frozen release health and isolated persistent rating store are available')
                seed_leaderboard()
                with sync_playwright() as pw:
                    browser=None
                    try:
                        for width,height,touch in VIEWPORTS:
                            browser=pw.chromium.launch(**game.browser_options())
                            label=f'{width}x{height}';start_index=len(report['checks'])
                            context=browser.new_context(viewport={'width':width,'height':height},
                                device_scale_factor=1,has_touch=touch,is_mobile=touch,locale='ru-RU')
                            page=context.new_page()
                            page.on('pageerror',lambda error,label=label:report['javascript_errors'].append({'viewport':label,'error':str(error)}))
                            try:
                                page.goto(game.BASE,wait_until='domcontentloaded')
                                page.wait_for_function('window.abyss&&document.querySelector("#connect-server")')
                                page.evaluate('async()=>{await document.fonts.ready}')
                                page.wait_for_timeout(450)
                                overflow(page,label,'main menu',['.menu-console'])
                                screenshot(page,label,'01-main-menu')
                                for selector in ['#connect-nickname','#connect-server','#local-practice','#menu-profile','#menu-rating']:
                                    control(page,label,'main menu',selector,allow_scroll=True)
                                page.locator('[data-network-mode="local"]').click()
                                page.locator('#connect-nickname').fill('ШТУРМАН')
                                page.locator('#server-address').fill(game.BASE)
                                page.locator('#connect-server').click()
                                page.wait_for_selector('#new-operation')
                                page.locator('#menu-profile').click()
                                page.wait_for_selector('[data-testid="rating-card"]')
                                overflow(page,label,'profile rating card',['.modal','.rating-card'])
                                control(page,label,'profile rating card','#profile-rating',allow_scroll=True)
                                screenshot(page,label,'02-profile-rating')
                                page.locator('#profile-rating').click()
                                page.wait_for_selector('[data-testid="rating-table"] tbody tr')
                                overflow(page,label,'leaderboard',['.modal','.rating-card','.rating-ladder'])
                                control(page,label,'leaderboard','.modal-close',allow_scroll=True)
                                page.locator('.modal-close').click()
                                page.wait_for_selector('.modal-backdrop',state='detached')
                                page.locator('#new-operation').click()
                                page.locator('#room-name').fill('Акватория '+label)
                                page.locator('#create-room').click()
                                page.wait_for_selector('[data-testid="deployment-board"]')
                                room=page.evaluate('abyss.session.room_id')
                                opponents=[]
                                for index,name in enumerate(['ЛУНА','ПРИБОЙ'],1):
                                    session=game.request('POST',f'/api/rooms/{room}/join',{'nickname':name,**profile(name)})
                                    game.endpoint(session,'fleet',{'ships':game.fleet(index),'mines':[],'aa':[]})
                                    game.endpoint(session,'ready',{'ready':True});opponents.append(session)
                                page.evaluate('ships=>abyss.setFleet({ships,mines:[],aa:[]})',game.fleet(0))
                                page.wait_for_function('abyss.state.players.length===3&&abyss.deployment?.ships.length===10')
                                page.wait_for_timeout(240)
                                overflow(page,label,'lobby',['.deployment-layout','.deployment-area','.crew-area'])
                                for selector in ['#shuffle-fleet','#rotate-ship','#save-fleet','#cancel-edit','#ready-button','#start-battle']:
                                    control(page,label,'lobby',selector)
                                check(page.evaluate('abyss.state.rating.rated===true'),f'{label} lobby: distinct human profiles make the room ranked')
                                screenshot(page,label,'03-lobby')
                                start=page.locator('[data-cell="0"]').bounding_box();end=page.locator('[data-cell="90"]').bounding_box()
                                start_point={'x':start['x']+start['width']/2,'y':start['y']+start['height']/2}
                                end_point={'x':end['x']+end['width']/2,'y':end['y']+end['height']/2}
                                if touch:
                                    cdp=context.new_cdp_session(page)
                                    cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[start_point]})
                                    for fraction in [.25,.5,.75,1.0]:
                                        cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':start_point['x'],'y':start_point['y']+(end_point['y']-start_point['y'])*fraction}]})
                                else:
                                    page.mouse.move(start_point['x'],start_point['y']);page.mouse.down();page.mouse.move(end_point['x'],end_point['y'],steps=7)
                                page.wait_for_timeout(120)
                                preview=page.evaluate('abyss.deployment')
                                check(preview['dragging'] and preview['preview']['valid'] and preview['preview']['cells']==[90,91,92,93],
                                      f'{label} editor: actual drag shows an exact valid destination',preview=preview.get('preview'),dragging=preview.get('dragging'))
                                control(page,label,'editor preview','#placement-status')
                                screenshot(page,label,'04-editor-preview')
                                if touch:cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                                else:page.mouse.up()
                                page.wait_for_function('abyss.deployment.ships[0][0]===90&&!abyss.deployment.busy')
                                save_visible=control(page,label,'editor save','#save-fleet')
                                if save_visible:page.locator('#save-fleet').click()
                                else:
                                    page.evaluate('abyss.setFleet({ships:abyss.deployment.ships,mines:[],aa:[]})')
                                    page.reload(wait_until='domcontentloaded');page.wait_for_selector('#ready-button')
                                page.wait_for_timeout(180)
                                if control(page,label,'ready action','#ready-button'):page.locator('#ready-button').click()
                                else:page.evaluate('abyss.ready()')
                                page.wait_for_function('abyss.state.players.every(p=>p.ready)')
                                if control(page,label,'start action','#start-battle'):page.locator('#start-battle').click()
                                else:page.evaluate('abyss.start()')
                                page.wait_for_function('abyss.state.phase==="battle"&&abyss.scene?.boards.length===3')
                                page.wait_for_timeout(400)
                                overflow(page,label,'battle',['.battle-hud','.battle-bottom','.weapon-rack'])
                                for selector in ['#battle-menu','#battle-stats','#battle-sound','#camera-focus','#camera-fit','#pass-turn','[data-weapon="cannon"]','[data-weapon="nuke"]']:
                                    control(page,label,'battle',selector)
                                control(page,label,'current turn','#turn-name')
                                check('ШТУРМАН' in page.locator('#turn-name').inner_text(),f'{label} HUD: current captain name is present')
                                point=page.evaluate('id=>abyss.projectCell(id,54)',opponents[0]['player_id'])
                                if touch:
                                    page.touchscreen.tap(point['x'],point['y'])
                                    page.wait_for_function('abyss.touchSelection!==null')
                                    control(page,label,'touch fire action','#touch-confirm')
                                    check(page.locator('#touch-confirm').is_enabled(),f'{label} touch confirmation is enabled for a valid selected cell')
                                    page.locator('#touch-confirm').click()
                                else:page.mouse.click(point['x'],point['y'])
                                page.wait_for_function('id=>abyss.state.current_player_id===id',arg=opponents[0]['player_id'])
                                page.wait_for_timeout(750)
                                name_metrics=page.locator('#turn-name').evaluate(GEOMETRY)
                                check('ЛУНА' in name_metrics['text'] and name_metrics['inViewport'] and name_metrics['centerUnobscured'],
                                      f'{label} HUD: next player ЛУНА is visibly named after an actual missed shot',metrics=name_metrics)
                                screenshot(page,label,'05-battle-luna-turn')
                            except Exception as error:
                                check(False,f'{label} scenario completed',error=str(error))
                                try:screenshot(page,label,'failure')
                                except Exception:pass
                            finally:
                                items=report['checks'][start_index:]
                                report['viewport_results'].append({'width':width,'height':height,'touch_emulation':touch,
                                    'checks':len(items),'passed':sum(v['ok'] for v in items),'failed':sum(not v['ok'] for v in items)})
                                context.close()
                                browser.close()
                                browser=None
                    finally:
                        if browser:browser.close()
            finally:
                process.terminate()
                try:process.wait(timeout=4)
                except subprocess.TimeoutExpired:process.kill();process.wait()
                check(len(report['viewport_results'])==len(VIEWPORTS),'All three requested viewport scenarios were completed')
                check(not report['javascript_errors'],'No JavaScript runtime errors during the responsive smoke',errors=report['javascript_errors'])
                report['passed']=sum(c['ok'] for c in report['checks'])
                report['failed']=sum(not c['ok'] for c in report['checks'])
                report['runtime_rating_file_removed']=True
                (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
                lines=['# Responsive smoke - ABYSS FLEET v0.5.0','',f'Exact release SHA-256: `{actual_sha}`.',
                    '',f'Passed: {report["passed"]}. Failed: {report["failed"]}.',
                    '', 'Original embedded assets were used. All game state came from the public Rust HTTP API. The rating database was isolated and removed after the run. No frozen assets were edited.',
                    '', 'This is desktop Chromium with two touch landscape viewports. It does not establish physical Android, Windows or Radmin behavior.',
                    '', '| Viewport | Touch emulation | Passed | Failed |','| --- | --- | ---: | ---: |']
                for row in report['viewport_results']:lines.append(f'| {row["width"]}x{row["height"]} | {row["touch_emulation"]} | {row["passed"]} | {row["failed"]} |')
                if report['failed']:
                    lines+=['','## Observed failures','']+[f'- {c["name"]}: {c.get("error",c.get("metrics",c.get("regions","")))}' for c in report['checks'] if not c['ok']]
                (OUT/'REPORT.md').write_text('\n'.join(lines)+'\n')
    if report['failed']:raise SystemExit(1)

if __name__=='__main__':main()
