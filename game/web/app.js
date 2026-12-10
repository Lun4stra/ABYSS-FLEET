'use strict';
(() => {
    const $ = (s, r = document) => r.querySelector(s);
    const $$ = (s, r = document) => [...r.querySelectorAll(s)];
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const iconPaths = {
        target: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/>',
        grid: '<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
        server: '<rect x="3" y="3" width="18" height="7" rx="1"/><rect x="3" y="14" width="18" height="7" rx="1"/><path d="M6 6.5h1m-1 11h1M11 6.5h7m-7 11h7"/>',
        chart: '<path d="M3 3v18h18M7 16v-4m5 4V8m5 8V5"/>',
        sound: '<path d="M3 9h4l5-4v14l-5-4H3zM16 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/>',
        muted: '<path d="M3 9h4l5-4v14l-5-4H3zM16 9l5 6m0-6-5 6"/>',
        settings: '<circle cx="12" cy="12" r="3"/><path d="m9 3-.8 2.8-2.8.8L3 9l1.5 3L3 15l2.4 2.4 2.8.8L9 21h6l.8-2.8 2.8-.8L21 15l-1.5-3L21 9l-2.4-2.4-2.8-.8L15 3Z"/>',
        arrow: '<path d="M4 12h15m-5-5 5 5-5 5"/>',
        arrowleft: '<path d="M20 12H5m5-5-5 5 5 5"/>',
        chevron: '<path d="m8 5 7 7-7 7"/>',
        refresh: '<path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6"/>',
        minus: '<path d="M4 12h16"/>',
        team: '<circle cx="8" cy="8" r="3"/><circle cx="18" cy="9" r="2"/><path d="M2 21v-3a6 6 0 0 1 12 0v3m2-6a4 4 0 0 1 6 3v3"/>',
        improved: '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6Z"/>',
        multishot: '<circle cx="6" cy="7" r="3"/><circle cx="18" cy="7" r="3"/><circle cx="12" cy="18" r="3"/><path d="M12 2v3M2 17h3m14 0h3"/>',
        decoy: '<circle cx="12" cy="12" r="3"/><path d="M5 5a10 10 0 0 1 14 0M3 9a9 9 0 0 0 0 6m2 4a10 10 0 0 0 14 0m2-4a9 9 0 0 0 0-6" stroke-dasharray="3 3"/>',
        jammer: '<path d="m3 13 3-5 3 8 3-12 3 16 3-12 3 5M3 3h5m8 18h5"/>',
        plus: '<path d="M12 4v16M4 12h16"/>',
        shield: '<path d="m12 3 8 3v7c0 4-8 8-8 8s-8-4-8-8V6Z"/><path d="m8 12 3 3 5-6"/>',
        lock: '<rect x="5" y="10" width="14" height="11" rx="1"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
        globe: '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18M5 7h14M5 17h14"/>',
        fleet: '<path d="m2 14 4 6h12l4-6-10-4Z"/><path d="M7 12V6h10v6M10 6V3h4v3M5 22l3-1 4 1 4-1 3 1"/>',
        check: '<path d="m5 12 4 4L20 5"/>',
        clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
        cannon: '<circle cx="12" cy="12" r="7"/><path d="M12 2v6m0 8v6M2 12h6m8 0h6"/><circle cx="12" cy="12" r="1"/>',
        radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12 18.4 5.6M12 3v3M3 12h3m6 6v3m6-9h3"/><circle cx="8" cy="15" r="1"/>',
        bomber: '<path d="m12 2 2 8 7 5v2l-7-2v5l-2 2-2-2v-5l-7 2v-2l7-5Z"/>',
        fighter: '<path d="m12 2 2 8 7 4v3l-7-2-1 4 3 2H8l3-2-1-4-7 2v-3l7-4Z"/>',
        torpedo: '<path d="M7 8h9c4 0 6 4 6 4s-2 4-6 4H7l-4 3v-6l-2-1 2-1V5Z"/><path d="M8 8v8M17 9v6"/>',
        nuke: '<circle cx="12" cy="12" r="2"/><path d="m10.5 8-3-5.2A10 10 0 0 0 2.3 12h6M13.5 8l3-5.2a10 10 0 0 1 5.2 9.2h-6M9 15.3l-3 5.2a10 10 0 0 0 12 0l-3-5.2"/>',
        mine: '<circle cx="12" cy="12" r="6"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3"/><circle cx="12" cy="12" r="1.5"/>',
        aa: '<path d="M4 20h16M8 20v-4h8v4M12 16V9M8 5l4 5 4-5M4 9l4 3m12-3-4 3"/><path d="m3 3 2 2m16-2-2 2"/>',
        pass: '<path d="m4 5 10 7L4 19ZM18 5v14"/>',
        close: '<path d="m5 5 14 14m0-14L5 19"/>',
        info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v1"/>',
        bolt: '<path d="M13 2 4 14h7l-1 8 10-13h-7Z"/>',
        cup: '<path d="M7 3h10v6a5 5 0 0 1-10 0ZM7 5H3v3a5 5 0 0 0 5 5m9-8h4v3a5 5 0 0 1-5 5M12 14v5m-4 2h8m-6-2h4"/>',
        rotate: '<path d="M20 9a8 8 0 1 0 0 6M20 3v6h-6"/>',
        edit: '<path d="m16 3 5 5-12 12-6 1 1-6Zm-3 3 5 5M3 21l6-1"/>',
        save: '<path d="M4 3h13l4 4v14H3V3ZM7 3v6h10V3M7 21v-8h10v8"/>',
        logout: '<path d="M10 3H4v18h6m4-14 5 5-5 5M8 12h11"/>',
        link: '<path d="m10 14 4-4M7 15l-2 2a3 3 0 0 0 4 4l5-5a3 3 0 0 0 0-4M17 9l2-2a3 3 0 0 0-4-4l-5 5a3 3 0 0 0 0 4"/>',
        user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-3a8 8 0 0 1 16 0v3"/>',
        bot: '<rect x="4" y="6" width="16" height="14" rx="2"/><path d="M12 2v4M2 11h2m16 0h2M8 11v2m8-2v2m-8 4h8"/>',
        copy: '<path d="M8 8h13v13H8ZM16 8V3H3v13h5"/>',
    };
    const ico = (name, cls = '') => `<svg viewBox="0 0 24 24" aria-hidden="true"${cls ? ` class="${cls}"` : ''}>${iconPaths[name] || iconPaths.target}</svg>`;
    const PALETTE = ['#61e5c4', '#e7bc6c', '#7ea6e7', '#bc93d2', '#e99378', '#73b9c9', '#adbf79', '#d38fa9'];
    const WEAPON_GROUPS = { gunnery: { name: 'ОРУДИЯ', weapons: ['cannon', 'improved', 'multishot', 'torpedo'] }, air: { name: 'АВИАЦИЯ', weapons: ['bomber', 'fighter', 'nuke'] }, intel: { name: 'РАЗВЕДКА', weapons: ['radar', 'decoy', 'jammer'] }, defense: { name: 'ЗАЩИТА', weapons: ['mine', 'aa'] } };
    const WEAPONS = {
        cannon: { name: 'ОГОНЬ', title: 'Палубное орудие', description: 'Прицельный удар по одной клетке.', detail: '1 клетка · попадание сохраняет ход', key: '1', stock: '∞' },
        radar: { name: 'РАДАР', title: 'Радар', description: 'Сканирует область 3×3. Контакты видны только вам до завершения двух следующих ваших действий. Урона не наносит.', detail: '3×3 · личная разведка · 2 действия', key: '2', stock: '2 заряда' },
        bomber: { name: 'АВИАЦИЯ', title: 'Бомбардировщик', description: 'Поражает область 3×3. Может быть перехвачен ПВО противника.', detail: '3×3 · ПВО может перехватить · конец хода', key: '3', stock: '2 вылета' },
        fighter: { name: 'ШТУРМ', title: 'Штурмовая авиация', description: 'Штурмовик проходит над областью 6×2 и выпускает короткую плотную очередь по всем новым клеткам. Может быть перехвачен ПВО.', detail: '6×2 · пулемётный проход · конец хода', key: '4', stock: '2 вылета' },
        torpedo: { name: 'ТОРПЕДА', title: 'Подводная атака', description: 'Торпеда проходит выбранную строку слева направо и взрывается при первом столкновении с кораблём, миной или ПВО. За этой точкой урона нет.', detail: 'По строке до первого препятствия · конец хода', key: '5', stock: '2 запуска' },
        nuke: { name: 'ЯДРО', title: 'Ядерный удар', description: 'Мощный удар по области 5×5. Разблокируется в четвёртом раунде. Один заряд на игрока.', detail: '5×5 · с 4-го раунда · конец хода', key: '6', stock: '1 заряд' },
        mine: { name: 'МИНЫ', title: 'Морская мина', description: 'Устанавливается в пустой клетке своего поля. При подрыве наносит ответный удар 3×3 по тем же координатам на поле атакующего.', detail: 'На своём поле · ответный удар 3×3', key: '7', stock: '2 мины' },
        aa: { name: 'ПВО', title: 'Противовоздушная оборона', description: 'Устанавливается на своём поле. Прикрывает радиус две клетки и перехватывает один авианалёт.', detail: 'На своём поле · радиус 2 · 1 перехват', key: '8', stock: '2 установки' },
        improved: { name: 'УСИЛЕННЫЙ', title: 'Усиленный выстрел', description: 'Центр и четыре соседние клетки в форме плюса. Расходует очки и завершает ход.', detail: 'Плюс · до 5 клеток · конец хода', key: '9', stock: '2 залпа' },
        multishot: { name: 'ЗАЛП', title: 'Многозарядный залп', get description() { return 'Минимум 2 выстрела за ' + multishotCost(2) + ' очк. Каждый дополнительный выстрел добавляет ' + multishotIncrement() + ' очк. к общей цене: 3 выстрела - ' + multishotCost(3) + ' очк., 8 выстрелов - ' + multishotCost(8) + ' очк. Выберите отдельную цель для каждого снаряда.'; }, get detail() { return '2 выстрела за ' + multishotCost(2) + ' очк. · каждый следующий +' + multishotIncrement() + ' очк.'; }, key: '0', stock: '2 залпа' },
        decoy: { name: 'ОБМАНКА', title: 'Ложный контакт', description: 'Установите ложный контакт на своём поле: вражеский радар примет его за корабль.', detail: 'Ложная цель для радара · на своём поле', key: '-', stock: '2 установки' },
        jammer: { name: 'ПОМЕХИ', title: 'Постановщик помех', description: 'Глушит один следующий вражеский сканер, затем исчезает. Не выдаёт область, в которой находятся корабли.', detail: 'Защищает весь флот · один перехват сканера', key: '=', stock: '2 включения' },
    };
    let state = null, session = null, base = '', localURL = '', view = 'directory', scene = null, config = {}, serverConnected = false, rooms = [], weapon = 'cannon', targetId = null;
    let nickname = localStorage.getItem('abyss_nickname') || '', serverAddress = localStorage.getItem('abyss_server_address') || '', muted = localStorage.getItem('abyss_muted') === 'true';
    let pollBusy = false, roomsRefreshBusy = false, actionBusy = false, lastRevision = -1, seenEvents = new Set(), lastErrorAt = 0, touchSelection = null, touchMode = matchMedia('(pointer:coarse)').matches, editFleet = null, selectedShip = 0, horizontal = true, createMode = 'advanced', createFormat = 'free_for_all', finishTimer = null, menuFrame = 0, pendingRestore = null;
    const main = $('#main-content');
    const gameAudio = new AbyssAudio(), profile = new AbyssProfile(), rating = new AbyssRating(api), finalReview = new FleetFinalReview();
    let teamConfirmTimer = null, sceneScreenCursor = null, routePlanner = {points:[],running:false,paused:false,editing:false,index:0,awaiting:null};
    let profileDraft = null, pendingProfileNavigation = null, profileApplying = false, multiCount = 2, multiTargets = [], weaponGroup = 'gunnery', presenceCursor = null, presenceAim = null, presenceBusy = false, presenceReadBusy = false, lastPresenceServerTime = 0, presenceAbort = null, lastPresence = '', lastPresenceAt = 0;
    let pendingRefreshTimer = null, pendingRefreshKey = null, pendingRefreshRequested = null;
    let deployment = null, deploymentBusy = false, hostRefreshBusy = false, lastTurnNotice = null, lastActionGate = false;
    muted = gameAudio.getSettings().muted;
    let networkMode = localStorage.getItem('abyss_network_mode') === 'local' ? 'local' : 'server', localHost = { running: false, url: null, port: 8787, addresses: [] }, lastProfileError = null;
    let officialStatus = { state: 'checking', ping: null, checked: 0 }, serverProbeBusy = false, lastLatencyReport = 0, latencyRoom = null, lastScreenKey = null;
    const officialURL = () => normalizeBase(config.official_server_url || 'http://51.195.41.181:8787');
    const compatibleServerVersion = version => /^0\.7\.\d+$/.test(String(version || '')); // 0.7.0 and compatible maintenance updates
    const saveNickname = value => { nickname = String(value || '').trim(); localStorage.setItem('abyss_nickname', nickname); return nickname; };
    const economy = () => state?.economy || { starting_points: 0, hit_reward: 1, sunk_reward: 2, elimination_reward: 3, multishot_increment: 3, costs: { radar: 5, bomber: 14, fighter: 18, torpedo: 12, nuke: 30, mine: 4, aa: 4, improved: 6, multishot: 5, decoy: 4, jammer: 6 } };
    const myPlayer = () => state?.players.find(p => p.id === state.you), playerById = id => state?.players.find(p => p.id === id);
    const isSpectator = () => state?.role === 'spectator' || !!state && (!myPlayer() || !myPlayer().alive);
    const teamGame = () => state?.format === 'teams';
    const myTeam = () => state?.teams?.find(t => t.id === myPlayer()?.team_id);
    const teamName = id => id == null ? 'НИЧЬЯ' : state?.teams?.find(t => t.id === id)?.name || ('КОМАНДА ' + id);
    const sameTeam = id => teamGame() && playerById(id)?.team_id != null && playerById(id)?.team_id === myPlayer()?.team_id;
    const ownPlan = () => state?.planning?.plans?.find(p => p.player_id === state.you) || null;
    const isMyTurn = () => state?.phase === 'battle' && !!myPlayer()?.alive && (teamGame() ? state.current_team_id === myPlayer().team_id : state.current_player_id === state.you);
    const pointsAvailable = () => teamGame() ? Math.max(0, (myTeam()?.combat_points ?? myPlayer()?.combat_points ?? 0) - (myTeam()?.reserved_points ?? 0) + (ownPlan()?.cost || 0)) : (myPlayer()?.combat_points || 0);
    const DEFENSIVE = ['mine', 'aa', 'decoy', 'jammer'];
    const OFFENSIVE = ['radar', 'cannon', 'improved', 'multishot', 'fighter', 'bomber', 'torpedo', 'nuke'];
    const multishotIncrement = () => economy().multishot_increment ?? 3;
    const multishotCost = count => (economy().costs?.multishot ?? 5) + Math.max(0, count - 2) * multishotIncrement();
    const weaponCost = (key = weapon) => key === 'multishot' ? multishotCost(multiCount) : (economy().costs[key] || 0);
    const animationLocked = () => !!state?.pending_action || (scene?.blockingDuration || 0) > 1;
    const canTakeAction = () => isMyTurn() && !actionBusy && !animationLocked();
    const serverNowMs = () => Number.isFinite(state?.client_server_time_ms) ? state.client_server_time_ms + performance.now() - state.client_received_at_ms : Date.now();
    const resolvedCannonCell = (id, x, y, key = weapon) => ['cannon','multishot'].includes(key) && ['hit', 'sunk', 'water', 'cleared_water'].includes(playerById(id)?.board.cells[y * 10 + x]);
    const playerColor = id => playerById(id)?.cursor_color || (id === state?.you ? profile.cursorColor : PALETTE[Math.max(0, state?.players.findIndex(p => p.id === id) ?? 0) % PALETTE.length]);
    const coord = (x, y) => 'ABCDEFGHIJ'[x] + (y + 1), normalizeBase = url => String(url || '').trim().replace(/\/+$/, '');
    function normalizeAddress(value) { const raw = String(value || '').trim(); if (!raw)
        throw Error('Введите IP-адрес сервера.'); const explicit = /^https?:\/\//i.test(raw), url = new URL(explicit ? raw : 'http://' + raw); if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== '/')
        throw Error('Введите IP:порт или адрес HTTP(S), без пути и пароля.'); if (!explicit && !url.port)
        url.port = '8787'; return url.origin; }
    async function api(path, method = 'GET', body = null, auth = false, requestBase = base) {
        const requestStartedAt = performance.now();
        let result, status, text;
        const authToken = typeof auth === 'string' ? auth : auth ? session?.token : null;
        if (window.__TAURI__?.core?.invoke) {
            const reply = await __TAURI__.core.invoke('api_request', { base: normalizeBase(requestBase), path, method, body, token: authToken });
            status = reply.status;
            text = reply.body;
        }
        else {
            const headers = { Accept: 'application/json' };
            if (body !== null)
                headers['Content-Type'] = 'application/json';
            if (authToken)
                headers.Authorization = 'Bearer ' + authToken;
            const ctrl = new AbortController(), timeout = setTimeout(() => ctrl.abort(), 12000);
            try {
                const response = await fetch(normalizeBase(requestBase) + path, { method, headers, body: body === null ? undefined : JSON.stringify(body), signal: ctrl.signal, cache: 'no-store' });
                status = response.status;
                text = await response.text();
            }
            catch (error) {
                throw Error(error.name === 'AbortError' ? 'Сервер не ответил за 12 секунд. Проверьте адрес и порт 8787.' : 'Не удалось связаться с сервером. Проверьте подключение и адрес.');
            }
            finally {
                clearTimeout(timeout);
            }
        }
        try {
            result = typeof text === 'string' ? JSON.parse(text) : text;
        }
        catch {
            const error = Error(status >= 400 ? 'Сервер недоступен (HTTP ' + status + '). Повторите подключение позже.' : 'По этому адресу нет ответа игрового сервера.');
            error.status = status;
            throw error;
        }
        if (status < 200 || status >= 300) {
            const error = Error(result?.error || 'Ошибка сервера ' + status);
            error.status = status;
            error.code = result?.code;
            throw error;
        }
        if (result?.players && Number.isFinite(result.server_time_ms)) {
            const receivedAt = performance.now();
            Object.defineProperties(result, { client_received_at_ms: { value: receivedAt }, client_server_time_ms: { value: result.server_time_ms + Math.min(250, (receivedAt - requestStartedAt) / 2) } });
        }
        $('#network-state').classList.remove('offline');
        return result;
    }
    function toast(message, error = false, duration = 3600) { const region = $('#toast-region'); if (!region) return; for (const old of region.querySelectorAll('.toast:not(.out)')) if (old.textContent === String(message)) return; const el = document.createElement('div'); el.className = 'toast' + (error ? ' error' : ''); el.textContent = message; region.append(el); setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 250); }, duration); }
    function sound(type = 'click', options = {}) { gameAudio.play(type, options); }
    function sceneImpact(key, hit, options = {}) {
        if (options.kind === 'perimeter')
            return;
        if (options.kind === 'deployment') {
            sound('deploy', options);
            return;
        }
        if (key === 'aa' && options.kind === 'intercepted') {
            sound('aa', options);
            return;
        }
        if (key === 'radar')
            return;
        if (key === 'nuke' && options.first)
            sound('nuke', options);
        gameAudio.playImpact(hit, { ...options, weapon: key, roomId: state?.id || session?.room_id });
    }
    function screenEntrance(key) {
        if (lastScreenKey === key)
            return;
        lastScreenKey = key;
        main.getAnimations().forEach(a => a.cancel());
        // Screen identity is tracked without replaying an entrance on tabs or polling.
    }
    const interactiveTarget = e => e.target instanceof Element ? e.target.closest('button,[role="button"],input[type="range"]') : null;
    document.addEventListener('pointerover', e => { const target = interactiveTarget(e); if (e.pointerType === 'touch' || !target || target.disabled || target.contains(e.relatedTarget))
        return; sound('ui_hover'); }, { passive: true });
    document.addEventListener('pointerout', e => { const target = interactiveTarget(e); if (e.pointerType === 'touch' || !target || target.disabled || target.contains(e.relatedTarget))
        return; sound('ui_leave'); }, { passive: true });
    document.addEventListener('click', e => { const target = interactiveTarget(e); if (target && !target.disabled)
        sound('click'); }, true);
    function signalBars(level) { return '<span class="signal-bars" aria-hidden="true">' + [1, 2, 3, 4].map(n => '<i' + (n <= level ? ' class="lit"' : '') + '></i>').join('') + '</span>'; }
    function connectionInfo(player) {
        const status = player.connection_status || (player.bot ? 'server' : 'unknown'), ping = Number.isFinite(player.ping_ms) ? Math.round(player.ping_ms) : null;
        if (status === 'server')
            return { text: 'БОТ', level: 4, status: 'server', title: 'Бот работает на сервере' };
        if (status === 'offline')
            return { text: 'ОФЛАЙН', level: 0, status: 'offline', title: 'Нет свежего ответа от игрока' };
        if (ping === null)
            return { text: '...', level: 0, status: 'checking', title: 'Ожидание измерения задержки' };
        return { text: ping + ' мс', level: ping <= 80 ? 4 : ping <= 160 ? 3 : ping <= 300 ? 2 : 1, status: ping > 300 ? 'slow' : 'online', title: 'Задержка до сервера: ' + ping + ' мс' };
    }
    function playerPing(player) { const info = connectionInfo(player); return '<span class="player-ping ' + info.status + '" data-player-ping="' + esc(player.id) + '" title="' + esc(info.title) + '"><span>' + info.text + '</span>' + signalBars(info.level) + '</span>'; }
    function updateConnectionIndicators() { for (const element of $$('[data-player-ping]')) {
        const player = playerById(element.dataset.playerPing);
        if (!player)
            continue;
        const info = connectionInfo(player), html = '<span>' + info.text + '</span>' + signalBars(info.level);
        if (element.innerHTML !== html)
            element.innerHTML = html;
        element.className = 'player-ping ' + info.status;
        element.title = info.title;
    } }
    function officialStatusHTML() {
        const online = officialStatus.state === 'online', checking = officialStatus.state === 'checking';
        return '<div class="official-server ' + officialStatus.state + '" data-testid="server-status" data-state="' + officialStatus.state + '"><span class="network-dot"></span><div><strong>ABYSS FLEET</strong><small>' + (checking ? 'ПРОВЕРКА СОЕДИНЕНИЯ' : online ? 'ОНЛАЙН' : 'ОФЛАЙН') + '</small></div><span class="server-latency" data-testid="server-ping">' + (online ? officialStatus.ping + ' мс' : checking ? '...' : '-') + signalBars(online ? (officialStatus.ping <= 80 ? 4 : officialStatus.ping <= 160 ? 3 : officialStatus.ping <= 300 ? 2 : 1) : 0) + '</span></div>';
    }
    function updateOfficialStatus() { const element = $('[data-testid="server-status"]'); if (element)
        element.outerHTML = officialStatusHTML(); }
    async function probeOfficialServer(force = false) {
        if (serverProbeBusy || document.hidden || view !== 'directory' || networkMode !== 'server' || !force && Date.now() - officialStatus.checked < 10000)
            return;
        serverProbeBusy = true;
        const started = performance.now();
        try {
            const health = await api('/api/health', 'GET', null, false, officialURL());
            if (!health.ok || health.engine !== 'rust')
                throw Error('Invalid game health');
            officialStatus = { state: 'online', ping: Math.max(1, Math.round(performance.now() - started)), checked: Date.now() };
        }
        catch {
            officialStatus = { state: 'offline', ping: null, checked: Date.now() };
        }
        finally {
            serverProbeBusy = false;
            updateOfficialStatus();
        }
    }
    async function reportLatency(asked, rtt) {
        if (asked !== session)
            return;
        const key = asked.room_id + ':' + asked.player_id;
        if (latencyRoom !== key) {
            latencyRoom = key;
            lastLatencyReport = 0;
        }
        if (Date.now() - lastLatencyReport < 5000)
            return;
        lastLatencyReport = Date.now();
        try {
            const info = await api('/api/rooms/' + encodeURIComponent(asked.room_id) + '/latency', 'POST', { rtt_ms: Math.round(rtt) }, true, asked.base);
            if (asked === session) {
                const me = myPlayer();
                if (me) {
                    me.ping_ms = info.ping_ms;
                    me.connected = true;
                    me.connection_status = 'online';
                    updateConnectionIndicators();
                }
            }
        }
        catch { }
    }
    function cursorSVG(color, link = false) {
        return AbyssCursor.svg(color, link ? 'pointer' : 'default');
    }
    function applyCursor(color = profile.ownCursorColor) {
        const root = document.documentElement;
        root.style.setProperty('--cursor-color', color);
        root.style.setProperty('--game-cursor', AbyssCursor.css(color));
        root.style.setProperty('--game-pointer', AbyssCursor.css(color, 'pointer'));
    }
    const profileDirty = () => !!profileDraft && (profileDraft.color !== profile.cursorColor || profileDraft.useCursorColor !== profile.useCursorColor);
    function guardProfileNavigation(next) {
        if (!profileDirty() || !$('#modal-root [data-modal-kind="profile"]'))
            return false;
        pendingProfileNavigation = next;
        if ($('#profile-unsaved'))
            return true;
        const panel = $('#modal-root .modal'), notice = document.createElement('section');
        notice.id = 'profile-unsaved';
        notice.className = 'profile-unsaved';
        notice.setAttribute('role', 'alertdialog');
        notice.setAttribute('aria-modal', 'true');
        notice.setAttribute('aria-label', 'Несохранённый цвет курсора');
        notice.innerHTML = '<div><h3>ЦВЕТ НЕ ПРИМЕНЁН</h3><p>Сохранить выбранный цвет перед закрытием личного дела?</p><div class="modal-actions">' + button('ПРИМЕНИТЬ И ЗАКРЫТЬ', 'profile-apply-close', 'check', 'primary') + button('ЗАКРЫТЬ БЕЗ СОХРАНЕНИЯ', 'profile-discard-close') + '</div></div>';
        panel.append(notice);
        $('.modal-body', panel).inert = true;
        $('.modal-close', panel).disabled = true;
        $('#profile-apply-close').onclick = async () => { if (profileApplying)
            return; try {
            await applyProfileAppearance();
            const go = pendingProfileNavigation;
            pendingProfileNavigation = null;
            closeModal(true);
            go?.();
        }
        catch (error) {
            toast(error.message, true);
        } };
        $('#profile-discard-close').onclick = () => { const go = pendingProfileNavigation; pendingProfileNavigation = null; profileDraft = null; closeModal(true); go?.(); };
        $('#profile-apply-close').focus();
        return true;
    }
    function closeModal(force = false) {
        if (force !== true && guardProfileNavigation(() => closeModal(true)))
            return false;
        const backdrop = $('#modal-root .modal-backdrop');
        if (!backdrop)
            return true;
        backdrop.getAnimations({ subtree: true }).forEach(a => a.cancel());
        backdrop.remove();
        profileDraft = null;
        pendingProfileNavigation = null;
        return true;
    }
    function modal(title, body, wide = false, kind = 'generic') {
        let backdrop = $('#modal-root .modal-backdrop'), panel = backdrop?.querySelector('.modal');
        const first = !backdrop;
        if (first) {
            backdrop = document.createElement('div');
            backdrop.className = 'modal-backdrop';
            panel = document.createElement('section');
            panel.className = 'modal';
            panel.setAttribute('role', 'dialog');
            panel.setAttribute('aria-modal', 'true');
            backdrop.append(panel);
            $('#modal-root').append(backdrop);
            backdrop.onclick = e => { if (e.target === backdrop)
                closeModal(); };
        }
        panel.getAnimations({ subtree: true }).forEach(a => a.cancel());
        panel.className = 'modal' + (wide ? ' wide' : '');
        panel.dataset.modalKind = kind;
        panel.setAttribute('aria-label', title);
        panel.innerHTML = '<header><h2>' + esc(title) + '</h2><button class="icon-button modal-close" aria-label="Закрыть">' + ico('close') + '</button></header><div class="modal-body">' + body + '</div>';
        $('.modal-close', panel).onclick = () => closeModal();
        backdrop.dataset.transition = 'open';
        if (first)
            panel.animate([{ transform: 'translateY(7px)', opacity: .75 }, { transform: 'translateY(0)', opacity: 1 }], { duration: 170, easing: 'cubic-bezier(.2,.7,.2,1)' });
        if (kind !== 'profile')
            profileDraft = null;
        void publishPresence(true);
        return panel;
    }
    async function applyProfileAppearance() {
        if (!profileDraft || profileApplying)
            return;
        profileApplying = true;
        updateProfileAppearance();
        const color = profileDraft.color, useCursorColor = profileDraft.useCursorColor;
        try {
            if (session)
                await roomCommand('appearance', { cursor_color: color });
            profile.setAppearance({ cursor_color: color, use_cursor_color: useCursorColor });
            applyCursor();
            if (myPlayer())
                myPlayer().cursor_color = color;
            updateProfileAppearance();
            scene?.setState(state);
            void publishPresence(true);
        }
        finally {
            profileApplying = false;
            updateProfileAppearance();
        }
    }
    function updateProfileAppearance() {
        if (!profileDraft)
            return;
        const color = profileDraft.color, preview = $('#profile-cursor-preview');
        if (preview)
            preview.innerHTML = cursorSVG(color);
        const value = $('#cursor-color-value');
        if (value)
            value.textContent = color.toUpperCase();
        const input = $('#cursor-color');
        if (input && input.value !== color)
            input.value = color;
        $$('[data-cursor-color]').forEach(b => b.classList.toggle('active', b.dataset.cursorColor === color));
        const apply = $('#apply-appearance');
        if (apply) {
            apply.disabled = !profileDirty() || profileApplying;
            apply.textContent = profileApplying ? 'ПРИМЕНЕНИЕ...' : profileDirty() ? 'ПРИМЕНИТЬ' : 'ПРИМЕНЕНО';
        }
        const applyClose = $('#profile-apply-close');
        if (applyClose)
            applyClose.disabled = profileApplying;
        const status = $('#appearance-status');
        if (status)
            status.textContent = profileDirty() ? 'Изменения вступят в силу после применения.' : 'Цвет курсора и командных отметок сохранён.';
    }
    function button(label, id, icon = '', kind = '') { return '<button class="button ' + kind + '" id="' + id + '">' + (icon ? ico(icon) : '') + label + '</button>'; }
    function stopScene() { if (scene) {
        scene.destroy();
        scene = null;
    } if (deployment) {
        deployment.destroy();
        deployment = null;
    } document.body.classList.remove('in-battle'); }
    function setView(next) {
        if (next === 'results') {
            if (state && (state.phase === 'battle' || state.phase === 'finished')) {
                if (view !== 'battle') { view = 'battle'; render(); }
                showBattleStats();
            }
            return;
        }
        view = next;
        render();
    }
    async function connectServer(address, name) {
        const endpoint = normalizeAddress(address), nextName = String(name || '').trim();
        if (!nextName)
            throw Error('Введите позывной.');
        const health = await api('/api/health', 'GET', null, false, endpoint);
        if (!compatibleServerVersion(health.version))
            throw Error('Версия сервера ' + (health.version || 'неизвестна') + ' несовместима. Нужен сервер серии 0.7.x.');
        base = endpoint;
        serverAddress = String(address).trim();
        nickname = nextName;
        localStorage.setItem('abyss_nickname', nickname);
        localStorage.setItem('abyss_server_address', serverAddress);
        serverConnected = true;
        await rating.connect(health, endpoint, nextName, networkMode === 'practice');
        if (rating.error)
            toast('Рейтинг недоступен: ' + rating.error, true, 6500);
        if (pendingRestore && normalizeBase(pendingRestore.base) === endpoint) {
            session = pendingRestore;
            pendingRestore = null;
            await pollState(true);
            sound('turn');
            return { url: base, nickname };
        }
        await loadRooms();
        view = 'directory';
        renderDirectory();
        sound('turn');
        return { url: base, nickname };
    }
    async function loadRooms() {
        if (!serverConnected)
            return;
        const endpoint = base, data = await api('/api/rooms', 'GET', null, false, endpoint);
        if (serverConnected && base === endpoint)
            rooms = (data.rooms || []).filter(room => room.phase !== 'finished');
    }
    function roomEntriesHTML() {
        return rooms.length ? rooms.map(r => '<button class="room-entry" data-join="' + esc(r.id) + '"><div><strong>' + esc(r.name) + '</strong><span>' + (r.mode === 'classic' ? 'Классика' : 'Арсенал') + ' / ' + (r.format === 'teams' ? 'Командный / ' : '') + (r.phase === 'lobby' ? 'Подготовка' : 'Идёт бой') + '</span></div><span class="room-entry-count">' + r.players + ico(r.phase === 'lobby' ? 'arrow' : 'globe') + '</span></button>').join('') : '<p class="menu-empty">Нет открытых операций.<br>Создайте комнату для вашей команды.</p>';
    }
    function bindRoomEntries() { $$('[data-join]').forEach(el => el.onclick = () => joinRoom(el.dataset.join, nickname).catch(e => toast(e.message, true))); }
    async function refreshRoomDirectory() {
        if (roomsRefreshBusy || view !== 'directory' || !serverConnected || document.hidden)
            return;
        roomsRefreshBusy = true;
        const before = JSON.stringify(rooms);
        try {
            await loadRooms();
            const list = $('[data-testid="room-list"]');
            if (view === 'directory' && list && JSON.stringify(rooms) !== before) {
                list.innerHTML = roomEntriesHTML();
                bindRoomEntries();
            }
        }
        catch { }
        finally {
            roomsRefreshBusy = false;
        }
    }
    function clearRoomSession() {
        stopScene();
        clearTimeout(finishTimer);
        clearTimeout(pendingRefreshTimer);
        pendingRefreshTimer = null;
        pendingRefreshKey = null;
        pendingRefreshRequested = null;
        session = null;
        pendingRestore = null;
        state = null;
        lastRevision = -1;
        seenEvents.clear();
        targetId = null;
        weapon = 'cannon';
        touchSelection = null;
        multiTargets = [];
        presenceCursor = null;
        sceneScreenCursor = null;
        presenceAim = null;
        lastPresence = '';
        lastPresenceServerTime = 0;
        presenceAbort?.abort();
        presenceAbort = null;
        editFleet = null;
        lastTurnNotice = null;
        lastActionGate = false;
        finalReview.reset();
        sessionStorage.removeItem('abyss_session');
    }
    async function showDirectory() {
        let completedSession = null;
        if (state?.phase === 'finished') {
            if (finalReview.blocking) {
                setView('battle');
                return;
            }
            completedSession = session;
            clearRoomSession();
        }
        view = 'directory';
        renderDirectory();
        if (completedSession)
            try {
                await api('/api/rooms/' + encodeURIComponent(completedSession.room_id) + '/leave', 'POST', {}, completedSession.token, completedSession.base);
            }
            catch (error) {
                if (error.status !== 401 && error.status !== 404)
                    toast('Связь с комнатой потеряна. Сервер закроет неактивный сеанс автоматически.', false, 4500);
            }
        if (serverConnected)
            try {
                await loadRooms();
                if (view === 'directory')
                    renderDirectory();
            }
            catch (e) {
                toast(e.message, true);
            }
    }
    function hostPanel() {
        if (!localHost.running)
            return '';
        const names = { radmin: 'RADMIN VPN', vpn: 'VPN', wifi: 'WI-FI', lan: 'ЛОКАЛЬНАЯ СЕТЬ' };
        const entries = localHost.interfaces?.length ? localHost.interfaces : (localHost.addresses || []).map(address => ({ address, adapter: 'Сетевой адаптер', kind: 'lan', description: '' }));
        return '<div class="local-host-panel" data-testid="local-address-panel"><span class="host-status"><i class="host-status-dot"></i>ЛОКАЛЬНЫЙ ХОСТ РАБОТАЕТ</span><div class="host-addresses-inline">' + entries.map(a => '<div class="host-adapter-row ' + esc(a.kind) + '" data-adapter-kind="' + esc(a.kind) + '"><div><small title="' + esc(a.description || a.adapter) + '">' + esc(names[a.kind] || 'СЕТЬ') + ' / ' + esc(a.adapter) + '</small><code>' + esc(a.address) + '</code></div><button class="icon-button" data-copy-address="' + esc(a.address) + '" aria-label="Копировать ' + esc(a.address) + '">' + ico('copy') + '</button></div>').join('') + '</div><p>' + (entries.length ? 'Для Radmin передайте другу адрес строки RADMIN VPN. Для общей Wi-Fi или Ethernet - адрес локальной сети.' : 'Активный сетевой адрес не найден. Подключите Wi-Fi, Ethernet или VPN.') + '</p><div class="host-panel-actions">' + button('ОБНОВИТЬ', 'host-addresses', 'refresh') + button('ОСТАНОВИТЬ', 'stop-local-host', 'close') + '</div></div>';
    }
    async function refreshLocalHost(force = false) {
        if (hostRefreshBusy || !window.__TAURI__?.core?.invoke || !localHost.running && !force)
            return;
        hostRefreshBusy = true;
        try {
            const next = await __TAURI__.core.invoke('local_host_status'), changed = JSON.stringify(next) !== JSON.stringify(localHost);
            localHost = next;
            if (changed || force) {
                const panel = $('.local-host-panel');
                if (panel) {
                    panel.outerHTML = hostPanel();
                    bindHostPanel();
                }
            }
        }
        catch (error) {
            if (force)
                toast(String(error), true);
        }
        finally {
            hostRefreshBusy = false;
        }
    }
    function bindHostPanel() {
        $$('[data-copy-address]').forEach(button => button.onclick = async () => { try {
            await navigator.clipboard.writeText(button.dataset.copyAddress);
            toast('Адрес скопирован.');
        }
        catch {
            toast('Выделите адрес и скопируйте вручную.');
        } });
        $('#host-addresses')?.addEventListener('click', () => refreshLocalHost(true));
        $('#stop-local-host')?.addEventListener('click', () => {
            modal('ОСТАНОВИТЬ ХОСТ', '<p>Комнаты локального хоста закроются. Подключённые игроки потеряют соединение.</p><div class="modal-actions">' + button('ОСТАВИТЬ', 'keep-host') + button('ОСТАНОВИТЬ', 'confirm-stop-host', 'close', 'danger') + '</div>');
            $('#keep-host').onclick = closeModal;
            $('#confirm-stop-host').onclick = async () => { try {
                const wasLocal = session && normalizeBase(session.base) === normalizeBase(localHost.url);
                localHost = await __TAURI__.core.invoke('stop_local_host');
                if (wasLocal) {
                    session = null;
                    state = null;
                    sessionStorage.removeItem('abyss_session');
                    finalReview.reset();
                }
                if (networkMode === 'local')
                    serverConnected = false;
                closeModal();
                await showDirectory();
            }
            catch (e) {
                toast(String(e), true);
            } };
        });
    }
    async function startLocalHost() {
        if (!window.__TAURI__?.core?.invoke)
            throw Error('Создать хост можно в приложении Windows или Android. В браузере подключитесь к уже запущенному хосту.');
        const name = saveNickname($('#connect-nickname')?.value || nickname || 'Капитан');
        localHost = await __TAURI__.core.invoke('start_local_host');
        networkMode = 'local';
        localStorage.setItem('abyss_network_mode', 'local');
        await connectServer(localHost.url, name);
        return localHost;
    }
    function connectionDestinationHTML() {
        return networkMode === 'local' ? '<div class="local-connect"><button class="button full" type="button" id="create-local-host" ' + (!window.__TAURI__?.core?.invoke ? 'disabled' : '') + '>' + ico('plus') + 'СОЗДАТЬ ХОСТ</button><label>ИЛИ АДРЕС ХОСТА<input id="server-address" data-testid="server-address" value="' + esc(localStorage.getItem('abyss_lan_address') || '') + '" placeholder="192.168.1.10:8787" autocapitalize="off" spellcheck="false"></label><p class="input-note">Общая сеть Wi-Fi, Ethernet или Radmin VPN.' + (!window.__TAURI__?.core?.invoke ? '<br>Создание хоста доступно в приложении.' : '') + '</p></div>' : officialStatusHTML();
    }
    function bindLocalHostButton() {
        $('#create-local-host')?.addEventListener('click', async () => { const b = $('#create-local-host'); b.disabled = true; try {
            await startLocalHost();
        }
        catch (e) {
            toast(e.message || String(e), true, 5500);
        }
        finally {
            if (b.isConnected)
                b.disabled = false;
        } });
    }
    function switchNetworkMode(next) {
        networkMode = next;
        localStorage.setItem('abyss_network_mode', networkMode);
        $$('[data-network-mode]').forEach(b => { b.classList.toggle('active', b.dataset.networkMode === next); b.setAttribute('aria-pressed', String(b.dataset.networkMode === next)); });
        const destination = $('#connection-destination');
        if (destination)
            destination.innerHTML = connectionDestinationHTML();
        const submit = $('#connect-server');
        if (submit)
            submit.innerHTML = ico('link') + (networkMode === 'local' ? 'ПОДКЛЮЧИТЬСЯ К ХОСТУ' : 'ВОЙТИ НА СЕРВЕР');
        bindLocalHostButton();
        if (next === 'server')
            void probeOfficialServer(true);
    }
    function renderDirectory() {
        screenEntrance('directory');
        if (networkMode === 'server')
            setTimeout(() => probeOfficialServer(), 0);
        stopScene();
        gameAudio.setScene('menu');
        main.className = 'menu-screen';
        const nameField = '<label class="callsign-field">ПОЗЫВНОЙ<input id="connect-nickname" data-testid="connect-nickname" maxlength="24" autocomplete="nickname" value="' + esc(nickname) + '" placeholder="Капитан" required></label>';
        const local = networkMode === 'local';
        const modes = '<div class="connection-modes"><button type="button" data-network-mode="server" class="connection-mode ' + (!local ? 'active' : '') + '">' + ico('globe') + '<span>ИНТЕРНЕТ<small>Общий сервер в интернете</small></span></button><button type="button" data-network-mode="local" class="connection-mode ' + (local ? 'active' : '') + '">' + ico('server') + '<span>ПО СЕТИ LAN<small>Хост у одного из игроков</small></span></button></div>';
        const destination = connectionDestinationHTML();
        /* Destination changes in place, keeping the menu and nickname input mounted. */
        const connect = '<form id="connect-form" class="menu-form">' + nameField + '<details class="connection-options"' + (local ? ' open' : '') + '><summary>Способ подключения</summary>' + modes + '<div class="connection-destination" id="connection-destination">' + destination + '</div></details>' + '<button class="button primary large" type="submit" id="connect-server" data-testid="connect-server">' + ico('link') + (local ? 'ПОДКЛЮЧИТЬСЯ К ХОСТУ' : 'ВОЙТИ НА СЕРВЕР') + '</button><button class="button large" type="button" id="local-practice" data-testid="local-practice">' + ico('bot') + 'ТРЕНИРОВКА С БОТАМИ</button></form>';
        const roomList = '<div class="server-line"><span class="network-dot"></span><span>' + esc(networkMode === 'server' ? 'ОБЩИЙ СЕРВЕР' : base) + '</span><button class="button danger leave-server" id="change-server">ПОКИНУТЬ СЕРВЕР</button></div>' + (networkMode === 'server' ? officialStatusHTML() : '') + hostPanel() + '<div class="room-menu" data-testid="room-list">' + roomEntriesHTML() + '</div><div class="menu-actions">' + button('СОЗДАТЬ КОМНАТУ', 'new-operation', 'plus', 'primary large') + button('ОБНОВИТЬ', 'refresh-rooms', 'refresh') + '</div>';
        main.innerHTML = '<canvas id="menu-canvas" aria-hidden="true"></canvas><div class="menu-vignette"></div><section class="main-brand"><span class="edition">МОРСКОЙ БОЙ</span><h1>ABYSS<br><b>FLEET</b></h1><div class="brand-rule"></div></section><section class="menu-console"><div class="menu-title"><span class="small-rule"></span><h2>' + (serverConnected ? 'ИГРОВЫЕ КОМНАТЫ' : 'НАЧАТЬ ИГРУ') + '</h2></div>' + (serverConnected ? roomList : connect) + (state && state.phase !== 'finished' ? button('ВЕРНУТЬСЯ В БОЙ', 'return-game', 'arrowleft', 'large') : '') + '<div class="menu-utility">' + (serverConnected ? button('ПРОФИЛЬ', 'menu-profile', 'user') + button('РЕЙТИНГ', 'menu-rating', 'cup') : '') + button('ПРАВИЛА', 'menu-guide', 'info') + button('НАСТРОЙКИ', 'menu-settings', 'settings') + '</div>' + (window.__TAURI__ && !config.mobile ? '<button class="text-button quit-button" id="quit-game">ВЫЙТИ ИЗ ИГРЫ</button>' : '') + '</section>';
        drawMenuArt();
        bindHostPanel();
        $('#connect-nickname')?.addEventListener('change', e => saveNickname(e.target.value));
        $$('[data-network-mode]').forEach(b => b.onclick = () => { saveNickname($('#connect-nickname')?.value || nickname); if ($('#server-address'))
            localStorage.setItem('abyss_lan_address', $('#server-address').value); switchNetworkMode(b.dataset.networkMode); });
        $('#connect-form')?.addEventListener('submit', async (e) => { e.preventDefault(); const b = $('#connect-server'); b.disabled = true; const address = networkMode === 'server' ? officialURL() : $('#server-address').value; try {
            if (networkMode === 'local')
                localStorage.setItem('abyss_lan_address', address);
            await connectServer(address, $('#connect-nickname').value);
        }
        catch (error) {
            toast(error.message || String(error), true, 5500);
        }
        finally {
            if (b.isConnected)
                b.disabled = false;
        } });
        bindLocalHostButton();
        $('#local-practice')?.addEventListener('click', async () => { try {
            const name = saveNickname($('#connect-nickname').value || 'Капитан');
            networkMode = 'practice';
            await connectServer(localURL, name);
            await createRoom({ nickname: name, name: 'Тихий океан', mode: 'advanced', bots: 6 });
        }
        catch (e) {
            toast(e.message || String(e), true);
        } });
        $('#new-operation')?.addEventListener('click', showCreateRoom);
        $('#refresh-rooms')?.addEventListener('click', showDirectory);
        $('#change-server')?.addEventListener('click', () => { const change = () => { serverConnected = false; networkMode = localStorage.getItem('abyss_network_mode') === 'local' ? 'local' : 'server'; renderDirectory(); }; if (session)
            confirmLeave(change);
        else
            change(); });
        $('#return-game')?.addEventListener('click', () => setView(state.phase === 'lobby' ? 'lobby' : state.phase === 'finished' ? 'results' : 'battle'));
        bindRoomEntries();
        $('#menu-profile')?.addEventListener('click', showProfile);
        $('#menu-rating')?.addEventListener('click', showRating);
        $('#menu-guide')?.addEventListener('click', showGuide);
        $('#menu-settings')?.addEventListener('click', showSettings);
        $('#quit-game')?.addEventListener('click', quitGame);
    }
    function drawMenuArt() {
        cancelAnimationFrame(menuFrame);
        const canvas = $('#menu-canvas');
        if (!canvas)
            return;
        const ctx=canvas.getContext('2d'), renderer=Object.create(BattleScene.prototype);
        renderer.harbor=true;renderer.viewMode='3d';renderer.state={players:[]};
        let last=-Infinity;
        const ships=[
            {id:'picket', x:-60,y:-177,cells:[0,1],scale:.53},
            {id:'corvette', x:-23,y:-151,cells:[0,1,2],scale:.60},
            {id:'escort', x:12,y:-110,cells:[0,1,2],scale:.87},
            {id:'scout', x:-65,y:-55,cells:[0,1]},
            {id:'patrol', x:-111,y:12,cells:[0,1],scale:.68},
            {id:'flagship', x:-65,y:45,cells:[0,1,2,3]}
        ];
        function draw(now){
            if(!canvas.isConnected)return;
            menuFrame=requestAnimationFrame(draw);
            if(document.hidden||now-last<42)return;
            last=now;
            const w=canvas.clientWidth,h=canvas.clientHeight,dpr=Math.min(devicePixelRatio||1,2);
            if(!w||!h)return;
            if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){
                canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
            }
            renderer.reduced=false;
            const t=renderer.reduced?0:now/1000,scale=Math.min(w*.0031,h*.006);
            ctx.setTransform(dpr,0,0,dpr,0,0);
            renderer.drawBackdrop(ctx,w,h,t);
            ctx.save();ctx.translate(w*.72,h*.66);ctx.scale(scale,scale);
            const m=renderer.viewMatrix();ctx.transform(m.a,m.b,m.c,m.d,0,0);
            for(const ship of ships){
                const x=ship.x+Math.sin(t*.10+ship.y)*3;
                ctx.save();ctx.translate(x,ship.y);ctx.scale(ship.scale || 1,ship.scale || 1);
                const stern=32*ship.cells.length-5,y=16;
                ctx.lineCap='round';
                for(const side of [-1,1]){
                    for(let k=0;k<8;k++){
                        const u=(t*.19+k/8)%1;
                        ctx.lineWidth=.28+.64*(1-u);
                        ctx.strokeStyle='rgba(146,178,188,'+((1-u)*.27)+')';
                        const start=stern-3+u*30,edge=y+side*(4+u*8);
                        ctx.beginPath();ctx.moveTo(start,edge);
                        ctx.quadraticCurveTo(start+2,edge+side*(.4+Math.sin(k+t)*.36),start+4,edge+side*.9);ctx.stroke();
                    }
                }
                renderer.drawShip(ctx,{id:ship.id,x:0,y:0},ship,false,[],t);ctx.restore();
            }
            ctx.restore();
        }
        menuFrame = requestAnimationFrame(draw);
    }
    function showCreateRoom() {
        if (guardProfileNavigation(showCreateRoom))
            return;
        createMode = 'advanced';
        createFormat = 'free_for_all';
        modal('НОВАЯ ОПЕРАЦИЯ', '<form id="create-room-form" class="menu-form operation-config"><label>НАЗВАНИЕ ОПЕРАЦИИ<input id="room-name" data-testid="room-name" maxlength="40" value="Архипелаг" required></label><fieldset class="operation-choice"><legend>01 / ПРАВИЛА БОЯ</legend><div class="mode-options"><button type="button" class="mode-option active" data-mode="advanced" aria-pressed="true">' + ico('bomber') + '<strong>РАСШИРЕННЫЙ</strong><small>Очки, орудия, авиация и защита</small></button><button type="button" class="mode-option" data-mode="classic" aria-pressed="false">' + ico('cannon') + '<strong>КЛАССИЧЕСКИЙ</strong><small>Один выстрел. Попадание даёт комбо.</small></button></div></fieldset><fieldset class="operation-choice"><legend>02 / СОСТАВ СТОРОН</legend><div class="mode-options"><button type="button" class="mode-option active" data-format="free_for_all" aria-pressed="true">' + ico('target') + '<strong>ВСЕ ПРОТИВ ВСЕХ</strong><small>Каждый командир сам за себя</small></button><button type="button" class="mode-option" data-format="teams" aria-pressed="false">' + ico('team') + '<strong>КОМАНДА НА КОМАНДУ</strong><small>Две стороны. Общий запас очков.</small></button></div></fieldset><div class="operation-summary" id="operation-summary" role="status"></div><p class="input-note">Ботов можно добавлять и убирать в комнате.<br>Подключившиеся во время боя становятся наблюдателями.</p><button class="button primary full" id="create-room" data-testid="create-room" type="submit">' + ico('arrow') + 'СОЗДАТЬ ОПЕРАЦИЮ</button></form>', true, 'create');
        const refresh = () => { const teams = createFormat === 'teams'; $('#operation-summary').innerHTML = '<strong>' + (teams ? 'СОВМЕСТНОЕ ПЛАНИРОВАНИЕ' : 'ПОСЛЕДОВАТЕЛЬНЫЕ ХОДЫ') + '</strong><span>' + (teams ? 'Вы видите корабли, курсоры и прицелы союзников. Вся команда выбирает действия, затем атаки выполняются вместе.' : 'Все поля доступны сразу. Выберите любого соперника. Только попадание обычным выстрелом продолжает ход.') + '</span>'; };
        $$('[data-mode]').forEach(b => b.onclick = () => { createMode = b.dataset.mode; $$('[data-mode]').forEach(el => { el.classList.toggle('active', el === b); el.setAttribute('aria-pressed', String(el === b)); }); refresh(); });
        $$('[data-format]').forEach(b => b.onclick = () => { createFormat = b.dataset.format; $$('[data-format]').forEach(el => { el.classList.toggle('active', el === b); el.setAttribute('aria-pressed', String(el === b)); }); refresh(); });
        refresh();
        $('#create-room-form').onsubmit = async (e) => { e.preventDefault(); const button = $('#create-room'); button.disabled = true; try {
            await createRoom({ name: $('#room-name').value, nickname, mode: createMode, format: createFormat, bots: 0 });
            closeModal();
        }
        catch (error) {
            toast(error.message, true);
            if (button.isConnected)
                button.disabled = false;
        } };
    }
    async function createRoom(options = {}) { if (actionBusy)
        return; actionBusy = true; try {
        const joined = await api('/api/rooms', 'POST', { name: options.name || 'Архипелаг', nickname: options.nickname || nickname || 'Капитан', mode: options.mode || createMode, format: options.format || 'free_for_all', cursor_color: profile.cursorColor, bots: Number(options.bots ?? 0), ...rating.payload() });
        await acceptSession(joined, options.nickname || nickname);
        return joined;
    }
    finally {
        actionBusy = false;
    } }
    async function joinRoom(id, name) { const joined = await api('/api/rooms/' + encodeURIComponent(id) + '/join', 'POST', { nickname: name, cursor_color: profile.cursorColor, ...rating.payload() }); await acceptSession(joined, name); return joined; }
    async function acceptSession(joined, name) { stopScene(); clearTimeout(finishTimer); clearTimeout(pendingRefreshTimer); pendingRefreshTimer = null; pendingRefreshKey = null; pendingRefreshRequested = null; finalReview.reset(); lastTurnNotice = null; nickname = name; serverConnected = true; session = { ...joined, base, network_mode: networkMode }; sessionStorage.setItem('abyss_session', JSON.stringify(session)); state = null; lastRevision = -1; seenEvents.clear(); targetId = null; weapon = 'cannon'; touchSelection = null; multiTargets = []; presenceCursor = null; presenceAim = null; lastPresence = ''; lastPresenceServerTime = 0; presenceAbort?.abort(); presenceAbort = null; editFleet = null;routePlanner={points:[],running:false,paused:false,editing:false,index:0,awaiting:null}; await pollState(true); if (myPlayer()?.cursor_color !== profile.cursorColor)
        try {
            await roomCommand('appearance', { cursor_color: profile.cursorColor });
        }
        catch { } sound('turn'); }
    async function roomCommand(command, body = {}) { if (!session)
        throw Error('Вы не подключены к комнате.'); const asked = session, next = await api('/api/rooms/' + encodeURIComponent(asked.room_id) + '/' + command, 'POST', body, asked.token, asked.base); if (next?.players && asked === session)
        applyState(next); return next; }
    async function pollState(force = false) { if (!session || pollBusy)
        return; pollBusy = true; const asked = session, started = performance.now(); try {
        const next = await api('/api/rooms/' + encodeURIComponent(asked.room_id) + '/state', 'GET', null, true, asked.base);
        const rtt = performance.now() - started;
        if (asked === session) {
            applyState(next, force);
            void reportLatency(asked, rtt);
        }
    }
    catch (e) {
        if (asked !== session)
            return;
        $('#network-state').classList.add('offline');
        if (e.status === 401 || e.status === 404) {
            session = null;
            state = null;
            sessionStorage.removeItem('abyss_session');
            showDirectory();
            toast('Комната закрыта. Подключитесь снова.', true);
        }
        else if (Date.now() - lastErrorAt > 12000) {
            lastErrorAt = Date.now();
            toast('Связь прервана. Повторяем подключение.', true);
        }
    }
    finally {
        pollBusy = false;
        const refresh = pendingRefreshRequested;
        pendingRefreshRequested = null;
        if (refresh && refresh.session === session && state?.pending_action?.action_id === refresh.actionId)
            queueMicrotask(() => pollState(true));
    } }
    function schedulePendingRefresh() {
        const pending = state?.pending_action;
        if (!session || !pending || !Number.isFinite(pending.ends_at_ms)) {
            clearTimeout(pendingRefreshTimer);
            pendingRefreshTimer = null;
            pendingRefreshKey = null;
            pendingRefreshRequested = null;
            return;
        }
        const key = session.room_id + ':' + pending.action_id;
        if (key === pendingRefreshKey)
            return;
        clearTimeout(pendingRefreshTimer);
        pendingRefreshKey = key;
        const asked = session, actionId = pending.action_id;
        pendingRefreshTimer = setTimeout(() => { pendingRefreshTimer = null; if (asked !== session || state?.pending_action?.action_id !== actionId)
            return; if (pollBusy)
            pendingRefreshRequested = { session: asked, actionId };
        else
            void pollState(true); }, Math.max(0, Math.min(2147483647, pending.ends_at_ms - serverNowMs() + 20)));
    }
    function applyState(next, force = false) {
        if (!next?.players || state?.id === next.id && (next.revision < lastRevision || next.revision === lastRevision && Number.isFinite(next.server_time_ms) && next.server_time_ms < (state.server_time_ms || 0)))
            return;
        if (next.team_intents && state?.id === next.id && next.planning?.epoch === state.planning?.epoch && (next.server_time_ms || 0) < lastPresenceServerTime)
            next.team_intents = state.team_intents;
        const previous = state, first = !state, fresh = (next.events || []).filter(e => !seenEvents.has(String(e.id))), changed = next.revision !== lastRevision, ratingChanged = JSON.stringify(next.rating) !== JSON.stringify(previous?.rating) || JSON.stringify(next.players.map(p => p.rating)) !== JSON.stringify(previous?.players.map(p => p.rating));
        if (previous && (previous.current_player_id !== next.current_player_id || previous.planning?.epoch !== next.planning?.epoch)) {
            clearTimeout(teamConfirmTimer);
            touchSelection = null;
            multiTargets = [];
            presenceAim = null;
            scene?.setSelection(null);
            scene?.setMultiTargets?.([]);
        }
        state = next;
        lastRevision = next.revision;
        schedulePendingRefresh();
        rating.acceptState(state);
        const savedProfile = profile.record(state, session?.base || base, session?.network_mode || networkMode);
        if (savedProfile.error && savedProfile.error !== lastProfileError) {
            lastProfileError = savedProfile.error;
            toast(savedProfile.error, true, 7000);
        }
        else if (savedProfile.saved)
            lastProfileError = null;
        for (const e of next.events || [])
            seenEvents.add(String(e.id));
        if (!targetId || !playerById(targetId))
            targetId = state.players.find(p => p.id !== state.you && p.alive)?.id;
        if (touchSelection && !ownPlan() && (!isMyTurn() || animationLocked() || !playerById(touchSelection.playerId)?.alive || resolvedCannonCell(touchSelection.playerId, touchSelection.x, touchSelection.y, touchSelection.weapon))) {
            touchSelection = null;
            scene?.setSelection(null);
        }
        const justFinished = state.phase === 'finished' && (first || previous.phase !== 'finished');
        if (justFinished) {
            finalReview.prepare(state.id);
            closeModal();
            view = 'battle';
            mountBattle();
            scene.setState(state, previous, first ? [] : fresh);
            updateBattleHUD();
        }
        else if (first) {
            view = state.phase === 'lobby' ? 'lobby' : 'battle';
            render();
        }
        else if (previous.phase === 'lobby' && state.phase === 'battle') {
            editFleet = null;
            view = 'battle';
            render();
            sound('turn');
        }
        else if (view === 'battle') {
            mountBattle();
            scene.setState(state, previous, fresh);
            updateBattleHUD();
        }
        else if (changed && view === 'lobby') {
            const oldMe = previous?.players?.find(p => p.id === previous.you);
            const newMe = state.players.find(p => p.id === state.you);
            const onlyRoster = oldMe && newMe && JSON.stringify(oldMe.board?.ships) === JSON.stringify(newMe.board?.ships) && oldMe.ready === newMe.ready && oldMe.fleet_complete === newMe.fleet_complete;
            if (onlyRoster && $('#lobby-roster')) updateLobbyRoster();
            else if (!editFleet) renderLobby();
            else updateLobbyRoster();
        }
        if ((changed || ratingChanged) && $('#modal-root [data-modal-kind="battle-stats"]'))
            refreshBattleStats();
        if (!first) {
            for (const e of fresh) {
                if (e.weapon === 'radar' && e.kind === 'radar')
                    sound('radar');
            }
            if (previous.current_player_id !== state.you && isMyTurn())
                sound('turn');
        }
        updateConnectionIndicators();
        updateTimer();
        updateFinalReview();
    }
    function updateVisualAction(action = scene?.activeAction) {
        const label = $('#visual-action-label');
        if (!label)
            return;
        label.textContent = action ? (action.kind === 'mine' ? 'МИНА: ' : 'АТАКУЕТ: ') + action.actorName + ' -> ' + action.targetName : '';
        label.dataset.actor = action?.actorId || '';
    }
    function updateFinalReview() {
        if (!state || state.phase !== 'finished' || finalReview.roomId !== state.id)
            return;
        const visible = view === 'battle' && !!scene && document.visibilityState === 'visible' && !document.querySelector('.modal-backdrop');
        const result = finalReview.update({ now: performance.now(), visible, effectsPending: !scene || scene.blockingDuration > 0 || !!state.pending_action });
        if (result.started) {
            if (scene.beginReveal() === false) {
                finalReview.stage = 'waiting';
                finalReview.elapsed = 0;
                finalReview.last = null;
                return;
            }
            scene.fit();
            updateBattleHUD();
        }
        const overlay = $('#final-review-overlay');
        if (overlay) {
            overlay.classList.toggle('visible', result.stage === 'revealing');
            const count = $('#review-count');
            if (count)
                count.textContent = result.seconds;
        }
        if (result.completed) {
            gameAudio.setScene('results', state.format);
            sound('win');
            showBattleStats(true);
        }
    }
    function render() { screenEntrance(!state || view === 'directory' ? 'directory' : state.phase === 'lobby' ? 'lobby' : 'battle'); cancelAnimationFrame(menuFrame); if (!state || view === 'directory')
        renderDirectory();
    else if (state.phase === 'lobby')
        renderLobby();
    else {
        mountBattle();
        scene.setState(state);
        updateBattleHUD();
    } }
    function editorHull(horizontal, length) { const beam = length === 4 ? 25 : length === 3 ? 20 : length === 2 ? 16 : 18; return '<svg viewBox="0 0 ' + (horizontal ? '100 30' : '30 100') + '" preserveAspectRatio="none"><g' + (horizontal ? ' transform="matrix(0 1 -1 0 100 0)"' : '') + '><path d="M15 4 Q' + (15 + beam / 2) + ' 17 ' + (15 + beam / 2) + ' 30 L' + (15 + beam / 2 - 1) + ' 95 Q15 99 ' + (15 - beam / 2 + 1) + ' 95 L' + (15 - beam / 2) + ' 30 Q' + (15 - beam / 2) + ' 17 15 4Z" fill="#749393" stroke="#bdcfc2" stroke-width="1"/><path d="M15 12V90" stroke="#b8c2ad" stroke-width="1"/><rect x="10" y="42" width="10" height="23" fill="#b9c9b9"/><rect x="11" y="44" width="8" height="4" fill="#25434f"/><circle cx="15" cy="26" r="4" fill="#c2cdb8"/><path d="M15 26V15" stroke="#d5d9c2" stroke-width="2"/>' + (length >= 3 ? '<circle cx="15" cy="83" r="4" fill="#b9c9b9"/><path d="M15 83V74" stroke="#d5d9c2" stroke-width="2"/>' : '') + '</g></svg>'; }
    function deploymentBoard() { return '<div class="deployment-frame"><div class="axis-top">' + Array.from('ABCDEFGHIJ', v => '<span>' + v + '</span>').join('') + '</div><div class="axis-left">' + Array.from({ length: 10 }, (_, i) => '<span>' + (i + 1) + '</span>').join('') + '</div><div class="board-grid" data-testid="deployment-board">' + Array.from({ length: 100 }, (_, i) => '<button class="grid-cell" data-cell="' + i + '" aria-label="' + coord(i % 10, Math.floor(i / 10)) + '" ' + (!editFleet ? 'tabindex="-1"' : '') + '></button>').join('') + '<canvas id="deployment-ships" width="960" height="960" aria-hidden="true"></canvas></div></div>'; }
    const FLEET_LENGTHS = [4, 3, 3, 2, 2, 2, 1, 1, 1, 1];
    const fleetComplete = () => deployment ? deployment.isComplete() : !!myPlayer()?.fleet_complete;
    function fleetPaletteHTML() { return FLEET_LENGTHS.map((length, index) => '<button class="fleet-piece" data-ship-index="' + index + '" aria-label="' + (['', 'Катер', 'Эсминец', 'Крейсер', 'Линкор'][length]) + ' ' + (index + 1) + '"><span>' + String(index + 1).padStart(2, '0') + '</span><canvas data-ship-model width="280" height="70" aria-hidden="true"></canvas><small>' + (['', 'КАТЕР', 'ЭСМИНЕЦ', 'КРЕЙСЕР', 'ЛИНКОР'][length]) + '</small></button>').join(''); }
    function drawDeployment() {
        const canvas = $('#deployment-ships'), board = $('[data-testid="deployment-board"]'), me = myPlayer();
        if (!canvas || !board || !me)
            return;
        deployment = new FleetDeployment({ board, canvas, paletteRoot: $('#fleet-palette'), ships: editFleet?.ships || me.board.ships.map(s => s.cells), slots: editFleet?.slots, enabled: !me.ready, selectedIndex: selectedShip, statusElement: $('#placement-status'),
            onBegin: beginFleetEdit, onSelect: index => { selectedShip = index; updateDeploymentActions(); },
            onChange: (ships, meta) => { if (!editFleet)
                beginFleetEdit(); editFleet.ships = ships; editFleet.slots = meta?.slots; updateDeploymentActions(); sound('deploy', { strength: .35 }); },
            onStatus: status => { deploymentBusy = !!status.busy; updateDeploymentActions(); }
        });
        window.drawFleetPalette?.($('#fleet-palette'), deployment.getSlots());
    }
    function beginFleetEdit() { if (editFleet || myPlayer()?.ready)
        return; editFleet = { ships: deployment?.getShips() || myPlayer().board.ships.map(s => [...s.cells]), mines: [], aa: [] }; updateDeploymentActions(); }
    function deploymentActions() { return button('СЛУЧАЙНО', 'shuffle-fleet', 'refresh') + button('ОЧИСТИТЬ', 'clear-fleet', 'close') + button('ПОВОРОТ / R', 'rotate-ship', 'rotate') + button('СОХРАНИТЬ', 'save-fleet', 'save', 'primary') + button('ОТМЕНА', 'cancel-edit'); }
    function updateDeploymentActions() {
        const ready = !!myPlayer()?.ready, complete = fleetComplete();
        $('#rotate-ship') && ($('#rotate-ship').disabled = ready || deploymentBusy);
        $('#save-fleet') && ($('#save-fleet').disabled = !editFleet || deploymentBusy || ready);
        $('#cancel-edit') && ($('#cancel-edit').disabled = !editFleet || deploymentBusy);
        $('#shuffle-fleet') && ($('#shuffle-fleet').disabled = ready || deploymentBusy);
        $('#clear-fleet') && ($('#clear-fleet').disabled = ready || deploymentBusy || !(deployment?.getShips().length || 0));
        $$('[data-ship-index]').forEach(b => { b.classList.toggle('selected', Number(b.dataset.shipIndex) === selectedShip); b.disabled = ready || deploymentBusy; });
        const readyButton = $('#ready-button');
        if (readyButton) {
            readyButton.disabled = deploymentBusy || (!ready && !complete);
            readyButton.title = !complete ? 'Разместите все 10 кораблей: 20 палуб.' : '';
        }
        const count = $('#fleet-placement-count');
        if (count) {
            const ships = deployment?.getShips() || editFleet?.ships || myPlayer()?.board.ships.map(s => s.cells) || [];
            count.textContent = ships.length + '/10';
            count.classList.toggle('complete', complete);
        }
        $('#start-battle') && ($('#start-battle').disabled = !!editFleet || deploymentBusy || state.players.length < 2 || state.players.some(p => !p.ready || !p.fleet_complete) || teamGame() && (!state.players.some(p => p.team_id === 1) || !state.players.some(p => p.team_id === 2)));
    }
    async function saveFleet() {
        if (!editFleet || deploymentBusy)
            return;
        const layout = { ships: deployment.getShips(), mines: [], aa: [] };
        await roomCommand('fleet', layout);
        editFleet = null;
        renderLobby();
        sound('deploy', { strength: .25 });
    }
    function renderLobby() {
        stopScene();
        gameAudio.setScene('preparation', state.format);
        main.className = 'lobby-screen';
        const me = myPlayer(), host = state.host_id === state.you;
        if (!me) {
            main.innerHTML = '<p>Подключение к операции...</p>';
            return;
        }
        main.innerHTML = '<header class="game-screen-header">' + button('НАЗАД', 'leave-room', 'arrowleft') + '<div><span>ПОДГОТОВКА ФЛОТА</span><h1>' + esc(state.name) + '</h1></div><div class="lobby-header-tools"><span class="mode-label">' + (state.mode === 'advanced' ? 'АРСЕНАЛ' : 'КЛАССИКА') + ' / ' + (teamGame() ? 'КОМАНДНЫЙ' : 'ВСЕ ПРОТИВ ВСЕХ') + '</span><button class="icon-button" id="lobby-profile" aria-label="Личное дело">' + ico('user') + '</button></div></header><div class="deployment-layout"><section class="deployment-area"><div class="deployment-title"><span>' + esc(me.name) + '</span><small>ВАША АКВАТОРИЯ</small></div>' + deploymentBoard() + '<div id="placement-status" role="status" aria-live="polite"></div><div class="deployment-actions">' + deploymentActions() + '</div></section><section class="fleet-selection"><h3>СОСТАВ ФЛОТА <span id="fleet-placement-count"></span></h3><div id="fleet-palette">' + fleetPaletteHTML() + '</div><p class="editor-hint">Новый корабль перетащите из списка.<br>Размещённый выбирайте в списке, перемещайте на поле.<br>R - плавный поворот.<br>Между кораблями нужна одна клетка.</p></section><section class="crew-area"><h2>' + (teamGame() ? 'КОМАНДЫ' : 'КОМАНДИРЫ') + ' <span id="ready-count"></span></h2><div id="lobby-roster"></div>' + (host ? '<div class="add-bots">' + button('УБРАТЬ БОТА', 'remove-bot', 'minus') + button('ДОБАВИТЬ БОТА', 'add-bots', 'plus') + '</div>' : '') + '<div class="crew-actions"><button class="button primary full" id="ready-button" data-testid="ready-button">ГОТОВ</button>' + (host ? '<button class="button full" id="start-battle" data-testid="start-battle">НАЧАТЬ БОЙ</button>' : '<p class="input-note">Бой начнёт создатель комнаты.</p>') + '</div><p class="lobby-rule">' + (teamGame() ? 'Союзники видят ваши корабли и прицел. Каждый выбирает действие, затем команда атакует вместе. Очки общие.' : state.mode === 'advanced' ? 'Старт: 0 очков. Попадание +1, корабль +2, флот +3. На авиацию, разведку и защиту нужно накопить.' : 'Попадание сохраняет ход. Промах передаёт ход следующему командиру.') + '</p><div id="lobby-rating-status" class="rating-match-status"></div>' + hostPanel() + '</section></div>';
        drawDeployment();
        updateLobbyRoster();
        bindHostPanel();
        updateDeploymentActions();
        $('#lobby-profile').onclick = () => showProfile();
        $('#leave-room').onclick = confirmLeave;
        $('#shuffle-fleet').onclick = async () => { const old = editFleet; editFleet = null; try {
            await roomCommand('shuffle');
            sound();
        }
        catch (e) {
            editFleet = old;
            toast(e.message, true);
        } };
        $('#clear-fleet').onclick = () => { beginFleetEdit(); deployment?.clear(); updateDeploymentActions(); };
        $('#cancel-edit').onclick = () => { editFleet = null; renderLobby(); };
        $('#rotate-ship').onclick = () => { beginFleetEdit(); deployment?.rotate(); };
        $('#save-fleet').onclick = () => saveFleet().catch(e => toast(e.message, true));
        $('#ready-button').onclick = async () => { try {
            if (!myPlayer().ready && !fleetComplete()) {
                toast('Разместите все 10 кораблей: 20 палуб.', true);
                return;
            }
            if (editFleet)
                await saveFleet();
            await roomCommand('ready', { ready: !myPlayer().ready });
        }
        catch (e) {
            toast(e.message, true);
        } };
        $('#start-battle')?.addEventListener('click', () => roomCommand('start').catch(e => toast(e.message, true)));
        $('#add-bots')?.addEventListener('click', () => changeBot('bots'));
        $('#remove-bot')?.addEventListener('click', () => changeBot('bots/remove'));
    }
    async function changeBot(command) { const buttons = $$('.add-bots button'); buttons.forEach(b => b.disabled = true); try {
        await roomCommand(command, {});
    }
    catch (error) {
        toast(error.message, true);
    }
    finally {
        updateLobbyRoster();
    } }
    function updateLobbyRoster() {
        const roster = $('#lobby-roster');
        if (!roster)
            return;
        const count = state.players.filter(p => p.ready).length, host = state.host_id === state.you;
        $('#ready-count').textContent = count + '/' + state.players.length;
        const member = (p, i) => '<div class="crew-member" data-player-id="' + esc(p.id) + '"><span class="crew-number">' + String(i + 1).padStart(2, '0') + '</span><strong>' + esc(p.name) + (p.rating ? '<small title="Рейтинг">' + p.rating.value + '</small>' : '') + (p.id === state.you ? ' <small>ВЫ</small>' : '') + '</strong>' + playerPing(p) + (teamGame() && (host || p.id === state.you) ? '<select class="team-select" data-assign-team="' + esc(p.id) + '" aria-label="Команда ' + esc(p.name) + '"><option value="1" ' + (p.team_id === 1 ? 'selected' : '') + '>I</option><option value="2" ' + (p.team_id === 2 ? 'selected' : '') + '>II</option></select>' : '') + '<span class="ready-mark ' + (p.ready ? 'yes' : '') + '" title="' + (p.ready ? 'Готов' : p.fleet_complete ? 'Ожидает готовности' : 'Флот не заполнен') + '">' + ico(p.ready ? 'check' : 'clock') + '</span></div>';
        const html = teamGame() ? [1, 2].map(id => '<section class="lobby-team team-' + id + '"><h3>' + esc(teamName(id)) + '<span>' + state.players.filter(p => p.team_id === id).length + ' ' + ico('fleet') + '</span></h3>' + state.players.map((p, i) => p.team_id === id ? member(p, i) : '').join('') + '</section>').join('') : state.players.map(member).join('');
        if (roster.innerHTML !== html) {
            roster.innerHTML = html;
            $$('[data-assign-team]', roster).forEach(select => select.onchange = () => roomCommand('team', { player_id: select.dataset.assignTeam, team_id: Number(select.value) }).catch(e => { toast(e.message, true); updateLobbyRoster(); }));
        }
        const ratingStatus = $('#lobby-rating-status');
        if (ratingStatus) {
            ratingStatus.textContent = state.rating?.rated ? 'РЕЙТИНГОВЫЙ МАТЧ / ' + (state.rating.initial_rating || 1000) + ' - стартовый рейтинг' : state.rating?.reason || 'Рейтинг этого матча будет определён при старте.';
            ratingStatus.classList.toggle('rated', !!state.rating?.rated);
        }
        deployment?.setEnabled(!myPlayer()?.ready);
        const ready = $('#ready-button');
        ready.textContent = myPlayer()?.ready ? 'ГОТОВ - ОТМЕНИТЬ' : 'ПОДТВЕРДИТЬ ГОТОВНОСТЬ';
        $('#remove-bot') && ($('#remove-bot').disabled = !state.players.some(p => p.bot));
        $('#add-bots') && ($('#add-bots').disabled = false);
        updateDeploymentActions();
    }
    function mountBattle() {
        if (scene && $('#battle-canvas'))
            return;
        stopScene();
        gameAudio.setScene('battle', state.format);
        $('#toast-region').innerHTML = '';
        cancelAnimationFrame(menuFrame);
        document.body.classList.add('in-battle');
        main.className = teamGame() ? 'battle-screen team-battle' : 'battle-screen';
        main.innerHTML = '<header class="battle-hud"><button class="icon-button" id="battle-menu" aria-label="Меню">' + ico('settings') + '</button><div class="turn-heading"><span id="turn-status"></span><strong id="turn-name"></strong><small id="visual-action-label" class="visual-action-label" aria-live="polite"></small></div><div class="turn-clock"><span id="turn-time">45</span><small>СЕК</small></div><div class="battle-counters"><span>РАУНД <b id="round-value"></b></span><span>ФЛОТЫ <b id="alive-value"></b></span></div><div class="combat-points" id="combat-points"><span>БОЕВЫЕ ОЧКИ</span><strong id="points-value">0</strong><small id="points-gain"></small></div><button class="icon-button" id="battle-profile" aria-label="Личное дело">' + ico('user') + '</button><button class="icon-button" id="battle-stats" aria-label="Статистика">' + ico('chart') + '</button><button class="icon-button" id="battle-sound" aria-label="Звук"></button></header><section class="battle-stage"><canvas id="battle-canvas" aria-label="Поля всех игроков. Для атаки нажмите клетку противника." tabindex="0"></canvas><div id="final-review-overlay" class="final-review-overlay" role="status"><strong>ВСЕ ФЛОТЫ РАСКРЫТЫ</strong><span>Обзор расположения кораблей <b id="review-count">10</b> сек</span></div><div class="camera-controls"><select id="camera-field" aria-label="Приблизить поле"></select><button id="camera-zoom-in" class="icon-button" aria-label="Приблизить">+</button><button id="camera-zoom-out" class="icon-button" aria-label="Отдалить">-</button><button id="camera-perspective" aria-pressed="false" class="icon-button" aria-label="Переключить вид 2D или 3D" title="2D / 3D. В 3D тяните мышью для обзора, нажмите на клетку для прицела">' + '<span id="view-mode-label">2D</span></button><button id="camera-planner" class="icon-button" aria-label="Планировщик маршрута" title="Планировщик маршрута"><span>МАРШРУТ</span></button><button id="camera-fit" class="icon-button" aria-label="Все поля">' + ico('grid') + '</button></div><aside id="route-planner" class="route-planner" hidden><header><strong>МАРШРУТ СТРЕЛЬБЫ</strong><button id="route-close" class="icon-button" title="Закрыть">×</button></header><p id="route-status">Нажмите «Добавить точки», затем отмечайте клетки на полях.</p><div id="route-points" class="route-points"></div><div class="route-buttons"><button class="button" id="route-edit">ДОБАВИТЬ ТОЧКИ</button><button class="button primary" id="route-run">ЗАПУСК</button><button class="button" id="route-clear">ОЧИСТИТЬ</button></div></aside><div class="camera-help">КОЛЕСО - МАСШТАБ <span>/</span> ПРОБЕЛ + МЫШЬ - СДВИГ <span>/</span> 3D · ПОТЯНИТЕ МЫШЬ ДЛЯ ОБЗОРА</div><div class="aim-readout"><span id="aim-target">ВЫБЕРИТЕ ЦЕЛЬ НА ПОЛЕ</span><strong id="aim-coordinate"></strong><span id="preview-description"></span></div></section><footer class="battle-bottom"><div class="weapon-brief"><strong id="weapon-title"></strong><span id="weapon-description"></span><small id="combo-hint"></small></div><div class="arsenal-controls"><div class="weapon-groups" role="tablist" aria-label="Вооружение">' + Object.entries(WEAPON_GROUPS).map(([key, g]) => '<button class="text-button" data-weapon-group="' + key + '" role="tab">' + g.name + '</button>').join('') + '</div><div class="weapon-rack" id="weapon-rack">' + Object.entries(WEAPONS).map(([key, w]) => '<button class="weapon" data-weapon="' + key + '" data-testid="weapon-' + key + '"><kbd>' + w.key + '</kbd><span class="weapon-stock"></span>' + ico(key) + '<strong>' + w.name + '</strong><span class="weapon-price"></span></button>').join('') + '</div></div><div class="multishot-controls" id="multishot-controls" hidden><span>СНАРЯДЫ</span><div>' + button('-', 'multishot-minus') + '<strong id="multishot-count">2</strong>' + button('+', 'multishot-plus') + '</div><small id="multishot-cost"></small></div><div class="battle-actions"><button class="button" id="pass-turn" data-testid="pass-turn">' + ico('pass') + 'ПРОПУСТИТЬ</button><button class="button primary" id="touch-confirm" data-testid="touch-confirm" disabled>ОГОНЬ</button><button class="text-button" id="touch-clear">СБРОСИТЬ</button><button class="button cancel-plan-button" id="cancel-team-plan" hidden>ОТМЕНИТЬ ПЛАН</button></div></footer>';
        scene = new BattleScene($('#battle-canvas'), { onAim: aim => { presenceAim = aim; if (aim) {
                targetId = aim.playerId;
                updateAim(aim);
            }
            else
                updateAim(touchSelection); }, onCursor: cursor => { presenceCursor = cursor; }, onTap: (hit, touch) => { if (routePlanner.editing) { addRoutePoint(hit); return; } if (touch) {
                touchMode = true;
                document.documentElement.classList.add('touch-input');
                selectTouchCell(hit);
            }
            else
                attackAt(hit.playerId, hit.x, hit.y); }, onInvalidTap: hit => { updateAim(hit); toast(hit.reason || 'Эта клетка недоступна.', false, 1800); }, onLaunch: (key, options = {}) => sound(['cannon', 'improved', 'multishot'].includes(key) ? 'cannon' : key === 'torpedo' ? 'torpedo' : 'air', options), onBurst: (key, options = {}) => sound('cannon', { ...options, weapon: key, roomId: state?.id || session?.room_id, strength: .075 }), onRelease: (key, options = {}) => sound('bomb_release', options), onImpact: sceneImpact, onActionChange: updateVisualAction, onMineTrigger: options => sound(options.phase === 'reveal' ? 'deploy' : 'mine', { ...options, roomId: state?.id || session?.room_id, strength: options.phase === 'reveal' ? .25 : .45 }), onPerimeterClear: options => { if (options.first)
                sound('miss', { ...options, strength: .16 }); } });
        scene.setWeapon(weapon);
        scene.setState(state);
        scene.setFocus(state.you);
        scene.setViewMode('3d');
        $('#view-mode-label').textContent='3D';$('#camera-perspective').setAttribute('aria-pressed','true');
        const fields=$('#camera-field');
        fields.add(new Option('Все поля',''));
        for(const p of state.players)fields.add(new Option((p.id===state.you?'Вы · ':p.allied?'Союзник · ':'Соперник · ')+p.name,p.id));
        fields.value=scene.focusId || '';
        fields.onchange=()=>{if(fields.value)scene.focusBoard(fields.value);else scene.fit();};
        if (state.phase === 'finished' && ['revealing', 'complete'].includes(finalReview.stage))
            scene.beginReveal();
        $('#battle-menu').onclick = showPause;
        $('#battle-profile').onclick = () => showProfile();
        $('#battle-stats').onclick = showBattleStats;
        $('#battle-sound').onclick = toggleSound;
        $('#camera-zoom-in').onclick = () => scene.zoom(1.35);
        $('#camera-zoom-out').onclick = () => scene.zoom(1 / 1.35);
        $('#camera-fit').onclick = () => {fields.value='';scene.fit();};
        const field=$('#battle-canvas');
        field.addEventListener('pointermove',e=>{sceneScreenCursor={x:e.clientX,y:e.clientY};},{passive:true});
        field.addEventListener('pointerleave',()=>{sceneScreenCursor=null;presenceCursor=null;});

        $('#camera-planner').onclick = () => { const panel=$('#route-planner');panel.hidden=!panel.hidden;routePlanner.editing=false;syncRoutePlannerView(); };
        $('#route-close').onclick = () => {routePlanner.editing=false;$('#route-planner').hidden=true;};
        $('#route-edit').onclick = () => {routePlanner.editing=!routePlanner.editing;routePlanner.running=false;syncRoutePlannerView();};
        $('#route-run').onclick = () => {routePlanner.running=true;routePlanner.paused=false;routePlanner.editing=false;syncRoutePlannerView();};
        $('#route-clear').onclick = () => {routePlanner={points:[],running:false,paused:false,editing:false,index:0,awaiting:null};syncRoutePlannerView();};
        $('#camera-perspective').onclick = () => { const mode=scene?.viewMode==='3d'?'2d':'3d';scene?.setViewMode(mode);fields.value=mode==='3d'?scene.focusId:'';$('#view-mode-label').textContent=mode.toUpperCase();$('#camera-perspective').setAttribute('aria-pressed',String(mode==='3d'));};
        $('#pass-turn').onclick = () => sendAction({ weapon: 'pass', target_id: state.you, x: 0, y: 0 }).catch(e => toast(e.message, true));
        $('#touch-confirm').onclick = confirmTouchAction;
        $('#touch-clear').onclick = clearAttackSelection;
        $$('[data-weapon]').forEach(b => b.onclick = () => selectWeapon(b.dataset.weapon));
        $$('[data-weapon-group]').forEach(b => b.onclick = () => setWeaponGroup(b.dataset.weaponGroup));
        $('#multishot-minus').onclick = () => changeMultiCount(-1);
        $('#multishot-plus').onclick = () => changeMultiCount(1);
        $('#cancel-team-plan').onclick = () => roomCommand('plan/cancel', { planning_epoch: state.planning?.epoch }).catch(e => toast(e.message, true));
        scene.setMultiTargets?.(multiTargets);
    }
    function unavailable(key, forSelection = false) {
        const me = myPlayer(), cost = key === 'multishot' && forSelection ? multishotCost(2) : weaponCost(key);
        if (isSpectator())
            return 'Режим наблюдения';
        if (key === 'cannon')
            return '';
        if (state.mode === 'classic')
            return 'Классический режим';
        if (!(me?.inventory?.[key] > 0))
            return 'Все заряды использованы';
        if (key === 'nuke' && state.round < 4)
            return 'Доступно с раунда 4';
        if (key === 'jammer' && me?.jammer_active)
            return 'Постановщик помех уже активен';
        if (pointsAvailable() < cost)
            return 'Нужно ' + cost + ' очков. Не хватает ' + (cost - pointsAvailable());
        return '';
    }
    function setWeaponGroup(group) {
        if (!WEAPON_GROUPS[group])
            return;
        weaponGroup = group;
        $$('[data-weapon-group]').forEach(b => { b.classList.toggle('active', b.dataset.weaponGroup === group); b.setAttribute('aria-selected', String(b.dataset.weaponGroup === group)); });
        $$('[data-weapon]').forEach(b => { b.hidden = !WEAPON_GROUPS[group].weapons.includes(b.dataset.weapon) || (state?.mode === 'classic' && b.dataset.weapon !== 'cannon'); b.style.order = WEAPON_GROUPS[group].weapons.indexOf(b.dataset.weapon); });
    }
    function updateBattleHUD() {
        if (!scene)
            return;
        if (weapon === 'multishot' && clampMultiCount())
            updateAim(scene.hover || touchSelection);
        const me = myPlayer(), spectating = isSpectator(), turn = isMyTurn(), locked = animationLocked(), teams = teamGame(), plan = ownPlan();
        lastActionGate = locked;
        $('#turn-status').textContent = state.phase === 'finished' ? (finalReview.stage === 'waiting' ? 'ЗАВЕРШЕНИЕ АТАКИ' : 'БОЙ ЗАВЕРШЁН') : locked ? 'АТАКА ВЫПОЛНЯЕТСЯ' : teams ? (turn ? (plan ? 'ПЛАН ПРИНЯТ / ОЖИДАЕМ СОЮЗНИКОВ' : 'ВЫБЕРИТЕ ДЕЙСТВИЕ КОМАНДЫ') : 'ПЛАНИРОВАНИЕ КОМАНДЫ') : spectating ? 'НАБЛЮДЕНИЕ / ХОД ИГРОКА' : turn ? 'ВАШ ХОД' : 'ХОД ИГРОКА';
        const current = playerById(state.phase === 'finished' ? state.winner_id : state.current_player_id), currentTeam = state.teams?.find(t => t.id === (state.phase === 'finished' ? state.winner_team_id : state.current_team_id));
        $('#turn-name').innerHTML = teams ? esc(currentTeam?.name || teamName(state.current_team_id)) + (state.phase === 'battle' ? '<small class="team-plan-count">' + (currentTeam?.ready_count || 0) + ' / ' + (currentTeam?.required_count || 0) + ' ГОТОВЫ</small>' : '') : (state.phase === 'battle' ? 'ХОД: ' : '') + esc(current?.name || '-') + (current ? playerPing(current) : '');
        $('.turn-heading').classList.toggle('your-turn', turn);
        const turnKey = state.id + ':' + (teams ? state.current_team_id : state.current_player_id);
        if (turnKey !== lastTurnNotice) {
            lastTurnNotice = turnKey;
            const banner = $('.turn-heading');
            banner.classList.remove('turn-change');
            requestAnimationFrame(() => banner.isConnected && banner.classList.add('turn-change'));
        }
        updateVisualAction();
        $('#round-value').textContent = String(state.round).padStart(2, '0');
        $('#alive-value').textContent = state.players.filter(p => p.alive).length + '/' + state.players.length;
        $('#points-value').textContent = me ? (teams ? Math.max(0, (myTeam()?.combat_points ?? 0) - (myTeam()?.reserved_points ?? 0)) : pointsAvailable()) : '-';
        $('#combat-points>span').textContent = teams ? 'ОЧКИ КОМАНДЫ' : 'БОЕВЫЕ ОЧКИ';
        $('#combat-points').classList.toggle('spectating', spectating);
        $('#points-gain').textContent = teams ? (myTeam()?.reserved_points ? 'В ПЛАНАХ: ' + myTeam().reserved_points + ' / СВОБОДНО: ' + Math.max(0, myTeam().combat_points - myTeam().reserved_points) : 'ОБЩИЙ ЗАПАС / +1, +2, +3') : state.mode === 'advanced' ? '+1 ПОПАДАНИЕ / +2 КОРАБЛЬ' : '';
        for (const b of $$('[data-weapon]')) {
            const key = b.dataset.weapon, w = WEAPONS[key], cost = weaponCost(key), reason = unavailable(key, true);
            b.disabled = !!reason;
            b.classList.toggle('active', key === weapon);
            b.title = w.title + ' / ' + w.detail + (reason ? ' / ' + reason : '');
            $('.weapon-stock', b).textContent = key === 'cannon' ? '∞' : (key === 'nuke' && state.round < 4 ? 'Р4 / ' : '') + '×' + (me?.inventory?.[key] ?? 0);
            $('.weapon-price', b).textContent = key === 'cannon' ? 'БЕСПЛАТНО' : key === 'multishot' ? 'ОТ ' + multishotCost(2) + ' ОЧК.' : cost + ' ОЧК.';
        }
        $('.weapon-groups').hidden = state.mode === 'classic';
        setWeaponGroup(state.mode === 'classic' ? 'gunnery' : weaponGroup);
        $('#weapon-title').textContent = spectating ? 'НАБЛЮДЕНИЕ' : WEAPONS[weapon].title;
        $('#weapon-description').textContent = spectating ? (state.phase === 'finished' ? 'Все флоты раскрыты после завершения боя' : 'Скрытые корабли соперников остаются скрытыми') : teams && weapon === 'cannon' ? '1 клетка · одно действие в плане команды' : WEAPONS[weapon].detail;
        $('#combo-hint').textContent = locked ? 'ДОЖДИТЕСЬ ЗАВЕРШЕНИЯ АТАКИ' : spectating ? 'Можно двигать и приближать карту' : turn ? (teams ? (plan ? 'ПЛАН МОЖНО ИЗМЕНИТЬ ДО АТАКИ' : 'ПОДТВЕРДИТЕ ДЕЙСТВИЕ ДЛЯ ОБЩЕГО ЗАЛПА') : weapon === 'cannon' ? 'ПОПАДАНИЕ - ЕЩЁ ОДИН ВЫСТРЕЛ' : 'СПЕЦОРУЖИЕ ЗАВЕРШАЕТ ХОД') : 'ОЖИДАНИЕ СВОЕГО ХОДА';
        $('#pass-turn').disabled = !canTakeAction();
        $('#pass-turn').innerHTML = ico('pass') + (teams ? 'ПЛАН: ПРОПУСК' : 'ПРОПУСТИТЬ');
        $('#cancel-team-plan').hidden = !teams || !plan || locked;
        $('#battle-sound').innerHTML = ico(muted ? 'muted' : 'sound');
        $('#battle-sound').title = muted ? 'Включить звук' : 'Выключить звук';
        document.documentElement.classList.toggle('touch-input', touchMode);
        main.classList.toggle('team-battle', teams);
        updateMultiControls();
        updateTouch();
        updateTimer();
        if (!scene.hover && !touchSelection) updateAim(null);
        syncRoutePlannerView();
    }
    function updateTimer() { const el = $('#turn-time'); if (!el)
        return; const locked = animationLocked(), left = state?.turn_deadline_ms ? Math.max(0, Math.ceil((state.turn_deadline_ms - serverNowMs()) / 1000)) : 0; el.textContent = state.phase === 'battle' && !locked ? String(left).padStart(2, '0') : '-'; el.classList.toggle('warning', left <= 10 && state.phase === 'battle' && !locked); if (locked !== lastActionGate) {
        lastActionGate = locked;
        updateBattleHUD();
    } }
    function updateAim(aim) {
        if (!$('#aim-target'))
            return;
        if (weapon === 'jammer') {
            $('#aim-target').textContent = 'ЗАЩИТА СВОЕГО ФЛОТА';
            $('#aim-coordinate').textContent = '';
            $('#preview-description').textContent = 'БЛОКИРУЕТ ОДИН ВРАЖЕСКИЙ РАДАР';
            return;
        }
        if (!aim) {
            $('#aim-target').textContent = touchMode ? 'КАСАНИЕ - ПРИЦЕЛ / ДВА ПАЛЬЦА - МАСШТАБ' : 'ВЫБЕРИТЕ КЛЕТКУ НА ПОЛЕ';
            $('#aim-coordinate').textContent = '';
            $('#preview-description').textContent = weapon === 'multishot' ? multiTargets.length + ' / ' + multiCount + ' ЦЕЛЕЙ' : '';
            return;
        }
        $('#aim-target').textContent = playerById(aim.playerId)?.name || '';
        $('#aim-coordinate').textContent = coord(aim.x, aim.y);
        const count = abyssFootprint(weapon, aim.x, aim.y).length, reason = aimError(aim.playerId, aim.x, aim.y);
        $('.aim-readout').classList.toggle('invalid', !!reason);
        $('#preview-description').textContent = reason || (weapon === 'multishot' ? multiTargets.length + ' / ' + multiCount + ' ЦЕЛЕЙ' : weapon === 'torpedo' ? 'ДО ПЕРВОГО КОНТАКТА / ТОРПЕДА' : count + ' ' + (count === 1 ? 'КЛЕТКА' : count < 5 ? 'КЛЕТКИ' : 'КЛЕТОК') + ' / ' + WEAPONS[weapon].name);
    }
    function clearAttackSelection() { touchSelection = null; multiTargets = []; scene?.setSelection(null); scene?.setMultiTargets?.([]); updateAim(null); updateMultiControls(); updateTouch(); void publishPresence(true); }
    function selectWeapon(key) {
        clearTimeout(teamConfirmTimer);
        if (!WEAPONS[key])
            return;
        const reason = unavailable(key, true);
        if (reason) {
            toast(reason, true, 2200);
            return;
        }
        if (teamGame() && ownPlan()) { toast('Сначала отмените подтверждённый план.', false, 1800); return; }
        weapon = key;
        touchSelection = null;
        multiTargets = [];
        if (key === 'multishot')
            clampMultiCount();
        if (key === 'jammer')
            touchSelection = { playerId: state.you, x: 0, y: 0, weapon: key };
        scene?.setWeapon(key);
        scene?.setSelection(touchSelection);
        scene?.setMultiTargets?.([]);
        weaponGroup = Object.keys(WEAPON_GROUPS).find(g => WEAPON_GROUPS[g].weapons.includes(key)) || 'gunnery';
        updateBattleHUD();
        updateAim(scene?.hover || touchSelection);
        void publishPresence(true);
    }
    function selectTarget(id) { if (!playerById(id))
        return; targetId = id; scene?.setFocus(id); }
    function clampMultiCount() {
        const increment = multishotIncrement(), affordable = increment > 0 ? 2 + Math.floor((pointsAvailable() - multishotCost(2)) / increment) : 20;
        const next = Math.max(2, Math.min(20, multiCount, affordable));
        if (next === multiCount)
            return false;
        multiCount = next;
        if (multiTargets.length > next)
            multiTargets = multiTargets.slice(0, next);
        scene?.setMultiTargets?.(multiTargets);
        return true;
    }
    function changeMultiCount(delta) {
        const next = Math.max(2, Math.min(20, multiCount + delta));
        if (delta > 0 && multishotCost(next) > pointsAvailable())
            return;
        multiCount = next;
        if (multiTargets.length > next)
            multiTargets = multiTargets.slice(0, next);
        scene?.setMultiTargets?.(multiTargets);
        updateMultiControls();
        updateTouch();
        updateAim(scene?.hover);
        void publishPresence(true);
    }
    function updateMultiControls() {
        const element = $('#multishot-controls');
        if (!element)
            return;
        element.hidden = weapon !== 'multishot';
        $('#multishot-count').textContent = multiCount;
        $('#multishot-cost').textContent = weaponCost('multishot') + ' ОЧК. / ' + multiTargets.length + ' ИЗ ' + multiCount + ' ЦЕЛЕЙ';
        $('#multishot-minus').disabled = multiCount <= 2;
        $('#multishot-plus').disabled = multiCount >= 20 || multishotCost(multiCount + 1) > pointsAvailable();
    }
    function aimError(id, x, y, key = weapon) {
        if (key === 'pass' || key === 'jammer')
            return '';
        if (!Number.isInteger(x) || !Number.isInteger(y) || x < 0 || x > 9 || y < 0 || y > 9)
            return 'КЛЕТКА ВНЕ ПОЛЯ';
        const target = playerById(id);
        if (!target?.alive)
            return 'ЭТОТ ФЛОТ УНИЧТОЖЕН';
        if (DEFENSIVE.includes(key)) {
            if (id !== state.you)
                return 'ВЫБЕРИТЕ СВОЁ ПОЛЕ';
            if (['hit', 'sunk', 'water', 'cleared_water'].includes(target.board.cells[y * 10 + x]))
                return 'КЛЕТКА УЖЕ ОТМЕЧЕНА';
            if (target.board.ships?.some(s => s.cells.includes(y * 10 + x)))
                return 'ЗДЕСЬ СТОИТ КОРАБЛЬ';
        }
        else if (id === state.you || sameTeam(id))
            return 'ЭТО СОЮЗНЫЙ ФЛОТ';
        if (resolvedCannonCell(id, x, y, key))
            return 'КЛЕТКА УЖЕ ОТМЕЧЕНА';
        return '';
    }
    function selectTouchCell(hit) {
        if (isSpectator())
            return;
        if (animationLocked()) {
            toast('Дождитесь завершения атаки.', false, 1600);
            return;
        }
        if (!isMyTurn()) {
            toast('Дождитесь своего хода.', false, 1600);
            return;
        }
        const reason = aimError(hit.playerId, hit.x, hit.y);
        if (reason) {
            toast(reason, false, 1600);
            return;
        }
        if (weapon === 'multishot') {
            toggleMultiTarget(hit.playerId, hit.x, hit.y);
            return;
        }
        touchSelection = { playerId: hit.playerId, x: hit.x, y: hit.y, weapon };
        targetId = hit.playerId;
        scene.setSelection(touchSelection);
        updateAim(touchSelection);
        updateTouch();
        void publishPresence(true);
        if (teamGame()) scheduleTeamAutoConfirm();
    }
    function toggleMultiTarget(id, x, y) {
        const index = multiTargets.findIndex(t => t.target_id === id && t.x === x && t.y === y);
        if (index >= 0)
            multiTargets.splice(index, 1);
        else if (multiTargets.length < multiCount)
            multiTargets.push({ target_id: id, x, y });
        else {
            toast('Выбраны все ' + multiCount + ' цели. Нажмите отмеченную клетку, чтобы заменить её.', false, 2200);
            return;
        }
        targetId = id;
        scene?.setMultiTargets?.(multiTargets);
        updateMultiControls();
        updateTouch();
        updateAim({ playerId: id, x, y });
        void publishPresence(true);
        if (teamGame() && multiTargets.length === multiCount) scheduleTeamAutoConfirm();
    }
    function scheduleTeamAutoConfirm() {
        clearTimeout(teamConfirmTimer);
        if (!teamGame() || !isMyTurn() || ownPlan() || !touchSelection && multiTargets.length !== multiCount) return;
        const epoch = state?.planning?.epoch, key = JSON.stringify({weapon,selection:touchSelection,targets:multiTargets});
        teamConfirmTimer = setTimeout(async () => {
            if (!teamGame() || !isMyTurn() || animationLocked() || actionBusy || ownPlan() || state?.planning?.epoch !== epoch) return;
            if (JSON.stringify({weapon,selection:touchSelection,targets:multiTargets}) !== key) return;
            try { await confirmTouchAction(); } catch(error) { toast(error.message, true); }
        }, 1550);
    }
    function addRoutePoint(hit) {
        if (!hit || !playerById(hit.playerId) || !playerById(hit.playerId).alive || hit.playerId === state?.you || sameTeam(hit.playerId)) return;
        if (aimError(hit.playerId,hit.x,hit.y,'cannon')) { toast('Эта клетка недоступна для маршрута.'); return; }
        if (routePlanner.points.some(p=>p.playerId===hit.playerId&&p.x===hit.x&&p.y===hit.y)) return;
        routePlanner.points.push({playerId:hit.playerId,x:hit.x,y:hit.y});
        syncRoutePlannerView();
    }
    function syncRoutePlannerView() {
        if (!$('#route-planner')) return;
        scene?.setRoutePoints?.(routePlanner.points.map((p,i)=>({...p,order:i+1,done:i<routePlanner.index})),routePlanner.index);
        const status=$('#route-status'); if(status) status.textContent=routePlanner.editing ? 'Выбирайте клетки на полях в нужном порядке. Клик по точке не стреляет.' : routePlanner.paused ? 'Попадание. Маршрут сохранён и приостановлен. Нажмите «Продолжить».' : routePlanner.running ? 'Маршрут запущен. При каждом своём ходе сработает следующая точка.' : 'Точки маршрута сохраняются до очистки или выхода из комнаты.';
        $('#route-points').innerHTML=routePlanner.points.map((p,i)=>'<span class="route-point '+(i<routePlanner.index?'done':'')+'">'+(i+1)+'. '+esc(playerById(p.playerId)?.name||'Флот')+' / '+coord(p.x,p.y)+'</span>').join('');
        $('#route-edit').classList.toggle('active',routePlanner.editing);
        $('#route-edit').textContent=routePlanner.editing?'ГОТОВО':'ДОБАВИТЬ ТОЧКИ';
        $('#route-run').textContent=routePlanner.paused?'ПРОДОЛЖИТЬ':routePlanner.running?'ЗАПУЩЕН':'ЗАПУСК';
        $('#route-run').disabled=!routePlanner.points.length || routePlanner.index>=routePlanner.points.length;
    }
    function tickRoutePlanner() {
        if (!routePlanner.running || !session || !state || state.phase !== 'battle' || view!=='battle' || document.hidden || !isMyTurn() || animationLocked() || actionBusy || !!document.querySelector('.modal-backdrop')) return;
        if (routePlanner.awaiting) {
            const {playerId,x,y}=routePlanner.awaiting,cell=playerById(playerId)?.board?.cells[y*10+x];
            if (!['hit','sunk','water','cleared_water'].includes(cell)) return;
            routePlanner.awaiting=null; routePlanner.index++;
            if (['hit','sunk'].includes(cell)) {routePlanner.paused=true;routePlanner.running=false;toast('Маршрут приостановлен после попадания.');}
            if (routePlanner.index>=routePlanner.points.length) routePlanner.running=false;
            syncRoutePlannerView();
            return;
        }
        const next=routePlanner.points[routePlanner.index]; if(!next){routePlanner.running=false;syncRoutePlannerView();return;}
        if (!playerById(next.playerId)?.alive || aimError(next.playerId,next.x,next.y,'cannon')) {routePlanner.index++;syncRoutePlannerView();return;}
        routePlanner.awaiting={...next};
        weapon='cannon';weaponGroup='gunnery';scene?.setWeapon('cannon');
        void sendAction({weapon:'cannon',target_id:next.playerId,x:next.x,y:next.y}).catch(error=>{routePlanner.awaiting=null;routePlanner.running=false;toast(error.message,true);syncRoutePlannerView();});
    }
    function updateTouch() {
        const b = $('#touch-confirm');
        if (!b)
            return;
        const multi = weapon === 'multishot', selected = multi ? multiTargets.length === multiCount : !!touchSelection, valid = multi ? multiTargets.every(t => !aimError(t.target_id, t.x, t.y, 'multishot')) : touchSelection && !aimError(touchSelection.playerId, touchSelection.x, touchSelection.y), ready = selected && valid && canTakeAction() && !unavailable(weapon);
        b.disabled = !ready;
        b.classList.toggle('show-confirm', teamGame() || multi || weapon === 'jammer');
        b.textContent = (weapon === 'jammer' ? 'ВКЛЮЧИТЬ ПОМЕХИ' : multi ? 'ЗАЛП ' + multiTargets.length + '/' + multiCount : teamGame() ? 'ПОДТВЕРДИТЬ ПЛАН' : weapon === 'radar' ? 'СКАНИРОВАТЬ' : DEFENSIVE.includes(weapon) ? 'УСТАНОВИТЬ' : 'ОГОНЬ') + (ready && !multi && weapon !== 'jammer' ? ' ' + coord(touchSelection.x, touchSelection.y) : '');
        $('#touch-clear').classList.toggle('visible', !!touchSelection || multiTargets.length > 0);
        $('#touch-clear').classList.toggle('show-clear', (teamGame() || multi) && (!!touchSelection || multiTargets.length > 0));
    }
    async function confirmTouchAction() {
        try {
            if (weapon === 'multishot') {
                if (multiTargets.length !== multiCount)
                    throw Error('Выберите ' + multiCount + ' разных клеток.');
                const first = multiTargets[0];
                await sendAction({ weapon: 'multishot', ...first, targets: multiTargets.map(t => ({ ...t })) });
                return;
            }
            if (!touchSelection)
                return;
            const selected = { ...touchSelection };
            await attackAt(selected.playerId, selected.x, selected.y, true);
        }
        catch (error) {
            toast(error.message, true);
        }
    }
    async function attackAt(id, x, y, confirmed = false) {
        if (isSpectator())
            return;
        if (animationLocked()) {
            toast('Дождитесь завершения атаки.', false, 1600);
            return;
        }
        if (!isMyTurn()) {
            toast('Дождитесь своего хода.', false, 1800);
            return;
        }
        if (actionBusy)
            return;
        const reason = aimError(id, x, y) || unavailable(weapon);
        if (reason) {
            toast(reason, true);
            return;
        }
        targetId = id;
        if (weapon === 'multishot') {
            toggleMultiTarget(id, x, y);
            return;
        }
        if (teamGame() && !confirmed) {
            selectTouchCell({ playerId: id, x, y });
            return;
        }
        try {
            await sendAction({ weapon, target_id: id, x, y });
        }
        catch (e) {
            toast(e.message, true);
            await pollState();
        }
    }
    async function sendAction(action) {
        if (actionBusy)
            throw Error('Действие ещё обрабатывается.');
        if (animationLocked())
            throw Error('Дождитесь завершения атаки.');
        if (!isMyTurn())
            throw Error('Дождитесь своего хода.');
        const cells = action.weapon === 'multishot' ? action.targets || [] : [action];
        if (action.weapon === 'multishot' && (cells.length < 2 || cells.length > 20))
            throw Error('Выберите от 2 до 20 целей.');
        const unique = new Set();
        for (const t of cells) {
            const error = aimError(t.target_id, t.x, t.y, action.weapon);
            if (error)
                throw Error(error);
            const key = t.target_id + ':' + t.x + ':' + t.y;
            if (unique.has(key))
                throw Error('В залпе не должно быть повторных целей.');
            unique.add(key);
        }
        actionBusy = true;
        updateTouch();
        try {
            const next = await roomCommand(teamGame() ? 'plan' : 'action', { ...action, ...(teamGame() ? { planning_epoch: state.planning?.epoch } : { expected_revision: state?.revision }) });
            if (!teamGame()) { touchSelection = null; multiTargets = []; scene?.setSelection(null); scene?.setMultiTargets?.([]); }
            else if (action.weapon !== 'multishot' && action.weapon !== 'jammer' && action.weapon !== 'pass') { touchSelection = {playerId:action.target_id, x:action.x, y:action.y, weapon:action.weapon}; scene?.setSelection(touchSelection); }
            if (action.weapon !== 'cannon' && action.weapon !== 'pass') {
                weapon = 'cannon';
                weaponGroup = 'gunnery';
                scene?.setWeapon(weapon);
            }
            updateBattleHUD();
            void publishPresence(true);
            return next;
        }
        finally {
            actionBusy = false;
            updateBattleHUD();
        }
    }
    async function publishPresence(force = false) {
        if (presenceBusy || !session || state?.phase !== 'battle' || !teamGame() || !myPlayer()?.team_id)
            return;
        const visible = view === 'battle' && !document.querySelector('.modal-backdrop') && !document.hidden;
        const aim = visible && isMyTurn() ? (touchSelection || presenceAim) : null, cursor = visible && sceneScreenCursor ? scene?.cursorAt(sceneScreenCursor.x,sceneScreenCursor.y) : null;
        const uiPage = document.querySelector('.modal-backdrop') ? 'modal' : view;
        const body = { ui_page: uiPage, planning_epoch: state.planning?.epoch, weapon, target_id: aim?.playerId || '', x: aim?.x ?? 0, y: aim?.y ?? 0, targets: visible && isMyTurn() ? multiTargets : [], cursor: cursor ? { board_id: cursor.board_id, x: cursor.x, y: cursor.y } : null };
        const encoded = JSON.stringify(body), now = performance.now();
        if (now - lastPresenceAt < 125 || !force && encoded === lastPresence && now - lastPresenceAt < 1200)
            return;
        if (!force && !cursor && !aim && encoded === lastPresence)
            return;
        const asked = session;
        presenceBusy = true;
        lastPresence = encoded;
        lastPresenceAt = now;
        try {
            await api('/api/rooms/' + encodeURIComponent(asked.room_id) + '/presence', 'POST', body, asked.token, asked.base);
        }
        catch { }
        finally {
            presenceBusy = false;
        }
    }
    async function pollPresence() {
        if (presenceReadBusy || !session || state?.phase !== 'battle' || !teamGame() || !myPlayer()?.team_id || document.hidden)
            return;
        const asked = session, epoch = state.planning?.epoch;
        presenceReadBusy = true;
        try {
            let response;
            if (window.__TAURI__?.core?.invoke)
                response = await api('/api/rooms/' + encodeURIComponent(asked.room_id) + '/presence', 'GET', null, asked.token, asked.base);
            else {
                const controller = new AbortController();
                presenceAbort = controller;
                const timeout = setTimeout(() => controller.abort(), 3500);
                try {
                    const raw = await fetch(normalizeBase(asked.base) + '/api/rooms/' + encodeURIComponent(asked.room_id) + '/presence', { headers: { Accept: 'application/json', Authorization: 'Bearer ' + asked.token }, cache: 'no-store', signal: controller.signal });
                    if (!raw.ok)
                        return;
                    response = await raw.json();
                }
                finally {
                    clearTimeout(timeout);
                    if (presenceAbort === controller)
                        presenceAbort = null;
                }
            }
            if (asked !== session || state?.phase !== 'battle' || !teamGame() || response.planning_epoch !== state.planning?.epoch || epoch !== state.planning?.epoch || !Array.isArray(response.team_intents) || (response.server_time_ms || 0) < lastPresenceServerTime)
                return;
            lastPresenceServerTime = response.server_time_ms || lastPresenceServerTime;
            state.team_intents = response.team_intents;
            scene?.setTeamIntents?.(response.team_intents);
        }
        catch { }
        finally {
            presenceReadBusy = false;
        }
    }
    // Match statistics are an overlay. Opening them never destroys the battle scene
    // or rebuilds the canvas, so the camera, aim and teammates remain intact.
    const BATTLE_STAT_COLUMNS = [['damage', 'УРОН'], ['sunk', 'КОРАБЛИ'], ['kills', 'ФЛОТЫ'], ['accuracy', 'ТОЧНОСТЬ'], ['hits', 'ПОПАДАНИЯ'], ['points_earned', 'НАБРАНО ОЧКОВ'], ['points_spent', 'ПОТРАЧЕНО'], ['radars', 'РАДАРЫ'], ['mines_triggered', 'МИНЫ'], ['interceptions', 'ПЕРЕХВАТЫ']];
    function battleStatsKey() {
        if (!state) return '';
        return JSON.stringify([state.id, state.phase, state.round, state.winner_id,
            state.winner_team_id, state.rating?.status, state.rating?.reason,
            state.players.map(p => [p.id, p.name, p.alive, p.place, p.rating, p.stats])]);
    }
    function battleStatsHTML() {
        const finished = state.phase === 'finished';
        const winner = playerById(state.winner_id);
        const winnerName = teamGame() ? teamName(state.winner_team_id) : winner?.name || '—';
        const isWinner = p => finished && (teamGame() ? p.team_id === state.winner_team_id : p.id === state.winner_id);
        const ranked = [...state.players].sort((a, b) => (a.place ?? 9999) - (b.place ?? 9999)
            || (a.id === state.winner_id ? -1 : b.id === state.winner_id ? 1
            : Number(b.alive) - Number(a.alive) || (b.stats?.damage || 0) - (a.stats?.damage || 0)));
        const maxima = Object.fromEntries(BATTLE_STAT_COLUMNS.map(([key]) =>
            [key, Math.max(0, ...state.players.map(p => Number(p.stats?.[key]) || 0))]));
        const ratingStatus = state.rating?.status === 'settled' ? 'Рейтинг сохранён'
            : state.rating?.status === 'pending' ? 'Рейтинг сохраняется'
            : state.rating?.reason || 'Рейтинг матча';
        return '<div class="battle-stats-summary"><div><small>' + (finished ? 'ПОБЕДИТЕЛЬ' : 'ТЕКУЩИЕ РЕЗУЛЬТАТЫ') + '</small><h3>'
            + esc(finished ? winnerName : state.name || 'Морской бой') + '</h3></div><div class="battle-stats-meta"><span>'
            + state.players.length + ' ИГРОКОВ</span><span>' + state.round + ' РАУНД</span><span>'
            + esc(ratingStatus) + '</span></div></div>'
            + '<div class="battle-stats-cards">' + ranked.map((p, i) => {
                const ratingValue = p.rating?.after ?? p.rating?.value;
                const rating = ratingValue != null && Number.isFinite(Number(ratingValue)) ? skillLevelBadge(Number(ratingValue), p.rating, true) + '<span>' + esc(ratingValue) + ' ELO</span>' : '<span>БЕЗ РЕЙТИНГА</span>';
                return '<article class="battle-stats-card ' + (isWinner(p) ? 'winner' : '') + '"><header><div class="battle-stats-identity"><span class="battle-stats-place">'
                    + String(p.place || i + 1).padStart(2, '0') + '</span><strong>' + esc(p.name) + '</strong>'
                    + (p.id === state.you ? '<small>ВЫ</small>' : '') + '</div><div class="battle-stats-rating">' + rating + '</div></header>'
                    + '<div class="battle-stats-state">' + (isWinner(p) ? 'ПОБЕДИТЕЛЬ' : p.alive ? 'ФЛОТ В СТРОЮ' : 'ФЛОТ ПОТОПЛЕН') + '</div>'
                    + '<div class="battle-stats-metrics">' + BATTLE_STAT_COLUMNS.map(([key, label]) => {
                        const value = Number(p.stats?.[key]) || 0;
                        const best = key !== 'points_spent' && maxima[key] > 0 && value === maxima[key];
                        return '<div class="battle-stats-metric ' + (best ? 'best' : '') + '"><small>' + label + '</small><strong>'
                            + value + (key === 'accuracy' ? '%' : '') + '</strong></div>';
                    }).join('') + '</div></article>';
            }).join('') + '</div><footer class="battle-stats-actions">'
            + button('СОХРАНИТЬ CSV', 'stats-export-csv', 'save')
            + (finished ? button('КОМНАТЫ', 'stats-directory', 'server') : '')
            + button('ЗАКРЫТЬ', 'stats-close', 'close', 'primary') + '</footer>';
    }
    function bindBattleStatsActions() {
        $('#stats-export-csv')?.addEventListener('click', exportResults);
        $('#stats-directory')?.addEventListener('click', () => { closeModal(true); showDirectory(); });
        $('#stats-close')?.addEventListener('click', () => closeModal());
    }
    function refreshBattleStats() {
        const panel = $('#modal-root [data-modal-kind="battle-stats"]');
        if (!panel || !state) return;
        const key = battleStatsKey();
        if (panel.dataset.statsKey === key) return;
        const body = $('.modal-body', panel), scrollTop = body.scrollTop;
        body.innerHTML = battleStatsHTML();
        body.scrollTop = scrollTop;
        panel.dataset.statsKey = key;
        bindBattleStatsActions();
    }
    function showBattleStats(auto = false) {
        if (!state || !['battle', 'finished'].includes(state.phase)) return;
        if (state.phase === 'finished' && finalReview.blocking) {
            if (!auto) toast('Итоги откроются после просмотра всех кораблей.');
            return;
        }
        if (!auto && guardProfileNavigation(() => showBattleStats())) return;
        if(state.phase==='finished')gameAudio.setScene('results',state.format);
        const panel = modal(state.phase === 'finished' ? 'ИТОГИ СРАЖЕНИЯ' : 'СТАТИСТИКА БОЯ', battleStatsHTML(), true, 'battle-stats');
        panel.classList.add('match-stats-dialog');
        panel.dataset.statsKey = battleStatsKey();
        bindBattleStatsActions();
        if (!auto) $('.modal-close', panel)?.focus({ preventScroll: true });
    }
    function exportResults() {
        const stats = ['shots', 'hits', 'damage', 'sunk', 'kills', 'accuracy', 'points_earned', 'points_spent', 'radars', 'mines_triggered', 'interceptions', 'turns'];
        const headers = ['Место', 'Позывной', 'Рейтинг до', 'Рейтинг после', 'Изменение рейтинга', 'Обстреляно клеток', 'Попадания', 'Урон', 'Корабли', 'Флоты', 'Точность %', 'Набрано очков', 'Потрачено очков', 'Радары', 'Мины', 'Перехваты', 'Ходы'];
        const escapeCSV = value => { let text = String(value ?? ''); if (typeof value === 'string' && /^[=+@-]/.test(text))
            text = "'" + text; return '"' + text.replace(/"/g, '""') + '"'; };
        const rows = [headers, ...state.players.map(p => [p.place ?? '', p.name, p.rating?.before ?? '', p.rating?.after ?? '', p.rating?.delta ?? '', ...stats.map(key => p.stats[key] ?? 0)])];
        const csv = rows.map(row => row.map(escapeCSV).join(',')).join('\r\n'), url = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' })), a = document.createElement('a');
        a.href = url;
        a.download = 'abyss-fleet-results.csv';
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 4000);
        toast('Таблица сохранена.');
    }
    function showPause() { if (guardProfileNavigation(showPause))
        return; modal('МЕНЮ', '<div class="pause-actions">' + button('ПРОДОЛЖИТЬ', 'resume-game', 'arrowleft', 'primary') + button('НАСТРОЙКИ', 'pause-settings', 'settings') + button('ПРАВИЛА', 'pause-guide', 'info') + button('ЛИЧНОЕ ДЕЛО', 'pause-profile', 'user') + button('СТАТИСТИКА', 'pause-stats', 'chart') + button('ПОКИНУТЬ ОПЕРАЦИЮ', 'pause-leave', 'logout') + (window.__TAURI__ && !config.mobile ? button('ВЫЙТИ ИЗ ИГРЫ', 'quit-game') : '') + '</div><p class="input-note">Сетевой бой продолжается, пока меню открыто.</p>'); $('#resume-game').onclick = closeModal; $('#pause-settings').onclick = showSettings; $('#pause-guide').onclick = showGuide; $('#pause-profile').onclick = () => showProfile(); $('#pause-stats').onclick = showBattleStats; $('#pause-leave').onclick = confirmLeave; $('#quit-game')?.addEventListener('click', quitGame); }
    function toggleSound() { muted = !muted; gameAudio.setMuted(muted); updateBattleHUD(); if (!muted)
        sound(); }
    async function toggleFullscreen() { try {
        if (window.__TAURI__?.core?.invoke)
            await __TAURI__.core.invoke('toggle_fullscreen');
        else if (document.fullscreenElement)
            await document.exitFullscreen();
        else
            await document.documentElement.requestFullscreen();
    }
    catch (e) {
        toast('Полный экран недоступен: ' + e.message, true);
    } }
    function quitGame() { if (guardProfileNavigation(quitGame))
        return; if (!window.__TAURI__?.core?.invoke)
        return; modal('ВЫЙТИ ИЗ ИГРЫ', '<p>' + (state?.phase === 'battle' && !isSpectator() ? 'Выход во время боя засчитывается как сдача.' : 'Завершить игру?') + '</p><div class="modal-actions">' + button('ОСТАТЬСЯ', 'cancel-quit') + button('ВЫЙТИ', 'confirm-quit', 'logout', 'danger') + '</div>'); $('#cancel-quit').onclick = closeModal; $('#confirm-quit').onclick = async () => { try {
        if (session && state?.phase === 'battle')
            await roomCommand('leave');
        await __TAURI__.core.invoke('exit_game');
    }
    catch (e) {
        toast(e.message, true);
    } }; }
    function showSettings() {
        if (guardProfileNavigation(showSettings))
            return;
        const levels = gameAudio.getSettings(), labels = { master: 'ОБЩАЯ ГРОМКОСТЬ', effects: 'ЗВУКИ БОЯ', ambience: 'ОКЕАН', music: 'МУЗЫКА' };
        modal('НАСТРОЙКИ', '<div class="settings-list"><button class="setting-row" id="settings-sound"><span>' + ico(muted ? 'muted' : 'sound') + 'ЗВУК</span><strong>' + (muted ? 'ВЫКЛЮЧЕН' : 'ВКЛЮЧЁН') + '</strong></button><div class="audio-mixer">' + Object.entries(labels).map(([key, label]) => '<label class="audio-channel"><span>' + label + '</span><input type="range" min="0" max="100" step="1" value="' + Math.round(levels[key] * 100) + '" data-audio-channel="' + key + '" aria-label="' + label + '"><output id="volume-' + key + '">' + Math.round(levels[key] * 100) + '%</output></label>').join('') + '</div><button class="text-button sound-preview" id="sound-preview">ПРОСЛУШАТЬ ЗВУК ОРУДИЯ</button><div class="setting-row"><span>ЭФФЕКТЫ</span><strong>ПОЛНЫЕ</strong></div>' + (!config.mobile ? '<button class="setting-row" id="settings-fullscreen"><span>' + ico('grid') + 'ПОЛНЫЙ ЭКРАН</span><strong>F11</strong></button>' : '<div class="setting-row"><span>ОРИЕНТАЦИЯ</span><strong>ГОРИЗОНТАЛЬНАЯ</strong></div>') + '</div><p class="input-note">Настройки звука сохраняются на этом устройстве.</p>');
        $('#settings-sound').onclick = () => { toggleSound(); const button = $('#settings-sound'); $('span', button).innerHTML = ico(muted ? 'muted' : 'sound') + 'ЗВУК'; $('strong', button).textContent = muted ? 'ВЫКЛЮЧЕН' : 'ВКЛЮЧЁН'; button.setAttribute('aria-pressed', String(!muted)); };
        $$('[data-audio-channel]').forEach(input => input.oninput = () => { const key = input.dataset.audioChannel; gameAudio.setVolume(key, Number(input.value) / 100); $('#volume-' + key).textContent = input.value + '%'; });
        $('#sound-preview').onclick = () => { if (muted)
            toast('Включите звук, чтобы прослушать.');
        else
            sound('cannon'); };
        $('#settings-fullscreen')?.addEventListener('click', toggleFullscreen);
    }
    function skillLevelBadge(value, metadata = {}, compact = false) { const info = AbyssRating.levelInfo(value, metadata); return '<span class="skill-level ' + (compact ? 'compact' : '') + '" data-testid="rating-level" data-level="' + info.level + '" aria-label="Уровень ' + info.level + '" title="' + info.label + '"><svg class="skill-level-frame" viewBox="0 0 52 52" aria-hidden="true" focusable="false"><path d="M15 2H37L50 15V37L37 50H15L2 37V15Z" vector-effect="non-scaling-stroke"/></svg><b>' + info.level + '</b></span>'; }
    function ratingCardHTML() {
        const status = rating.snapshot(), p = status.profile;
        if (networkMode === 'practice')
            return '<p class="rating-match-status">Тренировка с ботами не изменяет рейтинг.</p>';
        if (!p)
            return '<p class="rating-match-status">' + esc(status.error || 'Подключитесь к серверу, чтобы увидеть свой рейтинг.') + '</p>';
        const info = AbyssRating.levelInfo(p.rating, p), progress = info.next === null ? '<small class="level-next">МАКСИМАЛЬНЫЙ УРОВЕНЬ</small>' : '<div class="rating-progress" role="progressbar" aria-label="Прогресс до уровня ' + (info.level + 1) + '" aria-valuemin="' + info.floor + '" aria-valuemax="' + info.next + '" aria-valuenow="' + Math.max(info.floor, Math.min(info.next, info.elo)) + '"><i style="width:' + Math.round(info.progress * 100) + '%"></i></div><small class="level-next">' + info.remaining + ' ELO ДО УРОВНЯ ' + (info.level + 1) + '</small>';
        return '<section class="rating-card" data-testid="rating-card">' + skillLevelBadge(p.rating, p) + '<span class="rating-number">' + esc(p.rating) + '<small>ELO</small></span><div class="rating-detail"><strong class="rating-rank">' + info.label + '</strong>' + progress + '<small>РЕЙТИНГ ЭТОГО СЕРВЕРА / ' + esc(p.games) + ' МАТЧЕЙ / ' + esc(p.wins) + ' ПОБЕД</small></div>' + button('ТАБЛИЦА', 'profile-rating', 'chart') + '</section>';
    }
    async function showRating() {
        if (guardProfileNavigation(showRating))
            return;
        modal('РЕЙТИНГ КОМАНДИРОВ', '<div id="rating-content"><p class="menu-empty">Получаем таблицу сервера...</p></div>', true);
        const content = $('#rating-content');
        if (!serverConnected || !rating.serverId || networkMode === 'practice') {
            content.innerHTML = '<p class="rating-explainer">Подключитесь к серверному или локальному мультиплееру. Рейтинг хранится у выбранного сервера. Матчи с ботами остаются тренировочными.</p>';
            return;
        }
        try {
            const [board] = await Promise.all([rating.leaderboard(), rating.refresh().catch(() => null)]);
            if (!content.isConnected)
                return;
            const self = rating.profile;
            content.innerHTML = ratingCardHTML() + '<p class="rating-explainer">Новый профиль: 1000 Elo, уровень 4. Всего 10 уровней; уровень растёт и снижается вместе с Elo. Итоговое место сравнивается с местами и рейтингом соперников. Победа над сильным соперником приносит больше. Учитываются завершённые матчи между людьми без ботов. Серверный и локальные рейтинги ведутся отдельно.</p><table class="rating-ladder" data-testid="rating-table"><thead><tr><th>МЕСТО</th><th>КОМАНДИР</th><th>УРОВЕНЬ</th><th>ELO</th><th>МАТЧИ</th><th>ПОБЕДЫ</th></tr></thead><tbody>' + (board.players || []).map((p, i) => '<tr class="' + (p.id === self?.id ? 'self' : '') + '"><td>' + esc(p.position || i + 1) + '</td><td>' + esc(p.nickname) + (p.id === self?.id ? ' / ВЫ' : '') + '</td><td>' + skillLevelBadge(p.rating, p, true) + '</td><td class="rating-value">' + esc(p.rating) + '</td><td>' + esc(p.games) + '</td><td>' + esc(p.wins) + '</td></tr>').join('') + '</tbody></table>' + (!(board.players || []).length ? '<p class="menu-empty">Таблица появится после первого завершённого рейтингового матча.</p>' : '');
            $('#profile-rating')?.remove();
        }
        catch (error) {
            if (content.isConnected)
                content.innerHTML = '<p class="rating-error">' + esc(error.message) + '</p>';
        }
    }
    function resultRatingCell(player) {
        const r = player.rating;
        if (!r)
            return '<td><span class="rating-change">-</span></td>';
        const delta = r.delta, settled = state.rating?.status === 'settled' && delta !== null && delta !== undefined;
        const value = settled ? r.after : r.value, info = AbyssRating.levelInfo(value, r);
        return '<td><div class="rating-result">' + skillLevelBadge(value, r, true) + '<span class="rating-change ' + (settled ? (delta > 0 ? 'positive' : delta < 0 ? 'negative' : '') : '') + '"><strong>' + esc(value) + '</strong>' + (settled ? ' ' + (delta > 0 ? '+' : '') + esc(delta) : '') + '</span></div><small>' + info.label + '</small>' + (!settled ? '<small>' + esc(state.rating?.status === 'pending' ? 'СОХРАНЕНИЕ' : state.rating?.rated ? 'В БОЮ' : 'БЕЗ ИЗМЕНЕНИЯ') + '</small>' : '') + '</td>';
    }
    function profileHistoryHTML(filter) {
        const summary = profile.summary(filter), metrics = [['matches', 'МАТЧИ'], ['wins', 'ПОБЕДЫ'], ['win_rate', 'ПОБЕДЫ %'], ['accuracy', 'ТОЧНОСТЬ %'], ['sunk', 'КОРАБЛИ'], ['points_earned', 'НАБРАНО ОЧКОВ']];
        const resultLabel = { won: 'ПОБЕДА', lost: 'ПОРАЖЕНИЕ', draw: 'НИЧЬЯ', active: 'НЕ ЗАВЕРШЁН' }, modeLabel = { practice: 'Тренировка', local: 'Локальный', server: 'Серверный', direct: 'Сетевой' };
        return '<div class="career-totals">' + metrics.map(([key, label]) => '<div><strong>' + summary[key] + '</strong><span>' + label + '</span></div>').join('') + '</div>' + (profile.error ? '<p class="profile-error">' + esc(profile.error) + '</p>' : '<p class="input-note">Результаты сохраняются автоматически. В командном бою победа учитывается для всей команды.</p>') + '<div class="career-history"><table><thead><tr><th>ДАТА</th><th>ОПЕРАЦИЯ</th><th>РЕЖИМ</th><th>РЕЗУЛЬТАТ</th><th>РЕЙТИНГ</th><th>КОРАБЛИ</th><th>ТОЧНОСТЬ</th></tr></thead><tbody>' + summary.history.slice(0, 30).map(m => '<tr><td>' + new Date(m.updated_at).toLocaleDateString('ru-RU') + '</td><td>' + esc(m.name) + '<small>' + esc(m.callsign) + '</small></td><td>' + esc(modeLabel[m.network_mode]) + (m.format === 'teams' ? '<small>КОМАНДНЫЙ</small>' : '') + '</td><td class="career-result ' + m.result + '">' + resultLabel[m.result] + '</td><td>' + esc(m.rating?.after != null ? String(m.rating.after) + ' (' + (m.rating.delta > 0 ? '+' : '') + m.rating.delta + ')' : m.rating?.status === 'pending' ? 'СОХРАНЕНИЕ' : '-') + '</td><td>' + m.stats.sunk + '</td><td>' + m.stats.accuracy + '%</td></tr>').join('') + '</tbody></table>' + (summary.history.length ? '' : '<p class="menu-empty">История появится после первого боя.</p>') + '</div>';
    }
    function setProfileFilter(filter) {
        if (!['all', 'network', 'practice'].includes(filter))
            return;
        if (profileDraft)
            profileDraft.filter = filter;
        $$('[data-profile-filter]').forEach(b => { b.classList.toggle('active', b.dataset.profileFilter === filter); b.setAttribute('aria-selected', String(b.dataset.profileFilter === filter)); });
        const content = $('#profile-history-content');
        if (content)
            content.innerHTML = profileHistoryHTML(filter);
    }
    function showProfile(filter = 'all') {
        if ($('#modal-root [data-modal-kind="profile"]')) {
            setProfileFilter(filter);
            return;
        }
        profileDraft = { color: profile.cursorColor, useCursorColor: profile.useCursorColor, filter };
        const swatches = ['#d5bd80', ...PALETTE, '#e6e9df'];
        modal('ЛИЧНОЕ ДЕЛО', '<div class="career-heading"><div>' + ico('user') + '<strong>' + esc(nickname || 'Капитан') + '</strong></div><span>ПРОФИЛЬ НА ЭТОМ УСТРОЙСТВЕ</span></div><section class="appearance-settings" data-testid="appearance-settings"><div class="cursor-preview" id="profile-cursor-preview" aria-hidden="true"></div><div class="appearance-controls"><h3>ЦВЕТ КУРСОРА И МЕТОК</h3><div class="cursor-swatches">' + swatches.map(color => '<button type="button" class="cursor-swatch" data-cursor-color="' + color + '" style="--swatch:' + color + '" aria-label="Цвет ' + color + '"></button>').join('') + '<label class="custom-color" title="Свой цвет"><input type="color" id="cursor-color" aria-label="Свой цвет курсора" value="' + profileDraft.color + '">' + ico('edit') + '</label></div><label class="cursor-own-option"><input type="checkbox" id="use-cursor-color" ' + (profileDraft.useCursorColor ? 'checked' : '') + '>ИСПОЛЬЗОВАТЬ МОЙ ЦВЕТ КУРСОРА</label><small>Союзники всегда видят выбранный цвет. Галочка меняет только ваш указатель.</small><small id="appearance-status" role="status"></small></div><div class="appearance-apply"><code id="cursor-color-value"></code>' + button('ПРИМЕНЕНО', 'apply-appearance', 'check', 'primary') + '</div></section><div id="career-rating">' + ratingCardHTML() + '</div><div class="profile-filters" role="tablist" aria-label="История матчей">' + [['all', 'ВСЕ МАТЧИ'], ['network', 'СЕТЕВЫЕ'], ['practice', 'ТРЕНИРОВКИ']].map(([key, label]) => '<button class="text-button ' + (key === filter ? 'active' : '') + '" role="tab" aria-selected="' + (key === filter) + '" data-profile-filter="' + key + '">' + label + '</button>').join('') + '</div><div id="profile-history-content">' + profileHistoryHTML(filter) + '</div><div class="profile-actions">' + button('РЕЗЕРВНАЯ КОПИЯ', 'export-profile', 'save') + button('ИМПОРТ ПРОФИЛЯ', 'import-profile', 'refresh') + '<input id="profile-file" type="file" accept="application/json,.json" hidden></div><p class="input-note">История и применённый цвет сохраняются на этом устройстве. Для переноса используйте резервную копию.</p>', true, 'profile');
        updateProfileAppearance();
        $('#profile-rating')?.addEventListener('click', showRating);
        const careerRating = $('#career-rating'), profileServer = rating.serverId;
        if (serverConnected && networkMode !== 'practice' && rating.credential)
            void rating.refresh().then(() => { if (careerRating.isConnected && rating.serverId === profileServer) {
                careerRating.innerHTML = ratingCardHTML();
                careerRating.querySelector('#profile-rating')?.addEventListener('click', showRating);
            } }).catch(() => { });
        $$('[data-profile-filter]').forEach(b => b.onclick = () => setProfileFilter(b.dataset.profileFilter));
        $$('[data-cursor-color]').forEach(b => b.onclick = () => { profileDraft.color = b.dataset.cursorColor; updateProfileAppearance(); });
        $('#use-cursor-color').onchange = e => { profileDraft.useCursorColor = e.target.checked; updateProfileAppearance(); };
        $('#cursor-color').oninput = e => { profileDraft.color = e.target.value.toLowerCase(); updateProfileAppearance(); };
        $('#apply-appearance').onclick = () => applyProfileAppearance().catch(error => toast(error.message, true));
        $('#export-profile').onclick = () => { const url = URL.createObjectURL(new Blob([profile.export()], { type: 'application/json' })), a = document.createElement('a'); a.href = url; a.download = 'abyss-fleet-profile-' + new Date().toISOString().slice(0, 10) + '.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 4000); };
        $('#import-profile').onclick = () => $('#profile-file').click();
        $('#profile-file').onchange = async (e) => { const file = e.target.files[0]; if (!file)
            return; try {
            if (file.size > 8 * 1024 * 1024)
                throw Error('Файл слишком большой.');
            const imported = profile.import(await file.text());
            if (!profileDraft)
                return;
            profileDraft.color = imported.cursor_color || profile.cursorColor;
            profileDraft.useCursorColor = imported.use_cursor_color === true;
            $('#use-cursor-color').checked = profileDraft.useCursorColor;
            setProfileFilter(profileDraft.filter);
            updateProfileAppearance();
            toast('История объединена. Цвет из копии можно применить.');
        }
        catch (error) {
            toast(error.message, true);
        } };
    }
    function showGuide() { if (guardProfileNavigation(showGuide))
        return; const ec = economy(); modal('ПРАВИЛА БОЯ', '<div class="guide-intro"><p><strong>Команда на команду:</strong> союзники видят корабли и прицелы друг друга. Очки общие. Каждый живой союзник выбирает действие и нажимает «Подтвердить план». Атаки запускаются после подтверждения всей команды. До запуска свой план можно изменить или отменить. Пропуск тоже подтверждает готовность. Индивидуального комбо в этом режиме нет.</p><p><strong>Все против всех:</strong> побеждает последний уцелевший флот. Все поля доступны одновременно. Нажмите клетку любого соперника, чтобы выстрелить.</p><p><strong>Попадание обычным выстрелом сохраняет ход</strong>, в том числе после уничтожения целого флота. Промах и любое спецоружие передают ход следующему живому игроку.</p><p>В режиме арсенала вы начинаете с 0 очков. Новая поражённая палуба: <b>+1</b>, потопленный корабль: <b>+2</b>, уничтоженный флот: <b>+3</b>. Спецоружие расходует очки и заряд. По 2 применения каждого вида, ядерный удар - 1.</p></div><div class="guide-weapons">' + Object.entries(WEAPONS).map(([key, w]) => '<article>' + ico(key) + '<div><h3>' + w.title + '<span>' + (key === 'cannon' ? 'БЕСПЛАТНО' : key === 'multishot' ? 'ОТ ' + multishotCost(2) + ' ОЧКОВ' : ec.costs[key] + ' ОЧКОВ') + '</span></h3><p>' + w.description + '</p></div></article>').join('') + '</div><div class="guide-intro"><p>Голубая рамка и плашка сверху показывают, чей ход. Золотая рамка отмечает выбранную цель. Полностью потопленные корабли соперников видны красным и горят; вокруг них отмечается свободная вода. Соседние мины эта отметка не активирует. Пока корабль жив, его силуэт скрыт. Радар видит только тот, кто его использовал. Вылетевшие игроки и подключившиеся после начала боя наблюдают за матчем. После завершения боя все корабли раскрываются на 10 секунд, затем открывается окно итоговой статистики. Рейтинг учитывает итоговое место в завершённых матчах между людьми без ботов.</p><p>ПК: 1-0, - и = - оружие, колесо - масштаб, пробел + перетаскивание или в 3D перетаскивание мышью вращает камеру, F - все поля, кнопка «2D/3D» - вид камеры, Tab - статистика, Escape - меню. На телефоне: горизонтальная ориентация, два пальца - масштаб, перетаскивание - обзор, двумя пальцами - сдвиг и масштаб, касание клетки - прицел, «2D/3D» - вид камеры, кнопка «Огонь» - подтверждение.</p></div>', true); }
    function confirmLeave(afterLeave = null) { if (guardProfileNavigation(() => confirmLeave(afterLeave)))
        return; if (typeof afterLeave !== 'function')
        afterLeave = null; modal('ПОКИНУТЬ ОПЕРАЦИЮ', '<p>' + (state?.phase === 'battle' && !isSpectator() ? 'Выход засчитывается как сдача. Ваш флот выбывает из боя.' : 'Вы покинете комнату.') + '</p><div class="modal-actions">' + button('ОСТАТЬСЯ', 'cancel-leave') + button('ПОКИНУТЬ', 'confirm-leave', 'logout', 'danger') + '</div>'); $('#cancel-leave').onclick = closeModal; $('#confirm-leave').onclick = async () => { try {
        await roomCommand('leave');
        clearRoomSession();
        closeModal();
        if (afterLeave)
            await afterLeave();
        else
            await showDirectory();
    }
    catch (e) {
        toast(e.message, true);
    } }; }
    document.addEventListener('keydown', e => {
        // Tab opens the battle statistics. Inside any dialog it retains its
        // normal keyboard focus-navigation behavior; Escape closes the dialog.
        if (e.key === 'Tab' && !e.shiftKey && !e.altKey && !e.ctrlKey && !e.metaKey
            && view === 'battle' && ['battle', 'finished'].includes(state?.phase)
            && (!$('#modal-root').children.length || $('#modal-root [data-modal-kind="battle-stats"]'))
            && !['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target?.tagName)) {
            e.preventDefault();
            if ($('#modal-root [data-modal-kind="battle-stats"]')) closeModal();
            else showBattleStats();
            return;
        }
        if (e.key === 'F11' || e.altKey && e.key === 'Enter') {
            e.preventDefault();
            toggleFullscreen();
            return;
        }
        if (e.key === 'Escape') {
            e.preventDefault();
            if ($('#modal-root').children.length)
                closeModal();
            else if (view === 'battle')
                showPause();
            return;
        }
        if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName) || $('#modal-root').children.length)
            return;
        if (view === 'battle') {
            const key = Object.keys(WEAPONS).find(key => WEAPONS[key].key === e.key);
            if (key) {
                e.preventDefault();
                selectWeapon(key);
            }
            if (e.key === 'Enter' && (touchSelection || multiTargets.length)) {
                e.preventDefault();
                void confirmTouchAction();
            }
        }
    });
    window.addEventListener('resize', () => { if (view === 'directory')
        drawMenuArt(); });
    async function boot() { applyCursor(); document.documentElement.classList.toggle('touch-input', touchMode); if (window.__TAURI__?.core?.invoke)
        try {
            config = await __TAURI__.core.invoke('initial_config');
        }
        catch { }
    else
        try {
            const response = await fetch('config.json', { cache: 'no-store' });
            if (response.ok)
                config = await response.json();
        }
        catch { } if (window.__TAURI__?.core?.invoke)
        try {
            localHost = await __TAURI__.core.invoke('local_host_status');
        }
        catch { } localURL = normalizeBase(config.local_url || (location.protocol.startsWith('http') ? location.origin : 'http://127.0.0.1:8787')); base = normalizeBase(config.server_url || config.directory_url || localURL); if (config.mobile) {
        touchMode = true;
        document.documentElement.classList.add('touch-input', 'native-mobile');
    } if (!serverAddress && config.server_url)
        serverAddress = config.server_url; try {
        const stored = JSON.parse(sessionStorage.getItem('abyss_session') || 'null');
        if (stored?.token && stored?.room_id) {
            session = stored;
            base = stored.base || base;
            networkMode = stored.network_mode || 'direct';
            serverConnected = true;
        }
    }
    catch { } if (session) {
        const candidate = session;
        session = null;
        try {
            const health = await api('/api/health', 'GET', null, false, candidate.base || base);
            if (!compatibleServerVersion(health.version)) {
                sessionStorage.removeItem('abyss_session');
                const mismatch = Error('Требуется сервер серии 0.7.x. Сохранённый сеанс использовал несовместимую версию ' + (health.version || 'сервера') + '.');
                mismatch.incompatible = true;
                throw mismatch;
            }
            session = candidate;
            await rating.connect(health, candidate.base || base, nickname, networkMode === 'practice');
            await pollState(true);
        }
        catch (e) {
            if (!e.incompatible)
                pendingRestore = candidate;
            serverConnected = false;
            renderDirectory();
            toast(e.incompatible ? e.message : 'Сервер недоступен. Подключитесь снова, чтобы восстановить сеанс.', true, 6000);
        }
    }
    else
        renderDirectory(); setInterval(() => { if (session)
        pollState(); }, 400); setInterval(updateTimer, 200); setInterval(() => { void publishPresence(); void pollPresence(); }, 125); setInterval(updateFinalReview, 100); setInterval(refreshRoomDirectory, 2000); setInterval(tickRoutePlanner,300); setInterval(() => { if (view === 'directory' || view === 'lobby')
        refreshLocalHost(); }, 5000); setInterval(() => probeOfficialServer(), 10000); }
    window.abyss = { get state() { return state; }, get session() { return session ? { room_id: session.room_id, player_id: session.player_id, base: session.base } : null; }, get scene() { return scene?.snapshot || null; }, get touchSelection() { return touchSelection ? { ...touchSelection } : null; }, get touchMode() { return touchMode; }, get actionLocked() { return animationLocked(); }, get canAct() { return canTakeAction(); }, get weapon() { return weapon; }, get planner() { return {...routePlanner,points:routePlanner.points.map(p=>({...p}))}; }, get viewMode() { return scene?.viewMode||'2d'; }, get targetId() { return targetId; }, get view() { return view; }, get audio() { return gameAudio.snapshot(); }, get models3d() { return window.NavalModels3D?.snapshot() || null; }, get serverStatus() { return { ...officialStatus }; }, get profile() { return { ...profile.snapshot(), draft: profileDraft ? { ...profileDraft } : null }; }, get rating() { return rating.snapshot(); }, get finalReview() { return finalReview.snapshot; }, get deployment() { return deployment?.snapshot || null; }, get localHost() { return { ...localHost }; }, get networkMode() { return networkMode; }, startLocalHost, refreshLocalHost, showRating, showProfile, closeModal, showCreateRoom, exportProfile: () => profile.export(), importProfile: raw => profile.import(raw), projectCell: (id, index) => scene?.projectCell(id, index) || null, hitTest: (x, y) => scene?.hitTest(x, y) || null, connect: connectServer, createRoom, joinRoom, api, action: sendAction, setWeapon: selectWeapon, selectWeapon, selectTarget, ready: (ready = true) => roomCommand('ready', { ready }), start: () => roomCommand('start'), shuffle: () => roomCommand('shuffle'), addBots: count => roomCommand('bots', count === undefined ? {} : { count }), removeBot: player_id => roomCommand('bots/remove', player_id ? { player_id } : {}), assignTeam: (player_id, team_id) => roomCommand('team', { player_id, team_id }), cancelPlan: () => roomCommand('plan/cancel', { planning_epoch: state?.planning?.epoch }), get multiTargets() { return multiTargets.map(t => ({ ...t })); }, get multiCount() { return multiCount; }, setMultiCount: count => changeMultiCount(count - multiCount), setFleet: layout => roomCommand('fleet', layout), refresh: () => pollState(true), showResults: () => setView('results'), showBattle: () => setView('battle'), showDirectory, showGuide, showSettings, showAllFleets: () => setView('battle'), setBase: url => { base = normalizeBase(url); }, setMuted: value => { muted = !!value; gameAudio.setMuted(muted); updateBattleHUD(); }, setAudioVolume: (channel, value) => gameAudio.setVolume(channel, value), unlockAudio: () => gameAudio.unlock() };
    boot();
})();
