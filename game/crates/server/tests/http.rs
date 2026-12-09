use abyss_server::{application, Config};
use axum::{
    body::Body,
    http::{Request, StatusCode},
    Router,
};
use http_body_util::BodyExt;
use serde_json::{json, Value};
use tower::ServiceExt;

async fn call(
    app: &Router,
    method: &str,
    path: &str,
    token: Option<&str>,
    body: Value,
) -> (StatusCode, Value) {
    let mut request = Request::builder()
        .method(method)
        .uri(path)
        .header("content-type", "application/json");
    if let Some(token) = token {
        request = request.header("authorization", format!("Bearer {token}"));
    }
    let response = app
        .clone()
        .oneshot(
            request
                .body(if method == "GET" {
                    Body::empty()
                } else {
                    Body::from(body.to_string())
                })
                .unwrap(),
        )
        .await
        .unwrap();
    let status = response.status();
    let bytes = response.into_body().collect().await.unwrap().to_bytes();
    let value = serde_json::from_slice(&bytes)
        .unwrap_or_else(|_| json!({"raw":String::from_utf8_lossy(&bytes)}));
    (status, value)
}
async fn create(app: &Router, mode: &str) -> Value {
    let (status, body) = call(
        app,
        "POST",
        "/api/rooms",
        None,
        json!({"name":"Integration", "nickname":"ALPHA", "mode":mode, "bots":0}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}
async fn join(app: &Router, id: &str, nickname: &str) -> Value {
    let (status, body) = call(
        app,
        "POST",
        &format!("/api/rooms/{id}/join"),
        None,
        json!({"nickname":nickname}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}
async fn get_state(app: &Router, session: &Value) -> Value {
    let (status, body) = call(
        app,
        "GET",
        &format!("/api/rooms/{}/state", session["room_id"].as_str().unwrap()),
        session["token"].as_str(),
        Value::Null,
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}
async fn endpoint(app: &Router, session: &Value, suffix: &str, body: Value) -> (StatusCode, Value) {
    if suffix == "action" { wait_animation(app, session).await; }
    let response = call(
        app,
        "POST",
        &format!(
            "/api/rooms/{}/{}",
            session["room_id"].as_str().unwrap(),
            suffix
        ),
        session["token"].as_str(),
        body,
    )
    .await;
    if suffix == "action" && response.0 == StatusCode::OK {
        (response.0, wait_animation(app, session).await)
    } else { response }
}
// Legacy gameplay scenarios run on paused Tokio time and observe completed
// presentations. Dedicated action_lock tests use raw HTTP to test the barrier.
async fn wait_animation(app: &Router, session: &Value) -> Value {
    loop {
        let view = get_state(app, session).await;
        let Some(end) = view["pending_action"]["ends_at_ms"].as_u64() else { return view; };
        let now = view["server_time_ms"].as_u64().unwrap();
        tokio::time::sleep(std::time::Duration::from_millis(end.saturating_sub(now) + 1)).await;
    }
}
fn player<'a>(view: &'a Value, id: &Value) -> &'a Value {
    view["players"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| &p["id"] == id)
        .unwrap()
}
async fn begin(app: &Router, sessions: &[&Value]) -> Value {
    for session in sessions {
        let (status, body) = endpoint(app, session, "ready", json!({"ready":true})).await;
        assert_eq!(status, StatusCode::OK, "{body}");
    }
    let (status, body) = endpoint(app, sessions[0], "start", Value::Null).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}

#[tokio::test(start_paused = true)]
async fn health_and_catalog_report_actual_server() {
    let app = application(Config {
        server_name: "TEST HOST".into(),
        max_players: 97,
        ..Config::default()
    });
    let (status, health) = call(&app, "GET", "/api/health", None, Value::Null).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(health["engine"], "rust");
    let (_, directory) = call(&app, "GET", "/api/servers", None, Value::Null).await;
    assert_eq!(directory["servers"][0]["name"], "TEST HOST");
    assert_eq!(directory["servers"][0]["players"], 0);
    assert_eq!(directory["servers"][0]["max_players"], 97);
}

#[tokio::test(start_paused = true)]
async fn four_distinct_sessions_receive_only_their_own_hidden_fleet() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let c = join(&app, id, "CHARLIE").await;
    let d = join(&app, id, "DELTA").await;
    for session in [&a, &b, &c, &d] {
        assert_eq!(session["token"].as_str().unwrap().len(), 64);
        let v = get_state(&app, session).await;
        assert_eq!(v["you"], session["player_id"]);
        assert_eq!(v["players"].as_array().unwrap().len(), 4);
        for p in v["players"].as_array().unwrap() {
            let own = p["id"] == session["player_id"];
            assert_eq!(
                p["board"]["ships"].as_array().unwrap().len(),
                if own { 10 } else { 0 }
            );
            assert_eq!(p["inventory"].is_null(), !own);
            assert_eq!(p["combat_points"].is_null(), !own);
            if own {
                assert_eq!(p["combat_points"], 0);
            }
            let decks = p["board"]["cells"]
                .as_array()
                .unwrap()
                .iter()
                .filter(|v| v.as_str() == Some("ship"))
                .count();
            assert_eq!(decks, if own { 20 } else { 0 });
        }
        assert!(!v.to_string().contains(session["token"].as_str().unwrap()));
    }
    let (status, _) = call(
        &app,
        "GET",
        &format!("/api/rooms/{id}/state"),
        a["player_id"].as_str(),
        Value::Null,
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    let (status, _) = call(
        &app,
        "GET",
        &format!("/api/rooms/{id}/state"),
        Some(&"0".repeat(64)),
        Value::Null,
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}

#[tokio::test(start_paused = true)]
async fn hit_retains_turn_radar_is_private_and_stale_replay_is_rejected() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let c = join(&app, id, "CHARLIE").await;
    let b_view = get_state(&app, &b).await;
    let ship_cells: Vec<_> = player(&b_view, &b["player_id"])["board"]["cells"]
        .as_array()
        .unwrap()
        .iter()
        .enumerate()
        .filter(|(_, v)| v.as_str() == Some("ship"))
        .map(|(i, _)| i)
        .collect();
    let start = begin(&app, &[&a, &b, &c]).await;
    let wrong = json!({"weapon":"cannon","target_id":a["player_id"],"x":0,"y":0});
    assert_eq!(
        endpoint(&app, &b, "action", wrong).await.0,
        StatusCode::BAD_REQUEST
    );
    let cell = ship_cells[0];
    let strike = json!({"weapon":"cannon","target_id":b["player_id"],"x":cell%10,"y":cell/10,"expected_revision":start["revision"]});
    let (status, hit) = endpoint(&app, &a, "action", strike.clone()).await;
    assert_eq!(status, StatusCode::OK, "{hit}");
    assert_eq!(hit["current_player_id"], a["player_id"]);
    assert_eq!(player(&hit, &a["player_id"])["stats"]["hits"], 1);
    assert_eq!(
        endpoint(&app, &a, "action", strike).await.0,
        StatusCode::BAD_REQUEST
    );
    // Earn the radar price through real authorized cannon hits, keeping the combo.
    for &cell in ship_cells.iter().skip(1).take(4) {
        let (status, earned) = endpoint(
            &app,
            &a,
            "action",
            json!({"weapon":"cannon","target_id":b["player_id"],"x":cell%10,"y":cell/10}),
        )
        .await;
        assert_eq!(status, StatusCode::OK, "{earned}");
    }
    let scan_cell = ship_cells[5];
    let (status, scan) = endpoint(
        &app,
        &a,
        "action",
        json!({"weapon":"radar","target_id":b["player_id"],"x":scan_cell%10,"y":scan_cell/10}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{scan}");
    assert_eq!(scan["current_player_id"], b["player_id"]);
    assert!(player(&scan, &b["player_id"])["board"]["cells"]
        .as_array()
        .unwrap()
        .iter()
        .any(|v| v == "contact"));
    let outsider = get_state(&app, &c).await;
    assert!(player(&outsider, &b["player_id"])["board"]["cells"]
        .as_array()
        .unwrap()
        .iter()
        .all(|v| v != "contact" && v != "scanned_water"));
    let radar = outsider["events"]
        .as_array()
        .unwrap()
        .iter()
        .rev()
        .find(|e| e["weapon"] == "radar")
        .unwrap();
    assert!(radar["hits"].as_array().unwrap().is_empty());
    assert!(radar["cells"].as_array().unwrap().is_empty());
    assert!(scan["turn_deadline_ms"].as_u64().unwrap() > 0);
}

#[tokio::test(start_paused = true)]
async fn classic_mode_rejects_weapons_without_mutating_revision() {
    let app = application(Config::default());
    let a = create(&app, "classic").await;
    let b = join(&app, a["room_id"].as_str().unwrap(), "BRAVO").await;
    let started = begin(&app, &[&a, &b]).await;
    let (status, _) = endpoint(
        &app,
        &a,
        "action",
        json!({"weapon":"nuke","target_id":b["player_id"],"x":4,"y":4}),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_eq!(get_state(&app, &a).await["revision"], started["revision"]);
}

#[tokio::test(start_paused = true)]
async fn host_leaving_lobby_transfers_host_and_revokes_token() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let b = join(&app, a["room_id"].as_str().unwrap(), "BRAVO").await;
    assert_eq!(
        endpoint(&app, &a, "leave", Value::Null).await.0,
        StatusCode::OK
    );
    let v = get_state(&app, &b).await;
    assert_eq!(v["host_id"], b["player_id"]);
    let (status, _) = call(
        &app,
        "GET",
        &format!("/api/rooms/{}/state", a["room_id"].as_str().unwrap()),
        a["token"].as_str(),
        Value::Null,
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert_eq!(
        endpoint(&app, &b, "leave", Value::Null).await.0,
        StatusCode::OK
    );
    let (_, list) = call(&app, "GET", "/api/rooms", None, Value::Null).await;
    assert!(list["rooms"].as_array().unwrap().is_empty());
}

#[tokio::test(start_paused = true)]
async fn configured_capacity_is_enforced_and_malformed_json_is_json_error() {
    let app = application(Config {
        max_players: 3,
        ..Config::default()
    });
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    join(&app, id, "BRAVO").await;
    join(&app, id, "CHARLIE").await;
    let (status, error) = call(
        &app,
        "POST",
        &format!("/api/rooms/{id}/join"),
        None,
        json!({"nickname":"DELTA"}),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert!(error["error"].is_string());
    let (status, error) = call(
        &app,
        "POST",
        "/api/rooms",
        None,
        json!({"bots":"not-an-integer"}),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert!(error["error"].is_string());
}

#[tokio::test(start_paused = true)]
async fn late_join_observes_without_a_fleet_or_turn_and_cannot_mutate() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let started = begin(&app, &[&a, &b]).await;
    let watcher = join(&app, id, "WATCHER").await;
    assert_eq!(watcher["role"], "spectator");
    let v = get_state(&app, &watcher).await;
    assert_eq!(v["role"], "spectator");
    assert_eq!(v["players"].as_array().unwrap().len(), 2);
    assert_eq!(v["spectator_count"], 1);
    assert_eq!(v["current_player_id"], started["current_player_id"]);
    assert_eq!(v["spectators"][0]["id"], watcher["player_id"]);
    for p in v["players"].as_array().unwrap() {
        assert!(p["board"]["ships"].as_array().unwrap().is_empty());
        assert!(p["inventory"].is_null());
        assert!(p["combat_points"].is_null());
        assert!(p["board"]["cells"]
            .as_array()
            .unwrap()
            .iter()
            .all(|c| c == "unknown"));
    }
    for (route, payload) in [
        ("ready", json!({"ready":true})),
        ("shuffle", Value::Null),
        ("fleet", json!({"ships":[],"mines":[],"aa":[]})),
        ("bots", json!({"count":1})),
        ("start", Value::Null),
        (
            "action",
            json!({"weapon":"cannon","target_id":a["player_id"],"x":0,"y":0}),
        ),
    ] {
        assert_eq!(
            endpoint(&app, &watcher, route, payload).await.0,
            StatusCode::FORBIDDEN,
            "{route}"
        );
    }
    let after = get_state(&app, &a).await;
    assert_eq!(after["revision"], v["revision"]);
    assert_eq!(
        endpoint(&app, &watcher, "leave", Value::Null).await.0,
        StatusCode::OK
    );
    let after = get_state(&app, &a).await;
    assert_eq!(after["spectator_count"], 0);
    assert_eq!(after["current_player_id"], started["current_player_id"]);
}

#[tokio::test(start_paused = true)]
async fn explicit_lobby_observer_does_not_block_readiness_and_has_separate_capacity() {
    let app = application(Config {
        max_players: 2,
        max_spectators: 1,
        ..Config::default()
    });
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let (status, watcher) = call(
        &app,
        "POST",
        &format!("/api/rooms/{id}/join"),
        None,
        json!({"nickname":"WATCHER","spectator":true}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{watcher}");
    assert_eq!(watcher["role"], "spectator");
    let started = begin(&app, &[&a, &b]).await;
    assert_eq!(started["phase"], "battle");
    let (status, _) = call(
        &app,
        "POST",
        &format!("/api/rooms/{id}/join"),
        None,
        json!({"nickname":"OVERFLOW"}),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (_, listing) = call(&app, "GET", "/api/rooms", None, Value::Null).await;
    assert_eq!(listing["rooms"][0]["players"], 2);
    assert_eq!(listing["rooms"][0]["spectators"], 1);
}

#[tokio::test(start_paused = true)]
async fn eliminated_player_keeps_observer_session_but_finished_match_rejects_new_joins() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let own_b = get_state(&app, &b).await;
    let indices: Vec<_> = player(&own_b, &b["player_id"])["board"]["cells"]
        .as_array()
        .unwrap()
        .iter()
        .enumerate()
        .filter(|(_, c)| c.as_str() == Some("ship"))
        .map(|(i, _)| i)
        .collect();
    begin(&app, &[&a, &b]).await;
    for i in indices {
        let payload = json!({"weapon":"cannon","target_id":b["player_id"],"x":i%10,"y":i/10});
        loop {
            let (status, response) = endpoint(&app, &a, "action", payload.clone()).await;
            if status == StatusCode::TOO_MANY_REQUESTS {
                tokio::time::sleep(std::time::Duration::from_millis(270)).await;
                continue;
            }
            assert_eq!(status, StatusCode::OK, "{response}");
            break;
        }
    }
    let observer = get_state(&app, &b).await;
    assert_eq!(observer["phase"], "finished");
    assert_eq!(observer["role"], "spectator");
    assert_eq!(observer["winner_id"], a["player_id"]);
    assert_eq!(observer["reveal_all"], true);
    for p in observer["players"].as_array().unwrap() {
        assert!(p["inventory"].is_null());
        assert!(p["combat_points"].is_null());
        assert_eq!(p["board"]["ships"].as_array().unwrap().len(), 10);
        for hull in p["board"]["ships"].as_array().unwrap() {
            for index in hull["cells"].as_array().unwrap() {
                assert_eq!(
                    p["board"]["cells"][index.as_u64().unwrap() as usize],
                    if hull["sunk"] == true { "sunk" } else { "ship" }
                );
            }
        }
    }
    assert_eq!(player(&observer, &a["player_id"])["board"]["ships"]
        .as_array()
        .unwrap()
        .len(), 10);
    assert_eq!(
        player(&observer, &b["player_id"])["board"]["ships"]
            .as_array()
            .unwrap()
            .len(),
        10
    );
    assert_eq!(
        endpoint(
            &app,
            &b,
            "action",
            json!({"weapon":"pass","target_id":"","x":0,"y":0})
        )
        .await
        .0,
        StatusCode::FORBIDDEN
    );
    let (status, error) = call(&app, "POST", &format!("/api/rooms/{id}/join"), None,
        json!({"nickname":"AFTER ACTION"})).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "{error}");
    let final_view = get_state(&app, &b).await;
    assert_eq!(final_view["phase"], "finished");
    assert_eq!(final_view["players"].as_array().unwrap().len(), 2);
    assert_eq!(final_view["spectator_count"], 1);
    assert_eq!(player(&final_view, &a["player_id"])["stats"]["hits"], 20);
    assert_eq!(
        player(&final_view, &a["player_id"])["stats"]["points_earned"],
        43
    );
    assert_eq!(
        player(&final_view, &a["player_id"])["stats"]["points_spent"],
        0
    );
}

#[tokio::test(start_paused = true)]
async fn fake_authorization_headers_cannot_rotate_anonymous_rate_limit() {
    let app = application(Config::default());
    let mut limited = false;
    for i in 0..15 {
        let forged = format!("{i:064x}");
        let (status, _) = call(&app, "POST", "/api/rooms", Some(&forged), json!({})).await;
        limited |= status == StatusCode::TOO_MANY_REQUESTS;
    }
    assert!(limited);
}

#[tokio::test(start_paused = true)]
async fn bot_nicknames_do_not_collide_case_insensitively_with_cyrillic_humans() {
    let app = application(Config::default());
    let (status, session) = call(
        &app,
        "POST",
        "/api/rooms",
        None,
        json!({"name":"Names", "nickname":"Зона", "mode":"advanced", "bots":3}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{session}");
    let view = get_state(&app, &session).await;
    let names: std::collections::HashSet<_> = view["players"]
        .as_array()
        .unwrap()
        .iter()
        .map(|p| p["name"].as_str().unwrap().to_lowercase())
        .collect();
    assert_eq!(names.len(), 4);
}

// Longer gameplay tests obey the production per-session limiter instead of disabling it.
async fn gameplay_endpoint(
    app: &Router,
    session: &Value,
    suffix: &str,
    body: Value,
) -> (StatusCode, Value) {
    for _ in 0..8 {
        let response = endpoint(app, session, suffix, body.clone()).await;
        if response.0 != StatusCode::TOO_MANY_REQUESTS {
            return response;
        }
        tokio::time::sleep(std::time::Duration::from_millis(270)).await;
    }
    panic!("Gameplay request remained rate limited: {suffix}");
}

fn assert_gameplay_unchanged(mut actual: Value, mut expected: Value) {
    // The host projects monotonic remaining time into wall time on each response;
    // integer millisecond rounding may differ by one without resetting the turn.
    let actual_deadline = actual["turn_deadline_ms"].as_u64().unwrap();
    let expected_deadline = expected["turn_deadline_ms"].as_u64().unwrap();
    assert!(actual_deadline.abs_diff(expected_deadline) <= 3);
    actual.as_object_mut().unwrap().remove("turn_deadline_ms");
    expected.as_object_mut().unwrap().remove("turn_deadline_ms");
    actual.as_object_mut().unwrap().remove("server_time_ms");
    expected.as_object_mut().unwrap().remove("server_time_ms");
    assert_eq!(actual, expected);
}

fn torpedo_test_fleet() -> Value {
    json!([
        [0, 1, 2, 3], [20, 21, 22], [24, 25, 26], [40, 41], [43, 44],
        [46, 47], [60], [62], [64], [66]
    ])
}

async fn earn_points_with_cannon(app: &Router, actor: &Value, target: &Value, cells: &[usize]) {
    for &cell in cells {
        let (status, view) = gameplay_endpoint(
            app, actor, "action",
            json!({"weapon":"cannon","target_id":target["player_id"],"x":cell%10,"y":cell/10}),
        ).await;
        assert_eq!(status, StatusCode::OK, "{view}");
        assert_eq!(view["current_player_id"], actor["player_id"]);
    }
}

#[tokio::test(start_paused = true)]
async fn torpedo_http_stops_at_first_ship_and_rejects_repeated_prefix_without_spending() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let c = join(&app, id, "CHARLIE").await;
    for session in [&b, &c] {
        let (status, view) = endpoint(&app, session, "fleet",
            json!({"ships":torpedo_test_fleet(),"mines":[],"aa":[]})).await;
        assert_eq!(status, StatusCode::OK, "{view}");
    }
    begin(&app, &[&a, &b, &c]).await;
    let watcher = join(&app, id, "WATCHER").await;
    // Earn 24 through actual hits and sinks on a different opponent. The
    // rejected repeat below is affordable, so its prefix validation is tested.
    earn_points_with_cannon(&app, &a, &c,
        &[0, 1, 2, 3, 20, 21, 22, 24, 25, 26, 40, 41, 43, 44]).await;
    assert_eq!(player(&get_state(&app, &a).await, &a["player_id"])["combat_points"], 24);
    let torpedo = json!({"weapon":"torpedo","target_id":b["player_id"],"x":9,"y":2});
    let (status, view) = gameplay_endpoint(&app, &a, "action", torpedo.clone()).await;
    assert_eq!(status, StatusCode::OK, "{view}");
    assert_eq!(view["current_player_id"], b["player_id"]);
    let own = player(&view, &a["player_id"]);
    assert_eq!(own["combat_points"], 13);
    assert_eq!(own["inventory"]["torpedo"], 1);
    assert_eq!(own["stats"]["points_spent"], 12);
    assert_eq!(own["stats"]["shots"], 15);
    assert_eq!(own["stats"]["hits"], 15);
    for session in [&a, &c, &watcher] {
        let public = get_state(&app, session).await;
        let enemy = player(&public, &b["player_id"]);
        assert!(enemy["board"]["ships"].as_array().unwrap().is_empty());
        assert_eq!(enemy["board"]["cells"][20], "hit");
        assert!((21..30).all(|cell| enemy["board"]["cells"][cell] == "unknown"));
        let event = public["events"].as_array().unwrap().iter()
            .find(|event| event["kind"] == "attack" && event["weapon"] == "torpedo").unwrap();
        assert_eq!(event["cells"], json!([20]));
        assert_eq!(event["hits"], json!([20]));
        assert_eq!(event["trajectory"], json!({"cells":[20],"stop_cell":20,"stop_reason":"hull"}));
        assert!(public["events"].as_array().unwrap().iter()
            .filter(|event| event["weapon"] != "torpedo")
            .all(|event| event.get("trajectory").is_none()));
    }
    let defender = get_state(&app, &b).await;
    let defender = player(&defender, &b["player_id"]);
    for cell in [21, 22, 24, 25, 26] {
        assert_eq!(defender["board"]["cells"][cell], "ship");
    }
    for session in [&b, &c] {
        assert_eq!(gameplay_endpoint(&app, session, "action", json!({"weapon":"pass"})).await.0,
            StatusCode::OK);
    }
    let before = get_state(&app, &a).await;
    let (status, error) = gameplay_endpoint(&app, &a, "action", torpedo).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert!(error["error"].as_str().unwrap().contains("уже обстреляна"));
    assert_gameplay_unchanged(get_state(&app, &a).await, before);
}

#[tokio::test(start_paused = true)]
async fn torpedo_http_trajectory_includes_old_water_and_stops_on_an_old_hit() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let c = join(&app, id, "CHARLIE").await;
    let mut b_fleet = torpedo_test_fleet();
    b_fleet[0] = json!([6, 7, 8, 9]);
    for (session, fleet) in [(&b, b_fleet), (&c, torpedo_test_fleet())] {
        let (status, view) = endpoint(&app, session, "fleet",
            json!({"ships":fleet,"mines":[],"aa":[]})).await;
        assert_eq!(status, StatusCode::OK, "{view}");
    }
    begin(&app, &[&a, &b, &c]).await;
    earn_points_with_cannon(&app, &a, &c, &[0, 1, 2, 3, 20, 21, 22, 24]).await;
    earn_points_with_cannon(&app, &a, &b, &[6]).await;
    let (status, miss) = gameplay_endpoint(&app, &a, "action",
        json!({"weapon":"cannon","target_id":b["player_id"],"x":2,"y":0})).await;
    assert_eq!(status, StatusCode::OK, "{miss}");
    for session in [&b, &c] {
        assert_eq!(gameplay_endpoint(&app, session, "action", json!({"weapon":"pass"})).await.0,
            StatusCode::OK);
    }
    let before = get_state(&app, &a).await;
    let (status, view) = gameplay_endpoint(&app, &a, "action",
        json!({"weapon":"torpedo","target_id":b["player_id"],"x":9,"y":0})).await;
    assert_eq!(status, StatusCode::OK, "{view}");
    let event = view["events"].as_array().unwrap().iter()
        .find(|event| event["kind"] == "attack" && event["weapon"] == "torpedo").unwrap();
    assert_eq!(event["cells"], json!([0, 1, 3, 4, 5]));
    assert_eq!(event["hits"], json!([]));
    assert_eq!(event["trajectory"], json!({"cells":[0,1,2,3,4,5,6],"stop_cell":6,"stop_reason":"hull"}));
    assert!((7..10).all(|cell| player(&view, &b["player_id"])["board"]["cells"][cell] == "unknown"));
    assert_eq!(view["current_player_id"], b["player_id"]);
    let own = player(&view, &a["player_id"]);
    let prior = player(&before, &a["player_id"]);
    assert_eq!(own["stats"]["hits"], prior["stats"]["hits"]);
    assert_eq!(own["stats"]["shots"].as_u64().unwrap(), prior["stats"]["shots"].as_u64().unwrap() + 5);
    assert_eq!(own["combat_points"], 1);
    assert_eq!(own["inventory"]["torpedo"], 1);
}

#[tokio::test(start_paused = true)]
async fn combat_economy_is_authoritative_across_http_and_cannot_be_bypassed_by_deployment() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let id = a["room_id"].as_str().unwrap();
    let b = join(&app, id, "BRAVO").await;
    let ships = json!([
        [0, 1, 2, 3],
        [20, 21, 22],
        [24, 25, 26],
        [40, 41],
        [43, 44],
        [46, 47],
        [60],
        [62],
        [64],
        [66]
    ]);
    assert_eq!(
        endpoint(&app, &b, "fleet", json!({"ships":ships,"mines":[],"aa":[]}))
            .await
            .0,
        StatusCode::OK
    );
    let before = get_state(&app, &b).await;
    for illegal in [
        json!({"ships":ships,"mines":[99],"aa":[]}),
        json!({"ships":ships,"mines":[],"aa":[99]}),
    ] {
        let (status, error) = endpoint(&app, &b, "fleet", illegal).await;
        assert_eq!(status, StatusCode::BAD_REQUEST, "{error}");
        assert_gameplay_unchanged(get_state(&app, &b).await, before.clone());
    }
    let started = begin(&app, &[&a, &b]).await;
    assert_eq!(started["economy"]["costs"]["radar"], 5);
    assert_eq!(started["economy"]["hit_reward"], 1);
    assert_eq!(player(&started, &a["player_id"])["combat_points"], 0);
    assert_eq!(player(&started, &a["player_id"])["inventory"]["mine"], 2);
    assert_eq!(player(&started, &a["player_id"])["inventory"]["nuke"], 1);
    let radar = json!({"weapon":"radar","target_id":b["player_id"],"x":2,"y":2});
    let (status, error) = gameplay_endpoint(&app, &a, "action", radar.clone()).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert!(error["error"]
        .as_str()
        .unwrap()
        .contains("Недостаточно боевых очков"));
    assert_gameplay_unchanged(get_state(&app, &a).await, started);

    for (cell, balance) in [(0, 1), (1, 2), (2, 3), (3, 6)] {
        let (status, hit) = gameplay_endpoint(
            &app,
            &a,
            "action",
            json!({"weapon":"cannon","target_id":b["player_id"],"x":cell,"y":0}),
        )
        .await;
        assert_eq!(status, StatusCode::OK, "{hit}");
        assert_eq!(player(&hit, &a["player_id"])["combat_points"], balance);
        assert_eq!(hit["current_player_id"], a["player_id"]);
    }
    let earned = get_state(&app, &a).await;
    let (status, _) = gameplay_endpoint(
        &app,
        &a,
        "action",
        json!({"weapon":"cannon","target_id":b["player_id"],"x":3,"y":0}),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_gameplay_unchanged(get_state(&app, &a).await, earned);
    let (status, scanned) = gameplay_endpoint(&app, &a, "action", radar.clone()).await;
    assert_eq!(status, StatusCode::OK, "{scanned}");
    let owner = player(&scanned, &a["player_id"]);
    assert_eq!(owner["combat_points"], 1);
    assert_eq!(owner["stats"]["points_earned"], 6);
    assert_eq!(owner["stats"]["points_spent"], 5);
    assert_eq!(owner["inventory"]["radar"], 1);
    assert_eq!(scanned["current_player_id"], b["player_id"]);
    let enemy_view = get_state(&app, &b).await;
    assert!(player(&enemy_view, &a["player_id"])["combat_points"].is_null());
    assert!(player(&enemy_view, &a["player_id"])["inventory"].is_null());

    assert_eq!(
        gameplay_endpoint(&app, &b, "action", json!({"weapon":"pass"}))
            .await
            .0,
        StatusCode::OK
    );
    let before = get_state(&app, &a).await;
    assert_eq!(
        gameplay_endpoint(&app, &a, "action", radar).await.0,
        StatusCode::BAD_REQUEST
    );
    assert_gameplay_unchanged(get_state(&app, &a).await, before);
    // Sink a one-deck ship: 1 hit + 2 sunk points brings balance from 1 to 4.
    let (status, hit) = gameplay_endpoint(
        &app,
        &a,
        "action",
        json!({"weapon":"cannon","target_id":b["player_id"],"x":0,"y":6}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{hit}");
    assert_eq!(player(&hit, &a["player_id"])["combat_points"], 4);
    let water = player(&hit, &a["player_id"])["board"]["cells"]
        .as_array()
        .unwrap()
        .iter()
        .position(|v| v == "unknown")
        .unwrap();
    let (status, deployed) = gameplay_endpoint(
        &app,
        &a,
        "action",
        json!({"weapon":"mine","target_id":a["player_id"],"x":water%10,"y":water/10}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{deployed}");
    let owner = player(&deployed, &a["player_id"]);
    assert_eq!(owner["combat_points"], 0);
    assert_eq!(owner["inventory"]["mine"], 1);
    assert_eq!(owner["stats"]["points_spent"], 9);
    assert_eq!(owner["board"]["cells"][water], "mine");
    assert_eq!(deployed["current_player_id"], b["player_id"]);
    let watcher = join(&app, id, "WATCHER").await;
    let watched = get_state(&app, &watcher).await;
    assert!(watched["players"]
        .as_array()
        .unwrap()
        .iter()
        .all(|p| p["combat_points"].is_null()));
    assert_eq!(
        player(&watched, &a["player_id"])["board"]["cells"][water],
        "unknown"
    );
}

#[tokio::test(start_paused = true)]
async fn multishot_http_minimum_uses_five_points_for_two_shells_and_three_more_for_three() {
    let app = application(Config::default());
    let a = create(&app, "advanced").await;
    let b = join(&app, a["room_id"].as_str().unwrap(), "BRAVO").await;
    assert_eq!(endpoint(&app, &b, "fleet", json!({"ships":torpedo_test_fleet(),"mines":[],"aa":[]})).await.0,
        StatusCode::OK);
    let started = begin(&app, &[&a, &b]).await;
    assert_eq!(started["economy"]["costs"]["multishot"], 5);
    assert_eq!(started["economy"]["multishot_increment"], 3);
    assert_eq!(started["economy"]["multishot_min_targets"], 2);
    assert_eq!(started["economy"]["multishot_max_targets"], 20);
    assert_eq!(player(&started, &a["player_id"])["cursor_color"], "#61e5c4");
    assert_eq!(player(&started, &b["player_id"])["cursor_color"], "#61e5c4");
    let volley = |cells: &[usize]| json!({"weapon":"multishot", "targets":cells.iter().map(|&cell|
        json!({"target_id":b["player_id"],"x":cell%10,"y":cell/10})).collect::<Vec<_>>()});

    earn_points_with_cannon(&app, &a, &b, &[0, 1]).await;
    let two_points = get_state(&app, &a).await;
    let (status, error) = gameplay_endpoint(&app, &a, "action", volley(&[99, 98])).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "{error}");
    assert!(error["error"].as_str().unwrap().contains("нужно 5, доступно 2"));
    assert_gameplay_unchanged(get_state(&app, &a).await, two_points);

    earn_points_with_cannon(&app, &a, &b, &[2]).await;
    let three_points = get_state(&app, &a).await;
    assert_eq!(player(&three_points, &a["player_id"])["combat_points"], 3);
    let (status, error) = gameplay_endpoint(&app, &a, "action", volley(&[99])).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "{error}");
    assert!(error["error"].as_str().unwrap().contains("от 2 до 20"));
    assert_gameplay_unchanged(get_state(&app, &a).await, three_points);

    earn_points_with_cannon(&app, &a, &b, &[20, 21]).await;
    let (status, two_shells) = gameplay_endpoint(&app, &a, "action", volley(&[99, 98])).await;
    assert_eq!(status, StatusCode::OK, "{two_shells}");
    let own = player(&two_shells, &a["player_id"]);
    assert_eq!(own["combat_points"], 0);
    assert_eq!(own["stats"]["points_spent"], 5);
    assert_eq!(own["inventory"]["multishot"], 1);
    assert_eq!(two_shells["current_player_id"], b["player_id"]);
    for cell in [99, 98] { assert_eq!(player(&two_shells, &b["player_id"])["board"]["cells"][cell], "water"); }

    assert_eq!(gameplay_endpoint(&app, &b, "action", json!({"weapon":"pass"})).await.0, StatusCode::OK);
    earn_points_with_cannon(&app, &a, &b, &[3, 22, 24, 25]).await;
    let eight_points = get_state(&app, &a).await;
    assert_eq!(player(&eight_points, &a["player_id"])["combat_points"], 8);
    let (status, three_shells) = gameplay_endpoint(&app, &a, "action", volley(&[97, 96, 95])).await;
    assert_eq!(status, StatusCode::OK, "{three_shells}");
    let own = player(&three_shells, &a["player_id"]);
    assert_eq!(own["combat_points"], 0);
    assert_eq!(own["stats"]["points_spent"], 13);
    assert_eq!(own["inventory"]["multishot"], 0);
    assert_eq!(three_shells["current_player_id"], b["player_id"]);
    for cell in [97, 96, 95] { assert_eq!(player(&three_shells, &b["player_id"])["board"]["cells"][cell], "water"); }
}
