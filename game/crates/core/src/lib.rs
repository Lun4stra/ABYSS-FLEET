//! Authoritative, transport-independent game rules.
//!
//! `Game` deliberately does not implement `Serialize`. Send only `Game::view`.
//! Unsunk opponent geometry and private radar results never cross that boundary.
//! Completely sunk ships are public, so clients can draw their destroyed hulls.

use rand::{rngs::StdRng, seq::SliceRandom, SeedableRng};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const GRID_SIZE: usize = 10;
pub const FLEET: [usize; 10] = [4, 3, 3, 2, 2, 2, 1, 1, 1, 1];
const EVENT_LIMIT: usize = 180;
pub const HIT_REWARD: u32 = 1;
pub const SUNK_REWARD: u32 = 2;
pub const ELIMINATION_REWARD: u32 = 3;
pub const MULTISHOT_MIN_TARGETS: usize = 2;
pub const MULTISHOT_MAX_TARGETS: usize = 20;
pub const MULTISHOT_BASE_COST: u32 = 5;
pub const MULTISHOT_INCREMENT: u32 = 3;

/// A volley costs five points for two shells, then three per additional shell.
/// Requests need at least two targets. Resolution may leave fewer targets when
/// earlier allied hits or a sunk perimeter make some shells unnecessary.
fn multishot_cost(count: usize) -> u32 {
    match count.min(MULTISHOT_MAX_TARGETS) {
        0 => 0,
        1 => MULTISHOT_BASE_COST.saturating_sub(MULTISHOT_INCREMENT),
        count => MULTISHOT_BASE_COST
            + (count - MULTISHOT_MIN_TARGETS) as u32 * MULTISHOT_INCREMENT,
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BattleFormat {
    #[default]
    FreeForAll,
    Teams,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Classic,
    Advanced,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Lobby,
    Battle,
    Finished,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Weapon {
    Cannon,
    Improved,
    Multishot,
    Radar,
    Bomber,
    Fighter,
    Torpedo,
    Nuke,
    Mine,
    Aa,
    Decoy,
    Jammer,
    Pass,
}

impl Weapon {
    /// A valid special action spends this many combat points in addition to its charge.
    pub const fn cost(self) -> u32 {
        match self {
            Self::Cannon | Self::Pass => 0,
            Self::Improved | Self::Jammer => 6,
            Self::Multishot => MULTISHOT_BASE_COST,
            Self::Radar => 5,
            Self::Bomber => 14,
            Self::Fighter => 18,
            Self::Torpedo => 12,
            Self::Nuke => 30,
            Self::Mine | Self::Aa | Self::Decoy => 4,
        }
    }
    fn name(self) -> &'static str {
        match self {
            Self::Cannon => "Орудие",
            Self::Improved => "Улучшенное орудие",
            Self::Multishot => "Многозарядное орудие",
            Self::Radar => "Радар",
            Self::Bomber => "Бомбардировщик",
            Self::Fighter => "Штурмовик",
            Self::Torpedo => "Торпеда",
            Self::Nuke => "Ядерный удар",
            Self::Mine => "Мина",
            Self::Aa => "ПВО",
            Self::Decoy => "Ложный контакт",
            Self::Jammer => "Постановщик помех",
            Self::Pass => "Пропуск",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShotTarget {
    pub target_id: String,
    pub x: usize,
    pub y: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Action {
    pub weapon: Weapon,
    #[serde(default)]
    pub target_id: String,
    #[serde(default)]
    pub x: usize,
    #[serde(default)]
    pub y: usize,
    #[serde(default)]
    pub expected_revision: Option<u64>,
    #[serde(default)]
    pub targets: Vec<ShotTarget>,
}

impl Action {
    pub fn cost(&self) -> u32 {
        if self.weapon == Weapon::Multishot {
            multishot_cost(self.targets.len())
        } else {
            self.weapon.cost()
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Inventory {
    pub improved: u32,
    pub multishot: u32,
    pub radar: u32,
    pub bomber: u32,
    pub fighter: u32,
    pub torpedo: u32,
    pub nuke: u32,
    pub mine: u32,
    pub aa: u32,
    pub decoy: u32,
    pub jammer: u32,
}
impl Inventory {
    fn new(mode: Mode) -> Self {
        if mode == Mode::Classic {
            return Self {
                improved: 0,
                multishot: 0,
                radar: 0,
                bomber: 0,
                fighter: 0,
                torpedo: 0,
                nuke: 0,
                mine: 0,
                aa: 0,
                decoy: 0,
                jammer: 0,
            };
        }
        Self {
            improved: 2,
            multishot: 2,
            radar: 2,
            bomber: 2,
            fighter: 2,
            torpedo: 2,
            nuke: 1,
            mine: 2,
            aa: 2,
            decoy: 2,
            jammer: 2,
        }
    }
    fn stock(&self, weapon: Weapon) -> u32 {
        match weapon {
            Weapon::Improved => self.improved,
            Weapon::Multishot => self.multishot,
            Weapon::Radar => self.radar,
            Weapon::Bomber => self.bomber,
            Weapon::Fighter => self.fighter,
            Weapon::Torpedo => self.torpedo,
            Weapon::Nuke => self.nuke,
            Weapon::Mine => self.mine,
            Weapon::Aa => self.aa,
            Weapon::Decoy => self.decoy,
            Weapon::Jammer => self.jammer,
            Weapon::Cannon | Weapon::Pass => u32::MAX,
        }
    }
    fn consume(&mut self, weapon: Weapon) {
        match weapon {
            Weapon::Improved => self.improved -= 1,
            Weapon::Multishot => self.multishot -= 1,
            Weapon::Radar => self.radar -= 1,
            Weapon::Bomber => self.bomber -= 1,
            Weapon::Fighter => self.fighter -= 1,
            Weapon::Torpedo => self.torpedo -= 1,
            Weapon::Nuke => self.nuke -= 1,
            Weapon::Mine => self.mine -= 1,
            Weapon::Aa => self.aa -= 1,
            Weapon::Decoy => self.decoy -= 1,
            Weapon::Jammer => self.jammer -= 1,
            Weapon::Cannon | Weapon::Pass => {}
        }
    }
}

/// Shared public configuration keeps clients, bots and the authoritative engine in agreement.
#[derive(Debug, Clone, Serialize)]
pub struct Economy {
    pub starting_points: u32,
    pub hit_reward: u32,
    pub sunk_reward: u32,
    pub elimination_reward: u32,
    pub costs: Inventory,
    pub multishot_increment: u32,
    pub multishot_min_targets: usize,
    pub multishot_max_targets: usize,
}
impl Default for Economy {
    fn default() -> Self {
        Self {
            starting_points: 0,
            hit_reward: HIT_REWARD,
            sunk_reward: SUNK_REWARD,
            elimination_reward: ELIMINATION_REWARD,
            costs: Inventory {
                improved: Weapon::Improved.cost(),
                multishot: Weapon::Multishot.cost(),
                radar: Weapon::Radar.cost(),
                bomber: Weapon::Bomber.cost(),
                fighter: Weapon::Fighter.cost(),
                torpedo: Weapon::Torpedo.cost(),
                nuke: Weapon::Nuke.cost(),
                mine: Weapon::Mine.cost(),
                aa: Weapon::Aa.cost(),
                decoy: Weapon::Decoy.cost(),
                jammer: Weapon::Jammer.cost(),
            },
            multishot_increment: MULTISHOT_INCREMENT,
            multishot_min_targets: MULTISHOT_MIN_TARGETS,
            multishot_max_targets: MULTISHOT_MAX_TARGETS,
        }
    }
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Stats {
    /// Number of previously unstruck cells fired at, including mine counterstrikes.
    pub shots: u32,
    /// Newly damaged ship decks. Accuracy = hits / shots * 100.
    pub hits: u32,
    pub damage: u32,
    /// Ships whose final deck this player destroyed.
    pub sunk: u32,
    /// Fleets whose final deck this player destroyed.
    pub kills: u32,
    pub radars: u32,
    /// Successful detonations of this player's mines.
    pub mines_triggered: u32,
    pub interceptions: u32,
    pub turns: u32,
    pub accuracy: f64,
    /// Awarded for new damage, ships and fleets in the advanced mode only.
    pub points_earned: u32,
    /// Accepted special actions spend points even when intercepted or missing.
    pub points_spent: u32,
}
impl Stats {
    fn update_accuracy(&mut self) {
        self.accuracy = if self.shots == 0 {
            0.0
        } else {
            (self.hits as f64 / self.shots as f64 * 1000.0).round() / 10.0
        };
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct ShipView {
    pub cells: Vec<usize>,
    pub sunk: bool,
}
#[derive(Debug, Clone, Serialize)]
pub struct BoardView {
    pub cells: Vec<String>,
    pub ships: Vec<ShipView>,
}
#[derive(Debug, Clone, Serialize)]
pub struct PlayerView {
    pub id: String,
    pub name: String,
    pub bot: bool,
    pub alive: bool,
    pub ready: bool,
    pub fleet_complete: bool,
    pub team_id: Option<u8>,
    pub allied: bool,
    pub planned: bool,
    pub jammer_active: Option<bool>,
    pub remaining_ships: usize,
    pub remaining_decks: usize,
    pub board: BoardView,
    pub inventory: Option<Inventory>,
    /// Available personal/team balance, including this member's own reservation
    /// so the member can replace a pending order. Private to the owner/allies.
    pub combat_points: Option<u32>,
    pub stats: Stats,
    /// Final place. FFA shares equal-revision eliminations; team members share
    /// their team's result, including allies eliminated before the final salvo.
    pub place: Option<usize>,
}

#[derive(Debug, Clone, Serialize)]
pub struct TeamView {
    pub id: u8,
    pub name: String,
    pub combat_points: Option<u32>,
    pub reserved_points: Option<u32>,
    pub ready_count: usize,
    pub required_count: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct PlannedActionView {
    pub player_id: String,
    pub action: Action,
    pub cost: u32,
}

#[derive(Debug, Clone, Serialize)]
pub struct PlanningView {
    pub active: bool,
    pub epoch: u64,
    pub submitted: Vec<String>,
    pub required: Vec<String>,
    pub plans: Vec<PlannedActionView>,
}
#[derive(Debug, Clone, Serialize)]
pub struct TorpedoTrajectory {
    /// Ordered, actually traversed cells, including previously fired cells.
    pub cells: Vec<usize>,
    pub stop_cell: usize,
    pub stop_reason: TorpedoStopReason,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TorpedoStopReason {
    Hull,
    Mine,
    Aa,
    Edge,
}
#[derive(Debug, Clone, Serialize)]
pub struct EventView {
    pub id: u64,
    pub kind: String,
    pub actor_id: String,
    pub target_id: String,
    pub weapon: Weapon,
    pub x: usize,
    pub y: usize,
    pub cells: Vec<usize>,
    pub hits: Vec<usize>,
    pub message: String,
    pub round: u32,
    /// The attack/mine that caused this presentation event, when applicable.
    pub cause_event_id: Option<u64>,
    /// Only accepted torpedo attacks publish a path, never cells beyond its stop.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub trajectory: Option<TorpedoTrajectory>,
}
#[derive(Debug, Clone, Serialize)]
pub struct SpectatorView {
    pub id: String,
    pub name: String,
    pub reason: String,
}
#[derive(Debug, Clone, Serialize)]
pub struct GameView {
    pub id: String,
    pub name: String,
    pub mode: Mode,
    pub format: BattleFormat,
    pub teams: Vec<TeamView>,
    pub planning: PlanningView,
    pub current_team_id: Option<u8>,
    pub winner_team_id: Option<u8>,
    pub economy: Economy,
    pub phase: Phase,
    /// Geometry is public only after the authoritative battle has ended.
    pub reveal_all: bool,
    pub revision: u64,
    pub round: u32,
    pub turn_index: usize,
    pub current_player_id: Option<String>,
    pub you: String,
    pub role: String,
    pub spectators: Vec<SpectatorView>,
    pub spectator_count: usize,
    pub host_id: String,
    pub winner_id: Option<String>,
    pub players: Vec<PlayerView>,
    pub events: Vec<EventView>,
    pub turn_deadline_ms: u64,
}

#[derive(Debug, Clone)]
struct Ship {
    cells: Vec<usize>,
}
#[derive(Debug, Clone)]
struct Board {
    ships: Vec<Ship>,
    fired: [bool; 100],
    /// Proven empty water beside sunk ships. This does not detonate defenses.
    cleared: BTreeSet<usize>,
    mines: BTreeSet<usize>,
    aa: BTreeSet<usize>,
    decoys: BTreeSet<usize>,
}
impl Board {
    fn occupied(&self, cell: usize) -> bool {
        self.ships.iter().any(|s| s.cells.contains(&cell))
    }
    fn ship_sunk(&self, ship: &Ship) -> bool {
        ship.cells.iter().all(|&c| self.fired[c])
    }
    fn remaining_decks(&self) -> usize {
        self.ships
            .iter()
            .flat_map(|s| &s.cells)
            .filter(|&&c| !self.fired[c])
            .count()
    }
    fn remaining_ships(&self) -> usize {
        self.ships.iter().filter(|s| !self.ship_sunk(s)).count()
    }
    fn placeable(&self, c: usize) -> bool {
        !self.occupied(c) && self.attackable(c) && !self.mines.contains(&c)
            && !self.aa.contains(&c) && !self.decoys.contains(&c)
    }
    fn attackable(&self, cell: usize) -> bool {
        !self.fired[cell] && !self.cleared.contains(&cell)
    }
    fn complete(&self) -> bool {
        let mut lengths: Vec<_> = self.ships.iter().map(|ship| ship.cells.len()).collect();
        lengths.sort_unstable();
        let mut wanted = FLEET.to_vec();
        wanted.sort_unstable();
        lengths == wanted
    }
    fn torpedo_trajectory(&self, row: usize) -> TorpedoTrajectory {
        let mut cells = Vec::with_capacity(GRID_SIZE);
        let mut stop_reason = TorpedoStopReason::Edge;
        for cell in row * GRID_SIZE..(row + 1) * GRID_SIZE {
            cells.push(cell);
            // A damaged deck or wreck remains a physical obstacle. Resolve the
            // route before damage can remove a mine or AA installation.
            let obstacle = if self.occupied(cell) {
                Some(TorpedoStopReason::Hull)
            } else if self.mines.contains(&cell) {
                Some(TorpedoStopReason::Mine)
            } else if self.aa.contains(&cell) {
                Some(TorpedoStopReason::Aa)
            } else {
                None
            };
            if let Some(reason) = obstacle {
                stop_reason = reason;
                break;
            }
        }
        TorpedoTrajectory {
            stop_cell: *cells.last().expect("a board row has cells"),
            cells,
            stop_reason,
        }
    }
    fn random(rng: &mut StdRng) -> Self {
        // Restarting the small board avoids backtracking corner cases in crowded fleets.
        loop {
            let mut board = Self {
                ships: vec![],
                fired: [false; 100],
                cleared: BTreeSet::new(),
                mines: BTreeSet::new(),
                aa: BTreeSet::new(),
                decoys: BTreeSet::new(),
            };
            let mut success = true;
            for len in FLEET {
                let mut candidates: Vec<Vec<usize>> = vec![];
                for y in 0..10 {
                    for x in 0..10 {
                        for horizontal in [false, true] {
                            if (horizontal && x + len > 10) || (!horizontal && y + len > 10) {
                                continue;
                            }
                            let cells: Vec<usize> = (0..len)
                                .map(|d| {
                                    (y + if horizontal { 0 } else { d }) * 10
                                        + x
                                        + if horizontal { d } else { 0 }
                                })
                                .collect();
                            if cells.iter().all(|&c| {
                                board
                                    .ships
                                    .iter()
                                    .flat_map(|s| &s.cells)
                                    .all(|&d| distance(c, d) > 1)
                            }) {
                                candidates.push(cells);
                            }
                        }
                    }
                }
                match candidates.choose(rng) {
                    Some(cells) => board.ships.push(Ship {
                        cells: cells.clone(),
                    }),
                    None => {
                        success = false;
                        break;
                    }
                }
            }
            if success {
                return board;
            }
        }
    }
    fn custom(
        ships: Vec<Vec<usize>>,
        mines: Vec<usize>,
        aa: Vec<usize>,
        mode: Mode,
    ) -> Result<Self, String> {
        let mut available = FLEET.to_vec();
        for ship in &ships {
            if let Some(index) = available.iter().position(|&length| length == ship.len()) {
                available.remove(index);
            } else {
                return Err("Неверный состав флота: допустимы 4, 3, 3, 2, 2, 2, 1, 1, 1, 1".into());
            }
        }
        let mut board = Self {
            ships: vec![],
            fired: [false; 100],
            cleared: BTreeSet::new(),
            mines: BTreeSet::new(),
            aa: BTreeSet::new(),
            decoys: BTreeSet::new(),
        };
        for mut cells in ships {
            if cells.iter().any(|&c| c >= 100) {
                return Err("Корабль за пределами поля".into());
            }
            cells.sort_unstable();
            if cells.windows(2).any(|w| w[0] == w[1]) {
                return Err("Повторяющаяся палуба".into());
            }
            let horizontal = cells.iter().all(|c| c / 10 == cells[0] / 10)
                && cells.windows(2).all(|w| w[1] == w[0] + 1);
            let vertical = cells.iter().all(|c| c % 10 == cells[0] % 10)
                && cells.windows(2).all(|w| w[1] == w[0] + 10);
            if !horizontal && !vertical {
                return Err("Корабль должен быть прямым и непрерывным".into());
            }
            if cells.iter().any(|&c| {
                board
                    .ships
                    .iter()
                    .flat_map(|s| &s.cells)
                    .any(|&d| distance(c, d) <= 1)
            }) {
                return Err("Корабли не должны касаться, даже по диагонали".into());
            }
            board.ships.push(Ship { cells });
        }
        if mode == Mode::Classic && (!mines.is_empty() || !aa.is_empty()) {
            return Err("В классическом режиме нет мин и ПВО".into());
        }
        if !mines.is_empty() || !aa.is_empty() {
            return Err("Мины и ПВО покупаются за боевые очки во время боя".into());
        }
        Ok(board)
    }
}

#[derive(Debug, Clone)]
struct Player {
    id: String,
    name: String,
    bot: bool,
    alive: bool,
    present: bool,
    ready: bool,
    team_id: Option<u8>,
    jammer_active: bool,
    board: Board,
    inventory: Inventory,
    combat_points: u32,
    stats: Stats,
    eliminated_at: Option<u64>,
}
#[derive(Debug, Clone)]
struct Intel {
    viewer: String,
    target: String,
    contacts: Vec<(usize, bool)>,
    expires_at_turn: u32,
    expires_at_epoch: Option<u64>,
}
#[derive(Debug, Clone)]
struct Event {
    view: EventView,
    private_to: Option<String>,
    public_message: Option<String>,
    hide_coordinates: bool,
}

#[derive(Clone)]
pub struct Game {
    id: String,
    name: String,
    mode: Mode,
    format: BattleFormat,
    current_team_id: Option<u8>,
    winner_team_id: Option<u8>,
    team_points: [u32; 2],
    plans: BTreeMap<String, Action>,
    planning_epoch: u64,
    phase: Phase,
    revision: u64,
    round: u32,
    turn_index: usize,
    host_id: String,
    winner_id: Option<String>,
    players: Vec<Player>,
    spectators: Vec<SpectatorView>,
    intel: Vec<Intel>,
    events: Vec<Event>,
    next_event: u64,
    rng: StdRng,
}

fn distance(a: usize, b: usize) -> usize {
    (a % 10).abs_diff(b % 10).max((a / 10).abs_diff(b / 10))
}
fn square(x: usize, y: usize, r: usize) -> Vec<usize> {
    (y.saturating_sub(r)..=(y + r).min(9))
        .flat_map(|yy| (x.saturating_sub(r)..=(x + r).min(9)).map(move |xx| yy * 10 + xx))
        .collect()
}
fn footprint(weapon: Weapon, x: usize, y: usize) -> Vec<usize> {
    match weapon {
        Weapon::Radar | Weapon::Bomber => square(x, y, 1),
        Weapon::Nuke => square(x, y, 2),
        Weapon::Torpedo => (0..10).map(|xx| y * 10 + xx).collect(),
        Weapon::Improved => {
            let mut cells = vec![y * 10 + x];
            if x > 0 {
                cells.push(y * 10 + x - 1);
            }
            if x < 9 {
                cells.push(y * 10 + x + 1);
            }
            if y > 0 {
                cells.push((y - 1) * 10 + x);
            }
            if y < 9 {
                cells.push((y + 1) * 10 + x);
            }
            cells.sort_unstable();
            cells
        }
        Weapon::Fighter => {
            let left = x.saturating_sub(2).min(4);
            let top = y.min(8);
            (top..top + 2).flat_map(|yy| (left..left + 6).map(move |xx| yy * 10 + xx)).collect()
        }
        _ => vec![y * 10 + x],
    }
}

impl Game {
    pub fn new(id: String, name: String, mode: Mode, seed: u64) -> Self {
        Self {
            id,
            name,
            mode,
            format: BattleFormat::FreeForAll,
            current_team_id: None,
            winner_team_id: None,
            team_points: [0; 2],
            plans: BTreeMap::new(),
            planning_epoch: 0,
            phase: Phase::Lobby,
            revision: 1,
            round: 0,
            turn_index: 0,
            host_id: String::new(),
            winner_id: None,
            players: vec![],
            spectators: vec![],
            intel: vec![],
            events: vec![],
            next_event: 1,
            rng: StdRng::seed_from_u64(seed),
        }
    }
    pub fn phase(&self) -> Phase {
        self.phase
    }
    pub fn revision(&self) -> u64 {
        self.revision
    }
    pub fn player_count(&self) -> usize {
        self.players.len()
    }
    pub fn spectator_count(&self) -> usize {
        self.spectators.len()
            + self
                .players
                .iter()
                .filter(|p| !p.alive && p.present && !p.bot)
                .count()
    }
    pub fn is_spectator(&self, id: &str) -> bool {
        self.spectators.iter().any(|s| s.id == id)
            || self
                .players
                .iter()
                .any(|p| p.id == id && !p.alive && p.present)
    }
    pub fn host_id(&self) -> &str {
        &self.host_id
    }
    pub fn mode(&self) -> Mode {
        self.mode
    }
    pub fn name(&self) -> &str {
        &self.name
    }
    pub fn round(&self) -> u32 {
        self.round
    }
    pub fn current_player_id(&self) -> Option<&str> {
        if self.phase == Phase::Battle {
            self.players.get(self.turn_index).map(|p| p.id.as_str())
        } else {
            None
        }
    }
    pub fn is_current_bot(&self) -> bool {
        self.pending_bot_index().is_some()
    }
    fn index(&self, id: &str) -> Result<usize, String> {
        self.players
            .iter()
            .position(|p| p.id == id)
            .ok_or_else(|| "Игрок не найден".into())
    }
    fn lobby(&self) -> Result<(), String> {
        if self.phase != Phase::Lobby {
            Err("Расстановка доступна только до начала боя".into())
        } else {
            Ok(())
        }
    }
    pub fn add_player(&mut self, id: String, name: String, bot: bool) -> Result<(), String> {
        self.lobby()?;
        let name = name.trim().to_owned();
        if id.is_empty()
            || self.players.iter().any(|p| p.id == id)
            || self.spectators.iter().any(|p| p.id == id)
        {
            return Err("Некорректный идентификатор игрока".into());
        }
        if name.is_empty() || name.chars().count() > 24 || name.chars().any(char::is_control) {
            return Err("Никнейм: от 1 до 24 символов, без управляющих символов".into());
        }
        if self
            .players
            .iter()
            .any(|p| p.name.to_lowercase() == name.to_lowercase())
            || self
                .spectators
                .iter()
                .any(|p| p.name.to_lowercase() == name.to_lowercase())
        {
            return Err("Этот никнейм уже занят".into());
        }
        let board = Board::random(&mut self.rng);
        if self.host_id.is_empty() {
            self.host_id = id.clone();
        }
        self.players.push(Player {
            id: id.clone(),
            name: name.clone(),
            bot,
            alive: true,
            present: true,
            ready: bot,
            team_id: if self.format == BattleFormat::Teams {
                Some(if self.players.iter().filter(|p| p.team_id == Some(1)).count()
                    <= self.players.iter().filter(|p| p.team_id == Some(2)).count() { 1 } else { 2 })
            } else { None },
            jammer_active: false,
            board,
            inventory: Inventory::new(self.mode),
            combat_points: 0,
            stats: Stats::default(),
            eliminated_at: None,
        });
        self.event(
            "join",
            &id,
            &id,
            Weapon::Pass,
            0,
            0,
            vec![],
            vec![],
            format!("{name} подключился к операции"),
        );
        self.revision += 1;
        Ok(())
    }
    /// Observers do not receive a board, consume a player slot, or enter the turn order.
    pub fn add_spectator(&mut self, id: String, name: String) -> Result<(), String> {
        let name = name.trim().to_owned();
        if id.is_empty()
            || self.players.iter().any(|p| p.id == id)
            || self.spectators.iter().any(|p| p.id == id)
        {
            return Err("Некорректный идентификатор наблюдателя".into());
        }
        if name.is_empty() || name.chars().count() > 24 || name.chars().any(char::is_control) {
            return Err("Никнейм: от 1 до 24 символов, без управляющих символов".into());
        }
        if self
            .players
            .iter()
            .any(|p| p.name.to_lowercase() == name.to_lowercase())
            || self
                .spectators
                .iter()
                .any(|p| p.name.to_lowercase() == name.to_lowercase())
        {
            return Err("Этот никнейм уже занят".into());
        }
        self.spectators.push(SpectatorView {
            id: id.clone(),
            name: name.clone(),
            reason: "late_join".into(),
        });
        self.event(
            "join",
            &id,
            "",
            Weapon::Pass,
            0,
            0,
            vec![],
            vec![],
            format!("{name} наблюдает за операцией"),
        );
        self.revision += 1;
        Ok(())
    }
    pub fn set_ready(&mut self, id: &str, ready: bool) -> Result<(), String> {
        self.lobby()?;
        let i = self.index(id)?;
        if ready && !self.players[i].board.complete() {
            return Err("Сначала расставьте весь флот: 10 кораблей и 20 палуб".into());
        }
        self.players[i].ready = ready;
        self.revision += 1;
        Ok(())
    }
    pub fn shuffle(&mut self, id: &str) -> Result<(), String> {
        self.lobby()?;
        let i = self.index(id)?;
        self.players[i].board = Board::random(&mut self.rng);
        self.players[i].inventory = Inventory::new(self.mode);
        self.players[i].combat_points = 0;
        self.players[i].jammer_active = false;
        self.players[i].ready = self.players[i].bot;
        self.revision += 1;
        Ok(())
    }
    pub fn set_fleet(
        &mut self,
        id: &str,
        ships: Vec<Vec<usize>>,
        mines: Vec<usize>,
        aa: Vec<usize>,
    ) -> Result<(), String> {
        self.lobby()?;
        let i = self.index(id)?;
        let board = Board::custom(ships, mines, aa, self.mode)?;
        self.players[i].board = board;
        self.players[i].inventory = Inventory::new(self.mode);
        self.players[i].combat_points = 0;
        self.players[i].jammer_active = false;
        self.players[i].ready = self.players[i].bot && self.players[i].board.complete();
        self.revision += 1;
        Ok(())
    }
    pub fn start(&mut self, id: &str) -> Result<(), String> {
        self.lobby()?;
        if id != self.host_id {
            return Err("Только командир комнаты может начать бой".into());
        }
        if self.players.len() < 2 {
            return Err("Для боя нужны хотя бы два игрока".into());
        }
        if self.players.iter().any(|p| !p.board.complete()) {
            return Err("У каждого игрока должны быть расставлены все 10 кораблей".into());
        }
        if self.format == BattleFormat::Teams
            && (1..=2).any(|team| !self.players.iter().any(|p| p.team_id == Some(team)))
        {
            return Err("В каждой команде должен быть хотя бы один игрок".into());
        }
        if self.players.iter().any(|p| !p.ready) {
            return Err("Не все игроки подтвердили готовность".into());
        }
        self.phase = Phase::Battle;
        self.round = 1;
        self.turn_index = 0;
        if self.format == BattleFormat::Teams {
            self.current_team_id = Some(1);
            self.turn_index = self.players.iter().position(|p| p.team_id == Some(1)).unwrap();
            self.planning_epoch = 1;
        }
        self.event(
            "start",
            id,
            "",
            Weapon::Pass,
            0,
            0,
            vec![],
            vec![],
            format!("Операция началась. Флотов: {}", self.players.len()),
        );
        self.revision += 1;
        Ok(())
    }
    #[allow(clippy::too_many_arguments)]
    fn event(
        &mut self,
        kind: &str,
        actor: &str,
        target: &str,
        weapon: Weapon,
        x: usize,
        y: usize,
        cells: Vec<usize>,
        hits: Vec<usize>,
        message: String,
    ) {
        self.events.push(Event {
            view: EventView {
                id: self.next_event,
                kind: kind.into(),
                actor_id: actor.into(),
                target_id: target.into(),
                weapon,
                x,
                y,
                cells,
                hits,
                message,
                round: self.round,
                cause_event_id: None,
                trajectory: None,
            },
            private_to: None,
            public_message: None,
            hide_coordinates: false,
        });
        self.next_event += 1;
        if self.events.len() > EVENT_LIMIT {
            self.events.remove(0);
        }
    }
    fn finish_or_advance(&mut self, keep_turn: bool) {
        if self.format == BattleFormat::Teams {
            if !self.finish_team_battle() {
                self.advance_team();
            }
            return;
        }
        let living: Vec<usize> = self
            .players
            .iter()
            .enumerate()
            .filter(|(_, p)| p.alive)
            .map(|(i, _)| i)
            .collect();
        if living.len() <= 1 {
            self.phase = Phase::Finished;
            self.winner_id = living.first().map(|&i| self.players[i].id.clone());
            let message = if let Some(&i) = living.first() {
                format!("Победа: {}. Операция завершена", self.players[i].name)
            } else {
                "Все флоты уничтожены. Ничья".into()
            };
            let winner = self.winner_id.clone().unwrap_or_default();
            self.event(
                "victory",
                &winner,
                "",
                Weapon::Pass,
                0,
                0,
                vec![],
                vec![],
                message,
            );
            return;
        }
        if keep_turn && self.players[self.turn_index].alive {
            return;
        }
        let old = self.turn_index;
        for n in 1..=self.players.len() {
            let next = (old + n) % self.players.len();
            if self.players[next].alive {
                if next <= old {
                    self.round += 1;
                }
                self.turn_index = next;
                break;
            }
        }
    }
    fn perimeter_event(&mut self, actor: &str, target: &str, weapon: Weapon, x: usize, y: usize, cells: Vec<usize>) {
        if cells.is_empty() {
            return;
        }
        let cause = self.events.last().map(|event| event.view.id);
        self.event("sunk_perimeter", actor, target, weapon, x, y, cells, vec![], "Вода вокруг потопленного корабля отмечена".into());
        if let Some(event) = self.events.last_mut() {
            event.view.cause_event_id = cause;
        }
    }
    /// Return freshly struck cells, hit decks, triggered mines and newly cleared water.
    fn damage(
        &mut self,
        attacker: usize,
        defender: usize,
        cells: &[usize],
        trigger_mines: bool,
    ) -> (Vec<usize>, Vec<usize>, Vec<usize>, Vec<usize>) {
        let before = self.players[defender].board.remaining_ships();
        let previously_sunk: Vec<bool> = self.players[defender].board.ships.iter()
            .map(|ship| self.players[defender].board.ship_sunk(ship)).collect();
        let mut fresh = vec![];
        let mut hits = vec![];
        let mut mines = vec![];
        for &c in cells {
            let board = &mut self.players[defender].board;
            if !board.attackable(c) {
                continue;
            }
            fresh.push(c);
            board.fired[c] = true;
            if board.occupied(c) {
                hits.push(c);
            }
            if board.mines.remove(&c) && trigger_mines {
                mines.push(c);
            }
            board.aa.remove(&c);
            board.decoys.remove(&c);
        }
        let after = self.players[defender].board.remaining_ships();
        let mut cleared = BTreeSet::new();
        {
            let board = &mut self.players[defender].board;
            for (index, ship) in board.ships.iter().enumerate() {
                if previously_sunk[index] || !board.ship_sunk(ship) {
                    continue;
                }
                for &cell in &ship.cells {
                    for neighbor in square(cell % 10, cell / 10, 1) {
                        if !board.occupied(neighbor) && !board.fired[neighbor] && !board.cleared.contains(&neighbor) {
                            cleared.insert(neighbor);
                        }
                    }
                }
            }
            board.cleared.extend(cleared.iter().copied());
            // These cells become permanently resolved. Disarm hidden objects
            // silently, without a counterstrike or an unearned damage reward.
            for cell in &cleared {
                board.mines.remove(cell);
                board.aa.remove(cell);
                board.decoys.remove(cell);
            }
        }
        let killed =
            self.players[defender].alive && self.players[defender].board.remaining_decks() == 0;
        let earned = if self.mode == Mode::Advanced {
            hits.len() as u32 * HIT_REWARD
                + (before - after) as u32 * SUNK_REWARD
                + if killed { ELIMINATION_REWARD } else { 0 }
        } else {
            0
        };
        self.add_points(attacker, earned);
        let stats = &mut self.players[attacker].stats;
        stats.points_earned = stats.points_earned.saturating_add(earned);
        stats.shots += fresh.len() as u32;
        stats.hits += hits.len() as u32;
        stats.damage += hits.len() as u32;
        stats.sunk += (before - after) as u32;
        if killed {
            stats.kills += 1;
        }
        stats.update_accuracy();
        if killed {
            self.players[defender].alive = false;
            self.players[defender].eliminated_at = Some(self.revision);
            let actor = self.players[attacker].id.clone();
            let target = self.players[defender].id.clone();
            let name = self.players[defender].name.clone();
            self.event(
                "eliminated",
                &actor,
                &target,
                Weapon::Cannon,
                0,
                0,
                vec![],
                vec![],
                format!("Флот {name} полностью уничтожен"),
            );
        }
        (fresh, hits, mines, cleared.into_iter().collect())
    }
    pub fn timeout_turn(&mut self) -> Result<(), String> {
        if self.phase != Phase::Battle {
            return Err("Бой не идёт".into());
        }
        if self.format == BattleFormat::Teams {
            return self.timeout_team();
        }
        let id = self.players[self.turn_index].id.clone();
        let name = self.players[self.turn_index].name.clone();
        self.players[self.turn_index].stats.turns += 1;
        self.event(
            "timeout",
            &id,
            "",
            Weapon::Pass,
            0,
            0,
            vec![],
            vec![],
            format!("{name}: время хода истекло"),
        );
        self.finish_or_advance(false);
        self.revision += 1;
        Ok(())
    }
    pub fn leave(&mut self, id: &str) -> Result<(), String> {
        if let Some(i) = self.spectators.iter().position(|s| s.id == id) {
            let spectator = self.spectators.remove(i);
            self.event(
                "leave",
                id,
                "",
                Weapon::Pass,
                0,
                0,
                vec![],
                vec![],
                format!("Наблюдатель {} покинул операцию", spectator.name),
            );
            self.revision += 1;
            return Ok(());
        }
        let i = self.index(id)?;
        if self.phase == Phase::Lobby {
            let p = self.players.remove(i);
            if id == self.host_id {
                self.host_id = self
                    .players
                    .iter()
                    .find(|p| !p.bot)
                    .or_else(|| self.players.first())
                    .map(|p| p.id.clone())
                    .unwrap_or_default();
            }
            self.event(
                "leave",
                id,
                "",
                Weapon::Pass,
                0,
                0,
                vec![],
                vec![],
                format!("{} покинул комнату", p.name),
            );
            self.rebalance_teams();
        } else if self.phase == Phase::Battle {
            if !self.players[i].alive {
                if self.players[i].present {
                    self.players[i].present = false;
                    self.revision += 1;
                }
                return Ok(());
            }
            self.players[i].alive = false;
            self.players[i].eliminated_at = Some(self.revision);
            self.players[i].present = false;
            self.event(
                "leave",
                id,
                "",
                Weapon::Pass,
                0,
                0,
                vec![],
                vec![],
                format!("{} сдался и выбыл из боя", self.players[i].name),
            );
            if self.format == BattleFormat::Teams {
                self.plans.remove(id);
                if !self.finish_team_battle() {
                    self.refresh_team_representative();
                    if self.team_ready() {
                        self.resolve_team_plans();
                    }
                }
            } else if i == self.turn_index || self.players.iter().filter(|p| p.alive).count() <= 1 {
                self.finish_or_advance(false);
            }
        } else {
            if self.players[i].present {
                self.players[i].present = false;
                self.revision += 1;
            }
            return Ok(());
        }
        self.revision += 1;
        Ok(())
    }
    pub fn view(&self, id: &str) -> GameView {
        let reveal_all = self.phase == Phase::Finished;
        let viewer = self
            .players
            .iter()
            .find(|p| p.id == id && p.present && (p.alive || self.format == BattleFormat::Teams));
        let private_visible = |owner: &str| viewer.is_some_and(|viewer| {
            viewer.id == owner || (self.format == BattleFormat::Teams && viewer.team_id.is_some()
                && self.players.iter().any(|p| p.id == owner && p.team_id == viewer.team_id))
        });
        let players = self
            .players
            .iter()
            .enumerate()
            .map(|(index, p)| {
                let own = p.id == id && viewer.is_some();
                let allied = self.format == BattleFormat::Teams && viewer.is_some_and(|viewer|
                    viewer.team_id.is_some() && viewer.team_id == p.team_id);
                let friendly = own || allied;
                let mut cells: Vec<String> = (0..100)
                    .map(|c| {
                        if p.board.fired[c] {
                            if let Some(ship) = p.board.ships.iter().find(|s| s.cells.contains(&c))
                            {
                                if p.board.ship_sunk(ship) {
                                    "sunk"
                                } else {
                                    "hit"
                                }
                            } else {
                                "water"
                            }
                        } else if friendly || reveal_all {
                            if p.board.occupied(c) {
                                "ship"
                            } else if friendly && p.board.mines.contains(&c) {
                                "mine"
                            } else if friendly && p.board.aa.contains(&c) {
                                "aa"
                            } else if friendly && p.board.decoys.contains(&c) {
                                "decoy"
                            } else if p.board.cleared.contains(&c) {
                                "cleared_water"
                            } else {
                                "unknown"
                            }
                        } else if p.board.cleared.contains(&c) {
                            "cleared_water"
                        } else {
                            "unknown"
                        }
                        .into()
                    })
                    .collect();
                if !friendly && !reveal_all && viewer.is_some() {
                    for intel in self.intel.iter().filter(|s| {
                        private_visible(&s.viewer) && s.target == p.id && s.expires_at_epoch.map_or_else(
                            || self.players.iter().find(|p| p.id == s.viewer).is_some_and(|p| p.stats.turns < s.expires_at_turn),
                            |epoch| self.planning_epoch < epoch)
                    }) {
                        for &(c, contact) in &intel.contacts {
                            if !p.board.fired[c] && !p.board.cleared.contains(&c) {
                                cells[c] = if contact { "contact" } else { "scanned_water" }.into();
                            }
                        }
                    }
                }
                PlayerView {
                    id: p.id.clone(),
                    name: p.name.clone(),
                    bot: p.bot,
                    alive: p.alive,
                    ready: p.ready,
                    fleet_complete: p.board.complete(),
                    team_id: p.team_id,
                    allied,
                    planned: self.plans.contains_key(&p.id),
                    jammer_active: friendly.then_some(p.jammer_active),
                    remaining_ships: p.board.remaining_ships(),
                    remaining_decks: p.board.remaining_decks(),
                    board: BoardView {
                        cells,
                        // Only sunk hulls are public during battle. The final
                        // review deliberately reveals every remaining hull.
                        ships: p
                            .board
                            .ships
                            .iter()
                            .filter(|s| friendly || reveal_all || p.board.ship_sunk(s))
                            .map(|s| ShipView {
                                cells: s.cells.clone(),
                                sunk: p.board.ship_sunk(s),
                            })
                            .collect(),
                    },
                    inventory: if friendly { Some(p.inventory.clone()) } else { None },
                    combat_points: friendly.then(|| self.available_points(index)),
                    stats: p.stats.clone(),
                    place: if reveal_all {
                        Some(if self.format == BattleFormat::Teams {
                            if self.winner_team_id.is_none() || p.team_id == self.winner_team_id { 1 } else { 2 }
                        } else if p.alive {
                            1
                        } else {
                            1 + self.players.iter().filter(|other| {
                                other.alive || other.eliminated_at > p.eliminated_at
                            }).count()
                        })
                    } else {
                        None
                    },
                }
            })
            .collect();
        let events = self
            .events
            .iter()
            .filter_map(|event| {
                let mut v = event.view.clone();
                if event
                    .private_to
                    .as_deref()
                    .is_some_and(|owner| !private_visible(owner))
                {
                    if v.kind == "deployment" && matches!(v.weapon, Weapon::Jammer | Weapon::Decoy) {
                        return None;
                    }
                    v.cells.clear();
                    v.hits.clear();
                    v.trajectory = None;
                    if event.hide_coordinates {
                        v.x = 0;
                        v.y = 0;
                    }
                    if let Some(message) = &event.public_message {
                        v.message = message.clone();
                    }
                }
                Some(v)
            })
            .collect();
        GameView {
            id: self.id.clone(),
            name: self.name.clone(),
            mode: self.mode,
            format: self.format,
            teams: self.team_views(viewer),
            planning: self.planning_view(viewer),
            current_team_id: self.current_team_id,
            winner_team_id: self.winner_team_id,
            economy: Economy::default(),
            phase: self.phase,
            reveal_all,
            revision: self.revision,
            round: self.round,
            turn_index: self.turn_index,
            current_player_id: self.current_player_id().map(str::to_owned),
            you: id.into(),
            role: if viewer.is_some_and(|p| p.alive) {
                "player"
            } else {
                "spectator"
            }
            .into(),
            spectators: self
                .spectators
                .iter()
                .cloned()
                .chain(
                    self.players
                        .iter()
                        .filter(|p| !p.alive && p.present && !p.bot)
                        .map(|p| SpectatorView {
                            id: p.id.clone(),
                            name: p.name.clone(),
                            reason: "eliminated".into(),
                        }),
                )
                .collect(),
            spectator_count: self.spectator_count(),
            host_id: self.host_id.clone(),
            winner_id: self.winner_id.clone(),
            players,
            events,
            turn_deadline_ms: 0,
        }
    }
    /// Bot decisions operate exclusively on the same privacy-safe projection a client receives.
    /// The PRNG seed is derived from public revision and player ID, never a hidden enemy fleet.
    pub fn bot_action(&self) -> Option<(String, Action)> {
        if !self.is_current_bot() {
            return None;
        }
        let id = self.players[self.pending_bot_index()?].id.clone();
        let view = self.view(&id);
        let own = view.players.iter().find(|p| p.id == id)?;
        let inv = own.inventory.as_ref()?;
        let points = own.combat_points?;
        let can_use = |weapon: Weapon| inv.stock(weapon) > 0 && points >= weapon.cost();
        let seed = id.bytes().fold(self.revision.wrapping_mul(7919), |acc, c| {
            acc.wrapping_mul(31).wrapping_add(c as u64)
        });
        let mut rng = StdRng::seed_from_u64(seed);
        let enemies: Vec<&PlayerView> = view
            .players
            .iter()
            .filter(|p| p.id != id && p.alive && !p.allied)
            .collect();
        let enemy = *enemies.choose(&mut rng)?;
        let unknown = |cell: usize| {
            matches!(
                enemy.board.cells[cell].as_str(),
                "unknown" | "contact" | "scanned_water"
            )
        };
        let mut candidates: Vec<usize> = (0..100).filter(|&c| unknown(c)).collect();
        if candidates.is_empty() {
            return Some((
                id,
                Action {
                    weapon: Weapon::Pass,
                    target_id: String::new(),
                    x: 0,
                    y: 0,
                    expected_revision: Some(self.revision),
                    targets: vec![],
                },
            ));
        }
        candidates.shuffle(&mut rng);
        let preferred = candidates
            .iter()
            .copied()
            .find(|&c| enemy.board.cells[c] == "contact")
            .or_else(|| {
                candidates.iter().copied().find(|&c| {
                    (0..100).any(|d| {
                        enemy.board.cells[d] == "hit"
                            && ((c % 10).abs_diff(d % 10) + (c / 10).abs_diff(d / 10) == 1)
                    })
                })
            });
        let mut c = preferred.unwrap_or(candidates[0]);
        let mut weapon = Weapon::Cannon;
        if self.mode == Mode::Advanced {
            if self.round >= 4 && can_use(Weapon::Nuke) {
                weapon = Weapon::Nuke;
            } else if preferred.is_none() && can_use(Weapon::Radar) && own.stats.turns % 4 == 0 {
                weapon = Weapon::Radar;
            } else if can_use(Weapon::Bomber) && (preferred.is_some() || own.stats.turns % 3 == 1) {
                weapon = Weapon::Bomber;
            } else if can_use(Weapon::Fighter) && own.stats.turns % 3 == 2 {
                weapon = Weapon::Fighter;
            } else if can_use(Weapon::Improved) && preferred.is_some() && own.stats.turns % 5 == 1 {
                weapon = Weapon::Improved;
            } else if can_use(Weapon::Torpedo) && own.stats.turns % 4 == 3 {
                weapon = Weapon::Torpedo;
            }
            if matches!(
                weapon,
                Weapon::Nuke | Weapon::Bomber | Weapon::Fighter | Weapon::Torpedo | Weapon::Radar | Weapon::Improved
            ) {
                // Maximize public information/damage potential. Contacts weigh more; hidden cells are equal.
                let best = candidates
                    .iter()
                    .copied()
                    .map(|center| {
                        let mut area = footprint(weapon, center % 10, center / 10);
                        if weapon == Weapon::Torpedo {
                            // Only public damaged decks/wrecks constrain bot
                            // planning. Hidden geometry is never consulted.
                            if let Some(stop) = area.iter().position(|&cell| {
                                matches!(enemy.board.cells[cell].as_str(), "hit" | "sunk")
                            }) {
                                area.truncate(stop + 1);
                            }
                        }
                        let score = area
                            .iter()
                            .map(|&cell| match enemy.board.cells[cell].as_str() {
                                "contact" => 12,
                                "unknown" => 2,
                                "scanned_water" => 1,
                                _ => 0,
                            })
                            .sum::<usize>();
                        (center, score)
                    })
                    .filter(|&(_, score)| score > 0)
                    .max_by_key(|&(_, score)| score);
                if let Some((center, _)) = best {
                    c = center;
                } else {
                    // A row can have unknown cells behind an already fired
                    // blocker. Such a fully fired prefix cannot be purchased.
                    weapon = Weapon::Cannon;
                }
            }
            // Install occasional affordable defenses on own water; there is no free deployment.
            if own.stats.turns % 13 == 5 && can_use(Weapon::Mine) {
                if let Some(cell) = (0..100)
                    .filter(|&c| own.board.cells[c] == "unknown")
                    .choose(&mut rng)
                {
                    return Some((
                        id.clone(),
                        Action {
                            weapon: Weapon::Mine,
                            target_id: id,
                            x: cell % 10,
                            y: cell / 10,
                            expected_revision: Some(self.revision),
                            targets: vec![],
                        },
                    ));
                }
            }
            if own.stats.turns % 11 == 7 && can_use(Weapon::Aa) {
                if let Some(cell) = (0..100)
                    .filter(|&c| own.board.cells[c] == "unknown")
                    .choose(&mut rng)
                {
                    return Some((
                        id.clone(),
                        Action {
                            weapon: Weapon::Aa,
                            target_id: id,
                            x: cell % 10,
                            y: cell / 10,
                            expected_revision: Some(self.revision),
                            targets: vec![],
                        },
                    ));
                }
            }
            if own.stats.turns % 17 == 9 && can_use(Weapon::Decoy) {
                if let Some(cell) = (0..100).filter(|&cell| own.board.cells[cell] == "unknown").choose(&mut rng) {
                    return Some((id.clone(), Action { weapon: Weapon::Decoy, target_id: id,
                        x: cell % 10, y: cell / 10, expected_revision: Some(self.revision), targets: vec![] }));
                }
            }
            if own.stats.turns % 19 == 10 && can_use(Weapon::Jammer) && own.jammer_active != Some(true) {
                return Some((id.clone(), Action { weapon: Weapon::Jammer, target_id: id,
                    x: 0, y: 0, expected_revision: Some(self.revision), targets: vec![] }));
            }
            if own.stats.turns % 7 == 6 && inv.stock(Weapon::Multishot) > 0 {
                let count = (MULTISHOT_MIN_TARGETS..=4usize).rev().find(|&count| count <= candidates.len()
                    && multishot_cost(count) <= points);
                if let Some(count) = count {
                    let targets = std::iter::once(c).chain(candidates.iter().copied().filter(|&cell| cell != c))
                        .take(count).map(|cell| ShotTarget { target_id: enemy.id.clone(), x: cell % 10, y: cell / 10 }).collect();
                    return Some((id, Action { weapon: Weapon::Multishot, target_id: enemy.id.clone(), x: c % 10, y: c / 10,
                        expected_revision: Some(self.revision), targets }));
                }
            }
        }
        Some((
            id,
            Action {
                weapon,
                target_id: enemy.id.clone(),
                x: c % 10,
                y: c / 10,
                expected_revision: Some(self.revision),
                targets: vec![],
            },
        ))
    }
}

// Iterator::choose is separate from SliceRandom.
use rand::seq::IteratorRandom;

mod planning;
mod actions;

#[cfg(test)]
mod tests;
