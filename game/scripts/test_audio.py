#!/usr/bin/env python3
"""Exercise the real v0.4.1 WebAudio mixer and capture its audible output.

This isolated harness serves the same audio.js and Ogg files used by the game.
It does not replace or synthesize the player's audio graph. No game state is
involved; the final game recording separately verifies event synchronization.
"""
from __future__ import annotations
import base64
import functools
import http.server
import json
from pathlib import Path
import subprocess
import threading
import time
import numpy as np
from scipy.io import wavfile
from playwright.sync_api import sync_playwright
from demo_support import browser_options

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/audio-v041'
OUT.mkdir(exist_ok=True,parents=True)
ASSET_NAMES=sorted(json.loads((ROOT/'web/audio/manifest.json').read_text())['assets'])
HTML=b'''<!doctype html><meta charset="utf-8"><title>ABYSS Audio Verification</title>
<button id="start">Start audio</button><script src="/audio.js"></script>
<script>window.engine=new AbyssAudio();document.querySelector('#start').onclick=()=>engine.unlock();</script>'''

class Handler(http.server.SimpleHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/audio-test.html':
   self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(HTML)
  else:super().do_GET()
 def log_message(self,*_):pass

server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(ROOT/'web')))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_port}'
report={'checks':[],'javascript_errors':[],'harness':'Actual AbyssAudio graph and game assets in Chromium, isolated from game state.'}

def check(name,condition,detail=None):
 assert condition,name
 report['checks'].append({'name':name,'passed':True,**({'detail':detail} if detail is not None else {})})

with sync_playwright() as p:
 browser=p.chromium.launch(**browser_options())
 page=browser.new_page()
 page.on('pageerror',lambda error:report['javascript_errors'].append(str(error)))
 page.add_init_script((ROOT/'scripts/capture_audio.js').read_text())
 page.goto(base+'/audio-test.html')
 snap=page.evaluate('engine.snapshot()')
 check('Audio remains locked until interaction',snap['state']=='locked' and not snap['loaded'])
 check('Hover does not unlock or start background audio',page.evaluate('engine.play("ui_hover")===false && engine.play("ui_leave")===false && engine.snapshot().state==="locked"'))
 check('Fresh profile starts ocean at 5 percent',snap['settings']['ambience']==.05)
 check('Fresh profile stores settings schema 2',page.evaluate('JSON.parse(localStorage.abyss_audio_v1).schemaVersion')==2)
 legacy={'master':.63,'effects':.46,'ambience':.82,'music':.24,'muted':True}
 page.evaluate('saved=>{engine.destroy();localStorage.setItem("abyss_audio_v1",JSON.stringify(saved));window.engine=new AbyssAudio()}',legacy)
 migrated=page.evaluate('engine.getSettings()')
 check('Existing ocean setting migrates once to 5 percent',migrated['ambience']==.05)
 check('Migration preserves all other sound preferences',all(migrated[k]==legacy[k] for k in ['master','effects','music','muted']))
 page.evaluate('engine.destroy();window.engine=new AbyssAudio()')
 check('Reload retains migrated 5 percent',page.evaluate('engine.getSettings().ambience')==.05)
 page.evaluate('engine.setVolume("ambience",.17);engine.destroy();window.engine=new AbyssAudio()')
 check('Manual ocean adjustment survives reload without being reset',page.evaluate('engine.getSettings().ambience')==.17)
 page.evaluate('engine.destroy();localStorage.removeItem("abyss_audio_v1");localStorage.removeItem("abyss_muted");window.engine=new AbyssAudio()')
 page.click('#start')
 page.wait_for_function('n=>engine.snapshot().loaded.length===n',arg=len(ASSET_NAMES),timeout=30000)
 page.wait_for_timeout(500)
 snap=page.evaluate('engine.snapshot()')
 check('All 14 original files decode',sorted(snap['loaded'])==ASSET_NAMES,snap['loaded'])
 check('Music and ocean loop through the actual graph',set(snap['loops'])=={'ocean','music'})
 check('Audio context runs at requested sample rate',snap['state']=='running' and snap['sampleRate']==32000)
 check('No asset or graph errors',not snap['errors'])
 default=page.evaluate('engine.getSettings()')
 report['defaults']=default
 check('Four independent volume controls',all(c in default for c in ['master','effects','ambience','music']))
 page.evaluate("engine.setScene('battle')")
 check('Battle scene is reflected in mixer',page.evaluate('engine.snapshot().scene')=='battle')
 captures=[]
 # Audition: each effect at its intended level, with the original background.
 timeline=[(0,'click',{}),(.25,'turn',{}),(2,'cannon',{'pan':-.35}),(2.55,'miss',{'pan':.35}),
           (5,'cannon',{'pan':-.2}),(5.5,'hit',{'pan':.3}),
           (8,'air',{'pan':-.8,'toPan':.8,'duration':6.2}),(10.2,'bomb_release',{}),
           (16,'torpedo',{'pan':-.7,'toPan':.7,'duration':2,'eventId':'audition-torpedo'}),
           (20,'radar',{}),(23,'aa',{'pan':-.2}),(26,'nuke',{'pan':.2}),(34,'win',{})]
 for cell in range(9):
  timeline.append((10.7+(cell//3)*.10,'impact',{'hit':cell%3==0,'pan':-.25+cell*.06,'eventId':'audition-bomber','cellIndex':cell,'totalCells':9,'weapon':'bomber'}))
 for cell in range(10):
  timeline.append((16.38+cell*.15,'impact',{'hit':cell in [2,3,7],'pan':-.6+cell*.13,'eventId':'audition-torpedo','cellIndex':cell,'totalCells':10,'weapon':'torpedo'}))
 for cell in range(25):
  timeline.append((26+(abs(cell//5-2)+abs(cell%5-2))*.09,'impact',{'hit':cell%4==0,'pan':-.2+(cell%5)*.1,'eventId':'audition-nuke','cellIndex':cell,'totalCells':25,'weapon':'nuke'}))
 timeline.sort(key=lambda event:event[0])
 began=time.monotonic()
 for at,kind,options in timeline:
  remaining=began+at-time.monotonic()
  if remaining>0:page.wait_for_timeout(remaining*1000)
  accepted=page.evaluate('([kind,options])=>kind==="impact"?engine.playImpact(options.hit,options):engine.play(kind,options)',[kind,options])
  check('Audition plays '+kind+' at '+str(at),accepted)
  if kind=='torpedo':
   check('Torpedo uses a distinct looped travel voice',page.evaluate('[...engine.voices].some(v=>v.name==="torpedo"&&v.source.loop)'))
 page.wait_for_timeout(6500)
 report['default_mix_end']=page.evaluate('engine.snapshot()')
 check('Ocean loop source has no hidden attenuation',abs(report['default_mix_end']['oceanSourceGain']-1)<1e-6)
 check('Battle ocean bus applies the visible 5 percent setting',page.evaluate('Math.abs(engine.buses.ambience.gain.value-.05)<1e-6'))
 check('All 44 cell contacts have independent audio voices',report['default_mix_end']['impactCounts']['total']==44,report['default_mix_end']['impactCounts'])
 rows=report['default_mix_end']['recentEffects']
 for event,count in [('audition-bomber',9),('audition-torpedo',10),('audition-nuke',25)]:
  matches=[r for r in rows if r['kind']=='impact' and r['eventId']==event]
  check(event+' retains every distinct affected cell',len(matches)==count and len({r['cellIndex'] for r in matches})==count)
 check('Repeated event and cell does not play twice',page.evaluate('engine.playImpact(true,{eventId:"audition-nuke",cellIndex:0,totalCells:25,weapon:"nuke"})') is False)
 check('A new room can reuse the same event and cell IDs',page.evaluate('engine.playImpact(true,{roomId:"next-match",eventId:"audition-nuke",cellIndex:0,totalCells:25,weapon:"nuke"})') is True)
 page.evaluate('window.bedReferences=[...engine.loops.values()].map(loop=>loop.source)')
 check('Soft hover cue plays',page.evaluate('engine.play("ui_hover")') is True)
 check('Duplicate hover is rate limited',page.evaluate('engine.play("ui_hover")') is False)
 check('Click is heard immediately after a hover',page.evaluate('engine.play("click")') is True)
 check('Delegated and inline click overlap is deduplicated',page.evaluate('engine.play("click")') is False)
 check('Pointer leave directly after click is suppressed',page.evaluate('engine.play("ui_leave")') is False)
 page.wait_for_timeout(170)
 check('Quiet leave cue plays after suppression interval',page.evaluate('engine.play("ui_leave")') is True)
 check('Pointer cues keep the existing background sources',page.evaluate('[...engine.loops.values()].every((loop,index)=>loop.source===bedReferences[index])'))
 # Ensure mute fades then suspends, and events do not accumulate behind mute.
 page.evaluate('engine.setMuted(true)');page.wait_for_timeout(430)
 check('Mute suspends the actual AudioContext',page.evaluate('engine.snapshot().state')=='suspended')
 check('Muted events are ignored',page.evaluate("engine.play('nuke')") is False)
 check('Mute preference is saved',page.evaluate("JSON.parse(localStorage.abyss_audio_v1).muted") is True)
 page.evaluate('engine.setMuted(false)');page.wait_for_timeout(450)
 check('Unmute resumes audio without duplicate background loops',page.evaluate("engine.snapshot().state==='running' && engine.snapshot().loops.length===2"))
 page.evaluate("engine.setVolume('music',.19);engine.setVolume('ambience',.31);engine.setVolume('effects',.58);engine.setVolume('master',.72)")
 prefs=page.evaluate('engine.getSettings()')
 saved=page.evaluate('JSON.parse(localStorage.abyss_audio_v1)')
 check('Each volume setting is saved',all(saved[k]==v for k,v in prefs.items()) and saved['schemaVersion']==2)
 page.evaluate("window.persisted=new AbyssAudio();window.persistedSettings=persisted.getSettings();persisted.destroy()")
 check('Preferences survive a new module instance',prefs==page.evaluate('persistedSettings'))
 page.evaluate("engine.setVolume('effects',2);engine.setVolume('music',-1)")
 check('Volume values are bounded',page.evaluate("engine.getSettings().effects===1 && engine.getSettings().music===0"))
 # The browser state is not faked: only its read-only visibility notification is
 # supplied, to verify the module's background policy separately from Android OS.
 page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))")
 page.wait_for_timeout(450)
 check('Visibility policy suspends music and ambience',page.evaluate('engine.snapshot().state')=='suspended')
 page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:false});document.dispatchEvent(new Event('visibilitychange'))")
 page.wait_for_timeout(450)
 check('Returning to a visible scene resumes existing loops',page.evaluate("engine.snapshot().state==='running' && engine.snapshot().loops.length===2"))
 report['stress_start_seconds']=round(time.monotonic()-began,3)
 for c in ['master','effects','ambience','music']:page.evaluate('c=>engine.setVolume(c,1)',c)
 # Deliberately overlap attacks at every slider's maximum to exercise headroom.
 for burst in range(5):
  page.evaluate("burst=>{['cannon','hit','miss','nuke','aa','air','radar','torpedo'].forEach(x=>engine.play(x,{duration:4.5}));for(let cell=0;cell<25;cell++)engine.playImpact(cell%2===0,{eventId:'stress-'+burst,cellIndex:cell,totalCells:25,weapon:'nuke',pan:(cell%5-2)*.25})}",burst)
  page.wait_for_timeout(230)
 check('Voice count remains bounded',page.evaluate('engine.snapshot().voices<=engine.snapshot().maxVoices'))
 page.wait_for_timeout(7500)
 report['final_snapshot']=page.evaluate('engine.snapshot()')
 check('Stress mix has no audio module errors',not report['final_snapshot']['errors'])
 check('No JavaScript errors',not report['javascript_errors'])
 capture=page.evaluate('window.__finishActualAudioCapture()')
 for index,item in enumerate(capture):
  data=base64.b64decode(item.pop('base64'))
  dest=OUT/f'actual-mixer-{index}.webm';dest.write_bytes(data);item['file']=dest.name
  captures.append(item)
 report['captures']=captures
 page.evaluate('engine.destroy()')
 check('Destroy closes the context',page.evaluate("engine.context.state==='closed'"))
 browser.close()
server.shutdown()
for item in report['captures']:
 source=OUT/item['file'];dest=source.with_suffix('.wav')
 subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(source),'-c:a','pcm_f32le',str(dest)],check=True)
 rate,x=wavfile.read(dest)
 if x.ndim==1:x=x[:,None]
 peak=float(np.max(np.abs(x)));rms=float(np.sqrt(np.mean(x*x)))
 item['decoded_seconds']=round(len(x)/rate,3)
 item['peak_dbfs']=round(20*np.log10(max(peak,1e-12)),3)
 item['rms_dbfs']=round(20*np.log10(max(rms,1e-12)),3)
 item['clipped_samples']=int(np.sum(np.abs(x)>=.999))
 check('Captured mixer contains sound',peak>.01)
 check('Actual output remains below full scale at all sliders maximum',peak<.94 and item['clipped_samples']==0,{'peak':peak,'clipped_samples':item['clipped_samples']})
 # Export the pleasant default-level portion as a short practical audition.
 subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(source),'-af','asetpts=N/SR/TB','-t','40.5','-c:a','libmp3lame','-q:a','2',str(OUT/'ABYSS-FLEET-Audio-v041-Audition.mp3')],check=True)
report['check_count']=len(report['checks'])
(OUT/'browser-audio-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'checks':report['check_count'],'errors':report['javascript_errors'],'captures':report['captures']},indent=2))
