use super::*;

pub(super) fn team_game(mode: Mode, count: usize) -> Game {
    let mut g = Game::new("teams".into(), "Team test".into(), mode, 420);
    g.set_format(BattleFormat::Teams).unwrap();
    for index in 0..count {
        let id = format!("p{index}");
        g.add_player(id.clone(), format!("Captain {index}"), false).unwrap();
        g.set_fleet(&id, fleet(), vec![], vec![]).unwrap();
        g.set_ready(&id, true).unwrap();
    }
    g.start("p0").unwrap();
    g
}

fn pass_team(g: &mut Game) {
    let required = g.required_planners();
    for id in required { g.act(&id, action(Weapon::Pass, "", 0)).unwrap(); }
}

pub(super) fn volley(targets: &[(&str, usize)]) -> Action {
    let mut action = action(Weapon::Multishot, "", 0);
    action.targets = targets.iter().map(|&(id, cell)| ShotTarget {
        target_id: id.into(), x: cell % 10, y: cell / 10,
    }).collect();
    action
}

#[test]
fn partial_fleets_are_saved_but_never_ready_or_started() {
    let mut g = Game::new("partial".into(), "Placement".into(), Mode::Advanced, 9);
    g.add_player("host".into(), "Host".into(), false).unwrap();
    g.add_player("bot".into(), "Bot".into(), true).unwrap();
    g.set_ready("host", true).unwrap();
    g.set_fleet("host", vec![], vec![], vec![]).unwrap();
    let own = &g.view("host").players[0];
    assert!(!own.ready && !own.fleet_complete);
    assert!(own.board.ships.is_empty());
    assert!(g.set_ready("host", true).is_err());
    assert!(g.start("host").is_err());
    g.set_fleet("host", fleet()[..3].to_vec(), vec![], vec![]).unwrap();
    assert_eq!(g.view("host").players[0].board.ships.len(), 3);
    assert!(g.set_ready("host", true).is_err());
    for bad in [vec![vec![]], vec![vec![0, 1, 2, 3, 4]], vec![vec![0], vec![11]],
        vec![vec![0], vec![2], vec![4], vec![6], vec![8]]] {
        assert!(g.set_fleet("host", bad, vec![], vec![]).is_err());
    }
    g.set_fleet("host", fleet(), vec![], vec![]).unwrap();
    g.set_ready("host", true).unwrap();
    g.start("host").unwrap();
    assert_eq!(g.phase(), Phase::Battle);
}

#[test]
fn bot_removal_has_host_authority_and_rebalances_without_dropping_humans() {
    let mut g = Game::new("bots".into(), "Bots".into(), Mode::Advanced, 8);
    g.set_format(BattleFormat::Teams).unwrap();
    for index in 0..5 {
        g.add_player(format!("p{index}"), format!("Pilot {index}"), index != 0 && index != 2).unwrap();
    }
    assert!(g.remove_bot("p2", None).is_err());
    assert!(g.remove_bot("p0", Some("p2")).is_err());
    assert_eq!(g.remove_bot("p0", Some("p1")).unwrap(), "p1");
    assert_eq!(g.players.iter().filter(|p| p.team_id == Some(1)).count(), 2);
    assert_eq!(g.players.iter().filter(|p| p.team_id == Some(2)).count(), 2);
    assert_eq!(g.remove_bot("p0", None).unwrap(), "p4");
    assert_eq!(g.host_id(), "p0");
    assert!(g.players.iter().any(|p| p.id == "p2" && !p.bot));
    g.set_ready("p0", true).unwrap();
    g.set_ready("p2", true).unwrap();
    g.start("p0").unwrap();
    assert!(g.remove_bot("p0", None).is_err());
}

#[test]
fn team_selection_is_lobby_only_and_both_teams_must_exist() {
    let mut g = Game::new("teams".into(), "Teams".into(), Mode::Classic, 10);
    g.set_format(BattleFormat::Teams).unwrap();
    g.add_player("a".into(), "A".into(), false).unwrap();
    g.add_player("b".into(), "B".into(), false).unwrap();
    assert!(g.set_team("b", "a", 2).is_err());
    assert!(g.set_team("a", "b", 3).is_err());
    g.set_team("b", "b", 1).unwrap();
    g.set_ready("a", true).unwrap();
    g.set_ready("b", true).unwrap();
    assert!(g.start("a").is_err());
    g.set_team("a", "b", 2).unwrap();
    assert!(!g.view("b").players[1].ready);
    g.set_ready("b", true).unwrap();
    g.start("a").unwrap();
    assert!(g.set_team("a", "b", 1).is_err());
}

#[test]
fn fighter_is_an_exact_shifted_six_by_two_sweep_and_improved_keeps_the_plus() {
    for y in 0..10 {
        for x in 0..10 {
            let cells = footprint(Weapon::Fighter, x, y);
            assert_eq!(cells.len(), 12);
            assert_eq!(cells.iter().copied().collect::<BTreeSet<_>>().len(), 12);
            assert!(cells.iter().all(|&cell| cell < 100));
            assert!(cells.contains(&(y * 10 + x)));
            let rows: BTreeSet<_> = cells.iter().map(|cell| cell / 10).collect();
            let columns: BTreeSet<_> = cells.iter().map(|cell| cell % 10).collect();
            assert_eq!(rows.len(), 2);
            assert_eq!(columns.len(), 6);
        }
    }
    assert_eq!(footprint(Weapon::Fighter, 9, 9), vec![84, 85, 86, 87, 88, 89, 94, 95, 96, 97, 98, 99]);
    assert_eq!(footprint(Weapon::Improved, 5, 5), vec![45, 54, 55, 56, 65]);
}

#[test]
fn direct_shots_require_a_fresh_anchor() {
    for weapon in [Weapon::Cannon, Weapon::Multishot] {
        for cleared in [false, true] {
            let mut g = game(Mode::Advanced, 3);
            g.round = 4;
            fund_fixture(&mut g, 0, 1000);
            if cleared { g.players[1].board.cleared.insert(99); }
            else { g.players[1].board.fired[99] = true; }
            let before = serde_json::to_value(g.view("p0")).unwrap();
            let request = if weapon == Weapon::Multishot { volley(&[("p1", 99), ("p1", 98)]) }
                else { action(weapon, "p1", 99) };
            assert!(g.act("p0", request).is_err(), "{weapon:?}, cleared={cleared}");
            assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
        }
    }
}

#[test]
fn area_damage_skips_resolved_cells_and_radar_can_scan_them() {
    for weapon in [Weapon::Improved, Weapon::Bomber, Weapon::Fighter, Weapon::Nuke, Weapon::Radar] {
        let mut g = game(Mode::Advanced, 3);
        g.round = 4;
        fund_fixture(&mut g, 0, 100);
        g.players[1].board.fired[1] = true;
        g.players[1].board.cleared.insert(10);
        g.act("p0", action(weapon, "p1", 0)).unwrap();
        let event = g.view("p0").events.into_iter().find(|event| event.weapon == weapon).unwrap();
        if weapon == Weapon::Radar {
            assert!(event.cells.contains(&1) && event.cells.contains(&10));
        } else {
            assert!(!event.cells.contains(&1));
            assert!(!event.cells.contains(&10));
            assert!(!event.hits.contains(&1));
        }
        assert!(!g.players[1].board.fired[10]);
        assert_eq!(g.current_player_id(), Some("p1"));
    }
}

#[test]
fn multishot_pays_linear_cost_once_and_can_target_multiple_fleets() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 8);
    let request = volley(&[("p1", 0), ("p2", 99), ("p1", 1)]);
    assert_eq!(request.cost(), 8);
    g.act("p0", request).unwrap();
    let events: Vec<_> = g.events.iter().filter(|event| event.view.kind == "attack").collect();
    assert_eq!(events.len(), 3);
    assert!(events.iter().all(|event| event.view.weapon == Weapon::Multishot && event.view.cells.len() == 1));
    assert_eq!(g.players[0].inventory.multishot, 1);
    assert_eq!(g.players[0].stats.points_spent, 8);
    assert_eq!(g.players[0].stats.shots, 3);
    assert_eq!(g.players[0].stats.turns, 1);
    assert_eq!(g.players[0].combat_points, 2);
    assert_eq!(g.current_player_id(), Some("p1"));
}

#[test]
fn multishot_validation_is_atomic_and_does_not_spend_future_rewards() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 2);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    for request in [volley(&[]), volley(&[("p1", 0), ("p1", 0)]),
        volley(&[("p1", 0), ("p1", 1)]), volley(&[("p0", 99), ("p1", 99)]),
        volley(&vec![("p1", 99); 21])] {
        assert!(g.act("p0", request).is_err());
        assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    }
}

#[test]
fn multishot_refunds_shells_made_unnecessary_by_its_own_sunk_perimeter() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 8);
    g.act("p0", volley(&[("p1", 60), ("p1", 61), ("p1", 99)])).unwrap();
    assert_eq!(g.players[0].stats.shots, 2);
    assert_eq!(g.players[0].stats.points_spent, 5);
    assert_eq!(g.players[0].combat_points, 6);
    assert_eq!(g.players[0].inventory.multishot, 1);
    assert_eq!(g.view("p0").players[1].board.cells[61], "cleared_water");
    assert!(!g.events.iter().any(|event| event.view.kind == "attack" && event.view.cells.contains(&61)));
}

#[test]
fn decoy_is_private_false_radar_contact_and_a_real_shot_resolves_it_as_water() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 4);
    fund_fixture(&mut g, 1, 5);
    g.act("p0", action(Weapon::Decoy, "p0", 99)).unwrap();
    assert_eq!(g.view("p0").players[0].board.cells[99], "decoy");
    assert_eq!(g.view("p1").players[0].board.cells[99], "unknown");
    assert!(!g.view("p1").events.iter().any(|event| event.weapon == Weapon::Decoy));
    g.act("p1", action(Weapon::Radar, "p0", 99)).unwrap();
    assert_eq!(g.view("p1").players[0].board.cells[99], "contact");
    assert_eq!(g.view("p2").players[0].board.cells[99], "unknown");
    next_turn(&mut g, "p1");
    g.act("p1", action(Weapon::Cannon, "p0", 99)).unwrap();
    assert_eq!(g.view("p1").players[0].board.cells[99], "water");
    assert!(g.players[0].board.decoys.is_empty());
    assert_eq!(g.players[1].stats.hits, 0);
    assert_eq!(g.players[1].combat_points, 0);
    assert_eq!(g.current_player_id(), Some("p2"));
}

#[test]
fn jammer_blocks_one_whole_board_scan_without_positive_or_negative_intel() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 10);
    fund_fixture(&mut g, 1, 6);
    pass(&mut g);
    let mut jammer = action(Weapon::Jammer, "p1", 0);
    // The jammer has no spatial anchor, so arbitrary coordinates are ignored safely.
    jammer.x = usize::MAX;
    jammer.y = usize::MAX;
    g.act("p1", jammer).unwrap();
    assert_eq!(g.view("p1").players[1].jammer_active, Some(true));
    assert_eq!(g.view("p0").players[1].jammer_active, None);
    assert!(!g.view("p0").events.iter().any(|event| event.weapon == Weapon::Jammer));
    pass(&mut g);
    g.act("p0", action(Weapon::Radar, "p1", 99)).unwrap();
    assert!(g.intel.is_empty());
    assert_eq!(g.view("p0").players[1].board.cells[99], "unknown");
    let event = g.view("p0").events.into_iter().find(|event| event.kind == "jammed").unwrap();
    assert_eq!(event.target_id, "p1");
    assert_eq!(event.weapon, Weapon::Radar);
    assert!(event.cells.is_empty() && event.hits.is_empty());
    assert_eq!((event.x, event.y), (0, 0));
    assert!(!g.players[1].jammer_active);
    assert_eq!(g.players[0].stats.radars, 1);
    assert_eq!(g.players[0].inventory.radar, 1);
    assert_eq!(g.players[0].combat_points, 5);
    next_turn(&mut g, "p0");
    g.act("p0", action(Weapon::Radar, "p1", 99)).unwrap();
    assert_eq!(g.view("p0").players[1].board.cells[99], "scanned_water");
}

#[test]
fn teams_wait_for_every_member_and_share_rewards_without_individual_hit_combos() {
    let mut g = team_game(Mode::Advanced, 4);
    let revision = g.revision;
    let epoch = g.planning_epoch();
    assert!(!g.submit_plan("p0", action(Weapon::Cannon, "p1", 0), Some(epoch)).unwrap());
    assert_eq!(g.current_team_id(), Some(1));
    assert!(!g.players[1].board.fired[0]);
    assert!(g.revision > revision);
    assert!(g.events.iter().all(|event| event.view.kind != "attack"));
    assert!(g.submit_plan("p2", action(Weapon::Cannon, "p1", 1), Some(epoch)).unwrap());
    assert!(g.players[1].board.fired[0] && g.players[1].board.fired[1]);
    assert_eq!(g.team_points, [2, 0]);
    assert_eq!(g.current_team_id(), Some(2));
    assert_eq!(g.players[0].stats.turns, 1);
    assert_eq!(g.players[2].stats.turns, 1);
    assert_eq!(g.view("p0").players[2].combat_points, Some(2));
    assert_eq!(g.view("p1").teams[0].combat_points, None);
}

#[test]
fn team_reservations_cannot_overspend_and_failed_commit_keeps_the_previous_state() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(0, 10);
    g.submit_plan("p0", action(Weapon::Improved, "p1", 0), Some(1)).unwrap();
    assert_eq!(g.view("p2").players[2].combat_points, Some(4));
    assert_eq!(g.view("p0").teams[0].reserved_points, Some(6));
    assert_eq!(g.players[0].inventory.improved, 2);
    assert_eq!(g.team_points[0], 10);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.submit_plan("p2", action(Weapon::Improved, "p3", 0), Some(1)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    g.submit_plan("p2", action(Weapon::Mine, "p2", 99), Some(1)).unwrap();
    assert_eq!(g.players[0].stats.points_spent, 6);
    assert_eq!(g.players[2].stats.points_spent, 4);
    assert_eq!(g.team_points[0], 2);
    assert_eq!(g.view("p0").teams[0].reserved_points, Some(0));
}

#[test]
fn plans_can_be_replaced_and_cancelled_but_delayed_epochs_cannot_change_a_later_round() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(0, 20);
    g.submit_plan("p0", action(Weapon::Fighter, "p1", 44), Some(1)).unwrap();
    let mut replacement = action(Weapon::Improved, "p1", 0);
    replacement.expected_revision = Some(0);
    g.submit_plan("p0", replacement, Some(1)).unwrap();
    assert_eq!(g.view("p2").teams[0].reserved_points, Some(6));
    assert!(g.cancel_plan_at("p0", Some(2)).is_err());
    assert_eq!(g.plans["p0"].weapon, Weapon::Improved);
    g.cancel_plan_at("p0", Some(1)).unwrap();
    assert_eq!(g.view("p2").players[2].combat_points, Some(20));
    g.submit_plan("p0", action(Weapon::Cannon, "p1", 0), Some(1)).unwrap();
    g.submit_plan("p2", action(Weapon::Pass, "", 0), Some(1)).unwrap();
    pass_team(&mut g);
    assert_eq!(g.current_team_id(), Some(1));
    assert_eq!(g.planning_epoch(), 3);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.submit_plan("p0", action(Weapon::Cannon, "p1", 1), Some(1)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
}

#[test]
fn team_allies_share_fleets_plans_and_intel_while_opponents_and_late_spectators_do_not() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_spectator("watch".into(), "Watcher".into()).unwrap();
    g.add_points(0, 5);
    g.submit_plan("p0", action(Weapon::Radar, "p1", 0), Some(1)).unwrap();
    let ally = g.view("p2");
    assert_eq!(ally.players[0].board.ships.len(), 10);
    assert_eq!(ally.players[0].board.cells[0], "ship");
    assert!(ally.players[0].allied);
    assert_eq!(ally.planning.plans.len(), 1);
    for viewer in ["p1", "watch"] {
        let view = g.view(viewer);
        assert!(view.players[0].board.ships.is_empty());
        assert_eq!(view.players[0].board.cells[0], "unknown");
        assert!(view.players[0].inventory.is_none());
        assert!(view.planning.plans.is_empty());
        assert!(view.teams[0].combat_points.is_none());
    }
    g.submit_plan("p2", action(Weapon::Pass, "", 0), Some(1)).unwrap();
    assert_eq!(g.view("p2").players[1].board.cells[0], "contact");
    assert_eq!(g.view("watch").players[1].board.cells[0], "unknown");
    // An eliminated team member keeps allied information until leaving, without
    // regaining action rights or exposing it to a new spectator.
    g.players[2].alive = false;
    let eliminated = g.view("p2");
    assert_eq!(eliminated.role, "spectator");
    assert_eq!(eliminated.players[0].board.ships.len(), 10);
    assert_eq!(eliminated.players[1].board.cells[0], "contact");
    assert!(g.act("p2", action(Weapon::Cannon, "p1", 0)).is_err());
    g.leave("p2").unwrap();
    assert_eq!(g.view("p2").players[0].board.cells[0], "unknown");
}

#[test]
fn team_overlap_skips_empty_orders_and_reprices_remaining_multishot_targets() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(0, 100);
    g.submit_plan("p0", action(Weapon::Cannon, "p1", 0), Some(1)).unwrap();
    g.submit_plan("p2", volley(&[("p1", 0), ("p1", 99), ("p3", 99)]), Some(1)).unwrap();
    assert_eq!(g.players[2].stats.shots, 2);
    assert_eq!(g.players[2].stats.points_spent, 5);
    assert_eq!(g.team_points[0], 96);
    assert_eq!(g.players[2].inventory.multishot, 1);
    pass_team(&mut g);
    g.submit_plan("p0", action(Weapon::Improved, "p1", 1), Some(3)).unwrap();
    g.submit_plan("p2", volley(&[("p1", 1), ("p1", 2)]), Some(3)).unwrap();
    assert_eq!(g.players[2].inventory.multishot, 1);
    assert_eq!(g.players[2].stats.points_spent, 5);
    assert!(g.events.iter().any(|event| event.view.kind == "plan_cancelled" && event.view.actor_id == "p2"));
    assert_eq!(g.players[2].stats.turns, 2);
}

#[test]
fn team_area_overlap_is_filtered_even_when_a_previously_valid_anchor_was_resolved() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(0, 6);
    g.submit_plan("p0", action(Weapon::Cannon, "p1", 0), Some(1)).unwrap();
    g.submit_plan("p2", action(Weapon::Improved, "p1", 0), Some(1)).unwrap();
    let attack = &g.events.iter().find(|event| event.view.actor_id == "p2" && event.view.kind == "attack").unwrap().view;
    assert_eq!(attack.cells, vec![1, 10]);
    assert_eq!(attack.hits, vec![1]);
    assert_eq!(g.players[0].stats.hits + g.players[2].stats.hits, 2);
    assert_eq!(g.players[2].stats.points_spent, 6);
}

#[test]
fn a_team_jammer_protects_only_its_owners_board_and_only_the_next_scan() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(1, 6);
    g.add_points(0, 20);
    pass_team(&mut g);
    g.act("p1", action(Weapon::Jammer, "p1", 0)).unwrap();
    g.act("p3", action(Weapon::Pass, "", 0)).unwrap();
    assert_eq!(g.view("p3").players[1].jammer_active, Some(true));
    g.act("p0", action(Weapon::Radar, "p3", 99)).unwrap();
    g.act("p2", action(Weapon::Pass, "", 0)).unwrap();
    assert!(g.players[1].jammer_active);
    assert_eq!(g.view("p2").players[3].board.cells[99], "scanned_water");
    pass_team(&mut g);
    g.act("p0", action(Weapon::Radar, "p1", 99)).unwrap();
    g.act("p2", action(Weapon::Radar, "p1", 99)).unwrap();
    assert!(!g.players[1].jammer_active);
    assert!(!g.intel.iter().any(|intel| intel.viewer == "p0" && intel.target == "p1"));
    assert!(g.intel.iter().any(|intel| intel.viewer == "p2" && intel.target == "p1"));
    assert_eq!(g.events.iter().filter(|event| event.view.kind == "jammed").count(), 1);
}

#[test]
fn leaving_the_last_uncommitted_member_immediately_resolves_the_remaining_orders() {
    let mut g = team_game(Mode::Advanced, 4);
    g.act("p0", action(Weapon::Cannon, "p1", 0)).unwrap();
    g.leave("p2").unwrap();
    assert!(g.players[1].board.fired[0]);
    assert_eq!(g.current_team_id(), Some(2));
    assert_eq!(g.players[0].stats.turns, 1);
    assert!(g.plans.is_empty());
}

#[test]
fn team_timeout_preserves_committed_attacks_and_fills_only_missing_members_with_passes() {
    let mut g = team_game(Mode::Advanced, 4);
    g.act("p0", action(Weapon::Cannon, "p1", 0)).unwrap();
    g.timeout_turn().unwrap();
    assert!(g.players[1].board.fired[0]);
    assert_eq!(g.players[2].stats.shots, 0);
    assert_eq!(g.players[2].stats.turns, 1);
    assert_eq!(g.current_team_id(), Some(2));
    assert!(g.events.iter().any(|event| event.view.kind == "timeout" && event.view.actor_id == "p2"));
}

#[test]
fn team_victory_places_include_eliminated_allies_and_do_not_finish_after_a_single_fleet() {
    let mut g = team_game(Mode::Classic, 4);
    for index in [1, 2, 3] {
        for ship in g.players[index].board.ships.clone() {
            for cell in ship.cells { if cell != 66 { g.players[index].board.fired[cell] = true; } }
        }
    }
    pass_team(&mut g);
    g.act("p1", action(Weapon::Cannon, "p2", 66)).unwrap();
    g.act("p3", action(Weapon::Pass, "", 0)).unwrap();
    assert!(!g.players[2].alive);
    assert_eq!(g.phase(), Phase::Battle);
    g.act("p0", action(Weapon::Cannon, "p1", 66)).unwrap();
    assert_eq!(g.phase(), Phase::Battle);
    g.act("p3", action(Weapon::Pass, "", 0)).unwrap();
    g.act("p0", action(Weapon::Cannon, "p3", 66)).unwrap();
    let view = g.view("p2");
    assert_eq!(view.phase, Phase::Finished);
    assert_eq!(view.winner_team_id, Some(1));
    assert_eq!(view.players.iter().map(|p| p.place).collect::<Vec<_>>(), vec![Some(1), Some(2), Some(1), Some(2)]);
    assert!(view.reveal_all);
    assert!(view.players.iter().all(|p| p.board.ships.len() == 10));
}

#[test]
fn classic_team_mode_still_forbids_every_special_and_allied_fire() {
    let mut g = team_game(Mode::Classic, 4);
    for weapon in [Weapon::Improved, Weapon::Multishot, Weapon::Decoy, Weapon::Jammer] {
        let request = if weapon == Weapon::Multishot { volley(&[("p1", 0), ("p1", 1)]) }
            else { action(weapon, "p1", 0) };
        assert!(g.act("p0", request).is_err());
    }
    assert!(g.act("p0", action(Weapon::Cannon, "p2", 0)).is_err());
    assert!(g.plans.is_empty());
    assert_eq!(g.team_points, [0, 0]);
}

#[test]
fn team_bots_plan_without_hidden_enemy_geometry_and_finish_a_full_match() {
    let mut g = Game::new("bots".into(), "Teams".into(), Mode::Advanced, 601);
    g.set_format(BattleFormat::Teams).unwrap();
    for index in 0..6 { g.add_player(format!("b{index}"), format!("Bot {index}"), true).unwrap(); }
    g.start("b0").unwrap();
    let first = serde_json::to_value(g.bot_action().unwrap().1).unwrap();
    let mut other = g.clone();
    for index in [1, 3, 5] {
        other.players[index].board = Board::random(&mut StdRng::seed_from_u64(index as u64 + 400));
    }
    assert_eq!(serde_json::to_value(other.bot_action().unwrap().1).unwrap(), first);
    let mut commands = 0;
    while g.phase() == Phase::Battle && commands < 3000 {
        let (id, action) = g.bot_action().expect("an unplanned active-team bot must exist");
        assert!(g.players.iter().any(|p| p.id == id && p.team_id == g.current_team_id));
        g.act(&id, action).unwrap();
        commands += 1;
    }
    assert_eq!(g.phase(), Phase::Finished, "stalled after {commands} commands");
    assert!(g.winner_team_id.is_some());
    assert!(g.players.iter().all(|p| p.stats.accuracy <= 100.0));
}
