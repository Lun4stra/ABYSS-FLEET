"""Render the after-action theme with NumPy and ffmpeg (Vorbis stereo)."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import wave

import numpy as np

def render(encoder):
    sr, beat = 32000, 1.0
    seconds = 48
    mix = np.zeros((sr * seconds, 2))
    def voice(note, at, duration, level, pan, bell=False):
        t = np.arange(round(duration * sr)) / sr
        angle = 2 * np.pi * 440 * 2 ** ((note - 69) / 12) * t
        if bell:
            tone = np.sin(angle) + .28*np.sin(angle*2.003) + .10*np.sin(angle*3.98)
            envelope = (1-np.exp(-t*40))*np.exp(-t*.95)
        else:
            tone = np.sin(angle) + .25*np.sin(angle*1.003) + .12*np.sin(angle*2)
            envelope = np.minimum(t/1.1,1)*np.minimum((duration-t)/1.4,1)
        signal = level*tone*envelope*np.minimum((duration-t)/.11,1)
        pos = (round(at*sr)+np.arange(len(t))) % len(mix)
        mix[pos,0] += signal*np.sqrt(1-pan)
        mix[pos,1] += signal*np.sqrt(pan)
    # A slow compound-meter coda. The last suspended chord leads back to D minor.
    chords=[(38,53,57,64),(34,53,58,62),(41,53,57,60),(36,52,55,62),
            (38,53,57,62),(31,50,55,58),(34,53,57,62),(33,52,57,62)]
    melody=[69,67,65,64,65,62,64,69]
    for i,(bass,*chord) in enumerate(chords):
        at=i*6*beat
        voice(bass,at,6.8,.075,.49)
        for j,key in enumerate(chord):
            voice(key,at+.08*j,6.6,.044,.2+.3*j)
        voice(melody[i],at+1,4.4,.15,.37,True)
        voice(chord[1]+12,at+4.5,3.8,.068,.69,True)
    mix+=.14*np.roll(mix[:,::-1],round(sr*.36),axis=0)
    folder=Path(__file__).resolve().parents[1]/'web/audio'
    target=folder/'music_results.ogg'
    with tempfile.TemporaryDirectory() as temp:
        pcm=Path(temp)/'score.wav'
        with wave.open(str(pcm),'wb') as out:
            out.setparams((2,2,sr,0,'NONE',''))
            out.writeframes((mix*32767).astype('<i2').tobytes())
        subprocess.run([encoder,'-v','error','-y','-i',str(pcm),'-c:a','libvorbis','-q:a','5',str(target)],check=True)
    path=folder/'manifest.json'
    manifest=json.loads(path.read_text('utf8'))
    manifest['themes']['music_results']={'title':'After the watch','bpm':60,'meter':'6/4','bars':8,'seconds':seconds}
    manifest['assets']['music_results']={'duration':seconds,'bytes':target.stat().st_size,
        'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'loop':True,
        'peak_dbfs':round(float(20*np.log10(abs(mix).max())),2),
        'rms_dbfs':round(float(20*np.log10(np.sqrt(np.mean(mix**2)))),2)}
    path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n','utf8')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--ffmpeg',default='ffmpeg')
    render(parser.parse_args().ffmpeg)

