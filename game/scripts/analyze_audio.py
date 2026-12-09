#!/usr/bin/env python3
"""Summarize headroom and loop joins in the authored game soundtrack.

Numeric checks identify clipping and abrupt loop joins. They do not measure
subjective taste or replace listening on headphones and speakers.
"""
import hashlib,json,pathlib,subprocess
import numpy as np
from scipy import signal
from scipy.io import wavfile
r=pathlib.Path(__file__).resolve().parents[1];out=r/'artifacts/audio-v041'
report={'audio_js_sha256':hashlib.sha256((r/'web/audio.js').read_bytes()).hexdigest(),'assets':{}}
for p in sorted((r/'web/audio').glob('*.ogg')):
 raw=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-i',str(p),'-f','f32le','-acodec','pcm_f32le','-ar','32000','-ac','2','pipe:1'])
 x=np.frombuffer(raw,dtype='<f4').reshape(-1,2)
 freqs,power=signal.welch(x.mean(axis=1),32000,nperseg=min(8192,len(x)))
 above=float(power[freqs>=2500].sum()/max(power.sum(),1e-12))
 delta=np.abs(np.diff(x,axis=0));seam=float(np.max(np.abs(x[0]-x[-1])))
 typical=float(np.percentile(delta,99.9))
 report['assets'][p.stem]={'peak_dbfs':round(float(20*np.log10(max(np.max(np.abs(x)),1e-9))),3),'energy_above_2500_hz_percent':round(100*above,4),'loop_join_delta':round(seam,8),'normal_delta_99_9_percentile':round(typical,8),'loop_join_within_normal_signal_change':bool(seam<=typical*1.25),'clipped_samples':int(np.sum(np.abs(x)>=.999))}
 if p.stem in ['music','ocean','air','torpedo']:assert seam<=typical*1.25,(p.name,seam,typical)
 assert report['assets'][p.stem]['clipped_samples']==0
rate,capture=wavfile.read(out/'actual-mixer-0.wav')
default=capture[:round(rate*34)]
peak=float(np.max(np.abs(default)))
rms=float(np.sqrt(np.mean(default*default)))
report['actual_default_mix_first_34_seconds']={'peak_dbfs':round(float(20*np.log10(peak)),3),'rms_dbfs':round(float(20*np.log10(rms)),3),'clipped_samples':int(np.sum(np.abs(default)>=.999))}
report['browser_test']=json.loads((out/'browser-audio-report.json').read_text())
report['total_asset_bytes']=sum(p.stat().st_size for p in (r/'web/audio').glob('*.ogg'))
(out/'audio-validation-summary.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
print(json.dumps({'audio_js_sha256':report['audio_js_sha256'],'default_mix':report['actual_default_mix_first_34_seconds'],'browser_checks':report['browser_test']['check_count'],'total_asset_bytes':report['total_asset_bytes'],'loops':{k:v for k,v in report['assets'].items() if k in ['music','ocean','air','torpedo']}},indent=2))
