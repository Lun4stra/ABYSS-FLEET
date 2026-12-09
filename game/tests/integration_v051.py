#!/usr/bin/env python3
"""Focused 0.5.1 regression through the real Rust host and complete game UI.

Three authenticated clients consume the same ordinary HTTP game events. Fleet
fixtures and point preparation use public APIs; attack assertions exercise real
canvas clicks. Read-only scene/audio diagnostics observe the normal renderer and
the actual accepted Web Audio sources. No event, timer, camera or outcome is
injected. This script never records a video or exports audio.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import demo_support as game

VERSION = '0.5.1'
PORT = int(os.environ.get('ABYSS_INTEGRATION_PORT', '8917'))
BASE = f'http://127.0.0.1:{PORT}'


class Server:
    def __init__(self, out, preview):
        self.out, self.preview = out, preview

    def __enter__(self):
        binary = pathlib.Path(os.environ.get('ABYSS_SERVER_BINARY', str(
            ROOT / ('target/debug/abyss-server' if self.preview else 'target/release/abyss-server'))))
        self.sha256 = hashlib.sha256(binary.read_bytes()).hexdigest()
        rating_file = self.out / 'ratings.json'
        if rating_file.exists():
            rating_file.unlink()
        env = os.environ.copy()
        env.update(BIND_ADDR=f'127.0.0.1:{PORT}', PUBLIC_URL=BASE,
                   SERVER_NAME='ABYSS / 0.5.1 REGRESSION', TURN_SECONDS='600',
                   BOT_DELAY_MS='1200', RATING_FILE=str(rating_file))
        self.log = (self.out / 'server.log').open('w')
        self.process = subprocess.Popen([str(binary)], env=env, stdout=self.log, stderr=self.log)
        for _ in range(120):
            try:
                self.health = game.request('GET', '/api/health')
                assert self.health['version'] == VERSION, self.health['version']
                return self
            except OSError:
                if self.process.poll() is not None:
                    raise RuntimeError(f'Rust host exited; see {self.out / "server.log"}')
                time.sleep(.1)
        raise RuntimeError('Rust host did not become ready')

    def __exit__(self, *_):
        self.process.terminate()
        try:
            self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.log.close()


TRACE_JS = """() => {
  window.__v051Trace=[];
  window.__v051Timer=setInterval(()=>{
    const scene=window.abyss?.scene;if(!scene)return;
    const effects=scene.effects.filter(f=>['cannon','torpedo','mine','bomber','fighter','nuke'].includes(f.weapon));
    if(!effects.length)return;
    __v051Trace.push({at:performance.now(),currentTurn:abyss.state.current_player_id,
      pendingAction:abyss.state.pending_action,actionLocked:abyss.actionLocked,canAct:abyss.canAct,
      passDisabled:document.querySelector('#pass-turn')?.disabled,
      turnTime:document.querySelector('#turn-time')?.textContent,
      turnStatus:document.querySelector('#turn-status')?.textContent,
      turnName:document.querySelector('#turn-name')?.textContent,
      camera:scene.camera,viewport:scene.viewport,boards:scene.boards,
      action:scene.activeAction,label:document.querySelector('#visual-action-label')?.textContent,
      effects});
    if(__v051Trace.length>900)__v051Trace.shift();
  },25);
}"""


def near(a, b, tolerance=.01):
    return abs(a - b) <= tolerance


def game_fingerprint(state):
    """Only authoritative gameplay data; latency and server clock may advance."""
    return {key: state.get(key) for key in ['revision', 'phase', 'current_player_id', 'round',
                                           'winner_id', 'pending_action', 'events']} | {
        'players': [{key: player.get(key) for key in ['id', 'alive', 'board', 'stats',
                                                     'combat_points', 'inventory']}
                    for player in state['players']]}


def run_action_gate_checks(context, report, out, check, errors, pages):
    sessions = game.setup_match(3, name='Окончание атаки и повторные клетки')
    host, defender, observer = sessions
    game.endpoint(host, 'start')
    # Eight real hits earn fourteen points. A different player supplies an
    # already-missed cell without spending the host's earned attack opportunity.
    for ship in game.fleet(2)[:2]:
        for cell in ship:
            game.direct_action(host, 'cannon', observer, cell)
    game.direct_action(host, 'cannon', observer, game.fleet(2)[6][0])
    game.direct_action(host, 'pass')
    game.direct_action(defender, 'cannon', observer, 44)
    game.rotate_to(sessions, host)
    baseline = game.wait_action_ready(host)
    known = game.player(baseline, observer['player_id'])['board']['cells']
    cleared = next(i for i, value in enumerate(known) if value == 'cleared_water')
    sunk = next(i for i, value in enumerate(known) if value == 'sunk')
    check(game.player(baseline, host['player_id'])['combat_points'] == 14 and known[44] == 'water',
          'The action-gate fixture earns its aircraft and resolved cells through real ordinary actions')
    check('pending_action' in baseline and baseline['pending_action'] is None
          and isinstance(baseline.get('server_time_ms'), int),
          'The real host publishes the authoritative animation gate and server clock')

    clients, requests = [], {s['player_id']: [] for s in sessions}
    for session in sessions:
        page = context.new_page()
        pages.append(page)
        clients.append(page)
        saved = {**session, 'base': BASE, 'network_mode': 'local'}
        page.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                             'sessionStorage.setItem("abyss_session",' + json.dumps(json.dumps(saved)) + ');' +
                             'localStorage.setItem("abyss_network_mode","local");' +
                             'localStorage.setItem("abyss_reduced","false");}')
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request, player_id=session['player_id']:
                requests[player_id].append({'method': request.method, 'path': request.url,
                                            'body': request.post_data_json})
                if request.method == 'POST' and request.url.endswith('/action') else None)
        page.goto(BASE, wait_until='domcontentloaded')
        page.wait_for_function('window.abyss?.state?.phase==="battle"&&abyss.scene?.boards.length===3')
        page.keyboard.press('Shift')
        game.wait_audio_loaded(page)
        page.evaluate(TRACE_JS)

    def wait_views(state):
        expected = {key: state[key] for key in ['revision', 'current_player_id', 'pending_action']}
        for page in clients:
            page.wait_for_function("""expected=>abyss.state.revision>=expected.revision
              && abyss.state.current_player_id===expected.current_player_id
              && (expected.pending_action
                  ?abyss.state.pending_action?.action_id===expected.pending_action.action_id
                  :!abyss.state.pending_action)""", arg=expected)

    def fire(page, destination, cell):
        with page.expect_response(lambda response: response.url.endswith('/action')
                                  and response.request.method == 'POST') as pending:
            game.mouse_cell(page, destination, cell)
        response = pending.value
        assert response.status == 200, response.text()
        return response.json()

    def early_api_rejections(state, label):
        snapshot = game_fingerprint(game.getstate(host))
        rejected = []
        for sender, destination in [(host, defender), (defender, host)]:
            try:
                game.endpoint(sender, 'action', {'weapon': 'cannon', 'target_id': destination['player_id'],
                                               'x': 5, 'y': 5, 'expected_revision': state['revision']})
            except game.ApiError as error:
                rejected.append({'status': error.status, 'code': error.payload.get('code')})
            else:
                raise AssertionError('The real server accepted a premature action during ' + label)
        check(len(rejected) == 2 and all(r == {'status': 409, 'code': 'animation_in_progress'} for r in rejected),
              label + ': the server rejects both the acting player and the next player before release', rejected)
        check(game_fingerprint(game.getstate(host)) == snapshot,
              label + ': rejected premature API commands mutate no cell, event, turn, inventory or point')

    def early_ui_rejections(state, label):
        wait_views(state)
        counts = {key: len(value) for key, value in requests.items()}
        game.mouse_cell(clients[0], defender, 55)
        game.mouse_cell(clients[1], host, 55)
        hook = clients[0].evaluate("""async id=>{try{await abyss.action({weapon:'cannon',target_id:id,x:5,y:5});
          return {sent:true};}catch(error){return {sent:false,error:String(error.message||error)};}}""", defender['player_id'])
        check(not hook['sent'] and all(len(requests[key]) == count for key, count in counts.items()),
              label + ': canvas clicks and the public action hook send no premature POST')
        check(all(page.evaluate('abyss.actionLocked&&!abyss.canAct&&document.querySelector("#pass-turn").disabled&&document.querySelector("#touch-confirm").disabled')
                  for page in clients),
              label + ': all clients keep action, pass and fire controls locked')
        check(all(page.evaluate('document.querySelector("#turn-time").textContent==="-"&&document.querySelector("#turn-status").textContent==="АТАКА ВЫПОЛНЯЕТСЯ"')
                  for page in clients),
              label + ': the HUD pauses the turn timer and explicitly shows the pending attack')

    def release(expected, accepted):
        state = game.wait_action_ready(host)
        wait_views(state)
        for page in clients:
            page.wait_for_function('!abyss.actionLocked', timeout=20000)
        check(state['current_player_id'] == expected['player_id'] and state['pending_action'] is None
              and state['server_time_ms'] >= accepted['pending_action']['ends_at_ms']
              and state['revision'] == accepted['revision'],
              'The server releases the settled turn after its animation without adding a revision')
        check(590000 <= state['turn_deadline_ms'] - state['server_time_ms'] <= 600001,
              'The released turn receives the full configured timer instead of losing animation time')
        return state

    # The first hit keeps the same actor, but its combo is not usable mid-shell.
    cannon = fire(clients[0], defender, 9)
    check(cannon['pending_action']['actor_id'] == host['player_id']
          and cannon['current_player_id'] == host['player_id'] and cannon['turn_deadline_ms'] == 0,
          'A cannon hit holds its actor and pauses the turn timer during the animation')
    early_api_rejections(cannon, 'Cannon combo gate')
    early_ui_rejections(cannon, 'Cannon combo gate')
    release(host, cannon)
    check(clients[0].evaluate('abyss.canAct&&!document.querySelector("#pass-turn").disabled'),
          'The same player can continue the hit combo after the animation releases')

    # All four resolved-cell categories are rejected locally for ordinary fire.
    snapshot = game_fingerprint(game.getstate(host))
    request_count = len(requests[host['player_id']])
    effects_before = set(clients[0].evaluate('abyss.scene.effects.map(f=>f.id)'))
    for destination, cell in [(defender, 9), (observer, 44), (observer, sunk), (observer, cleared)]:
        game.mouse_cell(clients[0], destination, cell)
    clients[0].wait_for_timeout(120)
    check(len(requests[host['player_id']]) == request_count,
          'Ordinary clicks on hit, missed, sunk and cleared-perimeter cells send no POST')
    check(game_fingerprint(game.getstate(host)) == snapshot
          and set(clients[0].evaluate('abyss.scene.effects.map(f=>f.id)')).issubset(effects_before),
          'Resolved-cell clicks create no attack effect and spend no point, charge or turn')

    # The area weapon remains useful when its centre is known but neighbours are
    # fresh. This avoids applying the ordinary-shell prohibition to all weapons.
    clients[0].locator('[data-weapon="bomber"]').click()
    aircraft = fire(clients[0], defender, 9)
    attack_event = next(event for event in reversed(aircraft['events'])
                        if event['kind'] == 'attack' and event['weapon'] == 'bomber')
    check(attack_event['cells'] == [8, 18, 19] and attack_event['hits'] == [8]
          and game.player(aircraft, host['player_id'])['inventory']['bomber'] == 1,
          'Aircraft may target a resolved centre while damaging and charging only once for fresh neighbours')
    check(aircraft['current_player_id'] == host['player_id']
          and aircraft['pending_action']['actor_id'] == host['player_id'],
          'The aircraft attacker keeps the displayed turn until the entire attack finishes')
    early_api_rejections(aircraft, 'Aircraft gate')
    early_ui_rejections(aircraft, 'Aircraft gate')
    clients[0].screenshot(path=str(out / '05-aircraft-action-lock.png'))
    released = release(defender, aircraft)
    check(clients[1].evaluate('abyss.canAct&&!document.querySelector("#pass-turn").disabled')
          and clients[0].evaluate('!abyss.canAct'),
          'The next player becomes able to fire after the complete aircraft attack')
    evidence = []
    durations = []
    for idx, page in enumerate(clients):
        trace = page.evaluate('(id)=>__v051Trace.filter(t=>t.effects.some(e=>e.id===String(id)))', attack_event['id'])
        entries = [(sample, next(e for e in sample['effects'] if e['id'] == str(attack_event['id'])))
                   for sample in trace]
        check(bool(entries), f'Aircraft gate client {idx + 1} actually observes the flying attack')
        active = [(sample, effect) for sample, effect in entries
                  if effect['aircraft']['visible'] or effect['pendingCells'] or any(p['visible'] for p in effect['payloads'])]
        check(bool(active) and all(sample['currentTurn'] == host['player_id']
                                   and sample['actionLocked'] and sample['passDisabled'] for sample, _ in active),
              f'Aircraft gate client {idx + 1} retains the actor and input lock through flight and every bomb impact')
        effect = entries[0][1]
        durations.append(effect['aircraft']['duration'])
        server_duration = aircraft['pending_action']['ends_at_ms'] - aircraft['pending_action']['started_at_ms']
        check(server_duration >= max(effect['aircraft']['duration'], *(p['impactAt'] for p in effect['payloads'])),
              f'Aircraft gate client {idx + 1} fits its full flight and final bomb inside the shared server timeline')
        evidence.append({'samples': trace, 'audio': page.evaluate('(id)=>abyss.audio.recentEffects.filter(e=>e.eventId===String(id))', attack_event['id'])})
    check(max(durations) == min(durations),
          'Own, defending and third-party aircraft use the same authoritative flight duration', durations)
    # A real next-player command is accepted only now, on the newly granted turn.
    next_action = fire(clients[1], host, 55)
    check(next_action['revision'] > released['revision']
          and next_action['pending_action']['actor_id'] == defender['player_id'],
          'The next player can submit a genuine new shot after unlock')
    game.wait_action_ready(defender)
    check(not errors and all(not page.evaluate('abyss.audio.errors') for page in clients),
          'Action gates and repeated-cell checks produce no JavaScript or audio errors')
    report['scenarios']['action_gates'] = {'cannon_pending': cannon['pending_action'],
                                          'aircraft_pending': aircraft['pending_action'],
                                          'aircraft_event': attack_event, 'clients': evidence,
                                          'action_post_counts': {key: len(value) for key, value in requests.items()}}


def run_finished_room_checks(context, report, out, check, errors, pages):
    """Two authenticated humans, one hit, one surrender and normal results exit."""
    page = context.new_page()
    pages.append(page)
    page.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                         'sessionStorage.removeItem("abyss_session");' +
                         'localStorage.setItem("abyss_network_mode","local");' +
                         'localStorage.setItem("abyss_reduced","false");}')
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(BASE, wait_until='domcontentloaded')
    page.locator('#connect-nickname').fill('КОНТРОЛЬ ПОРТА')
    page.locator('#server-address').fill(BASE.removeprefix('http://'))
    page.locator('#connect-server').click()
    page.wait_for_selector('#new-operation')
    initial_profile = page.evaluate('abyss.rating.profile')
    check(initial_profile['rating'] == 1000 and initial_profile['level'] == 4,
          'A connected new rating identity starts at 1000 Elo and level four of ten')
    page.locator('#menu-profile').click()
    page.wait_for_selector('[data-testid="rating-card"] [data-testid="rating-level"]')
    check(page.locator('[data-testid="rating-card"] [data-testid="rating-level"]').get_attribute('data-level') == '4'
          and '1000' in page.locator('[data-testid="rating-card"] .rating-number').inner_text(),
          'The visible profile card displays the initial fourth level beside its 1000 Elo')
    page.wait_for_function('document.querySelector(".modal-backdrop")?.dataset.transition==="open"')
    page.screenshot(path=str(out / '07-rating-profile-level-four.png'))
    page.locator('.modal-close').click()
    page.wait_for_function('!document.querySelector(".modal-backdrop")')
    page.locator('#new-operation').click()
    page.locator('#room-name').fill('Завершённая операция')
    page.locator('#bot-count').fill('0')
    page.locator('#create-room').click()
    page.wait_for_function('abyss.state?.phase==="lobby"')
    host = json.loads(page.evaluate('sessionStorage.getItem("abyss_session")'))
    peer_identity = game.request('POST', '/api/profiles', {'nickname': 'КОНТРОЛЬ БУЯ'})
    check(peer_identity['profile']['rating'] == 1000 and peer_identity['profile']['level'] == 4,
          'The second independently authenticated profile also starts at level four')
    peer = game.request('POST', f'/api/rooms/{host["room_id"]}/join',
                        {'nickname': 'КОНТРОЛЬ БУЯ', 'profile_id': peer_identity['profile_id'],
                         'profile_token': peer_identity['profile_token']})
    for index, session in enumerate([host, peer]):
        game.endpoint(session, 'fleet', {'ships': game.fleet(index), 'mines': [], 'aa': []})
        game.endpoint(session, 'ready', {'ready': True})
    game.endpoint(host, 'start')
    page.wait_for_function('abyss.state?.phase==="battle"&&abyss.scene?.boards.length===2')
    check(page.evaluate('abyss.state.rating.rated&&abyss.state.players.every(p=>p.rating.level===4)'),
          'The actual two-human match exposes both starting levels and qualifies for Elo')
    initial_ladder = game.request('GET', '/api/leaderboard')['players']
    profile_ids = {initial_profile['id'], peer_identity['profile_id']}
    check(not any(player['id'] in profile_ids for player in initial_ladder),
          'New profiles enter the public leaderboard only after a completed rated match')
    # A separate already-open directory must update itself when this game ends.
    guest = context.new_page()
    pages.append(guest)
    guest.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                          'sessionStorage.removeItem("abyss_session");' +
                          'localStorage.setItem("abyss_network_mode","local");}')
    guest.on('pageerror', lambda error: errors.append(str(error)))
    guest.goto(BASE, wait_until='domcontentloaded')
    guest.locator('#connect-nickname').fill('КОНТРОЛЬ ПОРТА')
    guest.locator('#server-address').fill(BASE.removeprefix('http://'))
    guest.locator('#connect-server').click()
    guest.wait_for_selector('[data-join="' + host['room_id'] + '"]')
    guest.evaluate('window.__finishedDirectoryButton=document.querySelector("#new-operation")')
    check(guest.evaluate('abyss.view==="directory"&&abyss.session===null'),
          'An independent visible directory lists the still-active room without joining it')
    page.keyboard.press('Shift')
    game.wait_audio_loaded(page)
    with page.expect_response(lambda response: response.url.endswith('/action')
                              and response.request.method == 'POST') as pending:
        game.mouse_cell(page, peer, game.fleet(1)[0][0])
    assert pending.value.status == 200, pending.value.text()
    game.wait_action_ready(host)
    page.wait_for_function('!abyss.actionLocked')
    page.evaluate("""() => {
      window.__finishedRoomTrace=[];
      window.__finishedRoomTimer=setInterval(()=>{
        if(abyss.state?.phase!=='finished')return;
        __finishedRoomTrace.push({at:performance.now(),view:abyss.view,review:abyss.finalReview,
          visible:document.visibilityState==='visible',reveal:abyss.scene?.reveal||null,
          hulls:abyss.scene?.boards.map(b=>b.visibleHulls.length)||[]});
      },50);
    }""")
    game.endpoint(peer, 'leave')
    finished = game.wait_action_ready(host)
    check(finished['phase'] == 'finished' and finished['rating']['status'] == 'settled',
          'One ordinary hit followed by a real surrender finishes and settles the rated match')
    catalog = game.request('GET', '/api/rooms')['rooms']
    check(all(room['id'] != host['room_id'] for room in catalog),
          'A finished room disappears from the server directory while its participant reviews the result')
    guest.wait_for_function('(id)=>!document.querySelector(`[data-join="${id}"]`)',
                            arg=host['room_id'], timeout=7000)
    check(guest.evaluate('window.__finishedDirectoryButton===document.querySelector("#new-operation")'),
          'The already-open directory removes the finished room automatically without remounting its main controls')
    page.wait_for_function('abyss.finalReview.stage==="revealing"', timeout=15000)
    check(page.evaluate('abyss.view==="battle"&&abyss.scene.reveal.enabled&&abyss.scene.boards.every(b=>b.visibleHulls.length===10)'),
          'The active participant still receives a complete final fleet reveal after directory removal')
    page.wait_for_function('abyss.view==="results"', timeout=25000)
    completed_at = page.evaluate('performance.now()')
    review_trace = page.evaluate('__finishedRoomTrace')
    review_samples = [sample for sample in review_trace if sample['review']['stage'] == 'revealing']
    check(bool(review_samples) and completed_at - review_samples[0]['at'] >= 9900
          and page.evaluate('abyss.finalReview.elapsedMs===10000')
          and all(sample['visible'] and sample['hulls'] == [10, 10] for sample in review_samples),
          'The hidden finished room remains available for ten full visible review seconds before results')
    check(page.locator('[data-testid="results-table"]').is_visible()
          and page.locator('#results-battle').count() == 0,
          'Finished results remain available and offer no return-to-battle control')
    check(page.locator('[data-testid="results-table"] [data-testid="rating-level"][data-level="4"]').count() == 2,
          'The finished results display the current Elo level of both players')
    page.screenshot(path=str(out / '06-finished-results-before-cleanup.png'))
    history_before = next(record for record in page.evaluate('abyss.profile.history')
                          if record['room_id'] == host['room_id'])
    ladder_before = {player['id']: player for player in game.request('GET', '/api/leaderboard')['players']
                     if player['id'] in profile_ids}
    check(len(ladder_before) == 2 and all(player['games'] == 1 and player['level'] == 4 for player in ladder_before.values()),
          'Both profiles enter the leaderboard with one durable result and their current fourth level')
    with page.expect_response(lambda response: response.url.endswith('/leave')
                              and response.request.method == 'POST') as leaving:
        page.locator('#results-rooms').click()
    assert leaving.value.status == 200, leaving.value.text()
    page.wait_for_function('abyss.session===null&&abyss.state===null&&abyss.view==="directory"')
    check(page.evaluate('sessionStorage.getItem("abyss_session")===null'),
          'Leaving finished results clears both the live game session and its stored restore token')
    try:
        game.getstate(host)
    except game.ApiError as error:
        check(error.status == 404, 'The finished room state endpoint returns 404 after its last participant leaves')
    else:
        raise AssertionError('The completed room was retained after every participant left')
    ladder_after = {player['id']: player for player in game.request('GET', '/api/leaderboard')['players']
                    if player['id'] in profile_ids}
    stable_keys = ['id', 'rating', 'games', 'wins', 'level']
    check({key: {field: value[field] for field in stable_keys} for key, value in ladder_before.items()}
          == {key: {field: value[field] for field in stable_keys} for key, value in ladder_after.items()},
          'Deleting the finished room preserves both players ratings, levels and game totals')
    history_after = next(record for record in page.evaluate('abyss.profile.history')
                         if record['room_id'] == host['room_id'])
    check(history_after == history_before,
          'The completed match remains unchanged in local player history after room deletion')
    page.wait_for_selector('#new-operation')
    page.screenshot(path=str(out / '09-clean-directory.png'))
    page.locator('#menu-rating').click()
    page.wait_for_selector('[data-testid="rating-table"]')
    check(page.locator('[data-testid="rating-table"] tbody tr').count() == 2
          and page.locator('[data-testid="rating-table"] [data-testid="rating-level"][data-level="4"]').count() == 2,
          'The visible leaderboard keeps both rated players and their levels after room deletion')
    page.wait_for_function('document.querySelector(".modal-backdrop")?.dataset.transition==="open"')
    page.screenshot(path=str(out / '08-rating-leaderboard.png'))
    page.locator('.modal-close').click()
    page.wait_for_function('!document.querySelector(".modal-backdrop")')
    check(not errors and not page.evaluate('abyss.audio.errors') and not guest.evaluate('abyss.audio.errors'),
          'Rating levels, final review and room cleanup produce no JavaScript or audio errors')
    report['scenarios']['finished_room_cleanup'] = {'room_id': host['room_id'],
                                                   'initial_profile': initial_profile,
                                                   'review_trace': review_trace,
                                                   'rating_before': ladder_before,
                                                   'rating_after': ladder_after,
                                                   'history_preserved': True,
                                                   'live_directory_removed_without_manual_refresh': True}


def run_mine_checks(context, report, out, check, errors, pages):
    """An actual mine is earned, deployed and shot through normal APIs/UI."""
    sessions = game.setup_match(3, name='Ответный взрыв мины')
    attacker, owner, witness = sessions
    game.endpoint(attacker, 'start')
    game.direct_action(attacker, 'pass')
    game.direct_action(owner, 'cannon', attacker, 49)
    game.direct_action(owner, 'cannon', attacker, 0)
    earned = game.player(game.getstate(owner), owner['player_id'])['combat_points']
    game.direct_action(owner, 'mine', owner, 21)
    game.direct_action(witness, 'pass')
    check(earned == 4 and game.player(game.getstate(owner), owner['player_id'])['inventory']['mine'] == 1,
          'The mine owner earns four points in real combat and spends one of two mines')
    before = game.wait_action_ready(attacker)
    check(game.player(before, owner['player_id'])['board']['cells'][21] == 'unknown',
          'The deployed mine is invisible to its future attacker before contact')
    living_before = [ship['cells'] for ship in game.player(before, attacker['player_id'])['board']['ships']
                     if not ship['sunk']]
    mine_pages = []
    for session in sessions:
        page = context.new_page()
        pages.append(page)
        mine_pages.append(page)
        saved = {**session, 'base': BASE, 'network_mode': 'local'}
        page.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                             'sessionStorage.setItem("abyss_session",' + json.dumps(json.dumps(saved)) + ');' +
                             'localStorage.setItem("abyss_network_mode","local");' +
                             'localStorage.setItem("abyss_reduced","false");}')
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(BASE, wait_until='domcontentloaded')
        page.wait_for_function('window.abyss?.state?.phase==="battle"&&abyss.scene?.boards.length===3')
        page.keyboard.press('Shift')
        game.wait_audio_loaded(page)
        page.evaluate(TRACE_JS)

    # Distinct zoom proves that visual distance cannot set counterstrike delay.
    point = game.mouse_cell(mine_pages[2], owner, 21, click=False)
    mine_pages[2].mouse.wheel(0, -180)
    mine_pages[2].wait_for_timeout(100)
    cameras = [page.evaluate('abyss.scene.camera') for page in mine_pages]
    revision = mine_pages[0].evaluate('abyss.state.revision')
    with mine_pages[0].expect_response(lambda response: response.url.endswith('/action')
                                     and response.request.method == 'POST') as pending:
        game.mouse_cell(mine_pages[0], owner, 21)
    response = pending.value
    assert response.status == 200, response.text()
    after = game.getstate(attacker)
    for page in mine_pages:
        page.wait_for_function('(rev)=>abyss.state.revision>=rev', arg=after['revision'])
    fresh = [event for event in after['events'] if event['id'] > max(e['id'] for e in before['events'])]
    shot = next(event for event in fresh if event['kind'] == 'attack')
    mine = next(event for event in fresh if event['kind'] == 'mine')
    check(after['revision'] > revision and shot['actor_id'] == attacker['player_id']
          and shot['target_id'] == owner['player_id'] and mine['cause_event_id'] == shot['id'],
          'The real cannon event triggers exactly its matching mine response')
    check(mine['actor_id'] == owner['player_id'] and mine['target_id'] == attacker['player_id']
          and mine['cells'] == [10, 11, 12, 20, 21, 22, 30, 31, 32]
          and mine['hits'] == [20, 21, 22],
          'The mine response strikes the original attacker field at the correct three-by-three coordinates')
    check(after['current_player_id'] == attacker['player_id']
          and after['pending_action']['actor_id'] == attacker['player_id'],
          'The triggering attacker keeps the turn until both mine explosions finish')

    mine_pages[0].wait_for_function('(id)=>abyss.scene.effects.some(f=>f.id===String(id)&&f.mine?.sourceVisible)',
                                   arg=mine['id'], timeout=10000)
    mine_pages[0].screenshot(path=str(out / '03-mine-source-reveal.png'))
    mine_pages[0].wait_for_function('(id)=>abyss.scene.effects.some(f=>f.id===String(id)&&f.impactCallbacks>0)',
                                   arg=mine['id'], timeout=10000)
    mine_pages[0].screenshot(path=str(out / '04-mine-direct-counterblast.png'))
    for page in mine_pages:
        page.wait_for_function('abyss.scene.pendingDuration<=0', timeout=15000)
    settled = game.wait_action_ready(attacker)
    check(settled['current_player_id'] == owner['player_id'],
          'The next player receives the turn after the direct mine counterblast finishes')

    clients, gaps = [], []
    report['scenarios']['mine_direct_counterblast'] = {'shot': shot, 'mine': mine, 'clients': clients,
                                                       'counterblast_delay_ms': gaps}
    for idx, page in enumerate(mine_pages):
        traces = page.evaluate('(id)=>__v051Trace.filter(t=>t.effects.some(e=>e.id===String(id)))', mine['id'])
        audio = page.evaluate('(id)=>abyss.audio.recentEffects.filter(e=>e.eventId===String(id))', mine['id'])
        effects = [next(effect for effect in trace['effects'] if effect['id'] == str(mine['id']))
                   for trace in traces]
        clients.append({'traces': traces, 'audio': audio})
        check(bool(effects) and all(effect['targetId'] == attacker['player_id'] for effect in effects),
              f'Mine client {idx + 1} keeps the counterblast attached to the attacker field')
        check(all(not effect['mine']['transferVisible'] and effect['mine']['transferDuration'] == 0
                  and not effect['mine']['targetVisible'] for effect in effects),
              f'Mine client {idx + 1} has no travelling or arriving mine object')
        check(all(effect['phase'] not in ['mine-transfer', 'mine-arrival'] for effect in effects),
              f'Mine client {idx + 1} never enters a projectile-transfer phase')
        first = effects[0]
        gaps.append(first['mine']['counterstrikeAt'] - first['mine']['detonateAt'])
        check(any(effect['mine']['sourceVisible'] and len(effect['pendingCells']) == len(mine['cells'])
                  for effect in effects),
              f'Mine client {idx + 1} first reveals the source mine while all counterstrike damage stays masked')
        for trace, effect in zip(traces, effects):
            origin_board = next(board for board in trace['boards'] if board['id'] == owner['player_id'])
            target_board = next(board for board in trace['boards'] if board['id'] == attacker['player_id'])
            for board, position in [(origin_board, effect['mine']['sourcePosition']),
                                    (target_board, effect['mine']['targetPosition'])]:
                assert near(position['x'], board['screen']['x'] + board['screen']['size'] * .15)
                assert near(position['y'], board['screen']['y'] + board['screen']['size'] * .25)
            position = effect['mine'].get('position')
            if position is not None:
                source_position = effect['mine']['sourcePosition']
                target_position = effect['mine']['targetPosition']
                assert ((near(position['x'], source_position['x']) and near(position['y'], source_position['y']))
                        or (near(position['x'], target_position['x']) and near(position['y'], target_position['y'])))
            if idx != 0 and set(effect['pendingCells']).intersection({20, 21, 22}):
                assert not any(set(hull['cells']) == {20, 21, 22} for hull in target_board['visibleHulls'])
        check(True, f'Mine client {idx + 1} positions both blast sites correctly with no intermediate path or early hull reveal')
        impacts = [cue for cue in audio if cue['kind'] == 'impact']
        cues = [cue for cue in audio if cue['kind'] == 'effect']
        check(len(impacts) == 9 and {cue['cellIndex'] for cue in impacts} == set(mine['cells'])
              and all((cue['name'] == 'hit') == (cue['cellIndex'] in mine['hits']) for cue in impacts),
              f'Mine client {idx + 1} plays exactly one correctly classified impact for each real counterblast cell')
        check([cue['name'] for cue in cues] == ['deploy', 'hit', 'hit']
              and [cue.get('phase') for cue in cues] == ['reveal', 'detonate', 'counterstrike']
              and all(cue['roomId'] == attacker['room_id'] for cue in cues)
              and cues[0]['scheduledAtMs'] <= cues[1]['scheduledAtMs'] <= cues[2]['scheduledAtMs']
              <= min(cue['scheduledAtMs'] for cue in impacts),
              f'Mine client {idx + 1} orders source reveal, source explosion and direct counterblast audio without a flight cue')
        viewport = traces[0]['viewport']

        def audio_pan(position):
            return max(-.85, min(.85, ((position['x'] - viewport['x']) / viewport['width'] - .5) * 1.5))

        check(near(cues[0]['pan'], audio_pan(first['mine']['sourcePosition']))
              and near(cues[1]['pan'], audio_pan(first['mine']['sourcePosition']))
              and near(cues[2]['pan'], audio_pan(first['mine']['targetPosition']))
              and all(cue['toPan'] is None for cue in cues),
              f'Mine client {idx + 1} places the two source cues at the mine field and the counterblast cue at the attacker field')
        page.evaluate('async()=>{await abyss.refresh();await abyss.refresh();}')
        page.wait_for_timeout(80)
        after_refresh_audio = page.evaluate('(id)=>abyss.audio.recentEffects.filter(e=>e.eventId===String(id))', mine['id'])
        check(after_refresh_audio == audio,
              f'Mine client {idx + 1} does not replay a phase or cell sound when the same state is refreshed')
        check(page.evaluate('abyss.scene.camera') == cameras[idx],
              f'Mine client {idx + 1} preserves the user camera throughout both explosions')
        shot_traces = page.evaluate('(id)=>__v051Trace.flatMap(t=>t.effects.filter(e=>e.id===String(id)))', shot['id'])
        check(bool(shot_traces) and all(effect['launchOrigin']['boardId'] == attacker['player_id'] for effect in shot_traces),
              f'Mine client {idx + 1} keeps the triggering cannon origin on its actual shooter')
        if idx == 0:
            check(shot_traces[0]['cannonOrigin']['shipCells'] in living_before,
                  'The mine-triggering own cannon uses a ship that was alive before the immediate server counterstrike')
        else:
            check(all(effect['cannonOrigin']['shipCells'] is None for effect in shot_traces),
                  f'Mine client {idx + 1} receives no hidden cannon muzzle coordinates')
            view = page.evaluate('(id)=>abyss.state.players.find(p=>p.id===id).board', attacker['player_id'])
            check(all(ship['sunk'] for ship in view['ships']) and view['cells'][0] == 'hit'
                  and all(view['cells'][cell] == 'unknown' for cell in [1, 2, 3]),
                  f'Mine client {idx + 1} still sees only sunk hulls and individual hits on the attacker field')
    check(max(gaps) - min(gaps) <= 1 and 0 <= min(gaps) <= 160,
          'Direct counterblast delay is short and independent of field distance, viewer layout and zoom', gaps)
    check(not errors and all(not page.evaluate('abyss.audio.errors') for page in mine_pages),
          'The full mine scenario produces no JavaScript or actual audio errors')
    report['scenarios']['mine_direct_counterblast'] = {'shot': shot, 'mine': mine, 'clients': clients,
                                                       'counterblast_delay_ms': gaps}


def run_focused_preview(scope='mine'):
    out = ROOT / 'artifacts' / ('integration-v051-' + scope + '-preview')
    out.mkdir(parents=True, exist_ok=True)
    for stale_failure in out.glob('failure-client-*.png'):
        stale_failure.unlink()
    game.BASE, game.OUT, game.PREVIEW, game.VERSION = BASE, out, True, VERSION
    checks, errors, pages = [], [], []
    report = {'version': VERSION, 'preview_only': True, 'scope': scope,
              'video_created': False, 'audio_export_created': False, 'assertions': checks,
              'errors': errors, 'scenarios': {}, 'source_hashes': {
                  name: hashlib.sha256((ROOT / 'web' / name).read_bytes()).hexdigest()
                  for name in ['app.js', 'scene.js', 'audio.js']}}

    def check(value, name, evidence=None):
        item = {'ok': bool(value), 'name': name}
        if evidence is not None:
            item['evidence'] = evidence
        checks.append(item)
        print(('PASS ' if value else 'FAIL ') + name, flush=True)
        assert value, name

    with Server(out, True) as server, sync_playwright() as pw:
        report['server_binary_sha256'] = server.sha256
        browser = pw.chromium.launch(**game.browser_options())
        context = browser.new_context(viewport={'width': 1600, 'height': 1000},
                                      device_scale_factor=1, locale='ru-RU', reduced_motion='no-preference')
        game.route_preview_assets(context)
        try:
            run_scenario = {'mine': run_mine_checks, 'gates': run_action_gate_checks,
                            'cleanup': run_finished_room_checks}[scope]
            run_scenario(context, report, out, check, errors, pages)
            report.update(count=len(checks), passed=True)
        except Exception as error:
            report['failure'] = str(error)
            for idx, page in enumerate(pages):
                if not page.is_closed():
                    page.screenshot(path=str(out / f'failure-client-{idx + 1}.png'))
            raise
        finally:
            (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
            context.close()
            browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--mine-preview', action='store_true',
                        help='Only run the direct mine counterblast UI scenario against current web sources')
    parser.add_argument('--gates-preview', action='store_true',
                        help='Only run the authoritative action-gate and repeat-cell UI checks')
    parser.add_argument('--cleanup-preview', action='store_true',
                        help='Only run rating-level and completed-room review/cleanup checks')
    args = parser.parse_args()
    if args.mine_preview:
        run_focused_preview('mine')
        return
    if args.gates_preview:
        run_focused_preview('gates')
        return
    if args.cleanup_preview:
        run_focused_preview('cleanup')
        return
    out = ROOT / 'artifacts' / ('integration-v051-preview' if args.preview else 'integration-v051')
    out.mkdir(parents=True, exist_ok=True)
    for stale_failure in out.glob('failure-client-*.png'):
        stale_failure.unlink()
    game.BASE, game.OUT, game.PREVIEW, game.VERSION = BASE, out, args.preview, VERSION
    assertions, errors, contexts, pages = [], [], [], []
    report = {'version': VERSION, 'preview_only': args.preview, 'video_created': False,
              'audio_export_created': False, 'assertions': assertions, 'errors': errors,
              'scenarios': {}, 'source_hashes': {}}

    def check(value, name, evidence=None):
        entry = {'ok': bool(value), 'name': name}
        if evidence is not None:
            entry['evidence'] = evidence
        assertions.append(entry)
        print(('PASS ' if value else 'FAIL ') + name, flush=True)
        assert value, name

    with Server(out, args.preview) as server, sync_playwright() as pw:
        report['server_binary_sha256'] = server.sha256
        check(server.health['version'] == VERSION, 'The real HTTP host reports version 0.5.1')
        for name in ['app.js', 'scene.js', 'audio.js']:
            source = (ROOT / 'web' / name).read_bytes()
            report['source_hashes'][name] = hashlib.sha256(source).hexdigest()
            if not args.preview:
                with urllib.request.urlopen(BASE + '/' + name, timeout=15) as response:
                    actual = response.read()
                check(actual == source, 'Release embeds the exact verified ' + name)

        sessions = game.setup_match(3, name='Проверка снаряда и торпеды')
        host, defender, observer = sessions
        game.endpoint(host, 'start')
        # A dead own ship cannot be selected as the next cosmetic muzzle.
        game.direct_action(host, 'pass')
        for cell in game.fleet(0)[0]:
            game.direct_action(defender, 'cannon', host, cell)
        game.direct_action(defender, 'pass')
        game.direct_action(observer, 'pass')
        # Exactly 24 points, earned by ordinary hits and five completed hulls.
        for ship in game.fleet(2)[:5]:
            for cell in ship:
                game.direct_action(host, 'cannon', observer, cell)
        before = game.wait_action_ready(host)
        own = game.player(before, host['player_id'])
        living = [ship['cells'] for ship in own['board']['ships'] if not ship['sunk']]
        check(own['combat_points'] == 24 and len(living) == 9,
              'Public API preparation earns 24 points and leaves exactly nine living own launch ships')
        check(all(p['alive'] for p in before['players']), 'All three human fleets remain alive')
        browser = pw.chromium.launch(**game.browser_options())
        try:
            context = browser.new_context(viewport={'width': 1600, 'height': 1000},
                                          device_scale_factor=1, locale='ru-RU',
                                          reduced_motion='no-preference')
            contexts.append(context)
            game.route_preview_assets(context)
            for index, session in enumerate(sessions):
                saved = {**session, 'base': BASE, 'network_mode': 'local'}
                page = context.new_page()
                pages.append(page)
                page.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                                     'sessionStorage.setItem("abyss_session",' +
                                     json.dumps(json.dumps(saved)) + ');' +
                                     'localStorage.setItem("abyss_network_mode","local");' +
                                     'localStorage.setItem("abyss_reduced","false");}')
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(BASE, wait_until='domcontentloaded')
                page.wait_for_function('window.abyss?.state?.phase==="battle"&&abyss.scene?.boards.length===3')
                page.keyboard.press('Shift')
                game.wait_audio_loaded(page)
                page.evaluate(TRACE_JS)
                check(page.evaluate('document.visibilityState==="visible"&&abyss.audio.state==="running"'),
                      f'Client {index + 1} has a visible full game and a running real AudioContext')
            main, target, third = pages

            def wait_all(revision):
                for page in pages:
                    page.wait_for_function('(rev)=>abyss.state.revision>=rev', arg=revision)

            def wait_clear():
                for page in pages:
                    page.wait_for_function('abyss.scene.pendingDuration<=0', timeout=15000)
                settled = game.wait_action_ready(host)
                expected = {key: settled[key] for key in ['revision', 'current_player_id']}
                for page in pages:
                    page.wait_for_function("""expected=>abyss.state.revision>=expected.revision
                      && abyss.state.current_player_id===expected.current_player_id
                      && !abyss.state.pending_action&&!abyss.actionLocked""", arg=expected)

            def event_for(weapon):
                view = game.getstate(host)
                return next(e for e in reversed(view['events'])
                            if e['kind'] == 'attack' and e['weapon'] == weapon)

            def fire(page, destination, cell):
                revision = page.evaluate('abyss.state.revision')
                with page.expect_response(lambda response: response.url.endswith('/action')
                                           and response.request.method == 'POST') as pending:
                    game.mouse_cell(page, destination, cell)
                response = pending.value
                assert response.status == 200, response.text()
                page.wait_for_function('(rev)=>abyss.state.revision>rev', arg=revision)
                return response.json()

            def collect(event_id):
                result = []
                for page in pages:
                    traces = page.evaluate('(id)=>__v051Trace.filter(t=>t.effects.some(e=>e.id===String(id)))', event_id)
                    result.append({'traces': traces,
                                   'audio': page.evaluate('(id)=>abyss.audio.recentEffects.filter(e=>e.eventId===String(id))', event_id)})
                return result

            # A different client pans/zooms its actual canvas, then observes a
            # foreign shooter while the authoritative turn remains held.
            baseline = third.evaluate('abyss.scene.camera')
            cursor = game.mouse_cell(third, host, 45, click=False)
            third.mouse.wheel(0, -180)
            third.wait_for_timeout(100)
            third.mouse.down(button='right')
            third.mouse.move(cursor['x'] - 35, cursor['y'] + 25, steps=3)
            third.mouse.up(button='right')
            camera_before = [page.evaluate('abyss.scene.camera') for page in pages]
            check(camera_before[2]['scale'] > baseline['scale'],
                  'The observing client really zooms and pans with input events before the shot')
            fire(main, defender, 55)
            after = game.getstate(host)
            wait_all(after['revision'])
            cannon = event_for('cannon')
            check(cannon['actor_id'] == host['player_id'] and cannon['hits'] == []
                  and after['current_player_id'] == host['player_id']
                  and after['pending_action']['actor_id'] == host['player_id'],
                  'A real canvas miss retains the firing player until its animation finishes')
            # Move the observer camera again while the old actor's effect exists.
            third.mouse.move(cursor['x'], cursor['y'])
            third.mouse.down(button='right')
            third.mouse.move(cursor['x'] + 45, cursor['y'] - 18, steps=3)
            third.mouse.up(button='right')
            main.wait_for_timeout(350)
            main.screenshot(path=str(out / '01-cannon-actual-attacker.png'))
            wait_clear()
            check(game.getstate(host)['current_player_id'] == defender['player_id'],
                  'The missed cannon hands the turn over only after its complete animation')
            cannon_clients = collect(cannon['id'])
            report['scenarios']['cannon'] = {'event': cannon, 'clients': cannon_clients}
            for idx, client in enumerate(cannon_clients):
                traces = client['traces']
                check(bool(traces), f'Client {idx + 1} renders the real cannon event')
                effects = [next(e for e in trace['effects'] if e['id'] == str(cannon['id'])) for trace in traces]
                origins = [effect['launchOrigin'] for effect in effects]
                check(all(origin['boardId'] == host['player_id'] for origin in origins),
                      f'Client {idx + 1} binds every cannon sample to event.actor_id')
                expected_kind = 'own-living-ship' if idx == 0 else 'public-board'
                check(all(origin['kind'] == expected_kind for origin in origins),
                      f'Client {idx + 1} uses the correct own or public source kind')
                check(all(origin['world'] == origins[0]['world'] for origin in origins),
                      f'Client {idx + 1} keeps the cannon origin in the same world location')
                for trace, origin in zip(traces, origins):
                    board = next(b for b in trace['boards'] if b['id'] == host['player_id'])
                    world = board['world']
                    assert world['x'] <= origin['world']['x'] <= world['x'] + world['size']
                    assert world['y'] <= origin['world']['y'] <= world['y'] + world['size']
                    expected_x = trace['viewport']['x'] + trace['camera']['x'] + origin['world']['x'] * trace['camera']['scale']
                    expected_y = trace['viewport']['y'] + trace['camera']['y'] + origin['world']['y'] * trace['camera']['scale']
                    assert near(origin['screen']['x'], expected_x) and near(origin['screen']['y'], expected_y)
                check(True, f'Client {idx + 1} projects the muzzle from inside the actual shooter board through its own camera')
                check(any(trace['currentTurn'] == host['player_id'] and trace['action']
                          and trace['action']['actorId'] == host['player_id']
                          and game.NAMES[0] in trace['label'] for trace in traces),
                      f'Client {idx + 1} keeps the actual attacker visible throughout the held turn')
                if idx == 0:
                    check(effects[0]['cannonOrigin']['shipCells'] in living,
                          'The owner selects a genuinely living ship rather than its already sunk hull')
                else:
                    check(all(effect['cannonOrigin']['shipCells'] is None for effect in effects),
                          f'Client {idx + 1} learns no private firing-ship cells')
            check(len({(trace['camera']['x'], trace['camera']['y']) for trace in cannon_clients[2]['traces']}) > 1,
                  'The remote origin stays attached during a real camera drag while the cannon effect is active')
            check(main.evaluate('abyss.scene.camera') == camera_before[0]
                  and target.evaluate('abyss.scene.camera') == camera_before[1],
                  'Receiving the shot and changing turn do not move the uninvolved cameras')

            # The defender's third row has a two-deck hull at D3/E3 and another
            # hull at H3/I3/J3. The first torpedo must stop at D3 (index 23).
            game.rotate_to(sessions, host)
            wait_all(game.getstate(host)['revision'])
            row_before = game.player(game.getstate(defender), defender['player_id'])['board']['cells'][20:30]
            main.locator('[data-weapon="torpedo"]').click()
            check(main.evaluate('abyss.weapon') == 'torpedo', 'The real weapon button selects the first earned torpedo')
            fire(main, defender, 29)
            after = game.getstate(host)
            wait_all(after['revision'])
            torpedo = event_for('torpedo')
            check(torpedo['trajectory'] == {'cells': [20, 21, 22, 23], 'stop_cell': 23, 'stop_reason': 'hull'},
                  'The authoritative torpedo path stops at the first hull even when the last column was clicked')
            check(torpedo['cells'] == [20, 21, 22, 23] and torpedo['hits'] == [23],
                  'Only the three preceding water cells and the first hull cell receive results')
            row_after = game.player(game.getstate(defender), defender['player_id'])['board']['cells'][20:30]
            check(row_after[4:] == row_before[4:],
                  'The rest of the struck hull and the second ship remain untouched behind the collision')
            check(after['current_player_id'] == host['player_id']
                  and after['pending_action']['actor_id'] == host['player_id']
                  and game.player(after, host['player_id'])['combat_points'] == 13
                  and game.player(after, host['player_id'])['inventory']['torpedo'] == 1,
                  'A successful torpedo spends 12 points, earns one hit point and uses one charge while its turn stays held')
            for session in sessions:
                view = game.getstate(session)
                actual = next(e for e in view['events'] if e['id'] == torpedo['id'])
                check(actual['trajectory'] == torpedo['trajectory'] and actual['cells'] == torpedo['cells'],
                      'Every authenticated perspective receives the same public torpedo route: ' + session['player_id'])
            main.wait_for_timeout(850)
            main.screenshot(path=str(out / '02-torpedo-first-collision.png'))
            wait_clear()
            check(game.getstate(host)['current_player_id'] == defender['player_id'],
                  'The special torpedo releases the next player only after its stopped attack finishes')
            short_clients = collect(torpedo['id'])
            report['scenarios']['first_collision'] = {'event': torpedo, 'clients': short_clients,
                                                     'row_before': row_before, 'row_after': row_after}
            for idx, client in enumerate(short_clients):
                effects = [next(e for e in trace['effects'] if e['id'] == str(torpedo['id']))
                           for trace in client['traces']]
                check(bool(effects) and all([p['cell'] for p in effect['impactSchedule']] == torpedo['cells']
                                           for effect in effects),
                      f'Client {idx + 1} schedules no visual impacts after the physical collision')
                physical = effects[0]['torpedo']
                route = physical['trajectory']
                check(route['cells'] == [20, 21, 22, 23] and route['stopCell'] == 23
                      and route['stopReason'] == 'hull' and physical['duration'] < 2100,
                      f'Client {idx + 1} truncates the actual motion and duration to the server collision')
                check(all(effect['torpedo']['direction'] == 1 for effect in effects),
                      f'Client {idx + 1} uses the same authoritative A-to-J direction')
                impacts = [cue for cue in client['audio'] if cue['kind'] == 'impact']
                heard = [cue['cellIndex'] for cue in impacts]
                skipped = max(effect['skippedImpacts'] for effect in effects)
                check(len(heard) == len(set(heard)) and set(heard).issubset(torpedo['cells'])
                      and len(heard) + skipped == len(torpedo['cells'])
                      and all((cue['name'] == 'hit') == (cue['cellIndex'] in torpedo['hits']) for cue in impacts)
                      and (idx != 0 or heard == torpedo['cells'])
                      and max(effect['impactCallbacks'] for effect in effects) == len(heard),
                      f'Client {idx + 1} sounds every observed contact once and does not replay contacts that arrived late')
                launches = [cue for cue in client['audio'] if cue['name'] == 'torpedo']
                remaining = physical['duration'] - effects[0]['initialElapsed']
                check((len(launches) == 1 and remaining > 0
                       and near(launches[0]['duration'] * 1000, max(50, remaining), 2))
                      or (not launches and remaining <= 1),
                      f'Client {idx + 1} ends the real underwater loop at the shortened collision time')
                check(all(effect['torpedo']['position']['x'] <= effect['torpedo']['end']['x'] + .01
                          for effect in effects),
                      f'Client {idx + 1} never moves the torpedo past the impact endpoint')
                check(any(not effect['torpedo']['visible'] and not effect['pendingCells'] for effect in effects),
                      f'Client {idx + 1} removes the torpedo body once the collision has resolved')
            # Neither other client receives the unhit second ship's geometry.
            for page in [main, third]:
                private = page.evaluate('(id)=>abyss.state.players.find(p=>p.id===id).board', defender['player_id'])
                check(not private['ships'] and private['cells'][23] == 'hit'
                      and all(private['cells'][i] == 'unknown' for i in [24, 27, 28, 29]),
                      'A foreign full-app state keeps every unsunk defender hull private after the stopped torpedo')

            # The remaining charge is legal on an empty row and must genuinely
            # cross the field, not treat the first water cell as a collision.
            game.rotate_to(sessions, host)
            wait_all(game.getstate(host)['revision'])
            main.locator('[data-weapon="torpedo"]').click()
            fire(main, defender, 79)
            after = game.getstate(host)
            wait_all(after['revision'])
            empty = event_for('torpedo')
            check(empty['trajectory'] == {'cells': list(range(70, 80)), 'stop_cell': 79, 'stop_reason': 'edge'}
                  and empty['hits'] == [], 'An empty row traverses all ten cells and exits at the edge')
            wait_clear()
            empty_clients = collect(empty['id'])
            report['scenarios']['empty_row'] = {'event': empty, 'clients': empty_clients}
            for idx, client in enumerate(empty_clients):
                effects = [next(e for e in trace['effects'] if e['id'] == str(empty['id']))
                           for trace in client['traces']]
                physical = effects[0]['torpedo']
                impacts = [cue for cue in client['audio'] if cue['kind'] == 'impact']
                launches = [cue for cue in client['audio'] if cue['name'] == 'torpedo']
                heard = [cue['cellIndex'] for cue in impacts]
                skipped = max(effect['skippedImpacts'] for effect in effects)
                check(len(heard) == len(set(heard)) and set(heard).issubset(range(70, 80))
                      and len(heard) + skipped == 10 and all(cue['name'] == 'miss' for cue in impacts)
                      and (idx != 0 or heard == list(range(70, 80)))
                      and max(effect['impactCallbacks'] for effect in effects) == len(heard),
                      f'Client {idx + 1} plays each observed empty-row contact once without replaying expired contacts')
                check(len(launches) == 1
                      and near(launches[0]['duration'] * 1000, max(50, physical['duration'] - effects[0]['initialElapsed']), 2)
                      and physical['duration'] >= max(p['at'] for p in effects[0]['impactSchedule']) - 1,
                      f'Client {idx + 1} keeps the full route and the remaining synchronized underwater sound')
                short = short_clients[idx]['traces'][0]
                earlier = next(e for e in short['effects'] if e['id'] == str(torpedo['id']))['torpedo']
                check(near(physical['speed'], earlier['speed'], .2)
                      and physical['duration'] > earlier['duration'],
                      f'Client {idx + 1} uses constant torpedo speed for short and full paths')
            check(game.player(after, host['player_id'])['inventory']['torpedo'] == 0
                  and game.player(after, host['player_id'])['combat_points'] == 1,
                  'The two-use limit and actual accumulated point balance remain enforced')

            # Reduced effects suppress motion without speeding up the shared
            # authoritative action or its actual underwater sound.
            reduced_sessions = game.setup_match(3, name='Короткий контакт торпеды')
            reduced_host, reduced_target, reduced_peer = reduced_sessions
            game.endpoint(reduced_host, 'start')
            for ship in game.fleet(2)[:2]:
                for cell in ship:
                    game.direct_action(reduced_host, 'cannon', reduced_peer, cell)
            game.direct_action(reduced_host, 'cannon', reduced_peer, game.fleet(2)[2][0])
            game.wait_action_ready(reduced_host)
            check(game.player(game.getstate(reduced_host), reduced_host['player_id'])['combat_points'] == 12,
                  'The reduced-motion scenario also earns its charge through normal combat')
            reduced_saved = {**reduced_host, 'base': BASE, 'network_mode': 'local'}
            reduced_page = context.new_page()
            pages.append(reduced_page)
            reduced_page.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                                        'sessionStorage.setItem("abyss_session",' +
                                        json.dumps(json.dumps(reduced_saved)) + ');' +
                                        'localStorage.setItem("abyss_network_mode","local");' +
                                        'localStorage.setItem("abyss_reduced","true");}')
            reduced_page.on('pageerror', lambda error: errors.append(str(error)))
            reduced_page.goto(BASE, wait_until='domcontentloaded')
            reduced_page.wait_for_function('window.abyss?.state?.phase==="battle"&&abyss.scene?.reducedMotion')
            reduced_page.keyboard.press('Shift')
            game.wait_audio_loaded(reduced_page)
            reduced_page.evaluate(TRACE_JS)
            reduced_page.locator('[data-weapon="torpedo"]').click()
            fire(reduced_page, reduced_target, 49)
            reduced_page.wait_for_function('abyss.scene.effects.some(f=>f.weapon==="torpedo")')
            reduced_state = game.getstate(reduced_host)
            reduced_event = next(e for e in reversed(reduced_state['events'])
                                 if e['kind'] == 'attack' and e['weapon'] == 'torpedo')
            reduced_page.wait_for_function('abyss.scene.pendingDuration<=0', timeout=15000)
            game.wait_action_ready(reduced_host)
            reduced_traces = reduced_page.evaluate('(id)=>__v051Trace.filter(t=>t.effects.some(e=>e.id===String(id)))', reduced_event['id'])
            reduced_effect = next(e for e in reduced_traces[0]['effects'] if e['id'] == str(reduced_event['id']))
            reduced_audio = reduced_page.evaluate('(id)=>abyss.audio.recentEffects.filter(e=>e.eventId===String(id))', reduced_event['id'])
            reduced_loop = [cue for cue in reduced_audio if cue['name'] == 'torpedo']
            check(reduced_event['trajectory'] == {'cells': [40], 'stop_cell': 40, 'stop_reason': 'hull'}
                  and near(reduced_effect['torpedo']['duration'], reduced_event['animation']['travel_ms'], 1)
                  and not reduced_effect['torpedo']['visible'],
                  'Reduced motion hides the travelling model while preserving the authoritative first-column contact time')
            check(len(reduced_loop) == 1
                  and near(reduced_loop[0]['duration'] * 1000,
                           max(50, reduced_effect['torpedo']['duration'] - reduced_effect['initialElapsed']), 2),
                  'The actual reduced-motion underwater sound follows the same authoritative torpedo duration')
            check(len([cue for cue in reduced_audio if cue['kind'] == 'impact']) == 1,
                  'The short reduced-motion strike plays only its single actual contact')
            report['scenarios']['reduced_first_column'] = {'event': reduced_event,
                                                           'effect': reduced_effect, 'audio': reduced_audio}

            # Route only health metadata for compatibility guards. All clients
            # still load the actual game and all valid API calls use the host.
            rejected_health = {**server.health, 'version': '0.5.0'}
            saved = {**host, 'base': BASE, 'network_mode': 'local'}
            guard = context.new_page()
            pages.append(guard)
            guard.route(BASE + '/api/health', lambda route: route.fulfill(json=rejected_health))
            guard.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                                  'sessionStorage.setItem("abyss_session",' +
                                  json.dumps(json.dumps(saved)) + ');' +
                                  'localStorage.setItem("abyss_network_mode","local");}')
            guard.on('pageerror', lambda error: errors.append(str(error)))
            guard.goto(BASE, wait_until='domcontentloaded')
            guard.wait_for_function('document.querySelector("#toast-region")?.textContent.includes("0.5.1")')
            check(guard.evaluate('abyss.session===null&&sessionStorage.getItem("abyss_session")===null'),
                  'Restoring a saved session rejects the old 0.5.0 torpedo protocol before joining')
            guard.locator('#connect-nickname').fill('ПРОВЕРКА ВЕРСИИ')
            guard.locator('#server-address').fill(BASE.removeprefix('http://'))
            with guard.expect_response(lambda response: response.url == BASE + '/api/health'):
                guard.locator('#connect-server').click()
            guard.wait_for_function('document.querySelector("#toast-region")?.textContent.includes("Версия сервера 0.5.0 несовместима")')
            check(guard.evaluate('abyss.session===null') and guard.locator('#connect-server').is_visible()
                  and 'Версия сервера 0.5.0 несовместима' in guard.locator('#toast-region').inner_text(),
                  'A fresh manual connection also rejects a 0.5.0 server with a visible update message')
            future = context.new_page()
            pages.append(future)
            future.route(BASE + '/api/health', lambda route: route.fulfill(json={**server.health, 'version': '0.5.2'}))
            future.add_init_script('if(location.origin===' + json.dumps(BASE) + '){' +
                                   'sessionStorage.setItem("abyss_session",' +
                                   json.dumps(json.dumps(saved)) + ');' +
                                   'localStorage.setItem("abyss_network_mode","local");}')
            future.on('pageerror', lambda error: errors.append(str(error)))
            future.goto(BASE, wait_until='domcontentloaded')
            future.wait_for_function('window.abyss?.state?.phase==="battle"')
            check(future.evaluate('(id)=>abyss.session.player_id===id', host['player_id']),
                  'A compatible future 0.5.2 patch can restore the same real server session')
            check(not errors and all(not page.evaluate('abyss.audio.errors') for page in pages),
                  'All tested perspectives finish without JavaScript or audio loading errors')
            # Keep one page alive for Chromium single-process mode, retire the
            # completed scenarios, then run fresh authenticated mine clients.
            for previous_page in pages:
                if previous_page is not guard:
                    previous_page.close()
            run_mine_checks(context, report, out, check, errors, pages)
            for previous_page in pages:
                if previous_page is not guard and not previous_page.is_closed():
                    previous_page.close()
            run_action_gate_checks(context, report, out, check, errors, pages)
            for previous_page in pages:
                if previous_page is not guard and not previous_page.is_closed():
                    previous_page.close()
            run_finished_room_checks(context, report, out, check, errors, pages)
            report['source_hashes_at_end'] = {
                name: hashlib.sha256((ROOT / 'web' / name).read_bytes()).hexdigest()
                for name in ['app.js', 'scene.js', 'audio.js']}
            report['sources_stable'] = report['source_hashes_at_end'] == report['source_hashes']
            if not args.preview:
                check(report['sources_stable'],
                      'The verified embedded production sources remain unchanged throughout the release run')
            report['count'] = len(assertions)
            report['passed'] = True
        except Exception as error:
            report['failure'] = str(error)
            for idx, page in enumerate(pages):
                if not page.is_closed():
                    try:
                        page.screenshot(path=str(out / f'failure-client-{idx + 1}.png'))
                    except Exception:
                        pass
            raise
        finally:
            (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
            for context in reversed(contexts):
                context.close()
            browser.close()


if __name__ == '__main__':
    main()
