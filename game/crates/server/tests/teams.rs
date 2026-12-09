use abyss_server::{application,Config};
use axum::{body::Body,http::{Request,StatusCode},Router};
use http_body_util::BodyExt;
use serde_json::{json,Value};
use tower::ServiceExt;
use std::time::Duration;

async fn call(app:&Router,method:&str,path:&str,token:Option<&str>,body:Value)->(StatusCode,Value){
    let mut r=Request::builder().method(method).uri(path).header("content-type","application/json");
    if let Some(t)=token{r=r.header("authorization",format!("Bearer {t}"));}
    let response=app.clone().oneshot(r.body(if method=="GET"{Body::empty()}else{Body::from(body.to_string())}).unwrap()).await.unwrap();
    let status=response.status();let bytes=response.into_body().collect().await.unwrap().to_bytes();
    (status,serde_json::from_slice(&bytes).unwrap())
}
async fn cmd(app:&Router,s:&Value,route:&str,body:Value)->(StatusCode,Value){call(app,"POST",&format!("/api/rooms/{}/{route}",s["room_id"].as_str().unwrap()),s["token"].as_str(),body).await}
async fn get(app:&Router,s:&Value,route:&str)->Value{
    let (status,v)=call(app,"GET",&format!("/api/rooms/{}/{route}",s["room_id"].as_str().unwrap()),s["token"].as_str(),Value::Null).await;
    assert_eq!(status,StatusCode::OK,"{v}");v
}
async fn setup()->(Router,Vec<Value>){
    let app=application(Config::default());
    let (status,a)=call(&app,"POST","/api/rooms",None,json!({"name":"Teams","nickname":"Alpha","mode":"advanced","format":"teams","cursor_color":"#eeaa22"})).await;
    assert_eq!(status,StatusCode::OK,"{a}");let mut sessions=vec![a];
    for name in ["Bravo","Charlie","Delta","Observer"]{
        let (_,v)=call(&app,"POST",&format!("/api/rooms/{}/join",sessions[0]["room_id"].as_str().unwrap()),None,json!({"nickname":name,"spectator":name=="Observer"})).await;sessions.push(v);
    }
    for s in &sessions[..4]{assert_eq!(cmd(&app,s,"ready",json!({"ready":true})).await.0,StatusCode::OK);}
    let (status,v)=cmd(&app,&sessions[0],"start",Value::Null).await;assert_eq!(status,StatusCode::OK,"{v}");
    (app,sessions)
}
fn p<'a>(view:&'a Value,id:&Value)->&'a Value{view["players"].as_array().unwrap().iter().find(|p|p["id"]==id["player_id"]).unwrap()}

#[tokio::test(start_paused=true)]
async fn allies_receive_private_fleets_cursor_color_and_plans_but_opponents_never_do(){
    let (app,s)=setup().await;let before=get(&app,&s[0],"state").await;let epoch=before["planning"]["epoch"].clone();
    assert_eq!(p(&before,&s[2])["board"]["ships"].as_array().unwrap().len(),10);
    assert!(p(&before,&s[1])["board"]["ships"].as_array().unwrap().is_empty());
    let presence=json!({"planning_epoch":epoch,"weapon":"cannon","target_id":s[1]["player_id"],"x":4,"y":5,
        "cursor":{"board_id":s[1]["player_id"],"x":4.3,"y":5.7},"nickname":"Forged","cursor_color":"#ffffff"});
    assert_eq!(cmd(&app,&s[0],"presence",presence.clone()).await.0,StatusCode::OK);
    for (index,visible) in [(0,true),(2,true),(1,false),(3,false),(4,false)]{
        let result=get(&app,&s[index],"presence").await;let entries=result["team_intents"].as_array().unwrap();
        assert_eq!(entries.len(),usize::from(visible));
        if visible{assert_eq!(entries[0]["nickname"],"Alpha");assert_eq!(entries[0]["cursor_color"],"#eeaa22");assert_eq!(entries[0]["cursor"]["x"],4.3);}
    }
    let after=get(&app,&s[0],"state").await;assert_eq!(after["revision"],before["revision"]);assert_eq!(after["turn_deadline_ms"],before["turn_deadline_ms"]);
    assert_eq!(cmd(&app,&s[0],"appearance",json!({"cursor_color":"#BB44FF"})).await.0,StatusCode::OK);
    assert_eq!(get(&app,&s[2],"presence").await["team_intents"][0]["cursor_color"],"#bb44ff");
    assert_eq!(cmd(&app,&s[0],"appearance",json!({"cursor_color":"red;display:none"})).await.0,StatusCode::BAD_REQUEST);
    let order=json!({"weapon":"cannon","target_id":s[1]["player_id"],"x":4,"y":5,"planning_epoch":epoch});
    let (status,planned)=cmd(&app,&s[0],"plan",order).await;assert_eq!(status,StatusCode::OK,"{planned}");
    assert_eq!(planned["turn_deadline_ms"],before["turn_deadline_ms"]);assert!(planned["pending_action"].is_null());
    assert_eq!(get(&app,&s[2],"state").await["planning"]["plans"].as_array().unwrap().len(),1);
    assert!(get(&app,&s[1],"state").await["planning"]["plans"].as_array().unwrap().is_empty());
    tokio::time::advance(Duration::from_secs(4)).await;
    let persisted=get(&app,&s[2],"presence").await;
    assert_eq!(persisted["team_intents"][0]["committed"],true);assert!(persisted["team_intents"][0]["cursor"].is_null());
    assert_eq!(cmd(&app,&s[0],"plan/cancel",json!({"planning_epoch":epoch})).await.0,StatusCode::OK);
    assert!(get(&app,&s[2],"presence").await["team_intents"].as_array().unwrap().is_empty());
    assert_eq!(cmd(&app,&s[4],"presence",presence).await.0,StatusCode::BAD_REQUEST);
}

#[tokio::test(start_paused=true)]
async fn final_team_commit_is_atomic_rejects_stale_round_and_holds_both_teams_until_animation_finishes(){
    let(app,s)=setup().await;let before=get(&app,&s[0],"state").await;let epoch=before["planning"]["epoch"].clone();
    let order=|target:&Value|json!({"weapon":"cannon","target_id":target["player_id"],"x":9,"y":9,"planning_epoch":epoch,"expected_revision":before["revision"]});
    assert_eq!(cmd(&app,&s[0],"plan",order(&s[1])).await.0,StatusCode::OK);
    let(status,batch)=cmd(&app,&s[2],"plan",order(&s[3])).await;assert_eq!(status,StatusCode::OK,"{batch}");
    assert_eq!(batch["current_team_id"],1);assert_eq!(batch["planning"]["active"],false);assert_eq!(batch["pending_action"]["actor_ids"].as_array().unwrap().len(),2);
    for i in [0,1,2,3]{assert_eq!(cmd(&app,&s[i],"plan",order(&s[1])).await.0,StatusCode::CONFLICT);}
    let attacks:Vec<_>=batch["events"].as_array().unwrap().iter().filter(|e|e["kind"]=="attack").collect();assert_eq!(attacks.len(),2);
    assert_ne!(attacks[0]["animation"]["started_at_ms"],attacks[1]["animation"]["started_at_ms"]);
    tokio::time::advance(Duration::from_secs(3)).await;
    let next=get(&app,&s[1],"state").await;assert_eq!(next["current_team_id"],2);assert!(next["pending_action"].is_null());
    assert_eq!(cmd(&app,&s[1],"plan",order(&s[0])).await.0,StatusCode::BAD_REQUEST);
    assert_eq!(cmd(&app,&s[1],"action",json!({"weapon":"pass"})).await.0,StatusCode::BAD_REQUEST);
    assert_eq!(cmd(&app,&s[1],"plan",json!({"weapon":"pass","planning_epoch":next["planning"]["epoch"]})).await.0,StatusCode::OK);
}

#[tokio::test(start_paused=true)]
async fn presence_rate_budget_is_separate_and_inactive_team_can_share_only_its_cursor(){
    let(app,s)=setup().await;let state=get(&app,&s[1],"state").await;
    let presence=json!({"planning_epoch":state["planning"]["epoch"],"target_id":s[0]["player_id"],"weapon":"nuke","x":3,"y":3,
        "cursor":{"board_id":s[0]["player_id"],"x":3.3,"y":3.7}});
    for _ in 0..24{
        assert_eq!(cmd(&app,&s[1],"presence",presence.clone()).await.0,StatusCode::OK);
        let got=get(&app,&s[3],"presence").await;
        assert_eq!(got["team_intents"][0]["target_id"],"");assert!(!got["team_intents"][0]["cursor"].is_null());
        tokio::time::advance(Duration::from_millis(125)).await;
    }
    assert_eq!(cmd(&app,&s[1],"appearance",json!({"cursor_color":"#33ccaa"})).await.0,StatusCode::OK);
    let after=get(&app,&s[1],"state").await;assert_eq!(after["revision"],state["revision"]);assert_eq!(after["turn_deadline_ms"],state["turn_deadline_ms"]);
}
