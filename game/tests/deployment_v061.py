#!/usr/bin/env python3
"""Pointer/touch regressions for selecting placed hulls without teleportation."""
import hashlib
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts/deployment-v061'
FLEET = [[0, 1, 2, 3], [6, 7, 8], [20, 21, 22], [25, 26],
         [40, 41], [44, 45], [49], [63], [67], [89]]
REPORT = {'version': '0.6.1', 'scope': 'Isolated production fleet editor with real mouse, keyboard and CDP touch gestures.',
          'checks': [], 'errors': []}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(ok, name):
    REPORT['checks'].append({'name': name, 'ok': bool(ok)})
    print(('PASS ' if ok else 'FAIL ') + name, flush=True)
    assert ok, name


def snapshot(page):
    return page.evaluate('editor.snapshot')


def point(page, cell, offset=(0, 0)):
    return page.evaluate('''v => {
      const b=document.querySelector('#board'),r=b.getBoundingClientRect();
      return {x:r.x+b.clientLeft+(v.cell%10+.5)*b.clientWidth/10+v.dx,
              y:r.y+b.clientTop+(Math.floor(v.cell/10)+.5)*b.clientHeight/10+v.dy};
    }''', {'cell': cell, 'dx': offset[0], 'dy': offset[1]})


def palette_point(page, index):
    r = page.locator('[data-ship-index="' + str(index) + '"]').bounding_box()
    return {'x': r['x'] + r['width'] / 2, 'y': r['y'] + r['height'] / 2}


def create_page(context, mobile=False):
    page = context.new_page()
    page.on('pageerror', lambda error: REPORT['errors'].append(str(error)))
    size = 240 if mobile else 420
    page.set_content('''<!doctype html><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <style>body{margin:0;background:#091821;color:#bfd0cb;font:14px Arial,sans-serif}
      main{display:flex;align-items:flex-start;gap:40px;padding:24px}
      #board{position:relative;width:SIZEpx;height:SIZEpx;display:grid;grid-template-columns:repeat(10,1fr);grid-template-rows:repeat(10,1fr);border:1px solid #6c8c91;background:#173744}
      .grid-cell{border:0;border-bottom:1px solid #90b8ba28;border-right:1px solid #90b8ba28;padding:0;background:none;min-width:0;min-height:0}
      #status{width:SIZEpx;min-height:56px}#palette{display:grid;width:280px;max-height:335px;overflow:auto;gap:3px}
      .fleet-piece{display:flex;align-items:center;justify-content:space-between;min-height:42px;padding:3px 10px;background:#15313c;color:#b8cbd1;border:1px solid transparent}
      .fleet-piece.selected{border-color:#8ad6ce}.fleet-model-preview{height:30px!important}
      #rotate{padding:9px 14px;background:#334740;color:#e4d6a5;border:1px solid #aa9667;margin:12px 0}
      </style><main><section><div id="board"></div><p id="status"></p><button id="rotate">ПОВОРОТ / R</button></section><section id="palette" class="fleet-selection"></section></main>'''.replace('SIZE', str(size)))
    page.add_style_tag(path=str(ROOT / 'web/deployment.css'))
    page.add_script_tag(path=str(ROOT / 'web/models3d.js'))
    page.add_script_tag(path=str(ROOT / 'web/deployment.js'))
    page.evaluate('''ships => {
      const board=document.querySelector('#board'),palette=document.querySelector('#palette');
      board.innerHTML=Array.from({length:100},(_,i)=>'<button class="grid-cell" data-cell="'+i+'"></button>').join('')+'<canvas id="ships"></canvas>';
      palette.innerHTML=FleetDeployment.lengths.map((length,index)=>'<button class="fleet-piece" data-ship-index="'+index+'"><span>'+String(index+1).padStart(2,'0')+'</span><canvas data-ship-model></canvas><small>'+length+' ПАЛ.</small></button>').join('');
      window.events=[];
      window.editor=new FleetDeployment({board,canvas:document.querySelector('#ships'),ships,paletteRoot:palette,
        statusElement:document.querySelector('#status'),onBegin:()=>events.push({type:'begin'}),
        onSelect:index=>events.push({type:'select',index}),onChange:(ships,meta)=>events.push({type:'change',ships,meta})});
      document.querySelector('#rotate').onclick=()=>editor.rotate();
    }''', FLEET)
    page.wait_for_function('editor.snapshot.renderedFrames>0')
    return page


def move(page, p):
    page.mouse.move(p['x'], p['y'], steps=7)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    REPORT['source_sha256_at_start'] = {name: sha(ROOT / 'web' / name) for name in ['deployment.js', 'deployment.css']}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**browser_options())
            context = browser.new_context(viewport={'width': 1180, 'height': 820}, device_scale_factor=1)
            page = create_page(context)
            p = palette_point(page, 3)
            move(page, p); page.mouse.down(); page.wait_for_timeout(40)
            state = snapshot(page)
            check(state['selectedIndex'] == 3 and not state['dragging'] and not state['busy'], 'Pressing a placed palette row selects its hull without entering a drag')
            check(state['ships'] == FLEET and page.locator('.fleet-drag-model').count() == 0, 'The selected placed hull stays on the board and no cursor-held duplicate appears')
            check(page.evaluate('events.filter(e=>e.type==="begin"||e.type==="change").length') == 0, 'Selecting a placed palette row creates no edit draft or saveable change')
            check('на поле' in page.locator('#status').inner_text(), 'Selection explains that the existing hull is moved from the field')
            page.screenshot(path=str(OUT / 'placed-palette-selection.png'))
            move(page, point(page, 90)); page.mouse.up(); page.wait_for_timeout(80)
            check(snapshot(page)['ships'] == FLEET and not snapshot(page)['dragging'], 'Dragging away from a placed palette row cannot teleport or relocate its hull')

            page.locator('[data-ship-index="4"]').focus(); page.keyboard.press('Enter')
            check(snapshot(page)['selectedIndex'] == 4 and snapshot(page)['ships'] == FLEET, 'Keyboard activation also selects an existing hull in place')
            page.keyboard.press('r'); page.wait_for_timeout(45)
            state = snapshot(page)
            check(state['ships'][4] == [40, 50] and state['animation'] and 0 < state['animation']['progress'] < 1, 'R after palette selection rotates the hull smoothly around its board anchor')
            page.wait_for_timeout(250)

            page.evaluate('ships=>{editor.setShips(ships);events.length=0;}', FLEET)
            start = point(page, 2, (14, -9)); move(page, start); page.mouse.down(); page.wait_for_timeout(40)
            state = snapshot(page)
            check(state['dragging'] and not state['fromPalette'] and state['preview']['cells'] == FLEET[0], 'Off-center board pickup retains the original grid footprint')
            check(abs(state['pivot']['x'] - 80) < .01 and abs(state['pivot']['y'] - 16) < .01, 'Board pickup preserves the grabbed deck center rather than snapping it to the pointer')
            ghost = page.locator('.fleet-drag-model').bounding_box(); deck = point(page, 2)
            check(abs(ghost['x'] + ghost['width']/2 - deck['x']) < 1 and abs(ghost['y'] + ghost['height']/2 - deck['y']) < 1, 'The visible held 3D model starts at the same board position on mouse down')
            page.screenshot(path=str(OUT / 'board-pickup-no-jump.png'))
            move(page, point(page, 92, (14, -9)))
            check(snapshot(page)['preview']['cells'] == [90, 91, 92, 93] and snapshot(page)['ships'] == FLEET, 'Moving an off-center grab preserves its deck/pixel offset and only previews the destination')
            page.mouse.up(); page.wait_for_timeout(160)
            check(snapshot(page)['ships'][0] == [90, 91, 92, 93] and page.evaluate('events.filter(e=>e.type==="change").length') == 1, 'A valid board drag commits the intended cells exactly once')

            start = point(page, 92, (-12, 8)); move(page, start); page.mouse.down()
            board = page.locator('#board').bounding_box(); move(page, {'x': board['x'] + board['width'] + 120, 'y': start['y']})
            check(snapshot(page)['preview']['code'] == 'outside' and not snapshot(page)['preview']['valid'], 'An out-of-bounds offset drag shows its rejection before release')
            page.mouse.up(); page.wait_for_timeout(250)
            check(snapshot(page)['ships'][0] == [90, 91, 92, 93] and page.locator('.fleet-drag-model').count() == 0, 'Rejected board movement returns to the original hull and releases its floating model')

            page.evaluate('editor.clear();events.length=0;')
            p = palette_point(page, 0); move(page, p); page.mouse.down(); page.wait_for_timeout(40)
            state = snapshot(page)
            check(state['dragging'] and state['fromPalette'] and not state['ships'] and page.locator('.fleet-drag-model').count() == 1, 'An unplaced ship still appears under the held pointer when picked from the palette')
            ghost = page.locator('.fleet-drag-model').bounding_box()
            check(abs(ghost['x'] + ghost['width']/2 - p['x']) < 1 and abs(ghost['y'] + ghost['height']/2 - p['y']) < 1, 'The unplaced model is anchored to the palette pointer rather than an invented board cell')
            move(page, point(page, 60)); page.keyboard.press('r'); page.wait_for_timeout(45)
            state = snapshot(page)
            check(state['animation'] and 0 < state['animation']['progress'] < 1 and state['preview']['cells'] == [60, 70, 80, 90], 'A new palette hull keeps its smooth R rotation and exact preview')
            page.wait_for_timeout(220); page.mouse.up(); page.wait_for_timeout(160)
            check(snapshot(page)['ships'] == [[60, 70, 80, 90]] and not snapshot(page)['slots'][1]['placed'], 'A new ship occupies its stable slot while other slots remain unplaced')
            page.screenshot(path=str(OUT / 'new-hull-placed.png'))
            p = palette_point(page, 1); move(page, p); page.mouse.down(); move(page, point(page, 70))
            check(snapshot(page)['preview']['code'] == 'overlap', 'A new hull cannot be placed over the existing selected hull')
            page.mouse.up(); page.wait_for_timeout(80)
            check(snapshot(page)['ships'] == [[60, 70, 80, 90]] and not snapshot(page)['slots'][1]['placed'], 'Rejected new placement keeps that ship in the reserve')
            page.evaluate('editor.setEnabled(false)'); p = palette_point(page, 0); move(page, p); page.mouse.down(); page.mouse.up()
            check(not snapshot(page)['dragging'] and snapshot(page)['ships'] == [[60, 70, 80, 90]], 'A ready/disabled fleet remains immutable through the palette')
            browser.close()

            browser = pw.chromium.launch(**browser_options())
            context = browser.new_context(viewport={'width': 844, 'height': 390}, is_mobile=True, has_touch=True, device_scale_factor=2)
            page = create_page(context, True)
            client = context.new_cdp_session(page)
            p = palette_point(page, 0)
            client.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': p['x'], 'y': p['y'], 'id': 1}]})
            page.wait_for_timeout(40)
            check(not snapshot(page)['dragging'] and snapshot(page)['ships'] == FLEET and page.locator('.fleet-drag-model').count() == 0, 'A touch hold on a placed palette row also keeps the ship on the board')
            client.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
            first, last = point(page, 2, (6, -4)), point(page, 92, (6, -4))
            client.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': first['x'], 'y': first['y'], 'id': 2}]})
            for step in range(1, 9):
                client.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': first['x'] + (last['x'] - first['x']) * step / 8, 'y': first['y'] + (last['y'] - first['y']) * step / 8, 'id': 2}]})
            page.wait_for_function('editor.snapshot.preview?.cells.join(",")==="90,91,92,93"', timeout=2000)
            REPORT['touch_drag'] = snapshot(page)
            check(snapshot(page)['preview']['cells'] == [90, 91, 92, 93], 'A real touch drag from the board preserves the grabbed deck and offset')
            client.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); page.wait_for_timeout(180)
            check(snapshot(page)['ships'][0] == [90, 91, 92, 93], 'Touch release commits the same exact cells as mouse dragging')
            page.screenshot(path=str(OUT / 'touch-landscape.png'))
            browser.close()
        check(not REPORT['errors'], 'All palette, board and touch gestures complete without JavaScript errors')
    finally:
        REPORT['source_sha256'] = {name: sha(ROOT / 'web' / name) for name in ['deployment.js', 'deployment.css']}
        REPORT['count'] = len(REPORT['checks'])
        (OUT / 'report.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2) + '\n')
    assert REPORT['source_sha256'] == REPORT['source_sha256_at_start'], 'Source changed during gesture run'
    print('ALL', len(REPORT['checks']), 'CHECKS PASSED', flush=True)


if __name__ == '__main__':
    main()
