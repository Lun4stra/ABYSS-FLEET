//! Authoritative match host and operator-managed server directory.
//!
//! Authentication tokens never occur in GameView. The core is the only module
//! allowed to inspect ships; every HTTP view is projected for its bearer owner.
pub mod local_host;
pub mod rating;
mod action_timing;
mod presence;

use abyss_core::{Action, BattleFormat, Game, GameView, Mode, Phase};
use axum::{
    body::Body,
    extract::{rejection::JsonRejection, ConnectInfo, DefaultBodyLimit, Path, Request, State},
    http::{header, HeaderMap, HeaderValue, Method, StatusCode},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use include_dir::{include_dir, Dir};
use rand::{rngs::OsRng, RngCore};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    collections::{HashMap, HashSet},
    env, fs,
    net::SocketAddr,
    path::PathBuf,
    sync::{Arc, Mutex},
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use tokio::time::Instant;
use tower_http::cors::{Any, CorsLayer};

static WEB: Dir<'_> = include_dir!("$CARGO_MANIFEST_DIR/../../web");
const VERSION: &str = env!("CARGO_PKG_VERSION");
const MAX_JSON_BYTES: usize = 32 * 1024;
const CONNECTION_STALE_AFTER: Duration = Duration::from_secs(15);
const LATENCY_REPORT_INTERVAL: Duration = Duration::from_secs(4);
const FINISHED_IDLE_AFTER: Duration = Duration::from_secs(120);

#[derive(Clone, Debug)]
pub struct Config {
    pub bind: SocketAddr,
    pub public_url: String,
    pub server_name: String,
    pub region: String,
    pub max_players: usize,
    pub max_spectators: usize,
    pub max_rooms: usize,
    pub turn_seconds: u64,
    pub bot_delay_ms: u64,
    /// A JSON array of operator-managed remote entries. No public registration.
    pub directory: Vec<Value>,
    /// Empty allows all origins, with no cookie credentials. Bearer still required.
    pub cors_origins: Vec<String>,
    pub room_idle_seconds: u64,
    /// Persistent server-local profiles. None isolates tests and practice.
    pub rating_file: Option<PathBuf>,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            bind: "127.0.0.1:8787".parse().unwrap(),
            public_url: String::new(),
            server_name: "ABYSS • LOCAL COMMAND".into(),
            region: "LOCAL".into(),
            max_players: 64,
            max_spectators: 128,
            max_rooms: 128,
            turn_seconds: 45,
            bot_delay_ms: 500,
            directory: Vec::new(),
            cors_origins: Vec::new(),
            room_idle_seconds: 21600,
            rating_file: None,
        }
    }
}
impl Config {
    pub fn from_env() -> Result<Self, String> {
        let mut c = Self::default();
        if let Ok(value) = env::var("BIND_ADDR") {
            c.bind = value
                .parse()
                .map_err(|_| "BIND_ADDR must be an IP:port".to_owned())?;
        }
        if let Ok(value) = env::var("PUBLIC_URL") {
            if !value.is_empty() && !value.starts_with("https://") && !value.starts_with("http://")
            {
                return Err("PUBLIC_URL must start with https:// or http://".into());
            }
            c.public_url = value.trim_end_matches('/').into();
        }
        c.server_name = env::var("SERVER_NAME").unwrap_or(c.server_name);
        c.region = env::var("SERVER_REGION").unwrap_or(c.region);
        c.max_players = env_number("MAX_PLAYERS", c.max_players as u64, 2)? as usize;
        c.max_spectators = env_number("MAX_SPECTATORS", c.max_spectators as u64, 0)? as usize;
        c.max_rooms = env_number("MAX_ROOMS", c.max_rooms as u64, 1)? as usize;
        c.turn_seconds = env_number("TURN_SECONDS", c.turn_seconds, 5)?;
        c.bot_delay_ms = env_number("BOT_DELAY_MS", c.bot_delay_ms, 30)?;
        c.room_idle_seconds = env_number("ROOM_IDLE_SECONDS", c.room_idle_seconds, 60)?;
        c.rating_file = Some(env::var_os("RATING_FILE").map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("data/ratings.json")));
        if let Ok(value) = env::var("CORS_ORIGINS") {
            c.cors_origins = value
                .split(',')
                .map(str::trim)
                .filter(|x| !x.is_empty())
                .map(str::to_owned)
                .collect();
        }
        if let Ok(path) = env::var("DIRECTORY_FILE") {
            let raw = fs::read_to_string(path).map_err(|e| format!("DIRECTORY_FILE: {e}"))?;
            let parsed: Value =
                serde_json::from_str(&raw).map_err(|e| format!("DIRECTORY_FILE JSON: {e}"))?;
            c.directory = parsed
                .as_array()
                .cloned()
                .or_else(|| parsed.get("servers").and_then(Value::as_array).cloned())
                .ok_or("DIRECTORY_FILE must be an array or {servers:[...]}".to_owned())?;
            for entry in &c.directory {
                let url = entry.get("url").and_then(Value::as_str).unwrap_or("");
                if !(url.starts_with("https://") || url.starts_with("http://")) {
                    return Err("Each directory entry needs an http(s) URL".into());
                }
            }
        }
        Ok(c)
    }
}
fn env_number(key: &str, fallback: u64, minimum: u64) -> Result<u64, String> {
    let value = match env::var(key) {
        Ok(s) => s.parse().map_err(|_| format!("{key} must be an integer"))?,
        Err(_) => fallback,
    };
    if value < minimum {
        return Err(format!("{key} must be >= {minimum}"));
    }
    Ok(value)
}

#[derive(Clone)]
struct Shared {
    hub: Arc<Mutex<Hub>>,
    config: Arc<Config>,
}
struct Hub {
    rooms: HashMap<String, Room>,
    buckets: HashMap<String, Bucket>,
    ratings: rating::RatingStore,
}
struct Room {
    game: Game,
    sessions: HashMap<String, String>,
    connections: HashMap<String, Connection>,
    deadline: Instant,
    next_bot: Instant,
    last_seen: Instant,
    created: Instant,
    created_at_ms: u64,
    pending_action: Option<PendingAction>,
    animations: HashMap<u64, action_timing::Animation>,
    /// Profile associations are private; only safe public projections leave Hub.
    profiles: HashMap<String, String>,
    appearances: HashMap<String, String>,
    intents: HashMap<String, presence::Presence>,
    rating: RoomRating,
    finished_at_ms: Option<u64>,
}
struct PendingAction {
    action_id: u64,
    actor_id: String,
    actor_index: usize,
    actor_round: u32,
    actor_team_id: Option<u8>,
    actor_ids: Vec<String>,
    started_at_ms: u64,
    ends_at_ms: u64,
    deadline: Instant,
}
impl Room {
    fn time_ms(&self, now: Instant) -> u64 {
        self.created_at_ms.saturating_add(now.saturating_duration_since(self.created).as_millis() as u64)
    }
    fn unlock_action(&mut self, now: Instant) {
        if self.pending_action.as_ref().is_some_and(|pending| now >= pending.deadline) {
            self.pending_action = None;
        }
    }
}
#[derive(Default)]
struct RoomRating {
    /// Frozen at battle start, so an unranked battle cannot turn ranked later.
    started: bool,
    rated: bool,
    reason: Option<String>,
    entrants: Vec<rating::Entrant>,
    result: Option<rating::MatchResult>,
    retry_after: Option<Instant>,
}
/// Ephemeral UI telemetry. It never changes authoritative game revisions,
/// events, turn deadlines or the private board projection.
struct Connection {
    last_seen: Instant,
    ping_ms: Option<u32>,
    reported_at: Option<Instant>,
}
impl Connection {
    fn new(now: Instant) -> Self {
        Self {
            last_seen: now,
            ping_ms: None,
            reported_at: None,
        }
    }

    fn projection(&self, now: Instant) -> (Option<u32>, bool) {
        let connected = now.saturating_duration_since(self.last_seen) < CONNECTION_STALE_AFTER;
        let recent = self
            .reported_at
            .is_some_and(|at| now.saturating_duration_since(at) < CONNECTION_STALE_AFTER);
        (
            if connected && recent {
                self.ping_ms
            } else {
                None
            },
            connected,
        )
    }
}
struct Bucket {
    tokens: f32,
    updated: Instant,
    capacity: f32,
}

#[derive(Debug)]
struct ApiError(StatusCode, String);
impl ApiError {
    fn bad(message: impl Into<String>) -> Self {
        Self(StatusCode::BAD_REQUEST, message.into())
    }
    fn unauthorized() -> Self {
        Self(
            StatusCode::UNAUTHORIZED,
            "Сеанс не найден. Войдите в комнату заново.".into(),
        )
    }
    fn missing() -> Self {
        Self(
            StatusCode::NOT_FOUND,
            "Комната не найдена или уже закрыта.".into(),
        )
    }
    fn internal() -> Self {
        Self(
            StatusCode::INTERNAL_SERVER_ERROR,
            "Внутренняя ошибка сервера.".into(),
        )
    }
    fn animation_pending() -> Self {
        Self(StatusCode::CONFLICT, "Дождитесь завершения текущей атаки.".into())
    }
}
impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let body = if self.0 == StatusCode::CONFLICT {
            json!({"error":self.1,"code":"animation_in_progress"})
        } else { json!({"error":self.1}) };
        (self.0, Json(body)).into_response()
    }
}
type ApiResult<T> = Result<Json<T>, ApiError>;
fn parse_json<T>(body: Result<Json<T>, JsonRejection>) -> Result<T, ApiError> {
    body.map(|Json(v)| v)
        .map_err(|e| ApiError::bad(format!("Некорректный JSON: {e}")))
}
fn token(headers: &HeaderMap) -> Result<&str, ApiError> {
    headers
        .get(header::AUTHORIZATION)
        .and_then(|h| h.to_str().ok())
        .and_then(|h| h.strip_prefix("Bearer "))
        .filter(|t| t.len() == 64)
        .ok_or_else(ApiError::unauthorized)
}
fn authenticate(room: &Room, headers: &HeaderMap) -> Result<String, ApiError> {
    room.sessions
        .get(token(headers)?)
        .cloned()
        .ok_or_else(ApiError::unauthorized)
}
fn authenticate_player(room: &Room, headers: &HeaderMap) -> Result<String, ApiError> {
    let id = authenticate(room, headers)?;
    if room.game.is_spectator(&id) {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Наблюдатели смотрят бой, но не могут управлять флотом.".into(),
        ));
    }
    Ok(id)
}
fn random_id(bytes: usize) -> String {
    let mut buffer = vec![0u8; bytes];
    OsRng.fill_bytes(&mut buffer);
    buffer.iter().map(|b| format!("{b:02x}")).collect()
}
fn text_field(s: &str, label: &str, max_chars: usize) -> Result<String, ApiError> {
    let s = s.trim();
    if s.is_empty() || s.chars().count() > max_chars || s.chars().any(|c| c.is_control()) {
        return Err(ApiError::bad(format!(
            "{label}: от 1 до {max_chars} символов, без управляющих символов."
        )));
    }
    Ok(s.into())
}
fn milliseconds() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}
fn rating_eligibility(room: &Room, ratings: &rating::RatingStore) -> Result<Vec<rating::Entrant>, String> {
    if !ratings.available() { return Err("Хранилище рейтинга недоступно".into()); }
    let players = room.game.view(room.game.host_id()).players;
    if players.len() < 2 { return Err("Для рейтинга нужны хотя бы два игрока".into()); }
    if players.iter().any(|player| player.bot) { return Err("Матчи с ботами проходят без рейтинга".into()); }
    if room.game.format() == BattleFormat::Teams {
        let first = players.iter().filter(|player| player.team_id == Some(1)).count();
        let second = players.iter().filter(|player| player.team_id == Some(2)).count();
        if first == 0 || first != second { return Err("Командный рейтинг доступен при равном составе двух команд".into()); }
    }
    let mut identities = HashSet::new();
    let mut entrants = Vec::new();
    for player in players {
        let profile_id = room.profiles.get(&player.id).ok_or("У одного из игроков нет рейтингового профиля")?;
        if !identities.insert(profile_id) { return Err("Один профиль не может занимать несколько мест в рейтинговом матче".into()); }
        let profile = ratings.profile(profile_id).ok_or("Рейтинговый профиль не найден")?;
        entrants.push(rating::Entrant { player_id: player.id, profile_id: profile_id.clone(), before: profile.rating, place: 0 });
    }
    Ok(entrants)
}
fn settle_finished(room: &mut Room, ratings: &mut rating::RatingStore) {
    if room.game.phase() != Phase::Finished || room.pending_action.is_some() { return; }
    if room.finished_at_ms.is_none() {
        room.finished_at_ms = Some(room.time_ms(Instant::now()));
    }
    if !room.rating.rated || room.rating.result.is_some()
        || room.rating.retry_after.is_some_and(|at| Instant::now() < at) { return; }
    let view = room.game.view(room.game.host_id());
    let mut entrants = room.rating.entrants.clone();
    for entrant in &mut entrants {
        entrant.place = view.players.iter().find(|player| player.id == entrant.player_id)
            .and_then(|player| player.place).unwrap_or(view.players.len());
    }
    let settled = if view.format == BattleFormat::Teams {
        let teams: HashMap<_, _> = view.players.iter().filter_map(|player|
            player.team_id.map(|team| (player.id.clone(), team))).collect();
        ratings.settle_teams(&view.id, &entrants, &teams, view.winner_team_id)
    } else { ratings.settle(&view.id, &entrants) };
    match settled {
        Ok(result) => {
            room.rating.result = Some(result);
            room.rating.reason = None;
            room.rating.retry_after = None;
        }
        Err(error) => {
            eprintln!("Rating result pending for {}: {error}", view.id);
            room.rating.reason = Some("Результат ожидает сохранения на сервере. Повторяем запись рейтинга.".into());
            room.rating.retry_after = Some(Instant::now() + Duration::from_secs(5));
        }
    }
}
fn project(hub: &mut Hub, room_id: &str, player_id: &str) -> Result<Value, ApiError> {
    let Hub { rooms, ratings, .. } = hub;
    let room = rooms.get_mut(room_id).ok_or_else(ApiError::missing)?;
    room.unlock_action(Instant::now());
    settle_finished(room, ratings);
    Ok(view(room, player_id, ratings))
}
fn view(room: &mut Room, player_id: &str, ratings: &rating::RatingStore) -> Value {
    let now = Instant::now();
    room.unlock_action(now);
    let server_time_ms = room.time_ms(now);
    room.connections
        .entry(player_id.to_owned())
        .or_insert_with(|| Connection::new(now))
        .last_seen = now;
    let mut result = room.game.view(player_id);
    result.turn_deadline_ms = if room.game.phase() == Phase::Battle && room.pending_action.is_none() {
        room.time_ms(room.deadline)
    } else {
        0
    };
    if let Some(pending) = &room.pending_action {
        result.current_player_id = Some(pending.actor_id.clone());
        result.turn_index = pending.actor_index;
        result.round = pending.actor_round;
        if result.phase == Phase::Finished {
            // The final attack is still being presented. Do not expose final
            // geometry or announce the winner before the same public deadline.
            result.phase = Phase::Battle;
            result.reveal_all = false;
            result.winner_id = None;
            result.events.retain(|event| event.kind != "victory");
            for player in &mut result.players {
                player.place = None;
                let own = (player.id == player_id && result.role == "player") || player.allied;
                if !own {
                    player.board.ships.retain(|ship| ship.sunk);
                    for cell in &mut player.board.cells {
                        if cell == "ship" { *cell = "unknown".into(); }
                    }
                }
            }
        }
    }
    let public_animations: HashMap<_, _> = result.events.iter().filter_map(|event| {
        room.animations.get(&event.id).map(|animation| (event.id, animation.projection(event)))
    }).collect();
    let mut result = json!(result);
    if let Some(pending) = &room.pending_action {
        result["current_team_id"] = json!(pending.actor_team_id);
        result["winner_team_id"] = Value::Null;
        if let Some(planning) = result.get_mut("planning").filter(|p| p.is_object()) {
            planning["active"] = json!(false);
            planning["plans"] = json!([]);
        }
    }
    result["team_intents"] = presence::project(room, player_id, now);
    result["server_time_ms"] = json!(server_time_ms);
    result["pending_action"] = room.pending_action.as_ref().map_or(Value::Null, |pending| {
        json!({"action_id":pending.action_id,"actor_id":pending.actor_id,"actor_ids":pending.actor_ids,"team_id":pending.actor_team_id,
            "started_at_ms":pending.started_at_ms,"ends_at_ms":pending.ends_at_ms})
    });
    if let Some(events) = result["events"].as_array_mut() {
        for event in events {
            if let Some(animation) = event["id"].as_u64().and_then(|id| public_animations.get(&id)) {
                event["animation"] = json!(animation);
            }
        }
    }
    if let Some(players) = result["players"].as_array_mut() {
        for player in players {
            let bot = player["bot"].as_bool().unwrap_or(false);
            let id = player["id"].as_str().unwrap_or_default().to_owned();
            let (ping_ms, connected) = if bot {
                (None, true)
            } else {
                room.connections
                    .get(&id)
                    .map(|c| c.projection(now))
                    .unwrap_or((None, false))
            };
            player["ping_ms"] = json!(ping_ms);
            player["cursor_color"] = json!(room.appearances.get(&id).map(String::as_str).unwrap_or(presence::DEFAULT_COLOR));
            player["connected"] = json!(connected);
            player["connection_status"] = json!(if bot {
                "server"
            } else if connected {
                "online"
            } else {
                "offline"
            });
            player["rating"] = room.profiles.get(&id).and_then(|profile_id| ratings.profile(profile_id)).map_or(Value::Null, |profile| {
                let before = room.rating.entrants.iter().find(|entrant| entrant.player_id == id).map(|entrant| entrant.before);
                let settled = room.rating.result.as_ref().and_then(|result| result.players.iter().find(|entry| entry.player_id == id));
                let value = settled.map(|entry| entry.after).unwrap_or(profile.rating);
                json!({"profile_id":profile.id,"value":value,"rank":rating::rank(value),
                    "level":rating::level(value),"level_floor":rating::level_floor(value),
                    "next_level_rating":rating::next_level_rating(value),
                    "games":settled.map(|entry| entry.games).unwrap_or(profile.games),
                    "wins":settled.map(|entry| entry.wins).unwrap_or(profile.wins),
                    "before":before,"after":settled.map(|entry| entry.after),"delta":settled.map(|entry| entry.delta)})
            });
        }
    }
    let (rated, reason) = if room.rating.started {
        (room.rating.rated, room.rating.reason.clone())
    } else {
        match rating_eligibility(room, ratings) { Ok(_) => (true, None), Err(reason) => (false, Some(reason)) }
    };
    let status = if result["phase"] == "lobby" { "lobby" }
        else if !rated { "unranked" }
        else if room.rating.result.is_some() { "settled" }
        else if result["phase"] == "finished" { "pending" }
        else { "active" };
    result["rating"] = json!({"rated":rated,"status":status,"reason":reason,
        "server_id":ratings.server_id(),"initial_rating":rating::INITIAL_RATING,"k_factor":rating::K_FACTOR});
    result["finished_at_ms"] = json!(room.finished_at_ms);
    result["reveal_duration_ms"] = json!(10_000);
    result
}
fn reset_clock(room: &mut Room, config: &Config) {
    reset_clock_at(room, config, Instant::now());
}
fn reset_clock_at(room: &mut Room, config: &Config, now: Instant) {
    let start = room.pending_action.as_ref().map(|pending| pending.deadline).unwrap_or(now);
    room.deadline = start + Duration::from_secs(config.turn_seconds);
    room.next_bot = start + Duration::from_millis(config.bot_delay_ms);
}
fn finish_action(room: &mut Room, before: &GameView, player: &str, config: &Config, now: Instant, resolved: bool) {
    if !resolved {
        // A plan/preview is not a new turn. Keep the original planning budget.
        room.next_bot = now + Duration::from_millis(config.bot_delay_ms);
        return;
    }
    let previous_event = before.events.last().map(|event| event.id).unwrap_or(0);
    // A departing member no longer has team visibility. Build private effect
    // clocks from a remaining authenticated ally, then filter per viewer below.
    let projection_id = if before.format == BattleFormat::Teams {
        before.players.iter().find(|p| p.team_id == before.current_team_id
            && (p.bot || room.sessions.values().any(|id| id == &p.id)))
            .map(|p| p.id.as_str()).unwrap_or(player)
    } else { player };
    let after = room.game.view(projection_id);
    let started_at_ms = room.time_ms(now);
    let events: Vec<_> = after.events.iter().filter(|event| event.id > previous_event).cloned().collect();
    let animations = action_timing::build(&events, after.revision, started_at_ms);
    if let Some(ends_at_ms) = animations.values().map(|animation| animation.ends_at_ms).max() {
        if ends_at_ms > started_at_ms {
            let mut actor_ids: Vec<String> = Vec::new();
            for event in &events {
                if !event.actor_id.is_empty() && animations.contains_key(&event.id) && !actor_ids.contains(&event.actor_id) {
                    actor_ids.push(event.actor_id.clone());
                }
            }
            room.pending_action = Some(PendingAction {
                action_id: after.revision, actor_id: before.current_player_id.clone().unwrap_or_else(|| player.into()),
                actor_index: before.turn_index, actor_round: before.round, actor_team_id: before.current_team_id,
                actor_ids, started_at_ms, ends_at_ms,
                deadline: room.created + Duration::from_millis(ends_at_ms.saturating_sub(room.created_at_ms)),
            });
        }
    }
    room.animations.extend(animations);
    let retained: HashSet<_> = after.events.iter().map(|event| event.id).collect();
    room.animations.retain(|id, _| retained.contains(id));
    for intent in room.intents.values_mut() { intent.clear_aim(); }
    reset_clock_at(room, config, now);
}
fn accept_action(room: &mut Room, player: &str, action: Action, config: &Config, now: Instant)
    -> Result<(), ApiError>
{
    room.unlock_action(now);
    if room.pending_action.is_some() { return Err(ApiError::animation_pending()); }
    let before = room.game.view(player);
    let resolved = if room.game.format() == BattleFormat::Teams {
        room.game.submit_plan(player, action, None).map_err(core_error)?
    } else {
        room.game.act(player, action).map_err(core_error)?;
        true
    };
    finish_action(room, &before, player, config, now, resolved);
    Ok(())
}
fn accept_timeout(room: &mut Room, config: &Config, now: Instant) {
    let actor = room.game.current_player_id().unwrap_or(room.game.host_id()).to_owned();
    let before = room.game.view(&actor);
    if room.game.timeout_turn().is_ok() { finish_action(room, &before, &actor, config, now, true); }
}

fn core_error(message: String) -> ApiError {
    ApiError::bad(message)
}

/// Construct the app inside a Tokio runtime. Static UI is embedded in the binary.
pub fn application(config: Config) -> Router {
    let ratings = rating::RatingStore::open(config.rating_file.clone()).unwrap_or_else(|error| {
        eprintln!("Rating storage unavailable: {error}");
        rating::RatingStore::disabled(error)
    });
    let shared = Shared {
        hub: Arc::new(Mutex::new(Hub {
            rooms: HashMap::new(),
            buckets: HashMap::new(),
            ratings,
        })),
        config: Arc::new(config),
    };
    let mut cors = CorsLayer::new()
        .allow_methods([Method::GET, Method::POST, Method::OPTIONS])
        .allow_headers([header::AUTHORIZATION, header::CONTENT_TYPE]);
    if shared.config.cors_origins.is_empty() {
        cors = cors.allow_origin(Any);
    } else {
        let allowed: Vec<HeaderValue> = shared
            .config
            .cors_origins
            .iter()
            .filter_map(|s| s.parse().ok())
            .collect();
        cors = cors.allow_origin(allowed);
    }
    tokio::spawn(tick(shared.clone()));
    Router::new()
        .route("/api/health", get(health))
        .route("/api/profiles", post(create_profile))
        .route("/api/profiles/me", get(my_profile).post(rename_profile))
        .route("/api/leaderboard", get(leaderboard))
        .route("/api/servers", get(servers))
        .route("/api/rooms", get(rooms).post(create_room))
        .route("/api/rooms/{id}/join", post(join))
        .route("/api/rooms/{id}/state", get(state))
        .route("/api/rooms/{id}/latency", post(latency))
        .route("/api/rooms/{id}/action", post(action))
        .route("/api/rooms/{id}/plan", post(plan))
        .route("/api/rooms/{id}/plan/cancel", post(cancel_plan))
        .route("/api/rooms/{id}/presence", get(presence::read).post(presence::update))
        .route("/api/rooms/{id}/appearance", post(presence::appearance))
        .route("/api/rooms/{id}/team", post(team))
        .route("/api/rooms/{id}/start", post(start))
        .route("/api/rooms/{id}/bots", post(bots))
        .route("/api/rooms/{id}/bots/remove", post(remove_bot))
        .route("/api/rooms/{id}/ready", post(ready))
        .route("/api/rooms/{id}/shuffle", post(shuffle))
        .route("/api/rooms/{id}/fleet", post(fleet))
        .route("/api/rooms/{id}/leave", post(leave))
        .fallback(static_asset)
        .method_not_allowed_fallback(|| async {
            ApiError(
                StatusCode::METHOD_NOT_ALLOWED,
                "Метод API не поддерживается.".into(),
            )
        })
        .layer(DefaultBodyLimit::max(MAX_JSON_BYTES))
        .layer(middleware::from_fn_with_state(shared.clone(), guard))
        .layer(cors)
        .with_state(shared)
}

pub async fn run_from_env() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let config = Config::from_env().map_err(std::io::Error::other)?;
    let listener = tokio::net::TcpListener::bind(config.bind).await?;
    println!("ABYSS FLEET {VERSION} · http://{}", listener.local_addr()?);
    println!(
        "Player cap: {} (MAX_PLAYERS), turn: {}s, rooms: {}",
        config.max_players, config.turn_seconds, config.max_rooms
    );
    axum::serve(
        listener,
        application(config).into_make_service_with_connect_info::<SocketAddr>(),
    )
    .with_graceful_shutdown(shutdown_signal())
    .await?;
    Ok(())
}
async fn shutdown_signal() {
    #[cfg(unix)]
    {
        let mut terminate =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
                .expect("SIGTERM handler");
        tokio::select! { _ = tokio::signal::ctrl_c() => {}, _ = terminate.recv() => {} }
    }
    #[cfg(not(unix))]
    {
        let _ = tokio::signal::ctrl_c().await;
    }
}

async fn guard(State(shared): State<Shared>, req: Request, next: Next) -> Response {
    let is_api = req.uri().path().starts_with("/api/");
    if is_api && req.method() != Method::OPTIONS {
        let is_read = req.method() == Method::GET;
        let is_presence = req.uri().path().ends_with("/presence");
        let proposed_token = token(req.headers()).ok().map(str::to_owned);
        let requested_room = req
            .uri()
            .path()
            .strip_prefix("/api/rooms/")
            .and_then(|suffix| suffix.split_once('/'))
            .filter(|(_, endpoint)| *endpoint != "join")
            .map(|(id, _)| id.to_owned());
        let fallback_identity = req
            .extensions()
            .get::<ConnectInfo<SocketAddr>>()
            .map(|c| c.0.ip().to_string())
            .unwrap_or_else(|| "embedded".into());
        let capacity = if is_presence { 20.0 } else if is_read { 40.0 } else { 12.0 };
        let refill = if is_presence { 12.0 } else if is_read { 10.0 } else { 4.0 };
        let now = Instant::now();
        let allowed = match shared.hub.lock() {
            Ok(mut hub) => {
                // An arbitrary Authorization header must never create a fresh bucket.
                // Only a token verified for this room gets a per-session quota.
                let verified = requested_room
                    .as_ref()
                    .and_then(|id| hub.rooms.get(id))
                    .and_then(|room| {
                        proposed_token
                            .as_ref()
                            .filter(|token| room.sessions.contains_key(token.as_str()))
                    });
                let profile_identity = proposed_token.as_ref().and_then(|token| hub.ratings.authenticate_token(token));
                let identity = verified.map(String::as_str).or(profile_identity.as_deref()).unwrap_or(&fallback_identity);
                let key = format!("{}:{identity}", if is_presence && is_read { "presence-read" } else if is_presence { "presence-write" } else if is_read { "read" } else { "write" });
                // Bound unauthenticated/changing-token memory usage.
                if hub.buckets.len() > 32768 && !hub.buckets.contains_key(&key) {
                    false
                } else {
                    let bucket = hub.buckets.entry(key).or_insert(Bucket {
                        tokens: capacity,
                        updated: now,
                        capacity,
                    });
                    bucket.tokens = (bucket.tokens
                        + now.duration_since(bucket.updated).as_secs_f32() * refill)
                        .min(bucket.capacity);
                    bucket.updated = now;
                    if bucket.tokens >= 1.0 {
                        bucket.tokens -= 1.0;
                        true
                    } else {
                        false
                    }
                }
            }
            Err(_) => return ApiError::internal().into_response(),
        };
        if !allowed {
            let mut response = ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "Слишком много запросов. Подождите секунду.".into(),
            )
            .into_response();
            response
                .headers_mut()
                .insert(header::RETRY_AFTER, HeaderValue::from_static("1"));
            return response;
        }
    }
    let mut response = next.run(req).await;
    if is_api {
        response
            .headers_mut()
            .insert(header::CACHE_CONTROL, HeaderValue::from_static("no-store"));
    }
    response.headers_mut().insert(
        header::X_CONTENT_TYPE_OPTIONS,
        HeaderValue::from_static("nosniff"),
    );
    response.headers_mut().insert(
        header::REFERRER_POLICY,
        HeaderValue::from_static("no-referrer"),
    );
    response
}

async fn health(State(shared): State<Shared>) -> ApiResult<Value> {
    let hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    Ok(Json(json!({"ok":true,"version":VERSION,"engine":"rust","server_id":hub.ratings.server_id(),
        "rating_available":hub.ratings.available(),"rating_persistent":hub.ratings.persistent()})))
}
fn rating_unavailable() -> ApiError {
    ApiError(StatusCode::SERVICE_UNAVAILABLE, "Хранилище рейтинга недоступно. Обычная игра остаётся доступной.".into())
}
fn authenticated_profile(headers: &HeaderMap, ratings: &rating::RatingStore) -> Result<String, ApiError> {
    if !ratings.available() { return Err(rating_unavailable()); }
    ratings.authenticate_token(token(headers)?).ok_or_else(|| ApiError(StatusCode::UNAUTHORIZED,
        "Рейтинговый профиль не найден или ключ профиля неверен.".into()))
}
fn associated_profile(id: Option<&str>, secret: Option<&str>, ratings: &rating::RatingStore) -> Result<Option<String>, ApiError> {
    match (id, secret) {
        (None, None) => Ok(None),
        (Some(id), Some(secret)) => {
            if !ratings.available() { return Err(rating_unavailable()); }
            if ratings.authenticate(id, secret) { Ok(Some(id.into())) }
            else { Err(ApiError(StatusCode::UNAUTHORIZED, "Ключ рейтингового профиля неверен.".into())) }
        }
        _ => Err(ApiError::bad("Для рейтингового профиля нужны profile_id и profile_token вместе.")),
    }
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ProfileName { nickname: String }
async fn create_profile(State(shared): State<Shared>, body: Result<Json<ProfileName>, JsonRejection>) -> ApiResult<Value> {
    let nickname = text_field(&parse_json(body)?.nickname, "Позывной", 24)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let (profile, secret) = hub.ratings.create(nickname).map_err(|error| { eprintln!("Create rating profile: {error}"); rating_unavailable() })?;
    Ok(Json(json!({"server_id":hub.ratings.server_id(),"profile_id":profile.id,"profile_token":secret,"profile":profile})))
}
async fn my_profile(State(shared): State<Shared>, headers: HeaderMap) -> ApiResult<Value> {
    let hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let id = authenticated_profile(&headers, &hub.ratings)?;
    Ok(Json(json!({"server_id":hub.ratings.server_id(),"scope":"server","profile":hub.ratings.profile(&id)})))
}
async fn rename_profile(State(shared): State<Shared>, headers: HeaderMap, body: Result<Json<ProfileName>, JsonRejection>) -> ApiResult<Value> {
    let nickname = text_field(&parse_json(body)?.nickname, "Позывной", 24)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let id = authenticated_profile(&headers, &hub.ratings)?;
    let profile = hub.ratings.rename(&id, nickname).map_err(|error| { eprintln!("Rename rating profile: {error}"); rating_unavailable() })?;
    Ok(Json(json!({"server_id":hub.ratings.server_id(),"scope":"server","profile":profile})))
}
async fn leaderboard(State(shared): State<Shared>) -> ApiResult<Value> {
    let hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    if !hub.ratings.available() { return Err(rating_unavailable()); }
    Ok(Json(json!({"server_id":hub.ratings.server_id(),"scope":"server","initial_rating":rating::INITIAL_RATING,
        "k_factor":rating::K_FACTOR,"players":hub.ratings.leaderboard()})))
}
async fn servers(State(shared): State<Shared>) -> ApiResult<Value> {
    let hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let available: Vec<_> = hub.rooms.values().filter(|room| room.game.phase() != Phase::Finished).collect();
    let player_count: usize = available.iter().map(|r| r.game.player_count()).sum();
    let spectator_count: usize = available.iter().map(|r| r.game.spectator_count()).sum();
    let mut list = vec![json!({
        "id":"local", "name":shared.config.server_name, "region":shared.config.region,
        "url": shared.config.public_url, "online":true, "rooms":available.len(),
        "players":player_count, "spectators":spectator_count, "description":"Авторитетный сервер · общий каталог · свободный бой",
        "max_players":shared.config.max_players,"max_spectators":shared.config.max_spectators
    })];
    list.extend(shared.config.directory.clone());
    Ok(Json(json!({"servers":list})))
}
async fn rooms(State(shared): State<Shared>) -> ApiResult<Value> {
    let hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let mut list: Vec<_> = hub.rooms.iter().filter(|(_, room)| room.game.phase() != Phase::Finished).collect();
    list.sort_by_key(|(_, room)| std::cmp::Reverse(room.created));
    let entries: Vec<_> = list
        .into_iter()
        .map(|(id, r)| {
            json!({
                "id":id,"name":r.game.name(),"mode":r.game.mode(),"format":r.game.format(),"phase":r.game.phase(),
                "players":r.game.player_count(),"spectators":r.game.spectator_count(),"max_players":shared.config.max_players,"max_spectators":shared.config.max_spectators
            })
        })
        .collect();
    Ok(Json(json!({"rooms":entries})))
}
#[derive(Deserialize)]
struct CreateRoom {
    name: String,
    nickname: String,
    mode: Mode,
    #[serde(default)]
    format: BattleFormat,
    #[serde(default)]
    cursor_color: Option<String>,
    #[serde(default)]
    bots: usize,
    #[serde(default)]
    profile_id: Option<String>,
    #[serde(default)]
    profile_token: Option<String>,
}
async fn create_room(
    State(shared): State<Shared>,
    body: Result<Json<CreateRoom>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let name = text_field(&request.name, "Название комнаты", 60)?;
    let nickname = text_field(&request.nickname, "Позывной", 24)?;
    let cursor_color = presence::color(request.cursor_color.as_deref().unwrap_or(presence::DEFAULT_COLOR))?;
    if request.bots >= shared.config.max_players {
        return Err(ApiError::bad("Слишком много ботов для выбранного сервера."));
    }
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let profile = associated_profile(request.profile_id.as_deref(), request.profile_token.as_deref(), &hub.ratings)?;
    if hub.rooms.len() >= shared.config.max_rooms {
        return Err(ApiError(
            StatusCode::SERVICE_UNAVAILABLE,
            "На сервере достигнут лимит комнат.".into(),
        ));
    }
    let room_id = random_id(8);
    let player_id = random_id(8);
    let session = random_id(32);
    let mut game = Game::new(room_id.clone(), name, request.mode, OsRng.next_u64());
    game.set_format(request.format).map_err(core_error)?;
    game.add_player(player_id.clone(), nickname, false)
        .map_err(core_error)?;
    append_bots(&mut game, request.bots)?;
    let now = Instant::now();
    hub.rooms.insert(
        room_id.clone(),
        Room {
            game,
            sessions: HashMap::from([(session.clone(), player_id.clone())]),
            connections: HashMap::from([(player_id.clone(), Connection::new(now))]),
            deadline: now + Duration::from_secs(shared.config.turn_seconds),
            next_bot: now + Duration::from_millis(shared.config.bot_delay_ms),
            last_seen: now,
            created: now,
            created_at_ms: milliseconds(),
            pending_action: None,
            animations: HashMap::new(),
            profiles: profile.map(|profile| HashMap::from([(player_id.clone(), profile)])).unwrap_or_default(),
            appearances: HashMap::from([(player_id.clone(), cursor_color)]),
            intents: HashMap::new(),
            rating: RoomRating::default(),
            finished_at_ms: None,
        },
    );
    Ok(Json(
        json!({"room_id":room_id,"player_id":player_id,"token":session,"role":"player"}),
    ))
}
fn append_bots(game: &mut Game, count: usize) -> Result<(), ApiError> {
    let callsigns = [
        "МАЯК",
        "ПРИБОЙ",
        "РИФ",
        "БАКЕН",
        "ШТИЛЬ",
        "ФАРВАТЕР",
        "ПАРУС",
        "ЯКОРЬ",
        "КОМПАС",
        "МЕРИДИАН",
    ];
    for _ in 0..count {
        let existing = game.player_count();
        let base = if existing <= callsigns.len() {
            callsigns[(existing.saturating_sub(1)) % callsigns.len()].to_owned()
        } else {
            format!("БОТ-{:03}", existing)
        };
        let current = game.view(game.host_id());
        let taken: Vec<String> = current
            .players
            .iter()
            .map(|p| p.name.to_lowercase())
            .chain(current.spectators.iter().map(|s| s.name.to_lowercase()))
            .collect();
        let mut name = base.clone();
        let mut suffix = existing;
        while taken.iter().any(|taken| *taken == name.to_lowercase()) {
            name = format!("{base}-{suffix}");
            suffix += 1;
        }
        let id = random_id(8);
        game.add_player(id.clone(), name, true)
            .map_err(core_error)?;
        game.set_ready(&id, true).map_err(core_error)?;
    }
    Ok(())
}
#[derive(Deserialize)]
struct Join {
    nickname: String,
    #[serde(default)]
    cursor_color: Option<String>,
    #[serde(default)]
    spectator: bool,
    #[serde(default)]
    profile_id: Option<String>,
    #[serde(default)]
    profile_token: Option<String>,
}
async fn join(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    body: Result<Json<Join>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let nickname = text_field(&request.nickname, "Позывной", 24)?;
    let cursor_color = presence::color(request.cursor_color.as_deref().unwrap_or(presence::DEFAULT_COLOR))?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let profile = associated_profile(request.profile_id.as_deref(), request.profile_token.as_deref(), &hub.ratings)?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    if room.game.phase() == Phase::Finished {
        return Err(ApiError::bad("Этот бой завершён. Выберите другую комнату или создайте новую."));
    }
    let spectator = request.spectator || room.game.phase() != Phase::Lobby;
    if spectator {
        if room.game.spectator_count() >= shared.config.max_spectators {
            return Err(ApiError::bad("Достигнут лимит наблюдателей этой комнаты."));
        }
    } else if room.game.player_count() >= shared.config.max_players {
        return Err(ApiError::bad(
            "Комната заполнена. Можно присоединиться наблюдателем.",
        ));
    }
    let player_id = random_id(8);
    let session = random_id(32);
    if spectator {
        room.game
            .add_spectator(player_id.clone(), nickname)
            .map_err(core_error)?;
    } else {
        room.game
            .add_player(player_id.clone(), nickname, false)
            .map_err(core_error)?;
    }
    room.sessions.insert(session.clone(), player_id.clone());
    room.appearances.insert(player_id.clone(), cursor_color);
    if !spectator {
        if let Some(profile) = profile { room.profiles.insert(player_id.clone(), profile); }
    }
    room.connections
        .insert(player_id.clone(), Connection::new(Instant::now()));
    room.last_seen = Instant::now();
    Ok(Json(
        json!({"room_id":id,"player_id":player_id,"token":session,"role":if spectator {"spectator"} else {"player"}}),
    ))
}
async fn state(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
) -> ApiResult<Value> {
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate(room, &headers)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Latency {
    rtt_ms: f64,
}
async fn latency(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
    body: Result<Json<Latency>, JsonRejection>,
) -> ApiResult<Value> {
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate(room, &headers)?;
    let report = parse_json(body)?;
    if !report.rtt_ms.is_finite() {
        return Err(ApiError::bad("Задержка должна быть конечным числом."));
    }
    let now = Instant::now();
    let connection = room
        .connections
        .entry(player)
        .or_insert_with(|| Connection::new(now));
    connection.last_seen = now;
    if connection
        .reported_at
        .is_some_and(|at| now.saturating_duration_since(at) < LATENCY_REPORT_INTERVAL)
    {
        return Err(ApiError(
            StatusCode::TOO_MANY_REQUESTS,
            "Повторите измерение задержки через четыре секунды.".into(),
        ));
    }
    let ping_ms = report.rtt_ms.clamp(0.0, 10_000.0).round() as u32;
    connection.ping_ms = Some(ping_ms);
    connection.reported_at = Some(now);
    room.last_seen = now;
    Ok(Json(
        json!({"ok":true,"ping_ms":ping_ms,"connected":true,"connection_status":"online"}),
    ))
}
async fn action(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
    body: Result<Json<Action>, JsonRejection>,
) -> ApiResult<Value> {
    let action = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    if room.game.format() == BattleFormat::Teams { return Err(ApiError::bad("Командные приказы отправляются через /plan с номером этапа планирования.")); }
    accept_action(room, &player, action, &shared.config, Instant::now())?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct PlanRequest {
    #[serde(flatten)]
    action: Action,
    planning_epoch: u64,
}
async fn plan(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
    body: Result<Json<PlanRequest>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    let now = Instant::now();
    room.unlock_action(now);
    if room.pending_action.is_some() { return Err(ApiError::animation_pending()); }
    if room.game.format() != BattleFormat::Teams { return Err(ApiError::bad("Приказы команды доступны только в командном бою.")); }
    let before = room.game.view(&player);
    let resolved = room.game.submit_plan(&player, request.action, Some(request.planning_epoch)).map_err(core_error)?;
    finish_action(room, &before, &player, &shared.config, now, resolved);
    room.last_seen = now;
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct PlanEpoch { planning_epoch: u64 }
async fn cancel_plan(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
    body: Result<Json<PlanEpoch>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    room.unlock_action(Instant::now());
    if room.pending_action.is_some() { return Err(ApiError::animation_pending()); }
    room.game.cancel_plan_at(&player, Some(request.planning_epoch)).map_err(core_error)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct TeamRequest { player_id: String, team_id: u8 }
async fn team(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
    body: Result<Json<TeamRequest>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    room.game.set_team(&player, &request.player_id, request.team_id).map_err(core_error)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
async fn start(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
) -> ApiResult<Value> {
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    if player != room.game.host_id() { return Err(ApiError::bad("Только командир комнаты может начать бой")); }
    let eligibility = rating_eligibility(room, &hub.ratings);
    if let Ok(entrants) = &eligibility {
        let identities: HashSet<_> = entrants.iter().map(|entrant| entrant.profile_id.as_str()).collect();
        let busy = hub.rooms.iter().any(|(other_id, other)| other_id != &id && other.rating.rated
            && other.rating.result.is_none() && other.rating.started
            && other.rating.entrants.iter().any(|entrant| identities.contains(entrant.profile_id.as_str())));
        if busy { return Err(ApiError::bad("Один из профилей уже участвует в другом рейтинговом матче. Завершите его перед новым боем.")); }
    }
    let room = hub.rooms.get_mut(&id).unwrap();
    room.game.start(&player).map_err(core_error)?;
    room.rating.started = true;
    match eligibility {
        Ok(entrants) => { room.rating.rated = true; room.rating.entrants = entrants; room.rating.reason = None; }
        Err(reason) => { room.rating.rated = false; room.rating.reason = Some(reason); }
    }
    room.last_seen = Instant::now();
    reset_clock(room, &shared.config);
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct Bots {
    #[serde(default = "one_bot")]
    count: usize,
}
fn one_bot() -> usize { 1 }
async fn bots(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
    body: Result<Json<Bots>, JsonRejection>,
) -> ApiResult<Value> {
    let count = parse_json(body)?.count;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    if player != room.game.host_id() {
        return Err(ApiError(
            StatusCode::FORBIDDEN,
            "Добавлять ботов может только создатель комнаты.".into(),
        ));
    }
    if room.game.phase() != Phase::Lobby {
        return Err(ApiError::bad("Ботов можно добавить только до начала боя."));
    }
    if count
        > shared
            .config
            .max_players
            .saturating_sub(room.game.player_count())
    {
        return Err(ApiError::bad(
            "Слишком много игроков для выбранного сервера.",
        ));
    }
    append_bots(&mut room.game, count)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct RemoveBot { #[serde(default)] player_id: Option<String> }
async fn remove_bot(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
    body: Result<Json<RemoveBot>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    let removed = room.game.remove_bot(&player, request.player_id.as_deref()).map_err(core_error)?;
    room.connections.remove(&removed);
    room.appearances.remove(&removed);
    room.intents.remove(&removed);
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct Ready {
    ready: bool,
}
async fn ready(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
    body: Result<Json<Ready>, JsonRejection>,
) -> ApiResult<Value> {
    let ready = parse_json(body)?.ready;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    room.game.set_ready(&player, ready).map_err(core_error)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
async fn shuffle(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
) -> ApiResult<Value> {
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    room.game.shuffle(&player).map_err(core_error)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
#[derive(Deserialize)]
struct Fleet {
    ships: Vec<Vec<usize>>,
    #[serde(default)]
    mines: Vec<usize>,
    #[serde(default)]
    aa: Vec<usize>,
}
async fn fleet(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
    body: Result<Json<Fleet>, JsonRejection>,
) -> ApiResult<Value> {
    let fleet = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate_player(room, &headers)?;
    room.game
        .set_fleet(&player, fleet.ships, fleet.mines, fleet.aa)
        .map_err(core_error)?;
    room.last_seen = Instant::now();
    Ok(Json(project(&mut hub, &id, &player)?))
}
async fn leave(
    State(shared): State<Shared>,
    Path(id): Path<String>,
    headers: HeaderMap,
) -> ApiResult<Value> {
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let remove;
    {
        let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
        let player = authenticate(room, &headers)?;
        let was_lobby = room.game.phase() == Phase::Lobby;
        let before = room.game.view(&player);
        room.game.leave(&player).map_err(core_error)?;
        room.sessions.remove(token(&headers)?);
        room.connections.remove(&player);
        room.intents.remove(&player);
        if was_lobby { room.profiles.remove(&player); }
        let after = room.game.view(&player);
        let stage_changed = if before.format == BattleFormat::Teams { before.planning.epoch != after.planning.epoch }
            else { before.current_player_id != after.current_player_id };
        if !was_lobby && room.pending_action.is_none()
            && (stage_changed || before.phase != after.phase) {
            finish_action(room, &before, &player, &shared.config, Instant::now(), true);
        }
        room.last_seen = Instant::now();
        remove = room.sessions.is_empty();
    }
    {
        let Hub { rooms, ratings, .. } = &mut *hub;
        settle_finished(rooms.get_mut(&id).unwrap(), ratings);
    }
    let pending = hub.rooms.get(&id).is_some_and(|room| room.rating.rated && room.rating.result.is_none() && room.game.phase() == Phase::Finished);
    if remove && !pending {
        hub.rooms.remove(&id);
    }
    Ok(Json(json!({"ok":true})))
}

fn tick_room(room: &mut Room, config: &Config, now: Instant) {
    room.unlock_action(now);
    if room.pending_action.is_some() || room.game.phase() != Phase::Battle { return; }
    if room.game.is_current_bot() && now >= room.next_bot {
        if let Some((id, action)) = room.game.bot_action() {
            if let Err(error) = accept_action(room, &id, action, config, now) {
                eprintln!("Bot action rejected: {}", error.1);
                accept_timeout(room, config, now);
            }
        } else {
            accept_timeout(room, config, now);
        }
    } else if now >= room.deadline {
        accept_timeout(room, config, now);
    }
}

fn retain_room(room: &Room, config: &Config, now: Instant) -> bool {
    if room.game.phase() == Phase::Finished {
        // Never discard an earned result because persistence is temporarily unavailable.
        if room.rating.rated && room.rating.result.is_none() { return true; }
        if room.sessions.is_empty() { return false; }
        if room.pending_action.as_ref().is_some_and(|pending| now < pending.deadline) { return true; }
        if room.finished_at_ms.is_some_and(|finished| room.time_ms(now).saturating_sub(finished) < 10_000) {
            return true;
        }
        return room.sessions.values().any(|id| room.connections.get(id)
            .is_some_and(|connection| now.saturating_duration_since(connection.last_seen) < FINISHED_IDLE_AFTER));
    }
    now.saturating_duration_since(room.last_seen).as_secs() < config.room_idle_seconds
}

async fn tick(shared: Shared) {
    let mut interval = tokio::time::interval(Duration::from_millis(50));
    interval.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
    loop {
        interval.tick().await;
        // Router ownership + this task are the only long-lived shared handles.
        if Arc::strong_count(&shared.hub) <= 1 {
            break;
        }
        let Ok(mut hub) = shared.hub.lock() else {
            break;
        };
        let now = Instant::now();
        let Hub { rooms, ratings, .. } = &mut *hub;
        for room in rooms.values_mut() {
            tick_room(room, &shared.config, now);
            settle_finished(room, ratings);
        }
        hub.rooms.retain(|_, room| retain_room(room, &shared.config, now));
        hub.buckets
            .retain(|_, bucket| now.duration_since(bucket.updated).as_secs() < 300);
    }
}

#[cfg(test)]
mod action_lock_tests;

async fn static_asset(req: Request<Body>) -> Response {
    let path = req.uri().path().trim_start_matches('/');
    if path.starts_with("api/") {
        return ApiError(StatusCode::NOT_FOUND, "API-маршрут не найден.".into()).into_response();
    }
    if req.method() != Method::GET && req.method() != Method::HEAD {
        return StatusCode::METHOD_NOT_ALLOWED.into_response();
    }
    let path = if path.is_empty() { "index.html" } else { path };
    if path.split('/').any(|p| p == "..") {
        return StatusCode::NOT_FOUND.into_response();
    }
    let Some(file) = WEB.get_file(path) else {
        return StatusCode::NOT_FOUND.into_response();
    };
    let content_type = match path.rsplit('.').next().unwrap_or("") {
        "html" => "text/html; charset=utf-8",
        "js" => "text/javascript; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "json" => "application/json",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "webp" => "image/webp",
        "jpg" | "jpeg" => "image/jpeg",
        "woff2" => "font/woff2",
        "woff" => "font/woff",
        "ttf" => "font/ttf",
        "wav" => "audio/wav",
        "mp3" => "audio/mpeg",
        "ogg" => "audio/ogg",
        "ico" => "image/x-icon",
        _ => "application/octet-stream",
    };
    let bytes = if req.method() == Method::HEAD {
        &[][..]
    } else {
        file.contents()
    };
    let mut response = (
        [
            (header::CONTENT_TYPE, content_type),
            (header::CACHE_CONTROL, "no-cache"),
        ],
        bytes,
    )
        .into_response();
    response.headers_mut().insert(
        header::CONTENT_LENGTH,
        HeaderValue::from(file.contents().len()),
    );
    response
}

#[cfg(test)]
mod connection_tests {
    use super::*;

    #[test]
    fn stale_connections_and_samples_never_publish_old_ping_as_current() {
        let start = Instant::now();
        let mut connection = Connection::new(start);
        assert_eq!(connection.projection(start), (None, true));
        connection.ping_ms = Some(87);
        connection.reported_at = Some(start);
        assert_eq!(
            connection.projection(start + Duration::from_secs(14)),
            (Some(87), true)
        );
        assert_eq!(
            connection.projection(start + Duration::from_secs(15)),
            (None, false)
        );
        connection.last_seen = start + Duration::from_secs(14);
        assert_eq!(
            connection.projection(start + Duration::from_secs(16)),
            (None, true)
        );
    }
}
