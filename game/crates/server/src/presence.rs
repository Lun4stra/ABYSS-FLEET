//! Private, disposable team telemetry, independent of game revisions and clocks.
use super::*;
use abyss_core::{ShotTarget, Weapon};
use serde::Serialize;

pub(super) const DEFAULT_COLOR: &str = "#61e5c4";
const CURSOR_TTL: Duration = Duration::from_secs(3);

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Cursor {
    board_id: String,
    x: f64,
    y: f64,
    #[serde(default)]
    screen_x: Option<f64>,
    #[serde(default)]
    screen_y: Option<f64>,
}
#[derive(Deserialize)]
pub(super) struct PresenceRequest {
    planning_epoch: u64,
    #[serde(default)]
    cursor: Option<Cursor>,
    #[serde(default)]
    weapon: Option<Weapon>,
    #[serde(default)]
    target_id: String,
    #[serde(default)]
    x: usize,
    #[serde(default)]
    y: usize,
    #[serde(default)]
    targets: Vec<ShotTarget>,
    #[serde(default)]
    ui_page: Option<String>,
}
pub(super) struct Presence {
    cursor: Option<Cursor>,
    action: Option<Action>,
    ui_page: String,
    updated: Instant,
    epoch: u64,
}
impl Presence {
    pub(super) fn clear_aim(&mut self) { self.action = None; }
}
pub(super) fn color(value: &str) -> Result<String, ApiError> {
    let bytes = value.as_bytes();
    if bytes.len() != 7 || bytes[0] != b'#' || !bytes[1..].iter().all(u8::is_ascii_hexdigit) {
        return Err(ApiError::bad("Цвет курсора должен быть в формате #RRGGBB."));
    }
    Ok(value.to_ascii_lowercase())
}

#[derive(Deserialize)]
pub(super) struct Appearance { cursor_color: String }
pub(super) async fn appearance(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
    body: Result<Json<Appearance>, JsonRejection>,
) -> ApiResult<Value> {
    let color = color(&parse_json(body)?.cursor_color)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate(room, &headers)?;
    room.appearances.insert(player, color.clone());
    Ok(Json(json!({"ok":true,"cursor_color":color,"server_time_ms":room.time_ms(Instant::now())})))
}

pub(super) async fn update(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
    body: Result<Json<PresenceRequest>, JsonRejection>,
) -> ApiResult<Value> {
    let request = parse_json(body)?;
    let mut hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get_mut(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate(room, &headers)?;
    let now = Instant::now();
    let state = room.game.view(&player);
    let me = state.players.iter().find(|p| p.id == player && p.team_id.is_some())
        .ok_or_else(|| ApiError::bad("Курсор доступен только участникам своей команды."))?;
    if state.format != BattleFormat::Teams || state.phase != Phase::Battle {
        return Err(ApiError::bad("Командные курсоры доступны во время боя."));
    }
    if request.planning_epoch != room.game.planning_epoch() {
        return Err(ApiError::bad("Этап планирования изменился. Обновите состояние боя."));
    }
    let valid_board = |id: &str| state.players.iter().any(|p| p.id == id);
    if request.cursor.as_ref().is_some_and(|c|
        (!valid_board(&c.board_id) && c.screen_x.is_none())
        || !c.x.is_finite() || !c.y.is_finite() || !(0.0..=10.0).contains(&c.x) || !(0.0..=10.0).contains(&c.y)
        || c.screen_x.is_some() != c.screen_y.is_some()
        || c.screen_x.is_some_and(|x| !x.is_finite() || !(0.0..=1.0).contains(&x))
        || c.screen_y.is_some_and(|y| !y.is_finite() || !(0.0..=1.0).contains(&y))) {
        return Err(ApiError::bad("Курсор находится за пределами игрового поля."));
    }
    if request.x >= 10 || request.y >= 10 || request.targets.len() > 20
        || request.targets.iter().any(|t| t.x >= 10 || t.y >= 10 || !valid_board(&t.target_id))
        || (!request.target_id.is_empty() && !valid_board(&request.target_id)) {
        return Err(ApiError::bad("Некорректный предпросмотр приказа."));
    }
    let can_plan = room.pending_action.is_none() && me.alive && me.team_id == state.current_team_id;
    let action = if can_plan && !request.target_id.is_empty() {
        request.weapon.map(|weapon| Action {
            weapon, target_id: request.target_id, x:request.x, y:request.y,
            targets:request.targets, expected_revision:None,
        })
    } else { None };
    let ui_page = match request.ui_page.as_deref() {
        Some("battle") => "battle",
        Some("modal") => "modal",
        Some("results") => "results",
        Some("directory") => "directory",
        Some("lobby") => "lobby",
        _ => "other",
    };
    room.intents.insert(player.clone(), Presence { cursor:request.cursor, action,
        ui_page:ui_page.to_owned(), updated:now, epoch:request.planning_epoch });
    room.connections.entry(player).or_insert_with(|| Connection::new(now)).last_seen = now;
    Ok(Json(json!({"ok":true,"server_time_ms":room.time_ms(now)})))
}

pub(super) async fn read(
    State(shared): State<Shared>, Path(id): Path<String>, headers: HeaderMap,
) -> ApiResult<Value> {
    let hub = shared.hub.lock().map_err(|_| ApiError::internal())?;
    let room = hub.rooms.get(&id).ok_or_else(ApiError::missing)?;
    let player = authenticate(room, &headers)?;
    let now = Instant::now();
    Ok(Json(json!({"team_intents":project(room,&player,now),
        "server_time_ms":room.time_ms(now),"planning_epoch":room.game.planning_epoch()})))
}

pub(super) fn project(room: &Room, viewer: &str, now: Instant) -> Value {
    let state = room.game.view(viewer);
    if state.format != BattleFormat::Teams || state.phase != Phase::Battle { return json!([]); }
    let Some(team) = state.players.iter().find(|p| p.id == viewer).and_then(|p| p.team_id) else { return json!([]); };
    let raw = json!(&state);
    let plans = raw["planning"]["plans"].as_array();
    let mut projected = Vec::new();
    for player in state.players.iter().filter(|p| p.team_id == Some(team)) {
        let intent = room.intents.get(&player.id).filter(|p| now.saturating_duration_since(p.updated) < CURSOR_TTL);
        let plan = if room.pending_action.is_none() { plans.and_then(|plans| plans.iter().find(|p| p["player_id"] == player.id)) } else { None };
        let committed = plan.is_some();
        let action = plan.map(|p| p["action"].clone()).or_else(|| intent
            .filter(|p| room.pending_action.is_none() && p.epoch == room.game.planning_epoch())
            .and_then(|p| p.action.as_ref()).map(|a| json!(a)));
        let cursor = intent.and_then(|p| p.cursor.as_ref());
        if action.is_none() && cursor.is_none() { continue; }
        let mut value = action.unwrap_or_else(|| json!({"target_id":"","weapon":"cannon","targets":[]}));
        value["player_id"] = json!(player.id);
        value["nickname"] = json!(player.name);
        value["cursor_color"] = json!(room.appearances.get(&player.id).map(String::as_str).unwrap_or(DEFAULT_COLOR));
        value["cursor"] = json!(cursor);
        value["ui_page"] = json!(intent.map(|p| p.ui_page.as_str()).unwrap_or("other"));
        value["committed"] = json!(committed);
        value["updated_at_ms"] = json!(intent.map(|p| room.time_ms(p.updated)).unwrap_or_else(|| room.time_ms(now)));
        projected.push(value);
    }
    json!(projected)
}
