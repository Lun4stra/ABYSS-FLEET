'use strict';
/* Fleet placement in the existing tactical grid. No server state is changed here. */
(() => {
  const CELL = 32, SIZE = CELL * 10, HALF_PI = Math.PI / 2;
  const LENGTHS = Object.freeze([4, 3, 3, 2, 2, 2, 1, 1, 1, 1]);
  const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));
  const ease = t => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
  const copy = ships => ships.map(cells => [...cells]);

  // The ten palette slots retain their identities when the server stores only
  // the ships already placed. A missing cruiser must not become a destroyer.
  function slotsFrom(ships = []) {
    if (!Array.isArray(ships)) throw new Error('Некорректная расстановка кораблей.');
    const result = LENGTHS.map(() => []), occupied = new Set();
    const explicit = ships.length === LENGTHS.length && ships.some(s => !(s.cells || s).length);
    ships.forEach((value, position) => {
      const cells = value.cells || value;
      if (!Array.isArray(cells) || cells.some(c => !Number.isInteger(c) || c < 0 || c >= 100)) throw new Error('Некорректная расстановка кораблей.');
      if (!cells.length) return;
      const slot = Number.isInteger(value.index) ? value.index : explicit ? position : LENGTHS.findIndex((length, i) => length === cells.length && !occupied.has(i));
      if (slot < 0 || cells.length !== LENGTHS[slot]) throw new Error('Некорректный состав флота.');
      result[slot] = [...cells]; occupied.add(slot);
    });
    return result;
  }
  function describeSlots(ships) {
    return LENGTHS.map((length, index) => ({id: 'ship-' + index, index, length,
      cells: [...(ships[index] || [])], placed: !!ships[index]?.length}));
  }
  function drawFleetPalette(root, slotsOrShips = []) {
    if (!root) return [];
    const slots = slotsOrShips.length === LENGTHS.length && slotsOrShips[0]?.length && 'placed' in slotsOrShips[0]
      ? slotsOrShips : describeSlots(slotsFrom(slotsOrShips));
    root.querySelectorAll('[data-ship-index], [data-ship]').forEach(element => {
      const index = Number(element.dataset.shipIndex ?? element.dataset.ship), slot = slots[index];
      if (!slot) return;
      element.dataset.shipIndex = String(index); element.dataset.placed = String(slot.placed);
      let canvas = element.querySelector('canvas[data-ship-model], canvas');
      if (!canvas) { canvas = document.createElement('canvas'); canvas.dataset.shipModel = ''; canvas.setAttribute('aria-hidden', 'true'); element.insertBefore(canvas, element.querySelector('small')); }
      canvas.classList.add('fleet-model-preview');
      const width = canvas.clientWidth || 126, height = canvas.clientHeight || 38, dpr = Math.min(devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
      const c = canvas.getContext('2d'), sprite = window.NavalModels3D?.getShip(slot.length, false, 0, dpr * 1.5);
      c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, width, height);
      if (sprite) {
        const scale = Math.min((width - 4) / (slot.length * CELL + 16), (height - 2) / 48);
        c.save(); c.translate(width / 2, height / 2); c.rotate(-HALF_PI); c.scale(scale, scale);
        c.drawImage(sprite, -24, -(slot.length * CELL + 16) / 2, 48, slot.length * CELL + 16); c.restore();
      }
      canvas.dataset.model = 'ship-' + slot.length; canvas.dataset.renderer = '3d';
    });
    return slots;
  }

  function geometry(cells) {
    const ordered = [...cells].sort((a, b) => a - b);
    return {x: ordered[0] % 10, y: Math.floor(ordered[0] / 10),
      horizontal: ordered.length > 1 && ordered[1] === ordered[0] + 1,
      length: ordered.length};
  }
  function makeCandidate(ships, index, x, y, horizontal) {
    const length = LENGTHS[index], points = [];
    for (let i = 0; i < length; i++) points.push({x: x + (horizontal ? i : 0), y: y + (horizontal ? 0 : i)});
    const cells = points.map(p => p.y * 10 + p.x);
    let code = 'valid', reason = 'Отпустите корабль, чтобы поставить его.';
    if (points.some(p => p.x < 0 || p.x >= 10 || p.y < 0 || p.y >= 10)) {
      code = 'outside'; reason = 'Корабль выходит за границы поля.';
    } else {
      const others = ships.flatMap((s, i) => i === index ? [] : s);
      if (cells.some(cell => others.includes(cell))) {
        code = 'overlap'; reason = 'Место занято другим кораблём.';
      } else if (points.some(p => others.some(cell => Math.abs(p.x - cell % 10) <= 1 && Math.abs(p.y - Math.floor(cell / 10)) <= 1))) {
        code = 'touching'; reason = 'Оставьте одну свободную клетку между кораблями, в том числе по диагонали.';
      }
    }
    return {index, x, y, horizontal, length, cells, valid: code === 'valid', code, reason};
  }

  class FleetDeployment {
    constructor(options) {
      if (!options?.board || !options?.canvas) throw new Error('Для расстановки нужны поле и canvas.');
      this.board = options.board; this.canvas = options.canvas;
      this.ctx = this.canvas.getContext('2d');
      this.options = options; this.statusElement = options.statusElement || null;
      this.ships = slotsFrom(options.slots || options.ships || []);
      this.orientations = this.ships.map(s => s.length ? geometry(s).horizontal : true);
      this.enabled = options.enabled !== false;
      this.selectedIndex = clamp(Number(options.selectedIndex) || 0, 0, this.ships.length - 1);
      this.drag = null; this.motion = null; this.feedback = null; this.preview = null;
      this.hoverIndex = -1; this.frames = 0; this.raf = null; this.dead = false;
      this.suppressClickUntil = 0; this.status = null; this.lastStatusKey = '';
      this.reduced=false;
      this.frame=this.board.closest('.deployment-frame') || this.board;
      this.yaw=0;this.pitch=1.15;this.orbitEnabled=false;this.updateProjection();
      this.abort = new AbortController(); this.board.classList.add('fleet-placement-board');
      this.board.dataset.placementEnabled = String(this.enabled);
      this.canvas.classList.add('fleet-placement-canvas');
      this.bind(); this.bindPalette(options.paletteRoot || options.palette);
      this.resizeObserver = new ResizeObserver(() => this.resize());
      this.resizeObserver.observe(this.board); this.resize();
      this.publish(this.enabled ? 'idle' : 'disabled', this.enabled ? 'Зажмите корабль и перетащите. R - плавный поворот.' : 'Флот готов. Отмените готовность, чтобы изменить расстановку.');
    }

    getShips() { return copy(this.ships.filter(s => s.length)); }
    getSlots() { return describeSlots(this.ships); }
    isComplete() { return this.ships.every((s, i) => s.length === LENGTHS[i]); }
    get complete() { return this.isComplete(); }
    changed(kind, index = null) {
      this.renderPalette();
      this.options.onChange?.(this.getShips(), {kind, index, slots: this.getSlots(), complete: this.isComplete()});
    }
    clear() {
      if (!this.enabled || !this.begin()) return false;
      this.cancel(false); this.ships = LENGTHS.map(() => []); this.orientations = LENGTHS.map(() => true); this.hoverIndex = -1;
      this.changed('clear'); this.publish('cleared', 'Поле очищено. Перетащите корабли из состава флота.');
      this.setCursor(); this.requestDraw(); return true;
    }
    setShips(ships) {
      this.cancel(false); this.ships = slotsFrom(ships);
      this.orientations = this.ships.map(s => s.length ? geometry(s).horizontal : true);
      this.selectedIndex = clamp(this.selectedIndex, 0, this.ships.length - 1);
      this.preview = null; this.feedback = null; this.renderPalette(); this.requestDraw();
    }
    setEnabled(enabled) {
      if (this.enabled === !!enabled) return;
      if (!enabled) this.cancel(false);
      this.enabled = !!enabled; this.board.dataset.placementEnabled = String(this.enabled);
      this.publish(this.enabled ? 'idle' : 'disabled', this.enabled ? 'Зажмите корабль и перетащите. R - плавный поворот.' : 'Флот готов. Отмените готовность, чтобы изменить расстановку.');
      this.renderPalette(); this.setCursor(); this.requestDraw();
    }
    select(index) {
      index = Number(index);
      if (!Number.isInteger(index) || index < 0 || index >= this.ships.length || this.drag) return false;
      this.finishMotion(); this.selectedIndex = index; this.preview = null; this.feedback = null;
      this.options.onSelect?.(index); this.renderPalette(); this.requestDraw();
      if (this.enabled) this.publish('selected', this.ships[index].length ? 'Корабль выделен на поле. Перемещайте его за корпус. R - поворот.' : 'Перетащите корабль из состава флота на поле. R - поворот.');
      return true;
    }
    resize() {
      const rect = this.board.getBoundingClientRect();
      this.cssWidth = this.board.clientWidth || rect.width || SIZE;
      this.cssHeight = this.board.clientHeight || rect.height || SIZE;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.canvas.width = Math.max(1, Math.round(this.cssWidth * this.dpr));
      this.canvas.height = Math.max(1, Math.round(this.cssHeight * this.dpr));
      this.renderPalette(); this.requestDraw();
    }
    updateProjection(){
      const sin=Math.sin(this.yaw),cos=Math.cos(this.yaw),pitch=Math.sin(this.pitch);
      // Fit the rotated square inside its original layout footprint.
      this.fitScale=1/(Math.abs(sin)+Math.abs(cos));
      this.projection=new DOMMatrix([cos,sin*pitch,-sin,cos*pitch,0,0]).scale(this.fitScale);
      this.inverse=this.projection.inverse();
      this.frame.style.transform=this.projection.toString();
      this.frame.style.setProperty('--axis-transform',this.inverse.toString());
      const gap=(this.board.clientWidth || 320)/10;
      for(const [selector,spacing] of [['.axis-top',Math.hypot(this.projection.a,this.projection.b)],['.axis-left',Math.hypot(this.projection.c,this.projection.d)]]){
        const step=Math.max(1,Math.ceil(13/(gap*spacing)));
        this.frame.querySelectorAll(selector+' span').forEach((label,i)=>{label.style.visibility=i%step?'hidden':'visible';});
      }
    }
    screenCenter(){
      const r=this.board.getBoundingClientRect();
      return {x:r.left+r.width/2,y:r.top+r.height/2};
    }
    position(event){
      const center=this.screenCenter(),scale=this.cssWidth/SIZE;
      const p=this.inverse.transformPoint({x:event.clientX-center.x,y:event.clientY-center.y});
      return {x:SIZE/2+p.x/scale,y:SIZE/2+p.y/scale};
    }
    changeView(yaw,pitch){
      this.yaw=yaw%(2*Math.PI);this.pitch=clamp(pitch,.15,Math.PI/2);
      this.updateProjection();this.requestDraw();
    }
    shipAt(point) {
      if (point.x < 0 || point.y < 0 || point.x >= SIZE || point.y >= SIZE) return -1;
      const cell = Math.floor(point.y / CELL) * 10 + Math.floor(point.x / CELL);
      return this.ships.findIndex(s => s.includes(cell));
    }
    setCursor() {
      this.board.style.cursor = this.enabled && (this.drag || this.hoverIndex >= 0) ? 'var(--game-pointer, pointer)' : 'var(--game-cursor, default)';
    }
    publish(kind, message, candidate = null) {
      const status = {kind, message, valid: candidate ? candidate.valid : null,
        reason: candidate?.reason || '', code: candidate?.code || kind,
        index: this.selectedIndex, cells: candidate ? [...candidate.cells] : [],
        busy: !!(this.drag || this.motion), dragging: !!this.drag, complete: this.isComplete(), placed: this.getShips().length, required: LENGTHS.length};
      this.status = status;
      const key = JSON.stringify(status);
      if (key === this.lastStatusKey) return;
      this.lastStatusKey = key;
      if (this.statusElement) {
        this.statusElement.textContent = message;
        this.statusElement.dataset.state = candidate?.valid === false ? 'invalid' : kind;
        this.statusElement.setAttribute('role', 'status');
        this.statusElement.setAttribute('aria-live', 'polite');
      }
      this.options.onStatus?.({...status, cells: [...status.cells]});
    }
    begin() {
      if (!this.enabled || this.dead) return false;
      this.options.onBegin?.();
      return this.enabled && !this.dead;
    }
    renderPalette() {
      if (!this.paletteRoot) return;
      drawFleetPalette(this.paletteRoot, this.getSlots());
      this.paletteRoot.querySelectorAll('[data-ship-index]').forEach(button => {
        const index = Number(button.dataset.shipIndex);
        button.classList.toggle('selected', index === this.selectedIndex);
        button.setAttribute('aria-pressed', String(index === this.selectedIndex));
        button.dataset.available = String(!this.ships[index]?.length);
        button.title = this.ships[index]?.length ? 'Выбрать корабль на поле. Перемещайте его за корпус.' : 'Перетащить корабль на поле.';
        button.disabled = !this.enabled;
      });
    }
    bindPalette(root) {
      if (!root || this.paletteRoot === root) return;
      this.paletteAbort?.abort(); this.paletteAbort = new AbortController(); this.paletteRoot = root;
      const options = {signal: this.paletteAbort.signal};
      root.addEventListener('pointerdown', event => {
        const button = event.target.closest('[data-ship-index], [data-ship]');
        if (!button || !root.contains(button)) return;
        const index = Number(button.dataset.shipIndex ?? button.dataset.ship);
        if (!Number.isInteger(index) || index < 0 || index >= LENGTHS.length) return;
        this.startDrag(event, index, true, button);
      }, options);
      root.addEventListener('click', event => {
        if (performance.now() < this.suppressClickUntil || this.drag) { event.preventDefault(); event.stopImmediatePropagation(); }
        else if (event.detail === 0 && this.enabled && !document.querySelector('.modal-backdrop')) {
          const button = event.target.closest('[data-ship-index], [data-ship]');
          if (button && root.contains(button)) this.select(Number(button.dataset.shipIndex ?? button.dataset.ship));
        }
      }, {...options, capture: true});
      this.renderPalette();
    }
    startDrag(event, index, fromPalette = false, captureOwner = this.board) {
      if (!this.enabled || event.button > 0 || this.drag || document.querySelector('.modal-backdrop')) return;
      event.preventDefault(); event.stopPropagation();
      // The palette is a selector for hulls already on the grid, not a second
      // source from which they can be picked up. Only an unplaced slot creates
      // a model under the pointer. Existing hulls keep their actual grab point.
      if (fromPalette && this.ships[index]?.length) { this.select(index); return; }
      this.finishMotion();
      if (!this.begin()) return;
      const point = this.position(event), original = [...this.ships[index]], shape = original.length ? geometry(original) : null;
      const horizontal = shape?.horizontal ?? this.orientations[index];
      const segment = !fromPalette && shape ? horizontal ? Math.floor(point.x / CELL) - shape.x : Math.floor(point.y / CELL) - shape.y : 0;
      const pivot = fromPalette ? {...point} : {x: (shape.x + (horizontal ? segment : 0) + .5) * CELL,
        y: (shape.y + (horizontal ? 0 : segment) + .5) * CELL};
      this.selectedIndex = index; this.options.onSelect?.(index);
      this.drag = {pointerId: event.pointerId, pointerType: event.pointerType, index, original, originalShape: shape,
        fromPalette, segment, offset: {x: point.x - pivot.x, y: point.y - pivot.y}, pivot,
        horizontal, angle: horizontal ? -HALF_PI : 0, tween: null,
        startedAt: performance.now(), startPoint: point, moved: false};
      this.captureOwner = captureOwner;
      this.feedback = null; this.updatePreview(); this.renderPalette();
      try { captureOwner.setPointerCapture(event.pointerId); } catch {}
      this.board.dataset.dragging = 'true'; this.setCursor(); this.requestDraw();
    }
    bind() {
      const signal = this.abort.signal, options = {signal};
      const toggle=document.querySelector('#placement-camera');
      toggle?.addEventListener('click',()=>{
        this.orbitEnabled=!this.orbitEnabled;toggle.setAttribute('aria-pressed',String(this.orbitEnabled));
        toggle.textContent=this.orbitEnabled?'3D · ОБЗОР':'2D';
        this.changeView(this.orbitEnabled?-.18:0,this.orbitEnabled?.49:1.15);
      },options);
      this.board.addEventListener('contextmenu',event=>event.preventDefault(),options);
      this.board.addEventListener('pointerdown', event => {
        if(this.orbitEnabled && !this.drag && (event.button===2 || event.button===1 || (event.pointerType==='touch' && this.shipAt(this.position(event))<0))){
          event.preventDefault();this.orbitDrag={id:event.pointerId,x:event.clientX,y:event.clientY};
          this.board.setPointerCapture(event.pointerId);return;
        }
        const point = this.position(event), index = this.shipAt(point);
        if (index < 0) return;
        this.startDrag(event, index);
      }, options);
      this.board.addEventListener('pointermove', event => {
        const drag=this.orbitDrag;
        if(drag?.id===event.pointerId){
          this.changeView(this.yaw+(event.clientX-drag.x)*.008,this.pitch+(event.clientY-drag.y)*.007);
          drag.x=event.clientX;drag.y=event.clientY;return;
        }
        if (!this.enabled || this.drag) return;
        const point = this.position(event);
        const hover = this.shipAt(point);
        if (hover !== this.hoverIndex) { this.hoverIndex = hover; this.setCursor(); this.requestDraw(); }
      }, {...options, passive: false});
      document.addEventListener('pointermove', event => {
        if (this.drag?.pointerId !== event.pointerId) return;
        event.preventDefault();
        const d = this.drag, point = this.position(event);
        d.pivot = {x: point.x - d.offset.x, y: point.y - d.offset.y};
        d.moved ||= Math.hypot(point.x - d.startPoint.x, point.y - d.startPoint.y) > 2;
        this.updatePreview(); this.requestDraw();
      }, {...options, passive: false});
      this.board.addEventListener('lostpointercapture',()=>{this.orbitDrag=null;},options);
      document.addEventListener('pointerup', event => {
        if (this.drag?.pointerId !== event.pointerId) return;
        event.preventDefault(); event.stopPropagation();
        // A final pointermove can be coalesced on a touch device. The release
        // coordinate is authoritative for the preview and the committed cells.
        const point = this.position(event), d = this.drag;
        d.pivot = {x: point.x - d.offset.x, y: point.y - d.offset.y};
        this.updatePreview(); this.drop();
      }, options);
      document.addEventListener('pointercancel', event => {
        if (this.drag?.pointerId === event.pointerId) this.cancel(true);
      }, options);
      document.addEventListener('lostpointercapture', event => {
        if (this.drag?.pointerId === event.pointerId) this.cancel(true);
      }, options);
      this.board.addEventListener('pointerleave', () => {
        if (!this.drag) { this.hoverIndex = -1; this.setCursor(); this.requestDraw(); }
      }, options);
      this.board.addEventListener('click', event => {
        if (performance.now() < this.suppressClickUntil || this.drag) {
          event.preventDefault(); event.stopImmediatePropagation();
        }
      }, {...options, capture: true});
      document.addEventListener('keydown', event => {
        if (!this.enabled || !this.board.isConnected || ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target.tagName) || event.target.isContentEditable || document.querySelector('.modal-backdrop')) return;
        if (event.code === 'KeyR' || event.key?.toLowerCase() === 'r') {
          if (!event.repeat) this.rotate();
          event.preventDefault();
        } else if (event.key === 'Escape' && (this.drag || this.motion || this.preview)) {
          this.cancel(true); event.preventDefault(); event.stopPropagation();
        }
      }, options);
      window.addEventListener('blur', () => this.cancel(true), options);
      document.addEventListener('visibilitychange', () => { if (document.hidden) this.cancel(false); }, options);
    }
    releasePointer(pointerId) {
      try { if (this.captureOwner?.hasPointerCapture(pointerId)) this.captureOwner.releasePointerCapture(pointerId); } catch {}
      this.captureOwner = null;
      this.ghostCanvas?.remove(); this.ghostCanvas = null;
      delete this.board.dataset.dragging;
      this.suppressClickUntil = performance.now() + 350;
    }
    updatePreview() {
      const d = this.drag;
      if (!d) return;
      const grabX = Math.floor(d.pivot.x / CELL), grabY = Math.floor(d.pivot.y / CELL);
      const x = grabX - (d.horizontal ? d.segment : 0), y = grabY - (d.horizontal ? 0 : d.segment);
      this.preview = makeCandidate(this.ships, d.index, x, y, d.horizontal);
      this.publish(this.preview.valid ? 'drag' : 'invalid', this.preview.reason, this.preview);
    }
    currentAngle(time = performance.now()) {
      const d = this.drag;
      if (!d) return null;
      if (!d.tween) return d.angle;
      const progress = clamp((time - d.tween.startedAt) / d.tween.durationMs, 0, 1);
      const angle = d.tween.from + (d.tween.to - d.tween.from) * ease(progress);
      return angle;
    }
    rotate() {
      if (!this.enabled || this.dead || document.querySelector('.modal-backdrop')) return false;
      const index = this.drag ? this.drag.index : this.selectedIndex;
      if (LENGTHS[index] === 1) {
        this.publish('selected', 'Однопалубный корабль занимает одну клетку. Поворот не требуется.');
        return false;
      }
      if (this.drag) {
        const d = this.drag, from = this.currentAngle();
        d.horizontal = !d.horizontal;
        d.angle = d.horizontal ? -HALF_PI : 0;
        d.tween = {from, to: d.angle, startedAt: performance.now(), durationMs: this.reduced ? 90 : 220};
        this.updatePreview(); this.requestDraw();
        return true;
      }
      if (!this.ships[index].length) {
        this.orientations[index] = !this.orientations[index];
        this.publish('selected', this.orientations[index] ? 'Корабль будет поставлен горизонтально.' : 'Корабль будет поставлен вертикально.');
        return true;
      }
      this.finishMotion();
      if (!this.begin()) return false;
      const old = geometry(this.ships[index]);
      const candidate = makeCandidate(this.ships, index, old.x, old.y, !old.horizontal);
      this.preview = candidate; this.feedback = null;
      const from = old.horizontal ? -HALF_PI : 0, to = candidate.horizontal ? -HALF_PI : 0;
      const pivot = {x: (old.x + .5) * CELL, y: (old.y + .5) * CELL};
      if (candidate.valid) {
        this.ships[index] = [...candidate.cells];
        this.motion = {index, segment: 0, fromPivot: pivot, toPivot: pivot, from, to,
          startedAt: performance.now(), durationMs: this.reduced ? 90 : 220,
          finalMessage: 'Поворот выполнен. Сохраните расстановку.'};
        this.orientations[index] = candidate.horizontal; this.changed('rotate', index);
        this.publish('rotating', 'Поворот корабля...', candidate);
      } else {
        this.motion = {index, segment: 0, fromPivot: pivot, toPivot: pivot, from, to,
          startedAt: performance.now(), durationMs: this.reduced ? 90 : 220,
          returnTo: {pivot, angle: from}, finalMessage: candidate.reason};
        this.publish('invalid', candidate.reason, candidate);
      }
      this.requestDraw(); return candidate.valid;
    }
    drop() {
      const d = this.drag;
      if (!d) return;
      const candidate = this.preview, angle = this.currentAngle();
      this.drag = null; this.releasePointer(d.pointerId);
      const shape = candidate.valid ? candidate : d.originalShape;
      if (!shape) {
        this.motion = null; this.preview = null;
        this.feedback = {candidate: {...candidate}, until: performance.now() + 1100};
        this.publish('invalid', candidate.reason, candidate); this.renderPalette(); this.setCursor(); this.requestDraw(); return;
      }
      const toPivot = {x: (shape.x + (shape.horizontal ? d.segment : 0) + .5) * CELL,
        y: (shape.y + (shape.horizontal ? 0 : d.segment) + .5) * CELL};
      const changed = candidate.valid && candidate.cells.join(',') !== d.original.join(',');
      if (candidate.valid) { this.ships[d.index] = [...candidate.cells]; this.orientations[d.index] = candidate.horizontal; }
      this.motion = {index: d.index, segment: d.segment, fromPivot: {...d.pivot}, toPivot,
        from: angle, to: shape.horizontal ? -HALF_PI : 0, startedAt: performance.now(),
        durationMs: this.reduced ? 70 : candidate.valid ? 110 : 200,
        finalMessage: candidate.valid ? changed ? 'Корабль установлен. Сохраните расстановку.' : 'Зажмите корабль и перетащите. R - поворот.' : candidate.reason};
      if (!candidate.valid) this.feedback = {candidate: {...candidate}, until: performance.now() + 1100};
      if (changed) this.changed(d.original.length ? 'move' : 'place', d.index);
      this.publish(candidate.valid ? 'settling' : 'invalid', this.motion.finalMessage, candidate);
      this.setCursor(); this.requestDraw();
    }
    cancel(animate = true) {
      if (!this.drag && !this.motion && !this.preview) return;
      const d = this.drag, angle = d ? this.currentAngle() : 0;
      this.drag = null; this.feedback = null; this.preview = null;
      if (d) {
        this.releasePointer(d.pointerId);
        const g = d.originalShape;
        this.motion = animate && g ? {index: d.index, segment: d.segment,
          fromPivot: {...d.pivot}, toPivot: {x: (g.x + (g.horizontal ? d.segment : 0) + .5) * CELL,
            y: (g.y + (g.horizontal ? 0 : d.segment) + .5) * CELL},
          from: angle, to: g.horizontal ? -HALF_PI : 0, startedAt: performance.now(),
          durationMs: this.reduced ? 70 : 180, finalMessage: 'Перемещение отменено.'} : null;
      } else this.motion = null;
      this.publish('cancelled', 'Перемещение отменено.'); this.setCursor(); this.requestDraw();
    }
    finishMotion() {
      if (!this.motion) return;
      this.motion = null; this.preview = null; this.feedback = null;
    }
    drawHull(index, pivot, angle, segment = 0, alpha = 1, context = this.ctx) {
      const length = LENGTHS[index];
      const view=NavalModels3D.getShipView(length,false,0,this.yaw+angle,this.pitch,this.canvas.width/SIZE);
      const c=context,offset=12+segment*CELL;
      const dx=Math.sin(angle)*offset,dy=-Math.cos(angle)*offset;
      c.save();c.globalAlpha=alpha;c.translate(pivot.x,pivot.y);
      if(c===this.ctx){
        c.translate(dx,dy);
        const m=this.inverse;c.transform(m.a,m.b,m.c,m.d,0,0);
      }else{
        const projected=this.projection.transformPoint({x:dx,y:dy});c.translate(projected.x,projected.y);
      }
      c.scale(this.fitScale,this.fitScale);c.drawImage(view.image,-view.anchorX,-view.anchorY,view.width,view.height);c.restore();
    }
    drawDragModel(time) {
      const d = this.drag; if (!d) return;
      if (!this.ghostCanvas) {
        this.ghostCanvas = document.createElement('canvas'); this.ghostCanvas.className = 'fleet-drag-model';
        this.ghostCanvas.setAttribute('aria-hidden', 'true'); document.body.appendChild(this.ghostCanvas);
      }
      const canvas = this.ghostCanvas, scale = this.cssWidth / SIZE;
      const extent = LENGTHS[d.index] * CELL * 2 + 64, pixels = extent * scale, dpr = this.dpr;
      const width = Math.ceil(pixels * dpr);
      if (canvas.width !== width) canvas.width = canvas.height = width;
      canvas.style.width = canvas.style.height = pixels + 'px';
      const center=this.screenCenter(),p=this.projection.transformPoint({x:(d.pivot.x-SIZE/2)*scale,y:(d.pivot.y-SIZE/2)*scale});
      canvas.style.left = center.x+p.x - pixels/2 + 'px';
      canvas.style.top = center.y+p.y - pixels/2 + 'px';
      const context = canvas.getContext('2d'); context.setTransform(dpr * scale, 0, 0, dpr * scale, 0, 0);
      context.clearRect(0, 0, extent, extent);
      this.drawHull(d.index, {x: extent / 2, y: extent / 2}, this.currentAngle(time), d.segment, .94, context);
    }
    outline(candidate, color, fill = false, dashed = false) {
      if (!candidate) return;
      const c = this.ctx, width = (candidate.horizontal ? candidate.length : 1) * CELL;
      const height = (candidate.horizontal ? 1 : candidate.length) * CELL;
      c.save(); c.strokeStyle = color; c.lineWidth = 1.25 * SIZE / this.cssWidth;
      if (dashed) c.setLineDash([4, 4]);
      if (fill) { c.fillStyle = candidate.valid ? 'rgba(125,215,193,.07)' : 'rgba(225,119,97,.10)'; c.fillRect(candidate.x * CELL, candidate.y * CELL, width, height); }
      c.strokeRect(candidate.x * CELL + .8, candidate.y * CELL + .8, width - 1.6, height - 1.6);
      c.restore();
    }
    requestDraw() {
      if (this.dead || this.raf !== null) return;
      this.raf = requestAnimationFrame(time => { this.raf = null; this.draw(time); });
    }
    draw(time) {
      if (this.dead) return;
      this.frames++;
      const c = this.ctx; c.setTransform(this.canvas.width / SIZE, 0, 0, this.canvas.height / SIZE, 0, 0);
      c.clearRect(0, 0, SIZE, SIZE);
      const activeIndex = this.drag?.index ?? this.motion?.index ?? -1;
      for (let index = 0; index < this.ships.length; index++) {
        if (index === activeIndex || !this.ships[index].length) continue;
        const shape = geometry(this.ships[index]);
        this.drawHull(index, {x: (shape.x + .5) * CELL, y: (shape.y + .5) * CELL}, shape.horizontal ? -HALF_PI : 0);
      }
      if (this.enabled && activeIndex < 0 && this.ships[this.selectedIndex]?.length) {
        const shape = geometry(this.ships[this.selectedIndex]);
        this.outline({...shape, valid: true}, '#c3ad76');
      }
      if (this.hoverIndex >= 0 && this.enabled && activeIndex < 0 && this.hoverIndex !== this.selectedIndex) {
        this.outline({...geometry(this.ships[this.hoverIndex]), valid: true}, '#6e9a9d');
      }
      if (this.drag) {
        const d = this.drag;
        if (d.originalShape) this.outline({...d.originalShape, valid: true}, 'rgba(130,168,173,.34)', false, true);
        this.outline(this.preview, this.preview.valid ? '#92d8c6' : '#f09c87', true);
        this.drawDragModel(time);
        if (d.tween && time < d.tween.startedAt + d.tween.durationMs) this.requestDraw();
        else d.tween = null;
      } else if (this.motion) {
        const m = this.motion, progress = clamp((time - m.startedAt) / m.durationMs, 0, 1), value = ease(progress);
        const pivot = {x: m.fromPivot.x + (m.toPivot.x - m.fromPivot.x) * value,
          y: m.fromPivot.y + (m.toPivot.y - m.fromPivot.y) * value};
        if (this.preview) this.outline(this.preview, this.preview.valid ? '#92d8c6' : '#f09c87', true);
        this.drawHull(m.index, pivot, m.from + (m.to - m.from) * value, m.segment);
        if (progress >= 1) {
          if (m.returnTo) {
            this.motion = {...m, from: m.to, to: m.returnTo.angle, fromPivot: {...m.toPivot},
              toPivot: {...m.returnTo.pivot}, returnTo: null, startedAt: time, durationMs: this.reduced ? 70 : 180};
            this.feedback = {candidate: {...this.preview}, until: time + 1100};
          } else {
            const failed = this.preview?.valid === false;
            this.motion = null; this.preview = null;
            this.publish(failed ? 'invalid' : 'committed', m.finalMessage, failed ? this.feedback?.candidate : null);
          }
        }
        this.requestDraw();
      }
      if (this.feedback && !this.drag && !this.motion) {
        if (time < this.feedback.until) { this.outline(this.feedback.candidate, '#e99a86', false, true); this.requestDraw(); }
        else this.feedback = null;
      }
    }
    get snapshot() {
      const now = performance.now(), tween = this.drag?.tween || this.motion;
      const animation = tween ? {from: tween.from, to: tween.to,
        progress: clamp((now - tween.startedAt) / tween.durationMs, 0, 1),
        angle: tween.from + (tween.to - tween.from) * ease((now - tween.startedAt) / tween.durationMs),
        durationMs: tween.durationMs} : null;
      const preview = this.preview || this.feedback?.candidate;
      return {enabled: this.enabled, selectedIndex: this.selectedIndex, dragging: !!this.drag,
        busy: !!(this.drag || this.motion), ships: this.getShips(), slots: this.getSlots(), complete: this.isComplete(),
        placed: this.getShips().length, required: LENGTHS.length, fromPalette: !!this.drag?.fromPalette,
        preview: preview ? {...preview, cells: [...preview.cells]} : null, animation,
        status: this.status ? {...this.status, cells: [...this.status.cells]} : null,
        renderedFrames: this.frames, pointerId: this.drag?.pointerId ?? null,
        renderSize: {width: this.canvas.width, height: this.canvas.height},
        pivot: this.drag ? {...this.drag.pivot} : null};
    }
    destroy() {
      this.cancel(false); this.dead = true; this.abort.abort();
      this.paletteAbort?.abort();
      this.ghostCanvas?.remove();
      this.resizeObserver.disconnect(); if (this.raf !== null) cancelAnimationFrame(this.raf);
      this.frame.style.transform='';this.raf = null; this.board.classList.remove('fleet-placement-board');
      delete this.board.dataset.placementEnabled; delete this.board.dataset.dragging;
      this.board.style.cursor = ''; this.canvas.classList.remove('fleet-placement-canvas');
    }
  }
  FleetDeployment.lengths = LENGTHS;
  window.FleetDeployment = FleetDeployment;
  window.drawFleetPalette = drawFleetPalette;
})();
