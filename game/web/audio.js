/* ABYSS FLEET - original ocean ambience, score and soft combat sound design.
 * The rendered assets are authored by scripts/generate_audio.py.
 * There are no external sound downloads or runtime synthesis dependencies.
 */
(() => {
  'use strict';
  const SCRIPT_URL = document.currentScript?.src || location.href;
  const ASSET_ROOT = new URL('./audio/', SCRIPT_URL).href;
  const STORAGE_KEY = 'abyss_audio_v1';
  const SETTINGS_VERSION = 2;
  const CHANNELS = ['master', 'effects', 'ambience', 'music'];
  const DEFAULTS = Object.freeze({master: 0.82, effects: 0.75, ambience: 0.05, music: 0.38, muted: false});
  const OCEAN_LEVEL = 1;
  const MUSIC = Object.freeze({menu: 'music', results: 'music_results', preparation: 'music_preparation', free_for_all: 'music_ffa', teams: 'music_teams'});
  const MUSIC_NAMES = new Set(Object.values(MUSIC));
  const MUSIC_FADE_SECONDS = 2.5;
  const ASSETS = ['click', 'turn', 'cannon', 'hit', 'miss', 'air', 'torpedo', 'radar', 'nuke', 'aa', 'deploy', 'win', 'ocean', ...MUSIC_NAMES];
  const ALIASES = {bomber: 'air', fighter: 'air', mine: 'hit', placement: 'deploy', bomb_release: 'deploy', ui_hover: 'click', ui_leave: 'click'};
  const LEVELS = {click: 0.33, turn: 0.52, cannon: 0.77, hit: 0.77, miss: 0.75, air: 0.44, torpedo: 0.60, radar: 0.53, nuke: 0.91, aa: 0.67, deploy: 0.50, win: 0.60};
  const COOLDOWN = {click: 85, ui_hover: 85, ui_leave: 110, turn: 550, cannon: 130, hit: 100, miss: 120, air: 750, torpedo: 150, radar: 700, nuke: 1600, aa: 150, deploy: 90, win: 1800};
  const clamp = (value, low = 0, high = 1) => Math.min(high, Math.max(low, Number.isFinite(Number(value)) ? Number(value) : low));

  class AbyssAudio {
    constructor(options = {}) {
      this.assetRoot = options.assetRoot || ASSET_ROOT;
      this.context = null;
      this.scene = 'menu';
      this.format = 'free_for_all';
      this.musicTheme = MUSIC.menu;
      this.musicTarget = null;
      this.musicTransitions = 0;
      this.loopSerial = 0;
      this.unlocked = false;
      this.destroyed = false;
      this.buffers = new Map();
      this.loading = new Map();
      this.loops = new Map();
      this.voices = new Set();
      this.lastPlay = new Map();
      this.eventCueKeys = new Map();
      this.errors = [];
      this.played = {};
      this.impactCounts = {hit: 0, miss: 0, total: 0};
      this.impactKeys = new Map();
      this.impactBursts = new Map();
      this.recentEffects = [];
      this.voiceSerial = 0;
      // One nuclear wave can contact 25 cells. Its short cell cues must not
      // steal each other's voices before their attacks have even begun.
      this.maxVoices = 40;
      this._prefs = {...DEFAULTS};
      let migrateSettings = true;
      try {
        const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
        if (saved && typeof saved === 'object') {
          for (const channel of CHANNELS) if (Number.isFinite(saved[channel])) this._prefs[channel] = clamp(saved[channel]);
          this._prefs.muted = saved.muted === true;
          migrateSettings = saved.schemaVersion !== SETTINGS_VERSION;
          // One upgrade changes the former loud ocean to the requested 5%.
          // A later deliberate slider change is never reset on startup.
          if (migrateSettings) this._prefs.ambience = DEFAULTS.ambience;
        } else {
          this._prefs.muted = localStorage.getItem('abyss_muted') === 'true';
        }
      } catch (_) {}
      if (migrateSettings) this._save();
      this._onGesture = () => { if (!this.unlocked && !this._prefs.muted) void this.unlock(); };
      this._onVisibility = () => this._visibility();
      document.addEventListener('pointerdown', this._onGesture, {passive: true});
      document.addEventListener('keydown', this._onGesture, {passive: true});
      document.addEventListener('visibilitychange', this._onVisibility);
      this.ready = Promise.resolve(this.snapshot());
    }

    get settings() { return this.getSettings(); }
    getSettings() { return {...this._prefs}; }

    _save() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({...this._prefs, schemaVersion: SETTINGS_VERSION}));
        // Keep the old public mute preference synchronized for older UI hooks.
        localStorage.setItem('abyss_muted', String(this._prefs.muted));
      } catch (_) {}
    }

    _error(message) {
      if (!this.errors.includes(message)) this.errors.push(message);
      if (this.errors.length > 16) this.errors.shift();
    }

    _gain(value, target) {
      const node = this.context.createGain();
      node.gain.value = value;
      if (target) node.connect(target);
      return node;
    }

    _build() {
      if (this.context) return true;
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context || this.destroyed) return false;
      try {
        try { this.context = new Context({latencyHint: 'interactive', sampleRate: 32000}); }
        catch (_) { this.context = new Context({latencyHint: 'interactive'}); }
        const a = this.context;
        this.master = this._gain(0);
        this.mix = this._gain(1);
        this.bed = this._gain(1, this.mix);
        this.buses = {
          effects: this._gain(this._prefs.effects, this.mix),
          ambience: this._gain(0, this.bed),
          music: this._gain(0, this.bed),
        };
        const lowCut = a.createBiquadFilter();
        lowCut.type = 'highpass'; lowCut.frequency.value = 25; lowCut.Q.value = 0.55;
        const highCut = a.createBiquadFilter();
        highCut.type = 'lowpass'; highCut.frequency.value = 5400; highCut.Q.value = 0.55;
        this.compressor = a.createDynamicsCompressor();
        this.compressor.threshold.value = -15;
        this.compressor.knee.value = 14;
        this.compressor.ratio.value = 3.2;
        this.compressor.attack.value = 0.012;
        this.compressor.release.value = 0.28;
        // A smooth final ceiling keeps even overlapping attacks below full scale.
        // It is linear at ordinary listening levels, so quiet music stays intact.
        this.ceiling = a.createWaveShaper();
        const curve = new Float32Array(4097);
        for (let i = 0; i < curve.length; i++) {
          const x = i * 2 / (curve.length - 1) - 1, abs = Math.abs(x);
          curve[i] = Math.sign(x) * (abs <= 0.6 ? abs : 0.6 + 0.25 * Math.tanh((abs - 0.6) / 0.25));
        }
        this.ceiling.curve = curve;
        this.ceiling.oversample = '2x';
        this.output = this._gain(0.94, a.destination);
        this.mix.connect(lowCut); lowCut.connect(highCut); highCut.connect(this.compressor);
        this.compressor.connect(this.master); this.master.connect(this.ceiling); this.ceiling.connect(this.output);
        this._applyLevels(true);
        return true;
      } catch (error) {
        this._error('Audio initialization: ' + String(error.message || error));
        return false;
      }
    }

    _ramp(param, value, seconds = 0.18) {
      if (!this.context || !param) return;
      const now = this.context.currentTime;
      if (typeof param.cancelAndHoldAtTime === 'function') param.cancelAndHoldAtTime(now);
      else { param.cancelScheduledValues(now); param.setValueAtTime(param.value, now); }
      param.linearRampToValueAtTime(value, now + seconds);
    }

    _applyLevels(immediate = false) {
      if (!this.context) return;
      const duration = immediate ? 0.015 : 0.28;
      const hidden = document.hidden || this._prefs.muted;
      this._ramp(this.master.gain, hidden ? 0 : this._prefs.master, duration);
      this._ramp(this.buses.effects.gain, this._prefs.effects, duration);
      const musicScene = this.scene === 'battle' ? 0.75 : this.scene === 'results' ? 0.94 : 1;
      const oceanScene = this.scene === 'battle' ? 1 : 0.80;
      this._ramp(this.buses.music.gain, this._prefs.music * musicScene, immediate ? 0.02 : 1.1);
      this._ramp(this.buses.ambience.gain, this._prefs.ambience * oceanScene, immediate ? 0.02 : 1.1);
    }

    async unlock() {
      if (this.destroyed || this._prefs.muted || document.hidden) return this.snapshot();
      if (!this._build()) return this.snapshot();
      clearTimeout(this.suspendTimer);
      try { await this.context.resume(); }
      catch (error) { this._error('Audio resume: ' + String(error.message || error)); }
      this.unlocked = this.context.state === 'running';
      this._applyLevels();
      if (!this.preloadStarted) {
        this.preloadStarted = true;
        this.ready = Promise.allSettled(ASSETS.map(name => this._load(name))).then(() => {
          this._startBeds();
          return this.snapshot();
        });
      }
      this._startBeds();
      return this.ready;
    }

    async _load(name) {
      if (this.buffers.has(name)) return this.buffers.get(name);
      if (this.loading.has(name)) return this.loading.get(name);
      if (!this.context) return null;
      const task = (async () => {
        try {
          const response = await fetch(new URL(name + '.ogg' + (MUSIC_NAMES.has(name) && name !== MUSIC.menu ? '?score=077' : ''), this.assetRoot));
          if (!response.ok) throw new Error('HTTP ' + response.status);
          const bytes = await response.arrayBuffer();
          if (this.destroyed) return null;
          const buffer = await this.context.decodeAudioData(bytes);
          if (this.destroyed) return null;
          this.buffers.set(name, buffer);
          if (name === 'ocean' || MUSIC_NAMES.has(name)) this._startBeds();
          return buffer;
        } catch (error) {
          this._error(name + ': ' + String(error.message || error));
          return null;
        } finally { this.loading.delete(name); }
      })();
      this.loading.set(name, task);
      return task;
    }

    _startBeds() {
      if (!this.context || !this.unlocked || this.destroyed || document.hidden || this._prefs.muted || this.context.state !== 'running') return;
      if (!this.loops.has('ocean') && this.buffers.has('ocean')) {
        const loop = this._newLoop('ocean', 'ambience');
        // The ocean is controlled by its visible 5% default slider. There is
        // no hidden extra attenuation beneath the user's chosen level.
        this._ramp(loop.gain.gain, OCEAN_LEVEL, 2.4);
      }
      this._syncMusic();
    }

    _newLoop(name, channel) {
      const source = this.context.createBufferSource();
      source.buffer = this.buffers.get(name); source.loop = true;
      const gain = this._gain(0, this.buses[channel]);
      const loop = {name, source, gain, serial: ++this.loopSerial, retiring: false, retireTimer: null};
      source.connect(gain); source.start(this.context.currentTime + 0.015);
      source.onended = () => this._disposeLoop(loop, false);
      this.loops.set(name, loop);
      return loop;
    }

    _disposeLoop(loop, stop = true) {
      if (!loop) return;
      clearTimeout(loop.retireTimer);
      loop.retireTimer = null;
      loop.source.onended = null;
      if (stop) { try { loop.source.stop(); } catch (_) {} }
      try { loop.source.disconnect(); loop.gain.disconnect(); } catch (_) {}
      if (this.loops.get(loop.name) === loop) this.loops.delete(loop.name);
    }

    _retireMusic(loop, seconds) {
      clearTimeout(loop.retireTimer);
      loop.retiring = true;
      loop.retireAt = this.context.currentTime + seconds;
      this._ramp(loop.gain.gain, 0, seconds);
      const finish = () => {
        if (this.destroyed || !loop.retiring || this.loops.get(loop.name) !== loop) return;
        // Audio time can pause while the application is hidden. Never cut a
        // still-audible fade merely because its wall-clock timer elapsed.
        const remaining = loop.retireAt - this.context.currentTime;
        if (remaining > 0.012 && this.context.state === 'running') {
          loop.retireTimer = setTimeout(finish, Math.max(16, remaining * 1000 + 15));
        } else if (document.hidden || this._prefs.muted || remaining <= 0.012) {
          this._disposeLoop(loop);
        } else {
          loop.retireTimer = setTimeout(finish, 100);
        }
      };
      loop.retireTimer = setTimeout(finish, seconds * 1000 + 25);
    }

    _syncMusic() {
      if (!this.context || this.context.state !== 'running' || this.destroyed || this._prefs.muted || document.hidden) return;
      const name = this.musicTheme;
      if (!this.buffers.has(name)) { void this._load(name); return; }
      if (this.musicTarget === name && this.loops.has(name) && !this.loops.get(name).retiring) return;
      const others = [...this.loops.values()].filter(loop => MUSIC_NAMES.has(loop.name) && loop.name !== name);
      const loudest = others.reduce((best, loop) => !best || loop.gain.gain.value > best.gain.gain.value ? loop : best, null);
      let next = this.loops.get(name);
      if (!next) next = this._newLoop(name, 'music');
      clearTimeout(next.retireTimer); next.retireTimer = null; next.retiring = false;
      this.musicTarget = name;
      this.musicTransitions++;
      this._ramp(next.gain.gain, 1, MUSIC_FADE_SECONDS);
      for (const previous of others) {
        // Rapid menu -> placement -> battle changes do not leave a stack of
        // older melodies. Only the dominant outgoing track keeps the full
        // crossfade; obsolete quiet tails disappear over a click-free 120 ms.
        this._retireMusic(previous, previous === loudest ? MUSIC_FADE_SECONDS : .12);
      }
    }

    _settleBedsForPause() {
      const music = [...this.loops.values()].filter(loop => MUSIC_NAMES.has(loop.name));
      const keep = this.loops.get(this.musicTheme) || music.find(loop => !loop.retiring) || music[0];
      for (const loop of music) {
        if (loop !== keep) this._disposeLoop(loop);
        else {
          clearTimeout(loop.retireTimer); loop.retireTimer = null; loop.retiring = false;
          loop.gain.gain.cancelScheduledValues(this.context.currentTime);
          loop.gain.gain.setValueAtTime(1, this.context.currentTime);
        }
      }
      this.musicTarget = keep?.name || null;
      // Old shot tails must not resume after a long hidden/muted interval.
      for (const voice of [...this.voices]) {
        try { voice.source.stop(); } catch (_) {}
        this._cleanVoice(voice);
      }
    }

    setMuted(muted) {
      this._prefs.muted = Boolean(muted); this._save();
      this._applyLevels();
      if (this._prefs.muted) this._scheduleSuspend();
      else void this.unlock();
      return this._prefs.muted;
    }

    setVolume(channel, value) {
      if (!CHANNELS.includes(channel)) return this.getSettings();
      this._prefs[channel] = clamp(value); this._save(); this._applyLevels();
      return this.getSettings();
    }

    setScene(scene, format = 'free_for_all') {
      const nextScene = ['deployment', 'lobby', 'preparation'].includes(scene) ? 'preparation'
        : ['battle', 'results'].includes(scene) ? scene : 'menu';
      const nextFormat = format === 'teams' ? 'teams' : 'free_for_all';
      const nextTheme = nextScene === 'battle' ? MUSIC[nextFormat]
        : MUSIC[nextScene];
      if (nextScene === this.scene && nextFormat === this.format && nextTheme === this.musicTheme) return this.scene;
      this.scene = nextScene; this.format = nextFormat; this.musicTheme = nextTheme;
      this._applyLevels();
      this._syncMusic();
      return this.scene;
    }

    _scheduleSuspend() {
      clearTimeout(this.suspendTimer);
      this.suspendTimer = setTimeout(() => {
        if (this.context && !this.destroyed && (document.hidden || this._prefs.muted)) {
          this._settleBedsForPause();
          void this.context.suspend().catch(() => {});
        }
      }, 340);
    }

    _visibility() {
      this._applyLevels();
      if (document.hidden || this._prefs.muted) this._scheduleSuspend();
      else if (this.unlocked) void this.unlock();
    }

    _duck(depth, milliseconds) {
      if (!this.context || !this.bed) return;
      const now = performance.now();
      this.duckDepth = now < (this.duckUntil || 0) ? Math.min(this.duckDepth || 1, depth) : depth;
      this.duckUntil = Math.max(this.duckUntil || 0, now + milliseconds);
      this._ramp(this.bed.gain, this.duckDepth, 0.12);
      clearTimeout(this.duckTimer);
      this.duckTimer = setTimeout(() => { this.duckDepth = 1; this._ramp(this.bed.gain, 1, 0.9); }, Math.max(0, this.duckUntil - now));
    }

    playImpact(hit, options = {}) {
      const name = hit ? 'hit' : 'miss';
      const eventId = options.eventId == null ? null : String(options.eventId);
      const roomId = options.roomId == null ? '' : String(options.roomId);
      const cellIndex = Number.isInteger(options.cellIndex) ? options.cellIndex : null;
      const eventKey = eventId !== null ? roomId + ':' + eventId : null;
      const key = eventKey !== null && cellIndex !== null ? eventKey + ':' + cellIndex : null;
      if (key !== null && this.impactKeys.has(key)) return false;
      const totalCells = clamp(options.totalCells ?? 1, 1, 100);
      // Cells on the same radial ring/column may contact within one frame.
      // A tiny stereo spread in their attacks avoids a single coherent click,
      // while staying within 52 ms of the visible contact for every cell.
      const clock = this.context?.currentTime || 0;
      const burst = eventKey !== null ? this.impactBursts.get(eventKey) : null;
      const clusterIndex = burst && clock - burst.clock < 0.02 ? burst.count : 0;
      const delay = Math.min(0.052, clusterIndex * 0.026);
      const strength = options.weapon === 'nuke' ? 0.34 : totalCells > 1 ? 0.66 : 1;
      const accepted = this.play(name, {...options, roomId, eventId, cellIndex, totalCells, cellImpact: true, delay, strength});
      if (!accepted) return false;
      this.impactCounts[name]++;
      this.impactCounts.total++;
      if (eventKey !== null) {
        this.impactBursts.set(eventKey, {clock, count: clusterIndex + 1});
        if (this.impactBursts.size > 64) this.impactBursts.delete(this.impactBursts.keys().next().value);
      }
      if (key !== null) {
        this.impactKeys.set(key, true);
        if (this.impactKeys.size > 1024) this.impactKeys.delete(this.impactKeys.keys().next().value);
      }
      return true;
    }

    play(type = 'click', options = {}) {
      if (this.destroyed || this._prefs.muted || document.hidden) return false;
      const name = ALIASES[type] || type;
      const cue = type === 'ui_hover' || type === 'ui_leave' ? type : name;
      if (!ASSETS.includes(name) || name === 'ocean' || MUSIC_NAMES.has(name)) return false;
      if (!this.context || this.context.state !== 'running') {
        // Hover alone is not a user activation and must not start or resume
        // the ambience. The next actual pointer/key gesture unlocks audio.
        if (cue === 'ui_hover' || cue === 'ui_leave') return false;
        // A direct click can unlock the context. Old gameplay events are never
        // queued and replayed late after tab restoration or asset loading.
        void this.unlock();
        return false;
      }
      const nowMs = performance.now();
      const fighterBurst = type === 'cannon' && options.weapon === 'fighter' && options.eventId != null
        && Number.isInteger(options.cellIndex) && options.cellIndex >= 0 && options.cellIndex < 100;
      // Mine detonation and its direct counterblast are separate spatial cues.
      // They may occur less than 100 ms apart, but each event phase plays once.
      // Each fighter round also has its own identity within a short burst.
      const eventCueKey = fighterBurst
        ? String(options.roomId ?? '') + ':' + String(options.eventId) + ':fighter:' + options.cellIndex
        : ['mine', 'deploy'].includes(type) && options.eventId != null
        && ['reveal', 'detonate', 'counterstrike'].includes(options.phase)
        ? String(options.roomId ?? '') + ':' + String(options.eventId) + ':' + options.phase : null;
      if (eventCueKey !== null && this.eventCueKeys.has(eventCueKey)) return false;
      if (cue === 'ui_leave' && nowMs - (this.lastPlay.get('click') || -1e9) < 140) return false;
      if (!options.cellImpact && eventCueKey === null && nowMs - (this.lastPlay.get(cue) || -1e9) < (COOLDOWN[cue] || 80)) return false;
      const buffer = this.buffers.get(name);
      if (!buffer) { void this._load(name); return false; }
      if (eventCueKey !== null) {
        this.eventCueKeys.set(eventCueKey, true);
        if (this.eventCueKeys.size > 512) this.eventCueKeys.delete(this.eventCueKeys.keys().next().value);
      } else if (!options.cellImpact) this.lastPlay.set(cue, nowMs);
      const a = this.context, now = a.currentTime + clamp(options.delay ?? 0, 0, 0.052);
      const source = a.createBufferSource(); source.buffer = buffer;
      const gain = this._gain(0);
      const panner = a.createStereoPanner();
      const pan = clamp(options.pan ?? 0, -0.85, 0.85);
      panner.pan.value = pan;
      source.connect(gain); gain.connect(panner); panner.connect(this.buses.effects);
      const strength = clamp(options.strength ?? (fighterBurst ? 0.075 : 1), 0, fighterBurst ? 0.1 : 1.4);
      const level = LEVELS[name] * strength * (type === 'bomb_release' ? 0.24 : cue === 'ui_hover' ? 0.28 : cue === 'ui_leave' ? 0.18 : 1);
      const voice = {source, gain, panner, name, cellImpact: options.cellImpact === true, started: now};
      this.voices.add(voice);
      this.voiceSerial++;
      if (this.voices.size > this.maxVoices) {
        const oldest = [...this.voices].find(v => v !== voice && !v.cellImpact && !['nuke', 'win'].includes(v.name)) || [...this.voices].find(v => v !== voice) || voice;
        this._stopVoice(oldest, 0.08);
      }
      let duration;
      if (name === 'air' || name === 'torpedo') {
        // A near-edge collision in reduced motion can be shorter than 250 ms.
        // Keep the motor envelope within the actual, server-defined route.
        duration = clamp(options.duration ?? (name === 'air' ? 6.5 : 2), name === 'air' && !Number.isFinite(options.duration) ? 1.5 : 0.05, 22);
        source.loop = true;
        source.playbackRate.value = name === 'torpedo' ? 1 : 0.96 + (this.voiceSerial % 5) * 0.012;
        const attack = name === 'torpedo' ? Math.min(0.12, duration / 4) : Math.min(0.85, duration / 4);
        const release = name === 'torpedo' ? Math.min(0.22, duration / 3) : Math.min(1.1, duration / 3);
        gain.gain.setValueAtTime(0, now);
        gain.gain.linearRampToValueAtTime(level, now + attack);
        gain.gain.setValueAtTime(level, now + Math.max(attack, duration - release));
        gain.gain.linearRampToValueAtTime(0, now + duration);
        if (Number.isFinite(options.toPan)) {
          panner.pan.setValueAtTime(pan, now);
          panner.pan.linearRampToValueAtTime(clamp(options.toPan, -0.85, 0.85), now + duration);
        }
        source.start(now); source.stop(now + duration + 0.03);
      } else {
        const rate = options.rate ? clamp(options.rate, 0.8, 1.15) : cue === 'ui_hover' ? 1.06 : cue === 'ui_leave' ? 0.86 : options.cellImpact ? 0.96 + (this.voiceSerial % 11) * 0.012 : (['hit', 'miss', 'cannon'].includes(name) ? 0.98 + (this.voiceSerial % 5) * 0.01 : 1);
        source.playbackRate.value = rate;
        duration = fighterBurst ? Math.min(buffer.duration / rate, 0.16) : buffer.duration / rate;
        gain.gain.setValueAtTime(0, now);
        gain.gain.linearRampToValueAtTime(level, now + 0.008);
        gain.gain.setValueAtTime(level, now + Math.max(0.02, duration - 0.04));
        gain.gain.linearRampToValueAtTime(0, now + duration);
        source.start(now); source.stop(now + duration + 0.03);
      }
      source.onended = () => this._cleanVoice(voice);
      this.played[cue] = (this.played[cue] || 0) + 1;
      this.recentEffects.push({serial: this.voiceSerial, name: cue, buffer: name, kind: options.cellImpact ? 'impact' : 'effect',
        roomId: options.roomId == null ? null : String(options.roomId), eventId: options.eventId == null ? null : String(options.eventId), cellIndex: options.cellIndex ?? null,
        totalCells: options.totalCells ?? null, weapon: options.weapon || type, phase: options.phase || null,
        scheduledAtMs: Math.round(now * 1000), pan, toPan: Number.isFinite(options.toPan) ? clamp(options.toPan, -0.85, 0.85) : null,
        duration: Math.round(duration * 1000) / 1000});
      if (this.recentEffects.length > 128) this.recentEffects.shift();
      if (name === 'nuke') this._duck(0.46, 4800);
      else if (name === 'hit' || name === 'cannon') this._duck(0.82, 650);
      return true;
    }

    _cleanVoice(voice) {
      if (!voice) return;
      try { voice.source.disconnect(); voice.gain.disconnect(); voice.panner.disconnect(); } catch (_) {}
      this.voices.delete(voice);
    }

    _stopVoice(voice, fade = 0.06) {
      if (!voice || !this.context) return;
      this._ramp(voice.gain.gain, 0, fade);
      try { voice.source.stop(this.context.currentTime + fade + 0.02); } catch (_) {}
      this.voices.delete(voice);
    }

    snapshot() {
      return {
        state: this.context?.state || 'locked', unlocked: this.unlocked,
        scene: this.scene, settings: this.getSettings(), settingsVersion: SETTINGS_VERSION, loaded: [...this.buffers.keys()],
        format: this.format, musicTheme: this.musicTheme, musicTarget: this.musicTarget,
        musicCrossfadeSeconds: MUSIC_FADE_SECONDS, musicTransitions: this.musicTransitions,
        musicSources: [...this.loops.values()].filter(loop => MUSIC_NAMES.has(loop.name)).map(loop => ({
          name: loop.name, serial: loop.serial, gain: loop.gain.gain.value, retiring: loop.retiring,
        })),
        loading: [...this.loading.keys()], loops: [...this.loops.keys()],
        voices: this.voices.size, maxVoices: this.maxVoices,
        oceanLevel: OCEAN_LEVEL, oceanSourceGain: this.loops.get('ocean')?.gain.gain.value ?? null,
        sampleRate: this.context?.sampleRate || null,
        compressorReduction: this.compressor?.reduction || 0,
        played: {...this.played}, impactCounts: {...this.impactCounts}, recentEffects: this.recentEffects.map(effect => ({...effect})), errors: [...this.errors],
      };
    }

    destroy() {
      if (this.destroyed) return;
      this.destroyed = true;
      document.removeEventListener('pointerdown', this._onGesture);
      document.removeEventListener('keydown', this._onGesture);
      document.removeEventListener('visibilitychange', this._onVisibility);
      clearTimeout(this.suspendTimer); clearTimeout(this.duckTimer);
      for (const voice of [...this.voices]) this._stopVoice(voice, 0.03);
      for (const loop of [...this.loops.values()]) this._disposeLoop(loop);
      this.loops.clear(); this.buffers.clear();
      if (this.context && this.context.state !== 'closed') void this.context.close().catch(() => {});
    }
  }
  AbyssAudio.DEFAULTS = DEFAULTS;
  window.AbyssAudio = AbyssAudio;
})();
