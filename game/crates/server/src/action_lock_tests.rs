use super::*;
use abyss_core::Weapon;

mod review;

fn fleet() -> Vec<Vec<usize>> {
    vec![vec![0,1,2,3],vec![20,21,22],vec![24,25,26],vec![40,41],vec![43,44],
        vec![46,47],vec![60],vec![62],vec![64],vec![66]]
}
fn command(weapon: Weapon, target: &str, cell: usize) -> Action {
    Action { weapon, target_id:target.into(), x:cell%10, y:cell/10, expected_revision:None, targets:vec![] }
}
fn room(players: usize, bot_next: bool) -> Room { room_format(players, bot_next, BattleFormat::FreeForAll) }
fn room_format(players: usize, bot_next: bool, format: BattleFormat) -> Room {
    let mut game = Game::new("timing-test".into(), "Timing".into(), Mode::Advanced, 1);
    game.set_format(format).unwrap();
    let now = Instant::now();
    let mut sessions = HashMap::new();
    let mut connections = HashMap::new();
    for index in 0..players {
        let id = format!("p{index}");
        let bot = index == 1 && bot_next;
        game.add_player(id.clone(), format!("Player {index}"), bot).unwrap();
        game.set_fleet(&id, fleet(), vec![], vec![]).unwrap();
        game.set_ready(&id, true).unwrap();
        if !bot { sessions.insert(id.clone(), id.clone()); connections.insert(id, Connection::new(now)); }
    }
    game.start("p0").unwrap();
    Room { game, sessions, connections, deadline:now+Duration::from_secs(45),
        next_bot:now+Duration::from_millis(Config::default().bot_delay_ms), last_seen:now, created:now,
        created_at_ms:1_800_000_000_000, pending_action:None, animations:HashMap::new(),
        profiles:HashMap::new(), appearances:HashMap::new(), intents:HashMap::new(), rating:RoomRating::default(), finished_at_ms:None }
}
fn earn_from_third(room: &mut Room) {
    // Fixture preparation uses the public rules engine and real cannon rewards.
    for cell in fleet().into_iter().flatten() {
        room.game.act("p0", command(Weapon::Cannon, "p2", cell)).unwrap();
    }
}

#[test]
fn combo_and_next_actor_are_both_rejected_until_the_actual_deadline() {
    for hit in [false, true] {
        let mut room = room(3, false);
        let config = Config::default();
        let now = Instant::now();
        accept_action(&mut room, "p0", command(Weapon::Cannon,"p1",if hit {0} else {99}), &config, now).unwrap();
        let deadline = room.pending_action.as_ref().unwrap().deadline;
        let before = serde_json::to_value(room.game.view("p0")).unwrap();
        for actor in ["p0", "p1", "p2"] {
            let error = accept_action(&mut room, actor, command(Weapon::Pass,"",0), &config,
                deadline-Duration::from_millis(1)).unwrap_err();
            assert_eq!(error.0, StatusCode::CONFLICT);
            assert_eq!(serde_json::to_value(room.game.view("p0")).unwrap(), before);
        }
        let actor = if hit {"p0"} else {"p1"};
        accept_action(&mut room, actor, command(Weapon::Pass,"",0), &config, deadline).unwrap();
        assert!(room.pending_action.is_none());
        assert_eq!(room.game.revision(), before["revision"].as_u64().unwrap()+1);
    }
}

#[test]
fn timeout_budget_starts_after_animation_and_does_not_run_during_it() {
    let mut room = room(3, false);
    let config = Config { turn_seconds:1, ..Config::default() };
    let start = Instant::now();
    accept_action(&mut room,"p0",command(Weapon::Cannon,"p1",99),&config,start).unwrap();
    let release = room.pending_action.as_ref().unwrap().deadline;
    let revision = room.game.revision();
    assert_eq!(room.deadline, release+Duration::from_secs(1));
    tick_room(&mut room,&config,release-Duration::from_millis(1));
    assert_eq!(room.game.revision(),revision);
    tick_room(&mut room,&config,release+Duration::from_millis(999));
    assert_eq!(room.game.revision(),revision);
    assert!(room.pending_action.is_none());
    tick_room(&mut room,&config,release+Duration::from_secs(1));
    assert_eq!(room.game.revision(),revision+1);
    assert_eq!(room.game.current_player_id(),Some("p2"));
}

#[test]
fn bot_thinking_and_animation_waits_do_not_overlap_the_previous_attack() {
    let mut room = room(3,true);
    let config = Config {bot_delay_ms:100,..Config::default()};
    let start = Instant::now();
    accept_action(&mut room,"p0",command(Weapon::Cannon,"p1",99),&config,start).unwrap();
    let release=room.pending_action.as_ref().unwrap().deadline;
    let revision=room.game.revision();
    assert_eq!(room.next_bot,release+Duration::from_millis(100));
    tick_room(&mut room,&config,release-Duration::from_millis(1));
    tick_room(&mut room,&config,release+Duration::from_millis(99));
    assert_eq!(room.game.revision(),revision);
    tick_room(&mut room,&config,release+Duration::from_millis(100));
    assert_eq!(room.game.revision(),revision+1);
    assert_eq!(room.pending_action.as_ref().unwrap().actor_id,"p1");
}

#[test]
fn private_deployment_coordinates_never_leak_through_animation_metadata() {
    let mut room=room(3,false);
    for cell in 0..4 { room.game.act("p0",command(Weapon::Cannon,"p1",cell)).unwrap(); }
    accept_action(&mut room,"p0",command(Weapon::Mine,"p0",99),&Config::default(),Instant::now()).unwrap();
    let ratings=rating::RatingStore::open(None).unwrap();
    let own=view(&mut room,"p0",&ratings);
    let other=view(&mut room,"p1",&ratings);
    for (state,visible) in [(&own,true),(&other,false)] {
        let event=state["events"].as_array().unwrap().iter().find(|e|e["kind"]=="deployment").unwrap();
        assert_eq!(event["animation"]["impact_offsets_ms"].as_array().unwrap().len(),usize::from(visible));
        if visible { assert_eq!(event["animation"]["impact_offsets_ms"][0]["cell"],99); }
        else { assert_eq!(event["x"],0); assert_eq!(event["y"],0); assert_eq!(event["cells"],json!([])); }
    }
    assert_eq!(own["pending_action"],other["pending_action"]);
    assert_eq!(other["current_player_id"],"p0");
    assert_eq!(other["turn_deadline_ms"],0);
}

#[test]
fn final_attack_keeps_winner_geometry_and_victory_event_private_until_release() {
    let mut room=room(2,false);
    let cells:Vec<_>=fleet().into_iter().flatten().collect();
    for &cell in &cells[..19] { room.game.act("p0",command(Weapon::Cannon,"p1",cell)).unwrap(); }
    accept_action(&mut room,"p0",command(Weapon::Cannon,"p1",cells[19]),&Config::default(),Instant::now()).unwrap();
    assert_eq!(room.game.phase(),Phase::Finished);
    let release=room.pending_action.as_ref().unwrap().deadline;
    let mut ratings=rating::RatingStore::open(None).unwrap();
    settle_finished(&mut room,&mut ratings);
    assert!(room.finished_at_ms.is_none());
    let locked=view(&mut room,"p1",&ratings);
    assert_eq!(locked["phase"],"battle");
    assert_eq!(locked["reveal_all"],false);
    assert!(locked["winner_id"].is_null());
    assert!(locked["players"][0]["board"]["ships"].as_array().unwrap().is_empty());
    assert!(locked["players"][0]["board"]["cells"].as_array().unwrap().iter().all(|cell|cell=="unknown"));
    assert!(locked["players"].as_array().unwrap().iter().all(|player|player["place"].is_null()));
    assert!(!locked["events"].as_array().unwrap().iter().any(|event|event["kind"]=="victory"));
    room.unlock_action(release);
    settle_finished(&mut room,&mut ratings);
    let finished=view(&mut room,"p1",&ratings);
    assert_eq!(finished["revision"],locked["revision"]);
    assert_eq!(finished["phase"],"finished");
    assert_eq!(finished["winner_id"],"p0");
    assert_eq!(finished["reveal_all"],true);
    assert_eq!(finished["players"][0]["board"]["ships"].as_array().unwrap().len(),10);
    assert!(finished["events"].as_array().unwrap().iter().any(|event|event["kind"]=="victory"));
}

#[test]
fn aircraft_and_payload_times_are_fixed_for_all_viewers_and_include_the_full_flight() {
    for (weapon,flight,release,impact) in [
        (Weapon::Bomber,2200,650,1150),(Weapon::Fighter,2200,710,850),
        (Weapon::Nuke,3200,650,2370),
    ] {
        let mut room=room(3,false);earn_from_third(&mut room);
        while room.game.round()<4 {
            let actor=room.game.current_player_id().unwrap().to_owned();
            room.game.act(&actor,command(Weapon::Pass,"",0)).unwrap();
        }
        accept_action(&mut room,"p0",command(weapon,"p1",11),&Config::default(),Instant::now()).unwrap();
        let event=room.game.view("p0").events.into_iter().find(|event|event.kind=="attack"&&event.weapon==weapon).unwrap();
        let timeline=&room.animations[&event.id];
        assert_eq!(timeline.timing["flight_ms"],flight);
        assert_eq!(timeline.timing["release_ms"],release);
        assert_eq!(timeline.impact_offsets_ms.iter().map(|impact|impact.at_ms).min(),Some(impact));
        assert_eq!(timeline.ends_at_ms-timeline.started_at_ms,flight);
        if weapon == Weapon::Nuke {
            assert_eq!(timeline.timing["drop_ms"],1500);
            assert_eq!(timeline.timing["water_ms"],2150);
            assert_eq!(timeline.timing["detonate_ms"],2370);
        } else if weapon == Weapon::Bomber {
            assert_eq!(timeline.timing["drop_ms"],500);
        } else {
            assert_eq!(timeline.timing["bullet_ms"],140);
        }
        let end=room.pending_action.as_ref().unwrap().ends_at_ms;
        assert!(room.animations.values().filter(|a|a.action_id==event.id||a.started_at_ms==timeline.started_at_ms)
            .all(|animation|animation.ends_at_ms<=end));
    }
}

#[test]
fn fighter_aircraft_burst_keeps_twelve_contacts_in_118_ms_and_sparse_cell_timing() {
    let mut room=room(3,false);
    room.game.act("p0",command(Weapon::Cannon,"p1",99)).unwrap();
    let mut event=room.game.view("p0").events.into_iter()
        .find(|event|event.kind=="attack").unwrap();
    // Public footprint fixture: two rows of six cells, with no board lookup.
    event.weapon=Weapon::Fighter;
    event.x=4;
    event.y=4;
    event.cells=vec![42,43,44,45,46,47,52,53,54,55,56,57];
    let started_at_ms=10_000;
    let full=action_timing::build(&[event.clone()],100,started_at_ms);
    let timeline=&full[&event.id];
    let contacts:Vec<_>=timeline.impact_offsets_ms.iter()
        .map(|impact|(impact.cell,impact.at_ms)).collect();
    assert_eq!(contacts,vec![
        (42,850),(43,872),(44,894),(45,916),(46,938),(47,960),
        (52,858),(53,880),(54,902),(55,924),(56,946),(57,968),
    ]);
    assert_eq!(contacts.len(),12);
    let first=contacts.iter().map(|(_,at)|*at).min().unwrap();
    let last=contacts.iter().map(|(_,at)|*at).max().unwrap();
    assert_eq!(last-first,118);
    for (cue,at) in [("flight_ms",2200),("release_ms",710),("bullet_ms",140),
        ("burst_end_ms",828),("dive_start_ms",430),("dive_end_ms",1010)] {
        assert_eq!(timeline.timing[cue],at,"{cue}");
    }
    assert_eq!(timeline.ends_at_ms,started_at_ms+2200);

    // Previously resolved cells and event ordering cannot compress the burst
    // or move a remaining cell to an earlier column's contact time.
    event.cells=vec![57,44,52];
    let sparse=action_timing::build(&[event.clone()],100,started_at_ms);
    let sparse_timeline=&sparse[&event.id];
    assert_eq!(sparse_timeline.impact_offsets_ms.iter()
        .map(|impact|(impact.cell,impact.at_ms)).collect::<Vec<_>>(),
        vec![(57,968),(44,894),(52,858)]);
    assert_eq!(sparse_timeline.timing,timeline.timing);
    assert_eq!(sparse_timeline.ends_at_ms,timeline.ends_at_ms);
}

#[test]
fn triggered_mine_and_perimeter_share_the_causal_contact_clock() {
    let mut room=room(3,false);earn_from_third(&mut room);
    room.game.act("p0",command(Weapon::Pass,"",0)).unwrap();
    for cell in 0..4 {room.game.act("p1",command(Weapon::Cannon,"p0",cell)).unwrap();}
    room.game.act("p1",command(Weapon::Mine,"p1",11)).unwrap();
    accept_action(&mut room,"p0",command(Weapon::Torpedo,"p1",19),&Config::default(),Instant::now()).unwrap();
    let events=room.game.view("p0").events;
    let attack=events.iter().rev().find(|event|event.kind=="attack").unwrap();
    let source=&room.animations[&attack.id];
    let mine=events.iter().rev().find(|event|event.kind=="mine").unwrap();
    let timeline=&room.animations[&mine.id];
    let contact=source.impact_offsets_ms.iter().find(|impact|impact.cell==11).unwrap().at_ms;
    assert_eq!(mine.cause_event_id,Some(attack.id));
    assert_eq!(timeline.timing["mine_trigger_ms"],contact);
    assert_eq!(timeline.timing["mine_emerge_ms"],contact+30);
    assert_eq!(timeline.timing["mine_detonate_ms"],contact+350);
    assert_eq!(timeline.timing["mine_counter_ms"],contact+410);
    assert_eq!(timeline.started_at_ms,source.started_at_ms);
    assert!(timeline.impact_offsets_ms.iter().all(|impact|impact.at_ms>=contact+410));
    assert_eq!(timeline.ends_at_ms-timeline.started_at_ms,
        timeline.impact_offsets_ms.iter().map(|impact|impact.at_ms).max().unwrap()+220);
    let pending=room.pending_action.as_ref().unwrap();
    for animation in room.animations.values() {assert!(animation.ends_at_ms<=pending.ends_at_ms);}
    for perimeter in events.iter().filter(|event|event.kind=="sunk_perimeter"&&room.animations.contains_key(&event.id)) {
        let cause=&room.animations[&perimeter.cause_event_id.unwrap()];
        let clear=&room.animations[&perimeter.id];
        assert_eq!(clear.timing["clear_ms"],cause.impact_offsets_ms.iter().map(|impact|impact.at_ms).max().unwrap()+60);
        assert!(clear.impact_offsets_ms.windows(2).all(|pair|pair[1].at_ms-pair[0].at_ms==16));
        assert_eq!(clear.ends_at_ms-clear.started_at_ms,
            clear.impact_offsets_ms.iter().map(|impact|impact.at_ms).max().unwrap()+220);
    }
}

#[test]
fn completed_rooms_keep_active_viewers_and_pending_ratings_only() {
    let mut room=room(2,false);
    room.game.leave("p1").unwrap();
    let now=Instant::now();room.finished_at_ms=Some(room.time_ms(now));
    let config=Config::default();
    assert!(retain_room(&room,&config,now+Duration::from_secs(119)));
    assert!(!retain_room(&room,&config,now+Duration::from_secs(121)));
    room.connections.get_mut("p0").unwrap().last_seen=now+Duration::from_secs(120);
    assert!(retain_room(&room,&config,now+Duration::from_secs(121)));
    room.sessions.clear();
    assert!(!retain_room(&room,&config,now));
    room.rating.rated=true;
    assert!(retain_room(&room,&config,now+Duration::from_secs(10000)));
}

#[test]
fn team_commit_preserves_planning_budget_and_batches_share_one_animation_barrier() {
    let mut room=room_format(4,false,BattleFormat::Teams);
    let config=Config::default();
    let start=Instant::now();
    let original_deadline=room.deadline;
    accept_action(&mut room,"p0",command(Weapon::Cannon,"p1",99),&config,start).unwrap();
    assert!(room.pending_action.is_none());
    assert_eq!(room.deadline,original_deadline);
    assert_eq!(room.game.view("p0").planning.submitted,vec!["p0"]);
    accept_action(&mut room,"p2",command(Weapon::Cannon,"p3",98),&config,start+Duration::from_secs(3)).unwrap();
    let pending=room.pending_action.as_ref().unwrap();
    assert_eq!(pending.actor_team_id,Some(1));
    assert_eq!(pending.actor_id,"p0");
    assert_eq!(pending.actor_ids,vec!["p0","p2"]);
    assert_eq!(room.game.current_team_id(),Some(2));
    let release=pending.deadline;
    let times:HashSet<_>=room.animations.values().map(|a|a.started_at_ms).collect();
    assert_eq!(times.len(),2);
    let ratings=rating::RatingStore::open(None).unwrap();
    let shown=view(&mut room,"p1",&ratings);
    assert_eq!(shown["current_team_id"],1);
    assert_eq!(shown["planning"]["active"],false);
    assert_eq!(shown["turn_deadline_ms"],0);
    assert!(accept_action(&mut room,"p1",command(Weapon::Pass,"",0),&config,release-Duration::from_millis(1)).is_err());
    room.unlock_action(release);
    assert_eq!(room.deadline,release+Duration::from_secs(config.turn_seconds));
}

#[test]
fn team_timeout_executes_submitted_attacks_and_waits_for_their_animation() {
    let mut room=room_format(4,false,BattleFormat::Teams);
    let config=Config::default();
    let start=Instant::now();
    accept_action(&mut room,"p0",command(Weapon::Cannon,"p1",0),&config,start).unwrap();
    let expired=room.deadline;
    tick_room(&mut room,&config,expired);
    assert_eq!(room.game.view("p0").players[0].stats.hits,1);
    let pending=room.pending_action.as_ref().unwrap();
    assert_eq!(pending.actor_team_id,Some(1));
    assert!(pending.deadline>expired);
    assert_eq!(room.game.current_team_id(),Some(2));
}

#[test]
fn multishot_offsets_stagger_launches_and_team_actors_start_in_sequence() {
    let mut room=room_format(4,false,BattleFormat::Teams);
    let config=Config::default();let now=Instant::now();
    accept_action(&mut room,"p0",command(Weapon::Cannon,"p1",0),&config,now).unwrap();
    accept_action(&mut room,"p2",command(Weapon::Cannon,"p3",0),&config,now).unwrap();
    let mut events:Vec<_>=room.game.view("p0").events.into_iter().filter(|e|e.kind=="attack").collect();
    for event in &mut events {event.weapon=Weapon::Multishot;}
    let mut second=events[0].clone();second.id+=1000;events.push(second);
    let times=action_timing::build(&events,100,1000);
    assert_eq!(times[&events[0].id].timing["launch_ms"],0);
    assert_eq!(times[&events[1].id].timing["launch_ms"],0);
    assert!(times[&events[1].id].started_at_ms >= times[&events[0].id].started_at_ms + 260);
    assert_eq!(times[&events[2].id].timing["launch_ms"],180);
    assert_eq!(times[&events[2].id].impact_offsets_ms[0].at_ms,830);
    for (event, expected_end) in [(&events[0],850),(&events[1],850),(&events[2],1030)] {
        assert_eq!(times[&event.id].ends_at_ms-times[&event.id].started_at_ms,expected_end);
    }
}

#[test]
fn faster_action_barriers_release_at_the_exact_new_deadline_after_all_contacts() {
    for (weapon, cell, expected_duration) in [
        (Weapon::Cannon,99,850), (Weapon::Improved,99,850),
        (Weapon::Multishot,99,1210), (Weapon::Bomber,88,2200),
        (Weapon::Fighter,88,2200), (Weapon::Nuke,99,3200),
        (Weapon::Radar,99,1000), (Weapon::Mine,99,600),
        (Weapon::Aa,99,600), (Weapon::Decoy,99,600),
        (Weapon::Jammer,99,600), (Weapon::Torpedo,4,541),
        (Weapon::Torpedo,99,2091),
    ] {
        let mut room=room(3,false);
        earn_from_third(&mut room);
        while room.game.round()<4 {
            let actor=room.game.current_player_id().unwrap().to_owned();
            room.game.act(&actor,command(Weapon::Pass,"",0)).unwrap();
        }
        let defensive=matches!(weapon,Weapon::Mine|Weapon::Aa|Weapon::Decoy|Weapon::Jammer);
        let mut action=command(weapon,if defensive {"p0"} else {"p1"},cell);
        if weapon==Weapon::Multishot {
            action.targets=(97..=99).map(|cell|abyss_core::ShotTarget {
                target_id:"p1".into(),x:cell%10,y:cell/10,
            }).collect();
        }
        let config=Config::default();
        accept_action(&mut room,"p0",action,&config,Instant::now()).unwrap();
        let pending=room.pending_action.as_ref().unwrap();
        assert_eq!(pending.ends_at_ms-pending.started_at_ms,expected_duration,"{weapon:?}, cell={cell}");
        let release=pending.deadline;
        for animation in room.animations.values() {
            assert!(animation.ends_at_ms<=pending.ends_at_ms,"{weapon:?}: an effect outlives its barrier");
            assert!(animation.impact_offsets_ms.iter().all(|impact|
                animation.started_at_ms+impact.at_ms<=pending.ends_at_ms),
                "{weapon:?}: a contact would play after the next turn opened");
        }
        let next=room.game.current_player_id().unwrap().to_owned();
        let before=room.game.revision();
        assert_eq!(accept_action(&mut room,&next,command(Weapon::Pass,"",0),&config,
            release-Duration::from_millis(1)).unwrap_err().0,StatusCode::CONFLICT);
        assert_eq!(room.game.revision(),before);
        accept_action(&mut room,&next,command(Weapon::Pass,"",0),&config,release).unwrap();
        assert!(room.pending_action.is_none(),"{weapon:?}: no residual cooldown is allowed");
        assert_eq!(room.game.revision(),before+1);
    }
}
