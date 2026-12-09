//! Deterministic public presentation times. No hidden board data is accepted here.
//! Offsets share one action start and never depend on viewport or camera geometry.

use abyss_core::{EventView, TorpedoStopReason, Weapon};
use serde::Serialize;
use std::collections::{BTreeMap, HashMap};

#[derive(Clone, Debug, Serialize)]
pub(crate) struct ImpactOffset {
    pub cell: usize,
    pub at_ms: u64,
    #[serde(skip_serializing_if = "is_false")]
    pub collision_only: bool,
}
fn is_false(value: &bool) -> bool { !value }

#[derive(Clone, Debug, Serialize)]
pub(crate) struct Animation {
    pub action_id: u64,
    pub started_at_ms: u64,
    pub ends_at_ms: u64,
    pub impact_offsets_ms: Vec<ImpactOffset>,
    #[serde(flatten)]
    pub timing: BTreeMap<&'static str, u64>,
}
impl Animation {
    fn new(action_id: u64, started_at_ms: u64) -> Self {
        Self { action_id, started_at_ms, ends_at_ms: started_at_ms,
            impact_offsets_ms: vec![], timing: BTreeMap::new() }
    }
    fn cue(&mut self, name: &'static str, at: u64) { self.timing.insert(name, at); }
    fn impact(&mut self, cell: usize, at_ms: u64) {
        self.impact_offsets_ms.push(ImpactOffset { cell, at_ms, collision_only: false });
    }
    fn last_contact(&self) -> u64 {
        self.impact_offsets_ms.iter().map(|impact| impact.at_ms).max().unwrap_or(0)
    }
    fn end(&mut self, at_ms: u64) { self.ends_at_ms = self.started_at_ms.saturating_add(at_ms); }

    /// Defense deployment coordinates remain owner-only, even in timing metadata.
    pub fn projection(&self, event: &EventView) -> Self {
        let mut visible = self.clone();
        visible.impact_offsets_ms.retain(|impact| event.cells.contains(&impact.cell)
            || (impact.collision_only && event.trajectory.as_ref()
                .is_some_and(|path| path.stop_cell == impact.cell)));
        visible
    }
}

fn radial_ms(cell: usize, x: usize, y: usize, per_cell: f64) -> u64 {
    let dx = (cell % 10).abs_diff(x) as f64;
    let dy = (cell / 10).abs_diff(y) as f64;
    (dx.hypot(dy) * per_cell).round() as u64
}
fn torpedo_contact(cell: usize) -> u64 {
    ((86.0 + 32.0 * (cell % 10) as f64) / 220.0 * 1000.0).round() as u64
}

pub(crate) fn build(events: &[EventView], action_id: u64, started_at_ms: u64)
    -> HashMap<u64, Animation>
{
    let mut animations: HashMap<u64, Animation> = HashMap::new();
    let mut volleys: HashMap<&str, u64> = HashMap::new();
    let mut actor_starts = HashMap::new();
    let mut next_start = started_at_ms;
    for event in events {
        let start = if let Some(parent) = event.cause_event_id.and_then(|id| animations.get(&id)) {
            parent.started_at_ms
        } else if matches!(event.kind.as_str(), "attack" | "intercepted" | "deployment" | "radar" | "jammed") {
            *actor_starts.entry(&event.actor_id).or_insert_with(|| {
                let start = next_start;
                next_start += 260 + (action_id.wrapping_add(event.id) % 161);
                start
            })
        } else { started_at_ms };
        let mut animation = Animation::new(action_id, start);
        match event.kind.as_str() {
            "sunk_perimeter" => {
                let contact = event.cause_event_id.and_then(|id| animations.get(&id))
                    .map(Animation::last_contact).unwrap_or(0);
                let clear_at = contact + 60;
                animation.cue("clear_ms", clear_at);
                let mut ordered = event.cells.clone();
                ordered.sort_by_key(|&cell| {
                    let dx = (cell % 10).abs_diff(event.x);
                    let dy = (cell / 10).abs_diff(event.y);
                    (dx * dx + dy * dy, cell)
                });
                for (index, cell) in ordered.into_iter().enumerate() {
                    animation.impact(cell, clear_at + index as u64 * 16);
                }
                animation.end(animation.last_contact() + 220);
            }
            "mine" => {
                let trigger_cell = event.y * 10 + event.x;
                let trigger = event.cause_event_id.and_then(|id| animations.get(&id))
                    .and_then(|source| source.impact_offsets_ms.iter()
                        .find(|impact| impact.cell == trigger_cell))
                    .map(|impact| impact.at_ms).unwrap_or(0);
                animation.cue("mine_trigger_ms", trigger);
                animation.cue("mine_emerge_ms", trigger + 30);
                animation.cue("mine_detonate_ms", trigger + 350);
                animation.cue("mine_counter_ms", trigger + 410);
                for &cell in &event.cells {
                    animation.impact(cell, trigger + 410 + radial_ms(cell, event.x, event.y, 45.0));
                }
                animation.end(animation.last_contact().max(trigger + 410) + 220);
            }
            "intercepted" => {
                animation.cue("flight_ms", 2200);
                animation.cue("intercept_ms", 850);
                animation.end(1150);
            }
            "radar" | "jammed" => { animation.end(1000); }
            "deployment" => {
                for &cell in &event.cells { animation.impact(cell, 250); }
                animation.end(600);
            }
            "attack" => match event.weapon {
                Weapon::Cannon | Weapon::Improved | Weapon::Multishot => {
                    let launch = if event.weapon == Weapon::Multishot {
                        let index = volleys.entry(&event.actor_id).or_insert(0);
                        let launch = *index * 180;
                        *index += 1;
                        launch
                    } else { 0 };
                    animation.cue("launch_ms", launch);
                    for &cell in &event.cells { animation.impact(cell, 650 + launch); }
                    animation.end(850 + launch);
                }
                Weapon::Bomber => {
                    animation.cue("flight_ms", 2200);
                    animation.cue("release_ms", 650);
                    animation.cue("drop_ms", 500);
                    for &cell in &event.cells { animation.impact(cell, 1150); }
                    animation.end(2200);
                }
                Weapon::Fighter => {
                    animation.cue("flight_ms", 2200);
                    animation.cue("release_ms", 710);
                    animation.cue("bullet_ms", 140);
                    animation.cue("burst_end_ms", 828);
                    animation.cue("dive_start_ms", 430);
                    animation.cue("dive_end_ms", 1010);
                    let left = event.x.saturating_sub(2).min(4);
                    let top = event.y.min(8);
                    for &cell in &event.cells {
                        let column = (cell % 10).saturating_sub(left);
                        let row = (cell / 10).saturating_sub(top);
                        animation.impact(cell, 850 + column as u64 * 22 + row as u64 * 8);
                    }
                    animation.end(2200);
                }
                Weapon::Nuke => {
                    animation.cue("flight_ms", 3200);
                    animation.cue("release_ms", 650);
                    animation.cue("drop_ms", 1500);
                    animation.cue("water_ms", 2150);
                    animation.cue("detonate_ms", 2370);
                    for &cell in &event.cells {
                        animation.impact(cell, 2370 + radial_ms(cell, event.x, event.y, 130.0));
                    }
                    animation.end(3200);
                }
                Weapon::Torpedo => {
                    let Some(path) = &event.trajectory else { continue; };
                    let travel = if path.stop_reason == TorpedoStopReason::Edge { 2091 }
                        else { torpedo_contact(path.stop_cell) };
                    animation.cue("travel_ms", travel);
                    for &cell in &event.cells { animation.impact(cell, torpedo_contact(cell)); }
                    // A previously resolved obstacle ends travel without another
                    // hit, splash or sound at the already exploded coordinate.
                    animation.end(travel + if path.stop_reason == TorpedoStopReason::Edge { 0 } else { 150 });
                }
                _ => continue,
            },
            _ => continue,
        }
        animations.insert(event.id, animation);
    }
    animations
}
