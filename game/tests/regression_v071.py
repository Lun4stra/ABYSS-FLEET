"""Chromium smoke tests for 0.7.1 client compatibility, menu actions and per-hull buoyancy."""
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from functools import partial
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / 'web'))
server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
thread = Thread(target=server.serve_forever, daemon=True)
thread.start()
errors = []
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'])
        page = browser.new_page(viewport={'width': 1280, 'height': 820})
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='domcontentloaded')
        page.wait_for_function("document.querySelector('#menu-guide') !== null")
        assert page.locator('#menu-profile').count() == 0, 'Profile must not render before connecting'
        assert page.locator('#menu-rating').count() == 0, 'Rating must not render before connecting'
        page.locator('#menu-guide').click()
        assert page.locator('.modal').count() == 1, 'Rules button must work without connected session'
        page.keyboard.press('Escape')
        page.locator('#menu-settings').click()
        assert page.locator('.modal').count() == 1, 'Settings button must work without connected session'
        page.keyboard.press('Escape')
        assert not errors, f'Unexpected JS exception(s) while rendering menu: {errors}'
        physics = page.evaluate('''() => {
          const r = Object.create(window.BattleScene.prototype); r.reduced = false;
          const vessels = [
            [{id:'menu-flagship'}, {cells:[0,1,2,3]}],
            [{id:'menu-escort'}, {cells:[0,1,2]}],
            [{id:'menu-scout'}, {cells:[0,1]}],
          ];
          const poses=[];
          for (let t=0;t<=6;t+=.25) poses.push(vessels.map(([board,ship])=>{
             const m=r.shipWavePose(board,ship,t); return [m.heave,m.sway,m.roll];
          }));
          const reduced = Object.create(window.BattleScene.prototype); reduced.reduced=true;
          const still = reduced.shipWavePose(vessels[0][0],vessels[0][1],3);
          return {poses,still};
        }''')
        assert all(abs(n)<1e-10 for n in physics['still'].values()), 'Reduced motion must disable rocking'
        for i in range(3):
            a = physics['poses'][0][i]
            b = physics['poses'][12][i]
            assert any(abs(x-y)>1e-3 for x,y in zip(a,b)), f'Ship {i} is not moving'
        assert len({tuple(round(v,3) for v in physics['poses'][8][i]) for i in range(3)}) == 3, 'Ships are synchronized'
        # Health response is 0.7.0: do not claim incompatibility with a 0.7.1 client.
        page.route('http://127.0.0.1:8877/api/health',lambda route:route.fulfill(status=200,content_type='application/json',body='{"ok":true,"version":"0.7.0","engine":"rust"}'))
        page.route('http://127.0.0.1:8877/**',lambda route:route.fulfill(status=200,content_type='application/json',body='{"rooms":[],"profiles":[]}'))
        page.evaluate('''() => window.abyss.connect('http://127.0.0.1:8877','Тест').catch(e => window.__connect_error = e.message)''')
        page.wait_for_timeout(350)
        problem = page.evaluate('window.__connect_error || null')
        assert not problem or 'несовместим' not in problem, f'0.7.0 server rejected: {problem}'
        browser.close()
    print('PASS 0.7.1 Chromium: menus bind, 0.7.0 server accepted, independent vessel buoyancy, reduced-motion safe')
finally:
    server.shutdown()
    server.server_close()
