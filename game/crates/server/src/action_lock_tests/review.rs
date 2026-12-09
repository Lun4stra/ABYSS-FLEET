use super::*;

fn shared_room(mut room: Room) -> Shared {
    room.sessions.clear();
    for (index, player) in room.game.view("p0").players.iter().enumerate() {
        room.sessions.insert(format!("{index:064x}"), player.id.clone());
    }
    Shared {
        hub: Arc::new(Mutex::new(Hub {
            rooms: HashMap::from([("timing-test".into(), room)]),
            buckets: HashMap::new(),
            ratings: rating::RatingStore::open(None).unwrap(),
        })),
        config: Arc::new(Config::default()),
    }
}

fn headers(index: usize) -> HeaderMap {
    let mut headers = HeaderMap::new();
    headers.insert(header::AUTHORIZATION, format!("Bearer {index:064x}").parse().unwrap());
    headers
}

fn team_pass(game: &mut Game, ids: &[&str]) {
    for id in ids { game.act(id, command(Weapon::Pass, "", 0)).unwrap(); }
}

#[tokio::test]
async fn leaving_only_the_team_representative_does_not_restart_the_same_planning_clock() {
    let mut room = room_format(4, false, BattleFormat::Teams);
    let deadline = Instant::now() + Duration::from_secs(2);
    room.deadline = deadline;
    let epoch = room.game.planning_epoch();
    let shared = shared_room(room);
    let _ = leave(State(shared.clone()), Path("timing-test".into()), headers(0)).await.unwrap();
    let hub = shared.hub.lock().unwrap();
    let room = &hub.rooms["timing-test"];
    assert_eq!(room.game.current_player_id(), Some("p2"));
    assert_eq!(room.game.current_team_id(), Some(1));
    assert_eq!(room.game.planning_epoch(), epoch);
    assert_eq!(room.deadline, deadline, "a representative change is not a new team phase");
    assert!(room.pending_action.is_none());
}

#[tokio::test]
async fn leaving_the_last_planner_does_not_drop_a_private_deployments_animation() {
    for weapon in [Weapon::Jammer, Weapon::Decoy] {
        let mut room = room_format(4, false, BattleFormat::Teams);
        // Earn six shared points using real hits and a ship sink.
        for pair in [[0, 1], [2, 3]] {
            room.game.act("p0", command(Weapon::Cannon, "p1", pair[0])).unwrap();
            room.game.act("p2", command(Weapon::Cannon, "p1", pair[1])).unwrap();
            team_pass(&mut room.game, &["p1", "p3"]);
        }
        assert_eq!(room.game.view("p0").teams[0].combat_points, Some(6));
        room.game.act("p0", command(weapon, "p0", 99)).unwrap();
        let shared = shared_room(room);
        let _ = leave(State(shared.clone()), Path("timing-test".into()), headers(2)).await.unwrap();
        let mut hub = shared.hub.lock().unwrap();
        let Hub { rooms, ratings, .. } = &mut *hub;
        let room = rooms.get_mut("timing-test").unwrap();
        assert_eq!(room.game.current_team_id(), Some(2));
        assert!(room.pending_action.is_some(), "{weapon:?} resolved by leave still needs a presentation barrier");
        let owner = view(room, "p0", ratings);
        let deployment = owner["events"].as_array().unwrap().iter()
            .find(|event| event["kind"] == "deployment" && event["actor_id"] == "p0").unwrap();
        assert!(deployment["animation"].is_object());
        let opponent = view(room, "p1", ratings);
        assert!(!opponent["events"].as_array().unwrap().iter().any(|event| event["kind"] == "deployment"));
    }
}

#[test]
fn final_team_barrier_hides_enemy_survivors_and_results_but_keeps_allied_fleets() {
    let mut room = room_format(4, false, BattleFormat::Teams);
    room.game.add_spectator("watch".into(), "Observer".into()).unwrap();
    let cells: Vec<_> = fleet().into_iter().flatten().collect();
    for &cell in &cells[..19] {
        room.game.act("p0", command(Weapon::Cannon, "p1", cell)).unwrap();
        room.game.act("p2", command(Weapon::Cannon, "p3", cell)).unwrap();
        team_pass(&mut room.game, &["p1", "p3"]);
    }
    let config = Config::default();
    accept_action(&mut room, "p0", command(Weapon::Cannon, "p1", cells[19]), &config, Instant::now()).unwrap();
    accept_action(&mut room, "p2", command(Weapon::Cannon, "p3", cells[19]), &config, Instant::now()).unwrap();
    assert_eq!(room.game.phase(), Phase::Finished);
    let deadline = room.pending_action.as_ref().unwrap().deadline;
    let mut ratings = rating::RatingStore::open(None).unwrap();
    settle_finished(&mut room, &mut ratings);
    assert!(room.finished_at_ms.is_none());
    for viewer in ["p0", "p1", "watch"] {
        let state = view(&mut room, viewer, &ratings);
        assert_eq!(state["phase"], "battle");
        assert_eq!(state["reveal_all"], false);
        assert!(state["winner_id"].is_null() && state["winner_team_id"].is_null());
        assert!(state["players"].as_array().unwrap().iter().all(|player| player["place"].is_null()));
        assert!(!state["events"].as_array().unwrap().iter().any(|event| event["kind"] == "victory"));
        for index in [0, 2] {
            let ships = state["players"][index]["board"]["ships"].as_array().unwrap();
            assert_eq!(ships.len(), if viewer == "p0" { 10 } else { 0 });
        }
    }
    room.unlock_action(deadline);
    settle_finished(&mut room, &mut ratings);
    let state = view(&mut room, "watch", &ratings);
    assert_eq!(state["phase"], "finished");
    assert_eq!(state["winner_team_id"], 1);
    assert!(state["players"].as_array().unwrap().iter().all(|player|
        player["board"]["ships"].as_array().unwrap().len() == 10));
}
