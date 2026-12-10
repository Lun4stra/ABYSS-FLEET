use super::*;

fn fleet() -> Vec<Vec<usize>> {
    vec![
        vec![0, 1, 2, 3],
        vec![20, 21, 22],
        vec![24, 25, 26],
        vec![40, 41],
        vec![43, 44],
        vec![46, 47],
        vec![60],
        vec![62],
        vec![64],
        vec![66],
    ]
}
fn game(mode: Mode, players: usize) -> Game {
    let mut g = Game::new("test".into(), "Fleet test".into(), mode, 98765);
    for i in 0..players {
        let id = format!("p{i}");
        g.add_player(id.clone(), format!("Player {i}"), false)
            .unwrap();
        g.set_fleet(&id, fleet(), vec![], vec![]).unwrap();
        g.set_ready(&id, true).unwrap();
    }
    g.start("p0").unwrap();
    g
}
// Only isolated legacy weapon tests use funded fixtures. Economy and HTTP tests earn points
// through actual shots; production games and the shared game() fixture always start at zero.
fn fund_fixture(g: &mut Game, player: usize, points: u32) {
    g.players[player].combat_points += points;
    g.players[player].stats.points_earned += points;
}

fn action(weapon: Weapon, target: &str, c: usize) -> Action {
    Action {
        weapon,
        target_id: target.into(),
        x: c % 10,
        y: c / 10,
        expected_revision: None,
        targets: vec![],
    }
}
fn pass(g: &mut Game) {
    let id = g.current_player_id().unwrap().to_owned();
    g.act(&id, action(Weapon::Pass, "", 0)).unwrap();
}
fn next_turn(g: &mut Game, id: &str) {
    while g.phase == Phase::Battle && g.current_player_id() != Some(id) {
        pass(g);
    }
}

#[test]
fn random_fleets_are_valid_for_many_seeds() {
    for seed in 0..160 {
        let mut rng = StdRng::seed_from_u64(seed);
        let b = Board::random(&mut rng);
        assert_eq!(b.remaining_decks(), 20);
        assert_eq!(b.remaining_ships(), 10);
        Board::custom(
            b.ships.into_iter().map(|s| s.cells).collect(),
            vec![],
            vec![],
            Mode::Advanced,
        )
        .unwrap();
    }
}
#[test]
fn no_two_player_limit_and_round_robin_on_misses() {
    let mut g = game(Mode::Classic, 12);
    for i in 0..12 {
        assert_eq!(g.current_player_id(), Some(format!("p{i}").as_str()));
        let enemy = format!("p{}", (i + 1) % 12);
        let player = format!("p{i}");
        g.act(&player, action(Weapon::Cannon, &enemy, 99)).unwrap();
        assert_eq!(g.players[i].stats.hits, 0);
    }
    assert_eq!(g.current_player_id(), Some("p0"));
    assert_eq!(g.round(), 2);
}
#[test]
fn invalid_actions_are_atomic_and_revision_guarded() {
    let mut g = game(Mode::Advanced, 3);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.act("p1", action(Weapon::Cannon, "p0", 0)).is_err());
    assert!(g.act("p0", action(Weapon::Cannon, "p0", 0)).is_err());
    assert!(g.act("p0", action(Weapon::Nuke, "p1", 22)).is_err());
    let mut stale = action(Weapon::Cannon, "p1", 0);
    stale.expected_revision = Some(0);
    assert!(g.act("p0", stale).is_err());
    let mut outside = action(Weapon::Cannon, "p1", 0);
    outside.x = 10;
    assert!(g.act("p0", outside).is_err());
    assert_eq!(before, serde_json::to_value(g.view("p0")).unwrap());
}
#[test]
fn hidden_ships_are_private_until_the_final_review() {
    let mut g = game(Mode::Advanced, 3);
    g.players[1].board.mines.insert(99);
    g.players[1].board.aa.insert(98);
    let view = g.view("p0");
    assert_eq!(view.players[0].board.ships.len(), 10);
    assert_eq!(
        view.players[0]
            .board
            .cells
            .iter()
            .filter(|c| *c == "ship")
            .count(),
        20
    );
    for enemy in &view.players[1..] {
        assert!(enemy.board.ships.is_empty());
        assert!(enemy.inventory.is_none());
        assert!(enemy.combat_points.is_none());
        assert!(enemy.board.cells.iter().all(|c| c == "unknown"));
    }
    g.phase = Phase::Finished;
    assert!(g.view("p0").reveal_all);
    assert_eq!(g.view("p0").players[1].board.ships.len(), 10);
    assert!(g
        .view("not-a-player")
        .players
        .iter()
        .all(|p| p.inventory.is_none() && p.board.ships.len() == 10));
    assert_eq!(g.view("not-a-player").players[1].board.cells[99], "unknown");
    assert_eq!(g.view("not-a-player").players[1].board.cells[98], "unknown");
}
#[test]
fn radar_contacts_are_private_and_expire_after_two_caster_actions() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    g.act("p0", action(Weapon::Radar, "p1", 11)).unwrap();
    assert_eq!(g.view("p0").players[1].board.cells[0], "contact");
    assert_eq!(g.view("p0").players[1].board.cells[10], "scanned_water");
    assert_eq!(g.view("p2").players[1].board.cells[0], "unknown");
    let own = g
        .view("p0")
        .events
        .into_iter()
        .find(|e| e.kind == "radar")
        .unwrap();
    let public = g
        .view("p2")
        .events
        .into_iter()
        .find(|e| e.kind == "radar")
        .unwrap();
    assert_eq!(own.cells.len(), 9);
    assert!(own.message.contains("контактов:"));
    assert!(public.cells.is_empty() && public.hits.is_empty());
    assert!(!public.message.contains("контактов:"));
    next_turn(&mut g, "p0");
    pass(&mut g);
    assert_eq!(g.view("p0").players[1].board.cells[0], "contact");
    next_turn(&mut g, "p0");
    pass(&mut g);
    assert_eq!(g.view("p0").players[1].board.cells[0], "unknown");
    assert_eq!(g.players[0].stats.radars, 1);
    assert_eq!(g.players[0].inventory.radar, 1);
}
#[test]
fn repeated_cell_is_rejected_without_consuming_the_turn() {
    let mut g = game(Mode::Classic, 2);
    g.act("p0", action(Weapon::Cannon, "p1", 99)).unwrap();
    pass(&mut g);
    let revision = g.revision;
    assert!(g.act("p0", action(Weapon::Cannon, "p1", 99)).is_err());
    assert_eq!(g.revision, revision);
    assert_eq!(g.current_player_id(), Some("p0"));
    assert_eq!(g.players[0].stats.shots, 1);
}
#[test]
fn classic_disables_every_special_weapon() {
    let mut g = game(Mode::Classic, 2);
    for weapon in [
        Weapon::Radar,
        Weapon::Bomber,
        Weapon::Fighter,
        Weapon::Torpedo,
        Weapon::Nuke,
        Weapon::Mine,
        Weapon::Aa,
    ] {
        assert!(g.act("p0", action(weapon, "p1", 99)).is_err());
    }
    assert_eq!(g.players[0].stats.turns, 0);
}
#[test]
fn nuke_unlocks_round_four_and_has_one_charge() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    while g.round < 4 {
        pass(&mut g);
    }
    g.act("p0", action(Weapon::Nuke, "p1", 22)).unwrap();
    let last = g
        .events
        .iter()
        .find(|e| e.view.weapon == Weapon::Nuke)
        .unwrap();
    assert_eq!(last.view.cells.len(), 25);
    assert_eq!(g.players[0].inventory.nuke, 0);
    next_turn(&mut g, "p0");
    assert!(g.act("p0", action(Weapon::Nuke, "p2", 77)).is_err());
}
#[test]
fn aa_intercepts_one_air_strike_then_is_consumed() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    g.players[1].board.aa.insert(11);
    g.act("p0", action(Weapon::Bomber, "p1", 22)).unwrap();
    assert_eq!(g.players[0].inventory.bomber, 1);
    assert_eq!(g.players[0].stats.shots, 0);
    assert_eq!(g.players[1].stats.interceptions, 1);
    assert!(g.players[1].board.aa.is_empty());
    assert_eq!(g.players[1].board.remaining_decks(), 20);
    assert_eq!(g.current_player_id(), Some("p1"));
    next_turn(&mut g, "p0");
    g.act("p0", action(Weapon::Bomber, "p1", 22)).unwrap();
    assert!(g.players[1].board.remaining_decks() < 20);
    assert_eq!(g.players[0].stats.shots, 9);
}
#[test]
fn nearby_aa_does_not_intercept_a_torpedo() {
    let mut g = game(Mode::Advanced, 2);
    fund_fixture(&mut g, 0, 100);
    g.players[1].board.aa.insert(11);
    g.act("p0", action(Weapon::Torpedo, "p1", 0)).unwrap();
    assert_eq!(g.players[0].stats.shots, 1);
    assert_eq!(g.players[0].stats.hits, 1);
    assert_eq!(g.players[1].stats.interceptions, 0);
    assert!(g.players[1].board.aa.contains(&11));
}

#[test]
fn torpedo_stops_at_first_hull_and_leaves_later_ships_and_defenses_untouched() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 12);
    g.add_spectator("watch".into(), "Observer".into()).unwrap();
    g.players[1].board.mines.insert(23);
    g.players[1].board.aa.insert(27);
    // There are two three-deck ships in row 3. Selected column J does not
    // change the launch direction: the first deck encountered is A3.
    g.act("p0", action(Weapon::Torpedo, "p1", 29)).unwrap();
    assert_eq!(g.players[0].stats.shots, 1);
    assert_eq!(g.players[0].stats.hits, 1);
    assert_eq!(g.players[0].stats.points_spent, 12);
    assert_eq!(g.players[0].combat_points, 1);
    assert_eq!(g.players[0].inventory.torpedo, 1);
    assert_eq!(g.players[0].stats.turns, 1);
    assert_eq!(g.current_player_id(), Some("p1"));
    assert_eq!(g.players[1].board.remaining_decks(), 19);
    assert!((21..30).all(|c| !g.players[1].board.fired[c]));
    assert!(g.players[1].board.mines.contains(&23));
    assert!(g.players[1].board.aa.contains(&27));
    for viewer in ["p0", "p2", "watch"] {
        let view = g.view(viewer);
        assert!(view.players[1].board.ships.is_empty());
        assert!((21..30).all(|c| view.players[1].board.cells[c] == "unknown"));
        let attack = view.events.iter().find(|e| e.weapon == Weapon::Torpedo).unwrap();
        assert_eq!(attack.cells, vec![20]);
        assert_eq!(attack.hits, vec![20]);
        let path = attack.trajectory.as_ref().unwrap();
        assert_eq!(path.cells, vec![20]);
        assert_eq!(path.stop_cell, 20);
        assert_eq!(path.stop_reason, TorpedoStopReason::Hull);
    }
    assert!(g.events.iter().filter(|e| e.view.weapon != Weapon::Torpedo)
        .all(|e| e.view.trajectory.is_none()));
}

#[test]
fn torpedo_crosses_only_the_prefix_before_early_late_or_edge_hull_contact() {
    for (top_ship, stop) in [
        (vec![0, 1, 2, 3], 0),
        (vec![6, 7, 8, 9], 6),
        (vec![9, 19, 29, 39], 9),
    ] {
        let mut g = game(Mode::Advanced, 3);
        fund_fixture(&mut g, 0, 12);
        let mut ships = fleet();
        ships[0] = top_ship;
        g.players[1].board = Board::custom(ships, vec![], vec![], Mode::Advanced).unwrap();
        g.act("p0", action(Weapon::Torpedo, "p1", 4)).unwrap();
        let event = &g.events.iter().find(|e| e.view.weapon == Weapon::Torpedo).unwrap().view;
        let prefix: Vec<_> = (0..=stop).collect();
        assert_eq!(event.cells, prefix);
        assert_eq!(event.hits, vec![stop]);
        let path = event.trajectory.as_ref().unwrap();
        assert_eq!(path.cells, prefix);
        assert_eq!(path.stop_cell, stop);
        assert_eq!(path.stop_reason, TorpedoStopReason::Hull);
        assert_eq!(g.players[0].stats.shots, (stop + 1) as u32);
        assert_eq!(g.players[0].stats.hits, 1);
        assert!((stop + 1..10).all(|c| !g.players[1].board.fired[c]));
        assert_eq!(g.current_player_id(), Some("p1"));
    }
}

#[test]
fn torpedo_empty_row_reaches_edge_and_path_keeps_previously_fired_water() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 12);
    g.players[1].board.fired[92] = true;
    g.players[1].board.cleared.insert(91);
    g.act("p0", action(Weapon::Torpedo, "p1", 95)).unwrap();
    let event = &g.events.iter().find(|e| e.view.weapon == Weapon::Torpedo).unwrap().view;
    let path = event.trajectory.as_ref().unwrap();
    assert_eq!(path.cells, (90..100).collect::<Vec<_>>());
    assert_eq!(path.stop_cell, 99);
    assert_eq!(path.stop_reason, TorpedoStopReason::Edge);
    assert_eq!(event.cells, (90..100).filter(|&c| c != 91 && c != 92).collect::<Vec<_>>());
    assert!(event.hits.is_empty());
    assert_eq!(g.players[0].stats.shots, 8);
    assert_eq!(g.players[0].stats.hits, 0);
    assert_eq!(g.players[0].combat_points, 0);
    assert_eq!(g.players[0].inventory.torpedo, 1);
    assert_eq!(g.current_player_id(), Some("p1"));
    assert!((90..100).filter(|&c| c != 91).all(|c| g.players[1].board.fired[c]));
    assert!(!g.players[1].board.fired[91]);
}

#[test]
fn torpedo_stops_on_already_hit_deck_or_wreck_without_repeated_damage() {
    for sunk in [false, true] {
        let mut g = game(Mode::Advanced, 3);
        let mut ships = fleet();
        ships[0] = vec![6, 7, 8, 9];
        g.players[1].board = Board::custom(ships, vec![], vec![], Mode::Advanced).unwrap();
        fund_fixture(&mut g, 0, 24);
        for cell in if sunk { vec![6, 7, 8, 9] } else { vec![6] } {
            g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap();
        }
        let hits_before = g.players[0].stats.hits;
        let sunk_before = g.players[0].stats.sunk;
        let points_before = g.players[0].combat_points;
        g.players[1].board.fired[2] = true;
        g.act("p0", action(Weapon::Torpedo, "p1", 4)).unwrap();
        let event = &g.events.iter().find(|e| e.view.weapon == Weapon::Torpedo).unwrap().view;
        assert_eq!(event.cells, if sunk { vec![0, 1, 3, 4] } else { vec![0, 1, 3, 4, 5] });
        assert!(event.hits.is_empty());
        let path = event.trajectory.as_ref().unwrap();
        assert_eq!(path.cells, (0..=6).collect::<Vec<_>>());
        assert_eq!(path.stop_cell, 6);
        assert_eq!(path.stop_reason, TorpedoStopReason::Hull);
        assert!(event.message.contains("столкновение с повреждённым корпусом"));
        assert_eq!(g.players[0].stats.hits, hits_before);
        assert_eq!(g.players[0].stats.sunk, sunk_before);
        assert_eq!(g.players[0].combat_points, points_before - 12);
        assert_eq!(g.current_player_id(), Some("p1"));
        if !sunk {
            assert!((7..10).all(|c| !g.players[1].board.fired[c]));
        }
        next_turn(&mut g, "p0");
        let before = serde_json::to_value(g.view("p0")).unwrap();
        let owner_before = serde_json::to_value(g.view("p1")).unwrap();
        let error = g.act("p0", action(Weapon::Torpedo, "p1", 4)).unwrap_err();
        assert!(error.contains("уже обстреляна"));
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
        assert_eq!(serde_json::to_value(g.view("p1")).unwrap(), owner_before);
    }
}

#[test]
fn torpedo_triggered_mine_stops_the_path_and_retains_its_counterblast() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 12);
    g.players[1].board.mines.extend([11, 18]);
    g.players[1].board.aa.insert(15);
    g.act("p0", action(Weapon::Torpedo, "p1", 19)).unwrap();
    let event = &g.events.iter().find(|e| e.view.weapon == Weapon::Torpedo).unwrap().view;
    assert_eq!(event.cells, vec![10, 11]);
    assert!(event.hits.is_empty());
    let path = event.trajectory.as_ref().unwrap();
    assert_eq!(path.cells, vec![10, 11]);
    assert_eq!(path.stop_cell, 11);
    assert_eq!(path.stop_reason, TorpedoStopReason::Mine);
    assert!(event.message.contains("подрыв мины"));
    let mine = &g.events.iter().find(|e| e.view.kind == "mine").unwrap().view;
    assert_eq!(mine.cause_event_id, Some(event.id));
    assert_eq!((mine.x, mine.y), (1, 1));
    assert_eq!(mine.actor_id, "p1");
    assert_eq!(mine.target_id, "p0");
    assert_eq!(mine.hits, vec![0, 1, 2, 20, 21, 22]);
    assert_eq!(g.players[1].stats.mines_triggered, 1);
    assert_eq!(g.players[1].stats.hits, 6);
    assert_eq!(g.players[0].stats.shots, 2);
    assert_eq!(g.players[0].stats.hits, 0);
    assert_eq!(g.players[0].inventory.torpedo, 1);
    assert_eq!(g.players[0].combat_points, 0);
    assert_eq!(g.current_player_id(), Some("p1"));
    assert!(!g.players[1].board.mines.contains(&11));
    assert!(g.players[1].board.mines.contains(&18));
    assert!(g.players[1].board.aa.contains(&15));
    assert!((12..20).all(|c| !g.players[1].board.fired[c]));
}

#[test]
fn torpedo_destroys_first_aa_without_interception_or_touching_later_defenses() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 12);
    g.players[1].board.aa.extend([13, 17]);
    g.players[1].board.mines.insert(18);
    g.act("p0", action(Weapon::Torpedo, "p1", 18)).unwrap();
    let event = &g.events.iter().find(|e| e.view.weapon == Weapon::Torpedo).unwrap().view;
    let path = event.trajectory.as_ref().unwrap();
    assert_eq!(path.cells, vec![10, 11, 12, 13]);
    assert_eq!(path.stop_cell, 13);
    assert_eq!(path.stop_reason, TorpedoStopReason::Aa);
    assert!(event.message.contains("ПВО уничтожено"));
    assert_eq!(event.cells, path.cells);
    assert!(event.hits.is_empty());
    assert_eq!(g.players[0].stats.shots, 4);
    assert_eq!(g.players[1].stats.interceptions, 0);
    assert_eq!(g.players[1].stats.mines_triggered, 0);
    assert!(!g.players[1].board.aa.contains(&13));
    assert!(g.players[1].board.aa.contains(&17));
    assert!(g.players[1].board.mines.contains(&18));
    assert!((14..20).all(|c| !g.players[1].board.fired[c]));
    assert_eq!(g.current_player_id(), Some("p1"));
}

#[test]
fn bots_do_not_buy_a_torpedo_for_unknown_cells_behind_fired_blockers() {
    let mut g = game(Mode::Advanced, 3);
    g.players[0].bot = true;
    fund_fixture(&mut g, 0, 100);
    g.players[0].stats.turns = 3;
    g.players[0].inventory.bomber = 0;
    g.players[0].inventory.fighter = 0;
    for defender in [1, 2] {
        for row in 0..10 {
            let prefix = g.players[defender].board.torpedo_trajectory(row).cells;
            for cell in prefix {
                g.players[defender].board.fired[cell] = true;
            }
        }
    }
    let (id, command) = g.bot_action().unwrap();
    assert_eq!(command.weapon, Weapon::Cannon);
    g.act(&id, command).expect("public bot planning must produce a legal action");
    assert_eq!(g.players[0].inventory.torpedo, 2);
}
#[test]
fn mine_counterattack_is_attributed_to_owner_and_does_not_chain() {
    let mut g = game(Mode::Advanced, 3);
    g.players[1].board.mines.insert(11);
    g.players[0].board.mines.insert(10);
    g.act("p0", action(Weapon::Cannon, "p1", 11)).unwrap();
    assert_eq!(g.players[0].stats.shots, 1);
    assert_eq!(g.players[0].stats.hits, 0);
    assert_eq!(g.players[1].stats.shots, 9);
    assert_eq!(g.players[1].stats.hits, 6);
    assert_eq!(g.players[1].stats.mines_triggered, 1);
    assert_eq!(g.players[1].combat_points, 8);
    assert_eq!(g.players[1].stats.points_earned, 8);
    assert_eq!(g.players[0].combat_points, 0);
    assert_eq!(g.players[0].stats.mines_triggered, 0);
    assert!(!g.players[0].board.mines.contains(&10));
    assert_eq!(g.events.iter().filter(|e| e.view.kind == "mine").count(), 1);
}
#[test]
fn mine_can_kill_active_attacker_and_order_remains_valid() {
    let mut g = game(Mode::Advanced, 3);
    for ship in &g.players[0].board.ships.clone() {
        for &c in &ship.cells {
            g.players[0].board.fired[c] = true;
        }
    }
    g.players[0].board.fired[0] = false;
    g.players[1].board.mines.insert(11);
    g.act("p0", action(Weapon::Cannon, "p1", 11)).unwrap();
    assert!(!g.players[0].alive);
    assert_eq!(g.players[1].stats.kills, 1);
    assert_eq!(g.current_player_id(), Some("p1"));
    assert_eq!(g.players[0].stats.turns, 1);
    pass(&mut g);
    assert_eq!(g.current_player_id(), Some("p2"));
    pass(&mut g);
    assert_eq!(g.current_player_id(), Some("p1"));
    assert_eq!(g.round, 2);
}
#[test]
fn ship_sink_fleet_elimination_and_victory_count_once() {
    let mut g = game(Mode::Classic, 3);
    for i in [1, 2] {
        for ship in &g.players[i].board.ships.clone() {
            for &c in &ship.cells {
                g.players[i].board.fired[c] = true;
            }
        }
        g.players[i].board.fired[66] = false;
    }
    g.act("p0", action(Weapon::Cannon, "p1", 66)).unwrap();
    assert_eq!(g.players[0].stats.sunk, 1);
    assert_eq!(g.players[0].stats.kills, 1);
    assert_eq!(g.current_player_id(), Some("p0"));
    g.act("p0", action(Weapon::Cannon, "p2", 66)).unwrap();
    assert_eq!(g.players[0].stats.sunk, 2);
    assert_eq!(g.players[0].stats.kills, 2);
    assert_eq!(g.phase, Phase::Finished);
    assert_eq!(g.winner_id.as_deref(), Some("p0"));
    assert!(g.current_player_id().is_none());
    assert_eq!(g.view("p0").players[1].board.cells[66], "sunk");
    let public_hulls = g.view("p0").players[1].board.ships.clone();
    assert_eq!(public_hulls.len(), 10);
    assert!(public_hulls.iter().all(|ship| ship.sunk));
}
#[test]
fn manual_fleet_checks_edges_gaps_touching_and_inventory() {
    let good = fleet();
    assert!(Board::custom(good.clone(), vec![], vec![], Mode::Advanced).is_ok());
    assert!(Board::custom(good.clone(), vec![99], vec![], Mode::Advanced).is_err());
    assert!(Board::custom(good.clone(), vec![], vec![95], Mode::Advanced).is_err());
    let mut gap = good.clone();
    gap[0] = vec![0, 1, 2, 4];
    assert!(Board::custom(gap, vec![], vec![], Mode::Advanced).is_err());
    let mut wrap = good.clone();
    wrap[0] = vec![8, 9, 10, 11];
    assert!(Board::custom(wrap, vec![], vec![], Mode::Advanced).is_err());
    let mut diagonal = good.clone();
    diagonal[6] = vec![31];
    assert!(Board::custom(diagonal, vec![], vec![], Mode::Advanced).is_err());
    let mut outside = good.clone();
    outside[6] = vec![100];
    assert!(Board::custom(outside, vec![], vec![], Mode::Advanced).is_err());
    assert!(Board::custom(good.clone(), vec![0], vec![], Mode::Advanced).is_err());
    assert!(Board::custom(good.clone(), vec![99, 99], vec![], Mode::Advanced).is_err());
    assert!(Board::custom(good.clone(), vec![99], vec![99], Mode::Advanced).is_err());
    assert!(Board::custom(good.clone(), vec![99], vec![], Mode::Classic).is_err());
    let mut g = Game::new("g".into(), "G".into(), Mode::Advanced, 1);
    g.add_player("p0".into(), "Name".into(), false).unwrap();
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.set_fleet("p0", good.clone(), vec![99], vec![]).is_err());
    assert!(g.set_fleet("p0", good.clone(), vec![], vec![95]).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    g.set_fleet("p0", good, vec![], vec![]).unwrap();
    assert_eq!(g.players[0].inventory.mine, 2);
    assert_eq!(g.players[0].inventory.aa, 2);
    assert_eq!(g.players[0].combat_points, 0);
}
#[test]
fn defensive_placement_is_hidden_to_other_players() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    g.act("p0", action(Weapon::Mine, "p0", 88)).unwrap();
    assert_eq!(g.view("p0").players[0].board.cells[88], "mine");
    assert_eq!(g.view("p1").players[0].board.cells[88], "unknown");
    let public = g
        .view("p1")
        .events
        .into_iter()
        .find(|e| e.kind == "deployment")
        .unwrap();
    assert_eq!(public.x, 0);
    assert_eq!(public.y, 0);
    assert!(public.cells.is_empty());
    assert_eq!(g.players[0].inventory.mine, 1);
}
#[test]
fn timeout_and_forfeit_do_not_block_rotation() {
    let mut g = game(Mode::Classic, 4);
    g.timeout_turn().unwrap();
    assert_eq!(g.current_player_id(), Some("p1"));
    g.leave("p1").unwrap();
    assert_eq!(g.current_player_id(), Some("p2"));
    g.leave("p0").unwrap();
    assert_eq!(g.current_player_id(), Some("p2"));
    g.leave("p2").unwrap();
    assert_eq!(g.phase, Phase::Finished);
    assert_eq!(g.winner_id.as_deref(), Some("p3"));
}
#[test]
fn lobby_host_transfers_and_readiness_is_enforced() {
    let mut g = Game::new("g".into(), "G".into(), Mode::Classic, 1);
    g.add_player("p0".into(), "One".into(), false).unwrap();
    g.add_player("p1".into(), "Two".into(), false).unwrap();
    assert!(g.start("p0").is_err());
    g.set_ready("p0", true).unwrap();
    g.set_ready("p1", true).unwrap();
    assert!(g.start("p1").is_err());
    g.leave("p0").unwrap();
    assert_eq!(g.host_id(), "p1");
    assert!(g.start("p1").is_err());
    g.add_player("bot".into(), "Bot".into(), true).unwrap();
    g.start("p1").unwrap();
}
#[test]
fn finite_stock_and_accuracy_cannot_exceed_100_percent() {
    let mut g = game(Mode::Advanced, 2);
    fund_fixture(&mut g, 0, 100);
    g.act("p0", action(Weapon::Bomber, "p1", 11)).unwrap();
    next_turn(&mut g, "p0");
    g.act("p0", action(Weapon::Bomber, "p1", 3)).unwrap();
    next_turn(&mut g, "p0");
    let revision = g.revision;
    assert!(g.act("p0", action(Weapon::Bomber, "p1", 33)).is_err());
    assert_eq!(g.revision, revision);
    // The second fresh anchor overlaps resolved water, which is not fired again.
    assert_eq!(g.players[0].stats.shots, 12);
    assert_eq!(g.players[0].stats.hits, 7);
    assert!((g.players[0].stats.accuracy - 58.3).abs() < 0.01);
}
#[test]
fn bots_cannot_use_enemy_hidden_layouts_and_complete_a_match() {
    let mut a = game(Mode::Advanced, 3);
    let mut b = game(Mode::Advanced, 3);
    a.players[0].bot = true;
    b.players[0].bot = true;
    b.players[1].board = Board::random(&mut StdRng::seed_from_u64(999));
    b.players[2].board = Board::random(&mut StdRng::seed_from_u64(555));
    let (_, aa) = a.bot_action().unwrap();
    let (_, ba) = b.bot_action().unwrap();
    assert_eq!(
        serde_json::to_value(aa).unwrap(),
        serde_json::to_value(ba).unwrap()
    );
    for p in &mut a.players {
        p.bot = true;
    }
    for _ in 0..1200 {
        if a.phase == Phase::Finished {
            break;
        }
        let (id, action) = a.bot_action().expect("a current bot must choose an action");
        let owner = a.players.iter().find(|p| p.id == id).unwrap();
        assert!(owner.combat_points >= action.weapon.cost());
        assert!(owner.inventory.stock(action.weapon) > 0);
        assert_eq!(
            owner.combat_points,
            owner.stats.points_earned - owner.stats.points_spent
        );
        a.act(&id, action)
            .expect("bot decisions must be valid without privileged access");
    }
    assert_eq!(a.phase, Phase::Finished);
    assert!(a
        .players
        .iter()
        .all(|p| p.stats.accuracy >= 0.0 && p.stats.accuracy <= 100.0));
}
#[test]
fn weapon_footprints_clip_at_edges_without_wrapping() {
    assert_eq!(footprint(Weapon::Bomber, 0, 0), vec![0, 1, 10, 11]);
    assert_eq!(footprint(Weapon::Improved, 0, 0), vec![0, 1, 10]);
    assert_eq!(footprint(Weapon::Fighter, 0, 0), vec![0, 1, 2, 3, 4, 5, 10, 11, 12, 13, 14, 15]);
    assert_eq!(
        footprint(Weapon::Torpedo, 9, 9),
        (90..100).collect::<Vec<_>>()
    );
    assert_eq!(footprint(Weapon::Nuke, 0, 0).len(), 9);
}

#[test]
fn a_hit_keeps_turn_and_target_can_change_after_a_fleet_is_eliminated() {
    let mut g = game(Mode::Classic, 4);
    g.act("p0", action(Weapon::Cannon, "p1", 0)).unwrap();
    assert_eq!(g.current_player_id(), Some("p0"));
    g.act("p0", action(Weapon::Cannon, "p2", 0)).unwrap();
    assert_eq!(g.current_player_id(), Some("p0"));
    for ship in &g.players[1].board.ships.clone() {
        for &c in &ship.cells {
            g.players[1].board.fired[c] = true;
        }
    }
    g.players[1].board.fired[66] = false;
    g.act("p0", action(Weapon::Cannon, "p1", 66)).unwrap();
    assert!(!g.players[1].alive);
    assert_eq!(g.current_player_id(), Some("p0"));
    g.act("p0", action(Weapon::Cannon, "p3", 1)).unwrap();
    assert_eq!(g.current_player_id(), Some("p0"));
    g.act("p0", action(Weapon::Cannon, "p3", 99)).unwrap();
    assert_eq!(g.current_player_id(), Some("p2"));
    assert_eq!(g.round, 1);
}
#[test]
fn special_weapon_hit_radar_and_defense_all_end_the_turn() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    fund_fixture(&mut g, 1, 4);
    g.act("p0", action(Weapon::Bomber, "p1", 11)).unwrap();
    assert_eq!(g.current_player_id(), Some("p1"));
    next_turn(&mut g, "p0");
    g.act("p0", action(Weapon::Radar, "p2", 11)).unwrap();
    assert_eq!(g.current_player_id(), Some("p1"));
    g.act("p1", action(Weapon::Mine, "p1", 99)).unwrap();
    assert_eq!(g.current_player_id(), Some("p2"));
}

#[test]
fn a_mine_counterkill_advances_even_when_the_attack_did_damage() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    for ship in &g.players[0].board.ships.clone() {
        for &c in &ship.cells {
            g.players[0].board.fired[c] = true;
        }
    }
    g.players[0].board.fired[0] = false;
    g.players[1].board.mines.insert(11);
    g.act("p0", action(Weapon::Bomber, "p1", 11)).unwrap();
    assert!(g.players[0].stats.hits > 0);
    assert!(!g.players[0].alive);
    assert_eq!(g.current_player_id(), Some("p1"));
    assert_eq!(g.players[1].stats.kills, 1);
}

#[test]
fn every_damaging_special_ends_the_turn_even_after_a_hit() {
    for weapon in [
        Weapon::Bomber,
        Weapon::Fighter,
        Weapon::Torpedo,
        Weapon::Nuke,
    ] {
        let mut g = game(Mode::Advanced, 3);
        fund_fixture(&mut g, 0, 100);
        while g.round < 4 {
            pass(&mut g);
        }
        g.act("p0", action(weapon, "p1", 1)).unwrap();
        assert!(
            g.players[0].stats.hits > 0,
            "{weapon:?} must hit for this test"
        );
        assert_eq!(
            g.current_player_id(),
            Some("p1"),
            "{weapon:?} must consume the turn"
        );
    }
}

#[test]
fn departing_host_transfers_control_to_a_human_after_earlier_bots() {
    let mut g = Game::new("g".into(), "G".into(), Mode::Classic, 1);
    g.add_player("host".into(), "Commander".into(), false)
        .unwrap();
    g.add_player("bot".into(), "Bot".into(), true).unwrap();
    g.add_player("human".into(), "Human".into(), false).unwrap();
    g.leave("host").unwrap();
    assert_eq!(g.host_id(), "human");
    g.set_ready("human", true).unwrap();
    g.start("human")
        .expect("The remaining human must retain room control");
    assert_eq!(g.phase(), Phase::Battle);
}

#[test]
fn late_observer_has_no_fleet_private_intel_or_turn_slot() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    g.act("p0", action(Weapon::Radar, "p1", 11)).unwrap();
    let turn = g.current_player_id().unwrap().to_owned();
    g.add_spectator("watch".into(), "Observer".into()).unwrap();
    assert_eq!(g.player_count(), 3);
    assert_eq!(g.spectator_count(), 1);
    assert!(g.is_spectator("watch"));
    assert_eq!(g.current_player_id(), Some(turn.as_str()));
    let view = g.view("watch");
    assert_eq!(view.role, "spectator");
    assert_eq!(view.spectator_count, 1);
    assert_eq!(view.spectators[0].reason, "late_join");
    assert!(view
        .players
        .iter()
        .all(|p| p.inventory.is_none() && p.board.ships.is_empty()));
    assert!(view
        .players
        .iter()
        .flat_map(|p| &p.board.cells)
        .all(|c| c == "unknown"));
    let scan = view.events.iter().find(|e| e.kind == "radar").unwrap();
    assert!(scan.cells.is_empty() && scan.hits.is_empty());
    assert!(!scan.message.contains("контактов:"));
    assert!(g.act("watch", action(Weapon::Cannon, "p1", 0)).is_err());
    assert!(g.set_ready("watch", true).is_err());
    assert!(g.shuffle("watch").is_err());
    assert!(g.set_fleet("watch", fleet(), vec![], vec![]).is_err());
    assert!(g.start("watch").is_err());
    g.leave("watch").unwrap();
    assert_eq!(g.spectator_count(), 0);
    assert_eq!(g.current_player_id(), Some(turn.as_str()));
}

#[test]
fn eliminated_human_becomes_private_safe_observer_until_leaving() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    g.act("p0", action(Weapon::Radar, "p1", 11)).unwrap();
    for ship in &g.players[0].board.ships.clone() {
        for &c in &ship.cells {
            g.players[0].board.fired[c] = true;
        }
    }
    g.players[0].board.fired[66] = false;
    g.act("p1", action(Weapon::Cannon, "p0", 66)).unwrap();
    assert!(g.is_spectator("p0"));
    let view = g.view("p0");
    assert_eq!(view.role, "spectator");
    assert_eq!(view.spectators[0].reason, "eliminated");
    assert_eq!(view.players[0].board.cells[66], "sunk");
    assert_eq!(view.players[1].board.cells[0], "unknown");
    assert!(view
        .players
        .iter()
        .all(|p| p.inventory.is_none() && p.board.ships.iter().all(|ship| ship.sunk)));
    assert_eq!(view.players[0].board.ships.len(), 10);
    assert!(view.players[1..].iter().all(|p| p.board.ships.is_empty()));
    assert!(view
        .events
        .iter()
        .filter(|e| e.kind == "radar")
        .all(|e| e.cells.is_empty() && !e.message.contains("контактов:")));
    assert!(g.act("p0", action(Weapon::Cannon, "p2", 0)).is_err());
    let active = g.current_player_id().unwrap().to_owned();
    g.leave("p0").unwrap();
    assert_eq!(g.player_count(), 3);
    assert_eq!(g.spectator_count(), 0);
    assert_eq!(g.current_player_id(), Some(active.as_str()));
    assert_eq!(g.view("p1").players[0].stats.radars, 1);
}

#[test]
fn spectators_share_unique_nicknames_and_never_block_lobby_readiness() {
    let mut g = Game::new("g".into(), "G".into(), Mode::Classic, 1);
    g.add_player("p0".into(), "Captain".into(), false).unwrap();
    g.add_player("p1".into(), "Other".into(), false).unwrap();
    assert!(g.add_spectator("s".into(), "CAPTAIN".into()).is_err());
    g.add_spectator("s".into(), "Watcher".into()).unwrap();
    assert!(g.add_player("p2".into(), "watcher".into(), false).is_err());
    assert!(g.add_spectator("s2".into(), "WATCHER".into()).is_err());
    assert!(g.add_spectator("p0".into(), "New".into()).is_err());
    assert!(g.set_ready("s", true).is_err());
    assert!(g.start("s").is_err());
    g.set_ready("p0", true).unwrap();
    g.set_ready("p1", true).unwrap();
    g.start("p0").unwrap();
    assert_eq!(g.player_count(), 2);
    assert_eq!(g.current_player_id(), Some("p0"));
    assert_eq!(g.spectator_count(), 1);
}

#[test]
fn completed_match_accepts_observers_without_restarting_it() {
    let mut g = game(Mode::Classic, 2);
    g.leave("p1").unwrap();
    assert_eq!(g.phase(), Phase::Finished);
    g.add_spectator("s".into(), "Results viewer".into())
        .unwrap();
    let view = g.view("s");
    assert_eq!(view.phase, Phase::Finished);
    assert_eq!(view.winner_id.as_deref(), Some("p0"));
    assert_eq!(view.role, "spectator");
    assert!(view.current_player_id.is_none());
    assert!(view
        .players
        .iter()
        .all(|p| p.inventory.is_none() && p.board.ships.len() == 10));
    assert!(view.reveal_all);
}

#[test]
fn wounded_enemy_hull_stays_hidden_until_the_final_deck_is_hit() {
    let mut g = game(Mode::Classic, 3);
    g.add_spectator("watch".into(), "Observer".into()).unwrap();

    for cell in [0, 1, 2] {
        g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap();
        assert_eq!(g.current_player_id(), Some("p0"));
        for viewer in ["p0", "p2", "watch"] {
            let view = g.view(viewer);
            let enemy = &view.players[1];
            assert!(
                enemy.board.ships.is_empty(),
                "{viewer} must not learn a wounded hull's shape"
            );
            assert_eq!(enemy.board.cells[cell], "hit");
            assert_eq!(enemy.board.cells[3], "unknown");
        }
        assert_eq!(g.view("p1").players[1].board.ships.len(), 10);
    }

    g.act("p0", action(Weapon::Cannon, "p1", 3)).unwrap();
    assert_eq!(g.current_player_id(), Some("p0"));
    for viewer in ["p0", "p2", "watch"] {
        let view = g.view(viewer);
        let enemy = &view.players[1];
        assert_eq!(enemy.board.ships.len(), 1);
        assert!(enemy.board.ships[0].sunk);
        assert_eq!(enemy.board.ships[0].cells, vec![0, 1, 2, 3]);
        assert!(enemy.board.cells[..4].iter().all(|cell| cell == "sunk"));
        assert_eq!(enemy.board.cells[20], "unknown");
        assert_eq!(enemy.remaining_ships, 9);
    }
    let observer = g.view("watch");
    assert!(observer.players[0].board.ships.is_empty());
    assert!(observer.players[2].board.ships.is_empty());
    assert!(observer.players.iter().all(|p| p.inventory.is_none()));
}

#[test]
fn forfeit_keeps_hulls_private_but_final_review_reveals_every_fleet() {
    let mut g = game(Mode::Classic, 3);
    g.add_spectator("watch".into(), "Observer".into()).unwrap();
    // One complete 1-deck ship is public; the wounded 4-deck ship is still hidden.
    g.act("p0", action(Weapon::Cannon, "p1", 66)).unwrap();
    g.act("p0", action(Weapon::Cannon, "p1", 0)).unwrap();
    g.leave("p1").unwrap();

    for viewer in ["p0", "p2", "watch"] {
        let board = g.view(viewer).players[1].board.clone();
        assert_eq!(board.ships.len(), 1);
        assert_eq!(board.ships[0].cells, vec![66]);
        assert!(board.ships[0].sunk);
        assert_eq!(board.cells[0], "hit");
        assert_eq!(board.cells[1], "unknown");
    }

    g.leave("p2").unwrap();
    assert_eq!(g.phase(), Phase::Finished);
    let view = g.view("watch");
    assert!(view.reveal_all);
    assert!(view.players.iter().all(|player| player.board.ships.len() == 10));
    assert_eq!(view.players[1].board.cells[0], "hit");
    assert_eq!(view.players[1].board.cells[1], "ship");
    assert_eq!(view.players[1].board.cells[66], "sunk");
    assert_eq!(view.players[0].place, Some(1));
    assert_eq!(view.players[1].place, Some(3));
    assert_eq!(view.players[2].place, Some(2));
}

#[test]
fn sunk_perimeter_marks_only_new_empty_water_without_charging_shots_or_points() {
    let mut g = game(Mode::Advanced, 3);
    g.act("p0", action(Weapon::Cannon, "p1", 0)).unwrap();
    g.act("p0", action(Weapon::Cannon, "p1", 1)).unwrap();
    g.act("p0", action(Weapon::Cannon, "p1", 2)).unwrap();
    assert!(g.view("p0").players[1].board.cells[11] == "unknown");
    assert!(!g.events.iter().any(|event| event.view.kind == "sunk_perimeter"));
    g.act("p0", action(Weapon::Cannon, "p1", 3)).unwrap();
    let view = g.view("p0");
    let perimeter = view.events.iter().find(|event| event.kind == "sunk_perimeter").unwrap();
    assert_eq!(perimeter.cells, vec![4, 10, 11, 12, 13, 14]);
    assert!(perimeter.hits.is_empty());
    let cause = view.events.iter().find(|event| Some(event.id) == perimeter.cause_event_id).unwrap();
    assert_eq!(cause.kind, "attack");
    assert_eq!(cause.cells, vec![3]);
    assert_eq!(perimeter.target_id, "p1");
    assert!(perimeter.cells.iter().all(|&cell| view.players[1].board.cells[cell] == "cleared_water"));
    assert!(perimeter.cells.iter().all(|&cell| !g.players[1].board.fired[cell]));
    assert_eq!(g.players[0].stats.shots, 4);
    assert_eq!(g.players[0].stats.hits, 4);
    assert_eq!(g.players[0].stats.sunk, 1);
    assert_eq!(g.players[0].combat_points, 6);
    assert_eq!(g.current_player_id(), Some("p0"));
}

#[test]
fn perimeter_silently_disarms_devices_and_never_grants_a_counterblast() {
    let mut g = game(Mode::Advanced, 3);
    g.players[1].board.mines.insert(14);
    g.players[1].board.aa.insert(11);
    g.players[1].board.decoys.insert(12);
    for cell in 0..4 { g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap(); }
    assert!(!g.players[1].board.mines.contains(&14));
    assert!(!g.players[1].board.aa.contains(&11));
    assert!(!g.players[1].board.decoys.contains(&12));
    assert_eq!(g.view("p0").players[1].board.cells[14], "cleared_water");
    assert_eq!(g.view("p1").players[1].board.cells[14], "cleared_water");
    assert!(!g.events.iter().any(|event| event.view.kind == "mine"));
    assert_eq!(g.players[1].stats.mines_triggered, 0);
    assert_eq!(g.players[0].stats.shots, 4);
    assert_eq!(g.players[0].combat_points, 6);
    fund_fixture(&mut g, 0, 100);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.act("p0", action(Weapon::Cannon, "p1", 14)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    // Area attacks may overlap cleared water. The removed mine stays disarmed.
    g.act("p0", action(Weapon::Bomber, "p1", 14)).unwrap();
    assert_eq!(g.players[1].stats.mines_triggered, 0);
}

#[test]
fn cannon_cannot_fire_resolved_water_or_hit_cells_and_rejections_are_atomic() {
    let mut g = game(Mode::Advanced, 3);
    g.players[1].board.mines.insert(14);
    g.players[1].board.aa.insert(11);
    for cell in 0..4 { g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap(); }
    g.act("p0", action(Weapon::Cannon, "p1", 99)).unwrap();
    next_turn(&mut g, "p0");
    let public = serde_json::to_value(g.view("p0")).unwrap();
    let owner = serde_json::to_value(g.view("p1")).unwrap();
    for cell in [0, 3, 4, 10, 11, 14, 99] {
        assert!(g.act("p0", action(Weapon::Cannon, "p1", cell)).is_err());
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), public);
        assert_eq!(serde_json::to_value(g.view("p1")).unwrap(), owner);
    }
    assert!(!g.players[1].board.mines.contains(&14));
    assert!(!g.players[1].board.aa.contains(&11));
}

#[test]
fn area_with_only_resolved_empty_water_is_rejected_before_spending() {
    for weapon in [Weapon::Bomber, Weapon::Fighter, Weapon::Torpedo, Weapon::Nuke] {
        let mut g = game(Mode::Advanced, 3);
        g.round = 4;
        fund_fixture(&mut g, 0, 100);
        // All of these clipped footprints are genuinely empty in the fixture.
        let cells = footprint(weapon, 9, 9);
        g.players[1].board.cleared.extend(cells);
        let before = serde_json::to_value(g.view("p0")).unwrap();
        assert!(g.act("p0", action(weapon, "p1", 99)).is_err(), "{weapon:?}");
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    }
}

#[test]
fn torpedo_rejects_resolved_anchors_even_if_an_old_device_is_present() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 12);
    g.players[1].board.cleared.extend(90..100);
    g.players[1].board.mines.insert(95);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.act("p0", action(Weapon::Torpedo, "p1", 99)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    assert_eq!(g.players[0].combat_points, 12);
    assert_eq!(g.players[1].stats.mines_triggered, 0);
}

#[test]
fn final_places_share_an_elimination_action_and_keep_spectators_out() {
    let mut g = game(Mode::Advanced, 3);
    g.add_spectator("watch".into(), "Observer".into()).unwrap();
    for index in [0, 1] {
        for ship in g.players[index].board.ships.clone() {
            for cell in ship.cells { if cell != 0 { g.players[index].board.fired[cell] = true; } }
        }
    }
    g.players[1].board.mines.insert(11);
    fund_fixture(&mut g, 0, 100);
    g.act("p0", action(Weapon::Bomber, "p1", 11)).unwrap();
    let view = g.view("watch");
    assert_eq!(view.phase, Phase::Finished);
    assert_eq!(view.players[0].place, Some(2));
    assert_eq!(view.players[1].place, Some(2));
    assert_eq!(view.players[2].place, Some(1));
    assert_eq!(view.players.len(), 3);
    assert_eq!(view.spectator_count, 3);
    assert!(view.players.iter().all(|player| player.board.ships.len() == 10));
}

#[test]
fn advanced_starts_at_zero_and_cannot_buy_specials_on_credit() {
    let mut g = game(Mode::Advanced, 3);
    // The round gate is open so this test isolates affordability for every special.
    g.round = 4;
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert_eq!(before["players"][0]["combat_points"], 0);
    assert_eq!(before["economy"]["starting_points"], 0);
    assert_eq!(before["economy"]["costs"]["bomber"], 14);
    assert_eq!(before["economy"]["costs"]["fighter"], 18);
    assert_eq!(before["economy"]["costs"]["nuke"], 30);
    for weapon in [
        Weapon::Radar,
        Weapon::Bomber,
        Weapon::Fighter,
        Weapon::Torpedo,
        Weapon::Nuke,
        Weapon::Mine,
        Weapon::Aa,
    ] {
        let target = if matches!(weapon, Weapon::Mine | Weapon::Aa) {
            "p0"
        } else {
            "p1"
        };
        let error = g.act("p0", action(weapon, target, 99)).unwrap_err();
        assert!(
            error.contains("Недостаточно боевых очков"),
            "{weapon:?}: {error}"
        );
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
        assert_eq!(
            g.players[0].inventory.stock(weapon),
            if weapon == Weapon::Nuke { 1 } else { 2 }
        );
    }
    assert_eq!(g.view("p1").players[0].combat_points, None);
    g.add_spectator("s".into(), "Observer".into()).unwrap();
    assert!(g
        .view("s")
        .players
        .iter()
        .all(|p| p.combat_points.is_none()));
}

#[test]
fn actual_hits_sinks_and_fleet_kills_award_points_once_and_keep_cannon_combo() {
    let mut g = game(Mode::Advanced, 3);
    for (cell, balance) in [(0, 1), (1, 2), (2, 3), (3, 6)] {
        g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap();
        assert_eq!(g.players[0].combat_points, balance);
        assert_eq!(g.players[0].stats.points_earned, balance);
        assert_eq!(g.current_player_id(), Some("p0"));
        let before = serde_json::to_value(g.view("p0")).unwrap();
        assert!(g.act("p0", action(Weapon::Cannon, "p1", cell)).is_err());
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    }
    for cell in fleet().into_iter().skip(1).flatten() {
        g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap();
    }
    // All 20 decks, all 10 ships and one eliminated fleet: 20 + 20 + 3.
    assert_eq!(g.players[0].combat_points, 43);
    assert_eq!(g.players[0].stats.points_earned, 43);
    assert_eq!(g.players[0].stats.points_spent, 0);
    assert_eq!(g.current_player_id(), Some("p0"));
    g.act("p0", action(Weapon::Cannon, "p2", 0)).unwrap();
    assert_eq!(g.players[0].combat_points, 44);
    assert_eq!(g.current_player_id(), Some("p0"));
    g.act("p0", action(Weapon::Cannon, "p2", 99)).unwrap();
    assert_eq!(g.players[0].combat_points, 44);
    assert_eq!(g.current_player_id(), Some("p2"));
}

#[test]
fn combat_earnings_purchase_radar_and_it_deducts_points_and_passes_turn() {
    let mut g = game(Mode::Advanced, 3);
    for cell in [0, 1, 2, 3] {
        g.act("p0", action(Weapon::Cannon, "p1", cell)).unwrap();
    }
    assert_eq!(g.players[0].combat_points, 6);
    g.act("p0", action(Weapon::Radar, "p2", 11)).unwrap();
    assert_eq!(g.players[0].combat_points, 1);
    assert_eq!(g.players[0].stats.points_earned, 6);
    assert_eq!(g.players[0].stats.points_spent, 5);
    assert_eq!(g.players[0].inventory.radar, 1);
    assert_eq!(g.current_player_id(), Some("p1"));
    next_turn(&mut g, "p0");
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.act("p0", action(Weapon::Radar, "p2", 11)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
}

#[test]
fn purchase_cost_is_checked_before_attack_rewards_and_air_spam_is_not_free() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 13);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    // This would hit six decks and sink a ship, but future winnings cannot fund it.
    assert!(g.act("p0", action(Weapon::Bomber, "p1", 11)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    fund_fixture(&mut g, 0, 1);
    g.act("p0", action(Weapon::Bomber, "p1", 11)).unwrap();
    assert_eq!(g.players[0].combat_points, 8);
    assert_eq!(g.players[0].stats.points_spent, 14);
    assert_eq!(g.players[0].stats.points_earned, 22);
    assert_eq!(g.players[0].inventory.bomber, 1);
    assert_eq!(g.current_player_id(), Some("p1"));
    next_turn(&mut g, "p0");
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.act("p0", action(Weapon::Bomber, "p2", 11)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
}

#[test]
fn intercepted_aircraft_spends_price_and_charge_without_a_damage_reward() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 14);
    g.players[1].board.aa.insert(11);
    g.act("p0", action(Weapon::Bomber, "p1", 22)).unwrap();
    assert_eq!(g.players[0].combat_points, 0);
    assert_eq!(g.players[0].stats.points_spent, 14);
    assert_eq!(g.players[0].stats.points_earned, 14);
    assert_eq!(g.players[0].inventory.bomber, 1);
    assert_eq!(g.players[1].combat_points, 0);
    assert_eq!(g.players[0].stats.hits, 0);
    assert_eq!(g.current_player_id(), Some("p1"));
}

#[test]
fn funded_invalid_actions_cannot_spend_points_stock_or_turn() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 100);
    // An already struck area has no legal new impact, even for an affordable weapon.
    for cell in footprint(Weapon::Bomber, 8, 8) {
        g.players[1].board.fired[cell] = true;
    }
    let before = serde_json::to_value(g.view("p0")).unwrap();
    let mut outside = action(Weapon::Bomber, "p1", 0);
    outside.x = 10;
    let mut stale = action(Weapon::Radar, "p1", 11);
    stale.expected_revision = Some(0);
    for invalid in [
        action(Weapon::Bomber, "p0", 11),
        action(Weapon::Bomber, "missing", 11),
        action(Weapon::Bomber, "p1", 88),
        action(Weapon::Mine, "p1", 99),
        action(Weapon::Mine, "p0", 0),
        action(Weapon::Aa, "p0", 0),
        action(Weapon::Nuke, "p1", 11),
        outside,
        stale,
    ] {
        assert!(g.act("p0", invalid).is_err());
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    }
}

#[test]
fn every_special_has_two_uses_except_the_single_nuke_even_when_rich() {
    for weapon in [
        Weapon::Radar,
        Weapon::Bomber,
        Weapon::Fighter,
        Weapon::Torpedo,
        Weapon::Nuke,
        Weapon::Mine,
        Weapon::Aa,
    ] {
        let mut g = game(Mode::Advanced, 3);
        fund_fixture(&mut g, 0, 1000);
        g.round = 4;
        let limit = if weapon == Weapon::Nuke { 1 } else { 2 };
        let target = if matches!(weapon, Weapon::Mine | Weapon::Aa) {
            "p0"
        } else {
            "p1"
        };
        for cell in [99, 55].into_iter().take(limit) {
            g.act("p0", action(weapon, target, cell)).unwrap();
            assert_eq!(g.current_player_id(), Some("p1"));
            next_turn(&mut g, "p0");
        }
        assert_eq!(g.players[0].inventory.stock(weapon), 0);
        assert_eq!(
            g.players[0].stats.points_spent,
            weapon.cost() * limit as u32
        );
        let before = serde_json::to_value(g.view("p0")).unwrap();
        assert!(g.act("p0", action(weapon, target, 88)).is_err());
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    }
}

#[test]
fn classic_hits_timeouts_and_forfeits_do_not_create_spendable_points() {
    let mut classic = game(Mode::Classic, 3);
    for cell in [0, 1, 2, 3] {
        classic
            .act("p0", action(Weapon::Cannon, "p1", cell))
            .unwrap();
    }
    assert_eq!(classic.players[0].combat_points, 0);
    assert_eq!(classic.players[0].stats.points_earned, 0);
    assert_eq!(classic.current_player_id(), Some("p0"));
    let mut advanced = game(Mode::Advanced, 3);
    advanced.timeout_turn().unwrap();
    advanced.leave("p1").unwrap();
    advanced.leave("p2").unwrap();
    assert!(advanced
        .players
        .iter()
        .all(|p| p.combat_points == 0 && p.stats.points_earned == 0));
    assert_eq!(advanced.players[0].stats.kills, 0);
}

mod v060;
mod v061;
