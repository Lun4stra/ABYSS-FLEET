"""Compose and encode the four gameplay loops. The main menu has its own recording."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np


RATE = 32000
# Title, tempo, beats per bar, harmonic roots (MIDI), melodic degrees.
SCORES = {
    'preparation': ('Harbour watch', 84, 3, [50, 46, 53, 48, 50, 43, 46, 45], [7, 12, 3, 10, 7, 5, 3, 2]),
    'ffa': ('Night pursuit', 124, 4, [40, 40, 36, 38, 40, 43, 38, 35], [12, 7, 10, 5, 12, 15, 14, 7]),
    'teams': ('Signal fires', 108, 4, [43, 39, 46, 41, 43, 38, 39, 38], [7, 10, 12, 7, 15, 14, 10, 7]),
    'results': ('Homeward', 66, 3, [53, 48, 50, 46, 53, 55, 48, 53], [7, 4, 3, 7, 12, 3, 7, 4]),
}


def compose(scene):
    title, bpm, meter, roots, melody = SCORES[scene]
    beat = 60 / bpm
    bars = 24
    mix = np.zeros((round(bars * meter * beat * RATE), 2))
    rng = np.random.default_rng(77)

    def note(bar, offset, key, beats, level, pan, instrument):
        duration = beats * beat
        t = np.arange(round(duration * RATE)) / RATE
        angle = 2*np.pi*440*2**((key-69)/12)*t
        if instrument == 'drum':
            tone = np.sin(2*np.pi*(49*t+.95*(1-np.exp(-35*t))))*np.exp(-9*t)
            tone += .27*rng.normal(size=len(t))*np.exp(-55*t)
        elif instrument == 'brush':
            noise = rng.normal(size=len(t))
            tone = np.diff(noise, prepend=0)*np.exp(-22*t)*.38
        elif instrument == 'strings':
            vibrato = .12*np.sin(2*np.pi*4.3*t)
            tone = sum(np.sin(h*(angle+vibrato))/h**1.5 for h in range(1,7))
            tone *= np.minimum(1,t/.32)*np.minimum(1,(duration-t)/.4)
        elif instrument == 'horn':
            tone = (np.sin(angle)+.48*np.sin(2*angle)+.17*np.sin(3*angle))
            tone *= np.minimum(1,t/.11)*np.exp(-t*.85)
        else:
            decay = 2.4 if instrument=='piano' else 5.2
            tone = np.sin(angle)+.48*np.sin(2.002*angle)*np.exp(-1.6*t)+.21*np.sin(3.008*angle)*np.exp(-4*t)
            tone *= np.exp(-decay*t)*np.minimum(1,t/.008)
        tone *= level*np.minimum(1,(duration-t)/.06)*np.minimum(1,t/.003)
        pos = (round((bar*meter+offset)*beat*RATE)+np.arange(len(t)))%len(mix)
        mix[pos,0] += tone*np.sqrt(1-pan)
        mix[pos,1] += tone*np.sqrt(pan)

    for bar in range(bars):
        root = roots[bar%8]
        lead = root + melody[bar%8] + 12
        if scene == 'preparation':
            note(bar,0,root-12,1.8,.22,.46,'pluck')
            for n,interval in enumerate([0,7,12,7]):
                note(bar,.5+n*.5,root+interval,1.4,.15,.25+.13*n,'pluck')
            if bar%2==0:
                note(bar,1,lead,2.4,.12,.66,'horn')
        elif scene == 'results':
            third = 3 if root in (50,55) else 4
            for n,key in enumerate([root-12,root+third,root+7]):
                note(bar,n*.065,key,3.8,.14,.27+n*.2,'piano')
            note(bar,.45,lead,2.9,.26,.56,'piano')
            if bar%4==2:
                note(bar,2.55,lead+2,1.35,.17,.62,'piano')
            note(bar,0,root+7,3.3,.075,.22,'strings')
        else:
            team = scene=='teams'
            pulses = [0,.75,2,3.5] if team else [0,.5,1.5,2,2.5,3.5]
            for n,offset in enumerate(pulses):
                note(bar,offset,root-12+(7 if n%3==2 else 0),.57,.23,.46,'pluck')
            for offset in ([0,2.5] if team else [0,1.5,2,3.5]):
                note(bar,offset,0,.8,.36,.48,'drum')
            for offset in ([1,1.75,3,3.75] if team else [1,3]):
                note(bar,offset,0,.43,.13,.67,'brush')
            note(bar,0 if team else .5,lead,2 if team else .85,.15,.33,'horn' if team else 'strings')
            note(bar,2.5,lead-(5 if bar%2 else 2),1.1,.14,.64,'horn')
        if bar//8==1:
            note(bar,meter-.5,lead+7,1.2,.085,.73,'piano')
    mix += .15*np.roll(mix[:,::-1],round(RATE*.22),axis=0)
    mix *= .53/np.max(np.abs(mix))
    return mix,dict(title=title,bpm=bpm,meter=f'{meter}/4',bars=bars,seconds=round(len(mix)/RATE,4))


def main(encoder):
    folder = Path(__file__).resolve().parents[1]/'web/audio'
    manifest = json.loads((folder/'manifest.json').read_text('utf8'))
    for scene in SCORES:
        pcm,theme = compose(scene)
        name = 'music_'+scene
        target = folder/(name+'.ogg')
        subprocess.run([encoder,'-v','error','-y','-f','s16le','-ar',str(RATE),'-ac','2','-i','pipe:0',
                        '-c:a','libvorbis','-q:a','5',str(target)],input=(pcm*32767).astype('<i2').tobytes(),check=True)
        manifest['themes'][name]=theme
        manifest['assets'][name]=dict(duration=theme['seconds'],bytes=target.stat().st_size,
            sha256=hashlib.sha256(target.read_bytes()).hexdigest(),loop=True,
            peak_dbfs=round(float(20*np.log10(abs(pcm).max())),2),
            rms_dbfs=round(float(10*np.log10(np.mean(pcm**2))),2))
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n','utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--ffmpeg',default='ffmpeg')
    main(parser.parse_args().ffmpeg)
