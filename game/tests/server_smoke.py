#!/usr/bin/env python3
"""Exercise a real host with independent authenticated player sessions.

Usage: python3 tests/server_smoke.py http://127.0.0.1:8787
Creates and closes test rooms. Tokens never go to stdout or evidence files.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import demo_support as game

game.BASE = (sys.argv[1] if len(sys.argv) > 1 else game.BASE).rstrip("/")
sessions = []
checks = []


def check(condition, message):
    assert condition, message
    checks.append(message)
    print("PASS:", message, flush=True)


def rejected(function, status=400):
    try:
        function()
    except game.ApiError as error:
        assert error.status == status, error
        return error.payload
    raise AssertionError("Expected the server to reject the request")


try:
    health = game.request("GET", "/api/health")
    check(health["ok"] is True and health["version"] == game.VERSION,
          f"Rust v{game.VERSION} host health endpoint responds")
    actors = game.setup_match(count=3, name="HTTP integration smoke")
    sessions.extend(actors)
    host, target, third = actors
    for session in actors:
        view = game.getstate(session)
        check(view["you"] == session["player_id"] and len(view["players"]) == 3,
              "Each session receives its own identity and all three player fields")
        for p in view["players"]:
            own = p["id"] == session["player_id"]
            assert len(p["board"]["ships"]) == (10 if own else 0)
            assert (p["inventory"] is not None) is own
            assert (p["combat_points"] is not None) is own
            assert p["board"]["cells"].count("ship") == (20 if own else 0)
        assert session["token"] not in json.dumps(view)
    check(True, "Unsunk hulls, inventory and the direct balance field are returned only to their owner")
    mine_layout = {"ships": game.fleet(0), "mines": [35], "aa": []}
    before = game.getstate(host)
    rejected(lambda: game.endpoint(host, "fleet", mine_layout))
    check(game.getstate(host)["revision"] == before["revision"],
          "Predeployment devices cannot bypass the combat-point economy")
    rejected(lambda: game.request("GET", f'/api/rooms/{host["room_id"]}/state'), 401)
    check(True, "Unauthenticated state access is rejected")
    start = game.endpoint(host, "start")
    p = game.player(start, host["player_id"])
    check(p["combat_points"] == 0 and p["stats"]["points_earned"] == 0,
          "The battle begins at zero combat points")
    check(p["inventory"] == {"radar": 2, "bomber": 2, "fighter": 2, "torpedo": 2,
                              "nuke": 1, "mine": 2, "aa": 2, "improved":2, "multishot":2, "decoy":2, "jammer":2},
          "Every special has two lifetime charges and the nuclear strike has one")
    costs = start["economy"]["costs"]
    check(costs == {"radar": 5, "bomber": 14, "fighter": 10, "torpedo": 12,
                    "nuke": 30, "mine": 4, "aa": 4, "improved":6, "multishot":2, "decoy":4, "jammer":6},
          "The server publishes authoritative weapon prices")
    rejected(lambda: game.direct_action(host, "bomber", target, 55))
    after_denial = game.getstate(host)
    check(after_denial["revision"] == start["revision"]
          and game.player(after_denial, host["player_id"])["inventory"] == p["inventory"]
          and after_denial["current_player_id"] == host["player_id"],
          "Unaffordable aviation is rejected without spending a charge or advancing the turn")
    rejected(lambda: game.direct_action(third, "cannon", host, 0))
    four = game.fleet(1)[0]
    hit = game.direct_action(host, "cannon", target, four[0], start["revision"])
    rejected(lambda: game.direct_action(host, "cannon", target, four[0], start["revision"]))
    check(hit["current_player_id"] == host["player_id"]
          and game.player(hit, host["player_id"])["combat_points"] == 1,
          "A fresh cannon hit earns one point and keeps the turn; stale replay is rejected")
    check(game.player(hit, target["player_id"])["board"]["ships"] == [],
          "A wounded enemy ship does not expose its full hull or orientation")
    for index in four[1:]:
        hit = game.direct_action(host, "cannon", target, index)
    hulls = game.player(hit, target["player_id"])["board"]["ships"]
    check(len(hulls) == 1 and hulls[0]["sunk"] and sorted(hulls[0]["cells"]) == sorted(four),
          "The final deck publishes only the exact complete sunk hull")
    check(game.player(hit, host["player_id"])["combat_points"] == 6,
          "Four fresh decks plus one sunk ship earn exactly six points")
    # This request tests coordinate validation, not the in-flight action gate.
    # Sinking the previous ship also animates its newly cleared perimeter.
    before_invalid = game.wait_action_ready(host)
    rejected(lambda: game.endpoint(host, "action", {"weapon": "radar", "target_id": target["player_id"],
                                                   "x": 10, "y": 0}))
    invalid_after = game.getstate(host)
    check(invalid_after["revision"] == before_invalid["revision"]
          and game.player(invalid_after, host["player_id"])["combat_points"] == 6,
          "An invalid paid action leaves points, charge and revision unchanged")
    index = game.fleet(1)[1][1]
    scan = game.direct_action(host, "radar", target, index)
    caster = game.player(scan, host["player_id"])
    check(caster["combat_points"] == 1 and caster["inventory"]["radar"] == 1
          and caster["stats"]["points_spent"] == 5,
          "A valid radar command deducts five points and one charge exactly once")
    check(scan["current_player_id"] == host["player_id"]
          and scan["pending_action"]["actor_id"] == host["player_id"]
          and scan["turn_deadline_ms"] == 0,
          "Radar holds the acting player and pauses the turn timer during its authoritative animation")
    after_scan = game.wait_action_ready(host)
    check(after_scan["current_player_id"] == target["player_id"]
          and after_scan["pending_action"] is None
          and after_scan["revision"] == scan["revision"],
          "A special action passes the turn after its animation, without requiring a new revision")
    check("contact" in game.player(scan, target["player_id"])["board"]["cells"],
          "Radar contacts appear in the caster's private projection")
    other_view = game.getstate(third)
    radar = next(e for e in reversed(other_view["events"]) if e["weapon"] == "radar")
    check(not {"contact", "scanned_water"} & set(game.player(other_view, target["player_id"])["board"]["cells"])
          and not radar["hits"] and not radar["cells"],
          "Radar contacts and event details are absent from another player's state")
    check(game.getstate(host)["revision"] == scan["revision"],
          "Reconnecting with the same token returns the same authoritative revision")
    watcher = game.request("POST", f'/api/rooms/{host["room_id"]}/join', {"nickname": "НАБЛЮДАТЕЛЬ"})
    sessions.append(watcher)
    observed = game.getstate(watcher)
    check(watcher["role"] == observed["role"] == "spectator" and game.public_hulls_only(observed)
          and len(observed["players"]) == 3 and observed["spectator_count"] == 1,
          "A late joiner sees no private hulls, inventory or direct balance field")
    rejected(lambda: game.direct_action(watcher, "cannon", host, 0), 403)
    check(True, "Observers cannot submit attacks")
    game.rotate_to(actors, host)
    singleton = next(ship[0] for ship in game.fleet(1) if len(ship) == 1)
    hit = game.direct_action(host, "cannon", target, singleton)
    check(game.player(hit, host["player_id"])["combat_points"] == 4,
          "A new one-deck ship grants one hit point and two sinking points")
    mine = game.direct_action(host, "mine", host, 35)
    owner = game.player(mine, host["player_id"])
    check(mine["current_player_id"] == host["player_id"]
          and mine["pending_action"]["actor_id"] == host["player_id"],
          "Mine placement retains the acting player until its deployment animation finishes")
    after_mine = game.wait_action_ready(host)
    check(owner["combat_points"] == 0 and owner["inventory"]["mine"] == 1
          and after_mine["current_player_id"] == target["player_id"]
          and after_mine["pending_action"] is None,
          "Mine placement requires four earned points, uses one charge and ends the turn after animation")
    check("mine" not in game.player(game.getstate(target), host["player_id"])["board"]["cells"],
          "Purchased defensive mines remain private")
    classic = game.setup_match(count=2, mode="classic", name="Classic smoke")
    sessions.extend(classic)
    classic_start = game.endpoint(classic[0], "start")
    rejected(lambda: game.direct_action(classic[0], "radar", classic[1], 0))
    check(all(value == 0 for value in game.player(classic_start, classic[0]["player_id"])["inventory"].values()),
          "Classic mode keeps specials unavailable")
    print(f"ALL {len(checks)} HTTP SMOKE CHECKS PASSED", flush=True)
finally:
    for session in sessions:
        try:
            game.endpoint(session, "leave")
        except (OSError, ValueError, game.ApiError):
            pass
