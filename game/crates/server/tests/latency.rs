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
    (status, serde_json::from_slice(&bytes).unwrap())
}
async fn create(app: &Router, bots: usize) -> Value {
    let (status, body) = call(
        app,
        "POST",
        "/api/rooms",
        None,
        json!({"name":"LATENCY", "nickname":"МАЯК", "mode":"advanced", "bots":bots}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}
async fn join(app: &Router, host: &Value, nickname: &str, spectator: bool) -> Value {
    let (status, body) = call(
        app,
        "POST",
        &format!("/api/rooms/{}/join", host["room_id"].as_str().unwrap()),
        None,
        json!({"nickname":nickname,"spectator":spectator}),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}
async fn endpoint(app: &Router, session: &Value, suffix: &str, body: Value) -> (StatusCode, Value) {
    call(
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
    .await
}
async fn state(app: &Router, session: &Value) -> Value {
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
fn player<'a>(view: &'a Value, session: &Value) -> &'a Value {
    view["players"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["id"] == session["player_id"])
        .unwrap()
}

#[tokio::test]
async fn latency_is_visible_to_peers_without_changing_game_or_private_views() {
    let app = application(Config::default());
    let a = create(&app, 0).await;
    let b = join(&app, &a, "РИФ", false).await;
    endpoint(&app, &a, "ready", json!({"ready":true})).await;
    endpoint(&app, &b, "ready", json!({"ready":true})).await;
    let (status, before) = endpoint(&app, &a, "start", Value::Null).await;
    assert_eq!(status, StatusCode::OK);
    let (status, accepted) = endpoint(&app, &a, "latency", json!({"rtt_ms":87.6})).await;
    assert_eq!(status, StatusCode::OK, "{accepted}");
    assert_eq!(accepted["ping_ms"], 88);
    let after = state(&app, &b).await;
    for field in ["revision", "events", "current_player_id", "round", "phase"] {
        assert_eq!(after[field], before[field], "{field}");
    }
    assert!(
        after["turn_deadline_ms"]
            .as_u64()
            .unwrap()
            .abs_diff(before["turn_deadline_ms"].as_u64().unwrap())
            <= 5
    );
    let a_public = player(&after, &a);
    assert_eq!(a_public["ping_ms"], 88);
    assert_eq!(a_public["connection_status"], "online");
    assert_eq!(a_public["connected"], true);
    assert_eq!(a_public["board"]["ships"].as_array().unwrap().len(), 0);
    assert!(a_public["inventory"].is_null());
    assert_eq!(
        player(&after, &b)["board"]["ships"]
            .as_array()
            .unwrap()
            .len(),
        10
    );
    assert!(!after.to_string().contains(a["token"].as_str().unwrap()));
    assert!(!after.to_string().contains(b["token"].as_str().unwrap()));
}

#[tokio::test]
async fn latency_reports_are_authenticated_and_cannot_target_another_identity() {
    let app = application(Config::default());
    let a = create(&app, 0).await;
    let b = join(&app, &a, "РИФ", false).await;
    let path = format!("/api/rooms/{}/latency", a["room_id"].as_str().unwrap());
    assert_eq!(
        call(&app, "POST", &path, None, json!({"rtt_ms":42}))
            .await
            .0,
        StatusCode::UNAUTHORIZED
    );
    assert_eq!(
        call(
            &app,
            "POST",
            &path,
            Some(&"a".repeat(64)),
            json!({"rtt_ms":42})
        )
        .await
        .0,
        StatusCode::UNAUTHORIZED
    );
    assert_eq!(
        endpoint(
            &app,
            &a,
            "latency",
            json!({"rtt_ms":42,"player_id":b["player_id"]})
        )
        .await
        .0,
        StatusCode::BAD_REQUEST
    );
    assert_eq!(
        endpoint(&app, &a, "latency", json!({"rtt_ms":"NaN"}))
            .await
            .0,
        StatusCode::BAD_REQUEST
    );
    let before = state(&app, &a).await;
    assert!(player(&before, &b)["ping_ms"].is_null());
    assert_eq!(
        endpoint(&app, &b, "latency", json!({"rtt_ms":123})).await.0,
        StatusCode::OK
    );
    let after = state(&app, &a).await;
    assert_eq!(player(&after, &b)["ping_ms"], 123);
    assert!(player(&after, &a)["ping_ms"].is_null());
    assert_eq!(after["revision"], before["revision"]);
}

#[tokio::test]
async fn latency_values_are_bounded_and_reporting_is_throttled_per_session() {
    let app = application(Config::default());
    let a = create(&app, 0).await;
    let b = join(&app, &a, "РИФ", false).await;
    let before = state(&app, &a).await;
    let (status, low) = endpoint(&app, &a, "latency", json!({"rtt_ms":-500})).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(low["ping_ms"], 0);
    let (status, _) = endpoint(&app, &a, "latency", json!({"rtt_ms":10})).await;
    assert_eq!(status, StatusCode::TOO_MANY_REQUESTS);
    let (status, high) = endpoint(&app, &b, "latency", json!({"rtt_ms":1e12})).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(high["ping_ms"], 10000);
    let after = state(&app, &a).await;
    assert_eq!(after["revision"], before["revision"]);
    assert_eq!(player(&after, &a)["ping_ms"], 0);
    assert_eq!(player(&after, &b)["ping_ms"], 10000);
}

#[tokio::test]
async fn bots_and_late_spectators_do_not_create_fabricated_player_latency() {
    let app = application(Config::default());
    let a = create(&app, 1).await;
    let watcher = join(&app, &a, "НАБЛЮДАТЕЛЬ", true).await;
    let before = state(&app, &a).await;
    let bot = before["players"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["bot"] == true)
        .unwrap();
    assert!(bot["ping_ms"].is_null());
    assert_eq!(bot["connected"], true);
    assert_eq!(bot["connection_status"], "server");
    assert_eq!(
        endpoint(&app, &watcher, "latency", json!({"rtt_ms":44}))
            .await
            .0,
        StatusCode::OK
    );
    let after = state(&app, &watcher).await;
    assert_eq!(after["role"], "spectator");
    assert_eq!(after["revision"], before["revision"]);
    assert_eq!(after["players"].as_array().unwrap().len(), 2);
    assert!(after["players"]
        .as_array()
        .unwrap()
        .iter()
        .all(|p| p["board"]["ships"].as_array().unwrap().is_empty()));
}

#[tokio::test]
async fn leaving_a_battle_clears_the_departed_players_connection() {
    let app = application(Config::default());
    let a = create(&app, 0).await;
    let b = join(&app, &a, "РИФ", false).await;
    let c = join(&app, &a, "ШТИЛЬ", false).await;
    for s in [&a, &b, &c] {
        assert_eq!(
            endpoint(&app, s, "ready", json!({"ready":true})).await.0,
            StatusCode::OK
        );
    }
    assert_eq!(
        endpoint(&app, &a, "start", Value::Null).await.0,
        StatusCode::OK
    );
    assert_eq!(
        endpoint(&app, &b, "latency", json!({"rtt_ms":99})).await.0,
        StatusCode::OK
    );
    assert_eq!(
        endpoint(&app, &b, "leave", Value::Null).await.0,
        StatusCode::OK
    );
    let view = state(&app, &a).await;
    let left = player(&view, &b);
    assert_eq!(left["connection_status"], "offline");
    assert_eq!(left["connected"], false);
    assert!(left["ping_ms"].is_null());
}
