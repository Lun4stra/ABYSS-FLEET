'use strict';
(() => {
  // Count actual visible review time. A hidden tab, modal or unfinished impact
  // never consumes the mandatory ten seconds of the revealed battlefield.
  class FleetFinalReview {
    constructor(duration = 10000) { this.duration = duration; this.reset(); }
    reset() { this.roomId = null; this.stage = 'idle'; this.elapsed = 0; this.last = null; this.wasVisible = false; }
    prepare(roomId) {
      if (this.roomId === roomId) return;
      this.reset(); this.roomId = roomId; this.stage = 'waiting';
    }
    update({now, visible, effectsPending}) {
      if (this.stage === 'idle' || this.stage === 'complete') return this.snapshot;
      let started = false, completed = false;
      if (this.stage === 'waiting' && visible && !effectsPending) {
        this.stage = 'revealing'; this.last = now; this.wasVisible = true; started = true;
      } else if (this.stage === 'revealing') {
        if (visible && this.wasVisible && this.last !== null) this.elapsed += Math.min(250, Math.max(0, now - this.last));
        this.last = now; this.wasVisible = visible;
        if (this.elapsed >= this.duration) { this.elapsed = this.duration; this.stage = 'complete'; completed = true; }
      }
      return {...this.snapshot, started, completed};
    }
    get blocking() { return this.stage === 'waiting' || this.stage === 'revealing'; }
    get snapshot() { return {roomId: this.roomId, stage: this.stage, elapsedMs: this.elapsed,
      remainingMs: Math.max(0, this.duration - this.elapsed), seconds: Math.ceil(Math.max(0, this.duration - this.elapsed) / 1000)}; }
  }
  globalThis.FleetFinalReview = FleetFinalReview;
})();
