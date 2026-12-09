//! Server-owned identities and durable, multiplayer Elo results.
//! Names are labels; only a server-issued secret authenticates a profile.
use rand::{rngs::OsRng, RngCore};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

pub const INITIAL_RATING: i32 = 1000;
pub const K_FACTOR: i32 = 32;
/// Skill-level thresholds follow the FACEIT CS2 1-10 scale. Ratings remain
/// server-local and use this game's multiplayer Elo calculation.
pub const LEVEL_STARTS: [i32; 10] = [100, 501, 751, 901, 1051, 1201, 1351, 1531, 1751, 2001];

pub fn level(rating: i32) -> u8 {
    (LEVEL_STARTS.iter().skip(1).filter(|&&start| rating >= start).count() + 1) as u8
}
pub fn level_floor(rating: i32) -> i32 {
    LEVEL_STARTS[usize::from(level(rating) - 1)]
}
pub fn next_level_rating(rating: i32) -> Option<i32> {
    LEVEL_STARTS.get(usize::from(level(rating))).copied()
}

fn random_hex(bytes: usize) -> String {
    let mut buffer = vec![0; bytes];
    OsRng.fill_bytes(&mut buffer);
    buffer.iter().map(|byte| format!("{byte:02x}")).collect()
}
fn now_ms() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis() as u64
}
fn token_hash(token: &str) -> String {
    format!("{:x}", Sha256::digest(token.as_bytes()))
}
fn valid_hex(value: &str, len: usize) -> bool {
    value.len() == len && value.bytes().all(|byte| byte.is_ascii_hexdigit())
}
fn same_secret(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0u8, |diff, (x, y)| diff | (x ^ y)) == 0
}
pub fn rank(rating: i32) -> &'static str {
    match level(rating) {
        1 => "УРОВЕНЬ 1",
        2 => "УРОВЕНЬ 2",
        3 => "УРОВЕНЬ 3",
        4 => "УРОВЕНЬ 4",
        5 => "УРОВЕНЬ 5",
        6 => "УРОВЕНЬ 6",
        7 => "УРОВЕНЬ 7",
        8 => "УРОВЕНЬ 8",
        9 => "УРОВЕНЬ 9",
        _ => "УРОВЕНЬ 10",
    }
}

#[derive(Clone, Serialize, Deserialize)]
struct Profile {
    id: String,
    nickname: String,
    secret_hash: String,
    rating: i32,
    games: u64,
    wins: u64,
}
#[derive(Clone, Debug, Serialize)]
pub struct PublicProfile {
    pub id: String,
    pub nickname: String,
    pub rating: i32,
    pub games: u64,
    pub wins: u64,
    pub rank: String,
    pub level: u8,
    pub level_floor: i32,
    pub next_level_rating: Option<i32>,
    pub position: Option<usize>,
}
#[derive(Clone, Debug)]
pub struct Entrant {
    pub player_id: String,
    pub profile_id: String,
    pub before: i32,
    pub place: usize,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PlayerResult {
    pub player_id: String,
    pub profile_id: String,
    pub before: i32,
    pub after: i32,
    pub delta: i32,
    pub place: usize,
    pub rank: String,
    pub games: u64,
    pub wins: u64,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MatchResult {
    pub room_id: String,
    pub settled_at_ms: u64,
    pub players: Vec<PlayerResult>,
}
#[derive(Clone, Serialize, Deserialize)]
struct Database {
    schema_version: u32,
    server_id: String,
    profiles: BTreeMap<String, Profile>,
    completed: BTreeMap<String, MatchResult>,
}
impl Database {
    fn new() -> Self {
        Self { schema_version: 1, server_id: random_hex(16), profiles: BTreeMap::new(), completed: BTreeMap::new() }
    }
    fn validate(&self) -> Result<(), String> {
        if self.schema_version != 1 || !valid_hex(&self.server_id, 32) {
            return Err("Unsupported or damaged rating database".into());
        }
        let mut hashes = BTreeSet::new();
        for (id, profile) in &self.profiles {
            if id != &profile.id || !valid_hex(id, 32) || !valid_hex(&profile.secret_hash, 64)
                || !hashes.insert(&profile.secret_hash) || profile.wins > profile.games
                || profile.nickname.is_empty() || profile.nickname.chars().count() > 24
                || profile.nickname.chars().any(char::is_control)
            {
                return Err("Damaged rating profile record".into());
            }
        }
        for (id, result) in &self.completed {
            if id != &result.room_id || result.players.len() < 2
                || result.players.iter().any(|entry| !self.profiles.contains_key(&entry.profile_id)
                    || entry.place == 0 || entry.after.checked_sub(entry.before) != Some(entry.delta))
            {
                return Err("Damaged completed rating record".into());
            }
        }
        Ok(())
    }
}

pub struct RatingStore {
    data: Database,
    path: Option<PathBuf>,
    unavailable: Option<String>,
}
impl RatingStore {
    pub fn open(path: Option<PathBuf>) -> Result<Self, String> {
        let exists = path.as_ref().is_some_and(|path| path.exists());
        let data = if exists {
            let bytes = fs::read(path.as_ref().unwrap()).map_err(|error| format!("Read rating database: {error}"))?;
            serde_json::from_slice::<Database>(&bytes).map_err(|error| format!("Read rating JSON: {error}"))?
        } else {
            Database::new()
        };
        data.validate()?;
        let store = Self { data, path, unavailable: None };
        if !exists {
            store.persist(&store.data)?;
        }
        Ok(store)
    }
    pub fn disabled(error: String) -> Self {
        Self { data: Database::new(), path: None, unavailable: Some(error) }
    }
    pub fn available(&self) -> bool { self.unavailable.is_none() }
    pub fn persistent(&self) -> bool { self.available() && self.path.is_some() }
    pub fn server_id(&self) -> &str { &self.data.server_id }
    fn ensure_available(&self) -> Result<(), String> {
        self.unavailable.as_ref().map_or(Ok(()), |error| Err(error.clone()))
    }
    fn persist(&self, data: &Database) -> Result<(), String> {
        self.ensure_available()?;
        let Some(path) = &self.path else { return Ok(()); };
        let bytes = serde_json::to_vec(data).map_err(|error| error.to_string())?;
        atomic_write(path, &bytes)
    }
    fn commit(&mut self, data: Database) -> Result<(), String> {
        self.persist(&data)?;
        self.data = data;
        Ok(())
    }
    pub fn create(&mut self, nickname: String) -> Result<(PublicProfile, String), String> {
        self.ensure_available()?;
        let id = random_hex(16);
        let token = random_hex(32);
        let mut data = self.data.clone();
        data.profiles.insert(id.clone(), Profile {
            id: id.clone(), nickname, secret_hash: token_hash(&token),
            rating: INITIAL_RATING, games: 0, wins: 0,
        });
        self.commit(data)?;
        Ok((self.profile(&id).expect("new profile"), token))
    }
    pub fn authenticate(&self, id: &str, token: &str) -> bool {
        self.available() && valid_hex(id, 32) && valid_hex(token, 64)
            && self.data.profiles.get(id).is_some_and(|profile| same_secret(&profile.secret_hash, &token_hash(token)))
    }
    pub fn authenticate_token(&self, token: &str) -> Option<String> {
        if !self.available() || !valid_hex(token, 64) { return None; }
        let hash = token_hash(token);
        self.data.profiles.values().find(|profile| same_secret(&profile.secret_hash, &hash)).map(|profile| profile.id.clone())
    }
    pub fn rename(&mut self, id: &str, nickname: String) -> Result<PublicProfile, String> {
        self.ensure_available()?;
        let profile = self.data.profiles.get(id).ok_or("Rating profile not found")?;
        if profile.nickname != nickname {
            let mut data = self.data.clone();
            data.profiles.get_mut(id).unwrap().nickname = nickname;
            self.commit(data)?;
        }
        self.profile(id).ok_or_else(|| "Rating profile not found".into())
    }
    fn ordered(&self) -> Vec<&Profile> {
        let mut players: Vec<_> = self.data.profiles.values().filter(|profile| profile.games > 0).collect();
        players.sort_by(|a, b| b.rating.cmp(&a.rating).then(b.wins.cmp(&a.wins)).then(a.id.cmp(&b.id)));
        players
    }
    fn public(profile: &Profile, position: Option<usize>) -> PublicProfile {
        PublicProfile { id: profile.id.clone(), nickname: profile.nickname.clone(), rating: profile.rating,
            games: profile.games, wins: profile.wins, rank: rank(profile.rating).into(),
            level: level(profile.rating), level_floor: level_floor(profile.rating),
            next_level_rating: next_level_rating(profile.rating), position }
    }
    pub fn profile(&self, id: &str) -> Option<PublicProfile> {
        let profile = self.data.profiles.get(id)?;
        let position = self.ordered().iter().position(|entry| entry.id == id).map(|index| index + 1);
        Some(Self::public(profile, position))
    }
    pub fn leaderboard(&self) -> Vec<PublicProfile> {
        self.ordered().into_iter().take(100).enumerate().map(|(index, profile)| Self::public(profile, Some(index + 1))).collect()
    }
    /// Commits profiles and the idempotency record in one atomic replacement.
    /// Memory is changed only after the durable write succeeds.
    pub fn settle(&mut self, room_id: &str, entrants: &[Entrant]) -> Result<MatchResult, String> {
        let deltas = elo_deltas(entrants);
        let single_winner = entrants.iter().filter(|p| p.place == 1).count() == 1;
        let winners: BTreeSet<_> = entrants.iter().filter(|p| single_winner && p.place == 1).map(|p| p.player_id.as_str()).collect();
        self.settle_with(room_id, entrants, deltas, &winners)
    }
    /// A team is rated against the opposing team's mean Elo. Equal team sizes
    /// keep the transfer zero-sum; every member shares the result, even if sunk.
    pub fn settle_teams(&mut self, room_id: &str, entrants: &[Entrant], teams: &std::collections::HashMap<String,u8>, winner: Option<u8>) -> Result<MatchResult, String> {
        if let Some(result) = self.data.completed.get(room_id) { return Ok(result.clone()); }
        let deltas = team_elo_deltas(entrants, teams, winner)?;
        let winners: BTreeSet<_> = entrants.iter().filter(|p| winner.is_some() && teams.get(&p.player_id).copied() == winner)
            .map(|p| p.player_id.as_str()).collect();
        self.settle_with(room_id, entrants, deltas, &winners)
    }
    fn settle_with(&mut self, room_id: &str, entrants: &[Entrant], deltas: Vec<i32>, winners: &BTreeSet<&str>) -> Result<MatchResult, String> {
        self.ensure_available()?;
        if let Some(result) = self.data.completed.get(room_id) {
            return Ok(result.clone());
        }
        if entrants.len() < 2 || entrants.iter().map(|p| &p.profile_id).collect::<BTreeSet<_>>().len() != entrants.len()
            || entrants.iter().any(|p| p.place == 0 || !self.data.profiles.contains_key(&p.profile_id)) {
            return Err("Invalid authoritative rating entrants".into());
        }
        if entrants.iter().any(|p| self.data.profiles[&p.profile_id].rating != p.before) {
            return Err("Rating snapshot changed while the match was active".into());
        }
        let mut data = self.data.clone();
        let mut players = Vec::new();
        for (entrant, delta) in entrants.iter().zip(deltas) {
            let profile = data.profiles.get_mut(&entrant.profile_id).unwrap();
            profile.rating = profile.rating.checked_add(delta).ok_or("Rating overflow")?;
            profile.games = profile.games.checked_add(1).ok_or("Match counter overflow")?;
            if winners.contains(entrant.player_id.as_str()) { profile.wins = profile.wins.checked_add(1).ok_or("Win counter overflow")?; }
            players.push(PlayerResult { player_id: entrant.player_id.clone(), profile_id: entrant.profile_id.clone(),
                before: entrant.before, after: profile.rating, delta, place: entrant.place,
                rank: rank(profile.rating).into(), games: profile.games, wins: profile.wins });
        }
        let result = MatchResult { room_id: room_id.into(), settled_at_ms: now_ms(), players };
        data.completed.insert(room_id.into(), result.clone());
        self.commit(data)?;
        Ok(result)
    }
}

/// Each participant is compared with every opponent. Dividing by N - 1 keeps
/// K constant for both duels and large rooms. Integer rounding stays zero-sum.
pub fn elo_deltas(entrants: &[Entrant]) -> Vec<i32> {
    if entrants.len() < 2 { return vec![0; entrants.len()]; }
    let raw: Vec<f64> = entrants.iter().enumerate().map(|(i, a)| {
        let sum: f64 = entrants.iter().enumerate().filter(|(j, _)| *j != i).map(|(_, b)| {
            let score = if a.place < b.place { 1.0 } else if a.place > b.place { 0.0 } else { 0.5 };
            let expected = 1.0 / (1.0 + 10f64.powf((b.before as f64 - a.before as f64) / 400.0));
            score - expected
        }).sum();
        K_FACTOR as f64 * sum / (entrants.len() - 1) as f64
    }).collect();
    let mut rounded: Vec<i32> = raw.iter().map(|value| value.round() as i32).collect();
    let adjustment = -rounded.iter().sum::<i32>();
    if adjustment != 0 {
        let sign = adjustment.signum();
        let mut indices: Vec<_> = (0..entrants.len()).collect();
        indices.sort_by(|&a, &b| {
            let ra = (raw[a] - rounded[a] as f64) * sign as f64;
            let rb = (raw[b] - rounded[b] as f64) * sign as f64;
            rb.total_cmp(&ra).then(entrants[a].profile_id.cmp(&entrants[b].profile_id))
        });
        for index in indices.into_iter().take(adjustment.unsigned_abs() as usize) { rounded[index] += sign; }
    }
    rounded
}

pub fn team_elo_deltas(entrants: &[Entrant], teams: &std::collections::HashMap<String,u8>, winner: Option<u8>) -> Result<Vec<i32>, String> {
    if winner.is_some_and(|team| team != 1 && team != 2) || entrants.iter().any(|e| !matches!(teams.get(&e.player_id), Some(1 | 2))) {
        return Err("Invalid authoritative rating teams".into());
    }
    let first: Vec<_> = entrants.iter().filter(|e| teams[&e.player_id] == 1).collect();
    let second: Vec<_> = entrants.iter().filter(|e| teams[&e.player_id] == 2).collect();
    if first.is_empty() || first.len() != second.len() { return Err("Rated teams must have equal nonzero sizes".into()); }
    let average = |team: &[&Entrant]| team.iter().map(|e| e.before as f64).sum::<f64>() / team.len() as f64;
    let expected = 1.0 / (1.0 + 10f64.powf((average(&second) - average(&first)) / 400.0));
    let score = match winner { Some(1) => 1.0, Some(2) => 0.0, _ => 0.5 };
    let transfer = (K_FACTOR as f64 * (score - expected)).round() as i32;
    Ok(entrants.iter().map(|e| if teams[&e.player_id] == 1 {transfer} else {-transfer}).collect())
}

fn atomic_write(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let parent = path.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent).map_err(|error| format!("Create rating directory: {error}"))?;
    let filename = path.file_name().ok_or("Rating path must name a file")?.to_string_lossy();
    let temporary = parent.join(format!(".{filename}.{}.tmp", random_hex(8)));
    let result = (|| {
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)] {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let mut file = options.open(&temporary).map_err(|error| format!("Create rating temporary file: {error}"))?;
        file.write_all(bytes).map_err(|error| format!("Write rating data: {error}"))?;
        file.sync_all().map_err(|error| format!("Sync rating data: {error}"))?;
        drop(file);
        replace_file(&temporary, path)?;
        #[cfg(unix)] {
            // Directory sync makes the replacement survive a sudden restart.
            fs::File::open(parent).and_then(|directory| directory.sync_all())
                .map_err(|error| format!("Sync rating directory: {error}"))?;
        }
        Ok(())
    })();
    if result.is_err() { let _ = fs::remove_file(&temporary); }
    result
}
#[cfg(not(windows))]
fn replace_file(source: &Path, destination: &Path) -> Result<(), String> {
    fs::rename(source, destination).map_err(|error| format!("Replace rating database: {error}"))
}
#[cfg(windows)]
fn replace_file(source: &Path, destination: &Path) -> Result<(), String> {
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "kernel32")]
    extern "system" { fn MoveFileExW(existing: *const u16, replacement: *const u16, flags: u32) -> i32; }
    let source: Vec<u16> = source.as_os_str().encode_wide().chain(Some(0)).collect();
    let destination: Vec<u16> = destination.as_os_str().encode_wide().chain(Some(0)).collect();
    // MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH
    if unsafe { MoveFileExW(source.as_ptr(), destination.as_ptr(), 0x1 | 0x8) } == 0 {
        Err(format!("Replace rating database: {}", std::io::Error::last_os_error()))
    } else { Ok(()) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn skill_levels_cover_every_boundary_and_start_at_level_four() {
        assert_eq!(level(INITIAL_RATING), 4);
        assert_eq!(level(i32::MIN), 1);
        assert_eq!(level(500), 1);
        for (index, &threshold) in LEVEL_STARTS.iter().enumerate().skip(1) {
            assert_eq!(level(threshold - 1), index as u8);
            assert_eq!(level(threshold), index as u8 + 1);
            assert_eq!(next_level_rating(threshold - 1), Some(threshold));
            assert_eq!(level_floor(threshold), threshold);
        }
        assert_eq!(level(i32::MAX), 10);
        assert_eq!(next_level_rating(2001), None);
        assert_eq!(rank(INITIAL_RATING), "УРОВЕНЬ 4");
    }

    #[test]
    fn authoritative_elo_promotes_and_demotes_levels_without_resetting_profiles() {
        let mut store = RatingStore::open(None).unwrap();
        let (a, _) = store.create("Alpha".into()).unwrap();
        let (b, _) = store.create("Bravo".into()).unwrap();
        assert_eq!(a.level, 4);
        assert_eq!(a.next_level_rating, Some(1051));
        store.data.profiles.get_mut(&a.id).unwrap().rating = 1050;
        store.data.profiles.get_mut(&b.id).unwrap().rating = 1050;
        let first = store.settle("level-up", &[
            Entrant { player_id: "a".into(), profile_id: a.id.clone(), before: 1050, place: 1 },
            Entrant { player_id: "b".into(), profile_id: b.id.clone(), before: 1050, place: 2 },
        ]).unwrap();
        assert_eq!(first.players[0].after, 1066);
        assert_eq!(store.profile(&a.id).unwrap().level, 5);
        let second = store.settle("level-down", &[
            Entrant { player_id: "a".into(), profile_id: a.id.clone(), before: 1066, place: 2 },
            Entrant { player_id: "b".into(), profile_id: b.id.clone(), before: 1034, place: 1 },
        ]).unwrap();
        assert_eq!(second.players[0].after, 1049);
        assert_eq!(store.profile(&a.id).unwrap().level, 4);
        assert_eq!(store.profile(&a.id).unwrap().games, 2);
        let raw = serde_json::to_string(&store.data).unwrap();
        assert!(!raw.contains("\"level\""));
        let previous_schema: Database = serde_json::from_str(&raw).unwrap();
        previous_schema.validate().unwrap();
        assert_eq!(previous_schema.profiles[&a.id].rating, 1049);
    }

    fn entrants(ratings: &[i32], places: &[usize]) -> Vec<Entrant> {
        ratings.iter().zip(places).enumerate().map(|(i, (&before, &place))| Entrant {
            player_id: format!("p{i}"), profile_id: format!("i{i}"), before, place,
        }).collect()
    }
    #[test]
    fn elo_is_normalized_zero_sum_and_respects_ties_and_strength() {
        assert_eq!(elo_deltas(&entrants(&[1000, 1000], &[1, 2])), vec![16, -16]);
        assert_eq!(elo_deltas(&entrants(&[1000, 1000], &[1, 1])), vec![0, 0]);
        assert_eq!(elo_deltas(&entrants(&[1000; 7], &[1, 2, 3, 4, 5, 6, 7])), vec![16, 11, 5, 0, -5, -11, -16]);
        assert!(elo_deltas(&entrants(&[800, 1400], &[1, 2]))[0] > 16);
        for size in 2..40 {
            let ratings: Vec<i32> = (0..size).map(|i| 700 + ((i * 197 + size * 43) % 1100) as i32).collect();
            let places: Vec<_> = (0..size).map(|i| i / 2 + 1).collect();
            let deltas = elo_deltas(&entrants(&ratings, &places));
            assert_eq!(deltas.iter().sum::<i32>(), 0);
            assert!(deltas.iter().all(|delta| delta.abs() <= K_FACTOR));
        }
    }
    #[test]
    fn team_rating_uses_opposing_team_average_and_rejects_unequal_sides() {
        let teams=std::collections::HashMap::from([("p0".into(),1),("p1".into(),2),("p2".into(),1),("p3".into(),2)]);
        let equal=entrants(&[1000;4],&[1,2,1,2]);
        assert_eq!(team_elo_deltas(&equal,&teams,Some(1)).unwrap(),vec![16,-16,16,-16]);
        assert_eq!(team_elo_deltas(&equal,&teams,None).unwrap(),vec![0;4]);
        let upset=team_elo_deltas(&entrants(&[700,1300,900,1500],&[1,2,1,2]),&teams,Some(1)).unwrap();
        assert!(upset[0]>16);assert_eq!(upset[0],upset[2]);assert_eq!(upset.iter().sum::<i32>(),0);
        assert!(team_elo_deltas(&equal[..3],&teams,Some(1)).is_err());
    }
    #[test]
    fn team_result_counts_every_winning_member_once_and_survives_reload() {
        let directory=std::env::temp_dir().join(format!("abyss-team-rating-{}",random_hex(8)));
        let path=directory.join("ratings.json");
        let mut store=RatingStore::open(Some(path.clone())).unwrap();
        let mut entries=Vec::new();let mut teams=std::collections::HashMap::new();
        for i in 0..4 {
            let (profile,_)=store.create(format!("Captain {i}")).unwrap();
            let id=format!("p{i}");let team=if i%2==0 {1} else {2};teams.insert(id.clone(),team);
            entries.push(Entrant{player_id:id,profile_id:profile.id,before:1000,place:team as usize});
        }
        let result=store.settle_teams("team-win",&entries,&teams,Some(1)).unwrap();
        for (i,p) in result.players.iter().enumerate() {
            assert_eq!(p.delta,if i%2==0 {16} else {-16});
            assert_eq!(p.games,1);assert_eq!(p.wins,if i%2==0 {1} else {0});
        }
        drop(store);
        let mut store=RatingStore::open(Some(path)).unwrap();
        let again=store.settle_teams("team-win",&entries,&teams,Some(1)).unwrap();
        assert_eq!(again.players[2].wins,1);assert_eq!(again.players[2].games,1);
        assert_eq!(store.profile(&entries[2].profile_id).unwrap().rating,1016);
        fs::remove_dir_all(directory).unwrap();
    }
    #[test]
    fn credentials_are_hashed_persistent_and_result_is_idempotent() {
        let directory = std::env::temp_dir().join(format!("abyss-rating-{}", random_hex(8)));
        let path = directory.join("ratings.json");
        let mut store = RatingStore::open(Some(path.clone())).unwrap();
        let server_id = store.server_id().to_owned();
        let (a, secret_a) = store.create("Alpha".into()).unwrap();
        let (b, secret_b) = store.create("Bravo".into()).unwrap();
        assert!(store.authenticate(&a.id, &secret_a));
        assert!(!store.authenticate(&a.id, &secret_b));
        assert!(!store.authenticate(&a.id, "0000"));
        let entries = vec![Entrant { player_id: "a".into(), profile_id: a.id.clone(), before: 1000, place: 1 },
            Entrant { player_id: "b".into(), profile_id: b.id.clone(), before: 1000, place: 2 }];
        let first = store.settle("match-1", &entries).unwrap();
        assert_eq!(first.players[0].after, 1016);
        drop(store);
        let raw = fs::read_to_string(&path).unwrap();
        assert!(!raw.contains(&secret_a) && !raw.contains(&secret_b));
        let mut reopened = RatingStore::open(Some(path.clone())).unwrap();
        assert_eq!(reopened.server_id(), server_id);
        assert!(reopened.authenticate(&a.id, &secret_a));
        let again = reopened.settle("match-1", &entries).unwrap();
        assert_eq!(again.players[0].after, 1016);
        assert_eq!(reopened.profile(&a.id).unwrap().games, 1);
        assert_eq!(reopened.profile(&a.id).unwrap().wins, 1);
        assert_eq!(reopened.leaderboard().len(), 2);
        assert_eq!(reopened.profile(&a.id).unwrap().position, Some(1));
        fs::remove_dir_all(directory).unwrap();
    }
    #[test]
    fn corrupt_storage_is_not_replaced_with_fresh_ratings() {
        let directory = std::env::temp_dir().join(format!("abyss-rating-{}", random_hex(8)));
        fs::create_dir_all(&directory).unwrap();
        let path = directory.join("ratings.json");
        fs::write(&path, "damaged").unwrap();
        assert!(RatingStore::open(Some(path.clone())).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "damaged");
        fs::remove_dir_all(directory).unwrap();
    }
    #[test]
    fn failed_commit_does_not_change_live_rating_and_can_retry() {
        let directory = std::env::temp_dir().join(format!("abyss-rating-{}", random_hex(8)));
        let path = directory.join("ratings.json");
        let mut store = RatingStore::open(Some(path.clone())).unwrap();
        let (a, _) = store.create("Alpha".into()).unwrap();
        let (b, _) = store.create("Bravo".into()).unwrap();
        let entries = vec![Entrant { player_id: "a".into(), profile_id: a.id.clone(), before: 1000, place: 1 },
            Entrant { player_id: "b".into(), profile_id: b.id.clone(), before: 1000, place: 2 }];
        fs::remove_file(&path).unwrap();
        fs::create_dir(&path).unwrap();
        assert!(store.settle("retry", &entries).is_err());
        assert_eq!(store.profile(&a.id).unwrap().rating, 1000);
        assert_eq!(store.profile(&a.id).unwrap().games, 0);
        fs::remove_dir(&path).unwrap();
        assert_eq!(store.settle("retry", &entries).unwrap().players[0].after, 1016);
        assert_eq!(store.profile(&a.id).unwrap().games, 1);
        fs::remove_dir_all(directory).unwrap();
    }
}
