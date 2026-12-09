use abyss_server::{application, Config};
use axum::{body::Body, http::{Request, StatusCode}, Router};
use http_body_util::BodyExt;
use serde_json::{json, Value};
use std::{path::PathBuf, time::{Duration, SystemTime, UNIX_EPOCH}};
use tower::ServiceExt;

async fn call(app: &Router, method: &str, path: &str, token: Option<&str>, body: Value) -> (StatusCode, Value) {
    let mut request = Request::builder().method(method).uri(path).header("content-type", "application/json");
    if let Some(token) = token { request = request.header("authorization", format!("Bearer {token}")); }
    let response = app.clone().oneshot(request.body(if method == "GET" { Body::empty() } else { Body::from(body.to_string()) }).unwrap()).await.unwrap();
    let status = response.status();
    let bytes = response.into_body().collect().await.unwrap().to_bytes();
    (status, serde_json::from_slice(&bytes).unwrap())
}
async fn profile(app: &Router, name: &str) -> Value {
    let (status, value) = call(app, "POST", "/api/profiles", None, json!({"nickname":name})).await;
    assert_eq!(status, StatusCode::OK, "{value}"); value
}
async fn create(app: &Router, profile: Option<&Value>, name: &str, bots: usize) -> Value {
    let mut body = json!({"name":"Rating integration","nickname":name,"mode":"classic","bots":bots});
    if let Some(profile) = profile { body["profile_id"] = profile["profile_id"].clone(); body["profile_token"] = profile["profile_token"].clone(); }
    let (status, value) = call(app, "POST", "/api/rooms", profile.and_then(|p| p["profile_token"].as_str()), body).await;
    assert_eq!(status, StatusCode::OK, "{value}"); value
}
async fn join(app: &Router, room: &Value, profile: Option<&Value>, name: &str) -> Value {
    let mut body = json!({"nickname":name});
    if let Some(profile) = profile { body["profile_id"] = profile["profile_id"].clone(); body["profile_token"] = profile["profile_token"].clone(); }
    let (status, value) = call(app, "POST", &format!("/api/rooms/{}/join", room["room_id"].as_str().unwrap()), profile.and_then(|p| p["profile_token"].as_str()), body).await;
    assert_eq!(status, StatusCode::OK, "{value}"); value
}
async fn command(app: &Router, session: &Value, command: &str, body: Value) -> (StatusCode, Value) {
    call(app, "POST", &format!("/api/rooms/{}/{command}", session["room_id"].as_str().unwrap()), session["token"].as_str(), body).await
}
async fn state(app: &Router, session: &Value) -> Value {
    let (status, value) = call(app, "GET", &format!("/api/rooms/{}/state", session["room_id"].as_str().unwrap()), session["token"].as_str(), Value::Null).await;
    assert_eq!(status, StatusCode::OK, "{value}"); value
}
async fn begin(app: &Router, sessions: &[&Value]) -> Value {
    for session in sessions {
        assert_eq!(command(app, session, "ready", json!({"ready":true})).await.0, StatusCode::OK);
    }
    let (status, value) = command(app, sessions[0], "start", Value::Null).await;
    assert_eq!(status, StatusCode::OK, "{value}"); value
}
fn player<'a>(view: &'a Value, session: &Value) -> &'a Value {
    view["players"].as_array().unwrap().iter().find(|player| player["id"] == session["player_id"]).unwrap()
}
fn temp_path(label: &str) -> PathBuf {
    std::env::temp_dir().join(format!("abyss-api-rating-{label}-{}", SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos())).join("ratings.json")
}

#[tokio::test(start_paused = true)]
async fn profiles_are_authenticated_and_clients_cannot_set_ratings() {
    let app = application(Config::default());
    let a = profile(&app, "Alpha").await;
    let b = profile(&app, "Bravo").await;
    assert_eq!(a["profile"]["rating"], 1000);
    assert_eq!(a["profile"]["level"], 4);
    assert_eq!(a["profile"]["level_floor"], 901);
    assert_eq!(a["profile"]["next_level_rating"], 1051);
    assert_eq!(a["profile"]["games"], 0);
    assert!(a["profile"]["position"].is_null());
    assert_eq!(a["profile_id"].as_str().unwrap().len(), 32);
    assert_eq!(a["profile_token"].as_str().unwrap().len(), 64);
    assert_eq!(call(&app, "GET", "/api/profiles/me", None, Value::Null).await.0, StatusCode::UNAUTHORIZED);
    let (_, own) = call(&app, "GET", "/api/profiles/me", b["profile_token"].as_str(), Value::Null).await;
    assert_eq!(own["profile"]["id"], b["profile_id"]);
    assert_eq!(call(&app, "POST", "/api/profiles/me", a["profile_token"].as_str(), json!({"nickname":"Alpha", "rating":9999})).await.0, StatusCode::BAD_REQUEST);
    let (status, renamed) = call(&app, "POST", "/api/profiles/me", a["profile_token"].as_str(), json!({"nickname":"New Alpha"})).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(renamed["profile"]["nickname"], "New Alpha");
    assert_eq!(renamed["profile"]["rating"], 1000);
    let forged = json!({"name":"Forged", "nickname":"Alpha", "mode":"classic", "profile_id":a["profile_id"], "profile_token":b["profile_token"]});
    assert_eq!(call(&app, "POST", "/api/rooms", b["profile_token"].as_str(), forged).await.0, StatusCode::UNAUTHORIZED);
    let room = create(&app, Some(&a), "New Alpha", 0).await;
    let guest = join(&app, &room, Some(&b), "Bravo").await;
    let view = state(&app, &guest).await;
    let text = view.to_string();
    assert!(!text.contains(a["profile_token"].as_str().unwrap()));
    assert!(!text.contains(b["profile_token"].as_str().unwrap()));
    assert!(!text.contains("secret_hash"));
    assert!(player(&view, &room)["board"]["ships"].as_array().unwrap().is_empty());
    assert_eq!(view["rating"]["rated"], true);
    assert_eq!(player(&view, &room)["rating"]["value"], 1000);
    assert_eq!(player(&view, &room)["rating"]["level"], 4);
}

#[tokio::test(start_paused = true)]
async fn leaderboard_and_settled_projection_publish_level_four_for_a_1000_rating() {
    let app=application(Config::default());
    let a=profile(&app,"Alpha").await;
    let b=profile(&app,"Bravo").await;
    let c=profile(&app,"Charlie").await;
    let host=create(&app,Some(&a),"Alpha",0).await;
    let first_out=join(&app,&host,Some(&b),"Bravo").await;
    let middle=join(&app,&host,Some(&c),"Charlie").await;
    begin(&app,&[&host,&first_out,&middle]).await;
    assert_eq!(command(&app,&first_out,"leave",Value::Null).await.0,StatusCode::OK);
    assert_eq!(command(&app,&middle,"leave",Value::Null).await.0,StatusCode::OK);
    let finished=state(&app,&host).await;
    let unchanged=player(&finished,&middle);
    assert_eq!(unchanged["rating"]["after"],1000);
    assert_eq!(unchanged["rating"]["value"],1000);
    assert_eq!(unchanged["rating"]["level"],4);
    let (_,leaders)=call(&app,"GET","/api/leaderboard",None,Value::Null).await;
    let profile=leaders["players"].as_array().unwrap().iter().find(|p|p["id"]==c["profile_id"]).unwrap();
    assert_eq!(profile["rating"],1000);
    assert_eq!(profile["level"],4);
    assert_eq!(profile["level_floor"],901);
    assert_eq!(profile["next_level_rating"],1051);
}

#[tokio::test(start_paused = true)]
async fn final_result_is_persistent_exactly_once_and_final_hulls_are_public() {
    let path = temp_path("durable");
    let config = Config { rating_file: Some(path.clone()), ..Config::default() };
    let app = application(config.clone());
    let a = profile(&app, "Alpha").await;
    let b = profile(&app, "Bravo").await;
    let host = create(&app, Some(&a), "Alpha", 0).await;
    let guest = join(&app, &host, Some(&b), "Bravo").await;
    let started = begin(&app, &[&host, &guest]).await;
    assert_eq!(started["rating"]["status"], "active");
    assert_eq!(player(&started, &host)["rating"]["before"], 1000);
    assert_eq!(started["reveal_all"], false);
    assert_eq!(command(&app, &guest, "leave", Value::Null).await.0, StatusCode::OK);
    let finished = state(&app, &host).await;
    assert_eq!(finished["phase"], "finished");
    assert_eq!(finished["reveal_all"], true);
    assert_eq!(finished["reveal_duration_ms"], 10000);
    assert!(finished["finished_at_ms"].as_u64().unwrap() > 0);
    assert_eq!(finished["rating"]["status"], "settled");
    assert_eq!(player(&finished, &host)["place"], 1);
    assert_eq!(player(&finished, &guest)["place"], 2);
    assert_eq!(player(&finished, &host)["rating"]["delta"], 16);
    assert_eq!(player(&finished, &guest)["rating"]["delta"], -16);
    assert!(finished["players"].as_array().unwrap().iter().all(|p| p["board"]["ships"].as_array().unwrap().len() == 10));
    for _ in 0..5 {
        assert_eq!(player(&state(&app, &host).await, &host)["rating"]["games"], 1);
    }
    let (status, error) = call(&app, "POST", &format!("/api/rooms/{}/join",host["room_id"].as_str().unwrap()),
        None,json!({"nickname":"Observer"})).await;
    assert_eq!(status,StatusCode::BAD_REQUEST,"{error}");
    assert_eq!(state(&app, &host).await["reveal_all"], true);
    let (_, leaders) = call(&app, "GET", "/api/leaderboard", None, Value::Null).await;
    assert_eq!(leaders["players"].as_array().unwrap().len(), 2);
    assert_eq!(leaders["players"][0]["rating"], 1016);
    assert!(!leaders.to_string().contains(a["profile_token"].as_str().unwrap()));
    drop(app);
    let restarted = application(config);
    let (_, health) = call(&restarted, "GET", "/api/health", None, Value::Null).await;
    assert_eq!(health["server_id"], a["server_id"]);
    assert_eq!(health["rating_persistent"], true);
    let (status, loaded) = call(&restarted, "GET", "/api/profiles/me", a["profile_token"].as_str(), Value::Null).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(loaded["profile"]["rating"], 1016);
    assert_eq!(loaded["profile"]["games"], 1);
    assert_eq!(loaded["profile"]["wins"], 1);
    let disk = std::fs::read_to_string(&path).unwrap();
    assert!(!disk.contains(a["profile_token"].as_str().unwrap()));
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

#[tokio::test(start_paused = true)]
async fn bot_anonymous_and_duplicate_profile_matches_are_unranked() {
    for mode in ["bots", "anonymous", "duplicate"] {
        let app = application(Config { bot_delay_ms: 60_000, ..Config::default() });
        let a = profile(&app, "Alpha").await;
        let host = create(&app, Some(&a), "Alpha", usize::from(mode == "bots")).await;
        let guest = if mode == "bots" { None } else { Some(join(&app, &host, if mode == "duplicate" { Some(&a) } else { None }, "Bravo").await) };
        let mut sessions = vec![&host]; if let Some(guest) = &guest { sessions.push(guest); }
        let started = begin(&app, &sessions).await;
        assert_eq!(started["rating"]["rated"], false, "{mode}");
        assert_eq!(started["rating"]["status"], "unranked");
        assert!(started["rating"]["reason"].as_str().unwrap().len() > 5);
        if let Some(guest) = &guest {
            command(&app, guest, "leave", Value::Null).await;
            assert_eq!(state(&app, &host).await["rating"]["status"], "unranked");
        } else { command(&app, &host, "leave", Value::Null).await; }
        let (_, own) = call(&app, "GET", "/api/profiles/me", a["profile_token"].as_str(), Value::Null).await;
        assert_eq!(own["profile"]["rating"], 1000);
        assert_eq!(own["profile"]["games"], 0);
    }
}

#[tokio::test(start_paused = true)]
async fn profile_cannot_enter_two_active_ranked_results_at_once() {
    let app = application(Config::default());
    let a = profile(&app, "Alpha").await;
    let b = profile(&app, "Bravo").await;
    let c = profile(&app, "Charlie").await;
    let first = create(&app, Some(&a), "Alpha", 0).await;
    let rival = join(&app, &first, Some(&b), "Bravo").await;
    begin(&app, &[&first, &rival]).await;
    let second = create(&app, Some(&a), "Alpha", 0).await;
    let rival2 = join(&app, &second, Some(&c), "Charlie").await;
    for session in [&second, &rival2] { command(&app, session, "ready", json!({"ready":true})).await; }
    let before = state(&app, &second).await;
    let (status, error) = command(&app, &second, "start", Value::Null).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert!(error["error"].as_str().unwrap().contains("другом рейтинговом"));
    let after = state(&app, &second).await;
    assert_eq!(after["phase"], "lobby");
    assert_eq!(after["revision"], before["revision"]);
    command(&app, &rival, "leave", Value::Null).await;
    let (status, started) = command(&app, &second, "start", Value::Null).await;
    assert_eq!(status, StatusCode::OK, "{started}");
    assert_eq!(player(&started, &second)["rating"]["before"], 1016);
}

#[tokio::test(start_paused = true)]
async fn damaged_rating_file_is_reported_without_breaking_unranked_play() {
    let path = temp_path("corrupt");
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    std::fs::write(&path, "corrupt original").unwrap();
    let app = application(Config { rating_file: Some(path.clone()), ..Config::default() });
    let (_, health) = call(&app, "GET", "/api/health", None, Value::Null).await;
    assert_eq!(health["rating_available"], false);
    assert_eq!(call(&app, "POST", "/api/profiles", None, json!({"nickname":"Alpha"})).await.0, StatusCode::SERVICE_UNAVAILABLE);
    assert_eq!(call(&app, "GET", "/api/leaderboard", None, Value::Null).await.0, StatusCode::SERVICE_UNAVAILABLE);
    let host = create(&app, None, "Alpha", 0).await;
    let guest = join(&app, &host, None, "Bravo").await;
    assert_eq!(begin(&app, &[&host, &guest]).await["rating"]["rated"], false);
    assert_eq!(std::fs::read_to_string(&path).unwrap(), "corrupt original");
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

#[tokio::test(start_paused = true)]
async fn failed_final_write_stays_pending_and_settles_without_another_game_revision() {
    let path = temp_path("retry");
    let app = application(Config { rating_file: Some(path.clone()), ..Config::default() });
    let a = profile(&app, "Alpha").await;
    let b = profile(&app, "Bravo").await;
    let host = create(&app, Some(&a), "Alpha", 0).await;
    let guest = join(&app, &host, Some(&b), "Bravo").await;
    begin(&app, &[&host, &guest]).await;
    std::fs::remove_file(&path).unwrap();
    std::fs::create_dir(&path).unwrap();
    assert_eq!(command(&app, &guest, "leave", Value::Null).await.0, StatusCode::OK);
    let pending = state(&app, &host).await;
    assert_eq!(pending["phase"], "finished");
    assert_eq!(pending["rating"]["status"], "pending");
    assert!(player(&pending, &host)["rating"]["delta"].is_null());
    assert_eq!(player(&pending, &host)["rating"]["value"], 1000);
    assert_eq!(player(&pending, &host)["rating"]["games"], 0);
    std::fs::remove_dir(&path).unwrap();
    tokio::time::sleep(Duration::from_millis(5150)).await;
    let settled = state(&app, &host).await;
    assert_eq!(settled["rating"]["status"], "settled");
    assert_eq!(settled["revision"], pending["revision"]);
    assert_eq!(settled["finished_at_ms"], pending["finished_at_ms"]);
    assert_eq!(player(&settled, &host)["rating"]["delta"], 16);
    assert_eq!(player(&settled, &host)["rating"]["games"], 1);
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

#[tokio::test(start_paused = true)]
async fn completed_room_cleanup_waits_for_durable_rating_after_everyone_leaves() {
    let path=temp_path("departed-pending");
    let config=Config {rating_file:Some(path.clone()),..Config::default()};
    let app=application(config.clone());
    let a=profile(&app,"Alpha").await;
    let b=profile(&app,"Bravo").await;
    let host=create(&app,Some(&a),"Alpha",0).await;
    let guest=join(&app,&host,Some(&b),"Bravo").await;
    begin(&app,&[&host,&guest]).await;
    std::fs::remove_file(&path).unwrap();
    std::fs::create_dir(&path).unwrap();
    assert_eq!(command(&app,&guest,"leave",Value::Null).await.0,StatusCode::OK);
    assert_eq!(state(&app,&host).await["rating"]["status"],"pending");
    assert_eq!(command(&app,&host,"leave",Value::Null).await.0,StatusCode::OK);
    let state_path=format!("/api/rooms/{}/state",host["room_id"].as_str().unwrap());
    tokio::time::sleep(Duration::from_secs(121)).await;
    // Both sessions are gone, but the unsaved result is still retained privately.
    assert_eq!(call(&app,"GET",&state_path,host["token"].as_str(),Value::Null).await.0,StatusCode::UNAUTHORIZED);
    assert_eq!(call(&app,"GET","/api/rooms",None,Value::Null).await.1["rooms"],json!([]));
    std::fs::remove_dir(&path).unwrap();
    tokio::time::sleep(Duration::from_secs(6)).await;
    assert_eq!(call(&app,"GET",&state_path,host["token"].as_str(),Value::Null).await.0,StatusCode::NOT_FOUND);
    let reopened=application(config);
    let (_,own)=call(&reopened,"GET","/api/profiles/me",a["profile_token"].as_str(),Value::Null).await;
    assert_eq!(own["profile"]["rating"],1016);
    assert_eq!(own["profile"]["games"],1);
    assert_eq!(own["profile"]["wins"],1);
    let (_,other)=call(&reopened,"GET","/api/profiles/me",b["profile_token"].as_str(),Value::Null).await;
    assert_eq!(other["profile"]["rating"],984);
    assert_eq!(other["profile"]["games"],1);
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}
