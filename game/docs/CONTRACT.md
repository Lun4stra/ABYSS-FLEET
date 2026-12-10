# Shared implementation contract - ABYSS FLEET v0.6.1

The authoritative rules engine is Rust. The native Windows/Android client is Tauri with a shared Canvas scene and UI. HTTP state contains only the caller's permitted projection. All gameplay mutations use a room bearer token; profile credentials are separate and never occur in public game views.

## Match rules

Grid 10x10, cell index y*10+x. Fleet lengths [4,3,3,2,2,2,1,1,1,1]; ships may not touch, including diagonals. Lobby fleets may be partial or empty, but readiness/start require the exact valid complete fleet. Defenses cannot be placed for free in deployment. Removing a bot is host-only, lobby-only; the UI adds/removes one at a time.

`mode` is `classic` or `advanced`; independent `format` is `free_for_all` or `teams`. FFA permits a single-cell cannon hit to retain the turn even after eliminating one target. Misses and every special pass. Teams have two sides; each living present member of the active side submits exactly one action. No individual hit combo in teams. All submitted orders resolve in stable roster order once every required member commits. Timeout fills missing plans with pass; leaving removes that member and immediately resolves an otherwise ready batch. One opposing team must remain for victory. All members of the winning team place first, including earlier casualties.

Advanced rewards are +1 per fresh deck, +2 per ship, +3 per fleet, cumulatively. Start at zero. Team points form one shared bank; stock remains individual. Two uses of each special, one nuclear use. Costs: radar5, improved6, fighter18, bomber14, torpedo12, nuke30, mine4, aa4, decoy4, jammer6. Multishot N=2..20 costs 5+3*(N-2) (two shots cost5; each added shot adds3), with two volleys per match. A partially invalidated valid volley may resolve one remaining target for2 points, but a one-target request is invalid; zero remaining targets cost0 and consume no stock. Public economy reports minimum2 and increment3. Classic permits cannon/pass only and has no spendable rewards.

Improved is a five-cell plus; bomber/radar3x3; nuke5x5 and round>=4. Areas clip at edges except fighter: exact6x2 with left=clamp(x-2,0,4), top=min(y,8). Fighter is a machinegun sweep, not a bomb. Every offensive anchor including radar must be unresolved. Within area attacks, old fired/cleared cells are excluded from damage, rewards, effects and sound. Multishot selected targets must be unique and fresh and may span opponents. Plans are checked when committed; overlapping outcomes at batch resolution are filtered. Entirely invalidated plans have no spend or stock use and emit plan_cancelled. Invalidated multishot bullets are repriced to the count actually executed.

A mine reacts at the same coordinate on the attacker's board with a3x3 blast, without transfer projectile or recursion. AA has Chebyshev radius2 and one interception against bomber/fighter only. Decoy occupies empty own water, appears as a contact to hostile radar, and resolves as a miss if attacked. Automatic sunk perimeters silently neutralize mines/AA/decoys on newly cleared water, with no counterattack/reward.

Jammer protects the entire board of its owner, including in team format. It is not a team-wide shield. The next hostile radar scan of any area on that board consumes the jammer and returns neither contacts nor scanned-water marks. Installation is private to owner/allies. Trigger kind=jammed, weapon=radar, target_id=protected board, x=y=0, empty cells/hits. Full-board interference includes a clipped glitching scanner image; the installed model fades after trigger. No glitch encodes real ships.

## Privacy and views

Before Finished, own/allied boards expose full hulls, defenses and shared radar intel. Opponents receive public shots, cleared water and fully sunk hulls only; a partial hit never reveals orientation. Natural eliminated allies retain team vision; late spectators have no team/private visibility. Finished reveals every hull for a ten-visible-second review, but does not publish unused opposing defenses/inventory/private radar. In FFA private information is owner-only.

Core GameView includes:
- id,name,mode,format,phase,revision,round,turn_index,current_player_id,current_team_id,winner_id,winner_team_id,reveal_all;
- you,host_id,role,players,spectators,spectator_count,events,economy;
- teams:[{id,name,combat_points:number|null,reserved_points:number|null,ready_count,required_count}];
- planning:{active,epoch,submitted:[ids],required:[ids],plans:[{player_id,action,cost}]}; plans and team balances are private to the allied viewer.

PlayerView adds team_id,allied,fleet_complete,planned,jammer_active:boolean|null. Its combat_points is the amount available to this member after other players' reservations, including their own reserve to allow replacing their order. The HUD uses teams[].combat_points for the common bank and separately shows total reserved/free. Hidden inventories/balances are null. Board cells: unknown,water,cleared_water,hit,sunk,ship,mine,aa,decoy,contact,scanned_water. Jammer has no board coordinate.

The runtime adds server_time_ms,turn_deadline_ms,pending_action,finished_at_ms,reveal_duration_ms:10000,rating and player connection metadata/cursor_color. Pending includes action_id,actor_id,actor_ids,team_id,started_at_ms,ends_at_ms. Events receive deterministic animation metadata.

## HTTP

Every room endpoint except create/join requires `Authorization: Bearer room_token`.

| Method/path | Body or result |
| --- | --- |
| GET /api/health | ok,version,engine,server_id,rating_available,rating_persistent |
| GET /api/rooms | unfinished rooms including mode and format |
| POST /api/rooms | {name,nickname,mode,format?,bots?,cursor_color?,profile_id?,profile_token?} -> session |
| POST /api/rooms/{id}/join | {nickname,spectator?,cursor_color?,profile_id?,profile_token?} -> session |
| GET /api/rooms/{id}/state | projected GameView |
| POST /api/rooms/{id}/action | Action, FFA only |
| POST /api/rooms/{id}/plan | Action plus required planning_epoch, teams only |
| POST /api/rooms/{id}/plan/cancel | {planning_epoch} |
| POST /api/rooms/{id}/team | {player_id,team_id:1|2}, lobby; own identity or host |
| POST /api/rooms/{id}/bots | {} adds one; legacy count remains accepted |
| POST /api/rooms/{id}/bots/remove | {player_id?}; absent means last bot |
| POST /api/rooms/{id}/ready | {ready} |
| POST /api/rooms/{id}/fleet | {ships,mines:[],aa:[]}; partial allowed |
| POST /api/rooms/{id}/shuffle | new complete fleet |
| POST /api/rooms/{id}/start | host starts ready lobby |
| POST /api/rooms/{id}/leave | {ok:true}, battle exit forfeits |
| POST /api/rooms/{id}/appearance | {cursor_color:'#RRGGBB'} -> {ok,cursor_color,server_time_ms} |
| POST /api/rooms/{id}/presence | {planning_epoch,cursor:{board_id,x,y}|null,weapon?,target_id?,x?,y?,targets?} -> {ok,server_time_ms} |
| GET /api/rooms/{id}/presence | {team_intents,server_time_ms,planning_epoch} |
| POST /api/rooms/{id}/latency | {rtt_ms} -> own connection telemetry |

Action={weapon,target_id?,x?,y?,expected_revision?,targets:[{target_id,x,y}]?}. Weapon is cannon/improved/multishot/radar/bomber/fighter/torpedo/nuke/mine/aa/decoy/jammer/pass. Team planning uses epoch, not the ordinary revision guard, so simultaneous allied submissions do not invalidate each other. Replace/cancel only within the same epoch. All gameplay endpoints return structured JSON errors. During an attack barrier, action/plan/cancel return409 with code animation_in_progress.

`POST /api/profiles {nickname}` creates a profile. `GET/POST /api/profiles/me` authenticates with profile_token; POST only renames. `GET /api/leaderboard` returns up to100 played profiles. Create/join profile_id/profile_token must occur together and match. Clients cannot submit their Elo, result or winner. Nicknames are unique within a room, compared case-insensitively.

## Team cursor telemetry and profile

The server derives player_id/nickname/color from authenticated membership. Presence cannot impersonate another player or change gameplay revision, events, reserves or turn deadline. Cursor coordinates are fractional0..10 on an existing board. Aim coordinates are integer0..9; at most20 multishot targets. Both sides and natural eliminated allies may publish cursor positions; only living current-side members may publish attack previews. Opponents and late spectators receive no team_intents. Committed plans stay visible until launch/cancel even after cursor data expires; cursor data expires after3s.

Both POST/GET presence have separate authenticated token buckets, capacity20/refill12/s, independent of ordinary gameplay/read budgets. Client send/read at most8Hz, with one request per direction in flight. Full state polls remain400ms. Old session/epoch responses cannot replace newer intents. Each entry contains player_id,nickname,cursor_color,cursor,target_id,weapon,x,y,targets,committed,updated_at_ms. The renderer interpolates over110ms and fades between boards rather than dragging across the whole screen; nickname labels at the same cell stack vertically. Short packets update only scene telemetry, without relayout/camera/FX reset.

Profile appearance persists locally. cursor_color is always sent to allies after Apply; use_cursor_color is a local checkbox, false by default, controlling only the owner's arrow. Both are edited as drafts and applied together. Closing a dirty profile through X/backdrop/Escape/navigation presents two choices: apply and close, or discard and close. Imported profile appearance is a draft until Apply. Custom cursor is an arrow with button reaction, never OS crosshair/progress/wait. The modal shell persists; settings and tab changes update in place. Only initial opening has a short gentle appearance, not an exit/reopen fade on every click.

## Authoritative presentation clock

Core outcomes resolve immediately, then the server holds a monotonic animation barrier. All events of a batch share started_at_ms; end is the maximum effect deadline. During the barrier projections retain original actor/team/round, planning.active=false and turn_deadline_ms=0. Next-side planning, bots, timeout and cannon combos cannot bypass it. A plan commit/cancel/presence update does not restart the planning deadline. Next turn's full budget begins at the actual release deadline.

Animation={action_id,started_at_ms,ends_at_ms,impact_offsets_ms:[{cell,at_ms}], optional cues below}. Coordinate metadata is filtered exactly like event.cells. No hidden deployment coordinate leaks through timing. Multishot events each carry one real shot and a per-actor launch offset. Multiple team actors start at the same clock.

| Effect | Milliseconds from batch start |
| --- | --- |
| Cannon / improved | launch0, contacts650, end850 |
| Multishot bullet i, zero based per actor | launch180*i, contacts650+180*i, end850+180*i |
| Bomber | flight2200, release650, drop500, contacts1150 |
| Fighter | flight2200; release710; burst_end828; dive_start430; dive_end1010; column c,row r contacts850+22*c+8*r; tracer release140ms before contact |
| Nuke | flight3200, release650, drop1500, water2150, detonation2370 plus130*radius per affected cell |
| Radar / jammed | end1000; jammer trigger renders interference, no contacts |
| Deployment | contacts250/end600; jammer has no cell contact |
| Torpedo | column x contact round((86+32*x)/220*1000); edge exit2091, obstacle end contact+150 |
| Mine | actual triggering contact t; emerge t+30, source detonate t+350, direct counterblast t+410+45*radius; last contact+220 |
| Sunk perimeter | first clear causing last contact+60, next cells every16; end last clear+220 |
| Interception |850, end1150 |

Torpedo trajectory={cells,stop_cell,stop_reason:hull/mine/aa/edge} includes traversed old marks, never geometry beyond the first obstacle. Old hulls still stop travel, but cause no repeated explosion or impact sound. Public attack.cells/hits are fresh outcomes only. Own ordinary shots originate at a random living own ship; other viewers see a neutral point on that shooter's board. Own planes go left-to-right, every foreign plane right-to-left. A mine counterblast has no inter-board projectile.

Late packets render at their current elapsed time and skip passed contacts/sounds; frame hitches shorter than resume detection still play legitimate pending cell cues. Hidden-tab/resume handling does not replay old audio. Reduced motion retains the same clock. Final lethal batches keep winner/team/place/victory events and opposing intact geometry private until unlock. Only then do rating settlement and the10-visible-second full-fleet review begin.

## Rating, lifecycle and storage

New Elo1000/level4, levels1..10, K32. FFA uses normalized pairwise place comparisons. Team Elo uses the two pre-match team means; equal-size sides get opposite rounded deltas per member, all winning members gain a win. Bots, duplicates, missing profiles and unequal team sizes are unranked. Profiles in active or unsettled rated matches cannot start another conflicting rated match. Atomic database replacement and persisted completed-match records prevent duplicate settlement; failed writes retry and protect the room from cleanup.

Finished rooms disappear from discovery immediately and reject new joins. Existing sessions retain review/results. All sessions gone or120s without an active viewer removes the room, except unsettled rating and initial review grace. Active rooms are in-memory; RATING_FILE preserves profiles/results, not unfinished battles. Windows/Android local host and VPS use the same Rust engine. Native config hides official IP in the menu but deployment docs retain it. Existing LAN/Radmin adapter discovery and port8787 remain unchanged. Android is landscape.

## Readability and fast action release

The battle HUD has no textual last-action/event ticker. The current actor/team remains identified by the top HUD; public event data still drives the required attack animations.

The UI uses larger text throughout menus, profiles, settings, tables, queue and weapon panels. Canvas names/coordinates/pings/counters have screen-space minimum sizes in the overview; manual zoom does not make normal-size labels microscopic. Long content wraps or scrolls rather than forcing smaller type. Landscape touch layouts use larger readable controls while retaining the battlefield.

Only the main projectile/contact/aircraft and causal mine/perimeter sequence blocks the turn. Lingering cosmetic smoke, fire and afterglow do not extend the barrier. A single state refresh scheduled near pending.ends_at_ms removes up to400ms of avoidable polling delay without predicting or bypassing the server result. Default bot thinking delay is500ms; existing operator configuration can override it. The basic cannon barrier is850ms, bomber/fighter2200ms and nuke3200ms; triggered mines/perimeters may extend the maximum until their real contacts finish. Bomb drop times remain500ms/1500ms.

Client0.6.1 requires server>=0.6.1 within0.6.x to avoid displaying the new salvo price against older rules. Default cursor color is #61e5c4; saved valid profile colors remain unchanged.
