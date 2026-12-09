#!/usr/bin/env python3
"""Mock-native UI contract only; this does not emulate or prove a Windows VPN.

The game's original UI and real server run unchanged. Only the native adapter
enumeration response is stubbed. Clipboard operations use Chromium's actual
clipboard API. None of these fixture addresses enter the gameplay demo.
"""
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

FIXTURE={
    'running':True,'url':BASE,'port':8787,
    'addresses':['26.24.12.8:8787','192.168.10.5:8787'],
    'interfaces':[
        {'address':'26.24.12.8:8787','ip':'26.24.12.8','adapter':'Radmin VPN',
         'description':'Famatech Radmin VPN Ethernet Adapter','kind':'radmin'},
        {'address':'192.168.10.5:8787','ip':'192.168.10.5','adapter':'Ethernet',
         'description':'Ethernet fixture','kind':'lan'}
    ]
}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',action='store_true')
    args=parser.parse_args()
    out=ROOT/'artifacts'/('local-addresses-ui-v05-preview' if args.preview else 'local-addresses-ui-v05')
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
        context.grant_permissions(['clipboard-read','clipboard-write'],origin=BASE)
        ds.route_preview_assets(context)
        context.add_init_script('window.__nativeAddressFixture='+json.dumps(FIXTURE)+';'+r'''
          window.__nativeStatusCalls=0;
          window.__TAURI__={core:{invoke:async(command,args={})=>{
            if(command==='local_host_status'){
              window.__nativeStatusCalls++;
              return structuredClone(window.__nativeAddressFixture);
            }
            if(command==='api_request'){
              // Pass through to the real host, without stubbing its replies.
              const headers={Accept:'application/json'};
              if(args.body!==null&&args.body!==undefined)headers['Content-Type']='application/json';
              if(args.token)headers.Authorization='Bearer '+args.token;
              const response=await fetch(args.base+args.path,{method:args.method,headers,
                body:args.body===null||args.body===undefined?undefined:JSON.stringify(args.body)});
              return {status:response.status,body:await response.text()};
            }
            throw Error('Unsupported native command in mock UI contract: '+command);
          }}};
        ''')
        page=context.new_page()
        page.on('pageerror',lambda error:errors.append(str(error)))
        try:
            page.goto(BASE,wait_until='domcontentloaded')
            page.locator('[data-network-mode="local"]').click()
            page.locator('#connect-nickname').fill('КОНТРОЛЬ АДРЕСОВ')
            page.locator('#server-address').fill('127.0.0.1:8895')
            page.locator('#connect-server').click()
            page.wait_for_selector('[data-testid="local-address-panel"]')
            panel=page.locator('[data-testid="local-address-panel"]')
            check(panel.locator('.host-adapter-row').count()==2,
                  'Native status renders both Radmin and LAN rows in the unchanged game UI')
            radmin=panel.locator('[data-adapter-kind="radmin"]')
            lan=panel.locator('[data-adapter-kind="lan"]')
            check('RADMIN VPN / Radmin VPN' in radmin.inner_text() and '26.24.12.8:8787' in radmin.inner_text(),
                  'Radmin keeps the adapter name, distinct label and exact IPv4 port')
            check('ЛОКАЛЬНАЯ СЕТЬ / Ethernet' in lan.inner_text() and '192.168.10.5:8787' in lan.inner_text(),
                  'LAN keeps its separate label, adapter and exact IPv4 port')
            check(radmin.locator('small').get_attribute('title')=='Famatech Radmin VPN Ethernet Adapter',
                  'The actual adapter description remains available as a tooltip')
            radmin.locator('[data-copy-address]').click()
            page.wait_for_timeout(150)
            check(page.evaluate('navigator.clipboard.readText()')=='26.24.12.8:8787',
                  'Clicking the Radmin copy button writes exactly the address to the real clipboard')
            page.evaluate("window.__menuCanvas=document.querySelector('#menu-canvas');window.__newOperation=document.querySelector('#new-operation')")
            page.evaluate('''() => {
              const entry={address:'10.8.0.2:8787',ip:'10.8.0.2',adapter:'WireGuard',description:'Secondary VPN fixture',kind:'vpn'};
              window.__nativeAddressFixture.interfaces.push(entry);
              window.__nativeAddressFixture.addresses.push(entry.address);
            }''')
            page.locator('#host-addresses').click()
            page.wait_for_selector('[data-adapter-kind="vpn"]')
            check(panel.locator('.host-adapter-row').count()==3 and '10.8.0.2:8787' in panel.inner_text(),
                  'Refreshing discovers and displays a newly returned second VPN adapter')
            check(page.evaluate("window.__menuCanvas===document.querySelector('#menu-canvas')&&window.__newOperation===document.querySelector('#new-operation')"),
                  'Refreshing adapter rows preserves the surrounding game canvas and controls')
            page.locator('[data-adapter-kind="vpn"] [data-copy-address]').click()
            page.wait_for_timeout(150)
            check(page.evaluate('navigator.clipboard.readText()')=='10.8.0.2:8787',
                  'The newly refreshed adapter receives a working copy action')
            page.screenshot(path=str(out/'mock-native-address-panel.png'))
            calls=page.evaluate('window.__nativeStatusCalls')
            page.evaluate("window.__nativeAddressFixture.interfaces=window.__nativeAddressFixture.interfaces.filter(a=>a.kind!=='vpn');window.__nativeAddressFixture.addresses=window.__nativeAddressFixture.addresses.filter(a=>!a.startsWith('10.8.'))")
            page.wait_for_function("count=>window.__nativeStatusCalls>count&&document.querySelectorAll('.host-adapter-row').length===2",arg=calls,timeout=7000)
            check(page.locator('[data-adapter-kind="vpn"]').count()==0,
                  'The periodic native status refresh also removes a disconnected adapter automatically')
            check(not errors,'The mocked native address UI has no JavaScript runtime errors')
            (out/'report.json').write_text(json.dumps({'version':'0.5.0','preview_only':args.preview,
                'mock_native_contract_only':True,'physical_windows_or_radmin_session':False,
                'binary_sha256':server.binary_sha256,'checks':checks,'errors':errors,
                'note':'Only local_host_status native enumeration is stubbed; actual game UI, HTTP server and browser clipboard are used. Fixture addresses are not included in the demonstration.'},ensure_ascii=False,indent=2))
        except Exception:
            page.screenshot(path=str(out/'failure.png'))
            raise
        finally:
            context.close()
            browser.close()


if __name__=='__main__':
    main()
