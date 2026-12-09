#!/usr/bin/env python3
"""Real app layout checks for the short-landscape camera toolbar lane.

This explicitly serves working static assets and uses an ordinary Rust API.
It does not claim the current binary already embeds these static assets.
"""
import hashlib
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

OUT = ROOT / 'artifacts' / 'scene-toolbar-clearance-v060'
game.OUT, game.BASE, game.PREVIEW = OUT, 'http://127.0.0.1:8934', True
CHECKS, ERRORS, CASES = [], [], []


def check(condition, message):
    assert condition, message
    CHECKS.append(message)
    print('PASS', message, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with game.RunningServer('toolbar') as host, sync_playwright() as pw:
        browser = pw.chromium.launch(**game.browser_options())
        context = browser.new_context(viewport={'width': 1920, 'height': 1080})
        game.route_preview_assets(context)
        page = context.new_page()
        page.on('pageerror', lambda error: ERRORS.append(str(error)))
        page.goto(game.BASE, wait_until='domcontentloaded')
        page.wait_for_selector('#menu-settings')
        page.evaluate('base=>abyss.connect(base,"СЕВЕР")', game.BASE)
        page.evaluate('abyss.createRoom({name:"Проверка карты",mode:"advanced",bots:6})')
        page.wait_for_selector('#ready-button')
        page.locator('#ready-button').click()
        page.wait_for_function('abyss.state.players.every(p=>p.ready)')
        page.locator('#start-battle').click()
        page.wait_for_selector('#battle-canvas')

        for width, height in [(844, 390), (667, 375)]:
            name = str(width) + 'x' + str(height)
            page.set_viewport_size({'width': width, 'height': height})
            page.wait_for_timeout(160)
            page.locator('#camera-fit').click()
            canvas = page.locator('#battle-canvas').bounding_box()
            toolbar = page.locator('.camera-controls').bounding_box()
            check(abs(canvas['width'] - (width - 56)) < 1 and canvas['x'] + canvas['width'] <= toolbar['x'],
                  name + ': the real canvas ends before the separate camera toolbar lane')
            scene = page.evaluate('abyss.scene')
            check(all(b['screen']['x'] >= canvas['x'] and b['screen']['x'] + b['screen']['size'] <= canvas['x'] + canvas['width']
                      for b in scene['boards']),
                  name + ': overview keeps every fleet clear of the camera controls')
            check(all(b['screen']['y'] - 65 >= canvas['y'] and b['screen']['y'] + b['screen']['size'] + 28 <= canvas['y'] + canvas['height']
                      for b in scene['boards']),
                  name + ': enlarged overview headers and counters fit within the available height')
            page.locator('#camera-focus').click()
            scene = page.evaluate('abyss.scene')
            focus = next(b for b in scene['boards'] if b['id'] == scene['focusId'])
            zoom = max(1, scene['camera']['scale'])
            check(focus['screen']['y'] - 65 * zoom >= canvas['y'] and focus['screen']['y'] + focus['screen']['size'] + 28 * zoom <= canvas['y'] + canvas['height'],
                  name + ': focusing a fleet also keeps its larger labels inside the map')
            point = page.evaluate('id=>abyss.projectCell(id,44)', focus['id'])
            hit = page.evaluate('p=>abyss.hitTest(p.x,p.y)', point)
            check(hit['playerId'] == focus['id'] and hit['index'] == 44,
                  name + ': targeting still maps the resized focused board to its exact cell')
            page.locator('#camera-zoom-in').click()
            check(page.evaluate('abyss.scene.camera.scale') > scene['camera']['scale'],
                  name + ': the unobscured camera zoom button operates the map')
            page.locator('#camera-fit').click()
            page.screenshot(path=str(OUT / ('overview-' + name + '.png')))
            CASES.append({'viewport': {'width': width, 'height': height}, 'canvas': canvas, 'toolbar': toolbar})

        check(not ERRORS, 'Toolbar clearance, resize, focus and aiming produce no JavaScript errors')
        report = {'count': len(CHECKS), 'checks': CHECKS, 'errors': ERRORS, 'cases': CASES,
                  'source_preview': True, 'server_binary_sha256': host.binary_sha256,
                  'scene_sha256': hashlib.sha256((ROOT / 'web/scene.js').read_bytes()).hexdigest(),
                  'css_sha256': hashlib.sha256((ROOT / 'web/v05.css').read_bytes()).hexdigest()}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    print('TOOLBAR CLEARANCE PASS', len(CHECKS), flush=True)


if __name__ == '__main__':
    main()
