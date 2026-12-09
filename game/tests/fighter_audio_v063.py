#!/usr/bin/env python3
"""Focused fighter-burst regression in real Chromium Web Audio."""
from __future__ import annotations

import functools
import hashlib
import http.server
import json
import re
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_support import browser_options

OUT = ROOT / 'artifacts/fighter-audio-v063'
OUT.mkdir(parents=True, exist_ok=True)
FILES = ['audio.js', 'app.js']


def hashes():
    return {name: hashlib.sha256((ROOT / 'web' / name).read_bytes()).hexdigest() for name in FILES}


report = {
    'version': '0.6.3', 'checks': [], 'errors': [], 'source_sha256': hashes(),
    'scope': 'Only fighter-burst identity, strength, envelope and ordinary cannon cooldown. '
             'Real Chromium AudioContext and cannon asset; production onBurst callback extracted unchanged. '
             'Twelve rounds are dispatched in one event-loop task, a denser case than the 118 ms flight burst.',
    'subjective_listening': False,
}


def check(ok, name, detail=None):
    report['checks'].append({'name': name, 'ok': bool(ok), **({'detail': detail} if detail is not None else {})})
    print(('PASS ' if ok else 'FAIL ') + name, flush=True)
    assert ok, name


HTML = b'''<!doctype html><meta charset="utf-8"><title>Fighter audio 0.6.3</title>
<button id="start">Start</button><script src="/audio.js"></script>
<script>window.engine=new AbyssAudio();
document.querySelector('#start').onclick=()=>engine.unlock();</script>'''


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/fighter-audio.html':
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(HTML)
        else:
            super().do_GET()

    def log_message(self, *_):
        pass


server = None
try:
    callback = re.search(r"onBurst:(\(key,options=\{\}\)=>sound\('cannon',\{[^}]+\}\))",
                         (ROOT / 'web/app.js').read_text()).group(1)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(ROOT / 'web')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(**browser_options())
        page = browser.new_page()
        page.on('pageerror', lambda error: report['errors'].append(str(error)))
        page.goto(f'http://127.0.0.1:{server.server_port}/fighter-audio.html')
        page.click('#start')
        page.evaluate('() => engine.ready')
        check(page.evaluate("engine.context.state==='running' && engine.buffers.has('cannon')"),
              'Real AudioContext is running with the production cannon asset')
        result = page.evaluate('''(callback) => {
            const originalGain=engine._gain.bind(engine);
            engine._gain=(...args)=>{
                const node=originalGain(...args);node.trace=[];
                for(const method of ['setValueAtTime','linearRampToValueAtTime']){
                    const original=node.gain[method].bind(node.gain);
                    node.gain[method]=(value,time)=>{node.trace.push({method,value,time});return original(value,time);};
                }
                return node;
            };
            const originalSource=engine.context.createBufferSource.bind(engine.context);
            engine.context.createBufferSource=()=>{
                const node=originalSource();node.stops=[];
                const stop=node.stop.bind(node);node.stop=time=>{node.stops.push(time);return stop(time);};
                return node;
            };
            const burst=new Function('sound','state','session','return ('+callback+')')(
                (type,options)=>engine.play(type,options),{id:'fighter-test-room'},null);
            const describe=()=>{
                const voice=[...engine.voices].at(-1);
                return {started:voice.started,trace:voice.gain.trace,stops:voice.source.stops,
                    effect:engine.recentEffects.at(-1)};
            };
            const cells=Array.from({length:6},(_,col)=>[20+col,30+col]).flat();
            const start=performance.now(),accepted=[],rounds=[];
            for(const cellIndex of cells){
                accepted.push(burst('fighter',{eventId:701,cellIndex,totalCells:12,strength:.22}));
                rounds.push(describe());
            }
            const elapsed=performance.now()-start;
            const beforeDuplicate=engine.recentEffects.length;
            const duplicate=burst('fighter',{eventId:701,cellIndex:cells[0],totalCells:12});
            const duplicateCount=engine.recentEffects.length-beforeDuplicate;
            const defaultAccepted=engine.play('cannon',{weapon:'fighter',roomId:'fighter-test-room',eventId:702,cellIndex:40});
            const defaultRound=describe();
            const cappedAccepted=engine.play('cannon',{weapon:'fighter',roomId:'fighter-test-room',eventId:702,cellIndex:41,strength:1.4});
            const cappedRound=describe();
            const ordinaryFirst=engine.play('cannon');
            const ordinary=describe();
            const ordinarySecond=engine.play('cannon');
            const invalidCell=engine.play('cannon',{weapon:'fighter',roomId:'fighter-test-room',eventId:703,cellIndex:100});
            const otherRoom=engine.play('cannon',{weapon:'fighter',roomId:'another-room',eventId:701,cellIndex:cells[0]});
            return {accepted,rounds,elapsed,duplicate,duplicateCount,defaultAccepted,defaultRound,
                cappedAccepted,cappedRound,ordinaryFirst,ordinarySecond,ordinary,invalidCell,otherRoom};
        }''', callback)
        report['burst'] = result
        check(len(result['accepted']) == 12 and all(result['accepted']) and result['elapsed'] < 118,
              'All twelve distinct burst rounds are accepted within 118 ms', {'elapsed_ms': result['elapsed']})
        check(all(r['effect']['weapon'] == 'fighter' and r['effect']['roomId'] == 'fighter-test-room'
                  for r in result['rounds']), 'Production onBurst preserves fighter and room identity')
        check(result['duplicate'] is False and result['duplicateCount'] == 0 and result['otherRoom'] is True,
              'Repeated event/cell is rejected while a different room remains independent')
        check(result['ordinaryFirst'] is True and result['ordinarySecond'] is False and result['invalidCell'] is False,
              'Ordinary cannon retains its cooldown and invalid fighter cells cannot bypass it')
        page.wait_for_timeout(140)
        check(page.evaluate("engine.play('cannon')"), 'Ordinary cannon becomes available after its 130 ms cooldown')
        rounds = result['rounds'] + [result['defaultRound'], result['cappedRound']]
        check(all(0 < r['effect']['duration'] <= .16 for r in rounds)
              and result['ordinary']['effect']['duration'] > 1,
              'Only fighter rounds use envelopes at most 160 ms')
        check(all(r['trace'][0]['value'] == 0 and r['trace'][1]['method'] == 'linearRampToValueAtTime'
                  and r['trace'][-1]['method'] == 'linearRampToValueAtTime' and r['trace'][-1]['value'] == 0
                  and r['trace'][-1]['time'] - r['started'] <= .160001
                  and r['stops'][0] > r['trace'][-1]['time'] for r in rounds),
              'Every shortened envelope ramps from zero and reaches zero before source stop')
        peak = lambda r: max(e['value'] for e in r['trace'])
        check(all(abs(peak(r) - .77 * .075) < 1e-8 for r in result['rounds'])
              and result['defaultAccepted'] and abs(peak(result['defaultRound']) - .77 * .075) < 1e-8
              and result['cappedAccepted'] and abs(peak(result['cappedRound']) - .77 * .1) < 1e-8,
              'Fighter strength defaults to 0.075 and is capped at 0.1')
        snapshot = page.evaluate('engine.snapshot()')
        report['errors'].extend(snapshot['errors'])
        check(not report['errors'], 'No JavaScript or audio errors')
        page.evaluate('engine.destroy()')
        browser.close()
finally:
    if server:
        server.shutdown()
        server.server_close()
    report['source_sha256_at_end'] = hashes()
    report['source_unchanged'] = report['source_sha256_at_end'] == report['source_sha256']
    (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
