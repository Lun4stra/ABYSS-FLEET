use super::*;

impl Game {
    pub fn format(&self) -> BattleFormat { self.format }
    pub fn current_team_id(&self) -> Option<u8> { self.current_team_id }
    pub fn planning_epoch(&self) -> u64 { self.planning_epoch }

    pub fn set_format(&mut self, format: BattleFormat) -> Result<(), String> {
        self.lobby()?;
        if self.format == format { return Ok(()); }
        self.format = format;
        self.team_points = [0; 2];
        self.plans.clear();
        for (index, player) in self.players.iter_mut().enumerate() {
            player.team_id = (format == BattleFormat::Teams).then_some((index % 2 + 1) as u8);
            player.ready = player.bot && player.board.complete();
        }
        self.revision += 1;
        Ok(())
    }

    pub fn set_team(&mut self, requester: &str, player_id: &str, team_id: u8) -> Result<(), String> {
        self.lobby()?;
        if self.format != BattleFormat::Teams { return Err("Команды доступны только в командном режиме".into()); }
        if team_id != 1 && team_id != 2 { return Err("Номер команды должен быть 1 или 2".into()); }
        if requester != self.host_id && requester != player_id { return Err("Только командир комнаты может менять чужую команду".into()); }
        let index = self.index(player_id)?;
        if self.players[index].team_id != Some(team_id) {
            self.players[index].team_id = Some(team_id);
            self.players[index].ready = self.players[index].bot && self.players[index].board.complete();
            self.revision += 1;
        }
        Ok(())
    }

    pub fn remove_bot(&mut self, requester: &str, bot_id: Option<&str>) -> Result<String, String> {
        self.lobby()?;
        if requester != self.host_id { return Err("Только командир комнаты может убирать ботов".into()); }
        let index = match bot_id {
            Some(id) => self.players.iter().position(|p| p.id == id && p.bot),
            None => self.players.iter().rposition(|p| p.bot),
        }.ok_or_else(|| "В комнате нет такого бота".to_owned())?;
        let id = self.players[index].id.clone();
        self.leave(&id)?;
        Ok(id)
    }

    pub(super) fn rebalance_teams(&mut self) {
        if self.format != BattleFormat::Teams || self.phase != Phase::Lobby { return; }
        loop {
            let a = self.players.iter().filter(|p| p.team_id == Some(1)).count();
            let b = self.players.iter().filter(|p| p.team_id == Some(2)).count();
            if a.abs_diff(b) <= 1 { return; }
            let from = if a > b { 1 } else { 2 };
            let movable = self.players.iter().rposition(|p| p.team_id == Some(from) && p.bot)
                .or_else(|| self.players.iter().rposition(|p| p.team_id == Some(from) && p.id != self.host_id));
            let Some(index) = movable else { return };
            self.players[index].team_id = Some(3 - from);
            self.players[index].ready = self.players[index].bot && self.players[index].board.complete();
        }
    }

    pub(super) fn allied_players(&self, first: usize, second: usize) -> bool {
        self.format == BattleFormat::Teams && self.players[first].team_id.is_some()
            && self.players[first].team_id == self.players[second].team_id
    }

    pub(super) fn balance(&self, index: usize) -> u32 {
        if let Some(team) = self.players[index].team_id.filter(|_| self.format == BattleFormat::Teams) {
            self.team_points[usize::from(team - 1)]
        } else { self.players[index].combat_points }
    }

    pub(super) fn add_points(&mut self, index: usize, amount: u32) {
        if let Some(team) = self.players[index].team_id.filter(|_| self.format == BattleFormat::Teams) {
            let points = &mut self.team_points[usize::from(team - 1)];
            *points = points.saturating_add(amount);
        } else {
            self.players[index].combat_points = self.players[index].combat_points.saturating_add(amount);
        }
    }

    pub(super) fn spend_points(&mut self, index: usize, amount: u32) {
        if let Some(team) = self.players[index].team_id.filter(|_| self.format == BattleFormat::Teams) {
            self.team_points[usize::from(team - 1)] -= amount;
        } else { self.players[index].combat_points -= amount; }
        self.players[index].stats.points_spent += amount;
    }

    fn reserved_points(&self, team: u8, except_id: Option<&str>) -> u32 {
        self.plans.iter().filter(|(id, _)| Some(id.as_str()) != except_id
            && self.players.iter().any(|p| p.id == **id && p.team_id == Some(team)))
            .map(|(_, action)| action.cost()).sum()
    }

    pub(super) fn available_points(&self, index: usize) -> u32 {
        let player = &self.players[index];
        let reserved = player.team_id.filter(|_| self.format == BattleFormat::Teams)
            .map(|team| self.reserved_points(team, Some(&player.id))).unwrap_or(0);
        self.balance(index).saturating_sub(reserved)
    }

    pub(super) fn required_planners(&self) -> Vec<String> {
        self.players.iter().filter(|p| p.alive && p.present && p.team_id == self.current_team_id)
            .map(|p| p.id.clone()).collect()
    }

    pub(super) fn team_ready(&self) -> bool {
        let required = self.required_planners();
        !required.is_empty() && required.iter().all(|id| self.plans.contains_key(id))
    }

    fn check_planner(&self, id: &str, epoch: Option<u64>) -> Result<usize, String> {
        if self.phase != Phase::Battle || self.format != BattleFormat::Teams { return Err("Сейчас нет командного планирования".into()); }
        if epoch.is_some_and(|epoch| epoch != self.planning_epoch) { return Err("Этот командный ход уже завершён: обновите поле".into()); }
        let index = self.index(id)?;
        let player = &self.players[index];
        if !player.alive || !player.present { return Err("Ваш флот выбыл из боя".into()); }
        if player.team_id != self.current_team_id { return Err("Сейчас ход другой команды".into()); }
        Ok(index)
    }

    /// Commits or replaces one member's order. No shot or payment happens until
    /// every living, present member has committed. Shared funds are reserved
    /// atomically so concurrent requests cannot buy the same points twice.
    pub fn submit_plan(&mut self, id: &str, mut action: Action, epoch: Option<u64>) -> Result<bool, String> {
        let index = self.check_planner(id, epoch)?;
        self.validate_plan_action(id, &action)?;
        let available = self.available_points(index);
        if action.cost() > available {
            return Err(format!("Очки зарезервированы союзниками: нужно {}, доступно {available}", action.cost()));
        }
        action.expected_revision = None;
        self.plans.insert(id.into(), action);
        self.revision += 1;
        let resolve = self.team_ready();
        if resolve { self.resolve_team_plans(); }
        Ok(resolve)
    }

    pub fn cancel_plan(&mut self, id: &str) -> Result<(), String> { self.cancel_plan_at(id, None) }

    pub fn cancel_plan_at(&mut self, id: &str, epoch: Option<u64>) -> Result<(), String> {
        self.check_planner(id, epoch)?;
        if self.plans.remove(id).is_some() { self.revision += 1; }
        Ok(())
    }

    pub(super) fn resolve_team_plans(&mut self) {
        let mut plans = std::mem::take(&mut self.plans);
        let roster: Vec<String> = self.players.iter().filter(|p| plans.contains_key(&p.id))
            .map(|p| p.id.clone()).collect();
        for id in roster {
            let action = plans.remove(&id).expect("planned roster member");
            let weapon = action.weapon;
            let target = action.target_id.clone();
            if self.execute_action(&id, action, false).is_err() {
                // Earlier allied impacts can resolve an entire footprint or
                // eliminate its fleet. A cancelled order spends no charge or
                // points; a partially remaining volley is repriced by execution.
                if let Ok(index) = self.index(&id) { self.players[index].stats.turns += 1; }
                self.event("plan_cancelled", &id, &target, weapon, 0, 0, vec![], vec![],
                    "Цель уже разрешена союзным залпом. Очки и боезапас сохранены".into());
            }
        }
        if !self.finish_team_battle() { self.advance_team(); }
    }

    pub(super) fn finish_team_battle(&mut self) -> bool {
        if self.phase == Phase::Finished { return true; }
        let alive_teams: BTreeSet<_> = self.players.iter().filter(|p| p.alive).filter_map(|p| p.team_id).collect();
        if alive_teams.len() > 1 { return false; }
        self.phase = Phase::Finished;
        self.winner_team_id = alive_teams.first().copied();
        self.winner_id = self.players.iter().find(|p| p.alive && p.team_id == self.winner_team_id).map(|p| p.id.clone());
        self.current_team_id = None;
        self.plans.clear();
        let winner = self.winner_id.clone().unwrap_or_default();
        let message = self.winner_team_id.map(|team| format!("Победа команды {team}. Операция завершена"))
            .unwrap_or_else(|| "Все флоты уничтожены. Ничья".into());
        self.event("victory", &winner, "", Weapon::Pass, 0, 0, vec![], vec![], message);
        true
    }

    pub(super) fn refresh_team_representative(&mut self) {
        if let Some(index) = self.players.iter().position(|p| p.alive && p.present && p.team_id == self.current_team_id) {
            self.turn_index = index;
        }
    }

    pub(super) fn advance_team(&mut self) {
        let team = 3 - self.current_team_id.unwrap_or(2);
        self.current_team_id = Some(team);
        if team == 1 { self.round += 1; }
        self.planning_epoch += 1;
        self.plans.clear();
        self.refresh_team_representative();
    }

    pub(super) fn timeout_team(&mut self) -> Result<(), String> {
        for id in self.required_planners() {
            if self.plans.contains_key(&id) { continue; }
            self.event("timeout", &id, "", Weapon::Pass, 0, 0, vec![], vec![],
                "Время планирования истекло: действие пропущено".into());
            self.plans.insert(id, Action { weapon: Weapon::Pass, target_id: String::new(), x: 0, y: 0,
                expected_revision: None, targets: vec![] });
        }
        self.resolve_team_plans();
        self.revision += 1;
        Ok(())
    }

    pub(super) fn pending_bot_index(&self) -> Option<usize> {
        if self.phase != Phase::Battle { return None; }
        if self.format == BattleFormat::Teams {
            self.players.iter().position(|p| p.bot && p.alive && p.present
                && p.team_id == self.current_team_id && !self.plans.contains_key(&p.id))
        } else {
            self.players.get(self.turn_index).filter(|p| p.bot && p.alive && p.present).map(|_| self.turn_index)
        }
    }

    pub(super) fn planning_view(&self, viewer: Option<&Player>) -> PlanningView {
        let active = self.phase == Phase::Battle && self.format == BattleFormat::Teams;
        let allied = viewer.is_some_and(|p| p.team_id.is_some() && p.team_id == self.current_team_id);
        PlanningView {
            active,
            epoch: self.planning_epoch,
            required: if active { self.required_planners() } else { vec![] },
            submitted: self.plans.keys().cloned().collect(),
            plans: if allied { self.plans.iter().map(|(id, action)| PlannedActionView {
                player_id: id.clone(), action: action.clone(), cost: action.cost(),
            }).collect() } else { vec![] },
        }
    }

    pub(super) fn team_views(&self, viewer: Option<&Player>) -> Vec<TeamView> {
        if self.format != BattleFormat::Teams { return vec![]; }
        (1..=2).map(|id| {
            let visible = viewer.is_some_and(|p| p.team_id == Some(id));
            TeamView {
                id, name: format!("Команда {id}"),
                combat_points: visible.then_some(self.team_points[usize::from(id - 1)]),
                reserved_points: visible.then_some(self.reserved_points(id, None)),
                ready_count: self.players.iter().filter(|p| p.team_id == Some(id) && self.plans.contains_key(&p.id)).count(),
                required_count: self.players.iter().filter(|p| p.team_id == Some(id) && p.alive && p.present).count(),
            }
        }).collect()
    }
}
