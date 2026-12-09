#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod updater;

use eframe::egui::{self, Align, Color32, FontFamily, RichText, Stroke, TextureHandle};
use std::{
    process::{Child, Command},
    sync::mpsc::{self, Receiver, Sender},
    thread,
    time::Duration,
};
use updater::{Event, LocalGame};

const BG: Color32 = Color32::from_rgb(6, 22, 30);
const PANEL: Color32 = Color32::from_rgb(10, 37, 48);
const PANEL_DEEP: Color32 = Color32::from_rgb(9, 29, 39);
const BORDER: Color32 = Color32::from_rgb(51, 91, 100);
const AQUA: Color32 = Color32::from_rgb(97, 229, 196);
const GOLD: Color32 = Color32::from_rgb(222, 194, 135);
const PALE: Color32 = Color32::from_rgb(226, 242, 235);
const MUTED: Color32 = Color32::from_rgb(152, 187, 190);
const RED: Color32 = Color32::from_rgb(245, 139, 128);

#[derive(Copy, Clone, Debug)]
enum Task { Check, Install, Restore }

struct Launcher {
    image: TextureHandle,
    local: LocalGame,
    latest: Option<String>,
    available: bool,
    online: bool,
    busy: bool,
    task: Option<Task>,
    stage: String,
    error: Option<String>,
    progress: f32,
    downloaded: u64,
    total: u64,
    running: Option<Child>,
    sender: Sender<Event>,
    receiver: Receiver<Event>,
}

fn game_icon() -> egui::IconData {
    let source = image::load_from_memory(include_bytes!("../assets/icon.png"))
        .expect("Bundled ABYSS FLEET icon is corrupt")
        .into_rgba8();
    egui::IconData {
        width: source.width(),
        height: source.height(),
        rgba: source.into_raw(),
    }
}

fn install_game_fonts(ctx: &egui::Context) {
    // These are the exact bundled game UI typefaces, not webfonts loaded at runtime.
    let mut fonts = egui::FontDefinitions::default();
    fonts.font_data.insert(
        "fleet-regular".to_owned(),
        egui::FontData::from_static(include_bytes!("../assets/interface-regular.ttf")).into(),
    );
    fonts.font_data.insert(
        "fleet-semibold".to_owned(),
        egui::FontData::from_static(include_bytes!("../assets/interface-semibold.ttf")).into(),
    );
    fonts.families.get_mut(&FontFamily::Proportional)
        .expect("Proportional font")
        .insert(0, "fleet-regular".into());
    fonts.families.get_mut(&FontFamily::Monospace)
        .expect("Monospace font")
        .insert(0, "fleet-regular".into());
    ctx.set_fonts(fonts);

    let mut style = (*ctx.style()).clone();
    style.visuals = egui::Visuals::dark();
    style.visuals.override_text_color = Some(PALE);
    style.visuals.widgets.noninteractive.bg_fill = PANEL;
    style.visuals.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, PALE);
    style.visuals.widgets.inactive.bg_fill = Color32::from_rgb(21, 56, 67);
    style.visuals.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, PALE);
    style.visuals.widgets.hovered.bg_fill = Color32::from_rgb(28, 79, 87);
    style.visuals.widgets.hovered.fg_stroke = Stroke::new(1.0_f32, AQUA);
    style.visuals.widgets.active.bg_fill = Color32::from_rgb(32, 99, 99);
    style.visuals.selection.bg_fill = Color32::from_rgb(26, 107, 96);
    style.spacing.item_spacing = egui::vec2(10.0, 10.0);
    ctx.set_style(style);
}

fn action_button(
    ui: &mut egui::Ui, caption: &str, width: f32, enabled: bool, primary: bool,
) -> bool {
    let button = egui::Button::new(
        RichText::new(caption).size(16.0).strong()
            .color(if primary { BG } else { PALE }),
    )
    .fill(if primary { AQUA } else { Color32::from_rgb(24, 67, 75) })
    .stroke(Stroke::new(1.0_f32, if primary { AQUA } else { BORDER }))
    .corner_radius(6)
    .min_size(egui::vec2(width.max(80.0), 47.0));
    ui.add_enabled(enabled, button).clicked()
}

fn label_value(ui: &mut egui::Ui, label: &str, value: &str) {
    ui.label(RichText::new(label).size(12.0).color(MUTED));
    ui.label(RichText::new(value).size(20.0).color(PALE).strong());
    ui.add_space(12.0);
}

impl Launcher {
    fn new(cc: &eframe::CreationContext<'_>) -> Self {
        install_game_fonts(&cc.egui_ctx);
        let img = game_icon();
        let texture = cc.egui_ctx.load_texture(
            "official-abyss-fleet-game-icon",
            egui::ColorImage::from_rgba_unmultiplied(
                [img.width as usize, img.height as usize], &img.rgba,
            ),
            egui::TextureOptions::LINEAR,
        );
        let (sender, receiver) = mpsc::channel();
        let mut this = Self {
            image: texture,
            local: updater::local_game(),
            latest: None,
            available: false,
            online: false,
            busy: false,
            task: None,
            stage: "Готово к проверке обновлений".into(),
            error: None,
            progress: 0.0,
            downloaded: 0,
            total: 0,
            running: None,
            sender,
            receiver,
        };
        this.begin(Task::Check);
        this
    }

    fn begin(&mut self, task: Task) {
        if self.busy || (!matches!(task, Task::Check) && self.is_running()) { return; }
        self.busy = true;
        self.task = Some(task);
        self.error = None;
        self.progress = 0.0;
        self.downloaded = 0;
        self.total = 0;
        self.stage = match task {
            Task::Check => "Проверка GitHub Releases",
            Task::Install => "Начинаем загрузку",
            Task::Restore => "Восстанавливаем предыдущую версию",
        }.into();
        let tx = self.sender.clone();
        thread::spawn(move || {
            let result = match task {
                Task::Check => updater::check_for_updates().map(|(latest, update_available)| {
                    Event::Checked { latest, update_available }
                }),
                Task::Install => updater::install_latest(&tx).map(Event::Finished),
                Task::Restore => updater::restore_previous().map(Event::Finished),
            };
            let event = result.unwrap_or_else(Event::Failed);
            let _ = tx.send(event);
        });
    }

    fn is_running(&mut self) -> bool {
        if let Some(ref mut child) = self.running {
            match child.try_wait() {
                Ok(None) => return true,
                Ok(Some(_)) => self.running = None,
                Err(e) => {
                    self.error = Some(format!("Проверка процесса: {e}"));
                    return true;
                }
            }
        }
        false
    }

    fn process_events(&mut self) {
        while let Ok(event) = self.receiver.try_recv() {
            match event {
                Event::Progress { stage, percent, downloaded, total } => {
                    self.progress = percent;
                    self.stage = stage;
                    self.downloaded = downloaded;
                    self.total = total;
                }
                Event::Checked { latest, update_available } => {
                    self.latest = Some(latest);
                    self.available = update_available;
                    self.online = true;
                    self.busy = false;
                    self.task = None;
                    self.stage = if self.available {
                        "Доступно обновление игры".to_owned()
                    } else {
                        "Игра обновлена до последней версии".to_owned()
                    };
                }
                Event::Finished(version) => {
                    self.local = updater::local_game();
                    self.busy = false;
                    self.task = None;
                    self.error = None;
                    self.stage = format!("Готово: {version}");
                    self.available = self.latest.as_ref()
                        .map(|latest| self.local.version.as_deref()
                            .map(|local| updater::is_newer(latest, local)).unwrap_or(true))
                        .unwrap_or(false);
                    self.progress = 100.0;
                }
                Event::Failed(error) => {
                    self.busy = false;
                    self.task = None;
                    self.stage = "Операция завершилась с ошибкой".into();
                    self.error = Some(error);
                    self.local = updater::local_game();
                }
            }
        }
    }

    fn launch_game(&mut self) {
        if matches!(self.task, Some(Task::Install | Task::Restore)) || self.is_running() { return; }
        self.error = None;
        match updater::game_path() {
            Ok(path) => {
                let folder = path.parent().expect("Game EXE must have a parent");
                match Command::new(&path).current_dir(folder).spawn() {
                    Ok(child) => {
                        self.running = Some(child);
                        self.stage = "Игра запущена".into();
                    }
                    Err(e) => self.error = Some(format!("Не удалось запустить игру: {e}")),
                }
            }
            Err(e) => self.error = Some(e),
        }
    }

    fn header(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.image((self.image.id(), egui::vec2(51.0, 51.0)));
            ui.vertical(|ui| {
                ui.label(RichText::new("ABYSS FLEET").size(27.0).strong().color(PALE));
                ui.label(
                    RichText::new("КОМАНДНЫЙ ЦЕНТР")
                        .size(12.0).color(AQUA),
                );
            });
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                ui.vertical(|ui| {
                    ui.label(RichText::new(concat!("LAUNCHER v",env!("CARGO_PKG_VERSION"))).color(GOLD).size(13.0));
                    ui.label(
                        RichText::new(if self.online { "● GitHub доступен" } else { "● Локальный режим" })
                            .color(if self.online { AQUA } else { MUTED }).size(12.0),
                    );
                });
            });
        });
    }

    fn hero(&mut self, ui: &mut egui::Ui, width: f32, running: bool) {
        egui::Frame::new()
            .fill(PANEL)
            .stroke(Stroke::new(1.0_f32, BORDER))
            .inner_margin(18)
            .corner_radius(8)
            .show(ui, |ui| {
                ui.set_width(width - 36.0);
                ui.heading("ABYSS FLEET");
                ui.add_space(6.0);
                ui.label("Папка игры");
                ui.label(updater::install_root().join("current").display().to_string());
                if ui.add_enabled(!self.busy && !running,egui::Button::new("Выбрать папку…")).clicked() {
                    if let Some(parent)=rfd::FileDialog::new().set_title("Где установить ABYSS FLEET?").pick_folder() {
                        match updater::select_parent(&parent) {
                            Ok(()) => { self.local=updater::local_game(); self.begin(Task::Check); }
                            Err(error) => self.error=Some(error),
                        }
                    }
                }
                ui.label(RichText::new("При смене папки прежняя копия сохраняется.").size(12.0).color(MUTED));
                ui.add_space(18.0);
                ui.horizontal(|ui| {
                    let space = ui.available_width();
                    let play_enabled = !matches!(self.task, Some(Task::Install | Task::Restore))
                        && !running && self.local.version.is_some();
                    let play_caption = if running { "ИГРА ЗАПУЩЕНА" }
                        else if self.local.version.is_none() { "НЕ УСТАНОВЛЕНА" }
                        else { "▶ ИГРАТЬ" };
                    if action_button(ui, play_caption, space * 0.56, play_enabled, true) {
                        self.launch_game();
                    }
                    let can_update = !self.busy && !running &&
                        (self.local.version.is_none() || self.available);
                    let update_caption = if self.local.version.is_none() {
                        "УСТАНОВИТЬ"
                    } else if self.available {
                        "ОБНОВИТЬ"
                    } else {
                        "АКТУАЛЬНО"
                    };
                    if action_button(ui, update_caption, space * 0.37, can_update, false) {
                        self.begin(Task::Install);
                    }
                });
            });
    }

    fn status(&mut self, ui: &mut egui::Ui, width: f32, running: bool) {
        egui::Frame::new()
            .fill(PANEL_DEEP)
            .stroke(Stroke::new(1.0_f32, BORDER))
            .inner_margin(20)
            .corner_radius(8)
            .show(ui, |ui| {
                ui.set_width(width - 40.0);
                ui.label(RichText::new("СОСТОЯНИЕ СИСТЕМЫ").size(12.0).color(GOLD));
                ui.add_space(6.0);
                ui.label(RichText::new("СТАТУС ИГРЫ").size(25.0).strong().color(PALE));
                ui.add_space(12.0);

                label_value(ui, "УСТАНОВЛЕНО", self.local.version.as_deref().unwrap_or("Нет"));
                label_value(ui, "ПОСЛЕДНИЙ РЕЛИЗ", self.latest.as_deref().unwrap_or("Неизвестно"));

                ui.separator();
                ui.label(RichText::new(&self.stage).color(AQUA).size(14.0));
                if matches!(self.task, Some(Task::Install)) {
                ui.add(
                    egui::ProgressBar::new((self.progress / 100.0).clamp(0.0, 1.0))
                        .desired_width(ui.available_width())
                        .fill(AQUA)
                        .show_percentage(),
                );
                if self.total > 0 {
                    ui.label(
                        RichText::new(format!(
                            "{:.1} / {:.1} МБ", self.downloaded as f64 / 1_048_576.0,
                            self.total as f64 / 1_048_576.0,
                        )).color(MUTED).size(11.0),
                    );
                }
                }
                ui.add_space(8.0);
                if ui.add_enabled(
                    !self.busy,
                    egui::Button::new(RichText::new("↻  ПРОВЕРИТЬ ОБНОВЛЕНИЯ").color(PALE).size(14.0))
                        .fill(Color32::from_rgb(22, 60, 71))
                        .min_size(egui::vec2(ui.available_width(), 37.0)),
                ).clicked() {
                    self.begin(Task::Check);
                }
                let can_restore = !self.busy && !running && self.local.backup_version.is_some();
                if ui.add_enabled(
                    can_restore,
                    egui::Button::new(RichText::new("↶  ВЕРНУТЬ ПРОШЛУЮ ВЕРСИЮ").color(PALE).size(13.0))
                        .fill(Color32::from_rgb(22, 60, 71))
                        .min_size(egui::vec2(ui.available_width(), 37.0)),
                ).clicked() {
                    self.begin(Task::Restore);
                }

                if let Some(error) = &self.error {
                    ui.add_space(4.0);
                    ui.colored_label(RED, error);
                } else {
                    ui.add_space(4.0);
                    ui.label(
                        RichText::new("Игру можно запустить без доступа к GitHub.")
                            .size(12.0).color(MUTED),
                    );
                }
            });
    }
}

impl eframe::App for Launcher {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.process_events();
        let running = self.is_running();
        egui::TopBottomPanel::top("top")
            .frame(egui::Frame::new().fill(BG).inner_margin(egui::Margin::symmetric(24, 15)))
            .show(ctx, |ui| self.header(ui));
        egui::TopBottomPanel::bottom("bottom")
            .frame(egui::Frame::new().fill(BG).inner_margin(egui::Margin::symmetric(24, 10)))
            .show(ctx, |ui| {
                ui.separator();
                ui.horizontal(|ui| {
                    ui.label(RichText::new("ABYSS FLEET • WINDOWS").color(MUTED).size(11.0));
                    ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                        ui.hyperlink_to("Проект на GitHub", "https://github.com/Lun4stra/ABYSS-FLEET");
                    });
                });
            });
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(BG).inner_margin(egui::Margin::symmetric(24, 18)))
            .show(ctx, |ui| {
                let gap = 18.0;
                let available = ui.available_size();
                let left = ((available.x - gap) * 0.56).max(340.0);
                let right = (available.x - left - gap).max(300.0);
                ui.horizontal(|ui| {
                    ui.allocate_ui_with_layout(
                        egui::vec2(left, available.y), egui::Layout::top_down(Align::Min),
                        |ui| self.hero(ui, left, running),
                    );
                    ui.add_space(gap);
                    ui.allocate_ui_with_layout(
                        egui::vec2(right, available.y), egui::Layout::top_down(Align::Min),
                        |ui| self.status(ui, right, running),
                    );
                });
            });
        ctx.request_repaint_after(Duration::from_millis(if self.busy { 100 } else { 350 }));
    }
}

fn main() -> eframe::Result<()> {
    let viewport = egui::ViewportBuilder::default()
        .with_title("ABYSS FLEET - Launcher")
        .with_inner_size([1060.0, 690.0])
        .with_min_inner_size([900.0, 630.0])
        .with_icon(game_icon());
    let opts = eframe::NativeOptions {
        viewport,
        ..Default::default()
    };
    eframe::run_native("ABYSS FLEET - Launcher", opts, Box::new(|cc| {
        Ok(Box::new(Launcher::new(cc)))
    }))
}
