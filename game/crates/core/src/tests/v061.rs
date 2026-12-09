use super::*;
use super::v060::{team_game, volley};

#[test]
fn multishot_minimum_two_shells_costs_five_and_each_extra_shell_adds_three() {
    let economy = serde_json::to_value(Economy::default()).unwrap();
    assert_eq!(economy["costs"]["multishot"], 5);
    assert_eq!(economy["multishot_increment"], 3);
    assert_eq!(economy["multishot_min_targets"], 2);
    assert_eq!(economy["multishot_max_targets"], 20);
    for count in [2, 3, 6, 20] {
        let mut g = game(Mode::Advanced, 3);
        let cells: Vec<_> = (0..100).filter(|&cell| !g.players[1].board.occupied(cell))
            .take(count).map(|cell| ("p1", cell)).collect();
        let cost = 5 + (count as u32 - 2) * 3;
        fund_fixture(&mut g, 0, cost);
        let request = volley(&cells);
        assert_eq!(request.cost(), cost);
        g.act("p0", request).unwrap();
        assert_eq!(g.players[0].stats.shots, count as u32);
        assert_eq!(g.players[0].stats.points_spent, cost);
        assert_eq!(g.players[0].combat_points, 0);
        assert_eq!(g.players[0].inventory.multishot, 1);
        assert_eq!(g.current_player_id(), Some("p1"));
    }
}

#[test]
fn single_target_multishot_is_rejected_even_with_enough_points_without_mutation() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 30);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    let error = g.act("p0", volley(&[("p1", 99)])).unwrap_err();
    assert!(error.contains("от 2 до 20"), "{error}");
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);

    let mut team = team_game(Mode::Advanced, 4);
    team.add_points(0, 30);
    let before = serde_json::to_value(team.view("p0")).unwrap();
    assert!(team.submit_plan("p0", volley(&[("p1", 99)]), Some(1)).is_err());
    assert_eq!(serde_json::to_value(team.view("p0")).unwrap(), before);
}

#[test]
fn team_multishot_cannot_buy_its_two_shell_minimum_using_future_hit_rewards() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(0, 2);
    let before = serde_json::to_value(g.view("p0")).unwrap();
    let error = g.submit_plan("p0", volley(&[("p1", 0), ("p1", 1)]), Some(1)).unwrap_err();
    assert!(error.contains("нужно 5, доступно 2"), "{error}");
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
}

#[test]
fn team_multishot_reserves_replaces_and_releases_the_new_total_price() {
    let mut g = team_game(Mode::Advanced, 6);
    g.add_points(0, 13);
    let two = volley(&[("p1", 99), ("p1", 98)]);
    let three = volley(&[("p1", 99), ("p1", 98), ("p1", 97)]);
    let ally_two = volley(&[("p3", 99), ("p3", 98)]);
    let ally_three = volley(&[("p3", 99), ("p3", 98), ("p3", 97)]);

    assert!(!g.submit_plan("p0", two, Some(1)).unwrap());
    assert_eq!(g.view("p4").teams[0].reserved_points, Some(5));
    assert_eq!(g.view("p2").players[2].combat_points, Some(8));
    assert!(!g.submit_plan("p2", ally_three, Some(1)).unwrap());
    assert_eq!(g.view("p4").teams[0].reserved_points, Some(13));
    assert_eq!(g.view("p4").players[4].combat_points, Some(0));

    let before = serde_json::to_value(g.view("p0")).unwrap();
    assert!(g.submit_plan("p0", three.clone(), Some(1)).is_err());
    assert_eq!(serde_json::to_value(g.view("p0")).unwrap(), before);
    assert!(!g.submit_plan("p2", ally_two, Some(1)).unwrap());
    assert!(!g.submit_plan("p0", three.clone(), Some(1)).unwrap());
    assert_eq!(g.view("p4").teams[0].reserved_points, Some(13));
    g.cancel_plan_at("p0", Some(1)).unwrap();
    assert_eq!(g.view("p4").teams[0].reserved_points, Some(5));
    assert_eq!(g.view("p4").players[4].combat_points, Some(8));
    assert_eq!(g.players[0].inventory.multishot, 2);
    assert_eq!(g.players[0].stats.points_spent, 0);

    assert!(!g.submit_plan("p0", three, Some(1)).unwrap());
    assert!(g.submit_plan("p4", action(Weapon::Pass, "", 0), Some(1)).unwrap());
    assert_eq!(g.players[0].stats.shots, 3);
    assert_eq!(g.players[0].stats.points_spent, 8);
    assert_eq!(g.players[2].stats.shots, 2);
    assert_eq!(g.players[2].stats.points_spent, 5);
    assert_eq!(g.team_points[0], 0);
    assert_eq!(g.view("p0").teams[0].reserved_points, Some(0));
    assert_eq!(g.current_team_id(), Some(2));
}

#[test]
fn a_valid_team_multishot_refunds_one_skipped_shell_but_cannot_be_submitted_as_one() {
    let mut g = team_game(Mode::Advanced, 4);
    g.add_points(0, 5);
    g.submit_plan("p0", action(Weapon::Cannon, "p1", 99), Some(1)).unwrap();
    g.submit_plan("p2", volley(&[("p1", 99), ("p1", 98)]), Some(1)).unwrap();
    assert_eq!(g.players[0].stats.shots, 1);
    assert_eq!(g.players[2].stats.shots, 1);
    assert_eq!(g.players[2].stats.points_spent, 2);
    assert_eq!(g.players[2].inventory.multishot, 1);
    assert_eq!(g.team_points[0], 3);
    let shots: Vec<_> = g.events.iter().filter(|e| e.view.kind == "attack"
        && e.view.actor_id == "p2").collect();
    assert_eq!(shots.len(), 1);
    assert_eq!(shots[0].view.cells, vec![98]);
}

#[test]
fn a_volley_refunds_the_shell_cleared_by_its_first_sunk_ship() {
    let mut g = game(Mode::Advanced, 3);
    fund_fixture(&mut g, 0, 5);
    g.act("p0", volley(&[("p1", 60), ("p1", 61)])).unwrap();
    assert_eq!(g.players[0].stats.shots, 1);
    assert_eq!(g.players[0].stats.points_spent, 2);
    assert_eq!(g.players[0].combat_points, 6); // 5 initial + 3 hit/sunk - 2 actual cost.
    assert_eq!(g.players[0].inventory.multishot, 1);
    assert_eq!(g.view("p0").players[1].board.cells[61], "cleared_water");
}
