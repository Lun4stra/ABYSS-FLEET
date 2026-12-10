'use strict';
(() => {
    const TAU = Math.PI * 2, SIZE = 320, CELL = 32, TORPEDO_SPEED = 220;
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    const mix = (a, b, t) => a + (b - a) * t;
    const hash = n => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
    const rgba = (r, g, b, a) => 'rgba(' + r + ',' + g + ',' + b + ',' + a + ')';
    function path(ctx, points, close = false) { ctx.beginPath(); points.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])); if (close)
        ctx.closePath(); }
    function circle(ctx, x, y, r, fill) { if (r <= 0)
        return; ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fillStyle = fill; ctx.fill(); }
    function line(ctx, x1, y1, x2, y2, color, width = 1) { ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke(); }
    function footprint(key, x, y) { if (key === 'jammer')
        return []; if (key === 'torpedo')
        return Array.from({ length: 10 }, (_, i) => y * 10 + i); if (key === 'fighter') {
        const left = clamp(x - 2, 0, 4), top = clamp(y, 0, 8);
        return Array.from({ length: 12 }, (_, i) => (top + Math.floor(i / 6)) * 10 + left + i % 6);
    } const r = key === 'nuke' ? 2 : ['radar', 'bomber', 'improved'].includes(key) ? 1 : 0, cells = []; for (let dy = -r; dy <= r; dy++)
        for (let dx = -r; dx <= r; dx++) {
            if (key === 'improved' && Math.abs(dx) + Math.abs(dy) > 1)
                continue;
            const xx = x + dx, yy = y + dy;
            if (xx >= 0 && xx < 10 && yy >= 0 && yy < 10)
                cells.push(yy * 10 + xx);
        } return cells; }
    const GUNS = ['cannon', 'improved', 'multishot'];
    const FIGHTER_GUN = { x: 45, y: 2.4, scale: .8 };
    const DEFENSE = ['mine', 'aa', 'decoy', 'jammer'];
    const RESOLVED = ['hit', 'sunk', 'water', 'cleared_water'];
    const playerColor = value => /^#[0-9a-f]{6}$/i.test(value || '') ? value : (window.AbyssCursor?.DEFAULT_COLOR || '#61e5c4');
    class BattleScene {
        constructor(canvas, callbacks = {}) {
            this.canvas = canvas;
            this.ctx = canvas.getContext('2d', { alpha: false });
            this.cb = callbacks;
            this.state = null;
            this.boards = [];
            this.camera = { x: 0, y: 0, scale: 1 };
            this.focusId = null;
            this.hover = null;
            this.selected = null;
            this.weapon = 'cannon';
            this.effects = [];
            this.particles = [];
            this.ripples = [];
            this.blasts = [];
            this.hullCache = new Map();
            this.frameFires = [];
            this.frames = 0;
            this.fps = 60;
            this.reduced = false;
            this.pointerMap = new Map();
            this.lastTime = performance.now();
            this.abort = new AbortController();
            this.viewport = { x: 0, y: 0, width: 1, height: 1 };
            this.rosterKey = '';
            this.drag = null;
            this.pinch = null;
            this.space = false;
            this.dead = false;
            this.revealEnabled = false;
            this.revealStartedAt = 0;
            this.lastActionKey = '';
            this.serverClock = null;
            this.seenAnimations = new Set();
            this.viewMode='2d'; this.orbitYaw=-.34; this.orbitPitch=.56; this.routePoints = []; this.routeIndex = 0; this.multiTargets = [];
            this.teamIntents = [];
            this.remotePointers = new Map();
            this.makeSprites();
            this.registerDecoyModel();
            this.bind();
            this.resizeObserver = new ResizeObserver(() => this.resize());
            this.resizeObserver.observe(canvas);
            this.resize();
            this.tick = this.tick.bind(this);
            this.raf = requestAnimationFrame(this.tick);
        }
        resize() { const r = this.canvas.getBoundingClientRect(), had = this.viewport.width > 1, changed = Math.abs(r.width - this.viewport.width) > .5 || Math.abs(r.height - this.viewport.height) > .5; this.viewport = { x: r.x, y: r.y, width: r.width, height: r.height }; const dpr = Math.min(devicePixelRatio || 1, 2); this.canvas.width = Math.round(r.width * dpr); this.canvas.height = Math.round(r.height * dpr); this.dpr = dpr; if (changed && this.state)
            this.reflow();
        else
            this.fit(); if (had)
            this.cb.onCamera?.(); }
        reflow() {
            // Screen-sized labels need fresh margins when the HUD or orientation changes.
            // Re-anchor existing effects without changing their shared animation clock.
            const old = this.boards.map(b => ({ ...b }));
            this.layout(this.state);
            this.fit();
            const delta = id => { const before = old.find(b => b.id === id), after = this.boards.find(b => b.id === id); return before && after ? { x: after.x - before.x, y: after.y - before.y } : { x: 0, y: 0 }; };
            const move = (point, d) => { if (point) {
                point.x += d.x;
                point.y += d.y;
            } };
            for (const f of this.effects) {
                const target = delta(f.target.id), actor = delta(f.actor?.id);
                f.target = this.boards.find(b => b.id === f.target.id) || f.target;
                f.actor = this.boards.find(b => b.id === f.actor?.id) || f.actor;
                move(f.center, target);
                move(f.launch, actor);
                move(f.mineSource, actor);
                if (f.travelDuration !== undefined) {
                    f.travelStartX += target.x;
                    f.travelEndX += target.x;
                }
                if (f.flight) {
                    f.planeY += target.y;
                    f.planeAnchorX += target.x;
                    if (f.releaseX !== undefined)
                        f.releaseX += target.x;
                    if (f.key === 'fighter' && f.event.kind !== 'intercepted')
                        this.configureFighterRoute(f);
                    for (const p of f.impacts) {
                        if (f.key === 'fighter' && p.release !== undefined) {
                            const muzzle = this.fighterMuzzleAt(f, p.release, p.i);
                            p.releaseX = muzzle.x;
                            p.releaseY = muzzle.y;
                        }
                        else if (p.releaseX !== undefined)
                            p.releaseX = f.releaseX;
                    }
                }
            }
            for (const item of [...this.particles, ...this.ripples, ...this.blasts]) {
                let nearest = null, distance = Infinity;
                for (const b of old) {
                    const dx = Math.max(b.x - item.x, 0, item.x - b.x - SIZE), dy = Math.max(b.y - item.y, 0, item.y - b.y - SIZE), d = dx * dx + dy * dy;
                    if (d < distance) {
                        nearest = b;
                        distance = d;
                    }
                }
                if (nearest)
                    move(item, delta(nearest.id));
            }
        }
        destroy() { this.dead = true; cancelAnimationFrame(this.raf); this.abort.abort(); this.resizeObserver.disconnect();this.renderer3d?.dispose(); }
        setState(next, previous = null, events = []) {
            const roomChanged = this.state?.id !== next.id;
            if (!roomChanged && (next.revision < this.state.revision || next.revision === this.state.revision && Number.isFinite(next.server_time_ms) && next.server_time_ms < (this.state.server_time_ms ?? 0)))
                return;
            this.state = next;
            const rosterKey = [next.id,next.format,next.you,...next.players.map(p=>p.id+'/'+p.team_id)].join(':');
            if (roomChanged) {
                this.effects = [];
                this.particles = [];
                this.ripples = [];
                this.blasts = [];
                this.lastActionKey = '';
                this.seenAnimations.clear();
                this.serverClock = null;
                this.multiTargets = [];
                this.remotePointers.clear();
            }
            const now = performance.now(), server = next.client_server_time_ms ?? next.server_time_ms;
            if (Number.isFinite(server))
                this.serverClock = { time: server + Math.max(0, now - (next.client_received_at_ms ?? now)), at: now };
            if (roomChanged || next.phase !== 'finished') {
                this.revealEnabled = false;
                this.revealStartedAt = 0;
            }
            if (this.rosterKey !== rosterKey) {
                this.rosterKey = rosterKey;
                this.layout(next);
                this.fit();
            }
            for (const b of this.boards) {
                b.player = next.players.find(p => p.id === b.id);
                b.allied = !!b.player?.allied || b.own;
            }
            this.setTeamIntents(next.team_intents || []);
            if (!this.focusId)
                this.focusId = this.boards.find(b => !b.allied)?.id || this.boards[0]?.id;
            const pending = next.pending_action;
            const restore = roomChanged && pending ? (next.events || []).filter(event => event.animation?.action_id === pending.action_id) : [];
            for (const event of [...restore, ...events]) {
                if (['attack', 'radar', 'jammed', 'mine', 'intercepted', 'deploy', 'deployment', 'sunk_perimeter'].includes(event.kind) || event.kind === 'defense')
                    this.addEffect(event, previous);
            }
            if (this.hover)
                this.hover = { ...this.hover, ...this.cellValidity(this.hover.playerId, this.hover.index ?? this.hover.y * 10 + this.hover.x) };
            if (this.selected)
                this.selected = { ...this.selected, ...this.cellValidity(this.selected.playerId, this.selected.index ?? this.selected.y * 10 + this.selected.x) };
            this.notifyActionChange();
        }
        setRevealAll(enabled) { const next = !!enabled && this.state?.phase === 'finished' && this.state?.reveal_all === true && this.blockingDuration <= 1 && !this.state?.pending_action; if (next && !this.revealEnabled)
            this.revealStartedAt = performance.now(); this.revealEnabled = next; return next; }
        beginReveal() { return this.setRevealAll(true); }
        layout(state) {
            const own = state.players.find(p => p.id === state.you), enemies = state.players.filter(p => p.id !== state.you);
            this.boards = [];
            const width = this.viewport.width, height = this.viewport.height, gapX = 44, gapY = 128, left = 34, right = 20, top = 70, bottom = 50;
            const fitting = (cols, rows) => { const horizontal = left + right + (cols - 1) * gapX, vertical = top + bottom + (rows - 1) * gapY, screenFit = Math.min((width - horizontal) / (cols * SIZE), (height - vertical) / (rows * SIZE)); return Math.max(.055, screenFit <= 1 ? screenFit : Math.min(width / (cols * SIZE + horizontal), height / (rows * SIZE + vertical))); };
            const board = (p, x, y) => ({ id: p.id, own: p.id === state.you, allied: p.id === state.you || !!p.allied, x, y, size: SIZE, player: p });
            this.teamLayout=null;
            if(state.format==='teams'){
                const teamIds=[...new Set(state.players.map(p=>p.team_id).filter(id=>id!=null))].sort();
                if(teamIds.length===2){
                    const leftId=own?.team_id ?? teamIds[0],rightId=teamIds.find(id=>id!==leftId);
                    const sides=[leftId,rightId].map(id=>state.players.filter(p=>p.team_id===id));
                    const count=Math.max(...sides.map(side=>side.length));
                    const cols=count<=3 ? 1 : Math.ceil(Math.sqrt(count/2));
                    const rows=Math.ceil(count/cols), pitch=Math.sin(1.02);
                    const firstY=72,footer=24,rowSpace=66,colSpace=42;
                    const halfWidth=width/2;
                    const zoom=Math.max(.06,Math.min(
                        (halfWidth-58-(cols-1)*colSpace)/(cols*SIZE),
                        (height-firstY-footer-(rows-1)*rowSpace)/(rows*SIZE*pitch),2.4));
                    const fieldWidth=SIZE*zoom,fieldHeight=fieldWidth*pitch;
                    const groupWidth=cols*fieldWidth+(cols-1)*colSpace;
                    const half=Math.max(halfWidth,groupWidth+58);
                    const separation=Math.min(half,groupWidth+Math.max(58,fieldWidth*.78));
                    const teamCenters=[half-separation/2,half+separation/2];
                    const mapHeight=Math.max(height,firstY+rows*fieldHeight+(rows-1)*rowSpace+footer);
                    const firstTop=firstY+(mapHeight-firstY-footer-rows*fieldHeight-(rows-1)*rowSpace)/2;
                    sides.forEach((side,k)=>side.forEach((p,i)=>{
                        const x=teamCenters[k]-groupWidth/2+(i%cols)*(fieldWidth+colSpace);
                        const y=firstTop+Math.floor(i/cols)*(fieldHeight+rowSpace);
                        this.boards.push(board(p,x/zoom,y/(zoom*pitch)));
                    }));
                    this.world={width:2*half/zoom,height:mapHeight/(zoom*pitch)};
                    this.teamLayout={leftId,mid:half/zoom,headY:8/(zoom*pitch),
                        centers:teamCenters.map(center=>center/zoom),
                        labels:own?.team_id!=null ? ['СОЮЗНИКИ','ПРОТИВНИКИ'] : [leftId,rightId].map(id=>'КОМАНДА '+id)};
                    return;
                }
            }
            if (own && enemies.length >= 4 && enemies.length <= 6 && height >= 440) {
                const scale = fitting(4, 2), unit = Math.max(1, scale) / scale, dx = SIZE + gapX * unit, dy = SIZE + gapY * unit, x = left * unit, y = top * unit;
                this.boards.push(board(own, x, y + dy / 2));
                enemies.forEach((p, i) => this.boards.push(board(p, x + dx * (1 + i % 3), y + Math.floor(i / 3) * dy)));
                this.world = { width: 4 * SIZE + (left + right + 3 * gapX) * unit, height: 2 * SIZE + (top + bottom + gapY) * unit };
            }
            else {
                const ordered = own ? [own, ...enemies] : enemies;
                let cols = 1, best = 0;
                for (let n = 1; n <= Math.min(16, ordered.length); n++) {
                    const fit = fitting(n, Math.ceil(ordered.length / n));
                    if (fit > best) {
                        best = fit;
                        cols = n;
                    }
                }
                const rows = Math.ceil(ordered.length / cols), scale = best || 1, unit = Math.max(1, scale) / scale;
                ordered.forEach((p, i) => this.boards.push(board(p, left * unit + (i % cols) * (SIZE + gapX * unit), top * unit + Math.floor(i / cols) * (SIZE + gapY * unit))));
                this.world = { width: cols * SIZE + (left + right + (cols - 1) * gapX) * unit, height: rows * SIZE + (top + bottom + (rows - 1) * gapY) * unit };
            }
        }
        angles() {
            if(this.harbor)return {yaw:-.28,pitch:.31};
            if(this.viewMode==='3d')return {yaw:this.orbitYaw,pitch:this.orbitPitch};
            return this.teamLayout ? {yaw:0,pitch:1.02} : {yaw:-.43,pitch:.67};
        }
        viewMatrix() {
            const {yaw,pitch}=this.angles();
            return {a:Math.cos(yaw),b:Math.sin(yaw)*Math.sin(pitch),c:-Math.sin(yaw),d:Math.cos(yaw)*Math.sin(pitch)};
        }
        focal(){return Math.max(240,this.viewport.height*1.14);}
        flatPoint(x,y){
            if(!this.perspectiveActive)return {x,y};
            const {width:w,height:h}=this.viewport;
            const ratio=1+(y-h/2)/(this.focal()*Math.tan(this.orbitPitch));
            if(ratio<=.005)return {x:NaN,y:NaN};
            return {x:w/2+(x-w/2)/ratio,y:h/2+(y-h/2)/ratio};
        }
        orbit(dx,dy,anchor){
            const before=this.toView(anchor.x,anchor.y);
            this.orbitYaw=(this.orbitYaw+dx*.008)%(2*Math.PI);
            this.orbitPitch=clamp(this.orbitPitch+dy*.007,.115,Math.PI/2);
            const flat=this.flatPoint(before.x,before.y),m=this.viewMatrix();
            if(Number.isFinite(flat.x)){
                this.camera.x=flat.x-(m.a*anchor.x+m.c*anchor.y)*this.camera.scale;
                this.camera.y=flat.y-(m.b*anchor.x+m.d*anchor.y)*this.camera.scale;
            }
            this.hover=null;this.cb.onAim?.(null);this.cb.onCamera?.();
        }
        toView(x,y,z=0){
            const m=this.viewMatrix(),k=this.camera.scale;
            let sx=this.camera.x+(m.a*x+m.c*y)*k,sy=this.camera.y+(m.b*x+m.d*y)*k;
            if(!this.perspectiveActive)return {x:sx,y:sy-z*k*Math.cos(this.angles().pitch)};
            const {width:w,height:h}=this.viewport,f=this.focal(),pitch=this.orbitPitch;
            const depth=f-(sy-h/2)/Math.tan(pitch)-z*k*Math.sin(pitch);
            const scale=f/Math.max(1,depth);
            return {x:w/2+(sx-w/2)*scale,y:h/2+(sy-h/2-z*k*Math.cos(pitch))*scale,depth};
        }
        toWorld(clientX,clientY){
            const r=this.canvas.getBoundingClientRect(),p=this.flatPoint(clientX-r.left,clientY-r.top);
            const sx=(p.x-this.camera.x)/this.camera.scale,sy=(p.y-this.camera.y)/this.camera.scale,m=this.viewMatrix(),det=m.a*m.d-m.b*m.c;
            return {x:(m.d*sx-m.c*sy)/det,y:(-m.b*sx+m.a*sy)/det};
        }
        setViewMode(mode){
            if(!['2d','3d'].includes(mode)||mode===this.viewMode)return;
            if(mode==='3d' && !this.renderer3d && !this.gpuUnavailable){
                try{this.renderer3d=new BattlePerspective();}
                catch(e){this.gpuUnavailable=true;console.warn('Battle renderer:',e.message);}
            }
            this.viewMode=mode;this.perspectiveActive=mode==='3d' && !!this.renderer3d;
            this.fit();
            if(mode==='3d' && this.boards.length)this.focusBoard(this.focusId || this.boards.find(b=>b.own)?.id || this.boards[0].id);
        }
        fit(){
            if(!this.world)return;
            const w=this.viewport.width,h=this.viewport.height,m=this.viewMatrix();
            const overview=this.viewMode==='3d' && this.boards.length;
            const points=overview ? this.boards.flatMap(b=>[[b.x,b.y],[b.x+SIZE,b.y],[b.x,b.y+SIZE],[b.x+SIZE,b.y+SIZE]]) :
                [[0,0],[this.world.width,0],[0,this.world.height],[this.world.width,this.world.height]];
            const xs=points.map(([x,y])=>m.a*x+m.c*y),ys=points.map(([x,y])=>m.b*x+m.d*y);
            const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
            const scale=Math.min((w-(overview?104:0))/Math.max(1,right-left),(h-(overview?112:0))/Math.max(1,bottom-top),2.4)*.97;
            this.camera={x:w/2-(left+right)*scale/2,y:h/2+(overview?14:0)-(top+bottom)*scale/2,scale};
            if(this.perspectiveActive){
                for(let i=0;i<20;i++){
                    if(points.every(([x,y])=>{const p=this.toView(x,y);return p.depth>1 && p.x>=20 && p.x<w-20 && p.y>=44 && p.y<h-20;}))break;
                    this.camera.scale*=.9;
                    this.camera.x=w/2-(left+right)*this.camera.scale/2;
                    this.camera.y=h/2-(top+bottom)*this.camera.scale/2;
                }
            }
            this.cb.onCamera?.();
        }
        zoom(factor,clientX=null,clientY=null){
            if(!this.world)return;
            const rect=this.canvas.getBoundingClientRect();
            let p=this.flatPoint(clientX===null?rect.width/2:clientX-rect.x,clientY===null?rect.height/2:clientY-rect.y);
            if(!Number.isFinite(p.x))p={x:rect.width/2,y:rect.height/2};
            const old=this.camera.scale,min=Math.min(rect.width/this.world.width,rect.height/this.world.height)*.24;
            const next=clamp(old*factor,min,this.viewMode==='3d'?9:2.4);
            this.camera.x=p.x-(p.x-this.camera.x)*next/old;this.camera.y=p.y-(p.y-this.camera.y)*next/old;
            this.camera.scale=next;this.cb.onCamera?.();
        }
        pan(dx, dy) { this.camera.x += dx; this.camera.y += dy; this.hover = null; this.cb.onAim?.(null); this.cb.onCursor?.(null); this.cb.onCamera?.(); }
        setWeapon(weapon) { this.weapon = weapon; if (this.hover)
            this.hover = { ...this.hover, ...this.cellValidity(this.hover.playerId, this.hover.index ?? this.hover.y * 10 + this.hover.x), weapon }; if (weapon !== 'multishot')
            this.multiTargets = []; }
        setFocus(id) { if (this.boards.some(b => b.id === id))
            this.focusId = id; }
        focusBoard(id = this.focusId) { const b = this.boards.find(b => b.id === id); if (!b)return;
            const m=this.viewMatrix(),w=this.viewport.width,h=this.viewport.height;
            const scale=Math.max(.055,Math.min((w-64)/(SIZE*(Math.abs(m.a)+Math.abs(m.c))),(h-150)/(SIZE*(Math.abs(m.b)+Math.abs(m.d))),2.4));
            const x=b.x+SIZE/2,y=b.y+SIZE/2;
            this.camera={x:w/2-(m.a*x+m.c*y)*scale,y:h/2-(m.b*x+m.d*y)*scale,scale};
            this.focusId=id;this.hover=null;this.cb.onCamera?.();
        }
        visiblePoint(x, y, padding = 100) { const {x:sx,y:sy}=this.toView(x,y); return sx > -padding && sy > -padding && sx < this.viewport.width + padding && sy < this.viewport.height + padding; }
        setSelection(selection) { this.selected = selection ? { ...selection, ...this.cellValidity(selection.playerId, selection.index ?? selection.y * 10 + selection.x) } : null; if (selection)
            this.focusId = selection.playerId; }
        setRoutePoints(points=[],index=0){this.routePoints=points;this.routeIndex=index;}
        drawRoutePoints(c){
            if(!this.routePoints?.length)return;
            const unit=1/this.camera.scale;
            this.routePoints.forEach((aim,i)=>{
                if(aim.done)return;
                const b=this.boards.find(b=>b.id===aim.playerId);if(!b)return;
                c.save();c.translate(b.x+(aim.x+.5)*CELL,b.y+(aim.y+.5)*CELL);c.scale(unit,unit);
                c.fillStyle='rgba(8,24,32,.84)';c.strokeStyle=i===this.routeIndex?'#e1c88e':'#8fc5ba';
                c.lineWidth=1.5;c.beginPath();c.arc(0,0,13,0,Math.PI*2);c.fill();c.stroke();
                c.font='13px Terminal,monospace';c.textAlign='center';c.textBaseline='middle';c.fillStyle='#f0e2bd';c.fillText(String(i+1),0,1);c.restore();
            });
        }
        setMultiTargets(targets = []) { this.multiTargets = targets.filter(t => Number.isInteger(t.x) && Number.isInteger(t.y)).map(t => ({ playerId: t.target_id ?? t.playerId, x: t.x, y: t.y, index: t.y * 10 + t.x })); }
        setTeamIntents(intents = []) {
            const allowed = new Set(this.boards.filter(b => b.allied).map(b => b.id)), now = performance.now();
            this.teamIntents = this.state?.format === 'teams' && this.state.phase === 'battle' ? intents.filter(p => allowed.has(p.player_id)).map(p => ({ ...p, cursor_color: playerColor(p.cursor_color), targets: Array.isArray(p.targets) ? p.targets : [] })) : [];
            const live = new Set();
            for (const intent of this.teamIntents) {
                const cursor = intent.cursor;
                if (!cursor || (!this.boards.some(b => b.id === cursor.board_id) && !Number.isFinite(cursor.screen_x)))
                    continue;
                const next = { board_id: cursor.board_id, x: clamp(Number(cursor.x) || 0, 0, 10), y: clamp(Number(cursor.y) || 0, 0, 10), screen_x: Number.isFinite(cursor.screen_x) ? clamp(cursor.screen_x,0,1) : null, screen_y: Number.isFinite(cursor.screen_y) ? clamp(cursor.screen_y,0,1) : null }, old = this.remotePointers.get(intent.player_id), from = old ? this.remotePointerAt(old, now) : next;
                const changed = old && from.board_id !== next.board_id;
                this.remotePointers.set(intent.player_id, { from: changed ? next : from, to: next, at: now, intent,
                    fadeInAt: !old || changed ? now : old.fadeInAt, previous: changed ? { ...from, at: now } : old?.previous });
                live.add(intent.player_id);
            }
            for (const [id, pointer] of this.remotePointers)
                if (!allowed.has(id))
                    this.remotePointers.delete(id);
                else if (!live.has(id)) {
                    if (pointer.intent?.ui_page && pointer.intent.ui_page !== 'battle') continue;
                    if (pointer.leavingAt === undefined)
                        pointer.leavingAt = now;
                    else if (now - pointer.leavingAt > 160)
                        this.remotePointers.delete(id);
                }
        }
        remotePointerAt(pointer, now = performance.now()) { const u = this.reduced ? 1 : clamp((now - pointer.at) / 140, 0, 1), t = u * u * (3 - 2 * u); const a=pointer.from,b=pointer.to; return {board_id:b.board_id, x:mix(a.x,b.x,t), y:mix(a.y,b.y,t), screen_x:b.screen_x===null?null:mix(a.screen_x ?? b.screen_x,b.screen_x,t), screen_y:b.screen_y===null?null:mix(a.screen_y ?? b.screen_y,b.screen_y,t)}; }
        cursorAt(clientX, clientY) { const {x:wx,y:wy}=this.toWorld(clientX,clientY); for (const b of this.boards)
            if (wx >= b.x && wx < b.x + SIZE && wy >= b.y && wy < b.y + SIZE) {
                const x = (wx - b.x) / CELL, y = (wy - b.y) / CELL;
                return { board_id: b.id, x, y, cell: Math.floor(y) * 10 + Math.floor(x), weapon: this.weapon };
            } return null; }
        cellValidity(id, index, weapon = this.weapon) { const board = this.boards.find(b => b.id === id), kind = board?.player?.board.cells[index]; if (!board || !Number.isInteger(index) || index < 0 || index >= 100)
            return { valid: false, reason: 'Вне поля' }; if (!board.player?.alive)
            return { valid: false, reason: 'Флот уже выбыл', cellKind: kind }; const defensive = DEFENSE.includes(weapon); if (defensive ? !board.own : board.own || board.allied)
            return { valid: false, reason: defensive ? 'Защита ставится на своё поле' : 'Выберите поле соперника', cellKind: kind }; if (weapon === 'jammer')
            return { valid: true, reason: '', cellKind: kind }; if (RESOLVED.includes(kind) && (weapon==='cannon'||weapon==='multishot'||defensive))
            return { valid: false, reason: 'Эта клетка уже обстреляна', cellKind: kind }; if (defensive && kind !== 'unknown')
            return { valid: false, reason: 'Для защиты нужна свободная клетка', cellKind: kind }; return { valid: true, reason: '', cellKind: kind }; }
        projectCell(id, index) { const b = this.boards.find(b => b.id === id); if (!b)
            return null; const r = this.canvas.getBoundingClientRect(); const q=this.toView(b.x+(index%10+.5)*CELL,b.y+(Math.floor(index/10)+.5)*CELL);return {x:r.left+q.x,y:r.top+q.y,size:CELL*this.camera.scale}; }
        hitTest(clientX, clientY) { const {x:wx,y:wy}=this.toWorld(clientX,clientY); for (const b of this.boards) {
            if (wx >= b.x && wx < b.x + SIZE && wy >= b.y && wy < b.y + SIZE) {
                const x = Math.floor((wx - b.x) / CELL), y = Math.floor((wy - b.y) / CELL), index = y * 10 + x;
                return { playerId: b.id, x, y, index, ...this.cellValidity(b.id, index) };
            }
        } return null; }
        bind() {
            const c = this.canvas, opts = { signal: this.abort.signal };
            c.addEventListener('contextmenu', e => e.preventDefault(), opts);
            c.addEventListener('wheel', e => { e.preventDefault(); this.zoom(Math.exp(-e.deltaY * .0012), e.clientX, e.clientY); }, { ...opts, passive: false });
            c.addEventListener('pointerdown', e => { if (e.button === 2 || e.button === 1)
                e.preventDefault(); this.pointerMap.set(e.pointerId, { x: e.clientX, y: e.clientY }); c.setPointerCapture(e.pointerId); if (this.pointerMap.size === 2) {
                const [a, b] = [...this.pointerMap.values()];
                this.pinch = { distance: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
                if (this.drag)
                    this.drag.moved = true;
                return;
            } this.drag = { id: e.pointerId, x: e.clientX, y: e.clientY, lastX: e.clientX, lastY: e.clientY, moved: false, orbit: this.viewMode==='3d' && !e.shiftKey && !this.space && (e.button===0 || e.button===1 || e.button===2), anchor:this.toWorld(e.clientX,e.clientY), pan: e.button === 1 || e.button === 2 || this.space || !this.hitTest(e.clientX, e.clientY), touch: e.pointerType !== 'mouse' }; }, opts);
            c.addEventListener('pointermove', e => { const d = this.drag; this.pointerMap.has(e.pointerId) && this.pointerMap.set(e.pointerId, { x: e.clientX, y: e.clientY }); if (this.pointerMap.size === 2 && this.pinch) {
                const [a, b] = [...this.pointerMap.values()], distance = Math.hypot(a.x - b.x, a.y - b.y), px = (a.x + b.x) / 2, py = (a.y + b.y) / 2;
                this.zoom(distance / Math.max(1, this.pinch.distance), this.pinch.x, this.pinch.y);
                this.pan(px - this.pinch.x, py - this.pinch.y);
                this.pinch = { distance, x: px, y: py };
                return;
            } if (d && d.id === e.pointerId) {
                if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 7)
                    d.moved = true;
                if (d.moved && (d.orbit || d.pan || d.touch)) {
                    if(d.orbit){
                        if(!Number.isFinite(d.anchor.x))d.anchor=this.toWorld(this.viewport.x+this.viewport.width/2,this.viewport.y+this.viewport.height/2);
                        this.orbit(e.clientX-d.lastX,e.clientY-d.lastY,d.anchor);
                    }
                    else this.pan(e.clientX - d.lastX, e.clientY - d.lastY);
                    d.lastX = e.clientX;
                    d.lastY = e.clientY;
                    c.style.cursor = 'var(--game-pointer, pointer)';
                    return;
                }
            } const hit = this.hitTest(e.clientX, e.clientY); this.hover = hit ? { ...hit, weapon: this.weapon } : null; if (hit) {
                this.focusId = hit.playerId;
                this.cb.onAim?.({ ...hit, weapon: this.weapon });
            }
            else
                this.cb.onAim?.(null); this.cb.onCursor?.(this.cursorAt(e.clientX, e.clientY)); c.style.cursor = hit?.valid ? 'var(--game-pointer, pointer)' : 'var(--game-cursor, default)'; }, opts);
            const finish = e => { const d = this.drag; this.pointerMap.delete(e.pointerId); if (this.pinch) {
                if (this.pointerMap.size < 2)
                    this.pinch = null;
                if (this.pointerMap.size === 1) {
                    const [id, p] = [...this.pointerMap.entries()][0];
                    this.drag = { id, x: p.x, y: p.y, lastX: p.x, lastY: p.y, moved: true, pan: true, touch: true };
                    c.style.cursor = 'var(--game-pointer, pointer)';
                    return;
                }
                if (d)
                    d.moved = true;
            } if (d?.id === e.pointerId) {
                if (!d.moved && !d.pan && e.type !== 'pointercancel') {
                    const hit = this.hitTest(e.clientX, e.clientY);
                    if (hit) {
                        this.focusId = hit.playerId;
                        if (hit.valid && !this.hasBlockingAnimation && !this.state?.pending_action)
                            this.cb.onTap?.(hit, d.touch);
                        else if (!hit.valid)
                            this.cb.onInvalidTap?.(hit);
                    }
                }
                this.drag = null;
            } c.style.cursor = 'var(--game-cursor, default)'; };
            c.addEventListener('pointerup', finish, opts);
            c.addEventListener('pointercancel', finish, opts);
            c.addEventListener('pointerleave', () => { if (!this.drag) {
                this.hover = null;
                this.cb.onAim?.(null);
                this.cb.onCursor?.(null);
            } }, opts);
            document.addEventListener('keydown', e => { if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName))
                return; if (e.code === 'Space') {
                this.space = true;
                c.style.cursor = 'var(--game-cursor, default)';
                e.preventDefault();
            } if (e.key.toLowerCase() === 'f' && !document.querySelector('.modal-backdrop'))
                this.fit(); }, opts);
            document.addEventListener('keyup', e => { if (e.code === 'Space') {
                this.space = false;
                c.style.cursor = 'var(--game-cursor, default)';
            } }, opts);
        }
        addEffect(event, previous) {
            const id = String(event.id);
            if (!event.target_id || this.seenAnimations.has(id))
                return;
            const b = this.boards.find(b => b.id === event.target_id);
            if (!b)
                return;
            const actor = this.boards.find(b => b.id === event.actor_id), key = event.kind === 'sunk_perimeter' ? 'perimeter' : event.weapon, cells = event.cells || [];
            this.seenAnimations.add(id);
            if (this.seenAnimations.size > 2048)
                this.seenAnimations.delete(this.seenAnimations.values().next().value);
            if (event.kind === 'deployment' && !cells.length && key !== 'jammer')
                return;
            if (!cells.length && !['radar', 'jammed', 'intercepted', 'deploy', 'deployment', 'defense', 'mine'].includes(event.kind) && !(key === 'torpedo' && event.trajectory))
                return;
            const now = performance.now(), before = previous?.players.find(p => p.id === b.id)?.board.cells;
            const fx = { id, event, key, start: now, elapsed: 0, target: b, actor, triggered: new Set(), beforeCells: before ? [...before] : [], impacts: [], phase: 'approach', life: 2400 };
            const center = fx.center = { x: b.x + (Number.isInteger(event.x) ? event.x + .5 : 5) * CELL, y: b.y + (Number.isInteger(event.y) ? event.y + .5 : 5) * CELL };
            if (key === 'perimeter') {
                const source = this.effects.find(f => f.id === String(event.cause_event_id)), contact = source ? source.start + Math.max(0, ...source.impacts.map(p => p.at)) : fx.start;
                fx.causedBy = event.cause_event_id != null ? String(event.cause_event_id) : source?.id || null;
                fx.clearAt = Math.max(0, contact - fx.start) + 60;
                const ordered = [...cells].sort((a, b) => Math.hypot(a % 10 - event.x, Math.floor(a / 10) - event.y) - Math.hypot(b % 10 - event.x, Math.floor(b / 10) - event.y) || a - b);
                fx.impacts = ordered.map((i, n) => ({ i, at: fx.clearAt + n * 16 }));
            }
            else if (GUNS.includes(key)) {
                fx.cannonAt = 650;
                fx.cannonLaunchAt = 0;
                fx.impacts = cells.map(i => ({ i, at: fx.cannonAt }));
                // Only the owner's projection supplies a living ship. Remote clients launch
                // from a public point of the event actor's board, never hidden hull geometry.
                fx.launchBoardId = actor?.id || null;
                const ownBefore = actor?.own ? (previous?.players.find(p => p.id === actor.id) || actor.player) : null;
                const living = (ownBefore?.board.ships || []).filter(ship => !ship.sunk);
                const varied = living.filter(ship => ship.cells.join(',') !== this.lastGunShip), choices = varied.length ? varied : living;
                const gun = choices.length ? choices[Math.floor(Math.random() * choices.length)] : null;
                if (gun) {
                    const first = Math.min(...gun.cells), horizontal = gun.cells.some(i => i % 10 !== first % 10), muzzle = { 1: -13.5, 2: -7.7, 3: -1.7, 4: .4 }[gun.cells.length] || 0;
                    fx.launch = { x: actor.x + (first % 10 + .5) * CELL + (horizontal ? muzzle : 0), y: actor.y + (Math.floor(first / 10) + .5) * CELL + (horizontal ? 0 : muzzle) };
                    fx.launchShipCells = [...gun.cells];
                    fx.launchKind = 'own_ship';
                    this.lastGunShip = gun.cells.join(',');
                }
                else {
                    fx.launch = actor ? { x: actor.x + SIZE / 2, y: actor.y + SIZE / 2 } : null;
                    fx.launchKind = actor ? 'public_board' : 'unavailable';
                }
            }
            else if (['bomber', 'fighter', 'nuke'].includes(key)) {
                fx.direction = event.actor_id === this.state?.you ? 1 : -1;
                fx.flight = key === 'nuke' ? 3200 : 2200;
                fx.planeScale = 1;
                const targetTopY = cells.length ? Math.min(...cells.map(i => b.y + (Math.floor(i / 10) + .5) * CELL)) : center.y;
                fx.planeY = targetTopY - (key === 'nuke' ? 190 : key === 'fighter' ? 75 : 125);
                if (event.kind === 'intercepted') {
                    fx.interceptAt = 850;
                    fx.planeAnchorX = center.x;
                    fx.planeAnchorAt = fx.interceptAt;
                }
                else {
                    fx.releaseAt = key === 'fighter' ? 710 : 650;
                    fx.dropDuration = key === 'nuke' ? 1500 : key === 'fighter' ? 140 : 500;
                    const drift = key === 'nuke' ? 190 : key === 'fighter' ? 106 : 90;
                    const impactXs = key === 'nuke' || !cells.length ? [center.x] : cells.map(i => b.x + (i % 10 + .5) * CELL);
                    fx.releaseX = (fx.direction === 1 ? Math.min(...impactXs) : Math.max(...impactXs)) - fx.direction * drift;
                    fx.planeAnchorX = fx.releaseX;
                    fx.planeAnchorAt = fx.releaseAt;
                    if (key === 'nuke') {
                        fx.nukeAt = fx.releaseAt + fx.dropDuration;
                        fx.detonateAt = fx.nukeAt + 220;
                        fx.impacts = cells.map(i => ({ i, at: fx.detonateAt + Math.round(Math.hypot(i % 10 - event.x, Math.floor(i / 10) - event.y) * 130) }));
                    }
                    else if (key === 'fighter') {
                        const left = clamp(event.x - 2, 0, 4), top = clamp(event.y, 0, 8);
                        fx.burstEndAt = 828;
                        fx.impacts = cells.map(i => ({ i, at: 850 + (i % 10 - left) * 22 + (Math.floor(i / 10) - top) * 8 }));
                    }
                    else
                        fx.impacts = cells.map(i => ({ i, releaseX: fx.releaseX, release: fx.releaseAt, at: fx.releaseAt + fx.dropDuration }));
                }

            }
            else if (key === 'torpedo') {
                const route = event.trajectory, valid = Array.isArray(route?.cells) && route.cells.length > 0 && route.cells.length <= 10 && route.cells.every((i, n) => i === event.y * 10 + n) && route.stop_cell === route.cells.at(-1) && ['hull', 'mine', 'aa', 'edge'].includes(route.stop_reason);
                const observed = [...new Set(cells.filter(i => Number.isInteger(i) && i >= event.y * 10 && i < event.y * 10 + 10))].sort((a, b) => a - b);
                if (!valid && !observed.length)
                    return;
                fx.trajectory = valid ? { cells: [...route.cells], stopCell: route.stop_cell, stopReason: route.stop_reason, authoritative: true } : { cells: observed, stopCell: observed.at(-1), stopReason: 'unknown', authoritative: false };
                fx.direction = 1;
                fx.travelSpeed = TORPEDO_SPEED;
                fx.travelStartX = b.x - 70;
                fx.travelEndX = fx.trajectory.stopReason === 'edge' ? b.x + SIZE + 70 : b.x + (fx.trajectory.stopCell % 10 + .5) * CELL;
                fx.travelDuration = Math.round((fx.travelEndX - fx.travelStartX) / fx.travelSpeed * 1000);
                const visited = new Set(fx.trajectory.cells);
                fx.impacts = cells.filter(i => visited.has(i)).map(i => ({ i, at: Math.round((b.x + (i % 10 + .5) * CELL - fx.travelStartX) / fx.travelSpeed * 1000) }));
                // A known resolved hull stops the torpedo, but cannot explode or score again.
            }
            else if (key === 'radar')
                fx.phase = 'scan';
            else if (event.kind === 'mine') {
                const triggerCell = event.y * 10 + event.x, source = this.effects.find(f => f.id === String(event.cause_event_id)) || [...this.effects].reverse().find(f => f.event.kind === 'attack' && f.event.actor_id === event.target_id && f.event.target_id === event.actor_id && f.impacts.some(p => p.i === triggerCell)), impact = source?.impacts.find(p => p.i === triggerCell);
                fx.causedBy = event.cause_event_id != null ? String(event.cause_event_id) : source?.id || null;
                fx.mineSource = { x: (actor?.x ?? b.x) + (event.x + .5) * CELL, y: (actor?.y ?? b.y) + (event.y + .5) * CELL };
                const triggerAt = impact?.at ?? (source?.trajectory?.stopCell === triggerCell ? source.travelDuration : undefined);
                fx.mineTriggerAt = triggerAt !== undefined ? Math.max(0, source.start + triggerAt - fx.start) : 0;
                fx.mineEmergeAt = fx.mineTriggerAt + 30;
                fx.mineDetonateAt = fx.mineTriggerAt + 350;
                fx.mineCounterAt = fx.mineDetonateAt + 60;
                fx.impacts = cells.map(i => ({ i, at: fx.mineCounterAt + Math.round(Math.hypot(i % 10 - event.x, Math.floor(i / 10) - event.y) * 45) }));
            }
            else
                fx.impacts = cells.map(i => ({ i, at: 250 }));
            const animation = event.animation;
            if (animation && Number.isFinite(animation.started_at_ms) && Number.isFinite(animation.ends_at_ms) && animation.ends_at_ms >= animation.started_at_ms) {
                fx.animation = animation;
                fx.blockingAt = animation.ends_at_ms - animation.started_at_ms;
                const cues = { launch_ms: 'cannonLaunchAt', flight_ms: 'flight', release_ms: 'releaseAt', drop_ms: 'dropDuration', burst_end_ms: 'burstEndAt', water_ms: 'nukeAt', detonate_ms: 'detonateAt', travel_ms: 'travelDuration', intercept_ms: 'interceptAt', mine_trigger_ms: 'mineTriggerAt', mine_emerge_ms: 'mineEmergeAt', mine_detonate_ms: 'mineDetonateAt', mine_counter_ms: 'mineCounterAt', clear_ms: 'clearAt' };
                for (const [field, property] of Object.entries(cues))
                    if (Number.isFinite(animation[field]))
                        fx[property] = animation[field];
                const prior = new Map(fx.impacts.map(p => [p.i, p]));
                if (Array.isArray(animation.impact_offsets_ms))
                    fx.impacts = animation.impact_offsets_ms.filter(p => Number.isInteger(p.cell) && Number.isFinite(p.at_ms) && p.at_ms >= 0 && cells.includes(p.cell) && !p.collision_only).map(p => ({ ...prior.get(p.cell), i: p.cell, at: p.at_ms, collisionOnly: !!p.collision_only }));
                if (GUNS.includes(key))
                    fx.cannonAt = fx.impacts[0]?.at ?? 650;
                if (fx.flight) {
                    fx.planeAnchorAt = fx.interceptAt ?? fx.releaseAt;
                    for (const p of fx.impacts)
                        if (key !== 'nuke' && key !== 'fighter') {
                            p.release = fx.releaseAt;
                            p.releaseX = fx.releaseX;
                        }
                }
                fx.elapsed = this.serverNow(now) - animation.started_at_ms;
                fx.start = now - fx.elapsed;
            }
            if (key === 'fighter' && event.kind !== 'intercepted') {
                fx.dropDuration = 140;
                fx.bursts = new Set();
                this.configureFighterRoute(fx);
                for (const p of fx.impacts) {
                    p.release = Math.max(0, p.at - fx.dropDuration);
                    const muzzle = this.fighterMuzzleAt(fx, p.release, p.i);
                    p.releaseX = muzzle.x;
                    p.releaseY = muzzle.y;
                    if (p.release < fx.elapsed)
                        fx.bursts.add(p.i);
                }
            }
            // Reduced motion keeps every authoritative contact. Only the source mine's
            // detonation is closer to the same direct counterblast, with a 35 ms gap.
            if (this.reduced && event.kind === 'mine')
                fx.mineDetonateAt = fx.mineCounterAt - 35;
            const last = Math.max(0, ...fx.impacts.map(p => p.at));
            if (fx.blockingAt === undefined)
                fx.blockingAt = GUNS.includes(key) ? fx.cannonAt + 200 : fx.flight ? (fx.interceptAt !== undefined ? fx.interceptAt + 300 : fx.flight) : key === 'torpedo' ? fx.travelDuration + (fx.trajectory.stopReason === 'edge' ? 0 : 150) : event.kind === 'mine' ? Math.max(last, fx.mineCounterAt) + 220 : key === 'perimeter' ? last + 220 : key === 'radar' ? 1000 : 600;
            fx.life = Math.max(fx.blockingAt, GUNS.includes(key) ? 1850 : fx.flight ? (fx.interceptAt !== undefined ? fx.interceptAt + 1700 : key === 'nuke' ? fx.nukeAt + 4300 : Math.max(fx.flight, last + 1900)) : key === 'torpedo' ? fx.travelDuration + 1200 : event.kind === 'mine' ? Math.max(last, fx.mineCounterAt) + (this.reduced ? 550 : 1700) : key === 'perimeter' ? last + (this.reduced ? 550 : 1050) : key === 'radar' ? 1000 : last + 1700);
            if (!before) {
                // Rejoining during a flight has no previous projection. Fresh result cells
                // are safely reconstructed; only the owner may reconstruct ship occupancy.
                fx.beforeCells = [...b.player.board.cells];
                for (const p of fx.impacts)
                    if (!p.collisionOnly)
                        fx.beforeCells[p.i] = b.allied && (event.hits || []).includes(p.i) ? 'ship' : 'unknown';
                for (const ship of b.player.board.ships || [])
                    if (ship.sunk && ship.cells.some(i => fx.impacts.some(p => p.i === i && !p.collisionOnly)))
                        for (const i of ship.cells)
                            if (fx.beforeCells[i] === 'sunk')
                                fx.beforeCells[i] = 'hit';
            }
            if (fx.elapsed >= fx.life)
                return;
            fx.initialElapsed = fx.elapsed;
            fx.skippedImpacts = 0;
            fx.lastFrameAt = now;
            for (const p of fx.impacts)
                if (p.at < fx.elapsed) {
                    fx.triggered.add(p.i);
                    fx.skippedImpacts++;
                }
            fx.released = fx.releaseAt !== undefined && fx.elapsed >= fx.releaseAt;
            fx.intercepted = fx.interceptAt !== undefined && fx.elapsed >= fx.interceptAt;
            fx.mineRevealed = fx.mineEmergeAt !== undefined && fx.elapsed >= fx.mineEmergeAt;
            fx.mineExploded = fx.mineDetonateAt !== undefined && fx.elapsed >= fx.mineDetonateAt;
            fx.mineCounterStarted = fx.mineCounterAt !== undefined && fx.elapsed >= fx.mineCounterAt;
            fx.nuclearBurst = key === 'nuke' && fx.triggered.size > 0;
            fx.phase = this.effectPhase(fx);
            this.effects.push(fx);
            if (this.effects.length > 96)
                this.effects.splice(0, this.effects.length - 96);
            fx.awaitingLaunch = fx.elapsed < 0;
            if (!fx.awaitingLaunch) this.startLaunchAudio(fx);
        }
        startLaunchAudio(fx) {
            const key=fx.key;
            const routeEnd = fx.interceptAt ?? fx.travelDuration ?? fx.flight ?? fx.cannonAt ?? 0;
            fx.gunLaunched = GUNS.includes(key) && fx.elapsed > fx.cannonLaunchAt;
            if ([...GUNS, 'bomber', 'fighter', 'nuke', 'torpedo'].includes(key) && fx.elapsed < routeEnd && (!GUNS.includes(key) || fx.elapsed >= fx.cannonLaunchAt && fx.elapsed - fx.cannonLaunchAt <= 180)) {
                const point = fx.travelDuration ? this.torpedoPoint(fx, fx.elapsed / fx.travelDuration) : fx.flight ? this.planePoseAt(fx, fx.elapsed) : fx.launch || fx.center;
                const endPoint = fx.travelDuration ? { x: fx.travelEndX, y: fx.center.y } : fx.flight ? this.planePoseAt(fx, routeEnd) : undefined;
                this.cb.onLaunch?.(key, { pan: this.audioPan(point), toPan: endPoint ? this.audioPan(endPoint) : undefined, duration: (routeEnd - fx.elapsed) / 1000, incoming: fx.event.actor_id !== this.state?.you, targetIsYou: fx.event.target_id === this.state?.you, eventId: fx.id });
                if (GUNS.includes(key))
                    fx.gunLaunched = true;
            }
        }
        serverNow(now = performance.now()) { return this.serverClock ? this.serverClock.time + now - this.serverClock.at : now; }
        effectElapsed(f, now = performance.now()) { return Math.max(f.elapsed, f.animation ? this.serverNow(now) - f.animation.started_at_ms : now - f.start); }
        configureFighterRoute(f) {
            const left=clamp(f.event.x-2,0,4),top=clamp(f.event.y,0,8);
            const edge=f.target.x+(f.direction===1?left:left+6)*CELL;
            f.planeAnchorX=edge-f.direction*106;
            f.releaseX=f.planeAnchorX;
            f.planeY=f.target.y+(top+.5)*CELL-75;
        }
        planeXAt(f,time) {
            // World units per millisecond, shared by every aircraft and both teams.
            return f.planeAnchorX+f.direction*.36*(clamp(time,0,f.flight)-f.planeAnchorAt);
        }
        planePoseAt(f,time) { return {x:this.planeXAt(f,time),y:f.planeY,angle:0}; }
        fighterMuzzleAt(f, time, cell) {
            const pose = this.planePoseAt(f, time), scale = FIGHTER_GUN.scale * f.planeScale, x = FIGHTER_GUN.x * f.direction * scale, y = (Math.floor(cell / 10) % 2 ? 1 : -1) * FIGHTER_GUN.y * scale, cos = Math.cos(pose.angle), sin = Math.sin(pose.angle);
            return { x: pose.x + x * cos - y * sin, y: pose.y + x * sin + y * cos };
        }
        audioPan(point) { return clamp((this.toView(point.x,point.y).x / Math.max(1, this.viewport.width) - .5) * 1.5, -.85, .85); }
        cannonPoint(f, u) { if (!f.launch)
            return null; const p = clamp(u, 0, 1), a = f.launch, b = f.center; return { x: mix(a.x, b.x, p), y: mix(a.y, b.y, p) - Math.sin(p * Math.PI) * Math.min(90, Math.hypot(b.x - a.x, b.y - a.y) * .13) }; }
        torpedoPoint(f, u) { return { x: mix(f.travelStartX, f.travelEndX, clamp(u, 0, 1)), y: f.center.y }; }
        payloadPoint(f, p, u) {
            const impact = p ? { x: f.target.x + (p.i % 10 + .5) * CELL, y: f.target.y + (Math.floor(p.i / 10) + .5) * CELL } : f.center;
            const release = { x: p?.releaseX ?? f.releaseX, y: p?.releaseY ?? f.planeY }, progress = clamp(u, 0, 1), eased = f.key === 'fighter' ? progress : progress * .32 + progress * progress * .68;
            return { x: mix(release.x, impact.x, eased), y: mix(release.y, impact.y, eased), angle: Math.atan2(impact.y - release.y, impact.x - release.x) - Math.PI / 2, release, impact };
        }
        get pendingDuration() { const now = performance.now(); return Math.max(0, ...this.effects.map(f => f.life - this.effectElapsed(f, now))); }
        get blockingDuration() { const now = performance.now(), pending = this.state?.pending_action; return Math.max(0, pending ? pending.ends_at_ms - this.serverNow(now) : 0, ...this.effects.map(f => f.blockingAt - this.effectElapsed(f, now))); }
        get hasBlockingAnimation() { return this.blockingDuration > 0; }
        get activeAction() {
            const now = performance.now(), active = this.effects.filter(f => {
                if (!['attack', 'mine', 'intercepted'].includes(f.event.kind))
                    return false;
                const elapsed = this.effectElapsed(f, now);
                if (f.event.kind === 'mine' && elapsed < f.mineEmergeAt)
                    return false;
                return elapsed >= 0 && elapsed < f.blockingAt;
            });
            if (!active.length)
                return null;
            const f = active[active.length - 1], remaining = Math.max(0, f.blockingAt - this.effectElapsed(f, now));
            return { id: f.id, actorId: f.event.actor_id, actorName: f.actor?.player?.name || '', targetId: f.event.target_id, targetName: f.target.player?.name || '', weapon: f.event.weapon, kind: f.event.kind, phase: f.phase, endsAt: now + remaining, activeCount: active.length };
        }
        effectPhase(f) { const first = f.impacts.length ? Math.min(...f.impacts.map(p => p.at)) : 800, last = f.impacts.length ? Math.max(...f.impacts.map(p => p.at)) : 1000, release = f.releaseAt ?? Math.max(100, first - 500), t = f.elapsed; return f.event.kind === 'jammed' ? 'jammed' : f.key === 'perimeter' ? (t < first ? 'await-impact' : t < last + 600 ? 'clear-water' : 'dissipate') : f.event.kind === 'mine' ? (t < f.mineEmergeAt ? 'await-trigger' : t < f.mineDetonateAt ? 'mine-emerge' : t < f.mineCounterAt ? 'mine-detonation' : t < last + 700 ? 'mine-counterstrike' : 'dissipate') : f.key === 'radar' ? 'scan' : f.event.kind === 'intercepted' ? (t < f.interceptAt ? 'approach' : 'interception') : t < release ? 'approach' : f.key === 'nuke' && t >= f.nukeAt && t < f.detonateAt ? 'water-impact' : t < first ? 'release' : t < last + 700 ? 'impact' : 'dissipate'; }
        notifyActionChange() { const action = this.activeAction, key = action ? [action.id, action.kind, action.phase, action.activeCount].join(':') : ''; if (key === this.lastActionKey)
            return; this.lastActionKey = key; this.cb.onActionChange?.(action); this.cb.onVisualAction?.(action); }
        visualCells(b) {
            let cells = [...(b.player?.board.cells || Array(100).fill('unknown'))];
            if (this.state?.phase === 'finished' && !b.allied && !this.revealEnabled)
                cells = cells.map(kind => kind === 'ship' ? 'unknown' : kind);
            const pending = this.effects.filter(f => f.target.id === b.id);
            for (const fx of [...pending].reverse())
                for (const item of fx.impacts) {
                    if (fx.key === 'perimeter' && b.player.board.cells[item.i] !== 'cleared_water')
                        continue;
                    if (!fx.triggered.has(item.i) && fx.beforeCells[item.i] !== undefined)
                        cells[item.i] = fx.beforeCells[item.i];
                }
            // A simultaneous team volley can sink a ship through several events. Mask
            // each pending deck separately while retaining contacts already animated.
            for (const ship of b.player?.board.ships || []) {
                if (!ship.sunk || !pending.some(f => f.impacts.some(p => ship.cells.includes(p.i) && !f.triggered.has(p.i))))
                    continue;
                for (const i of ship.cells)
                    if (cells[i] === 'sunk')
                        cells[i] = 'hit';
            }
            return cells;
        }
        burst(x, y, hit, kind = 'normal', seed = 1) {
            if (!this.visiblePoint(x, y, 220))
                return;
            if (this.reduced) {
                this.ripples.push({ x, y, age: 0, life: 500, max: 26, hit });
                return;
            }
            const low = this.camera.scale < .42, limit = low ? 320 : this.camera.scale < .7 ? 720 : 1150, count = kind === 'perimeter' ? 5 : kind === 'placement' ? 7 : low ? (hit ? 13 : 9) : kind === 'nuke' ? 52 : hit ? 38 : 25;
            if (kind !== 'nuke')
                this.blasts.push({ x, y, hit, kind, seed, age: 0, life: hit ? 900 : 1200 });
            if (this.blasts.length > 56)
                this.blasts.shift();
            for (let n = 0; n < count && this.particles.length < limit; n++) {
                const a = hash(seed + n * 1.7) * TAU, speed = (hit ? 36 : 24) + hash(seed + n * 4.3) * (kind === 'nuke' ? 220 : 90), life = hit ? 500 + hash(seed + n) * 1000 : 650 + hash(seed + n) * 800;
                this.particles.push({ x, y, vx: Math.cos(a) * speed, vy: Math.sin(a) * speed - (hit ? 35 : 70), age: 0, life, size: (hit ? 1.5 : 1) + hash(seed + n * 5) * 3.2, kind: hit ? (n % 6 === 0 ? 'debris' : n % 5 === 0 ? 'smoke' : 'spark') : 'water', rotation: a });
            }
            if (kind !== 'nuke')
                this.ripples.push({ x, y, age: 0, life: hit ? 650 : 1500, max: hit ? 35 : 47, hit });
            if (this.ripples.length > 100)
                this.ripples.splice(0, this.ripples.length - 100);
            if (hit)
                for (let i = 0; i < (low ? 2 : 6) && this.particles.length < limit; i++)
                    this.particles.push({ x: x + (hash(seed + i) - .5) * 16, y, vx: -7 + (hash(seed + i + 8) - .5) * 14, vy: -15 - hash(seed + i + 2) * 22, age: 0, life: 1500 + hash(seed + i + 30) * 900, size: 6 + hash(seed + i + 10) * 11, kind: 'smoke', rotation: hash(seed + i) * TAU });
        }
        update(dt, now) {
            for (const fx of this.effects) {
                fx.elapsed = this.effectElapsed(fx, now);
                fx.start = now - fx.elapsed;
                if(fx.elapsed<0)continue;
                if(fx.awaitingLaunch){fx.awaitingLaunch=false;this.startLaunchAudio(fx);}
                fx.phase = this.effectPhase(fx);
                // Ordinary slow frames must still emit every newly crossed contact. Only a
                // genuine long pause suppresses stale cues; packet catch-up is handled above.
                const resumed = now - (fx.lastFrameAt ?? now) > 1000;
                fx.lastFrameAt = now;
                const timely = at => !resumed || fx.elapsed - at <= 180;
                if (GUNS.includes(fx.key) && !fx.gunLaunched && fx.elapsed >= fx.cannonLaunchAt) {
                    fx.gunLaunched = true;
                    if (timely(fx.cannonLaunchAt))
                        this.cb.onLaunch?.(fx.key, { pan: this.audioPan(fx.launch || fx.center), eventId: fx.id, duration: (fx.cannonAt - fx.cannonLaunchAt) / 1000, incoming: fx.event.actor_id !== this.state?.you, targetIsYou: fx.event.target_id === this.state?.you });
                }
                if (fx.key === 'fighter' && fx.bursts)
                    for (const p of fx.impacts) {
                        if (fx.elapsed < p.release || fx.bursts.has(p.i))
                            continue;
                        fx.bursts.add(p.i);
                        if (timely(p.release))
                            this.cb.onBurst?.('fighter', { pan: this.audioPan({ x: p.releaseX, y: p.releaseY }), eventId: fx.id, cellIndex: p.i, totalCells: fx.impacts.length, strength: .22 });
                    }
                if (fx.event.kind === 'mine') {
                    if (!fx.mineRevealed && fx.elapsed >= fx.mineEmergeAt) {
                        fx.mineRevealed = true;
                        if (timely(fx.mineEmergeAt)) {
                            this.ripples.push({ x: fx.mineSource.x, y: fx.mineSource.y, age: 0, life: 800, max: 22, hit: false });
                            this.cb.onMineTrigger?.({ phase: 'reveal', pan: this.audioPan(fx.mineSource), eventId: fx.id });
                        }
                    }
                    if (!fx.mineExploded && fx.elapsed >= fx.mineDetonateAt) {
                        fx.mineExploded = true;
                        if (timely(fx.mineDetonateAt)) {
                            this.burst(fx.mineSource.x, fx.mineSource.y, true, 'mine-source', Number(fx.id) * 101);
                            this.cb.onMineTrigger?.({ phase: 'detonate', pan: this.audioPan(fx.mineSource), eventId: fx.id });
                        }
                    }
                    if (!fx.mineCounterStarted && fx.elapsed >= fx.mineCounterAt) {
                        fx.mineCounterStarted = true;
                        if (timely(fx.mineCounterAt)) {
                            this.ripples.push({ x: fx.center.x, y: fx.center.y, age: 0, life: 500, max: this.reduced ? 22 : 48, hit: false });
                            this.cb.onMineTrigger?.({ phase: 'counterstrike', pan: this.audioPan(fx.center), eventId: fx.id });
                        }
                    }
                }
                if (['bomber', 'nuke'].includes(fx.key) && fx.event.kind !== 'intercepted' && !fx.released && fx.elapsed >= fx.releaseAt) {
                    fx.released = true;
                    if (timely(fx.releaseAt))
                        this.cb.onRelease?.(fx.key, { pan: this.audioPan(fx.center), eventId: fx.id });
                }
                for (const p of fx.impacts) {
                    if (fx.elapsed < p.at || fx.triggered.has(p.i))
                        continue;
                    fx.triggered.add(p.i);
                    if (!timely(p.at)) {
                        fx.skippedImpacts = (fx.skippedImpacts || 0) + 1;
                        continue;
                    }
                    const x = fx.target.x + (p.i % 10 + .5) * CELL, y = fx.target.y + (Math.floor(p.i / 10) + .5) * CELL, hit = !!p.collisionOnly || (fx.event.hits || []).includes(p.i);
                    if (fx.key === 'perimeter') {
                        this.burst(x, y, false, 'perimeter', Number(fx.id) * 100 + p.i);
                        this.cb.onPerimeterClear?.({ pan: this.audioPan({ x, y }), eventId: fx.id, cellIndex: p.i, totalCells: fx.impacts.length, first: fx.triggered.size === 1, last: fx.triggered.size === fx.impacts.length });
                        fx.clearCount = (fx.clearCount || 0) + 1;
                        continue;
                    }
                    else if (fx.key === 'nuke') {
                        if (!fx.nuclearBurst) {
                            this.burst(fx.center.x, fx.center.y, true, 'nuke', Number(fx.id) * 100 + p.i);
                            fx.nuclearBurst = true;
                        }
                    }
                    else
                        this.burst(x, y, hit, fx.event.kind === 'deployment' ? 'placement' : 'normal', Number(fx.id) * 100 + p.i);
                    this.cb.onImpact?.(fx.key, hit, { pan: this.audioPan({ x, y }), kind: fx.event.kind, eventId: fx.id, cellIndex: p.i, totalCells: fx.impacts.length, weapon: fx.key, collisionOnly: !!p.collisionOnly, first: fx.triggered.size === 1, last: fx.triggered.size === fx.impacts.length });
                    fx.soundCount = (fx.soundCount || 0) + 1;
                }
                if (fx.event.kind === 'intercepted' && fx.elapsed >= fx.interceptAt && !fx.intercepted) {
                    fx.intercepted = true;
                    if (timely(fx.interceptAt)) {
                        this.burst(fx.center.x, fx.planeY, true, 'normal', Number(fx.id));
                        this.cb.onImpact?.('aa', true, { pan: this.audioPan(fx.center), kind: fx.event.kind, eventId: fx.id });
                    }
                }
            }
            this.effects = this.effects.filter(f => f.elapsed < f.life);
            this.notifyActionChange();
            for (const p of this.particles) {
                p.age += dt;
                p.x += p.vx * dt / 1000;
                p.y += p.vy * dt / 1000;
                p.vx *= Math.pow(.985, dt / 16);
                if (p.kind === 'water' || p.kind === 'debris')
                    p.vy += 80 * dt / 1000;
                if (p.kind === 'smoke')
                    p.size += dt * .004;
            }
            this.particles = this.particles.filter(p => p.age < p.life);
            for (const r of this.ripples)
                r.age += dt;
            this.ripples = this.ripples.filter(r => r.age < r.life);
            for (const b of this.blasts)
                b.age += dt;
            this.blasts = this.blasts.filter(b => b.age < b.life);
        }
        tick(now) { if (this.dead)
            return; const elapsed = now - this.lastTime, dt = Math.min(elapsed, 50); this.lastTime = now; this.fps = mix(this.fps, 1000 / Math.max(1, elapsed), .03); this.frames++; this.update(dt, now); this.draw(now / 1000); this.raf = requestAnimationFrame(this.tick); }
        draw(time) { const c = this.ctx, w = this.viewport.width, h = this.viewport.height; c.setTransform(this.dpr, 0, 0, this.dpr, 0, 0); this.drawBackdrop(c, w, h, time); if (!this.state)
            return; if(this.perspectiveActive){this.drawPerspective(c,time);return;} this.frameFires = []; c.save(); c.translate(this.camera.x, this.camera.y); c.scale(this.camera.scale, this.camera.scale); const m=this.viewMatrix();c.transform(m.a,m.b,m.c,m.d,0,0);
            if(this.teamLayout)this.drawTeamSides(c);
            for (const b of this.boards) {
            this.drawBoard(c, b, time);
            if(this.teamLayout){
                const friendly=b.player.team_id===this.teamLayout.leftId;
                c.strokeStyle=friendly?'rgba(106,202,247,.8)':'rgba(236,140,124,.8)';
                c.lineWidth=1.5/this.camera.scale;c.strokeRect(b.x,b.y,SIZE,SIZE);
            }
        } for (const f of this.frameFires)
            this.drawFire(c, f.x, f.y, time, f.seed, f.intensity); this.drawEffects(c, time); this.drawBlasts(c); this.drawParticles(c); this.drawTeamIntents(c, time); this.drawRoutePoints(c); c.restore(); this.drawSpray(c);this.drawScreenAllyPointers(c); this.drawVignette(c, w, h); }
        drawPerspective(c,time){
            const r=this.renderer3d;
            if(r.gl.isContextLost()){
                this.perspectiveActive=false;this.gpuUnavailable=true;this.renderer3d=null;this.fit();return;
            }
            const {width:w,height:h}=this.viewport;
            r.begin(this);this.shipPass=[];this.exhausts=[];this.frameFires=[];
            const tile=r.tile,pad=16,span=SIZE+2*pad,res=(this.camera.scale*this.dpr>1.5?1024:512);
            if(tile.canvas.width!==res)tile.canvas.width=tile.canvas.height=res;
            const visible=[];
            for(const b of this.boards){
                const corners=[[0,0],[SIZE,0],[0,SIZE],[SIZE,SIZE]].map(([x,y])=>this.toView(b.x+x,b.y+y));
                if(corners.every(p=>p.depth<1))continue;
                if(corners.every(p=>p.depth>1) && (corners.every(p=>p.x< -80)||corners.every(p=>p.x>w+80)||corners.every(p=>p.y< -80)||corners.every(p=>p.y>h+80)))continue;
                visible.push(b);
                tile.setTransform(1,0,0,1,0,0);tile.clearRect(0,0,res,res);
                const k=res/span,x=b.x-pad,y=b.y-pad;
                tile.setTransform(k,0,0,k,-x*k,-y*k);
                this.drawBoard(tile,b,time);
                if(this.teamLayout){
                    tile.strokeStyle=b.allied?'#60afce':'#c78379';tile.lineWidth=1.2;
                    tile.strokeRect(b.x,b.y,SIZE,SIZE);
                }
                const aim=this.selected || this.hover;
                const aimKey=aim?.playerId===b.id?[aim.x,aim.y,aim.valid,this.weapon].join(): '';
                // Buoy lights and hull shadows update at 8 Hz. Aim changes upload immediately.
                const stamp=[res,Math.floor(time*8),this.state.revision,this.focusId,aimKey,JSON.stringify(this.multiTargets),this.camera.scale].join('|');
                r.boardSurface(tile.canvas,b,pad,span,stamp);
            }
            const onScreen=new Set(visible.map(b=>b.id));
            for(const [id,item] of r.boards)if(!onScreen.has(id)){r.gl.deleteTexture(item.texture);r.boards.delete(id);}
            for(const args of this.shipPass)r.ship(...args);
            if(this.frameFires.length || this.effects.length || this.blasts.length || this.particles.length || this.ripples.length || this.teamIntents.some(i=>i.targets?.length || i.target_id) || this.routePoints.length){
                const fx=r.overlay;
                const margin=440,flights=this.effects.filter(f=>f.flight);
                const x=Math.min(-margin,...flights.map(f=>Math.min(this.planeXAt(f,0),this.planeXAt(f,f.flight))-150));
                const right=Math.max(this.world.width+margin,...flights.map(f=>Math.max(this.planeXAt(f,0),this.planeXAt(f,f.flight))+150));
                const y=-margin,width=right-x,height=this.world.height+margin*2;
                const k=Math.min(1.35,2048/width,2048/height);
                const pw=Math.ceil(width*k),ph=Math.ceil(height*k);
                if(fx.canvas.width!==pw || fx.canvas.height!==ph){fx.canvas.width=pw;fx.canvas.height=ph;}
                fx.setTransform(1,0,0,1,0,0);fx.clearRect(0,0,pw,ph);
                fx.setTransform(pw/width,0,0,ph/height,-x*pw/width,-y*ph/height);
                for(const f of this.frameFires)this.drawFire(fx,f.x,f.y,time,f.seed,f.intensity);
                this.drawEffects(fx,time);this.drawBlasts(fx);this.drawParticles(fx);
                this.drawTeamIntents(fx,time);this.drawRoutePoints(fx);
                r.surface(fx.canvas,x,y,width,height);
            }
            c.drawImage(r.canvas,0,0,w,h);
            c.save();
            for(const stack of this.exhausts){
                for(let i=0;i<4;i++){
                    const u=(time*.32+i*.25+hash(stack.y))%1;
                    const p=this.toView(stack.x+u*u*15,stack.y+u*3,stack.z+u*21);
                    if(p.depth<1 || p.x< -40 || p.y< -40 || p.x>w+40 || p.y>h+40)continue;
                    const radius=Math.min(35,(1.6+u*5)*this.camera.scale*this.focal()/p.depth);
                    c.globalAlpha=.22*(1-u)*Math.min(u*8,1);
                    c.drawImage(this.sprites.smoke,p.x-radius,p.y-radius,radius*2,radius*2);
                }
            }
            c.restore();this.drawSpray(c);
            for(const b of visible){
                if(this.toView(b.x+SIZE/2,b.y+SIZE/2).depth>1)this.drawProjectedLabels(c,b,this.isCurrentTurn(b));
            }
            if(this.teamLayout)this.drawTeamSides(c);
            this.drawBoardPointers(c);
            this.drawScreenAllyPointers(c);this.drawVignette(c,w,h);
        }
        drawTeamSides(c){
            const layout=this.teamLayout,scale=this.camera.scale;
            if(!this.perspectiveActive)line(c,layout.mid,layout.headY,layout.mid,this.world.height-16,'rgba(197,218,220,.49)',1.5/scale);
            layout.centers.forEach((x,i)=>{
                let p=this.toView(x,layout.headY);
                if(this.viewMode==='3d'){
                    const side=this.boards.filter(b=>(b.player.team_id===layout.leftId)===(i===0));
                    const corners=side.flatMap(b=>[[0,0],[SIZE,0],[0,SIZE],[SIZE,SIZE]].map(([dx,dy])=>this.toView(b.x+dx,b.y+dy)));
                    const xs=corners.map(v=>v.x);
                    p={x:(Math.min(...xs)+Math.max(...xs))/2,y:Math.min(...corners.map(v=>v.y))-54};
                }
                c.save();c.setTransform(this.dpr,0,0,this.dpr,this.dpr*p.x,this.dpr*p.y);
                c.font='600 14px Interface,sans-serif';c.textAlign='center';c.textBaseline='top';
                c.fillStyle=i?'#ffb29f':'#9ddfff';c.fillText(layout.labels[i],0,0);c.restore();
            });
        }
        drawBackdrop(c, w, h, time) {
            if(!window.FleetOcean){c.fillStyle="#0d202d";c.fillRect(0,0,w,h);return;}
            window.FleetOcean.draw(c,w,h,this.reduced ? 0 : time,Boolean(this.harbor),this.camera,this.camera?this.viewMatrix():null,this.perspectiveActive?1/(this.focal()*Math.tan(this.orbitPitch)):0);
        }
        boardSprite(own) {
            if (!this.boardCache)
                this.boardCache = {};
            const key = own ? 'own' : 'enemy';
            if (this.boardCache[key])
                return this.boardCache[key];
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 768;
            const c = canvas.getContext('2d');
            c.scale(2, 2);
            const x = 32, y = 32;
            c.fillStyle=own ? 'rgba(58,115,132,.12)' : 'rgba(41,76,92,.10)';
            c.fillRect(x,y,SIZE,SIZE);
            c.lineWidth = .8;
            c.strokeStyle = own ? 'rgba(178,223,227,.67)' : 'rgba(164,211,219,.63)';
            c.beginPath();
            for (let i = 0; i <= 10; i++) {
                c.moveTo(x + i * CELL, y);
                c.lineTo(x + i * CELL, y + SIZE);
                c.moveTo(x, y + i * CELL);
                c.lineTo(x + SIZE, y + i * CELL);
            }
            c.stroke();
            this.boardCache[key] = canvas;
            return canvas;
        }
        drawVignette(c, w, h) { const g = c.createLinearGradient(0, 0, 0, h); g.addColorStop(0, 'rgba(2,8,14,.32)'); g.addColorStop(.15, 'rgba(2,8,14,0)'); g.addColorStop(.85, 'rgba(2,8,14,0)'); g.addColorStop(1, 'rgba(2,8,14,.28)'); c.fillStyle = g; c.fillRect(0, 0, w, h); }
        drawBoard(c, b, time) {
            if (this.reduced)
                time = 0;
            const p = b.player;
            if (!p)
                return;
            const x = b.x, y = b.y, own = b.own, focused = this.focusId === b.id, turn = this.isCurrentTurn(b), alive = p.alive, cells = this.visualCells(b), reveal = this.revealEnabled && this.state.phase === 'finished' && this.state.reveal_all === true;
            c.save();
            {
                c.fillStyle=b.allied?'rgba(58,115,132,.12)':'rgba(41,76,92,.10)';
                c.fillRect(x,y,SIZE,SIZE);
                c.beginPath();c.strokeStyle='rgba(163,199,210,.48)';
                c.lineWidth=clamp(.8/this.camera.scale,.55,2.4);
                for(let i=1;i<10;i++){
                    c.moveTo(x+i*CELL,y);c.lineTo(x+i*CELL,y+SIZE);
                    c.moveTo(x,y+i*CELL);c.lineTo(x+SIZE,y+i*CELL);
                }
                c.stroke();
            }
            c.strokeStyle = focused ? '#c5ac72' : own ? '#698c91' : '#416170';
            c.lineWidth = focused ? 1.6 : 1;
            if(!this.teamLayout)c.strokeRect(x - .5, y - .5, SIZE + 1, SIZE + 1);
            if (turn && !this.teamLayout) {
                c.save();
                c.strokeStyle = '#7ed6dc';
                c.lineWidth = 2.2;
                c.shadowColor = 'rgba(102,209,221,.25)';
                c.shadowBlur = 6;
                c.strokeRect(x - 10, y - 10, SIZE + 20, SIZE + 20);
                c.shadowBlur = 0;
                c.lineWidth = 3.1;
                const l = 21;
                for (const [xx, yy, sx, sy] of [[x - 12, y - 12, 1, 1], [x + SIZE + 12, y - 12, -1, 1], [x - 12, y + SIZE + 12, 1, -1], [x + SIZE + 12, y + SIZE + 12, -1, -1]]) {
                    path(c, [[xx + sx * l, yy], [xx, yy], [xx, yy + sy * l]]);
                    c.stroke();
                }
                c.restore();
            }
            const hulls = (p.board.ships || []).filter(s => own || b.allied || reveal || s.sunk && s.cells.every(i => cells[i] === 'sunk'));
            const matrix=this.viewMatrix();
            const depth=ship=>{
                const first=ship.cells[0],last=ship.cells[ship.cells.length-1];
                return matrix.b*(first%10+last%10)+matrix.d*(Math.floor(first/10)+Math.floor(last/10));
            };
            hulls.sort((a,b)=>depth(a)-depth(b));
            for (const ship of hulls) {
                const sunk = ship.sunk && ship.cells.every(i => cells[i] === 'sunk');
                c.save();
                if (reveal && !b.allied && !sunk)
                    c.globalAlpha = this.reduced ? 1 : clamp((performance.now() - this.revealStartedAt) / 300, 0, 1);
                this.drawShip(c, b, ship, sunk, cells, time);
                c.restore();
            }
            for (let i = 0; i < 100; i++) {
                const kind = cells[i], cx = x + (i % 10 + .5) * CELL, cy = y + (Math.floor(i / 10) + .5) * CELL;
                if (kind === 'water') {
                    circle(c, cx, cy, 1.8, '#73959f');
                }
                else if (kind === 'cleared_water') {
                    c.strokeStyle = '#759da6';
                    c.lineWidth = 1.1;
                    c.beginPath();
                    c.arc(cx, cy, 2.4, 0, TAU);
                    c.stroke();
                }
                else if (kind === 'hit') {
                    line(c, cx - 5, cy - 5, cx + 5, cy + 5, '#e39778', 2.4);
                    line(c, cx + 5, cy - 5, cx - 5, cy + 5, '#e39778', 2.4);
                    circle(c, cx, cy, 1.4, '#ffe0ae');
                }
                else if (kind === 'contact') {
                    c.strokeStyle = '#e7bb72';
                    c.lineWidth = 1.5;
                    c.beginPath();
                    c.arc(cx, cy, 7, 0, TAU);
                    c.stroke();
                    circle(c, cx, cy, 2.3, '#e7bb72');
                }
                else if (kind === 'scanned_water') {
                    c.strokeStyle = '#739995';
                    c.lineWidth = .8;
                    c.beginPath();
                    c.arc(cx, cy, 3, 0, TAU);
                    c.stroke();
                }
                else if (kind === 'mine')
                    this.drawMine(c, cx, cy, time);
                else if (kind === 'aa')
                    this.drawAA(c, cx, cy);
                else if (kind === 'decoy')
                    this.drawDecoy(c, cx, cy);
            }
            const selection = this.hover?.valid === false ? this.hover : this.selected || this.hover;
            if (selection?.playerId === b.id)
                this.drawAim(c, b, selection, selection.weapon || this.weapon);
            if (this.weapon === 'multishot')
                this.multiTargets.forEach((aim, n) => { if (aim.playerId !== b.id)
                    return; this.drawAim(c, b, aim, 'multishot', { number: n + 1 }); });
            if (focused) {
                c.strokeStyle = '#d5bc7b';
                c.lineWidth = 2;
                const l = 13;
                for (const [xx, yy, sx, sy] of [[x - 5, y - 5, 1, 1], [x + SIZE + 5, y - 5, -1, 1], [x - 5, y + SIZE + 5, 1, -1], [x + SIZE + 5, y + SIZE + 5, -1, -1]]) {
                    path(c, [[xx + sx * l, yy], [xx, yy], [xx, yy + sy * l]]);
                    c.stroke();
                }
            }
            if(!this.perspectiveActive)this.drawBoardLabels(c, b, turn);
            c.restore();
        }
        connectionBadge(p) { if (p.connection_status === 'server')
            return { bars: 4, label: 'БОТ', color: '#83a99b' }; if (p.connected === false || p.connection_status === 'offline')
            return { bars: 0, label: 'ОФЛАЙН', color: '#aa7a69' }; if (typeof p.ping_ms !== 'number' || !Number.isFinite(p.ping_ms))
            return { bars: 0, label: '...', color: '#718b95' }; const ms = Math.max(0, Math.round(p.ping_ms)), bars = ms <= 80 ? 4 : ms <= 160 ? 3 : ms <= 300 ? 2 : 1; return { bars, label: ms + ' мс', color: bars >= 3 ? '#83a99b' : bars === 2 ? '#b8a675' : '#b77c65' }; }
        truncateLabel(c, text, width) {
            text = String(text ?? '');
            if (width <= 0)
                return '';
            if (c.measureText(text).width <= width)
                return text;
            const glyphs = [...text], ellipsis = '…';
            if (c.measureText(ellipsis).width > width)
                return '';
            let lo = 0, hi = glyphs.length;
            while (lo < hi) {
                const middle = Math.ceil((lo + hi) / 2);
                if (c.measureText(glyphs.slice(0, middle).join('') + ellipsis).width <= width)
                    lo = middle;
                else
                    hi = middle - 1;
            }
            return glyphs.slice(0, lo).join('') + ellipsis;
        }
        drawConnection(c, p, x, y, width, zoom = 1) {
            const info = this.connectionBadge(p);
            c.save();
            for (let i = 0; i < 4; i++) {
                const h = (3 + i * 2) * zoom;
                c.fillStyle = i < info.bars ? info.color : '#314a53';
                c.fillRect(x + i * 4 * zoom, y + 4.5 * zoom - h, 2.1 * zoom, h);
            }
            c.textAlign = 'left';
            c.textBaseline = 'middle';
            c.font = 13 * zoom + 'px Terminal,monospace';
            c.fillStyle = info.color;
            const available = width - 21 * zoom, label = c.measureText(info.label).width > available ? info.label.replace(' мс', '') : info.label;
            c.fillText(this.truncateLabel(c, label, available), x + 21 * zoom, y);
            c.restore();
        }
        drawFleetInventory(c,b,size,zoom){
            const standard=[4,3,3,2,2,2,1,1,1,1],p=b.player,sunk=(p.board?.ships||[]).filter(s=>s.sunk).map(s=>s.cells.length),items=standard.map(len=>({len,sunk:false}));
            for(const len of sunk){const entry=items.find(v=>v.len===len&&!v.sunk);if(entry)entry.sunk=true;}
            c.save();c.textBaseline='middle';const unit=size/10,baseline=size+20*zoom;
            for(let i=0;i<items.length;i++){
                const v=items[i],icon=this.hullSprite(v.len,v.sunk,0,Math.max(1,this.camera.scale)),x=i*unit+unit*.5;
                c.save();c.translate(x,baseline);c.rotate(-Math.PI/2);c.globalAlpha=v.sunk?.85:1;
                c.drawImage(icon,-10*zoom,-(v.len*2.6+5)*zoom,20*zoom,(v.len*5.2+10)*zoom);
                c.restore();
                if(v.sunk){c.strokeStyle='#c77757';c.lineWidth=1*zoom;line(c,x-4*zoom,baseline-4*zoom,x+4*zoom,baseline+4*zoom,'#c77757',.8*zoom);}
            }
            c.restore();
        }
        drawProjectedLabels(c,b,turn){
            const project=(x,y)=>this.toView(b.x+x,b.y+y);
            const corners=[project(0,0),project(SIZE,0),project(0,SIZE),project(SIZE,SIZE)];
            const left=Math.min(...corners.map(p=>p.x)),right=Math.max(...corners.map(p=>p.x));
            const top=Math.min(...corners.map(p=>p.y)),bottom=Math.max(...corners.map(p=>p.y));
            const width=right-left,player=b.player,zoom=this.camera.scale;
            c.save();c.setTransform(this.dpr,0,0,this.dpr,0,0);
            c.textBaseline='middle';c.font='11px Interface,sans-serif';c.textAlign='center';
            c.fillStyle='#a8c0c9';
            const m=this.viewMatrix();
            const axis=(dx,dy,nx,ny,letters)=>{
                const step=Math.max(1,Math.ceil(16/(CELL*zoom*Math.hypot(dx,dy))));
                const normal=Math.hypot(nx,ny);
                for(let i=0;i<10;i+=step){
                    const p=project(letters?(i+.5)*CELL:0,letters?0:(i+.5)*CELL);
                    c.fillText(letters?'ABCDEFGHIJ'[i]:String(i+1),p.x+nx*11/normal,p.y+ny*11/normal);
                }
            };
            axis(m.a,m.b,m.b,-m.a,true);axis(m.c,m.d,-m.d,m.c,false);
            if(this.viewMode==='3d'){
                c.fillStyle=b.allied?'#9ddfff':'#ffb29f';c.textAlign='left';
                c.font='600 13px Interface,sans-serif';c.fillText(this.truncateLabel(c,player.name,width),left,top-24);c.restore();return;
            }
            const status=!player.alive?'Выбыл':turn?(this.state.pending_action?'Атакует':player.planned?'Готов':'Выбирает'):b.own?'Ваш флот':'';
            c.font='12px Interface,sans-serif';
            const tagWidth=c.measureText(status).width;
            c.fillStyle='#c0d0d5';c.textAlign='right';c.fillText(status,right,top-29);
            c.textAlign='left';c.font='600 15px Interface,sans-serif';c.fillStyle='#e2ebec';
            c.fillText(this.truncateLabel(c,player.name,width-tagWidth-9),left,top-29);
            c.font='12px Interface,sans-serif';c.fillStyle='#9cb6bf';
            const fleet=player.remaining_ships==null?'':('Корабли  '+player.remaining_ships);
            const details=[fleet,b.allied && player.jammer_active?'Помеха':''].filter(Boolean).join('   ·   ');
            c.fillText(this.truncateLabel(c,details,width*.68),left,bottom+15);
            const connection=this.connectionBadge(player);
            if(connection.label!=='...'){
                c.textAlign='right';c.fillStyle=connection.color;c.fillText(connection.label,right,bottom+15);
            }
            c.restore();
        }
        drawBoardLabels(c, b, turn) {
            this.drawProjectedLabels(c,b,turn);
        }
        isCurrentTurn(board) { return this.state?.phase === 'battle' && !!board.player?.alive && (this.state.format === 'teams' ? board.player.team_id === this.state.current_team_id : this.state.current_player_id === board.id); }
        crosshair(c, x, y, color = '#f0d7a1', valid = true) { c.strokeStyle = color; c.lineWidth = 1.3; c.beginPath(); c.arc(x, y, 8, 0, TAU); c.stroke(); if (valid) {
            for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]])
                line(c, x + dx * 11, y + dy * 11, x + dx * 16, y + dy * 16, color, 1.2);
            circle(c, x, y, 1.3, color);
        }
        else {
            line(c, x - 5, y - 5, x + 5, y + 5, color, 1.5);
            line(c, x + 5, y - 5, x - 5, y + 5, color, 1.5);
        } }
        drawAim(c, b, aim, weapon, options = {}) {
            if (weapon === 'jammer')
                return;
            const index = aim.index ?? aim.y * 10 + aim.x, actor = options.actorId ?? this.state.you, defensive = DEFENSE.includes(weapon);
            const side = defensive ? b.id === actor : !b.allied, anchorKind = b.player.board.cells[index];
            const valid = !!b.player.alive && side && (!['cannon','multishot'].includes(weapon)||!RESOLVED.includes(anchorKind)) && (!defensive || anchorKind === 'unknown');
            const color = options.color || ((weapon === 'nuke') ? '#eda458' : '#e5cf92');
            c.save();
            if (options.remote)
                c.setLineDash(options.committed ? [] : [4, 3]);
            for (const i of footprint(weapon, aim.x, aim.y)) {
                const kind = b.player.board.cells[i], fresh = (weapon==='radar'||!RESOLVED.includes(kind)) && (!defensive || kind === 'unknown'), usable = valid && fresh;
                const x = b.x + (i % 10) * CELL, y = b.y + Math.floor(i / 10) * CELL, tone = usable ? color : fresh ? '#7c9097' : '#ee887b';
                c.globalAlpha = options.remote ? .68 : 1;
                c.fillStyle = usable ? color + '22' : fresh ? '#84969d0a' : '#d8615719';
                c.fillRect(x + 1, y + 1, CELL - 2, CELL - 2);
                c.strokeStyle = tone;
                c.lineWidth = options.remote ? 1.1 : .9;
                c.strokeRect(x + 2, y + 2, CELL - 4, CELL - 4);
                if (!fresh) {
                    c.globalAlpha = .5;
                    line(c, x + 7, y + 7, x + CELL - 7, y + CELL - 7, tone, .8);
                    line(c, x + CELL - 7, y + 7, x + 7, y + CELL - 7, tone, .8);
                }
            }
            c.globalAlpha = 1;
            c.setLineDash([]);
            const x = b.x + (aim.x + .5) * CELL, y = b.y + (aim.y + .5) * CELL;
            this.crosshair(c, x, y, valid ? color : '#f18b7e', valid);
            if (options.number) {
                c.save();
                c.translate(x, y);
                c.scale(1 / this.camera.scale, 1 / this.camera.scale);
                c.fillStyle = '#0a1d26';
                c.fillRect(7, -20, 20, 19);
                c.fillStyle = color;
                c.textAlign = 'center';
                c.textBaseline = 'middle';
                c.font = '13px Terminal,monospace';
                c.fillText(String(options.number), 17, -10);
                c.restore();
            }
            c.restore();
            return valid;
        }
        drawTeamIntents(c, time) {
            const groups = new Map();
            for (const intent of this.teamIntents) {
                if (this.state.players.find(p => p.id === intent.player_id)?.team_id !== this.state.current_team_id)
                    continue;
                const aims = intent.weapon === 'multishot' ? intent.targets : [{ target_id: intent.target_id, x: intent.x, y: intent.y }];
                for (const aim of aims) {
                    const b = this.boards.find(b => b.id === aim.target_id);
                    if (!b || !Number.isInteger(aim.x) || !Number.isInteger(aim.y) || aim.x < 0 || aim.x > 9 || aim.y < 0 || aim.y > 9 || intent.weapon === 'jammer')
                        continue;
                    this.drawAim(c, b, aim, intent.weapon, { actorId: intent.player_id, color: intent.cursor_color, remote: true, committed: intent.committed });
                    const key = b.id + ':' + aim.x + ':' + aim.y, group = groups.get(key) || { board: b, x: aim.x, y: aim.y, players: [] };
                    if (!group.players.some(p => p.player_id === intent.player_id))
                        group.players.push(intent);
                    groups.set(key, group);
                }
            }
            for (const group of groups.values()) {
                c.save();
                const unit = 1 / this.camera.scale;
                c.translate(group.board.x + (group.x + .5) * CELL + 18 * unit, group.board.y + (group.y + .5) * CELL - 16 * unit);
                c.scale(unit, unit);
                c.font = '14px Interface,sans-serif';
                c.textBaseline = 'middle';
                c.textAlign = 'left';
                const width = Math.max(80, ...group.players.map(p => Math.min(190, c.measureText(p.nickname || 'Союзник').width + 31))), row = 25;
                c.fillStyle = 'rgba(6,23,31,.94)';
                c.fillRect(0, 0, width, group.players.length * row);
                c.strokeStyle = '#4b737c';
                c.lineWidth = .7;
                c.strokeRect(.5, .5, width - 1, group.players.length * row - 1);
                group.players.forEach((p, i) => { if (i)
                    line(c, 0, i * row, width, i * row, '#294851', .6); c.fillStyle = p.cursor_color; c.fillRect(6, i * row + 8, 3, 9); c.fillText(this.truncateLabel(c, p.nickname || 'Союзник', width - 31), 15, i * row + 12.5); if (p.committed) {
                    c.strokeStyle = p.cursor_color;
                    c.lineWidth = 1.2;
                    path(c, [[width - 12, i * row + 12], [width - 9, i * row + 15], [width - 4, i * row + 8]]);
                    c.stroke();
                } });
                c.restore();
            }
            if(!this.perspectiveActive)this.drawBoardPointers(c);
        }
        drawBoardPointers(c){
            const now = performance.now();
            for (const [id, data] of this.remotePointers) {
                const intent = data.intent;
                if (!intent || id === this.state.you)
                    continue;
                if (data.previous && now - data.previous.at < 150)
                    this.drawAllyPointer(c, data.previous, intent, this.reduced ? 0 : 1 - (now - data.previous.at) / 150);
                const alpha = data.leavingAt !== undefined ? clamp(1 - (now - data.leavingAt) / 150, 0, 1) : this.reduced ? 1 : clamp((now - data.fadeInAt) / 140, 0, 1);
                if (alpha > 0 && data.to.board_id)
                    this.drawAllyPointer(c, this.remotePointerAt(data, now), intent, alpha);
                if (data.leavingAt !== undefined && alpha <= 0)
                    this.remotePointers.delete(id);
            }
        }
        drawScreenAllyPointers(c) {
            if (this.state?.format !== 'teams') return;
            const now=performance.now(),w=this.viewport.width,h=this.viewport.height;
            for(const [id,pointer] of this.remotePointers){
                if(id===this.state.you || pointer.to.board_id || pointer.to.screen_x===null || !pointer.intent)continue;
                const alpha=pointer.leavingAt!==undefined?clamp(1-(now-pointer.leavingAt)/180,0,1):1;
                if(alpha<=0)continue;
                const pos=this.remotePointerAt(pointer,now),actor=pointer.intent;
                c.save();c.globalAlpha=alpha;c.translate(pos.screen_x*w,pos.screen_y*h);
                window.AbyssCursor?.draw(c,0,0,actor.cursor_color,28);
                c.font='13px Interface,sans-serif';c.textAlign='left';c.textBaseline='middle';
                const name=actor.nickname||'Союзник',page=actor.ui_page&&actor.ui_page!=='battle'?' / '+({modal:'МЕНЮ',results:'СТАТИСТИКА',directory:'КОМНАТЫ',lobby:'ПОДГОТОВКА'}[actor.ui_page]||'В МЕНЮ'):'';
                const width=Math.min(245,Math.max(80,c.measureText(name+page).width+18));
                c.fillStyle='rgba(6,23,31,.94)';c.fillRect(2,31,width,24);
                c.fillStyle=actor.cursor_color;c.fillText(this.truncateLabel(c,name+page,width-14),9,43);
                c.restore();
            }
        }
        drawAllyPointer(c, cursor, intent, alpha) {
            const b = this.boards.find(b => b.id === cursor.board_id);
            if (!b)
                return;
            c.save();
            c.globalAlpha = alpha;
            const position=this.toView(b.x+cursor.x*CELL,b.y+cursor.y*CELL);
            const size=clamp(this.camera.scale,.55,1.8);
            c.setTransform(this.dpr*size,0,0,this.dpr*size,this.dpr*position.x,this.dpr*position.y);
            window.AbyssCursor?.draw(c, 0, 0, intent.cursor_color, 28);
            c.font = '14px Interface,sans-serif';
            c.textBaseline = 'middle';
            c.textAlign = 'left';
            const width = Math.min(194, c.measureText(intent.nickname || 'Союзник').width + 12);
            c.fillStyle = 'rgba(5,21,29,.9)';
            c.fillRect(1, 29, width, 23);
            c.fillStyle = intent.cursor_color;
            c.fillText(this.truncateLabel(c, intent.nickname || 'Союзник', width - 12), 7, 40.5);
            if (intent.ui_page && intent.ui_page !== 'battle') { c.font = '11px Terminal,monospace'; c.fillStyle = '#b3c9c8'; c.fillText(this.truncateLabel(c, {modal:'ОТКРЫТО МЕНЮ',results:'СТАТИСТИКА',directory:'КОМНАТЫ',lobby:'ПОДГОТОВКА'}[intent.ui_page] || 'В МЕНЮ', width - 12), 7, 61); }
            c.restore();
        }
        makeSprites() {
            this.sprites = {};
            const soft = (name, colors, seed = 1) => {
                const canvas = document.createElement('canvas');
                canvas.width = canvas.height = 128;
                const c = canvas.getContext('2d');
                const g = c.createRadialGradient(64, 64, 0, 64, 64, 55);
                for (const [stop, color] of colors)
                    g.addColorStop(stop, color);
                c.fillStyle = g;
                c.fillRect(0, 0, 128, 128);
                if (name.startsWith('smoke')) {
                    c.globalCompositeOperation = 'source-atop';
                    for (let i = 0; i < 18; i++) {
                        const x = 28 + hash(seed + i) * 72, y = 25 + hash(seed + i * 3 + 9) * 78, r = 8 + hash(seed + i + 26) * 24, shade = c.createRadialGradient(x, y, 0, x, y, r);
                        shade.addColorStop(0, i % 2 ? 'rgba(75,77,72,.25)' : 'rgba(5,9,10,.32)');
                        shade.addColorStop(1, 'rgba(15,18,18,0)');
                        c.fillStyle = shade;
                        c.fillRect(x - r, y - r, r * 2, r * 2);
                    }
                }
                this.sprites[name] = canvas;
            };
            soft('smoke', [[0, 'rgba(26,29,28,.95)'], [.4, 'rgba(33,36,35,.88)'], [.72, 'rgba(38,40,37,.5)'], [1, 'rgba(40,42,38,0)']], 4);
            soft('smoke2', [[0, 'rgba(19,23,24,.92)'], [.45, 'rgba(29,33,32,.8)'], [.8, 'rgba(39,42,38,.32)'], [1, 'rgba(43,45,41,0)']], 17);
            soft('smokeWarm', [[0, 'rgba(68,44,28,.9)'], [.4, 'rgba(60,43,29,.8)'], [.74, 'rgba(48,41,32,.45)'], [1, 'rgba(44,40,32,0)']], 31);
            soft('flame', [[0, 'rgba(255,244,179,.98)'], [.15, 'rgba(255,211,91,.98)'], [.38, 'rgba(255,133,30,.87)'], [.64, 'rgba(233,63,12,.47)'], [1, 'rgba(173,28,5,0)']]);
            soft('hot', [[0, 'rgba(255,255,221,1)'], [.22, 'rgba(255,224,132,.98)'], [.5, 'rgba(255,153,43,.62)'], [1, 'rgba(230,68,11,0)']]);
            soft('glow', [[0, 'rgba(255,119,23,.32)'], [.35, 'rgba(246,81,16,.17)'], [1, 'rgba(220,53,5,0)']]);
            soft('splash', [[0, 'rgba(221,248,241,.8)'], [.36, 'rgba(177,223,227,.38)'], [1, 'rgba(142,196,211,0)']]);
        }
        hullSprite(len, sunk, damage, pixelRatio = 2) {
            if (window.NavalModels3D)
                return window.NavalModels3D.getShip(len, sunk, damage, pixelRatio);
            if (!this.hullCache)
                this.hullCache = new Map();
            const key = len + ':' + Number(sunk) + ':' + damage;
            if (this.hullCache.has(key))
                return this.hullCache.get(key);
            const canvas = document.createElement('canvas'), sw = 48, sh = CELL * len + 16;
            canvas.width = sw * 2;
            canvas.height = sh * 2;
            const c = canvas.getContext('2d');
            c.scale(2, 2);
            c.translate(24, 12);
            const L = CELL * len - 8, B = len === 4 ? 24 : len === 3 ? 19.5 : len === 2 ? 14.5 : 13.8;
            const hull = () => {
                c.beginPath();
                c.moveTo(0, 0);
                if (len === 4) {
                    c.bezierCurveTo(3.8, 5, 8, 11, 10.8, 20);
                    c.lineTo(B / 2, 32);
                    c.lineTo(B / 2, L - 22);
                    c.lineTo(10, L - 7);
                    c.lineTo(7.5, L);
                    c.lineTo(-7.5, L);
                    c.lineTo(-10, L - 7);
                    c.lineTo(-B / 2, L - 22);
                    c.lineTo(-B / 2, 32);
                    c.lineTo(-10.8, 20);
                    c.bezierCurveTo(-8, 11, -3.8, 5, 0, 0);
                }
                else if (len === 3) {
                    c.lineTo(4, 8);
                    c.lineTo(8, 19);
                    c.lineTo(B / 2, 29);
                    c.lineTo(B / 2, L - 18);
                    c.lineTo(7.4, L - 5);
                    c.lineTo(5.5, L);
                    c.lineTo(-5.5, L);
                    c.lineTo(-7.4, L - 5);
                    c.lineTo(-B / 2, L - 18);
                    c.lineTo(-B / 2, 29);
                    c.lineTo(-8, 19);
                    c.lineTo(-4, 8);
                }
                else if (len === 2) {
                    c.lineTo(2.6, 6);
                    c.lineTo(5.5, 15);
                    c.lineTo(B / 2, 25);
                    c.lineTo(B / 2, L - 11);
                    c.lineTo(5.3, L);
                    c.lineTo(-5.3, L);
                    c.lineTo(-B / 2, L - 11);
                    c.lineTo(-B / 2, 25);
                    c.lineTo(-5.5, 15);
                    c.lineTo(-2.6, 6);
                }
                else {
                    c.lineTo(5.7, 7.5);
                    c.lineTo(B / 2, 15);
                    c.lineTo(5.1, L);
                    c.lineTo(-5.1, L);
                    c.lineTo(-B / 2, 15);
                    c.lineTo(-5.7, 7.5);
                }
                c.closePath();
            };
            hull();
            c.shadowColor = 'rgba(0,5,9,.75)';
            c.shadowBlur = 2;
            c.shadowOffsetX = 1.5;
            c.shadowOffsetY = 2;
            c.fillStyle = sunk ? '#6c322a' : '#3e5b65';
            c.fill();
            c.shadowBlur = 0;
            c.shadowOffsetX = c.shadowOffsetY = 0;
            c.strokeStyle = sunk ? '#c16b4b' : '#95b0ad';
            c.lineWidth = .85;
            c.stroke();
            c.save();
            c.clip();
            const hullShade = c.createLinearGradient(-B / 2, 0, B / 2, 0);
            hullShade.addColorStop(0, sunk ? '#351f20' : '#314c59');
            hullShade.addColorStop(.14, sunk ? '#9a4933' : '#8fa39a');
            hullShade.addColorStop(.4, sunk ? '#74372c' : '#768b86');
            hullShade.addColorStop(.68, sunk ? '#5c322b' : '#566e72');
            hullShade.addColorStop(1, sunk ? '#261f22' : '#293f4b');
            c.fillStyle = hullShade;
            c.fillRect(-B / 2, 0, B, L);
            c.save();
            c.translate(0, L * .035);
            c.scale(.79, .925);
            hull();
            c.fillStyle = sunk ? '#4c2b26' : len === 4 ? '#7d897c' : len === 3 ? '#718782' : '#607d80';
            c.fill();
            c.strokeStyle = sunk ? '#a95b3d' : '#acb8a5';
            c.lineWidth = .5;
            c.stroke();
            c.restore();
            if (len >= 2) {
                for (let j = 7; j < L - 3; j += 4.5)
                    line(c, -B * .31, j, B * .31, j, sunk ? 'rgba(9,12,13,.4)' : 'rgba(27,48,55,.21)', .5);
                line(c, -B * .35, 21, -B * .35, L - 9, sunk ? '#542f28' : '#a9b5a6', .55);
                line(c, B * .35, 21, B * .35, L - 9, sunk ? '#3e2826' : '#3c5a63', .65);
            }
            const panel = (x, y, w, h, tone) => { c.fillStyle = 'rgba(0,7,10,.5)'; c.fillRect(x + 1.3, y + 1.5, w, h); c.fillStyle = sunk ? '#47302a' : tone || '#a6b1a2'; c.fillRect(x, y, w, h); line(c, x, y, x + w, y, sunk ? '#a25d40' : '#ccd0b8', .6); line(c, x + w, y, x + w, y + h, sunk ? '#281f20' : '#314b57', .8); };
            const turret = (x, y, r, barrels, angle = 0) => { c.save(); c.translate(x, y); c.rotate(angle); circle(c, 1.3, 1.5, r + 1.2, 'rgba(0,8,11,.48)'); circle(c, 0, 0, r + 1, sunk ? '#532b25' : '#334f5a'); path(c, [[-r, -r * .25], [-r * .67, -r * .85], [r * .67, -r * .85], [r, -r * .25], [r * .8, r * .8], [-r * .8, r * .8]], true); c.fillStyle = sunk ? '#72402e' : '#a3b1a4'; c.fill(); c.strokeStyle = sunk ? '#bb6f48' : '#c4cbb6'; c.lineWidth = .55; c.stroke(); line(c, -r * .7, r * .3, r * .7, r * .3, sunk ? '#482c27' : '#5c7478', .65); for (let n = 0; n < barrels; n++) {
                const xx = (n - (barrels - 1) / 2) * (barrels === 3 ? 2.45 : 2.7);
                line(c, xx + 0.7, -r * .5, xx + 0.7, -r - 7.5, 'rgba(0,7,10,.5)', 1.7);
                line(c, xx, -r * .5, xx, -r - 7.5, sunk ? '#945136' : '#cad0b6', 1.25);
                circle(c, xx, -r - 7.5, .75, sunk ? '#271f1c' : '#344e56');
            } c.restore(); };
            const funnel = (y, w, h) => { panel(-w / 2, y, w, h, '#84948b'); c.fillStyle = sunk ? '#121b1e' : '#233e48'; c.beginPath(); c.ellipse(0, y + 1.5, w / 2 - 1, 2.1, 0, 0, TAU); c.fill(); line(c, -w / 2 + 1, y + h - 2, w / 2 - 1, y + h - 2, sunk ? '#352725' : '#c1c6ad', .6); };
            const bridge = (y, w, h) => { panel(-w / 2, y, w, h, '#879b91'); panel(-w * .37, y - 3, w * .74, h * .45, '#bcc2ad'); c.fillStyle = sunk ? '#1a2426' : '#173e51'; c.fillRect(-w * .32, y - 1, w * .64, 2); for (let i = 0; i < 3; i++)
                line(c, -w * .25 + i * w * .25, y - 1, -w * .25 + i * w * .25, y + 1, sunk ? '#71422f' : '#aabdb2', .55); panel(-w * .27, y + h * .45, w * .54, h * .43, '#a5b3a5'); };
            const mast = (y, span) => { line(c, 1, y - 6, 1, y + 8, 'rgba(0,8,11,.65)', 1.8); line(c, 0, y - 7, 0, y + 6, sunk ? '#8f5a3f' : '#d0d0b4', .9); line(c, -span, y - 3, span, y - 3, sunk ? '#854c37' : '#aebcae', .9); line(c, -span * .7, y + 2, span * .7, y + 2, sunk ? '#5d352b' : '#819b98', .6); circle(c, 0, y - 7, 1, sunk ? '#cd784d' : '#e0d0a2'); };
            if (len === 4) {
                turret(0, 25, 5.1, 3);
                turret(0, 41, 5, 3);
                bridge(54, 13.2, 15);
                mast(71, 7.8);
                funnel(75, 7.5, 9);
                turret(0, 94, 5, 3, Math.PI);
                turret(0, 108, 4.6, 3, Math.PI);
                for (const sy of [52, 79])
                    for (const sx of [-8.7, 8.7]) {
                        circle(c, sx, sy, 1.6, sunk ? '#42332b' : '#bcc1a8');
                        line(c, sx, sy, sx, sy - 3, sunk ? '#8f5538' : '#d3cfb2', .7);
                    }
                for (const sx of [-8.2, 8.2]) {
                    panel(sx - 1.6, 64, 3.2, 9, '#929f8b');
                    line(c, sx, 65, sx, 72, sunk ? '#211e1d' : '#344f53', .65);
                }
            }
            else if (len === 3) {
                turret(0, 22, 4.2, 2);
                bridge(35, 10.5, 13);
                mast(50, 6.6);
                funnel(54, 6.5, 7);
                funnel(64, 6, 6);
                turret(0, 76, 3.9, 2, Math.PI);
                for (const sx of [-6.6, 6.6]) {
                    panel(sx - 1.1, 53, 2.2, 11, '#abb4a0');
                    line(c, sx, 56, sx, 61, sunk ? '#322723' : '#4c6667', .5);
                }
                line(c, -5, 30, 5, 30, sunk ? '#7f4430' : '#b0bda7', .75);
            }
            else if (len === 2) {
                turret(0, 15, 3.2, 1);
                bridge(25, 8, 9);
                funnel(34, 4.8, 4.4);
                c.save();
                c.translate(0, 43);
                c.rotate(-.32);
                for (const tx of [-2.7, 0, 2.7]) {
                    panel(tx - .8, -4, 1.6, 9, '#b3bea8');
                    circle(c, tx, -4, .8, sunk ? '#1f2221' : '#213e4b');
                }
                c.restore();
                panel(-3.7, 50, 7.4, 4, '#748e87');
                for (let i = 0; i < 3; i++)
                    line(c, -2.5 + i * 2.5, 50, -2.5 + i * 2.5, 54, sunk ? '#9a5c3c' : '#c1c6ae', .65);
            }
            else {
                turret(0, 7, 2.2, 1);
                bridge(12, 7.6, 7);
                for (const sx of [-3.6, 3.6])
                    panel(sx - 1.4, 20, 2.8, 3.5, '#405c65');
                line(c, -4.7, 9, -4.7, 19, sunk ? '#96533c' : '#b0c1ad', .5);
                line(c, 4.7, 9, 4.7, 19, sunk ? '#60372b' : '#779892', .5);
            }
            // Damage comes only from the already-public cell mask. Hidden enemy hulls never reach here.
            for (let deck = 0; deck < len; deck++) {
                if (!(damage & (1 << deck)))
                    continue;
                const yy = deck * CELL + CELL / 2 - 4, seed = deck * 31 + len * 97, rr = len === 1 ? 4.7 : 5.8;
                const scorch = c.createRadialGradient(0, yy, 1, 0, yy, 12);
                scorch.addColorStop(0, 'rgba(0,8,10,.98)');
                scorch.addColorStop(.5, 'rgba(17,21,21,.85)');
                scorch.addColorStop(1, 'rgba(50,27,19,0)');
                c.fillStyle = scorch;
                c.fillRect(-13, yy - 14, 26, 28);
                path(c, Array.from({ length: 9 }, (_, j) => { const a = j / 9 * TAU, r = rr * (.6 + hash(seed + j) * .6); return [Math.cos(a) * r, yy + Math.sin(a) * r * 1.35]; }), true);
                c.fillStyle = '#111e22';
                c.fill();
                c.strokeStyle = sunk ? '#a9613d' : '#876d4e';
                c.lineWidth = .75;
                c.stroke();
                for (let j = 0; j < 4; j++) {
                    const a = j * 1.6 + hash(seed), r = rr + 2;
                    path(c, [[Math.cos(a) * rr * .7, yy + Math.sin(a) * rr], [Math.cos(a) * r, yy + Math.sin(a) * r * 1.3], [Math.cos(a + .12) * (r + 2.4), yy + Math.sin(a + .12) * (r + 2.4) * 1.25]]);
                    c.strokeStyle = sunk ? '#c07543' : '#c6ad7d';
                    c.lineWidth = .6;
                    c.stroke();
                }
                if (sunk) {
                    line(c, -B * .35, yy + 7, B * .36, yy + 3, 'rgba(4,12,15,.8)', 1.4);
                    line(c, -B * .32, yy + 8, B * .31, yy + 4, '#965136', .6);
                }
            }
            c.restore();
            this.hullCache.set(key, canvas);
            return canvas;
        }

        // Each hull has its own mass, damping, wave phase and spring state.
        // These are purely visual forces: hit testing and authoritative cells stay fixed.
        shipWavePose(b, ship, time, sunk) {
            if (this.reduced || sunk || !Number.isFinite(time)) return { heave: 0, sway: 0, roll: 0 };
            if (!this.shipMotionStates) this.shipMotionStates = new Map();
            const key = String(b.id ?? 'menu') + ':' + ship.cells.join(',');
            let motion = this.shipMotionStates.get(key);
            if (!motion) {
                let seed = 2166136261;
                for (let i = 0; i < key.length; i++) seed = Math.imul(seed ^ key.charCodeAt(i), 16777619) >>> 0;
                const phase = hash(seed * .00013 + 19) * TAU;
                const mass = Math.max(1, ship.cells.length);
                motion = {
                    last: time, phase,
                    speed: .68 + hash(seed * .00023 + 31) * .53,
                    stiffness: 11 / (1 + mass * .21),
                    damping: 3.2 + mass * .34,
                    amplitude: .72 + (4 - mass) * .09,
                    heave: 0, sway: 0, roll: 0, heaveV: 0, swayV: 0, rollV: 0
                };
                this.shipMotionStates.set(key, motion);
            }
            const dt = Math.min(.09, Math.max(0, time - motion.last));
            motion.last = time;
            const wave = (t) => {
                const a = t * motion.speed + motion.phase;
                return {
                    heave: (Math.sin(a) + .29 * Math.sin(a * 1.53 + motion.phase * .7)) * motion.amplitude,
                    sway: Math.sin(a * .69 + motion.phase * 1.9) * .40,
                    roll: (Math.sin(a * .85 + .8) + .23 * Math.sin(a * 1.35 + motion.phase)) * (.0065 + (4 - ship.cells.length) * .0013)
                };
            };
            if (!motion.initialized) {
                const target = wave(time);
                Object.assign(motion, target);
                motion.initialized = true;
            } else if (dt) {
                // Substeps keep the buoyancy simulation stable after dropped frames.
                const n = Math.ceil(dt / .025), step = dt / n;
                for (let j = 0; j < n; j++) {
                    const target = wave(time - dt + step * (j + 1));
                    for (const k of ['heave', 'sway', 'roll']) {
                        const velocity = k + 'V';
                        motion[velocity] += ((target[k] - motion[k]) * motion.stiffness - motion[velocity] * motion.damping) * step;
                        motion[k] += motion[velocity] * step;
                    }
                }
            }
            return motion;
        }
        drawShip(c, b, ship, sunk, cells, time) {
            const xs = ship.cells.map(i => i % 10), ys = ship.cells.map(i => Math.floor(i / 10)), minx = Math.min(...xs), miny = Math.min(...ys), horizontal = xs.some(v => v !== xs[0]), len = ship.cells.length, cx = b.x + (minx + .5) * CELL, cy = b.y + (miny + .5) * CELL;
            const ordered = [...ship.cells].sort((a, b) => a - b), damage = ordered.reduce((m, i, d) => m | (['hit', 'sunk'].includes(cells[i]) ? 1 << d : 0), 0), matrix = c.getTransform();
            const motion = this.shipWavePose(b, ship, time, sunk);
            c.save();
            c.translate(cx + motion.sway, cy + motion.heave);
            {
                const {yaw,pitch}=this.angles();
                const m=this.viewMatrix(), det=m.a*m.d-m.b*m.c;
                c.save();
                if(horizontal)c.rotate(-Math.PI/2);
                c.fillStyle='rgba(2,12,22,.33)';c.beginPath();
                c.ellipse(1.4,CELL*len/2-13,Math.min(13,5+len*2.1),CELL*len*.49,0,0,TAU);c.fill();
                c.restore();
                if(this.perspectiveActive){
                    const mesh=NavalModels3D.getShipMesh(len,sunk,damage);
                    const x=cx-(horizontal?12:0),y=cy-(horizontal?0:12);
                    this.shipPass.push([mesh,x,y,horizontal,motion,c.globalAlpha]);
                    if(len>1 && !sunk && this.camera.scale>.9){
                        const stack=len===4?79:len===3?57:36;
                        this.exhausts.push({x:x+motion.sway+(horizontal?stack:0),y:y+(horizontal?0:stack),z:(len===4?12:10)+motion.heave*.6});
                    }
                }else{
                c.translate(horizontal ? -12 : 0, horizontal ? 0 : -12);
                c.transform(m.d/det,-m.b/det,-m.c/det,m.a/det,0,0);
                c.rotate(motion.roll);
                const view=window.NavalModels3D.getShipView(len,sunk,damage,yaw+(horizontal?-Math.PI/2:0),pitch,Math.min(4,this.camera ? this.dpr*this.camera.scale : Math.hypot(matrix.a,matrix.b)));
                c.drawImage(view.image,-view.anchorX,-view.anchorY,view.width,view.height);
                }
            }
            c.restore();
            if (sunk) {
                if (!this.frameFires)
                    this.frameFires = [];
                const sources = this.camera?.scale < .35 ? [ordered[Math.floor(ordered.length / 2)]] : len === 4 ? [ordered[0], ordered[1], ordered[3]] : len === 3 ? [ordered[0], ordered[2]] : len === 2 ? [ordered[1]] : ordered;
                for (const idx of sources)
                    this.frameFires.push({ x: b.x + (idx % 10 + .5) * CELL + (hash(idx + 11) - .5) * 5, y: b.y + (Math.floor(idx / 10) + .5) * CELL + (hash(idx + 17) - .5) * 5, seed: idx + this.state.players.findIndex(p => p.id === b.id) * 103, intensity: len === 1 ? .7 : len === 2 ? .85 : 1 });
            }
        }
        drawFire(c, x, y, time, seed, intensity = 1) {
            if (this.camera.scale < .35) {
                const pulse = this.reduced ? .8 : .72 + Math.sin(time * 5 + seed) * .1;
                c.save();
                c.globalAlpha = .7;
                c.drawImage(this.sprites.smoke, x - 12, y - 30, 24, 28);
                c.globalCompositeOperation = 'screen';
                c.globalAlpha = pulse;
                c.drawImage(this.sprites.flame, x - 6, y - 12, 12, 17);
                c.restore();
                return;
            }
            const t = this.reduced ? 4.27 : time, low = this.camera.scale < .42, count = this.frameFires.length, smokeCount = low ? 3 : count > 55 ? 5 : 8, gasCount = low ? 5 : count > 55 ? 8 : 13, phase = hash(seed) * 9;
            c.save();
            c.globalCompositeOperation = 'screen';
            c.globalAlpha = .72 * intensity;
            c.drawImage(this.sprites.glow, x - 35, y - 30, 70, 58);
            c.restore();
            // A continuous column of overlapping soot volumes, transported by the same wind.
            for (let i = smokeCount - 1; i >= 0; i--) {
                const a = (t * (.18 + hash(seed + 9) * .055) + i / smokeCount + hash(seed + 21)) % 1, growth = 7 + a * 23, wind = -6 - a * (20 + hash(seed + 30) * 15), sx = x + wind + Math.sin(t * 1.1 + a * 6 + phase) * a * 5, sy = y - 9 - a * (52 + hash(seed + 3) * 18);
                c.save();
                c.globalAlpha = (Math.sin(Math.PI * a) ** .65) * .82 * intensity;
                c.translate(sx, sy);
                c.rotate(-.22 + Math.sin(a * 5 + phase) * .3);
                c.drawImage(this.sprites[i % 2 ? 'smoke' : 'smoke2'], -growth, -growth * .85, growth * 2, growth * 1.7);
                c.restore();
            }
            c.save();
            c.globalCompositeOperation = 'screen';
            // Moving hot-gas volumes form and disappear independently; no repeated flame icon.
            for (let i = 0; i < gasCount; i++) {
                const a = (t * (.72 + hash(seed + i + 4) * .27) + i / gasCount + hash(seed + 7)) % 1, spread = (hash(seed + i * 7) - .5) * 7, xx = x + spread - a * 6 + Math.sin(a * 8 + t * 2.7 + phase + i) * a * 3.4, yy = y + 3 - a * (18 + hash(seed + i + 50) * 13) * intensity, rx = (3.7 + Math.sin(a * Math.PI) * 4.5) * (1 - a * .45) * intensity, ry = rx * (1.15 + a * .65);
                c.globalAlpha = Math.sin(Math.PI * a) * (.42 + hash(seed + i) * .25);
                c.drawImage(this.sprites.flame, xx - rx, yy - ry, rx * 2, ry * 2);
            }
            for (let i = 0; i < (low ? 2 : 4); i++) {
                const a = (t * 1.3 + i * .25 + hash(seed + 40)) % 1, xx = x + (hash(seed + i * 11) - .5) * 5 - a * 2, yy = y + 3 - a * 11;
                c.globalAlpha = (1 - a) * .8 * intensity;
                c.drawImage(this.sprites.hot, xx - 4.1, yy - 5.8, 8.2, 11.6);
            }
            c.restore();
            if (!this.reduced && !low)
                for (let i = 0; i < 4; i++) {
                    const a = (t * (.24 + hash(seed + i) * .17) + i * .25 + hash(seed + 3)) % 1, xx = x - a * 20 + Math.sin(a * 7 + i + phase) * 4, yy = y - 6 - a * 63;
                    line(c, xx, yy, xx + 1, yy + 2.5, rgba(255, 151 + Math.round((1 - a) * 70), 53, (1 - a) * .8), .75);
                }
        }
        drawModel3D(c, kind, x = 0, y = 0, options = {}) { if (!window.NavalModels3D)
            return false; const matrix = c.getTransform(), sprite = window.NavalModels3D.getObject(kind, { pixelRatio: Math.hypot(matrix.a, matrix.b), ...options }); if (!sprite?.image)
            return false; c.drawImage(sprite.image, x - sprite.anchorX, y - sprite.anchorY, sprite.width, sprite.height); return true; }
        registerDecoyModel() {
            if (!window.NavalMesh3D || !window.NavalObjectModels3D || window.NavalObjectModels3D.hasTacticalDevices)
                return;
            const original = window.NavalObjectModels3D, cache = new Map();
            const factory = kind => {
                if (!['decoy', 'jammer'].includes(kind))
                    return original(kind);
                if (cache.has(kind))
                    return cache.get(kind);
                const b = new window.NavalMesh3D.Builder();
                if (kind === 'decoy') {
                    b.ellipsoid(0, 0, 2.4, 6.8, 6.8, 2.4, '#627e81', 10, 24);
                    b.cone([0, 0, 3.8], [0, 0, 9.5], 4, 2.1, '#b3b99e', 20);
                    b.tube([0, 0, 8.2], [0, 0, 14.4], .62, '#d0caa9', 12);
                    b.ellipsoid(0, 0, 14.5, 1.3, 1.3, 1.1, '#d4ac68', 8, 12);
                    b.tube([-2.7, 0, 7.1], [2.7, 0, 7.1], .45, '#41646d', 10);
                    b.tube([0, -2.7, 7.1], [0, 2.7, 7.1], .45, '#41646d', 10);
                }
                else {
                    b.prism([[-6, -4], [6, -4], [6, 4], [-6, 4]], 0, 3.8, '#4c747a', .6);
                    b.prism([[-4.8, -3], [4.8, -3], [4.8, 3], [-4.8, 3]], 3.8, 4.7, '#a8b8a7', .3);
                    b.tube([0, 0, 4.7], [0, 0, 14], .55, '#c6cbb3', 12);
                    for (const z of [8, 11, 14])
                        b.tube([-3.8, 0, z], [3.8, 0, z], .35, '#9bbab4', 10);
                    b.ellipsoid(4, -2, 5.3, .8, .8, .7, '#92d1bd', 6, 10);
                }
                const model = { mesh: b.finish(), width: 28, height: 34, anchorX: 14, anchorY: 21 };
                cache.set(kind, model);
                return model;
            };
            factory.hasTacticalDevices = true;
            window.NavalObjectModels3D = factory;
        }
        drawDecoy(c, x, y) { if (this.drawModel3D(c, 'decoy', x, y))
            return; circle(c, x + 1, y + 2, 7, '#263f4a'); circle(c, x, y, 6, '#9fae99'); line(c, x, y, x, y - 11, '#bdc9b0', 1.3); circle(c, x, y - 11, 1.8, '#d9b677'); }
        drawJammer(c, x, y) { if (this.drawModel3D(c, 'jammer', x, y))
            return; c.fillStyle = '#779996'; c.fillRect(x - 6, y - 4, 12, 8); line(c, x, y - 4, x, y - 15, '#afc8b7', 1.2); for (const dy of [-13, -9])
            line(c, x - 4, y + dy, x + 4, y + dy, '#afc8b7', 1); }
        drawMine(c, x, y, time) { if (this.drawModel3D(c, 'mine', x, y))
            return; circle(c, x + 2, y + 2, 7, 'rgba(0,0,0,.3)'); circle(c, x, y, 6, '#52676b'); for (let i = 0; i < 6; i++) {
            const a = i * TAU / 6;
            line(c, x + Math.cos(a) * 5, y + Math.sin(a) * 5, x + Math.cos(a) * 9, y + Math.sin(a) * 9, '#a4b3a5', 1.3);
        } circle(c, x - 1, y - 2, 2, '#a4b3a5'); }
        drawAA(c, x, y) { if (this.drawModel3D(c, 'aa', x, y))
            return; c.fillStyle = '#536c70'; c.fillRect(x - 7, y - 5, 14, 11); c.strokeStyle = '#afc1b4'; c.lineWidth = 1; c.strokeRect(x - 6, y - 4, 12, 9); circle(c, x, y, 4, '#879c93'); line(c, x - 2, y, x - 5, y - 10, '#c7cdbc', 1.5); line(c, x + 2, y, x - 1, y - 11, '#c7cdbc', 1.5); }
        drawPlane(c, x, y, key, time, alpha = 1, direction = 1, renderScale = 1, angle = 0) {
            c.save();
            c.translate(x, y);
            c.rotate(angle);
            c.globalAlpha = alpha;
            const fighter = key === 'fighter', heavy = key === 'nuke', scale = heavy ? 1.22 : fighter ? FIGHTER_GUN.scale : 1;
            c.scale(scale * direction * renderScale, scale * renderScale);
            const wing = fighter ? [[-18, -4], [-28, -27], [-17, -25], [17, -4], [17, 4], [-17, 25], [-28, 27], [-18, 4]] : [[-14, -3], [-25, -42], [-14, -40], [12, -5], [12, 5], [-14, 40], [-25, 42], [-14, 3]];
            c.save();
            c.translate(10, 65);
            c.globalAlpha *= .25;
            c.fillStyle = '#02090f';
            path(c, wing, true);
            c.fill();
            c.fillRect(-34, -4, 69, 8);
            path(c, [[-25, 0], [-39, -17], [-45, -16], [-40, 0], [-45, 16], [-39, 17]], true);
            c.fill();
            c.restore();
            const wake = c.createLinearGradient(-115, 0, -30, 0);
            wake.addColorStop(0, 'rgba(169,198,193,0)');
            wake.addColorStop(1, 'rgba(183,206,194,.13)');
            c.strokeStyle = wake;
            c.lineWidth = fighter ? 1 : 1.6;
            for (const sy of fighter ? [-3, 3] : [-19, 19]) {
                c.beginPath();
                c.moveTo(-32, sy);
                c.bezierCurveTo(-55, sy + Math.sin(time * 2) * 2, -88, sy + Math.sin(time * 2 + 2) * 3, -119, sy + Math.sin(time * 2 + 4) * 4);
                c.stroke();
            }
            const model3d = this.drawModel3D(c, heavy ? 'nuke_plane' : key);
            if (!model3d) {
                const metal = c.createLinearGradient(0, -38, 0, 38);
                metal.addColorStop(0, heavy ? '#9baba5' : '#829c9a');
                metal.addColorStop(.48, heavy ? '#526a74' : '#5a7780');
                metal.addColorStop(.52, '#304b59');
                metal.addColorStop(1, '#47636e');
                c.fillStyle = metal;
                c.strokeStyle = '#bdcabd';
                c.lineWidth = .75;
                path(c, wing, true);
                c.fill();
                c.stroke();
                for (const sign of [-1, 1]) {
                    line(c, -18, sign * 10, -22, sign * (fighter ? 24 : 37), '#b2c1b2', .6);
                    line(c, -20, sign * (fighter ? 20 : 32), -12, sign * (fighter ? 19 : 31), '#213e4e', .8);
                    line(c, -17, sign * 14, 4, sign * 6, 'rgba(207,217,193,.35)', .5);
                }
                path(c, [[-27, -2], [-39, -17], [-45, -16], [-40, 0], [-45, 16], [-39, 17], [-27, 2]], true);
                c.fillStyle = '#58747b';
                c.fill();
                c.stroke();
                const body = c.createLinearGradient(0, -6, 0, 6);
                body.addColorStop(0, '#e0e0c3');
                body.addColorStop(.28, '#b8c5b6');
                body.addColorStop(.55, '#849c98');
                body.addColorStop(1, '#38596b');
                c.fillStyle = body;
                c.beginPath();
                c.moveTo(-40, 0);
                c.lineTo(-23, -4);
                c.lineTo(17, -5.7);
                c.bezierCurveTo(29, -5.7, 37, -2, 43, 0);
                c.bezierCurveTo(37, 2, 29, 5.7, 17, 5.7);
                c.lineTo(-23, 4);
                c.closePath();
                c.fill();
                c.strokeStyle = '#b9ccbd';
                c.stroke();
                c.fillStyle = '#193e53';
                path(c, [[20, -4], [29, -2.5], [35, 0], [29, 2.5], [20, 4], [22, 0]], true);
                c.fill();
                line(c, 23, -3, 27, 0, '#90bfd0', .7);
                line(c, 27, 0, 23, 3, '#467e98', .7);
                line(c, 30, -2, 30, 2, '#b4c6bf', .7);
                for (const xx of [-22, -10, 2, 13])
                    line(c, xx, -3.6, xx, 3.6, 'rgba(35,67,80,.65)', .55);
            }
            if (!fighter) {
                for (const sy of [-28, -13, 13, 28]) {
                    if (!model3d) {
                        c.fillStyle = '#243f4b';
                        c.fillRect(-12, sy - 2.7, 20, 5.4);
                        c.fillStyle = '#afc0af';
                        c.fillRect(-10, sy - 2, 16, 3);
                        line(c, -7, sy - 2, -7, sy + 2, '#516e73', .7);
                        circle(c, 8, sy, 1.8, '#d7d4b8');
                    }
                    c.strokeStyle = 'rgba(218,231,211,.45)';
                    c.lineWidth = 1.2;
                    c.beginPath();
                    c.ellipse(9, sy, .9, 6.6, .02, 0, TAU);
                    c.stroke();
                    const spin = time * 85 + sy;
                    c.strokeStyle = 'rgba(234,239,215,.6)';
                    line(c, 9, sy - Math.sin(spin) * 6.5, 9, sy + Math.sin(spin) * 6.5, c.strokeStyle, .9);
                }
            }
            else {
                for (const sy of [-FIGHTER_GUN.y, FIGHTER_GUN.y]) {
                    line(c, 37, sy, FIGHTER_GUN.x, sy, '#3b5762', 1.8);
                    line(c, 40, sy - .35, FIGHTER_GUN.x, sy - .35, '#c0cdbb', .65);
                }
                c.save();
                c.globalCompositeOperation = 'screen';
                c.globalAlpha *= .65;
                for (const sy of [-3, 3]) {
                    const plume = c.createLinearGradient(-46, sy, -28, sy);
                    plume.addColorStop(0, 'rgba(104,167,229,0)');
                    plume.addColorStop(.6, 'rgba(126,199,244,.5)');
                    plume.addColorStop(1, 'rgba(231,241,222,.95)');
                    c.fillStyle = plume;
                    path(c, [[-28, sy - 1.6], [-46, sy], [-28, sy + 1.6]], true);
                    c.fill();
                }
                c.restore();
            }
            circle(c, -18, -(fighter ? 25 : 40), 1, '#c3694b');
            circle(c, -18, (fighter ? 25 : 40), 1, '#7ba78b');
            c.restore();
        }
        drawEffects(c, time) {
            for (const f of this.effects) {
                if(f.elapsed<0)continue;
                const t = f.elapsed, b = f.target, center = f.center;
                if (![...GUNS, 'bomber', 'fighter', 'nuke', 'torpedo'].includes(f.key) && f.event.kind !== 'mine' && !this.visiblePoint(center.x, center.y, 380))
                    continue;
                c.save();
                if (f.event.kind === 'jammed') {
                    this.drawInterference(c, f, time);
                    c.restore();
                    continue;
                }
                if (this.reduced && f.event.kind !== 'mine') {
                    if (f.key === 'radar') {
                        c.strokeStyle = rgba(164, 205, 180, (1 - t / f.life) * .6);
                        c.lineWidth = 1.1;
                        c.strokeRect(center.x - 27, center.y - 27, 54, 54);
                    }
                    c.restore();
                    continue;
                }
                if (f.event.kind === 'mine') {
                    this.drawMineSequence(c, f, time);
                }
                else if (GUNS.includes(f.key)) {
                    const impact = f.cannonAt || 650, launchAt = f.cannonLaunchAt || 0, gunTime = t - launchAt, a = f.launch;
                    if (a && gunTime >= 0 && t < impact) {
                        const u = clamp(gunTime / (impact - launchAt), 0, 1), point = v => this.cannonPoint(f, v), p = point(u), tail = point(Math.max(0, u - .13));
                        const trail = c.createLinearGradient(tail.x, tail.y, p.x, p.y);
                        trail.addColorStop(0, 'rgba(255,199,105,0)');
                        trail.addColorStop(.7, 'rgba(246,164,65,.4)');
                        trail.addColorStop(1, 'rgba(255,237,174,.96)');
                        c.strokeStyle = trail;
                        c.lineWidth = 2;
                        c.beginPath();
                        for (let n = 0; n <= 12; n++) {
                            const q = point(Math.max(0, u - .13 + n * .13 / 12));
                            n ? c.lineTo(q.x, q.y) : c.moveTo(q.x, q.y);
                        }
                        c.stroke();
                        c.save();
                        c.globalCompositeOperation = 'screen';
                        c.globalAlpha = .6;
                        c.drawImage(this.sprites.hot, p.x - 7, p.y - 7, 14, 14);
                        c.restore();
                        circle(c, p.x, p.y, 1.8, '#fff7d1');
                        for (let i = 1; i < 7; i++) {
                            const v = u - i * .035;
                            if (v < 0)
                                continue;
                            const q = point(v), r = 2 + i * .45;
                            c.save();
                            c.globalAlpha = (1 - i / 7) * .23;
                            c.drawImage(this.sprites.smoke, q.x - r, q.y - r, r * 2, r * 2);
                            c.restore();
                        }
                    }
                    if (f.launchKind === 'own_ship' && gunTime >= 0 && gunTime < 160) {
                        const fade = 1 - gunTime / 160;
                        c.save();
                        c.globalCompositeOperation = 'screen';
                        c.globalAlpha = fade * .9;
                        c.drawImage(this.sprites.hot, a.x - 20, a.y - 20, 40, 40);
                        c.restore();
                        c.strokeStyle = rgba(240, 197, 122, fade * .5);
                        c.lineWidth = .8;
                        c.beginPath();
                        c.ellipse(a.x, a.y, 4 + gunTime * .075, 3 + gunTime * .04, 0, 0, TAU);
                        c.stroke();
                    }
                    if (f.launchKind === 'own_ship' && gunTime >= 0 && gunTime < 600) {
                        const u = gunTime / 600, r = 6 + u * 12;
                        c.save();
                        c.globalAlpha = (1 - u) * .3;
                        c.drawImage(this.sprites.smoke, a.x - r - u * 10, a.y - r - u * 12, r * 2, r * 2);
                        c.restore();
                    }
                }
                else if (['bomber', 'fighter', 'nuke'].includes(f.key)) {
                    if (t < f.flight && !f.intercepted) {
                        const pose = this.planePoseAt(f, t);
                        this.drawPlane(c, pose.x, pose.y, f.key, time, clamp(Math.min(t,f.flight-t)/110,0,1), f.direction, f.planeScale, pose.angle);
                    }
                    if (f.event.kind === 'intercepted') {
                        const it = f.interceptAt;
                        if (t > it - 500 && t < it) {
                            for (let j = 0; j < 3; j++) {
                                const u = clamp((t - (it - 500 + j * 85)) / 380, 0, 1), sx = center.x - 60 + j * 40, sy = center.y + 48, head = { x: mix(sx, center.x, u), y: mix(sy, f.planeY, u) }, tail = { x: mix(sx, center.x, Math.max(0, u - .18)), y: mix(sy, f.planeY, Math.max(0, u - .18)) };
                                line(c, tail.x, tail.y, head.x, head.y, 'rgba(255,226,162,.95)', 1.4);
                                circle(c, head.x, head.y, 1.4, '#fff0c3');
                            }
                        }
                        if (t >= it) {
                            const z = t - it, fade = clamp(1 - z / 1500, 0, 1);
                            for (let j = 0; j < 3; j++) {
                                c.save();
                                c.translate(center.x + f.direction * z * .075 + (j - 1) * z * .028, f.planeY + z * z * .000035);
                                c.rotate(z * .002 * (j % 2 ? 1 : -1) + j);
                                c.globalAlpha = fade;
                                path(c, [[-14, -2], [-3, -7], [12, -3], [3, 4], [-8, 2]], true);
                                c.fillStyle = '#344d57';
                                c.strokeStyle = '#8c9c90';
                                c.lineWidth = .7;
                                c.fill();
                                c.stroke();
                                c.restore();
                            }
                        }
                    }
                    else if (f.key === 'nuke') {
                        if (t >= f.releaseAt && t < f.nukeAt) {
                            const u = clamp((t - f.releaseAt) / f.dropDuration, 0, 1), p = this.payloadPoint(f, null, u);
                            this.drawFallingBomb(c, p.x, p.y, center.x, center.y, u, true, p.angle);
                        }
                        if (t >= f.nukeAt)
                            this.drawNuclear(c, center.x, center.y, t - f.nukeAt, f.detonateAt - f.nukeAt);
                    }
                    else {
                        for (const p of f.impacts) {
                            if (t < p.release || t >= p.at)
                                continue;
                            const u = clamp((t - p.release) / (p.at - p.release), 0, 1), head = this.payloadPoint(f, p, u), xx = head.impact.x, yy = head.impact.y;
                            if (f.key === 'fighter') {
                                const tail = this.payloadPoint(f, p, Math.max(0, u - .24));
                                line(c, tail.x, tail.y, head.x, head.y, '#ffe9b7', 1.25);
                                circle(c, head.x, head.y, 1.3, '#fff6d5');
                                if (t - p.release < 65) {
                                    const muzzle = this.fighterMuzzleAt(f, t, p.i);
                                    c.save();
                                    c.globalCompositeOperation = 'screen';
                                    c.globalAlpha = (1 - (t - p.release) / 65) * .75;
                                    c.drawImage(this.sprites.hot, muzzle.x - 7, muzzle.y - 7, 14, 14);
                                    c.restore();
                                }
                            }
                            else
                                this.drawFallingBomb(c, head.x, head.y, xx, yy, u, false, head.angle);
                        }
                    }
                }
                else if (f.key === 'torpedo') {
                    const tx = this.torpedoPoint(f, t / f.travelDuration).x, distance = Math.max(0, tx - f.travelStartX), wakeScale = Math.min(1, distance / 88), fade = clamp(t / 120, 0, 1) * (f.trajectory.stopReason === 'edge' ? clamp((f.travelDuration - t) / 140, 0, 1) : 1);
                    if (t < f.travelDuration) {
                        c.save();
                        c.translate(tx, center.y);
                        c.scale(f.direction, 1);
                        c.globalAlpha = fade;
                        const wake = c.createLinearGradient(-Math.max(1, 90 * wakeScale), 0, 0, 0);
                        wake.addColorStop(0, 'rgba(123,181,190,0)');
                        wake.addColorStop(1, 'rgba(173,224,220,.45)');
                        c.fillStyle = wake;
                        path(c, [[0, -2], [-88 * wakeScale, -12], [-80 * wakeScale, 0], [-88 * wakeScale, 12], [0, 2]], true);
                        c.fill();
                        for (let j = 0; j < 4; j++) {
                            c.strokeStyle = rgba(183, 223, 224, .22 + j * .045);
                            c.lineWidth = .8;
                            path(c, [[(-55 - j * 11) * wakeScale, -6 - j * 2], [-4 * wakeScale, 0], [(-55 - j * 11) * wakeScale, 6 + j * 2]]);
                            c.stroke();
                        }
                        if (!this.drawModel3D(c, 'torpedo')) {
                            c.fillStyle = '#aec3be';
                            c.beginPath();
                            c.ellipse(0, 0, 9, 2.2, 0, 0, TAU);
                            c.fill();
                            line(c, -7, 1, 5, 1, '#315a68', .8);
                            circle(c, 7, 0, 1, '#e3e1bc');
                        }
                        for (let j = 0; j < 14; j++) {
                            const px = -15 - j * 5;
                            if (-px > distance)
                                continue;
                            circle(c, px, Math.sin(j * 1.8 + time * 11) * 3, 1.4 - (j / 20), rgba(213, 239, 232, .48 * (1 - j / 15)));
                        }
                        c.restore();
                    }
                }
                else if (f.key === 'radar') {
                    const u = clamp(t / 1000, 0, 1), radius = u * CELL * 2.1;
                    c.save();
                    const cells = footprint('radar', f.event.x, f.event.y), xs = cells.map(i => i % 10), ys = cells.map(i => Math.floor(i / 10));
                    c.beginPath();
                    c.rect(b.x + Math.min(...xs) * CELL, b.y + Math.min(...ys) * CELL, (Math.max(...xs) - Math.min(...xs) + 1) * CELL, (Math.max(...ys) - Math.min(...ys) + 1) * CELL);
                    c.clip();
                    c.strokeStyle = rgba(163, 205, 181, (1 - u) * .9);
                    c.lineWidth = 1.8;
                    c.beginPath();
                    c.arc(center.x, center.y, radius, 0, TAU);
                    c.stroke();
                    const g = c.createRadialGradient(center.x, center.y, Math.max(0, radius - 20), center.x, center.y, Math.max(1, radius));
                    g.addColorStop(0, 'rgba(130,192,168,0)');
                    g.addColorStop(1, rgba(130, 192, 168, (1 - u) * .13));
                    c.fillStyle = g;
                    c.fillRect(center.x - radius, center.y - radius, radius * 2, radius * 2);
                    c.restore();
                }
                else if (['mine', 'aa', 'decoy'].includes(f.key) && f.event.kind === 'deployment') {
                    const u = clamp(t / 250, 0, 1), y = center.y - 36 * (1 - u) * (1 - u);
                    if (t < 250) {
                        c.save();
                        c.globalAlpha = clamp(t / 90, 0, 1);
                        if (f.key === 'mine')
                            this.drawMine(c, center.x, y, time);
                        else if (f.key === 'decoy')
                            this.drawDecoy(c, center.x, y);
                        else
                            this.drawAA(c, center.x, y);
                        c.restore();
                    }
                    if (t > 220 && t < 600) {
                        const a = (t - 220) / 380;
                        c.strokeStyle = rgba(172, 207, 182, (1 - a) * .65);
                        c.lineWidth = 1;
                        c.beginPath();
                        c.ellipse(center.x, center.y, 5 + a * 20, 3 + a * 12, 0, 0, TAU);
                        c.stroke();
                    }
                }
                else if (f.key === 'jammer' && f.event.kind === 'deployment' && b.allied) {
                    c.save();
                    c.globalAlpha = clamp(1 - t / 900, 0, 1) * .55;
                    c.strokeStyle = '#9dc4bd';
                    c.lineWidth = 1;
                    c.strokeRect(b.x - 2, b.y - 2, SIZE + 4, SIZE + 4);
                    c.restore();
                }
                c.restore();
            }
        }
        drawInterference(c, f, time) {
            const b = f.target, t = f.elapsed, u = clamp(t / Math.min(f.life, 1700), 0, 1), alpha = Math.min(1, t / 170) * clamp((1 - u) * 3, 0, 1);
            const x = b.x + SIZE / 2, y = b.y + SIZE / 2, radius = SIZE * .43, clock = this.reduced ? 0 : time, seed = Number(f.id) || 17;
            c.save();
            c.beginPath();
            c.arc(x, y, radius, 0, TAU);
            c.clip();
            const screen = c.createRadialGradient(x, y, 0, x, y, radius);
            screen.addColorStop(0, rgba(17, 55, 64, alpha * .85));
            screen.addColorStop(.8, rgba(7, 28, 38, alpha * .9));
            screen.addColorStop(1, rgba(27, 65, 72, alpha * .95));
            c.fillStyle = screen;
            c.fillRect(x - radius, y - radius, radius * 2, radius * 2);
            // Raster fragments and broken sweep rings remain inside the scanner lens.
            // The lens is always board-centred: neither its position nor its noise can
            // encode the hidden scan anchor, a hull, or a protected device location.
            for (let band = 0; band < 12; band++) {
                const yy = y - radius + band * (radius * 2 / 12), height = radius * 2 / 12, shift = this.reduced ? 0 : Math.sin(clock * 4.8 + band * 2.7) * 3.5 + Math.sin(clock * 2.2 + band) * 2.1;
                c.save();
                c.beginPath();
                c.rect(x - radius, yy, radius * 2, height);
                c.clip();
                for (let j = -5; j <= 5; j++) {
                    line(c, x + j * CELL + shift, y - radius, x + j * CELL + shift, y + radius, rgba(109, 171, 171, alpha * .16), .65);
                    line(c, x - radius, y + j * CELL, x + radius, y + j * CELL, rgba(109, 171, 171, alpha * .12), .65);
                }
                for (let ring = 1; ring <= 3; ring++) {
                    c.strokeStyle = rgba(140, 207, 191, alpha * (.22 + ring * .025));
                    c.lineWidth = .85;
                    c.beginPath();
                    c.arc(x + shift, y, radius * ring * .28, -Math.PI, Math.PI * .78);
                    c.stroke();
                }
                c.restore();
            }
            const sweep = -Math.PI * .72 + (this.reduced ? 0 : Math.sin(clock * .7) * .4), split = this.reduced ? 0 : Math.sin(clock * 4) * 6;
            for (let segment = 0; segment < 4; segment++) {
                const from = segment * radius / 4, to = (segment + .88) * radius / 4, offset = segment % 2 ? split : 0;
                line(c, x + Math.cos(sweep) * from + offset, y + Math.sin(sweep) * from, x + Math.cos(sweep) * to + offset, y + Math.sin(sweep) * to, rgba(167, 223, 203, alpha * .55), 1.2);
            }
            for (let i = 0; i < 34; i++) {
                const yy = y - radius + ((i * 13 + (this.reduced ? 0 : clock * 11)) % (radius * 2)), width = 12 + hash(i + seed) * 88, xx = x - radius + hash(i * 9 + 17) * (radius * 2 - width);
                line(c, xx, yy, xx + width, yy, rgba(167, 204, 199, alpha * (.09 + hash(i + 31) * .17)), i % 9 === 0 ? 2.2 : .7);
            }
            for (let i = 0; i < 10; i++) {
                const yy = y - radius + hash(seed + i * 11) * radius * 2, xx = x - radius + hash(seed + i * 3) * radius * 1.5, width = 8 + hash(seed + i) * 36;
                c.fillStyle = rgba(i % 2 ? 173 : 66, i % 2 ? 195 : 123, i % 2 ? 171 : 139, alpha * .08);
                c.fillRect(xx, yy, width, 2);
            }
            const labelUnit = 1 / this.camera.scale, labelZoom = Math.max(1, this.camera.scale), labelFont = 13 * labelZoom * labelUnit, lineHeight = 16 * labelZoom * labelUnit;
            c.font = labelFont + 'px Terminal,monospace';
            c.textAlign = 'center';
            c.textBaseline = 'middle';
            const labelWidth = Math.min(radius * 1.7, c.measureText('ПОДАВЛЕН').width + 16 * labelUnit), labelY = y + radius * .35;
            c.fillStyle = rgba(5, 22, 30, alpha * .9);
            c.fillRect(x - labelWidth / 2, labelY - lineHeight, labelWidth, lineHeight * 2.15);
            c.fillStyle = rgba(193, 212, 190, alpha);
            c.fillText(this.truncateLabel(c, 'СИГНАЛ', labelWidth - 8 * labelUnit), x, labelY - lineHeight * .42);
            c.fillText(this.truncateLabel(c, 'ПОДАВЛЕН', labelWidth - 8 * labelUnit), x, labelY + lineHeight * .55);
            c.strokeStyle = rgba(112, 171, 171, alpha * .6);
            c.lineWidth = 1.2;
            c.beginPath();
            c.arc(x, y, radius - 1, 0, TAU);
            c.stroke();
            for (let tick = 0; tick < 32; tick++) {
                const a = tick / 32 * TAU, inner = radius - (tick % 4 ? 4 : 8);
                line(c, x + Math.cos(a) * inner, y + Math.sin(a) * inner, x + Math.cos(a) * (radius - 2), y + Math.sin(a) * (radius - 2), rgba(145, 190, 181, alpha * (tick % 4 ? .32 : .65)), .85);
            }
            c.restore();
            if (b.allied && t < 650) {
                const zoom = Math.max(1, this.camera.scale);
                c.save();
                c.globalAlpha = 1 - t / 650;
                c.translate(b.x + 12 * zoom / this.camera.scale, b.y + SIZE + 43 * zoom / this.camera.scale);
                c.scale(zoom * .7 / this.camera.scale, zoom * .7 / this.camera.scale);
                this.drawJammer(c, 0, 0);
                c.restore();
            }
        }
        drawMineSequence(c, f, time) {
            const t = f.elapsed, origin = f.mineSource;
            if (t >= f.mineEmergeAt && t < f.mineDetonateAt) {
                const u = clamp((t - f.mineEmergeAt) / 300, 0, 1), rise = 1 - (1 - u) * (1 - u);
                c.save();
                c.globalAlpha = .35 + rise * .65;
                c.translate(origin.x, origin.y + (1 - rise) * 13);
                c.scale(.7 + rise * .4, .7 + rise * .4);
                this.drawMine(c, 0, 0, time);
                c.restore();
                c.strokeStyle = rgba(174, 222, 224, (1 - u * .6) * .6);
                c.lineWidth = 1.1;
                c.beginPath();
                c.ellipse(origin.x, origin.y + 5, 6 + u * 13, 3 + u * 6, 0, 0, TAU);
                c.stroke();
                for (let i = 0; i < 5; i++) {
                    const a = i / 5 * TAU + Number(f.id), r = 9 + u * 11;
                    circle(c, origin.x + Math.cos(a) * r, origin.y + Math.sin(a) * r * .55 - u * 7, 1.1, rgba(193, 229, 224, (1 - u) * .75));
                }
                circle(c, origin.x - 1, origin.y - 2, 1.8, '#e4ad6f');
            }
        }
        drawFallingBomb(c, x, y, targetX, targetY, u, nuclear, angle) {
            const size = nuclear ? 1.38 : 1, shadow = (nuclear ? 3.5 : 1.5) + u * (nuclear ? 7 : 3);
            c.save();
            c.globalAlpha = (.1 + u * .36);
            c.fillStyle = '#061219';
            c.beginPath();
            c.ellipse(targetX + 2, targetY + 3, shadow, shadow * .5, 0, 0, TAU);
            c.fill();
            c.restore();
            c.save();
            c.translate(x, y);
            c.rotate(angle);
            c.scale(size, size);
            if (this.drawModel3D(c, nuclear ? 'nuke_bomb' : 'bomb')) {
                c.restore();
                return;
            }
            const casing = c.createLinearGradient(-3.4, 0, 3.4, 0);
            casing.addColorStop(0, '#e0d9bd');
            casing.addColorStop(.28, '#b5b69d');
            casing.addColorStop(.7, '#6f827e');
            casing.addColorStop(1, '#344e56');
            c.fillStyle = casing;
            c.strokeStyle = '#d5d4b8';
            c.lineWidth = .65;
            if (nuclear) {
                path(c, [[-3.1, -11], [-3.8, -7], [-4.5, 4], [-3.2, 9], [0, 13], [3.2, 9], [4.5, 4], [3.8, -7], [3.1, -11]], true);
                c.fill();
                c.stroke();
                line(c, -2.5, -8, -2.9, 5, '#ece4c4', .8);
                line(c, -3.9, 2, 3.9, 2, '#344b51', 1.4);
                path(c, [[-3, -9], [-7, -14], [-7, -9], [-3, -5]], true);
                c.fillStyle = '#91a39a';
                c.fill();
                path(c, [[3, -9], [7, -14], [7, -9], [3, -5]], true);
                c.fill();
                line(c, -6, -12, 6, -12, '#bec9b4', .9);
            }
            else {
                c.beginPath();
                c.moveTo(-2.2, -6);
                c.lineTo(2.2, -6);
                c.lineTo(2.5, 3);
                c.quadraticCurveTo(0, 9, -2.5, 3);
                c.closePath();
                c.fill();
                c.stroke();
                line(c, -3.8, -6, 3.8, -6, '#d7d2b2', 1.1);
                line(c, -2, -3, 2, -3, '#42575a', .8);
            }
            c.restore();
        }
        drawSpray(c){
            // Short ballistic arcs rise above the surface, then break into small foam rings.
            c.save();c.lineCap='round';
            for(const b of this.blasts){
                if(b.kind==='placement' || b.kind==='perimeter' || !this.visiblePoint(b.x,b.y,100))continue;
                const t=b.age/1000,count=b.hit?8:12;
                for(let i=0;i<count;i++){
                    const seed=b.seed+i*19,angle=hash(seed)*TAU,v=12+26*hash(seed+2);
                    const lift=(b.hit?65:86)+35*hash(seed+7),land=2*lift/260;
                    const x=v*Math.cos(angle),y=v*Math.sin(angle);
                    if(t<land){
                        const at=u=>this.toView(b.x+x*u,b.y+y*u,u*(lift-130*u));
                        const a=at(Math.max(0,t-.038)),p=at(t);
                        if(p.depth<1)continue;
                        const spark=b.hit && i%3===0;
                        c.strokeStyle=spark?'#ffd494':'#bad7e0';c.globalAlpha=.72*(1-t/land);
                        c.lineWidth=clamp(this.camera.scale*(spark?1.1:.85),.8,2.7);
                        line(c,a.x,a.y,p.x,p.y,c.strokeStyle,c.lineWidth);
                    }else if(t<land+.35 && !b.hit){
                        const u=(t-land)/.35,p=this.toView(b.x+x*land,b.y+y*land);
                        if(p.depth<1)continue;
                        c.globalAlpha=.36*(1-u);c.lineWidth=1;c.strokeStyle='#a5c9d2';
                        c.beginPath();c.ellipse(p.x,p.y,(1+u*4)*this.camera.scale,(.55+u*2)*this.camera.scale,0,0,TAU);c.stroke();
                    }
                }
            }
            c.restore();
        }
        drawBlasts(c) {
            for (const b of this.blasts) {
                if (!this.visiblePoint(b.x, b.y, 180))
                    continue;
                const { x, y, age: t, seed } = b, low = this.camera.scale < .42, u = t / b.life;
                if(!this.reduced && !low && t<650){
                    c.save();c.translate(x,y);
                    const spread=6+Math.sqrt(t/650)*32;
                    c.strokeStyle=b.hit ? 'rgba(248,188,119,'+(.35*(1-t/650))+')' : 'rgba(178,224,234,'+(.55*(1-t/650))+')';
                    c.lineWidth=1.6*(1-t/850);c.beginPath();c.ellipse(0,0,spread,spread*.65,0,0,TAU);c.stroke();
                    c.restore();
                }
                if (b.hit) {
                    const flash = clamp(1 - t / 175, 0, 1), r = 14 + Math.min(t, 260) * .09;
                    c.save();
                    c.globalCompositeOperation = 'screen';
                    if (flash > 0) {
                        c.globalAlpha = flash * .9;
                        c.drawImage(this.sprites.hot, x - r * 1.4, y - r * 1.4, r * 2.8, r * 2.8);
                    }
                    for (let j = 0; j < (low ? 4 : 8); j++) {
                        const a = j / 8 * TAU + hash(seed), v = clamp(t / 620, 0, 1), rad = 4 + v * (9 + hash(seed + j) * 12), px = x + Math.cos(a) * rad, py = y + Math.sin(a) * rad * .65 - v * 12, s = 6 + Math.sin(v * Math.PI) * 9;
                        c.globalAlpha = (1 - v) * (.6 + hash(seed + j + 5) * .25);
                        c.drawImage(this.sprites.flame, px - s, py - s * 1.2, s * 2, s * 2.4);
                    }
                    c.restore();
                    if (t > 120) {
                        const v = (t - 120) / 900;
                        for (let j = 0; j < (low ? 2 : 4); j++) {
                            const xx = x + (hash(seed + j + 20) - .5) * 26 - v * 14, yy = y - 6 - v * 30 + (hash(seed + j + 11) - .5) * 9, rr = 8 + v * 15;
                            c.save();
                            c.globalAlpha = clamp(v * 4, 0, 1) * (1 - v) * .55;
                            c.drawImage(t < 420 ? this.sprites.smokeWarm : this.sprites.smoke, xx - rr, yy - rr, rr * 2, rr * 2);
                            c.restore();
                        }
                    }
                }
                else {
                    const placement = b.kind === 'placement' || b.kind === 'perimeter', duration = placement ? 620 : 1050, v = clamp(t / duration, 0, 1), height = (placement ? 11 : 34) * Math.sin(v * Math.PI), width = placement ? 7 : 13;
                    c.save();
                    c.globalAlpha = (1 - v) * .8;
                    if (t < 260) {
                        c.globalCompositeOperation = 'screen';
                        c.globalAlpha = (1 - t / 260) * .5;
                        c.drawImage(this.sprites.splash, x - 22, y - 15, 44, 30);
                        c.globalCompositeOperation = 'source-over';
                        c.globalAlpha = (1 - v) * .8;
                    }
                    for (let j = 0; j < (low ? 3 : 6); j++) {
                        const spread = (j - 2.5) * width * .36, tipx = x + spread * (.7 + v), tipy = y - height * (.65 + hash(seed + j) * .5), bend = Math.sin(j * 2.2) * 4, water = c.createLinearGradient(0, tipy, 0, y + 3);
                        water.addColorStop(0, 'rgba(221,246,236,.9)');
                        water.addColorStop(.4, 'rgba(154,204,217,.6)');
                        water.addColorStop(1, 'rgba(80,140,165,0)');
                        c.fillStyle = water;
                        c.beginPath();
                        c.moveTo(x + spread * .45 - 2, y + 2);
                        c.quadraticCurveTo(tipx + bend, tipy + height * .4, tipx, tipy);
                        c.quadraticCurveTo(tipx + 3, tipy + height * .45, x + spread * .45 + 2, y + 2);
                        c.closePath();
                        c.fill();
                    }
                    c.strokeStyle = rgba(208, 236, 230, (1 - v) * .75);
                    c.lineWidth = 1.4;
                    c.beginPath();
                    c.ellipse(x, y + 3, 4 + v * (placement ? 12 : 26), 2 + v * (placement ? 7 : 13), 0, 0, TAU);
                    c.stroke();
                    c.restore();
                }
            }
        }
        drawNuclear(c, x, y, t, detonationDelay = 220) {
            // The payload first depresses the water, then detonates. The cavity closes as
            // the pressure front expands; there is no abrupt full-screen white strobe.
            const cavity = (1 - Math.exp(-t / 75)) * clamp(1 - Math.max(0, t - 450) / 1450, 0, 1);
            if (cavity > 0) {
                const rx = 5 + cavity * 22, ry = 3 + cavity * 13;
                c.save();
                const depth = c.createRadialGradient(x, y + 3, 1, x, y, rx);
                depth.addColorStop(0, 'rgba(1,7,13,.96)');
                depth.addColorStop(.55, 'rgba(3,14,22,.95)');
                depth.addColorStop(.86, 'rgba(22,52,64,.85)');
                depth.addColorStop(1, 'rgba(106,161,172,.2)');
                c.fillStyle = depth;
                c.beginPath();
                c.ellipse(x, y, rx, ry, 0, 0, TAU);
                c.fill();
                c.strokeStyle = rgba(151, 199, 208, cavity * .82);
                c.lineWidth = 1.6;
                c.beginPath();
                c.ellipse(x, y - 1, rx, ry, 0, Math.PI, TAU);
                c.stroke();
                c.strokeStyle = rgba(52, 104, 121, cavity * .75);
                c.lineWidth = 2.2;
                c.beginPath();
                c.ellipse(x, y + 2, rx * .83, ry * .68, 0, 0, Math.PI);
                c.stroke();
                for (let j = 0; j < 15; j++) {
                    const a = j / 15 * TAU, r = rx * (.91 + hash(j + 16) * .2);
                    circle(c, x + Math.cos(a) * r, y + Math.sin(a) * r * .58, 1 + hash(j + 80), rgba(189, 224, 225, cavity * (.3 + hash(j) * .45)));
                }
                c.restore();
            }
            const blast = t - detonationDelay;
            if (blast < 0)
                return;
            const flash = clamp(1 - blast / 520, 0, 1), growth = 1 - Math.exp(-blast / 150), fireRadius = 14 + growth * 75;
            if (flash > 0) {
                c.save();
                c.globalCompositeOperation = 'screen';
                c.globalAlpha = flash * .42;
                c.drawImage(this.sprites.hot, x - fireRadius * 1.3, y - fireRadius, fireRadius * 2.6, fireRadius * 2);
                c.globalAlpha = flash * .35;
                c.drawImage(this.sprites.glow, x - fireRadius * 2.1, y - fireRadius * .75, fireRadius * 4.2, fireRadius * 1.5);
                c.restore();
            }
            if (blast < 2200) {
                const u = clamp(blast / 2200, 0, 1), rr = 7 + Math.pow(u, .7) * 224;
                c.strokeStyle = rgba(207, 230, 226, (1 - u) * .74);
                c.lineWidth = 4.5 * (1 - u) + .7;
                c.beginPath();
                c.ellipse(x, y, rr, rr * .72, 0, 0, TAU);
                c.stroke();
                c.strokeStyle = rgba(126, 182, 193, (1 - u) * .4);
                c.lineWidth = 1.7;
                c.beginPath();
                c.ellipse(x, y, rr * .94, rr * .675, 0, 0, TAU);
                c.stroke();
                for (let j = 0; j < 22; j++) {
                    const a = j / 22 * TAU, r = rr * (.96 + hash(j + 80) * .08);
                    line(c, x + Math.cos(a) * r, y + Math.sin(a) * r * .72, x + Math.cos(a) * (r + 6 * (1 - u)), y + Math.sin(a) * (r + 6 * (1 - u)) * .72, rgba(184, 216, 218, (1 - u) * .3), .8);
                }
            }
            if (blast < 3900) {
                const age = blast / 3900, fade = clamp((1 - age) * 1.5, 0, .84), height = 108 * (1 - Math.exp(-blast / 620)), cap = 18 + 59 * (1 - Math.exp(-blast / 720)), wind = -blast * .006;
                for (let j = 0; j < 7; j++) {
                    const u = j / 6, rr = 10 + u * 10 + Math.sin(blast * .002 + j) * 2, xx = x + wind * u + Math.sin(j * 2.5 + blast * .0015) * 6, yy = y - height * u;
                    c.save();
                    c.globalAlpha = fade * (.4 + u * .14);
                    c.drawImage(blast < 500 ? this.sprites.smokeWarm : this.sprites.smoke, xx - rr, yy - rr * 1.1, rr * 2, rr * 2.2);
                    c.restore();
                }
                for (let j = 0; j < 14; j++) {
                    const a = j / 14 * TAU, swirl = Math.sin(blast * .0016 + j * 2) * 4, xx = x + wind + Math.cos(a) * cap * .64 + swirl, yy = y - height + Math.sin(a) * cap * .25 + Math.cos(j * 2.6 + blast * .001) * 5, rr = 17 + cap * .23 + hash(j + 41) * 8;
                    c.save();
                    c.globalAlpha = fade * (.6 + hash(j) * .22);
                    c.translate(xx, yy);
                    c.rotate(a * .28 + blast * .00007);
                    c.drawImage(blast < 700 ? this.sprites.smokeWarm : this.sprites[j % 2 ? 'smoke' : 'smoke2'], -rr, -rr * .85, rr * 2, rr * 1.7);
                    c.restore();
                }
                if (blast < 1000) {
                    const a = clamp(1 - blast / 1000, 0, 1);
                    c.save();
                    c.globalCompositeOperation = 'screen';
                    c.globalAlpha = a * .32;
                    c.drawImage(this.sprites.flame, x + wind - cap * .8, y - height - cap * .5, cap * 1.6, cap);
                    c.globalAlpha = a * .22;
                    c.drawImage(this.sprites.hot, x - 25, y - height * .65 - 25, 50, 60);
                    c.restore();
                }
                for (let j = 0; j < 6; j++) {
                    const angle = j / 6 * TAU, rad = 12 + Math.min(blast * .025, 45), rr = 15 + age * 18;
                    c.save();
                    c.globalAlpha = fade * .2;
                    c.drawImage(this.sprites.smoke, x + Math.cos(angle) * rad - rr, y + Math.sin(angle) * rad * .35 - rr, rr * 2, rr * 1.4);
                    c.restore();
                }
            }
        }
        drawParticles(c) {
            for (const r of this.ripples) {
                if (!this.visiblePoint(r.x, r.y, 150))
                    continue;
                const u = r.age / r.life;
                c.strokeStyle = r.hit ? rgba(249, 183, 89, (1 - u) * .55) : rgba(176, 216, 222, (1 - u) * .55);
                c.lineWidth = r.hit ? 1.8 * (1 - u) + .5 : 1.2;
                c.beginPath();
                c.ellipse(r.x, r.y, 3 + r.max * u, 2 + r.max * u * .68, 0, 0, TAU);
                c.stroke();
                if (!r.hit && u < .6) {
                    c.fillStyle = rgba(205, 234, 232, (1 - u / .6) * .12);
                    c.beginPath();
                    c.ellipse(r.x, r.y, 5 + 15 * u, 5 + 28 * u, 0, 0, TAU);
                    c.fill();
                }
            }
            for (const p of this.particles) {
                if (!this.visiblePoint(p.x, p.y, 100))
                    continue;
                const u = p.age / p.life, a = clamp(1 - u, 0, 1);
                if (p.kind === 'smoke') {
                    c.save();
                    c.globalAlpha = a * .68;
                    c.translate(p.x, p.y);
                    c.rotate(p.rotation + u * .3);
                    c.drawImage(this.sprites.smoke, -p.size, -p.size, p.size * 2, p.size * 2);
                    c.restore();
                }
                else if (p.kind === 'spark') {
                    line(c, p.x, p.y, p.x - p.vx * .028, p.y - p.vy * .028, rgba(255, 171 + Math.round(a * 55), 85 + Math.round(a * 55), a), p.size * a * .6 + .3);
                }
                else if (p.kind === 'water') {
                    line(c, p.x, p.y, p.x - p.vx * .02, p.y - p.vy * .025, rgba(181, 219, 225, a * .9), p.size * a * .5 + .3);
                }
                else {
                    c.save();
                    c.translate(p.x, p.y);
                    c.rotate(p.rotation + u * 3);
                    c.fillStyle = rgba(50, 42, 36, a);
                    path(c, [[-p.size * .6, -p.size * .25], [p.size * .3, -p.size * .5], [p.size * .7, p.size * .1], [-p.size * .3, p.size * .45]], true);
                    c.fill();
                    line(c, -p.size * .5, -p.size * .22, p.size * .3, -p.size * .45, rgba(155, 102, 56, a * .8), .6);
                    c.restore();
                }
            }
        }
        get snapshot() {
            const rect = this.canvas.getBoundingClientRect(), aim = this.hover?.valid === false ? this.hover : this.selected || this.hover, selection = aim ? { ...aim, ...this.cellValidity(aim.playerId, aim.index ?? aim.y * 10 + aim.x) } : null;
            const screen = point => {const q=this.toView(point.x,point.y);return {x:rect.x+q.x,y:rect.y+q.y};};
            const payloadView = (f, p = null) => { const releaseAt = p?.release ?? f.releaseAt, impactAt = p?.at ?? f.nukeAt, point = this.payloadPoint(f, p, (f.elapsed - releaseAt) / f.dropDuration); return { cell: p?.i ?? f.event.y * 10 + f.event.x, releaseAt: Math.round(releaseAt), impactAt: Math.round(impactAt), ...(p ? {} : { detonateAt: Math.round(f.detonateAt) }), fallDuration: f.dropDuration, vertical: false, direction: f.direction, angle: point.angle, visible: !this.reduced && f.elapsed >= releaseAt && f.elapsed < impactAt, releasePosition: screen(point.release), impactPosition: screen(point.impact), position: screen(point) }; };
            return {
                camera: { ...this.camera, perspective: !!this.perspectiveActive, yaw:this.angles().yaw, pitch:this.angles().pitch }, viewport: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                boards: this.boards.map(b => { const cells = this.visualCells(b), turn = this.isCurrentTurn(b); return { id: b.id, world: { x: b.x, y: b.y, size: SIZE }, screen: { x: rect.x + this.camera.x + b.x * this.camera.scale, y: rect.y + this.camera.y + b.y * this.camera.scale, size: SIZE * this.camera.scale }, alive: !!b.player?.alive, own: b.own, allied: b.allied, teamId: b.player?.team_id ?? null, currentTurn: turn, turnBorder: turn ? '#7ed6dc' : null, targetBorder: this.focusId === b.id ? '#d5bc7b' : null, visibleHulls: (b.player?.board.ships || []).filter(s => b.allied || this.revealEnabled || s.sunk && s.cells.every(i => cells[i] === 'sunk')).map(s => ({ cells: [...s.cells], sunk: s.sunk && s.cells.every(i => cells[i] === 'sunk') })), clearedWater: cells.flatMap((v, i) => v === 'cleared_water' ? [i] : []), pingMs: b.player?.ping_ms ?? null, connectionStatus: b.player?.connection_status || 'unknown', connected: b.player?.connected ?? false }; }),
                focusId: this.focusId, hover: selection ? { ...selection } : null, previewCells: selection?.valid ? footprint(this.weapon, selection.x, selection.y).filter(i => this.cellValidity(selection.playerId, i).valid) : [], blockedPreviewCells: selection ? footprint(this.weapon, selection.x, selection.y).filter(i => !this.cellValidity(selection.playerId, i).valid) : [], aimColor: selection?.valid ? '#e5cf92' : selection ? '#f18b7e' : null, multiTargets: this.multiTargets.map(t => ({ ...t, ...this.cellValidity(t.playerId, t.index, 'multishot') })), teamIntents: this.teamIntents.map(p => ({ ...p, renderedCursor: this.remotePointers.has(p.player_id) ? this.remotePointerAt(this.remotePointers.get(p.player_id)) : null })), pendingDuration: Math.ceil(this.pendingDuration), blockingDuration: Math.ceil(this.blockingDuration), hasBlockingAnimation: this.hasBlockingAnimation, serverTime: Math.round(this.serverNow()), pendingAction: this.state?.pending_action || null, activeAction: this.activeAction, reveal: { enabled: this.revealEnabled, available: this.state?.phase === 'finished' && this.state?.reveal_all === true, startedAt: this.revealStartedAt },
                effects: this.effects.map(f => ({
                    id: f.id, weapon: f.key, kind: f.event.kind, actorId: f.event.actor_id, phase: f.phase, startedAt: Math.round(f.start), elapsed: Math.round(f.elapsed), targetId: f.target.id, life: Math.round(f.life), blockingAt: Math.round(f.blockingAt), initialElapsed: Math.round(f.initialElapsed || 0), skippedImpacts: f.skippedImpacts || 0, animation: f.animation ? { actionId: f.animation.action_id, startedAt: f.animation.started_at_ms, endsAt: f.animation.ends_at_ms } : null, causedBy: f.causedBy || null, impactSchedule: f.impacts.map(p => ({ cell: p.i, at: Math.round(p.at), collisionOnly: !!p.collisionOnly })), pendingCells: f.impacts.filter(p => !f.triggered.has(p.i)).map(p => p.i), impactCallbacks: f.soundCount || 0, clearCallbacks: f.clearCount || 0,
                    cannonOrigin: GUNS.includes(f.key) ? { kind: f.launchKind, boardId: f.launchBoardId, shipCells: f.launchShipCells ? [...f.launchShipCells] : null, world: f.launch ? { ...f.launch } : null, screen: f.launch ? screen(f.launch) : null } : null,
                    launchOrigin: GUNS.includes(f.key) && f.launch ? { boardId: f.launchBoardId, kind: f.launchKind === 'own_ship' ? 'own-living-ship' : 'public-board', world: { ...f.launch }, screen: screen(f.launch) } : null,
                    cannon: GUNS.includes(f.key) && f.launch ? { origin: screen(f.launch), position: screen(this.cannonPoint(f, (f.elapsed - (f.cannonLaunchAt || 0)) / (f.cannonAt - (f.cannonLaunchAt || 0)))), positionWorld: this.cannonPoint(f, (f.elapsed - (f.cannonLaunchAt || 0)) / (f.cannonAt - (f.cannonLaunchAt || 0))), target: screen(f.center), targetWorld: { ...f.center }, duration: f.cannonAt - (f.cannonLaunchAt || 0), launchAt: f.cannonLaunchAt || 0, impactAt: f.cannonAt, visible: !this.reduced && f.elapsed >= (f.cannonLaunchAt || 0) && f.elapsed < f.cannonAt } : null,
                    aircraft: f.flight ? { direction: f.direction, renderScale: f.planeScale, wingHalfHeight: (f.key === 'nuke' ? 52 : f.key === 'fighter' ? 23 : 43) * f.planeScale * this.camera.scale, duration: Math.round(f.flight), start: screen(this.planePoseAt(f, 0)), end: screen(this.planePoseAt(f, f.flight)), position: screen(this.planePoseAt(f, f.elapsed)), angle: this.planePoseAt(f, f.elapsed).angle, releaseAt: f.releaseAt ?? null, anchorAt: f.planeAnchorAt, anchor: screen(this.planePoseAt(f, f.planeAnchorAt)), dive: null, visible: !this.reduced && f.elapsed < f.flight && !f.intercepted, intercepted: !!f.intercepted } : null,
                    payloads: f.key === 'nuke' && f.releaseAt !== undefined ? [payloadView(f)] : f.key === 'bomber' ? f.impacts.filter(p => p.release !== undefined).map(p => payloadView(f, p)) : [],
                    machinegun: f.key === 'fighter' && f.event.kind !== 'intercepted' ? { burstDuration: f.burstEndAt - f.releaseAt, bulletDuration: f.dropDuration, projectiles: f.impacts.map(p => ({ ...payloadView(f, p), kind: 'bullet' })), released: f.bursts?.size || 0 } : null, interference: f.event.kind === 'jammed' ? { scope: 'whole_board', visualClip: 'radar_disc', clip: { x: f.target.x + SIZE / 2, y: f.target.y + SIZE / 2, radius: SIZE * .43 }, contactCells: [], installedDeviceVisible: !!f.target.allied && f.elapsed < 650 } : null,
                    torpedo: f.travelDuration ? { direction: f.direction, duration: f.travelDuration, speed: f.travelSpeed, worldStart: { x: f.travelStartX, y: f.center.y }, worldEnd: { x: f.travelEndX, y: f.center.y }, start: screen({ x: f.travelStartX, y: f.center.y }), end: screen({ x: f.travelEndX, y: f.center.y }), position: screen(this.torpedoPoint(f, f.elapsed / f.travelDuration)), positionWorld: this.torpedoPoint(f, f.elapsed / f.travelDuration), trajectory: { ...f.trajectory, cells: [...f.trajectory.cells] }, visible: !this.reduced && f.elapsed < f.travelDuration } : null,
                    mine: f.event.kind === 'mine' ? { sourceId: f.event.actor_id, sourcePosition: screen(f.mineSource), targetPosition: screen(f.center), sourceVisible: f.elapsed >= f.mineEmergeAt && f.elapsed < f.mineDetonateAt, transferVisible: false, targetVisible: false, position: null, triggerAt: Math.round(f.mineTriggerAt), emergeAt: Math.round(f.mineEmergeAt), detonateAt: Math.round(f.mineDetonateAt), transferAt: null, transferDuration: 0, arrivalAt: null, counterstrikeAt: Math.round(f.mineCounterAt), counterstrikeDelay: f.mineCounterAt - f.mineDetonateAt, counterstrikeVisible: f.phase === 'mine-counterstrike' } : null,
                })),
                particles: this.particles.length, burningShips: this.boards.reduce((n, b) => { const cells = this.visualCells(b); return n + (b.player?.board.ships || []).filter(s => s.sunk && s.cells.every(i => cells[i] === 'sunk')).length; }, 0), renderedFrames: this.frames, fps: Math.round(this.fps), reducedMotion: this.reduced,
            };
        }
    }
    window.BattleScene = BattleScene;
    window.abyssFootprint = footprint;
})();
