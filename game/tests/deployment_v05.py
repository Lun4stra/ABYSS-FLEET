#!/usr/bin/env python3
"""Real pointer and keyboard checks for the isolated v0.5 fleet editor.

This verifies the editing surface; final layouts still go through Rust fleet
validation when the main client saves them. No test-only branches exist in the
editor module.
"""
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts' / 'deployment-v05'
FLEET = [[0, 1, 2, 3], [6, 7, 8], [20, 21, 22], [25, 26],
         [40, 41], [44, 45], [49], [63], [67], [89]]
checks, errors = [], []


def check(condition, message):
    assert condition, message
    checks.append(message)
    print('PASS', message, flush=True)


def create_page(context, mobile=False):
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    size = 240 if mobile else 420
    page.set_content('''<!doctype html><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <style>body{margin:0;background:#091821;color:#bfd0cb;font-family:Arial,sans-serif}
      main{display:flex;align-items:flex-start;gap:40px;padding:35px 48px}
      #board{position:relative;width:SIZEpx;height:SIZEpx;display:grid;grid-template-columns:repeat(10,1fr);grid-template-rows:repeat(10,1fr);border:1px solid #6c8c91;background:#173744}
      .grid-cell{border:0;border-bottom:1px solid #90b8ba28;border-right:1px solid #90b8ba28;padding:0;background:none;min-width:0;min-height:0}
      #placement-status{margin:12px 0 0;width:SIZEpx}
      #rotate{padding:12px 20px;background:#334740;color:#e4d6a5;border:1px solid #aa9667;margin:12px 0;cursor:pointer}
      #name{display:block;width:130px;margin:12px 0;background:#102b38;color:white;border:1px solid #526c75;padding:10px}
      h1{font-size:20px;letter-spacing:2px;font-weight:400}p{max-width:250px;font-size:13px;line-height:1.6}
      @media(max-height:500px){main{padding:16px 28px;gap:32px}h1{font-size:15px}p{font-size:11px}}
      </style><main><section><div id="board" data-testid="deployment-board"></div><p id="placement-status"></p></section>
      <aside><h1>ПОДГОТОВКА ФЛОТА</h1><p>Зажмите корабль и перетащите. R - плавный поворот. Обводка показывает точное место установки.</p><button id="rotate">ПОВОРОТ / R</button><input id="name" aria-label="Позывной" placeholder="Позывной"></aside></main>'''.replace('SIZE', str(size)))
    page.add_style_tag(path=str(ROOT / 'web/deployment.css'))
    page.add_script_tag(path=str(ROOT / 'web/models3d.js'))
    page.add_script_tag(path=str(ROOT / 'web/deployment.js'))
    page.evaluate('''ships => {
      const board=document.querySelector('#board');
      board.innerHTML=Array.from({length:100},(_,i)=>'<button class="grid-cell" data-cell="'+i+'"></button>').join('')+'<canvas id="ships"></canvas>';
      window.events=[];
      window.editor=new FleetDeployment({board,canvas:document.querySelector('#ships'),ships,
        statusElement:document.querySelector('#placement-status'),
        onBegin:()=>events.push({type:'begin'}),onSelect:index=>events.push({type:'select',index}),
        onChange:(ships,meta)=>events.push({type:'change',ships,meta}),
        onStatus:status=>events.push({type:'status',status})});
      document.querySelector('#rotate').onclick=()=>editor.rotate();
    }''', FLEET)
    page.wait_for_function('editor.snapshot.renderedFrames>0')
    return page


def snapshot(page):
    return page.evaluate('editor.snapshot')


def point(page, cell, offset=(0, 0)):
    return page.evaluate('''v => {
      const b=document.querySelector('#board'),r=b.getBoundingClientRect();
      return {x:r.x+b.clientLeft+(v.cell%10+.5)*b.clientWidth/10+v.dx,
              y:r.y+b.clientTop+(Math.floor(v.cell/10)+.5)*b.clientHeight/10+v.dy};
    }''', {'cell': cell, 'dx': offset[0], 'dy': offset[1]})


def press(page, cell, offset=(0, 0)):
    p = point(page, cell, offset)
    page.mouse.move(p['x'], p['y'])
    page.mouse.down()
    return p


def move(page, cell, offset=(0, 0)):
    p = point(page, cell, offset)
    page.mouse.move(p['x'], p['y'], steps=7)
    return p


def reset(page):
    page.mouse.up()
    page.evaluate('ships=>{editor.setEnabled(true);editor.setShips(ships);events.length=0;}', FLEET)
    page.wait_for_timeout(60)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**browser_options())
        desktop = browser.new_context(viewport={'width': 1200, 'height': 800}, device_scale_factor=1)
        page = create_page(desktop)
        page.screenshot(path=str(OUT / '01-editor.png'))
        check(snapshot(page)['ships'] == FLEET, 'Initial 10-ship layout is copied without modification')
        before_frames = snapshot(page)['renderedFrames']
        page.wait_for_timeout(120)
        check(snapshot(page)['renderedFrames'] == before_frames, 'Idle editor has no permanent animation loop')

        press(page, 2, (6, -4))
        check(snapshot(page)['dragging'] and snapshot(page)['selectedIndex'] == 0, 'Pressing an existing hull starts a direct drag without prior selection mode')
        check(page.evaluate('events.filter(e=>e.type==="begin").length') == 1, 'Direct drag emits one edit-begin callback')
        move(page, 92, (6, -4))
        drag = snapshot(page)
        check(drag['preview']['valid'] and drag['preview']['cells'] == [90, 91, 92, 93], 'Dragging a middle deck preserves the grabbed-cell offset and exact footprint')
        check(drag['ships'][0] == FLEET[0], 'Dragging previews a position without changing the saved layout')
        page.screenshot(path=str(OUT / '02-valid-drag.png'))
        page.mouse.up()
        page.wait_for_timeout(160)
        check(snapshot(page)['ships'][0] == [90, 91, 92, 93], 'A valid release commits the snapped destination')
        check(page.evaluate('events.filter(e=>e.type==="change").length') == 1, 'A complete drag emits exactly one committed change')

        press(page, 92)
        rect = page.locator('#board').bounding_box()
        page.mouse.move(rect['x'] + rect['width'] + 35, point(page, 92)['y'], steps=5)
        invalid = snapshot(page)
        check(not invalid['preview']['valid'] and invalid['preview']['code'] == 'outside', 'Outside-board placement is rejected before release')
        check('границы' in page.locator('#placement-status').inner_text(), 'Outside-board reason is visible beside the field')
        check(page.locator('#placement-status').get_attribute('data-state') == 'invalid', 'Invalid preview switches the feedback to its error color')
        page.mouse.up(); page.wait_for_timeout(240)
        check(snapshot(page)['ships'][0] == [90, 91, 92, 93] and not snapshot(page)['busy'], 'Invalid release restores the original position and clears the gesture lock')
        check(page.evaluate('events.filter(e=>e.type==="change").length') == 1, 'Rejected outside placement does not emit a saveable change')

        press(page, 45); move(page, 7)
        check(snapshot(page)['preview']['code'] == 'overlap' and 'занято' in page.locator('#placement-status').inner_text(), 'Overlapping another ship has a specific visible reason')
        page.screenshot(path=str(OUT / '03-invalid-overlap.png'))
        page.mouse.up(); page.wait_for_timeout(230)
        press(page, 44); move(page, 4)
        check(snapshot(page)['preview']['code'] == 'touching', 'Touching a neighboring hull is rejected separately from overlap')
        check('диагонали' in page.locator('#placement-status').inner_text(), 'The touching reason explains diagonal spacing')
        page.mouse.up(); page.wait_for_timeout(230)
        check(snapshot(page)['ships'][5] == FLEET[5], 'Both rejected placements preserve the selected hull')

        reset(page)
        press(page, 0); move(page, 60)
        page.keyboard.press('r')
        page.wait_for_timeout(45)
        rotating = snapshot(page)
        check(rotating['animation'] is not None and 0 < rotating['animation']['progress'] < 1, 'R starts a timed rotation with an intermediate animation frame')
        check(rotating['animation']['from'] < rotating['animation']['angle'] < rotating['animation']['to'], 'The 3D ship rotates continuously between its old and new angle')
        check(rotating['animation']['durationMs'] == 220, 'Normal rotation duration is 220 ms')
        check(rotating['preview']['valid'] and rotating['preview']['cells'] == [60, 70, 80, 90], 'Rotation updates the exact future cell footprint immediately')
        check(rotating['ships'][0] == FLEET[0], 'A rotating dragged ship remains uncommitted until release')
        page.screenshot(path=str(OUT / '04-rotation-in-progress.png'))
        page.wait_for_timeout(240); page.mouse.up(); page.wait_for_timeout(150)
        check(snapshot(page)['ships'][0] == [60, 70, 80, 90], 'Rotated release commits the visible vertical footprint')

        reset(page)
        page.evaluate('editor.select(4)')
        page.locator('#rotate').click()
        check(snapshot(page)['ships'][4] == [40, 50], 'The visible rotate button supports a selected ship without dragging')
        page.wait_for_timeout(250)
        check(not snapshot(page)['busy'], 'A valid selected rotation releases its animation lock')
        reset(page)
        page.evaluate('editor.select(0)'); page.keyboard.press('r')
        check(snapshot(page)['preview']['code'] == 'overlap', 'Invalid selected rotation shows its collision footprint')
        page.wait_for_timeout(470)
        check(snapshot(page)['ships'][0] == FLEET[0] and not snapshot(page)['busy'], 'Invalid selected rotation animates back without modifying the fleet')
        check(page.evaluate('events.filter(e=>e.type==="change").length') == 0, 'An invalid rotation is never offered to the server as a new layout')

        reset(page); press(page, 2); move(page, 92); page.keyboard.press('Escape'); page.mouse.up(); page.wait_for_timeout(220)
        check(snapshot(page)['ships'] == FLEET and not snapshot(page)['dragging'], 'Escape cancels an active drag and restores the original fleet')
        press(page, 2); move(page, 92)
        page.evaluate('document.querySelector("#board").dispatchEvent(new PointerEvent("pointercancel",{pointerId:editor.snapshot.pointerId,bubbles:true}))')
        page.mouse.up(); page.wait_for_timeout(220)
        check(snapshot(page)['ships'] == FLEET and not snapshot(page)['busy'], 'Pointer cancellation rolls back without committing')
        press(page, 2); move(page, 92); page.evaluate('window.dispatchEvent(new Event("blur"))'); page.mouse.up(); page.wait_for_timeout(220)
        check(snapshot(page)['ships'] == FLEET and not snapshot(page)['dragging'], 'Losing window focus safely cancels a held ship')
        page.locator('#name').fill('Капитан'); page.locator('#name').press('r')
        check(snapshot(page)['ships'] == FLEET, 'Typing R in a text field does not rotate a ship')
        page.locator('#name').blur()
        page.evaluate('editor.setEnabled(false)'); press(page, 2); move(page, 92); page.mouse.up(); page.keyboard.press('r')
        check(snapshot(page)['ships'] == FLEET and not snapshot(page)['busy'], 'Ready or disabled fleets cannot be dragged or rotated')
        check('готов' in page.locator('#placement-status').inner_text(), 'Disabled editing explains how to unlock the fleet')

        page.evaluate('editor.destroy()'); page.keyboard.press('r')
        check(page.evaluate('events.filter(e=>e.type==="change").length') == 0, 'Destroyed editor removes its keyboard listeners')
        desktop_snapshot = snapshot(page)
        browser.close()
        # This environment's Chromium uses --single-process; separate browser
        # instances avoid its unsupported second incognito context.
        browser = pw.chromium.launch(**browser_options())
        mobile = browser.new_context(viewport={'width': 812, 'height': 375}, is_mobile=True, has_touch=True, device_scale_factor=2)
        touch = create_page(mobile, True)
        client = mobile.new_cdp_session(touch)
        first, last = point(touch, 2), point(touch, 92)
        client.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': first['x'], 'y': first['y'], 'id': 1}]})
        for step in range(1, 9):
            client.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': first['x'] + (last['x'] - first['x']) * step / 8, 'y': first['y'] + (last['y'] - first['y']) * step / 8, 'id': 1}]})
        touch.wait_for_function('editor.snapshot.preview?.cells.join(",")==="90,91,92,93"')
        check(snapshot(touch)['dragging'] and snapshot(touch)['preview']['cells'] == [90, 91, 92, 93], 'Real touch movement uses the same correctly scaled cell geometry')
        client.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        touch.wait_for_timeout(180)
        check(snapshot(touch)['ships'][0] == [90, 91, 92, 93], 'Touch release commits a valid placement')
        p = point(touch, 40); touch.touchscreen.tap(p['x'], p['y']); touch.wait_for_timeout(140)
        touch.locator('#rotate').tap(); touch.wait_for_timeout(250)
        check(snapshot(touch)['ships'][4] == [40, 50], 'A touchscreen can rotate a selected ship using the visible button')
        touch.screenshot(path=str(OUT / '05-touch-landscape.png'))
        check(touch.evaluate('window.scrollY===0&&document.documentElement.scrollWidth<=innerWidth'), 'Touch dragging does not scroll or widen the landscape viewport')

        check(not errors, 'No JavaScript errors occurred in desktop or touch editing')
        report = {'version': '0.5.0', 'status': 'passed', 'checks': checks, 'count': len(checks),
                  'errors': errors, 'desktop': desktop_snapshot, 'touch': snapshot(touch),
                  'scope': 'Isolated real 3D renderer, DOM pointer events, keyboard input and CDP touch; final integrated server validation is separate.'}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    print('ALL', len(checks), 'CHECKS PASSED', flush=True)


if __name__ == '__main__':
    main()
