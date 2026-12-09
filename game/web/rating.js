'use strict';
/* Server-local rating identity. Public match/profile exports never contain the
 * credential. Stable server IDs keep LAN and VPN addresses on one identity. */
(() => {
  const KEY = 'abyss_rating_credentials_v1';
  const LEVEL_STARTS = [100,501,751,901,1051,1201,1351,1531,1751,2001];
  class AbyssRating {
    static levelInfo(value, metadata = {}) {
      const elo = Number.isFinite(Number(value)) ? Number(value) : 1000;
      const computed = 1 + LEVEL_STARTS.slice(1).filter(start => elo >= start).length;
      const level = Number.isInteger(metadata.level) && metadata.level >= 1 && metadata.level <= 10 ? metadata.level : computed;
      const floor = Number.isFinite(metadata.level_floor) ? metadata.level_floor : LEVEL_STARTS[level - 1];
      const next = level === 10 ? null : Number.isFinite(metadata.next_level_rating) ? metadata.next_level_rating : LEVEL_STARTS[level];
      return {level, elo, floor, next, remaining: next === null ? 0 : Math.max(0, next - elo),
        progress: next === null ? 1 : Math.max(0, Math.min(1, (elo - floor) / (next - floor))),
        label: 'УРОВЕНЬ ' + level};
    }
    constructor(request, storage = localStorage) {
      this.request = request; this.storage = storage; this.serverId = null;
      this.endpoint = null; this.profile = null; this.credential = null;
      this.error = null; this.available = false; this.generation = 0;
    }
    async connect(health, endpoint, nickname, practice = false) {
      const generation = ++this.generation;
      const serverId = health.server_id || null;
      this.serverId = serverId; this.endpoint = endpoint;
      this.profile = null; this.credential = null; this.error = null;
      this.available = !practice && !!health.rating_available && !!this.serverId;
      if (!this.available) return this.snapshot();
      try {
        const raw = this.storage.getItem(KEY);
        let identities;
        try { identities = raw ? JSON.parse(raw) : {}; } catch { throw Error('Ключ рейтинга не удалось прочитать. Сохранённые данные не изменены.'); }
        if (!identities || typeof identities !== 'object' || Array.isArray(identities)) throw Error('Некорректное хранилище ключей рейтинга.');
        let credential = Object.hasOwn(identities, serverId) ? identities[serverId] : null;
        let profile;
        if (credential?.profile_id && credential?.profile_token) {
          profile = await this.request('/api/profiles/me', 'POST', {nickname}, credential.profile_token, endpoint);
        } else {
          const created = await this.request('/api/profiles', 'POST', {nickname}, false, endpoint);
          if (!created.profile_id || !created.profile_token || !created.profile) throw Error('Сервер не выдал профиль рейтинга.');
          credential = {profile_id: created.profile_id, profile_token: created.profile_token};
          if (generation !== this.generation) return this.snapshot();
          if (['__proto__','constructor','prototype'].includes(serverId)) throw Error('Некорректный идентификатор сервера.');
          identities[serverId] = credential;
          try { this.storage.setItem(KEY, JSON.stringify(identities)); }
          catch { throw Error('Ключ рейтинга не сохранён на устройстве. Проверьте доступность хранилища.'); }
          profile = created.profile;
        }
        if (generation !== this.generation) return this.snapshot();
        this.credential = credential; this.profile = profile.profile || profile;
      } catch (error) {
        if (generation !== this.generation) return this.snapshot();
        this.available = false; this.error = error.message || 'Рейтинг временно недоступен.';
      }
      return this.snapshot();
    }
    payload() { return this.available && this.credential ? {...this.credential} : {}; }
    async refresh() {
      if (!this.credential || !this.endpoint) return this.snapshot();
      const generation = this.generation;
      const response = await this.request('/api/profiles/me', 'GET', null, this.credential.profile_token, this.endpoint);
      if (generation === this.generation) this.profile = response.profile || response;
      return this.snapshot();
    }
    async leaderboard() {
      if (!this.endpoint || !this.serverId) throw Error('Сначала подключитесь к игровому серверу.');
      return this.request('/api/leaderboard', 'GET', null, false, this.endpoint);
    }
    acceptState(state) {
      if (!this.profile || state.rating?.server_id !== this.serverId) return;
      const player = state.players.find(p => p.id === state.you);
      const rating = player?.rating;
      if (!rating || rating.profile_id !== this.profile.id) return;
      this.profile = {...this.profile, nickname: player.name,
        rating: rating.value, rank: rating.rank, level: rating.level,
        level_floor: rating.level_floor, next_level_rating: rating.next_level_rating,
        games: rating.games, wins: rating.wins};
    }
    snapshot() {
      return {serverId: this.serverId, available: this.available, error: this.error,
        profile: this.profile ? {...this.profile} : null};
    }
  }
  globalThis.AbyssRating = AbyssRating;
})();
