'use strict';
/* A device-local career ledger. Only the player's authenticated projection is
 * recorded. Repeated polls, reloads and backup imports upsert the same match. */
(() => {
  const KEY = 'abyss_profile_v1';
  const DEFAULT_CURSOR_COLOR = '#61e5c4';
  const cursorColor = value => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value) ? value.toLowerCase() : DEFAULT_CURSOR_COLOR;
  const COUNTERS = ['shots', 'hits', 'damage', 'sunk', 'kills', 'radars',
    'mines_triggered', 'interceptions', 'turns', 'points_earned', 'points_spent'];
  const MAX_MATCHES = 5000;
  const copy = value => JSON.parse(JSON.stringify(value));
  const integer = value => Number.isSafeInteger(value) && value >= 0 && value <= 4294967295;
  const id = value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value);
  const timestamp = value => typeof value === 'string' && Number.isFinite(Date.parse(value));
  const resultRank = value => value === 'active' ? 0 : 1;

  function cleanStats(stats, strict = false) {
    const result = {};
    for (const key of COUNTERS) {
      const value = stats?.[key] ?? 0;
      if (!integer(value)) {
        if (strict) throw Error('В файле есть некорректные показатели матча.');
        return null;
      }
      result[key] = value;
    }
    if (result.hits > result.shots) {
      if (strict) throw Error('Число попаданий превышает число обстрелянных клеток.');
      return null;
    }
    result.accuracy = result.shots ? Math.round(result.hits / result.shots * 1000) / 10 : 0;
    return result;
  }

  function cleanRecord(record) {
    if (!record || !id(record.room_id) || !id(record.player_id)
      || record.key !== record.room_id + ':' + record.player_id
      || !['active', 'won', 'lost', 'draw'].includes(record.result)
      || !['advanced', 'classic'].includes(record.mode)
      || !['practice', 'local', 'server', 'direct'].includes(record.network_mode)
      || !integer(record.revision) || !integer(record.round)
      || !integer(record.players) || record.players < 2
      || !timestamp(record.started_at) || !timestamp(record.updated_at)
      || (record.finished_at !== null && !timestamp(record.finished_at))
      || typeof record.name !== 'string' || record.name.length > 120
      || typeof record.callsign !== 'string' || record.callsign.length > 64
      || typeof record.server !== 'string' || record.server.length > 256) {
      throw Error('Файл содержит некорректную запись матча.');
    }
    const server = new URL(record.server);
    if (!['http:', 'https:'].includes(server.protocol) || server.username || server.password) {
      throw Error('В файле указан некорректный адрес сервера.');
    }
    return {...record, server: server.origin, stats: cleanStats(record.stats, true), rating: cleanRating(record.rating), place: Number.isFinite(record.place) && record.place >= 1 ? record.place : null};
  }

  function cleanRating(value) {
    if (!value || typeof value !== 'object' || !['active','settled','pending','unranked','lobby'].includes(value.status)) return null;
    const number = v => typeof v === 'number' && Number.isFinite(v) && Math.abs(v) <= 1000000 ? v : null;
    return {status: value.status, rated: !!value.rated, before: number(value.before), after: number(value.after),
      delta: number(value.delta), rank: String(value.rank || '').slice(0,40), server_id: String(value.server_id || '').slice(0,128)};
  }

  class AbyssProfile {
    constructor(storage = localStorage) {
      this.storage = storage;
      this.error = null;
      this.blocked = false;
      this.data = {format: 'abyss-fleet-profile', version: 1,
        created_at: new Date().toISOString(), appearance: {cursor_color: DEFAULT_CURSOR_COLOR, cursor_color_set: false, use_cursor_color: false}, matches: []};
      try {
        const raw = storage.getItem(KEY);
        if (raw) this.data = this.validate(raw);
      } catch (error) {
        this.blocked = true;
        this.error = 'Не удалось прочитать профиль. Восстановите резервную копию, чтобы продолжить сохранение.';
      }
    }

    validate(raw) {
      if (typeof raw !== 'string' || raw.length > 8 * 1024 * 1024) throw Error('Резервная копия слишком большая.');
      let data;
      try { data = JSON.parse(raw); } catch { throw Error('Не удалось прочитать JSON-файл профиля.'); }
      if (data?.format !== 'abyss-fleet-profile' || data.version !== 1
        || !timestamp(data.created_at) || !Array.isArray(data.matches)
        || data.matches.length > MAX_MATCHES) throw Error('Это не поддерживаемая резервная копия ABYSS FLEET.');
      const records = new Map();
      for (const source of data.matches) {
        const record = cleanRecord(source), previous = records.get(record.key);
        if (!previous || this.newer(record, previous)) records.set(record.key, record);
      }
      // Old profiles do not distinguish a manually selected gold from the old
      // default. Preserve every valid saved color instead of guessing. New
      // profiles record whether Apply explicitly selected a color.
      const savedColor = typeof data.appearance?.cursor_color === 'string' && /^#[0-9a-f]{6}$/i.test(data.appearance.cursor_color);
      return {format: 'abyss-fleet-profile', version: 1, created_at: data.created_at, appearance: {cursor_color: cursorColor(data.appearance?.cursor_color), cursor_color_set: savedColor && data.appearance?.cursor_color_set !== false, use_cursor_color: data.appearance?.use_cursor_color === true},
        matches: [...records.values()]};
    }

    newer(candidate, previous) {
      if (resultRank(candidate.result) !== resultRank(previous.result)) {
        return resultRank(candidate.result) > resultRank(previous.result);
      }
      return candidate.revision > previous.revision
        || candidate.revision === previous.revision && Date.parse(candidate.updated_at) > Date.parse(previous.updated_at);
    }

    save(next) {
      try {
        this.storage.setItem(KEY, JSON.stringify(next));
        this.data = next;
        this.error = null;
        return true;
      } catch {
        this.error = 'Профиль не сохранён: хранилище устройства недоступно или заполнено.';
        return false;
      }
    }

    record(view, server, networkMode = 'direct') {
      if (this.blocked) return {changed: false, saved: false, error: this.error};
      if (!view || !['battle', 'finished'].includes(view.phase) || !id(view.id) || !id(view.you)) {
        return {changed: false, saved: true};
      }
      const player = view.players?.find(item => item.id === view.you && !item.bot);
      // A late spectator has no fleet in players. Eliminated players keep their
      // own entry and may receive attributed mine statistics after elimination.
      if (!player) return {changed: false, saved: true};
      const stats = cleanStats(player.stats);
      if (!stats) return {changed: false, saved: false, error: 'Сервер прислал некорректную статистику.'};
      const key = view.id + ':' + view.you;
      const previous = this.data.matches.find(item => item.key === key);
      if (previous && view.revision < previous.revision) return {changed: false, saved: true};
      const teamGame = view.format === 'teams';
      const winner = teamGame ? view.winner_team_id : view.winner_id;
      const result = view.phase === 'finished'
        ? winner === null || winner === undefined ? 'draw' : (teamGame ? winner === player.team_id : winner === view.you) ? 'won' : 'lost'
        : teamGame || player.alive ? 'active' : 'lost';
      if (previous && resultRank(previous.result) > resultRank(result)) return {changed: false, saved: true};
      const matchRating = player.rating ? cleanRating({...player.rating, status: view.rating?.status, rated: view.rating?.rated, server_id: view.rating?.server_id}) : null;
      if (previous && previous.result === result && JSON.stringify(previous.stats) === JSON.stringify(stats) && JSON.stringify(previous.rating || null) === JSON.stringify(matchRating) && (previous.place || null) === (player.place || null)
        && previous.callsign === player.name) return {changed: false, saved: true};
      if (!previous && this.data.matches.length >= MAX_MATCHES) {
        this.error = 'Достигнут предел истории в 5000 матчей. Сохраните резервную копию.';
        return {changed: false, saved: false, error: this.error};
      }
      const now = new Date().toISOString();
      const record = {key, room_id: view.id, player_id: view.you, server: new URL(server).origin,
        name: String(view.name || 'Операция').slice(0, 120), callsign: String(player.name).slice(0, 64),
        mode: view.mode, format: view.format || 'free_for_all', team_id: player.team_id ?? null, network_mode: ['practice', 'local', 'server', 'direct'].includes(networkMode) ? networkMode : 'direct',
        players: view.players.length, round: view.round, revision: view.revision,
        started_at: previous?.started_at || now, updated_at: now,
        finished_at: result === 'active' ? null : previous?.finished_at || now, result, stats, rating: matchRating, place: player.place || null};
      const next = {...this.data, matches: previous
        ? this.data.matches.map(item => item.key === key ? record : item)
        : [...this.data.matches, record]};
      const saved = this.save(next);
      return {changed: saved, saved, error: this.error};
    }

    summary(filter = 'all') {
      const selected = this.data.matches.filter(item => filter === 'all'
        || (filter === 'practice' ? item.network_mode === 'practice' : item.network_mode !== 'practice'));
      const complete = selected.filter(item => item.result !== 'active');
      const totals = Object.fromEntries(COUNTERS.map(key => [key, 0]));
      for (const match of complete) for (const key of COUNTERS) totals[key] += match.stats[key];
      totals.accuracy = totals.shots ? Math.round(totals.hits / totals.shots * 1000) / 10 : 0;
      const wins = complete.filter(item => item.result === 'won').length;
      return {...totals, matches: complete.length, wins,
        losses: complete.filter(item => item.result === 'lost').length,
        draws: complete.filter(item => item.result === 'draw').length,
        win_rate: complete.length ? Math.round(wins / complete.length * 1000) / 10 : 0,
        in_progress: selected.length - complete.length,
        history: copy([...selected].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)))};
    }

    get cursorColor() { return cursorColor(this.data.appearance?.cursor_color); }

    get useCursorColor() { return this.data.appearance?.use_cursor_color === true; }
    get ownCursorColor() { return this.useCursorColor ? this.cursorColor : DEFAULT_CURSOR_COLOR; }

    setAppearance(value) {
      if (!/^#[0-9a-f]{6}$/i.test(value.cursor_color)) throw Error('Выберите корректный цвет курсора.');
      if (this.blocked) throw Error(this.error);
      if (!this.save({...this.data, appearance: {cursor_color: cursorColor(value.cursor_color), cursor_color_set: true, use_cursor_color: value.use_cursor_color === true}})) throw Error(this.error);
      return {...this.data.appearance};
    }

    setCursorColor(value) {
      if (!/^#[0-9a-f]{6}$/i.test(value)) throw Error('Выберите корректный цвет курсора.');
      if (this.blocked) throw Error(this.error);
      if (!this.save({...this.data, appearance: {...this.data.appearance, cursor_color: cursorColor(value), cursor_color_set: true}})) throw Error(this.error);
      return this.cursorColor;
    }

    export() { return JSON.stringify({...this.data, exported_at: new Date().toISOString()}, null, 2); }

    import(raw) {
      const incoming = this.validate(raw), records = new Map(this.data.matches.map(item => [item.key, item]));
      for (const record of incoming.matches) {
        const previous = records.get(record.key);
        if (!previous || this.newer(record, previous)) records.set(record.key, record);
      }
      if (records.size > MAX_MATCHES) throw Error('Объединённая история превышает 5000 матчей.');
      const added = records.size - this.data.matches.length;
      const next = {...this.data, matches: [...records.values()]};
      if (!this.save(next)) throw Error(this.error);
      this.blocked = false;
      return {matches: records.size, added, cursor_color: incoming.appearance.cursor_color, use_cursor_color: incoming.appearance.use_cursor_color};
    }

    snapshot() { return {version: 1, cursor_color: this.cursorColor, use_cursor_color: this.useCursorColor, saved: !this.error, error: this.error, ...this.summary()}; }
  }
  globalThis.AbyssProfile = AbyssProfile;
})();
