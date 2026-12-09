#!/usr/bin/env python3
"""Verify authored music and the real Chromium mixer, without game-state mocks.

Headless Chromium does not expose a real OS hide gesture: that policy is tested
with an explicit visibility notification and the actual AudioContext lifecycle.
Captured audio is measured, not claimed to have been subjectively listened to.
"""
from __future__ import annotations
import base64, functools, hashlib, http.server, json, subprocess, sys, threading
from pathlib import Path
import numpy as np
from scipy import signal
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from demo_support import browser_options
OUT=ROOT/'artifacts/audio-music-v060'; OUT.mkdir(parents=True,exist_ok=True)
MENU_SHA='77e63c6827469944548498e11c8809a2e1e620ac016f8272c96960c979cacbcd'
OCEAN_SHA='2466c54e0dec129e1bbd23320ee7fb605e79a53ff96f3419c9b3215af8bd88cf'
NAMES=['music','music_preparation','music_ffa','music_teams']
report={'version':'0.6.0','checks':[],'errors':[],
    'scope':'Actual local Ogg decoding and real WebAudio graph in Chromium; controlled headless visibility notification; no subjective listening claim.',
    'menu_original_sha256':MENU_SHA,'ocean_original_sha256':OCEAN_SHA,
    'listening_performed':False,'listening_limitation':'No audio-listening/input tool or monitored physical playback is available. The actual browser output is captured and measured.',
    'assets':{},'snapshots':[]}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def check(ok,name,detail=None):
    report['checks'].append({'name':name,'ok':bool(ok),**({'detail':detail}if detail is not None else {})})
    assert ok,name
def decoded(path):
    raw=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-i',str(path),'-f','f32le','-acodec','pcm_f32le','-ar','32000','-ac','2','pipe:1'])
    return np.frombuffer(raw,'<f4').reshape(-1,2)

HTML=b'''<!doctype html><meta charset="utf-8"><title>ABYSS music lifecycle</title>
<button id="start">Start</button><button id="tab">Settings tab</button>
<script src="/audio.js"></script><script>window.engine=new AbyssAudio();
document.querySelector('#start').onclick=()=>engine.unlock();
document.querySelector('#tab').onclick=()=>engine.play('click');</script>'''
class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path=='/music-test.html':
            self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(HTML)
        else:super().do_GET()
    def log_message(self,*_):pass

server=None
try:
    manifest=json.loads((ROOT/'web/audio/manifest.json').read_text())
    check(len(manifest['assets'])==17,'All seventeen original local assets remain in the manifest')
    before=json.loads((ROOT/'tests/fixtures/audio-original-sha256.json').read_text())
    check(len(before)==14 and all(sha(ROOT/'web/audio'/name)==digest for name,digest in before.items()),
        'All fourteen pre-existing music, ocean and SFX files remain byte-identical')
    check(sha(ROOT/'web/audio/music.ogg')==MENU_SHA,'Original menu music remains byte-identical')
    check(sha(ROOT/'web/audio/ocean.ogg')==OCEAN_SHA,'Ocean asset remains byte-identical')
    for name,item in manifest['assets'].items():
        check(sha(ROOT/'web/audio'/f'{name}.ogg')==item['sha256'],f'Manifest SHA matches {name}')
    envelopes={}
    for name in NAMES:
        path=ROOT/'web/audio'/f'{name}.ogg'; x=decoded(path)
        peak=float(np.max(np.abs(x))); rms=float(np.sqrt(np.mean(x*x)))
        delta=np.abs(np.diff(x,axis=0)); seam=float(np.max(np.abs(x[0]-x[-1])))
        typical=float(np.percentile(delta,99.9))
        freq,power=signal.welch(x.mean(axis=1),32000,nperseg=8192)
        bright=float(power[freq>=2500].sum()/max(power.sum(),1e-12))
        envelope=np.sqrt(np.mean(x[:len(x)//3200*3200].reshape(-1,3200,2)**2,axis=(1,2)))
        envelopes[name]=np.interp(np.linspace(0,1,128),np.linspace(0,1,len(envelope)),envelope)
        report['assets'][name]={'sha256':sha(path),'bytes':path.stat().st_size,'seconds':len(x)/32000,
            'peak_dbfs':float(20*np.log10(peak)),'rms_dbfs':float(20*np.log10(rms)),
            'clipped_samples':int(np.sum(np.abs(x)>=.999)),
            'loop_seam_jump':seam,'normal_sample_delta_p999':typical,'seam_ratio':seam/typical,
            'energy_above_2500_hz_percent':bright*100}
        check(np.isfinite(x).all() and len(x)>60*32000,f'{name} fully decodes as a complete stereo theme')
        check(peak<.5 and .07<rms<.105 and not np.any(np.abs(x)>=.999),f'{name} has measured headroom and no clipped samples')
        check(seam<=typical*1.25,f'{name} loop join stays within ordinary waveform variation')
        check(bright<.01,f'{name} keeps bright high-frequency energy below one percent')
    for a,b in [('music_preparation','music_ffa'),('music_ffa','music_teams'),('music_preparation','music_teams')]:
        corr=float(np.corrcoef(envelopes[a],envelopes[b])[0,1])
        check(abs(corr)<.9,f'{a}/{b} have different time-normalized dynamics, not a gain/tempo-only copy',{'envelope_correlation':corr})

    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(ROOT/'web')))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with sync_playwright() as p:
        browser=p.chromium.launch(**browser_options()); context=browser.new_context(); page=context.new_page()
        page.on('pageerror',lambda error:report['errors'].append(str(error)))
        page.add_init_script((ROOT/'scripts/capture_audio.js').read_text())
        page.goto(f'http://127.0.0.1:{server.server_port}/music-test.html')
        check(page.evaluate('engine.snapshot().state')=='locked','No background sound starts before a gesture')
        page.click('#start');page.wait_for_function('engine.snapshot().loaded.length===17',timeout=30000)
        page.wait_for_timeout(2700)
        def snap(label):
            state=page.evaluate('engine.snapshot()');report['snapshots'].append({'label':label,**state});return state
        def stable(name,label):
            s=snap(label)
            check(s['state']=='running' and len(s['musicSources'])==1 and s['musicSources'][0]['name']==name
                and abs(s['musicSources'][0]['gain']-1)<.01 and s['loops'].count('ocean')==1,label)
            return s
        initial=stable('music','Menu starts the existing music with exactly one ocean loop')
        ocean_serial=page.evaluate("engine.loops.get('ocean').serial")
        check(initial['settings']['ambience']==.05,'Ocean still defaults to five percent')
        page.evaluate("engine.setScene('preparation','free_for_all')")
        page.wait_for_timeout(1250);mid=snap('menu/preparation midpoint')
        check(len(mid['musicSources'])==2 and all(.2<s['gain']<.8 for s in mid['musicSources']),
            'Preparation crossfades through two genuinely active sources over 2.5 seconds')
        page.wait_for_timeout(1450);prep=stable('music_preparation','Preparation replaces the menu track after the fade')
        page.evaluate("for(let i=0;i<30;i++)engine.setScene('preparation','teams')")
        page.click('#tab');page.wait_for_timeout(150)
        repeated=snap('repeated scene and interface action')
        check(repeated['musicSources'][0]['serial']==prep['musicSources'][0]['serial']
            and repeated['musicTransitions']==prep['musicTransitions'], 'Repeated preparation, format changes outside battle and UI clicks do not restart music')
        for scene,fmt,name in [('battle','free_for_all','music_ffa'),('battle','teams','music_teams'),('results','teams','music')]:
            page.evaluate('([s,f])=>engine.setScene(s,f)',[scene,fmt]);page.wait_for_timeout(2700);stable(name,f'{scene}/{fmt} selects {name} and retires the old track')
        check(page.evaluate("engine.loops.get('ocean').serial")==ocean_serial,'Changing themes never duplicates or restarts the ocean')
        # A new command interrupts the fade rather than starting duplicate loops.
        for scene,fmt in [('preparation','teams'),('battle','free_for_all'),('battle','teams')]:
            page.evaluate('([s,f])=>engine.setScene(s,f)',[scene,fmt]);page.wait_for_timeout(200)
        quick=snap('rapid interrupted transition')
        check(len(quick['musicSources'])<=2,'Rapid scene changes retire obsolete melodies instead of accumulating them')
        page.wait_for_timeout(2700);stable('music_teams','Rapid transition settles on the most recent team theme')
        page.evaluate("engine.setVolume('music',.23);engine.setScene('preparation');engine.play('cannon')")
        page.wait_for_timeout(450);page.evaluate('engine.setMuted(true)');page.wait_for_timeout(450)
        muted=snap('muted mid-fade')
        check(muted['state']=='suspended' and len(muted['musicSources'])==1 and muted['voices']==0,
            'Mute during a fade suspends the real context and clears retired music and old shot tails')
        serial=page.evaluate('engine.loopSerial')
        page.evaluate("engine.setScene('battle','free_for_all');engine.setScene('results','teams')")
        check(page.evaluate('engine.loopSerial')==serial,'Changing the requested theme while muted starts no sources')
        page.evaluate('engine.setMuted(false)');page.wait_for_timeout(2800)
        resumed=stable('music','Unmute resumes the requested results/menu theme without source stacking')
        check(resumed['settings']['music']==.23 and page.evaluate('JSON.parse(localStorage.abyss_audio_v1).music')==.23,
            'One shared music slider persists across all themes and mute/resume')
        page.evaluate("engine.setScene('battle','teams')");page.wait_for_timeout(350)
        page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_timeout(450);hidden=snap('controlled hidden notification')
        check(hidden['state']=='suspended' and len(hidden['musicSources'])==1,'Hidden notification during crossfade suspends the actual context with one retained theme')
        page.evaluate("engine.setScene('preparation','free_for_all');Object.defineProperty(document,'hidden',{configurable:true,value:false});document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_timeout(2800);stable('music_preparation','Visible resume plays the newest theme with exactly one settled source')
        page.evaluate("engine.setVolume('master',1);engine.setVolume('music',1);engine.setVolume('ambience',0);engine.setScene('battle','teams')")
        page.wait_for_timeout(2800)
        check(not page.evaluate('engine.snapshot().errors') and not report['errors'],'Browser decoding, fades and lifecycle produce no audio or JavaScript errors')
        captures=page.evaluate('window.__finishActualAudioCapture()')
        check(len(captures)==1 and captures[0]['bytes']>10000,'The actual audible mixer output was captured from its existing graph')
        path=OUT/'actual-music-lifecycle.webm';path.write_bytes(base64.b64decode(captures[0]['base64']))
        audio=decoded(path);peak=float(np.max(np.abs(audio)));rms=float(np.sqrt(np.mean(audio*audio)))
        report['actual_mixer_capture']={'file':path.name,'sha256':sha(path),'seconds':len(audio)/32000,
            'peak_dbfs':float(20*np.log10(peak)),'rms_dbfs':float(20*np.log10(rms)),
            'clipped_samples':int(np.sum(np.abs(audio)>=.999))}
        check(.01<peak<.95 and not np.any(np.abs(audio)>=.999),'Real browser output is non-silent and unclipped, including music slider at maximum')
        page.evaluate('engine.destroy()');page.wait_for_function("engine.context.state==='closed'")
        check(page.evaluate('engine.loops.size===0 && engine.voices.size===0'),'Destroy closes the context and releases every loop/effect source')
        browser.close()
    report['source_sha256']={name:sha(ROOT/'web'/name) for name in
        ['audio.js','audio/README.txt','audio/manifest.json']+[f'audio/{name}.ogg' for name in NAMES]+['audio/ocean.ogg']}
    report['implementation_sha256']={name:sha(ROOT/name) for name in ['scripts/generate_audio.py','tests/audio_music_v060.py','tests/fixtures/audio-original-sha256.json']}
    report['count']=len(report['checks']);print(f"Music validation: {report['count']}/{report['count']} PASS",flush=True)
except Exception as error:
    report['failure']=str(error);raise
finally:
    if server:server.shutdown()
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
