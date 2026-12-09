#!/usr/bin/env python3
"""Focused real-server regression: surrender, then open the profile directly."""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import demo_support as ds
from record_demo_v05 import BASE,IsolatedServer


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',action='store_true')
    args=parser.parse_args()
    out=ROOT/'artifacts'/('rating-profile-ui-v05-preview' if args.preview else 'rating-profile-ui-v05')
    out.mkdir(exist_ok=True,parents=True)
    ds.BASE,ds.OUT,ds.PREVIEW=BASE,out,args.preview
    checks,errors=[],[]

    def check(value,name):
        checks.append({'ok':bool(value),'name':name})
        print(('PASS ' if value else 'FAIL ')+name,flush=True)
        assert value,name

    with IsolatedServer(out,args.preview) as server,sync_playwright() as pw:
        browser=pw.chromium.launch(**ds.browser_options())
        context=browser.new_context(viewport={'width':1600,'height':1000},locale='ru-RU')
        ds.route_preview_assets(context)
        page=context.new_page()
        page.on('pageerror',lambda error:errors.append(str(error)))
        requests=[]
        page.on('request',lambda request:requests.append(request.url))
        try:
            page.goto(BASE,wait_until='domcontentloaded')
            page.locator('[data-network-mode="local"]').click()
            page.locator('#connect-nickname').fill('КОНТРОЛЬ РЕЙТИНГА')
            page.locator('#server-address').fill('127.0.0.1:8895')
            page.locator('#connect-server').click()
            page.wait_for_selector('#new-operation')
            check(page.evaluate('abyss.rating.profile.rating===1000'), 'The initial local identity starts at rating 1000')
            page.locator('#new-operation').click()
            page.locator('#room-name').fill('Проверка сдачи')
            page.locator('#bot-count').fill('0')
            page.locator('#create-room').click()
            page.wait_for_function('abyss.state?.phase==="lobby"')
            host=json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'))
            identity=ds.request('POST','/api/profiles',{'nickname':'ГОРИЗОНТ'})
            peer=ds.request('POST',f'/api/rooms/{host["room_id"]}/join',
                {'nickname':'ГОРИЗОНТ','profile_id':identity['profile_id'],'profile_token':identity['profile_token']})
            ds.endpoint(peer,'ready',{'ready':True})
            page.wait_for_function('abyss.state.players.length===2&&abyss.state.players.some(p=>p.ready)')
            page.locator('#ready-button').click()
            page.wait_for_function('abyss.state.players.every(p=>p.ready)')
            page.locator('#start-battle').click()
            page.wait_for_function('abyss.state.phase==="battle"')
            page.locator('#battle-menu').click()
            page.locator('#pause-leave').click()
            page.locator('#confirm-leave').click()
            page.wait_for_selector('#menu-profile')
            page.wait_for_function('abyss.session===null')
            ladder=ds.request('GET','/api/leaderboard')
            quitter=next(p for p in ladder['players'] if p['nickname']=='КОНТРОЛЬ РЕЙТИНГА')
            check(quitter['rating']==984 and quitter['games']==1,
                  'The actual surrender settles one rated loss on the server')
            page.evaluate("document.addEventListener('click',event=>{if(event.target.closest('#menu-profile')){window.__profileModal=document.querySelector('.modal');window.__profileHistory=document.querySelector('.career-history');}})")
            page.locator('#menu-profile').click()
            page.wait_for_function("document.querySelector('.rating-number')?.textContent==='984'")
            check(page.evaluate('abyss.rating.profile.rating===984&&abyss.rating.profile.games===1'),
                  'Opening the profile directly fetches the settled rating after surrender')
            check(page.evaluate("window.__profileModal===document.querySelector('.modal')&&window.__profileHistory===document.querySelector('.career-history')"),
                  'Refreshing the rating card preserves the existing modal and history elements')
            check(not any('/api/leaderboard' in url for url in requests),
                  'The correct profile rating does not require opening the leaderboard first')
            check('1 МАТЧЕЙ' in page.locator('[data-testid="rating-card"]').inner_text(),
                  'The refreshed card also displays the updated completed-match count')
            page.screenshot(path=str(out/'surrender-profile-updated.png'))
            check(not errors,'The surrender and direct profile refresh produce no JavaScript errors')
            (out/'report.json').write_text(json.dumps({'version':'0.5.0','preview_only':args.preview,
                'binary_sha256':server.binary_sha256,'checks':checks,'errors':errors,
                'profile':{k:v for k,v in quitter.items() if k!='id'}},ensure_ascii=False,indent=2))
        except Exception:
            page.screenshot(path=str(out/'failure.png'))
            raise
        finally:
            context.close()
            browser.close()


if __name__=='__main__':
    main()
