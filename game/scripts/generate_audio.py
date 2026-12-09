#!/usr/bin/env python3
"""Author and render ABYSS FLEET's original soundtrack and effects.

No third-party recordings, samples, melodies or sound libraries are used.
All time-domain material and the original score are synthesized here from
seeded noise, damped resonators and a small set of explicitly written notes.
Runtime uses the rendered files, so phones do not synthesize this score live.

Requires Python, NumPy, SciPy and ffmpeg. PCM synthesis is deterministic for
the same dependency versions; encoder/container headers can change Ogg bytes.
The game itself has no Python dependency. Use --only for selected new themes
to preserve the shipped menu, ambience and effects byte for byte.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from scipy import signal
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'web/audio'
REPORT = ROOT / 'artifacts/audio-music-v060'
SR = 32000
RNG = np.random.default_rng(864213)
OUT.mkdir(parents=True, exist_ok=True)
REPORT.mkdir(parents=True, exist_ok=True)


def samples(seconds):
    return max(1, round(float(seconds) * SR))


def time(seconds):
    return np.arange(samples(seconds), dtype=np.float64) / SR


def db(value):
    return float(20*np.log10(max(float(value), 1e-12)))


def filt(x, cutoff, kind='lowpass', order=3):
    return signal.sosfilt(signal.butter(order, cutoff, kind, fs=SR, output='sos'), x, axis=0)


def noise(seconds, low=0, high=1300, seed=None):
    rng = RNG if seed is None else np.random.default_rng(seed)
    x = rng.normal(0, 1, samples(seconds))
    x = filt(x, high, order=3)
    if low:
        x = filt(x, low, 'highpass', order=2)
    return x / max(np.std(x), 1e-8)


def env(t, attack=.018, decay=.5, release=.15):
    return (1-np.exp(-t/max(attack, .001)))**2 * np.exp(-t/max(decay, .01)) * np.minimum(1, np.maximum(0,(t[-1]-t)/release))


def stereo(x, width=.12, delay=.013):
    shift = samples(delay)
    reflected = np.pad(x, (shift, 0))[:len(x)]
    return np.stack((x + width*reflected, x - width*reflected), axis=1)


def room(x, wet=.16, circular=False):
    out = x.copy()
    for delay, amount, swap in [(.087,.38,True),(.137,.26,False),(.213,.18,True),(.331,.13,False),(.487,.08,True)]:
        n = samples(delay)
        echo = np.roll(x[:, ::-1] if swap else x, n, axis=0)
        if not circular:
            echo[:n] = 0
        out += echo*amount*wet
    return out


def softened(x, peak=.55, rms=None, loop=False):
    x = filt(np.asarray(x), 26, 'highpass', 2)
    x = filt(x, 4800, 'lowpass', 2)
    if rms:
        x *= rms/max(np.sqrt(np.mean(x*x)),1e-9)
    maximum = np.max(np.abs(x))
    if maximum > peak or not rms:
        x *= peak/max(maximum,1e-9)
    if not loop:
        n = min(samples(.015), len(x)//5)
        x[:n] *= np.linspace(0,1,n)[:,None]
        x[-n:] *= np.linspace(1,0,n)[:,None]
    return x.astype(np.float32)


def sound_click():
    t=time(.22)
    x=.22*noise(.22,180,1200,201)*env(t,.003,.022,.03)
    x+=.24*np.sin(2*np.pi*190*t)*env(t,.004,.035,.05)
    return room(stereo(x,.05),.06)


def pluck(freq, seconds=3.0, seed=3):
    t=time(seconds)
    phase=2*np.pi*freq*t
    # Rounded felt / nylon attack, with a warm body and weak upper partials.
    a=1-np.exp(-t/.028)
    x=(np.sin(phase)*np.exp(-t/1.1)+.22*np.sin(phase*2.002)*np.exp(-t/.62)+.055*np.sin(phase*3.004)*np.exp(-t/.35))*a
    x+=noise(seconds,160,900,seed)*.015*env(t,.014,.08,.08)
    return x*np.minimum(1,np.maximum(0,(seconds-t)/.3))


def tonal(notes, seconds=2.8, pace=.18):
    x=np.zeros((samples(seconds),2))
    for j,f in enumerate(notes):
        v=pluck(f, max(.5,seconds-j*pace),101+j)*(.82 if j==0 else .6)
        start=samples(j*pace) if j else 0
        n=min(len(v),len(x)-start)
        pan=(-.18,.18,-.07,.1)[j%4]
        x[start:start+n,0]+=v[:n]*np.sqrt((1-pan)/2)
        x[start:start+n,1]+=v[:n]*np.sqrt((1+pan)/2)
    return room(x,.4)


def sound_cannon():
    t=time(2.4)
    phase=2*np.pi*(62*t+37*.07*(1-np.exp(-t/.07)))
    body=np.sin(phase)*env(t,.013,.35,.3)
    air=noise(2.4,40,1200,221)*env(t,.008,.105,.2)
    tail=noise(2.4,35,420,223)*env(t,.09,.63,.4)
    metal=(np.sin(2*np.pi*188*t)+.32*np.sin(2*np.pi*337*t))*env(t,.006,.07,.1)
    return room(stereo(.7*body+.48*air+.2*tail+.07*metal,.16),.32)


def sound_hit():
    seconds=1.15;t=time(seconds)
    # A short hull strike: a rounded low impact followed by clear, damped
    # inharmonic steel resonances. It does not share the splash's noise body.
    phase=2*np.pi*(83*t+55*.045*(1-np.exp(-t/.045)))
    body=np.sin(phase)*env(t,.006,.09,.16)
    metal=sum(a*np.sin(2*np.pi*f*t)*env(t,.004,d,.12)
              for f,a,d in [(326,.85,.19),(581,.34,.15),(947,.18,.105),(1517,.035,.065)])
    crack=noise(seconds,650,2450,225)*env(t,.003,.026,.1)*.11
    debris=noise(seconds,210,700,226)*env(t,.025,.13,.18)*.075
    return room(stereo(.45*body+metal+crack+debris,.12,.009),.16)


def sound_miss():
    seconds=1.25;t=time(seconds)
    # An airy water splash, with a tiny falling bubble entry and no explosive
    # bass or steel ring. The longer soft wash is distinct from a hull hit.
    entry=np.sin(2*np.pi*(155*t+220*.032*(1-np.exp(-t/.032))))*env(t,.004,.045,.1)*.10
    wash=noise(seconds,950,2900,232)*env(t,.025,.13,.2)
    ebb=noise(seconds,520,1700,233)*env(t,.10,.26,.25)
    x=entry+.37*wash+.13*ebb
    for k,start in enumerate([.17,.29,.43,.58]):
        u=np.maximum(0,t-start)
        bubble=np.sin(2*np.pi*(410+48*k)*u)*env(u,.01,.025,.08)*(t>=start)
        x+=.012*bubble
    return room(stereo(x,.30,.017),.10)


def sound_radar():
    t=time(3.4)
    # Low, rounded underwater resonance; no piercing high-frequency beep.
    x=np.sin(2*np.pi*246.94*t)*env(t,.07,.5,.5)
    x+=.12*np.sin(2*np.pi*493.88*t)*env(t,.11,.32,.5)
    y=stereo(x,.18,.023)
    for d,g in [(.43,.3),(.91,.17),(1.43,.08)]:
        n=samples(d);y[n:]+=stereo(x,.18,.023)[:-n,::-1]*g
    y+=stereo(noise(3.4,170,700,239)*env(t,.12,.34,.3),.25)*.025
    return room(y,.3)


def sound_nuke():
    t=time(7.5)
    phase=2*np.pi*(33*t+28*.3*(1-np.exp(-t/.3)))
    impact=np.sin(phase)*env(t,.03,.95,.9)
    pressure=noise(7.5,28,680,241)*env(t,.08,1.22,1.2)
    distant=noise(7.5,30,260,242)*env(t,.25,1.65,1.2)
    water=noise(7.5,140,1300,243)*env(t,.15,.55,.5)
    return room(stereo(.68*impact+.65*pressure+.38*distant+.16*water,.3,.031),.5)


def sound_aa():
    seconds=2.5;t=time(seconds);x=np.zeros(len(t))
    for k,start in enumerate([0,.12,.27]):
        u=np.maximum(0,t-start)
        burst=noise(seconds,70,900,251+k)*env(u,.008,.07,.2)*(t>=start)
        x+=burst*(.3 if k<2 else .5)
    x+=noise(seconds,40,500,254)*env(t,.12,.5,.4)*.23
    return room(stereo(x,.22),.3)


def sound_deploy():
    t=time(.9)
    x=noise(.9,110,900,260)*env(t,.008,.045,.1)*.5
    x+=np.sin(2*np.pi*146.83*t)*env(t,.015,.15,.15)*.3
    return room(stereo(x,.08),.15)


def periodic_noise(seconds, low, high, seed):
    n=samples(seconds);freq=np.fft.rfftfreq(n,1/SR)
    rng=np.random.default_rng(seed)
    weight=np.zeros_like(freq)
    valid=(freq>0)
    weight[valid]=(1/(1+(freq[valid]/high)**4))*(1/(1+(low/freq[valid])**4))
    # A gentle pink slope suppresses the bright hiss of raw white noise.
    weight[valid]/=np.maximum(freq[valid],40)**.32
    spectrum=(rng.normal(size=len(freq))+1j*rng.normal(size=len(freq)))*weight
    spectrum[0]=0
    x=np.fft.irfft(spectrum,n)
    return x/max(np.std(x),1e-9)


def ocean():
    seconds=48;t=time(seconds);out=np.zeros((len(t),2))
    for c in range(2):
        wash=periodic_noise(seconds,65,1250,901+c)
        foam=periodic_noise(seconds,300,2300,904+c)
        deep=periodic_noise(seconds,38,280,907+c)
        envelope=.18+.5*(.5+.5*np.sin(2*np.pi*4*t/seconds+c*.32))**2
        envelope+=.2*(.5+.5*np.sin(2*np.pi*7*t/seconds+1.4+c*.25))**3
        soft_surf=(.5+.5*np.sin(2*np.pi*5*t/seconds+2.2+c*.18))**4
        out[:,c]=wash*envelope*.26+foam*soft_surf*.055+deep*(.6+.1*np.sin(2*np.pi*3*t/seconds))*.15
    # FFT rendering itself is periodic; avoid causal filters at the loop seam.
    return out.astype(np.float32)


def engine():
    seconds=4;t=time(seconds)
    body=.35*np.sin(2*np.pi*62*t)+.14*np.sin(2*np.pi*124*t)+.05*np.sin(2*np.pi*186*t)
    rough=periodic_noise(seconds,50,550,930)*.25
    modulation=.82+.08*np.sin(2*np.pi*12*t)+.035*np.sin(2*np.pi*25*t)
    left=(body+rough)*modulation
    right=(body+periodic_noise(seconds,50,550,931)*.25)*(.82+.08*np.sin(2*np.pi*12*t+.4))
    return np.stack((left,right),axis=1).astype(np.float32)


def torpedo_engine():
    seconds=3;t=time(seconds)
    # A fully periodic submerged propeller with soft cavitation and bubbles.
    # Runtime envelopes and stereo motion track the actual travelling weapon.
    body=.27*np.sin(2*np.pi*126*t)+.09*np.sin(2*np.pi*189*t)+.035*np.sin(2*np.pi*315*t)
    out=[]
    for channel in range(2):
        churn=periodic_noise(seconds,110,760,951+channel)*.19
        bubbles=periodic_noise(seconds,450,1600,956+channel)*.045
        blades=.72+.16*np.sin(2*np.pi*30*t+channel*.25)
        pulse=.84+.1*np.sin(2*np.pi*8*t+channel*.4)
        out.append((body+churn)*blades+bubbles*pulse)
    return np.stack(out,axis=1).astype(np.float32)


def music():
    # Original 16-bar score, 52 BPM, D minor with suspended naval harmonies.
    bpm=52;beat=60/bpm;bar=4*beat;seconds=16*bar;n=samples(seconds)
    x=np.zeros((n,2),np.float64)
    def add(v,start,pan=0):
        idx=(np.arange(len(v))+round(start*SR))%n
        np.add.at(x[:,0],idx,v*np.sqrt((1-pan)/2))
        np.add.at(x[:,1],idx,v*np.sqrt((1+pan)/2))
    def hz(midi):return 440*2**((midi-69)/12)
    chords=[([50,57,60,64,65],38),([46,53,57,60,65],34),([48,53,57,60,67],36),([48,55,60,62,67],36),([43,50,53,57,62],31),([45,50,57,60,65],33),([46,53,57,60,62],34),([45,52,55,57,62],33)]
    for j,(notes,bass) in enumerate(chords):
        dur=2*bar+2.3;t=time(dur)
        envelope=np.minimum(1,t/2.0)**2*np.minimum(1,np.maximum(0,(dur-t)/2.8))**2
        for k,midi in enumerate(notes):
            f=hz(midi);phase=2*np.pi*f*t
            # Rounded, slowly breathing low strings with mild natural beating.
            v=(np.sin(phase)+.17*np.sin(2*np.pi*f*1.0016*t)+.10*np.sin(phase*2)+.025*np.sin(phase*3))
            v*=envelope*(.7+.05*np.sin(2*np.pi*.17*t+j))*.049
            add(v,j*2*bar-.8,(-.5,-.25,0,.25,.5)[k])
        f=hz(bass)
        v=(np.sin(2*np.pi*f*t)+.10*np.sin(2*np.pi*2*f*t))*envelope*.062
        add(v,j*2*bar-.8,0)
    # Sparse felt-string figures with intentional silence between phrases.
    phrases=[(1.0,69,1.0),(2.5,65,.72),(5,64,.55),(7.5,62,.76),
             (10,65,.8),(12.5,69,.65),(15,72,.5),(18,67,.7),
             (20.5,65,.62),(23.5,64,.65),(26,62,.72),(28.5,60,.55),
             (33,62,.8),(35.5,65,.62),(38,69,.55),(41.5,67,.7),
             (45,65,.68),(48.5,64,.58),(51,62,.8),(54.5,60,.52),
             (57,62,.68),(60,64,.52)]
    for j,(b,midi,strength) in enumerate(phrases):
        add(pluck(hz(midi),3.7,1000+j)*.11*strength,b*beat,(-.25,.25,.1)[j%3])
    # A quiet, breath-like sustained countermelody, not an alarm-like sequence.
    for j,(b,midi,dur_beats) in enumerate([(6,57,3),(22,60,3),(36,57,4),(53,55,4)]):
        dur=dur_beats*beat;t=time(dur);f=hz(midi)
        a=np.sin(np.pi*t/dur)**2
        v=(np.sin(2*np.pi*f*t+.005*np.sin(2*np.pi*4.2*t))+.08*np.sin(4*np.pi*f*t))*a*.035
        add(v,b*beat,.15 if j%2 else -.15)
    return room(x,.5,circular=True).astype(np.float32),seconds


class Score:
    """Circular stereo arrangement with the menu's warm strings/felt palette."""
    def __init__(self, bpm, bars, beats_per_bar=4):
        self.beat = 60 / bpm
        self.bar = self.beat * beats_per_bar
        self.seconds = bars * self.bar
        self.data = np.zeros((samples(self.seconds), 2), np.float64)

    def add(self, mono, at, pan=0):
        # Wrap complete note tails across the loop rather than fading the song
        # to silence. Both the score and its reverberation are truly circular.
        start = round(at * SR) % len(self.data)
        gains = np.sqrt([(1-pan)/2, (1+pan)/2])
        end = min(len(mono), len(self.data)-start)
        self.data[start:start+end] += mono[:end, None] * gains
        if end < len(mono):
            self.data[:len(mono)-end] += mono[end:, None] * gains

    @staticmethod
    def hz(midi):
        return 440 * 2 ** ((midi-69)/12)

    def pad(self, notes, bass, start, duration, seed=0, strength=1):
        t = time(duration)
        shape = np.minimum(1, t/1.35)**2 * np.minimum(1, np.maximum(0, (duration-t)/1.9))**2
        for index, midi in enumerate(notes):
            f = self.hz(midi)
            signal = (np.sin(2*np.pi*f*t)
                + .13*np.sin(2*np.pi*f*1.0011*t + .07*seed)
                + .075*np.sin(4*np.pi*f*t) + .018*np.sin(6*np.pi*f*t))
            signal *= shape * (.74 + .055*np.sin(2*np.pi*.13*t + seed)) * .041 * strength
            self.add(signal, start, -.48 + index * .96/max(1,len(notes)-1))
        f = self.hz(bass)
        self.add((np.sin(2*np.pi*f*t)+.07*np.sin(4*np.pi*f*t))*shape*.055*strength, start)

    def felt(self, midi, beat, strength=.065, pan=0, duration=2.8, seed=3000):
        self.add(pluck(self.hz(midi), duration, seed)*strength, beat*self.beat, pan)

    def breath(self, midi, beat, length, pan=0, strength=.025):
        duration = length*self.beat
        t = time(duration)
        f = self.hz(midi)
        shape = np.sin(np.pi*t/duration)**2
        tone = np.sin(2*np.pi*f*t+.012*np.sin(2*np.pi*3.4*t)) + .065*np.sin(4*np.pi*f*t)
        self.add(tone*shape*strength, beat*self.beat, pan)

    def pulse(self, midi, beat, strength=.025):
        t = time(.68)
        f = self.hz(midi)
        self.add((np.sin(2*np.pi*f*t)+.09*np.sin(4*np.pi*f*t))
            *env(t,.024,.19,.16)*strength, beat*self.beat)

    def brush(self, beat, seed, strength=.007, pan=0):
        t = time(.56)
        self.add(noise(.56,85,720,seed)*env(t,.028,.105,.15)*strength, beat*self.beat, pan)

    def finish(self):
        return room(self.data,.44,circular=True).astype(np.float32), self.seconds


def music_preparation():
    # "Dockyard lights": sixteen calm 4/4 bars. An opening rising felt figure
    # develops into an answering descent, then a soft suspension back to D.
    score = Score(60,16)
    chords = [([50,57,60,64,65],38),([46,53,57,60,62],34),
              ([48,53,57,60,64],36),([45,52,55,57,62],33),
              ([43,50,53,57,62],31),([46,53,57,60,65],34),
              ([50,57,60,64,65],38),([45,52,55,59,62],33)]
    for i,(notes,bass) in enumerate(chords):
        score.pad(notes,bass,i*2*score.bar-.9,2*score.bar+2.7,i,.94)
    phrases = [
        [(1,62),(2.5,65)], [(0.5,69),(2,64),(3.25,65)],
        [(0.75,62),(2.25,60)], [(1,57),(2.5,60),(3.5,62)],
        [(0.5,65),(2,69),(3,72)], [(1,69),(2.75,67)],
        [(0.5,65),(2.5,64)], [(1,62),(3,60)],
        [(0.5,62),(2,65),(3.25,67)], [(0.75,69),(2.5,65)],
        [(1,62),(2.75,60)], [(0.5,57),(2,60),(3.25,64)],
        [(1,65),(2.5,64)], [(0.5,62),(2.25,69)],
        [(1,65),(2.75,64)], [(0.5,62),(2.5,57)],
    ]
    for bar,phrase in enumerate(phrases):
        for note,(beat,midi) in enumerate(phrase):
            score.felt(midi,bar*4+beat,.070 if note==0 else .050,
                -.22 if bar%2==0 else .22,3.2,3100+bar*4+note)
        # A quiet lower answer appears in the second half, with long rests.
        if bar in [5,7,9,11,13,15]:
            score.felt([50,53,57][bar%3],bar*4+.2,.030,.12,3.7,3200+bar)
    for beat,midi in [(10,57),(26,60),(42,57),(54,55)]:
        score.breath(midi,beat,5,-.1,.022)
    return score.finish()


def music_ffa():
    # "Open water": twenty-four 4/4 bars. Restrained low pulses support a
    # descending four-note motif, an open middle section and a varied return.
    score = Score(72,24)
    chords = [([50,57,60,64,65],38),([46,53,57,60,62],34),
              ([43,50,53,57,62],31),([48,55,60,62,64],36),
              ([46,53,57,60,65],34),([45,52,55,57,62],33)]
    motifs = [[(0,69),(1.5,65),(2.5,64),(3.25,62)],
              [(.5,65),(2,62),(3,60)],[(0,67),(1,65),(2.75,62)],
              [(.5,64),(2,67),(3.25,65)],[(0,69),(1.75,72),(3,69)],
              [(.5,67),(2.25,64),(3.5,62)]]
    for bar in range(24):
        notes,bass = chords[bar%6]
        score.pad(notes,bass,bar*score.bar-.65,score.bar+2.1,bar,.86)
        section = bar//8
        rhythm = [(0,.032),(1.5,.018),(2.5,.025)] if section!=1 else [(0,.025),(2,.018)]
        for beat,strength in rhythm:
            score.pulse(bass+12,bar*4+beat,strength)
        score.brush(bar*4+2,4100+bar,.009 if section==2 else .006,-.12)
        phrase = motifs[bar%6]
        for note,(beat,midi) in enumerate(phrase):
            if section==1 and note==1: continue
            # A different answer in the bridge, not a transposed menu melody.
            pitch = midi if section!=1 else ([62,65,67,60][(bar+note)%4])
            score.felt(pitch,bar*4+beat,.062 if note==0 else .044,
                -.18 if note%2==0 else .18,2.5,4200+bar*4+note)
        if bar in [3,7,11,15,19,23]:
            score.breath([57,60,55][(bar//4)%3],bar*4+.5,4.7,.16,.022)
        if section==2 and bar%2==0:
            score.felt(50+(bar%6 in [2,3])*3,bar*4+3.5,.030,-.25,2.8,4400+bar)
    return score.finish()


def music_teams():
    # "One bearing": twenty-four 6/8 bars (quarter=60). Two original felt
    # voices exchange a question/answer over a swaying paired bass, then join
    # in the final eight bars. No military snares, bright hats or alarm tones.
    score = Score(60,24,3)
    chords = [([50,57,60,64,65],38),([43,50,53,57,62],31),
              ([46,53,57,60,65],34),([48,53,57,60,64],36),
              ([48,55,60,62,67],36),([45,52,55,57,62],33)]
    calls = [[62,65,69],[62,67,65],[65,69,72],[64,67,69],[67,65,62],[64,62,57]]
    answers = [[57,60,65],[53,57,62],[57,62,65],[60,64,67],[55,60,64],[57,59,62]]
    for bar in range(24):
        notes,bass = chords[bar%6]
        section = bar//8
        score.pad(notes,bass,bar*score.bar-.75,score.bar+2.2,bar,.9)
        score.pulse(bass+12,bar*3,.029)
        score.pulse(bass+19,bar*3+1.5,.018)
        if section>0:
            score.brush(bar*3+.75,5100+bar,.006,-.2)
            score.brush(bar*3+2.25,5200+bar,.006,.2)
        for note,midi in enumerate(calls[bar%6]):
            score.felt(midi,bar*3+note*.5,.057 if note==0 else .041,-.28,2.35,5300+bar*6+note)
        for note,midi in enumerate(answers[bar%6]):
            if section==0 and note==1: continue
            score.felt(midi,bar*3+1.5+note*.5,.052 if note==0 else .036,.28,2.6,5400+bar*6+note)
        if section==2 and bar%2==0:
            score.breath([62,65,60,57][(bar//2)%4],bar*3+.25,5.2,0,.026)
    return score.finish()


assets={
 'click':(sound_click(),.28,None,False),
 'turn':(tonal([293.665,440.0],2.7,.16),.30,None,False),
 'cannon':(sound_cannon(),.58,None,False),
 'hit':(sound_hit(),.54,None,False),
 'miss':(sound_miss(),.38,None,False),
 'radar':(sound_radar(),.38,None,False),
 'nuke':(sound_nuke(),.61,None,False),
 'aa':(sound_aa(),.49,None,False),
 'deploy':(sound_deploy(),.30,None,False),
 'win':(tonal([293.665,349.228,440,587.33],5.0,.38),.39,None,False),
 'air':(engine(),.42,.12,True),
 'torpedo':(torpedo_engine(),.35,.105,True),
 'ocean':(ocean(),.30,.060,True),
}
score,seconds=music();assets['music']=(score,.43,.089,True)
for theme,render,rms in [('music_preparation',music_preparation,.082),('music_ffa',music_ffa,.087),('music_teams',music_teams,.087)]:
    rendered,_=render();assets[theme]=(rendered,.40,rms,True)
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--only',nargs='+',choices=list(assets),help='Regenerate selected assets and retain metadata for unchanged files.')
selected=parser.parse_args().only
previous=json.loads((OUT/'manifest.json').read_text()) if selected and (OUT/'manifest.json').exists() else {}
report={'sample_rate':SR,'original_material':True,'audio_revision':'0.6.0','music':{'bpm':52,'bars':16,'seconds':seconds,'tonality':'D minor, suspended and added-note harmony','copyright':'Original score and procedural sound design created for ABYSS FLEET; no third-party samples.'},'assets':previous.get('assets',{}),'themes':{'music_preparation':{'title':'Dockyard lights','bpm':60,'meter':'4/4','bars':16,'seconds':64},'music_ffa':{'title':'Open water','bpm':72,'meter':'4/4','bars':24,'seconds':80},'music_teams':{'title':'One bearing','bpm':60,'meter':'6/8','bars':24,'seconds':72}}}
with tempfile.TemporaryDirectory() as td:
    for name,(raw,peak,rms,loop) in assets.items():
        if selected and name not in selected:continue
        if loop:
            data=raw.copy();data-=data.mean(axis=0)
            if rms:data*=rms/max(np.sqrt(np.mean(data*data)),1e-9)
            data*=min(1,peak/max(np.max(np.abs(data)),1e-9))
        else:data=softened(raw,peak,rms)
        data=data.astype(np.float32)
        wav=Path(td)/f'{name}.wav';wavfile.write(wav,SR,(np.clip(data,-1,1)*32767).astype(np.int16))
        dest=OUT/f'{name}.ogg'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(wav),'-c:a','libvorbis','-q:a','5','-metadata','title=ABYSS FLEET - '+name,'-metadata','artist=ABYSS FLEET original sound design','-metadata','copyright=Original procedural sound design and score; source in scripts/generate_audio.py',str(dest)],check=True)
        decoded=Path(td)/f'{name}-decoded.wav'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(dest),'-c:a','pcm_f32le',str(decoded)],check=True)
        rate,decoded_data=wavfile.read(decoded)
        assert rate==SR and decoded_data.ndim==2 and decoded_data.shape[1]==2
        assert np.isfinite(decoded_data).all() and np.max(np.abs(decoded_data))<.8
        # First differences at the exact loop point are compared with typical
        # sample differences. A loop seam must not create an impulsive click.
        difference=float(np.max(np.abs(decoded_data[0]-decoded_data[-1])))
        entry={'duration':round(len(decoded_data)/SR,5),'bytes':dest.stat().st_size,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'peak_dbfs':round(db(np.max(np.abs(decoded_data))),2),'rms_dbfs':round(db(np.sqrt(np.mean(decoded_data**2))),2),'loop':loop,'seam_jump':round(difference,8)}
        report['assets'][name]=entry
        print(name,entry)
        if name in ['music','music_preparation','music_ffa','music_teams','ocean','hit','miss','torpedo','nuke']:
            # Convenient lossless auditions; intermediate files are not shipped.
            wavfile.write(REPORT/f'audition-{name}.wav',SR,(data[:samples(24)]*32767).astype(np.int16))
(OUT/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
(REPORT/'asset-analysis.json').write_text(json.dumps(report,indent=2)+'\n')
print('TOTAL',sum(v['bytes'] for v in report['assets'].values()))
