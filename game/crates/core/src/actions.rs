use super::*;

struct PreparedAction {
    defender: Option<usize>,
    cells: Vec<usize>,
    trajectory: Option<TorpedoTrajectory>,
    targets: Vec<ShotTarget>,
    cost: u32,
}

impl Game {
    pub fn act(&mut self, id: &str, action: Action) -> Result<(), String> {
        if self.format == BattleFormat::Teams {
            self.submit_plan(id, action, None).map(|_| ())
        } else {
            if self.phase != Phase::Battle {
                return Err("Бой не идёт".into());
            }
            let attacker = self.index(id)?;
            if !self.players[attacker].alive || !self.players[attacker].present {
                return Err("Ваш флот выбыл из боя".into());
            }
            if attacker != self.turn_index {
                return Err("Сейчас ход другого игрока".into());
            }
            if action.expected_revision.is_some_and(|revision| revision != self.revision) {
                return Err("Состояние изменилось: обновите поле и повторите действие".into());
            }
            let keep_turn = self.execute_action(id, action, true)?;
            self.finish_or_advance(keep_turn);
            self.revision += 1;
            Ok(())
        }
    }

    pub(super) fn validate_plan_action(&self, id: &str, action: &Action) -> Result<(), String> {
        self.prepare_action(self.index(id)?, action, true).map(|_| ())
    }

    fn enemy_index(&self, attacker: usize, target: &str) -> Result<usize, String> {
        let defender = self.index(target)?;
        if !self.players[defender].alive {
            return Err("Этот флот уже выбыл".into());
        }
        if attacker == defender {
            return Err("Нельзя атаковать собственный флот".into());
        }
        if self.allied_players(attacker, defender) {
            return Err("Нельзя атаковать союзный флот".into());
        }
        Ok(defender)
    }

    fn prepare_action(&self, attacker: usize, action: &Action, strict_anchor: bool) -> Result<PreparedAction, String> {
        let weapon = action.weapon;
        if weapon == Weapon::Pass {
            return Ok(PreparedAction { defender: None, cells: vec![], trajectory: None, targets: vec![], cost: 0 });
        }
        if self.mode == Mode::Classic && weapon != Weapon::Cannon {
            return Err("В классическом режиме доступно только орудие".into());
        }
        if self.players[attacker].inventory.stock(weapon) == 0 {
            return Err("Боезапас этого оружия исчерпан".into());
        }
        if weapon == Weapon::Nuke && self.round < 4 {
            return Err("Ядерный удар доступен с четвёртого раунда".into());
        }
        let mut prepared = PreparedAction { defender: None, cells: vec![], trajectory: None, targets: vec![], cost: action.cost() };
        if weapon == Weapon::Multishot {
            if !(MULTISHOT_MIN_TARGETS..=MULTISHOT_MAX_TARGETS).contains(&action.targets.len()) {
                return Err(format!("Выберите от {MULTISHOT_MIN_TARGETS} до {MULTISHOT_MAX_TARGETS} точек для залпа"));
            }
            let mut unique = BTreeSet::new();
            for target in &action.targets {
                if target.x >= GRID_SIZE || target.y >= GRID_SIZE {
                    return Err("Координаты должны быть от 0 до 9".into());
                }
                if !unique.insert((target.target_id.as_str(), target.x, target.y)) {
                    return Err("Одна клетка не может повторяться в залпе".into());
                }
                let defender = match self.enemy_index(attacker, &target.target_id) {
                    Ok(index) => index,
                    Err(_) if !strict_anchor => continue,
                    Err(error) => return Err(error),
                };
                if !self.players[defender].board.attackable(target.y * GRID_SIZE + target.x) {
                    if strict_anchor { return Err("Эта клетка уже обстреляна или отмечена водой".into()); }
                    continue;
                }
                prepared.targets.push(target.clone());
            }
            if prepared.targets.is_empty() {
                return Err("Все точки залпа уже разрешены".into());
            }
            prepared.cost = multishot_cost(prepared.targets.len());
        } else {
            let defensive = matches!(weapon, Weapon::Mine | Weapon::Aa | Weapon::Decoy | Weapon::Jammer);
            let defender = if defensive {
                let defender = self.index(&action.target_id)?;
                if attacker != defender { return Err("Защиту можно устанавливать только на своём поле".into()); }
                if !self.players[defender].alive { return Err("Этот флот уже выбыл".into()); }
                defender
            } else {
                self.enemy_index(attacker, &action.target_id)?
            };
            prepared.defender = Some(defender);
            if weapon == Weapon::Jammer {
                if self.players[attacker].jammer_active {
                    return Err("На этом поле уже работает постановщик помех".into());
                }
            } else {
                if action.x >= GRID_SIZE || action.y >= GRID_SIZE {
                    return Err("Координаты должны быть от 0 до 9".into());
                }
                let cell = action.y * GRID_SIZE + action.x;
                if defensive {
                    if !self.players[defender].board.placeable(cell) {
                        return Err("Для защиты нужна свободная и необстрелянная клетка".into());
                    }
                    prepared.cells.push(cell);
                } else {
                    if strict_anchor && weapon == Weapon::Cannon && !self.players[defender].board.attackable(cell) {
                        return Err("Эта клетка уже обстреляна или отмечена водой".into());
                    }
                    prepared.trajectory = (weapon == Weapon::Torpedo)
                        .then(|| self.players[defender].board.torpedo_trajectory(action.y));
                    prepared.cells = prepared.trajectory.as_ref().map_or_else(
                        || footprint(weapon, action.x, action.y), |path| path.cells.clone())
                        .into_iter().filter(|&cell| weapon == Weapon::Radar || self.players[defender].board.attackable(cell)).collect();
                    if prepared.cells.is_empty() {
                        return Err("Эта область уже обстреляна".into());
                    }
                }
            }
        }
        let available = self.balance(attacker);
        if available < prepared.cost {
            return Err(format!("Недостаточно боевых очков: нужно {}, доступно {available}", prepared.cost));
        }
        Ok(prepared)
    }

    /// Resolve a validated individual action without changing the active player/team.
    /// A team salvo has already been committed while all its actors were alive;
    /// earlier mine counterblasts therefore do not cancel another launched shot.
    pub(super) fn execute_action(&mut self, id: &str, action: Action, strict_anchor: bool) -> Result<bool, String> {
        let attacker = self.index(id)?;
        let prepared = self.prepare_action(attacker, &action, strict_anchor)?;
        let weapon = action.weapon;
        let actor_name = self.players[attacker].name.clone();
        let mut keep_turn = false;
        if weapon == Weapon::Pass {
            self.event("pass", id, "", weapon, 0, 0, vec![], vec![], format!("{actor_name} пропускает ход"));
        } else {
            // The complete request is validated before any charge, balance or
            // board mutation. A multi-shot volley is repriced after automatic
            // perimeter clearing, so an unexecuted shell costs nothing.
            self.players[attacker].inventory.consume(weapon);
            if weapon != Weapon::Multishot { self.spend_points(attacker, prepared.cost); }
            if weapon == Weapon::Multishot {
                let mut executed = 0usize;
                for target in prepared.targets {
                    let Ok(defender) = self.enemy_index(attacker, &target.target_id) else { continue };
                    let cell = target.y * GRID_SIZE + target.x;
                    if !self.players[defender].board.attackable(cell) { continue; }
                    self.strike(attacker, defender, weapon, target.x, target.y, vec![cell], None);
                    executed += 1;
                }
                self.spend_points(attacker, multishot_cost(executed));
            } else {
                let defender = prepared.defender.expect("non-pass action has a target");
                let target_name = self.players[defender].name.clone();
                match weapon {
                    Weapon::Mine | Weapon::Aa | Weapon::Decoy | Weapon::Jammer => {
                        let cell = if weapon == Weapon::Jammer { 0 } else { action.y * GRID_SIZE + action.x };
                        match weapon {
                            Weapon::Mine => { self.players[attacker].board.mines.insert(cell); }
                            Weapon::Aa => { self.players[attacker].board.aa.insert(cell); }
                            Weapon::Decoy => { self.players[attacker].board.decoys.insert(cell); }
                            Weapon::Jammer => self.players[attacker].jammer_active = true,
                            _ => unreachable!(),
                        }
                        self.event("deployment", id, id, weapon,
                            if weapon == Weapon::Jammer { 0 } else { action.x },
                            if weapon == Weapon::Jammer { 0 } else { action.y },
                            prepared.cells, vec![], format!("{actor_name}: {} установлен", weapon.name()));
                        if let Some(event) = self.events.last_mut() {
                            event.private_to = Some(id.into());
                            event.hide_coordinates = true;
                            event.public_message = Some(format!("{actor_name} подготовил защиту"));
                        }
                    }
                    Weapon::Radar => {
                        self.players[attacker].stats.radars += 1;
                        if self.players[defender].jammer_active {
                            self.players[defender].jammer_active = false;
                            // No new contacts, negative intel or scan area cross
                            // the projection boundary for a blocked scan.
                            self.event("jammed", id, &action.target_id, weapon, 0, 0, vec![], vec![],
                                format!("Сканирование флота {target_name} подавлено помехой"));
                        } else {
                            let contacts: Vec<_> = prepared.cells.iter().map(|&cell| {
                                (cell, self.players[defender].board.occupied(cell)
                                    || self.players[defender].board.decoys.contains(&cell))
                            }).collect();
                            let count = contacts.iter().filter(|(_, contact)| *contact).count();
                            self.intel.push(Intel { viewer: id.into(), target: action.target_id.clone(), contacts,
                                expires_at_turn: self.players[attacker].stats.turns + 3,
                                expires_at_epoch: (self.format == BattleFormat::Teams).then_some(self.planning_epoch + 5) });
                            self.event("radar", id, &action.target_id, weapon, action.x, action.y, prepared.cells, vec![],
                                format!("{actor_name}: сканирование {target_name}, контактов: {count}"));
                            if let Some(event) = self.events.last_mut() {
                                event.private_to = Some(id.into());
                                event.public_message = Some(format!("{actor_name} сканирует сектор флота {target_name}"));
                            }
                        }
                    }
                    _ => {
                        keep_turn = self.strike(attacker, defender, weapon, action.x, action.y,
                            prepared.cells, prepared.trajectory) && weapon == Weapon::Cannon;
                    }
                }
            }
        }
        self.players[attacker].stats.turns += 1;
        self.expire_intel();
        Ok(keep_turn)
    }

    #[allow(clippy::too_many_arguments)]
    fn strike(&mut self, attacker: usize, defender: usize, weapon: Weapon, x: usize, y: usize,
        cells: Vec<usize>, trajectory: Option<TorpedoTrajectory>) -> bool {
        let actor = self.players[attacker].id.clone();
        let target = self.players[defender].id.clone();
        let actor_name = self.players[attacker].name.clone();
        let target_name = self.players[defender].name.clone();
        let battery = if matches!(weapon, Weapon::Bomber | Weapon::Fighter) {
            self.players[defender].board.aa.iter().copied().find(|&battery| distance(battery, y * GRID_SIZE + x) <= 2)
        } else { None };
        if let Some(battery) = battery {
            self.players[defender].board.aa.remove(&battery);
            self.players[defender].stats.interceptions += 1;
            self.event("intercepted", &actor, &target, weapon, x, y, cells, vec![],
                format!("ПВО {target_name} перехватило авиацию {actor_name}"));
            return false;
        }
        let (fresh, hits, mines, cleared) = self.damage(attacker, defender, &cells, true);
        let hit_count = hits.len();
        let outcome = if hit_count > 0 { format!("попаданий: {hit_count}") } else {
            match trajectory.as_ref().map(|path| path.stop_reason) {
                Some(TorpedoStopReason::Hull) => "столкновение с повреждённым корпусом",
                Some(TorpedoStopReason::Mine) => "подрыв мины",
                Some(TorpedoStopReason::Aa) => "ПВО уничтожено",
                _ => "мимо",
            }.into()
        };
        self.event("attack", &actor, &target, weapon, x, y, fresh, hits,
            format!("{actor_name} → {target_name}: {}, {outcome}", weapon.name()));
        if let Some(event) = self.events.last_mut() { event.view.trajectory = trajectory; }
        let attack_id = self.events.last().map(|event| event.view.id);
        self.perimeter_event(&actor, &target, weapon, x, y, cleared);
        for mine in mines {
            self.players[defender].stats.mines_triggered += 1;
            let (fresh, hits, _, cleared) = self.damage(defender, attacker, &square(mine % GRID_SIZE, mine / GRID_SIZE, 1), false);
            self.event("mine", &target, &actor, Weapon::Mine, mine % GRID_SIZE, mine / GRID_SIZE, fresh, hits,
                format!("Мина {target_name}: ответный взрыв по флоту {actor_name}"));
            if let Some(event) = self.events.last_mut() { event.view.cause_event_id = attack_id; }
            self.perimeter_event(&target, &actor, Weapon::Mine, mine % GRID_SIZE, mine / GRID_SIZE, cleared);
        }
        hit_count > 0
    }

    fn expire_intel(&mut self) {
        self.intel.retain(|scan| scan.expires_at_epoch.map_or_else(
            || self.players.iter().find(|p| p.id == scan.viewer).is_some_and(|p| p.stats.turns < scan.expires_at_turn),
            |epoch| self.planning_epoch < epoch));
    }
}
