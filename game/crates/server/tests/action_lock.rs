use abyss_server::{application, Config};
use axum::{body::Body, http::{Request, StatusCode}, Router};
use http_body_util::BodyExt;
use serde_json::{json, Value};
use std::time::Duration;
use tower::ServiceExt;

async fn request(app:&Router, method:&str, path:&str, token:Option<&str>, body:Value)->(StatusCode,Value) {
    let mut builder=Request::builder().method(method).uri(path).header("content-type","application/json");
    if let Some(token)=token {builder=builder.header("authorization",format!("Bearer {token}"));}
    let response=app.clone().oneshot(builder.body(if method=="GET" {Body::empty()} else {Body::from(body.to_string())}).unwrap()).await.unwrap();
    let status=response.status();let bytes=response.into_body().collect().await.unwrap().to_bytes();
    (status,serde_json::from_slice(&bytes).unwrap())
}
async fn command(app:&Router,session:&Value,route:&str,body:Value)->(StatusCode,Value) {
    request(app,"POST",&format!("/api/rooms/{}/{route}",session["room_id"].as_str().unwrap()),session["token"].as_str(),body).await
}
async fn state(app:&Router,session:&Value)->Value {
    let (status,view)=request(app,"GET",&format!("/api/rooms/{}/state",session["room_id"].as_str().unwrap()),session["token"].as_str(),Value::Null).await;
    assert_eq!(status,StatusCode::OK,"{view}");view
}
fn fleet()->Value {json!([[0,1,2,3],[20,21,22],[24,25,26],[40,41],[43,44],[46,47],[60],[62],[64],[66]])}
async fn setup(with_watcher:bool)->(Router,Value,Value,Option<Value>) {
    let app=application(Config::default());
    let (status,a)=request(&app,"POST","/api/rooms",None,
        json!({"name":"Action clock","nickname":"Alpha","mode":"advanced","bots":0})).await;
    assert_eq!(status,StatusCode::OK,"{a}");
    let path=format!("/api/rooms/{}/join",a["room_id"].as_str().unwrap());
    let (status,b)=request(&app,"POST",&path,None,json!({"nickname":"Bravo"})).await;
    assert_eq!(status,StatusCode::OK,"{b}");
    let watcher=if with_watcher {
        let (status,w)=request(&app,"POST",&path,None,json!({"nickname":"Observer","spectator":true})).await;
        assert_eq!(status,StatusCode::OK,"{w}");Some(w)
    } else {None};
    for session in [&a,&b] {
        assert_eq!(command(&app,session,"fleet",json!({"ships":fleet(),"mines":[],"aa":[]})).await.0,StatusCode::OK);
        assert_eq!(command(&app,session,"ready",json!({"ready":true})).await.0,StatusCode::OK);
    }
    assert_eq!(command(&app,&a,"start",Value::Null).await.0,StatusCode::OK);
    (app,a,b,watcher)
}
fn shot(target:&Value,cell:usize)->Value {
    json!({"weapon":"cannon","target_id":target["player_id"],"x":cell%10,"y":cell/10})
}
async fn release(app:&Router,session:&Value,view:&Value)->Value {
    if let Some(end)=view["pending_action"]["ends_at_ms"].as_u64() {
        tokio::time::sleep(Duration::from_millis(end.saturating_sub(view["server_time_ms"].as_u64().unwrap())+15)).await;
    }
    let view=state(app,session).await;
    assert!(view["pending_action"].is_null(),"{view}");view
}
fn gameplay(mut view:Value)->Value {
    view.as_object_mut().unwrap().remove("server_time_ms");view
}

#[tokio::test]
async fn real_http_hit_combo_waits_for_animation_and_then_remains_with_the_shooter() {
    let (app,a,b,_)=setup(false).await;
    let before=state(&app,&a).await;
    let (status,locked)=command(&app,&a,"action",shot(&b,0)).await;
    assert_eq!(status,StatusCode::OK,"{locked}");
    assert_eq!(locked["revision"].as_u64().unwrap(),before["revision"].as_u64().unwrap()+1);
    assert_eq!(locked["current_player_id"],a["player_id"]);
    assert_eq!(locked["pending_action"]["actor_id"],a["player_id"]);
    assert_eq!(locked["pending_action"]["action_id"],locked["revision"]);
    assert_eq!(locked["turn_deadline_ms"],0);
    let event=locked["events"].as_array().unwrap().iter().find(|e|e["kind"]=="attack").unwrap();
    assert_eq!(event["animation"]["impact_offsets_ms"],json!([{"cell":0,"at_ms":650}]));
    for (actor,action) in [(&a,shot(&b,1)),(&a,json!({"weapon":"pass"})),(&b,json!({"weapon":"pass"}))] {
        let (status,error)=command(&app,actor,"action",action).await;
        assert_eq!(status,StatusCode::CONFLICT,"{error}");
        assert_eq!(error["code"],"animation_in_progress");
        assert_eq!(gameplay(state(&app,&a).await),gameplay(locked.clone()));
    }
    let ready=release(&app,&a,&locked).await;
    assert_eq!(ready["revision"],locked["revision"]);
    assert_eq!(ready["current_player_id"],a["player_id"]);
    assert!(ready["turn_deadline_ms"].as_u64().unwrap()>ready["server_time_ms"].as_u64().unwrap()+44_000);
    let (status,next)=command(&app,&a,"action",shot(&b,1)).await;
    assert_eq!(status,StatusCode::OK,"{next}");
    assert_eq!(next["players"][0]["stats"]["hits"],2);
}

#[tokio::test]
async fn real_http_miss_holds_old_actor_then_releases_the_next_turn_with_a_fresh_timer() {
    let (app,a,b,_)=setup(false).await;
    let (status,locked)=command(&app,&a,"action",shot(&b,99)).await;
    assert_eq!(status,StatusCode::OK,"{locked}");
    assert_eq!(locked["current_player_id"],a["player_id"]);
    assert_eq!(locked["turn_deadline_ms"],0);
    let (status,error)=command(&app,&b,"action",json!({"weapon":"pass"})).await;
    assert_eq!(status,StatusCode::CONFLICT,"{error}");
    let ready=release(&app,&b,&locked).await;
    assert_eq!(ready["revision"],locked["revision"]);
    assert_eq!(ready["current_player_id"],b["player_id"]);
    assert!(ready["turn_deadline_ms"].as_u64().unwrap()>ready["server_time_ms"].as_u64().unwrap()+44_000);
    assert_eq!(command(&app,&b,"action",json!({"weapon":"pass"})).await.0,StatusCode::OK);
    let before=state(&app,&a).await;
    assert_eq!(command(&app,&a,"action",shot(&b,99)).await.0,StatusCode::BAD_REQUEST);
    assert_eq!(gameplay(state(&app,&a).await),gameplay(before));
}

#[tokio::test(start_paused=true)]
async fn cleared_water_and_old_hits_reject_cannon_without_mutating_the_match() {
    let (app,a,b,_)=setup(false).await;
    for cell in 0..4 {
        let (status,view)=command(&app,&a,"action",shot(&b,cell)).await;
        assert_eq!(status,StatusCode::OK,"{view}");release(&app,&a,&view).await;
    }
    let before=state(&app,&a).await;
    assert_eq!(before["players"][1]["board"]["cells"][4],"cleared_water");
    for cell in [0,3,4,10,14] {
        let (status,error)=command(&app,&a,"action",shot(&b,cell)).await;
        assert_eq!(status,StatusCode::BAD_REQUEST,"{error}");
        assert_eq!(gameplay(state(&app,&a).await),gameplay(before.clone()));
    }
}

#[tokio::test(start_paused=true)]
async fn final_attack_is_hidden_from_catalog_but_existing_sessions_keep_their_final_review() {
    let (app,a,b,watcher)=setup(true).await;let watcher=watcher.unwrap();
    let cells:Vec<_>=fleet().as_array().unwrap().iter().flat_map(|ship|ship.as_array().unwrap().iter().map(|cell|cell.as_u64().unwrap()as usize)).collect();
    for &cell in &cells[..19] {
        let (status,view)=command(&app,&a,"action",shot(&b,cell)).await;
        assert_eq!(status,StatusCode::OK,"{view}");release(&app,&a,&view).await;
    }
    let (status,locked)=command(&app,&a,"action",shot(&b,cells[19])).await;
    assert_eq!(status,StatusCode::OK,"{locked}");
    assert_eq!(locked["phase"],"battle");assert!(!locked["pending_action"].is_null());
    let seen=state(&app,&watcher).await;
    assert_eq!(seen["reveal_all"],false);assert!(seen["winner_id"].is_null());
    assert!(seen["players"][0]["board"]["ships"].as_array().unwrap().is_empty());
    assert!(!seen["events"].as_array().unwrap().iter().any(|e|e["kind"]=="victory"));
    let (_,catalog)=request(&app,"GET","/api/rooms",None,Value::Null).await;
    assert_eq!(catalog["rooms"],json!([]));
    let (_,servers)=request(&app,"GET","/api/servers",None,Value::Null).await;
    assert_eq!(servers["servers"][0]["rooms"],0);
    assert_eq!(servers["servers"][0]["players"],0);
    let path=format!("/api/rooms/{}/join",a["room_id"].as_str().unwrap());
    assert_eq!(request(&app,"POST",&path,None,json!({"nickname":"Too late"})).await.0,StatusCode::BAD_REQUEST);
    let finished=release(&app,&watcher,&seen).await;
    assert_eq!(finished["revision"],locked["revision"]);
    assert_eq!(finished["phase"],"finished");assert_eq!(finished["reveal_all"],true);
    assert_eq!(finished["reveal_duration_ms"],10_000);
    assert_eq!(finished["players"][0]["board"]["ships"].as_array().unwrap().len(),10);
    assert_eq!(command(&app,&a,"leave",Value::Null).await.0,StatusCode::OK);
    assert_eq!(command(&app,&b,"leave",Value::Null).await.0,StatusCode::OK);
    assert_eq!(state(&app,&watcher).await["phase"],"finished");
    assert_eq!(command(&app,&watcher,"leave",Value::Null).await.0,StatusCode::OK);
    assert_eq!(request(&app,"GET",&format!("/api/rooms/{}/state",a["room_id"].as_str().unwrap()),a["token"].as_str(),Value::Null).await.0,StatusCode::NOT_FOUND);
}

#[tokio::test(start_paused=true)]
async fn inactive_finished_room_expires_but_an_active_participant_can_keep_reading_results() {
    let (app,a,b,_)=setup(false).await;
    assert_eq!(command(&app,&b,"leave",Value::Null).await.0,StatusCode::OK);
    assert_eq!(state(&app,&a).await["phase"],"finished");
    for _ in 0..2 {
        tokio::time::sleep(Duration::from_secs(119)).await;
        assert_eq!(state(&app,&a).await["phase"],"finished");
    }
    tokio::time::sleep(Duration::from_secs(121)).await;
    assert_eq!(request(&app,"GET",&format!("/api/rooms/{}/state",a["room_id"].as_str().unwrap()),a["token"].as_str(),Value::Null).await.0,StatusCode::NOT_FOUND);
}
