// -*- coding: utf-8 -*-
#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]
//! Helix Control — пульт бота в духе диспетчера задач.
mod api;
mod theme;

use api::{ChatInfo, Client, Snapshot};
use arboard::Clipboard;
use eframe::egui::{
    self, Align, Align2, Color32, CornerRadius, FontId, Layout, RichText, Sense, Stroke, Vec2,
};
use std::path::PathBuf;
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use theme::*;

enum Msg {
    Snapshot(Result<Snapshot, String>),
    Action(Result<String, String>),
    Chats(Result<Vec<ChatInfo>, String>),
    Say(Result<String, String>),
}

#[derive(PartialEq, Clone, Copy)]
enum Tab {
    Overview,
    Services,
    Fun,
    Log,
}

fn stamp() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|value| value.as_secs())
        .unwrap_or(0);
    let hours = (secs / 3600 + 3) % 24;
    let minutes = (secs / 60) % 60;
    let seconds = secs % 60;
    format!("{hours:02}:{minutes:02}:{seconds:02}")
}

fn paste_into(target: &mut String) {
    if let Ok(mut clipboard) = Clipboard::new() {
        if let Ok(text) = clipboard.get_text() {
            target.push_str(text.trim());
        }
    }
}

fn tray_image() -> tray_icon::Icon {
    const SIZE: u32 = 32;
    let mut rgba = vec![0u8; (SIZE * SIZE * 4) as usize];
    let center = (SIZE as f32 - 1.0) / 2.0;
    for y in 0..SIZE {
        for x in 0..SIZE {
            let dx = (x as f32 - center).abs();
            let dy = (y as f32 - center).abs();
            if dx + dy < 13.0 {
                let index = ((y * SIZE + x) * 4) as usize;
                rgba[index] = 0x4c;
                rgba[index + 1] = 0xc2;
                rgba[index + 2] = 0xff;
                rgba[index + 3] = 255;
            }
        }
    }
    tray_icon::Icon::from_rgba(rgba, SIZE, SIZE).expect("иконка трея")
}

#[cfg(target_os = "windows")]
fn start_tray(ctx: egui::Context) -> Option<tray_icon::TrayIcon> {
    use muda::{Menu, MenuEvent, MenuItem, PredefinedMenuItem};

    let menu = Menu::new();
    let open_item = MenuItem::new("Открыть пульт", true, None);
    let quit_item = MenuItem::new("Выход", true, None);
    menu.append_items(&[&open_item, &PredefinedMenuItem::separator(), &quit_item])
        .ok()?;
    let open_id = open_item.id().clone();
    let quit_id = quit_item.id().clone();
    let menu_ctx = ctx.clone();
    MenuEvent::set_event_handler(Some(move |event: MenuEvent| {
        if event.id == open_id {
            menu_ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
            menu_ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
            menu_ctx.request_repaint();
        } else if event.id == quit_id {
            std::process::exit(0);
        }
    }));

    let click_ctx = ctx.clone();
    tray_icon::TrayIconEvent::set_event_handler(Some(move |event| {
        if matches!(event, tray_icon::TrayIconEvent::DoubleClick { .. }) {
            click_ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
            click_ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
            click_ctx.request_repaint();
        }
    }));

    tray_icon::TrayIconBuilder::new()
        .with_menu(Box::new(menu))
        .with_tooltip("Helix Control")
        .with_icon(tray_image())
        .build()
        .ok()
}

struct App {
    host: String,
    token: String,
    client: Arc<Mutex<Client>>,
    snapshot: Option<Snapshot>,
    error: Option<String>,
    cpu_history: Vec<f32>,
    ram_history: Vec<f32>,
    tab: Tab,
    settings_open: bool,
    busy: Option<&'static str>,
    toast: Option<(String, bool, Instant)>,
    was_healthy: bool,
    sender: Sender<Msg>,
    receiver: Receiver<Msg>,
    config: PathBuf,
    chat_id: String,
    fun_text: String,
    console: Vec<(String, String, bool)>,
    chats: Vec<ChatInfo>,
    send_armed: Option<Instant>,
    tray: Option<tray_icon::TrayIcon>,
}

fn config_path() -> PathBuf {
    let base = std::env::var("APPDATA")
        .or_else(|_| std::env::var("HOME"))
        .unwrap_or_else(|_| ".".to_string());
    PathBuf::from(base).join("helix_control_rust.json")
}

impl App {
    fn new(cc: &eframe::CreationContext<'_>) -> Self {
        theme::apply(&cc.egui_ctx);
        let config = config_path();
        let saved: serde_json::Value = std::fs::read_to_string(&config)
            .ok()
            .and_then(|text| serde_json::from_str(&text).ok())
            .unwrap_or(serde_json::Value::Null);
        let host = saved
            .get("host")
            .and_then(|value| value.as_str())
            .unwrap_or("https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev")
            .to_string();
        let token = saved
            .get("token")
            .and_then(|value| value.as_str())
            .unwrap_or_default()
            .to_string();
        let chat_id = saved
            .get("chat_id")
            .and_then(|value| value.as_str())
            .unwrap_or_default()
            .to_string();

        let token_is_empty = token.is_empty();
        let client = Arc::new(Mutex::new(Client::new(&host, &token)));
        let (sender, receiver) = channel();
        #[cfg(target_os = "windows")]
        let tray = start_tray(cc.egui_ctx.clone());
        #[cfg(not(target_os = "windows"))]
        let tray: Option<tray_icon::TrayIcon> = None;

        let worker_client = Arc::clone(&client);
        let worker_sender = sender.clone();
        let ctx = cc.egui_ctx.clone();
        std::thread::spawn(move || loop {
            let result = {
                let guard = worker_client.lock().unwrap();
                guard.snapshot()
            };
            if worker_sender.send(Msg::Snapshot(result)).is_err() {
                break;
            }
            ctx.request_repaint();
            std::thread::sleep(Duration::from_secs(3));
        });

        Self {
            host,
            token,
            client,
            snapshot: None,
            error: None,
            cpu_history: Vec::new(),
            ram_history: Vec::new(),
            tab: Tab::Overview,
            settings_open: token_is_empty,
            busy: None,
            toast: None,
            was_healthy: true,
            sender,
            receiver,
            config,
            chat_id,
            fun_text: String::new(),
            console: Vec::new(),
            chats: Vec::new(),
            send_armed: None,
            tray,
        }
    }

    fn load_chats(&mut self) {
        let client = Arc::clone(&self.client);
        let sender = self.sender.clone();
        std::thread::spawn(move || {
            let result = {
                let guard = client.lock().unwrap();
                guard.chats()
            };
            let _ = sender.send(Msg::Chats(result));
        });
    }

    fn send_as_bot(&mut self) {
        let text = self.fun_text.trim().to_string();
        let chat_id = self.chat_id.trim().to_string();
        if text.is_empty() {
            self.console
                .push((stamp(), "нечего отправлять".into(), false));
            return;
        }
        if chat_id.is_empty() {
            self.console
                .push((stamp(), "сначала укажи чат".into(), false));
            return;
        }
        self.send_armed = None;
        self.console
            .push((stamp(), format!("→ {chat_id}: {text}"), true));
        self.busy = Some("say");
        let client = Arc::clone(&self.client);
        let sender = self.sender.clone();
        std::thread::spawn(move || {
            let result = {
                let guard = client.lock().unwrap();
                guard.say(&chat_id, &text)
            };
            let _ = sender.send(Msg::Say(result));
        });
        self.fun_text.clear();
    }

    fn save_config(&self) {
        let body = serde_json::json!({
            "host": self.host,
            "token": self.token,
            "chat_id": self.chat_id,
        });
        let _ = std::fs::write(&self.config, body.to_string());
    }

    fn connect(&mut self) {
        *self.client.lock().unwrap() = Client::new(&self.host, &self.token);
        self.save_config();
        self.settings_open = false;
        self.toast = Some(("Подключаюсь…".into(), true, Instant::now()));
    }

    fn run_action(&mut self, action: &'static str, title: &str) {
        let client = Arc::clone(&self.client);
        let sender = self.sender.clone();
        let label = title.to_string();
        self.busy = Some(action);
        std::thread::spawn(move || {
            let result = {
                let guard = client.lock().unwrap();
                guard.action(action)
            };
            // Полный перезапуск гасит и сам API: обрыв связи здесь ожидаем.
            let result = if action == "full" { result.or(Ok(())) } else { result };
            let _ = sender.send(Msg::Action(result.map(|_| label)));
        });
    }

    fn pump(&mut self) {
        while let Ok(message) = self.receiver.try_recv() {
            match message {
                Msg::Snapshot(Ok(snapshot)) => {
                    self.cpu_history.push(snapshot.stats.cpu as f32);
                    self.ram_history.push(snapshot.stats.ram_pct as f32);
                    if self.cpu_history.len() > 120 {
                        self.cpu_history.remove(0);
                        self.ram_history.remove(0);
                    }
                    let healthy = snapshot.status.healthy;
                    if self.was_healthy && !healthy {
                        self.toast =
                            Some(("Бот упал: часть сервисов не работает".into(), false, Instant::now()));
                    } else if !self.was_healthy && healthy {
                        self.toast = Some(("Бот снова работает".into(), true, Instant::now()));
                    }
                    self.was_healthy = healthy;
                    self.snapshot = Some(snapshot);
                    self.error = None;
                }
                Msg::Snapshot(Err(problem)) => self.error = Some(problem),
                Msg::Action(Ok(label)) => {
                    self.busy = None;
                    // Осознанная остановка не должна выглядеть как падение.
                    if label == "Выключение" {
                        self.was_healthy = false;
                    }
                    self.toast = Some((format!("{label}: готово"), true, Instant::now()));
                }
                Msg::Action(Err(problem)) => {
                    self.busy = None;
                    self.toast = Some((format!("Не вышло: {problem}"), false, Instant::now()));
                }
                Msg::Chats(Ok(chats)) => {
                    let count = chats.len();
                    self.chats = chats;
                    self.console
                        .push((stamp(), format!("чатов в списке: {count}"), true));
                }
                Msg::Chats(Err(problem)) => self
                    .console
                    .push((stamp(), format!("чаты не пришли: {problem}"), false)),
                Msg::Say(Ok(report)) => {
                    self.busy = None;
                    self.console.push((stamp(), report, true));
                }
                Msg::Say(Err(problem)) => {
                    self.busy = None;
                    self.console
                        .push((stamp(), format!("не ушло: {problem}"), false));
                }
            }
        }
    }
}

fn dot(painter: &egui::Painter, center: egui::Pos2, color: Color32) {
    painter.circle_filled(center, 7.0, color.gamma_multiply(0.16));
    painter.circle_filled(center, 3.8, color);
}

fn sparkline(ui: &mut egui::Ui, values: &[f32], color: Color32, height: f32) {
    let (rect, _) = ui.allocate_exact_size(Vec2::new(ui.available_width(), height), Sense::hover());
    if values.len() < 2 {
        return;
    }
    let painter = ui.painter_at(rect);
    let top = 100.0_f32;
    let step = rect.width() / (values.len() - 1) as f32;
    let points: Vec<egui::Pos2> = values
        .iter()
        .enumerate()
        .map(|(index, value)| {
            let x = rect.left() + step * index as f32;
            let y = rect.bottom() - (value / top).clamp(0.0, 1.0) * rect.height();
            egui::pos2(x, y)
        })
        .collect();
    for pair in points.windows(2) {
        painter.add(egui::Shape::convex_polygon(
            vec![
                pair[0],
                pair[1],
                egui::pos2(pair[1].x, rect.bottom()),
                egui::pos2(pair[0].x, rect.bottom()),
            ],
            color.gamma_multiply(0.14),
            Stroke::NONE,
        ));
    }
    painter.add(egui::Shape::line(points, Stroke::new(1.6, color)));
}

fn chart(ui: &mut egui::Ui, cpu: &[f32], ram: &[f32], height: f32) {
    let (rect, _) = ui.allocate_exact_size(Vec2::new(ui.available_width(), height), Sense::hover());
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, CornerRadius::same(8), Color32::from_rgb(0x1c, 0x1c, 0x1c));

    for step in 1..4 {
        let y = rect.top() + rect.height() * step as f32 / 4.0;
        painter.line_segment(
            [egui::pos2(rect.left(), y), egui::pos2(rect.right(), y)],
            Stroke::new(1.0, Color32::from_rgb(0x2a, 0x2a, 0x2a)),
        );
        painter.text(
            egui::pos2(rect.left() + 6.0, y),
            Align2::LEFT_CENTER,
            format!("{}%", 100 - step * 25),
            FontId::proportional(9.0),
            Color32::from_rgb(0x4a, 0x4a, 0x4a),
        );
    }
    for step in 1..6 {
        let x = rect.left() + rect.width() * step as f32 / 6.0;
        painter.line_segment(
            [egui::pos2(x, rect.top()), egui::pos2(x, rect.bottom())],
            Stroke::new(1.0, Color32::from_rgb(0x26, 0x26, 0x26)),
        );
    }

    let draw = |values: &[f32], color: Color32| {
        if values.len() < 2 {
            return;
        }
        let step = rect.width() / 119.0;
        let offset = rect.width() - step * (values.len() - 1) as f32;
        let points: Vec<egui::Pos2> = values
            .iter()
            .enumerate()
            .map(|(index, value)| {
                let x = rect.left() + offset + step * index as f32;
                let y = rect.bottom()
                    - (value / 100.0).clamp(0.0, 1.0) * (rect.height() - 6.0)
                    - 3.0;
                egui::pos2(x, y)
            })
            .collect();
        for pair in points.windows(2) {
            painter.add(egui::Shape::convex_polygon(
                vec![
                    pair[0],
                    pair[1],
                    egui::pos2(pair[1].x, rect.bottom()),
                    egui::pos2(pair[0].x, rect.bottom()),
                ],
                color.gamma_multiply(0.12),
                Stroke::NONE,
            ));
        }
        painter.add(egui::Shape::line(points, Stroke::new(1.8, color)));
    };

    draw(ram, RAM);
    draw(cpu, ACCENT);
}

impl eframe::App for App {
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        [
            BG.r() as f32 / 255.0,
            BG.g() as f32 / 255.0,
            BG.b() as f32 / 255.0,
            1.0,
        ]
    }

    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.pump();

        // Крестик сворачивает пульт в трей, а не убивает его.
        if self.tray.is_some() && ui.ctx().input(|input| input.viewport().close_requested()) {
            ui.ctx()
                .send_viewport_cmd(egui::ViewportCommand::CancelClose);
            ui.ctx()
                .send_viewport_cmd(egui::ViewportCommand::Visible(false));
        }
        ui.ctx().request_repaint_after(Duration::from_millis(500));

        egui::Panel::left("rail")
            .exact_size(198.0)
            .resizable(false)
            .frame(
                egui::Frame::new()
                    .fill(PANEL)
                    .inner_margin(egui::Margin::symmetric(14, 18)),
            )
            .show(ui, |ui| {
                ui.label(RichText::new("HELIX").size(19.0).strong().color(TEXT));
                ui.label(RichText::new("пульт управления").size(10.5).color(FAINT));
                ui.add_space(18.0);

                for (tab, title) in [
                    (Tab::Overview, "Обзор"),
                    (Tab::Services, "Сервисы"),
                    (Tab::Fun, "Приколы"),
                    (Tab::Log, "Журнал"),
                ] {
                    let selected = self.tab == tab;
                    let (rect, response) = ui
                        .allocate_exact_size(Vec2::new(ui.available_width(), 34.0), Sense::click());
                    if selected {
                        ui.painter().rect_filled(rect, CornerRadius::same(7), PANEL_HI);
                        ui.painter().rect_filled(
                            egui::Rect::from_min_size(rect.min, Vec2::new(3.0, rect.height())),
                            CornerRadius::same(2),
                            ACCENT,
                        );
                    } else if response.hovered() {
                        ui.painter().rect_filled(
                            rect,
                            CornerRadius::same(7),
                            Color32::from_rgb(0x26, 0x26, 0x26),
                        );
                    }
                    ui.painter().text(
                        egui::pos2(rect.left() + 14.0, rect.center().y),
                        Align2::LEFT_CENTER,
                        title,
                        FontId::proportional(13.0),
                        if selected { TEXT } else { MUTED },
                    );
                    if response.clicked() {
                        self.tab = tab;
                    }
                }

                ui.add_space((ui.available_height() - 176.0).max(0.0));
                ui.separator();
                ui.add_space(8.0);
                let (bot_alive, autostart, errors) = match (&self.snapshot, &self.error) {
                    (Some(snapshot), None) => (
                        snapshot
                            .status
                            .alive
                            .iter()
                            .any(|(name, alive)| name == "bot" && *alive),
                        !snapshot.status.paused,
                        snapshot.status.errors,
                    ),
                    _ => (false, false, 0),
                };
                ui.label(
                    RichText::new(if bot_alive { "бот работает" } else { "бот стоит" })
                        .size(11.5)
                        .color(if bot_alive { OK } else { BAD }),
                );
                ui.label(
                    RichText::new(format!(
                        "автовключение {}",
                        if autostart { "вкл" } else { "выкл" }
                    ))
                    .size(11.0)
                    .color(if autostart { MUTED } else { FAINT }),
                );
                ui.label(
                    RichText::new(format!("ошибок {errors}"))
                        .size(11.0)
                        .color(if errors > 0 { WARN } else { FAINT }),
                );
                ui.add_space(6.0);

                let online = self.snapshot.is_some() && self.error.is_none();
                let (rect, _) =
                    ui.allocate_exact_size(Vec2::new(ui.available_width(), 40.0), Sense::hover());
                dot(
                    &ui.painter().clone(),
                    egui::pos2(rect.left() + 6.0, rect.center().y - 6.0),
                    if online { OK } else { BAD },
                );
                ui.painter().text(
                    egui::pos2(rect.left() + 18.0, rect.center().y - 8.0),
                    Align2::LEFT_CENTER,
                    if online { "на связи" } else { "нет связи" },
                    FontId::proportional(12.0),
                    TEXT,
                );
                let short: String = self
                    .host
                    .replace("https://", "")
                    .replace("http://", "")
                    .chars()
                    .take(22)
                    .collect();
                ui.painter().text(
                    egui::pos2(rect.left() + 18.0, rect.center().y + 8.0),
                    Align2::LEFT_CENTER,
                    short,
                    FontId::proportional(10.0),
                    FAINT,
                );
            });

        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(BG)
                    .inner_margin(egui::Margin::symmetric(20, 16)),
            )
            .show(ui, |ui| {
                egui::ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
                ui.horizontal(|ui| {
                    let title = match self.tab {
                        Tab::Overview => "Обзор",
                        Tab::Services => "Сервисы",
                        Tab::Fun => "Приколы",
                        Tab::Log => "Журнал",
                    };
                    ui.label(RichText::new(title).size(20.0).strong().color(TEXT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui.button("Настройки").clicked() {
                            self.settings_open = !self.settings_open;
                        }
                        if let Some(snapshot) = &self.snapshot {
                            let age = snapshot.status.last_update_age.unwrap_or(-1);
                            let color = if age >= 0 && age < 90 { MUTED } else { WARN };
                            ui.label(
                                RichText::new(format!("апдейт {age} с назад"))
                                    .size(11.5)
                                    .color(color),
                            );
                        }
                    });
                });
                ui.add_space(6.0);

                if self.settings_open {
                    card(ui, |ui| {
                        ui.label(RichText::new("ПОДКЛЮЧЕНИЕ").size(10.0).color(FAINT));
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("Адрес").color(MUTED));
                            let field = ui.add(
                                egui::TextEdit::singleline(&mut self.host)
                                    .desired_width((ui.available_width() - 170.0).max(120.0))
                                    .hint_text("https://…"),
                            );
                            let hotkey = field.has_focus()
                                && ui.input(|input| {
                                    input.key_pressed(egui::Key::V) && input.modifiers.command
                                });
                            if ui.button("Вставить").clicked() || hotkey {
                                paste_into(&mut self.host);
                            }
                        });
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("Ключ").color(MUTED));
                            let field = ui.add(
                                egui::TextEdit::singleline(&mut self.token)
                                    .desired_width((ui.available_width() - 170.0).max(120.0))
                                    .password(false)
                                    .hint_text("ключ из .env"),
                            );
                            let hotkey = field.has_focus()
                                && ui.input(|input| {
                                    input.key_pressed(egui::Key::V) && input.modifiers.command
                                });
                            if ui.button("Вставить").clicked() || hotkey {
                                paste_into(&mut self.token);
                            }
                        });
                        ui.horizontal(|ui| {
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new("Подключить").color(Color32::BLACK),
                                    )
                                    .fill(ACCENT)
                                    .corner_radius(7),
                                )
                                .clicked()
                            {
                                self.connect();
                            }
                            ui.label(
                                RichText::new("адрес и ключ запоминаются на этом компьютере")
                                    .size(10.5)
                                    .color(FAINT),
                            );
                        });
                    });
                    ui.add_space(4.0);
                }

                let stats = self.snapshot.as_ref().map(|snapshot| snapshot.stats.clone());
                let status = self.snapshot.as_ref().map(|snapshot| snapshot.status.clone());

                match self.tab {
                    Tab::Overview => {
                        let cpu_history = self.cpu_history.clone();
                        let ram_history = self.ram_history.clone();
                        ui.columns(4, |columns| {
                            let (cpu, cores, load) = stats
                                .as_ref()
                                .map(|s| (s.cpu, s.cores, s.load))
                                .unwrap_or((0.0, 0, [0.0; 3]));
                            metric_card(
                                &mut columns[0],
                                "ЦП",
                                &format!("{cpu:.1}%"),
                                &format!("{cores} ядра · нагрузка {:.2}", load[0]),
                                ACCENT,
                                &cpu_history,
                            );
                            let (ram, used, total) = stats
                                .as_ref()
                                .map(|s| (s.ram_pct, s.ram_used, s.ram_total))
                                .unwrap_or((0.0, 0, 0));
                            metric_card(
                                &mut columns[1],
                                "ПАМЯТЬ",
                                &format!("{ram:.0}%"),
                                &format!("{used} из {total} МБ"),
                                RAM,
                                &ram_history,
                            );
                            let (disk_pct, disk_used, disk_total) = stats
                                .as_ref()
                                .map(|s| (s.disk_pct, s.disk_used, s.disk_total))
                                .unwrap_or((0.0, 0.0, 0.0));
                            metric_card(
                                &mut columns[2],
                                "ДИСК",
                                &format!("{disk_pct:.1}%"),
                                &format!("{disk_used:.1} из {disk_total:.0} ГБ"),
                                WARN,
                                &[],
                            );
                            let temp_text = stats
                                .as_ref()
                                .and_then(|s| s.temp)
                                .map(|value| format!("{value:.0}°"))
                                .unwrap_or_else(|| "—".into());
                            metric_card(&mut columns[3], "ТЕМПЕРАТУРА", &temp_text, "датчик хоста", OK, &[]);
                        });

                        ui.add_space(4.0);
                        card(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(RichText::new("НАГРУЗКА").size(10.0).color(FAINT));
                                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                    ui.label(RichText::new("память").size(10.5).color(RAM));
                                    ui.label(RichText::new("ЦП").size(10.5).color(ACCENT));
                                });
                            });
                            ui.add_space(6.0);
                            chart(ui, &cpu_history, &ram_history, 150.0);
                        });

                        ui.add_space(4.0);
                        card(ui, |ui| {
                            ui.horizontal(|ui| {
                                let button_width = (ui.available_width() - 22.0) / 3.0;
                                let busy = self.busy;
                                if action_button(ui, button_width, "ЗАПУСТИТЬ", OK, busy == Some("start")) {
                                    self.run_action("start", "Запуск");
                                }
                                if action_button(ui, button_width, "ВЫКЛЮЧИТЬ", DANGER_FILL, busy == Some("stop")) {
                                    self.run_action("stop", "Выключение");
                                }
                                if action_button(ui, button_width, "РЕСТАРТ", PANEL_HI, busy == Some("restart")) {
                                    self.run_action("restart", "Рестарт");
                                }
                            });
                            ui.add_space(6.0);
                            let full_width = ui.available_width();
                            if action_button(
                                ui,
                                full_width,
                                "ПОЛНОЕ ПОДКЛЮЧЕНИЕ: ПОДНЯТЬ ВСЕ СЕРВИСЫ",
                                PANEL_HI,
                                self.busy == Some("full"),
                            ) {
                                self.run_action("full", "Полное подключение");
                            }
                            ui.add_space(6.0);
                            let autostart = status.as_ref().map(|s| !s.paused).unwrap_or(false);
                            ui.horizontal(|ui| {
                                let mut value = autostart;
                                if ui.checkbox(&mut value, "").changed() {
                                    if value {
                                        self.run_action("autostart_on", "Автовключение включено");
                                    } else {
                                        self.run_action("autostart_off", "Автовключение выключено");
                                    }
                                }
                                ui.label(
                                    RichText::new("Автовключение после падения")
                                        .size(12.5)
                                        .color(if autostart { OK } else { MUTED }),
                                );
                            });
                        });

                        ui.add_space(4.0);
                        card(ui, |ui| {
                            ui.label(RichText::new("СЕРВИСЫ").size(10.0).color(FAINT));
                            ui.add_space(6.0);
                            ui.horizontal_wrapped(|ui| {
                                if let Some(status) = &status {
                                    for (name, alive) in &status.alive {
                                        let pid = status
                                            .pids
                                            .iter()
                                            .find(|(service, _)| service == name)
                                            .and_then(|(_, pid)| *pid);
                                        let label = match pid {
                                            Some(pid) => format!("{name} · {pid}"),
                                            None => name.clone(),
                                        };
                                        let (rect, _) = ui.allocate_exact_size(
                                            Vec2::new(126.0, 28.0),
                                            Sense::hover(),
                                        );
                                        ui.painter().rect_filled(
                                            rect,
                                            CornerRadius::same(7),
                                            PANEL_HI,
                                        );
                                        dot(
                                            &ui.painter().clone(),
                                            egui::pos2(rect.left() + 12.0, rect.center().y),
                                            if *alive { OK } else { BAD },
                                        );
                                        ui.painter().text(
                                            egui::pos2(rect.left() + 24.0, rect.center().y),
                                            Align2::LEFT_CENTER,
                                            label,
                                            FontId::proportional(11.5),
                                            if *alive { TEXT } else { MUTED },
                                        );
                                    }
                                }
                            });
                        });
                    }
                    Tab::Services => {
                        card(ui, |ui| {
                            ui.label(RichText::new("ПРОЦЕССЫ ХОСТА").size(10.0).color(FAINT));
                            ui.add_space(8.0);
                            ui.horizontal(|ui| {
                                ui.label(RichText::new("Сервис").size(11.0).color(FAINT));
                                ui.add_space(120.0);
                                ui.label(RichText::new("PID").size(11.0).color(FAINT));
                                ui.add_space(60.0);
                                ui.label(RichText::new("Состояние").size(11.0).color(FAINT));
                            });
                            ui.add_space(4.0);
                            if let Some(status) = &status {
                                for (name, alive) in &status.alive {
                                    let pid = status
                                        .pids
                                        .iter()
                                        .find(|(service, _)| service == name)
                                        .and_then(|(_, pid)| *pid);
                                    let (rect, _) = ui.allocate_exact_size(
                                        Vec2::new(ui.available_width(), 30.0),
                                        Sense::hover(),
                                    );
                                    if *alive {
                                        ui.painter().rect_filled(
                                            rect,
                                            CornerRadius::same(6),
                                            PANEL_HI,
                                        );
                                    }
                                    dot(
                                        &ui.painter().clone(),
                                        egui::pos2(rect.left() + 12.0, rect.center().y),
                                        if *alive { OK } else { BAD },
                                    );
                                    ui.painter().text(
                                        egui::pos2(rect.left() + 26.0, rect.center().y),
                                        Align2::LEFT_CENTER,
                                        name,
                                        FontId::proportional(12.5),
                                        TEXT,
                                    );
                                    ui.painter().text(
                                        egui::pos2(rect.left() + 190.0, rect.center().y),
                                        Align2::LEFT_CENTER,
                                        pid.map(|value| value.to_string())
                                            .unwrap_or_else(|| "—".into()),
                                        FontId::monospace(12.0),
                                        MUTED,
                                    );
                                    ui.painter().text(
                                        egui::pos2(rect.left() + 290.0, rect.center().y),
                                        Align2::LEFT_CENTER,
                                        if *alive { "работает" } else { "остановлен" },
                                        FontId::proportional(12.0),
                                        if *alive { OK } else { BAD },
                                    );
                                }
                            } else {
                                ui.label(RichText::new("нет данных: пульт не подключён").color(MUTED));
                            }
                        });
                        ui.add_space(4.0);
                        card(ui, |ui| {
                            ui.label(RichText::new("БОТ").size(10.0).color(FAINT));
                            ui.add_space(6.0);
                            if let (Some(stats), Some(status)) = (&stats, &status) {
                                let pid = stats
                                    .bot_pid
                                    .map(|value| value.to_string())
                                    .unwrap_or_else(|| "—".into());
                                ui.label(
                                    RichText::new(format!(
                                        "pid {pid}   ·   {:.1} МБ памяти   ·   хост живёт {}   ·   ошибок в хвосте {}",
                                        stats.bot_rss,
                                        human_uptime(status.host_uptime),
                                        status.errors
                                    ))
                                    .size(12.5)
                                    .color(TEXT),
                                );
                            }
                        });
                    }
                    Tab::Fun => {
                        card(ui, |ui| {
                            ui.label(RichText::new("КУДА ПИСАТЬ").size(10.0).color(FAINT));
                            ui.add_space(4.0);
                            ui.horizontal(|ui| {
                                ui.add(
                                    egui::TextEdit::singleline(&mut self.chat_id)
                                        .desired_width(260.0)
                                        .hint_text("-100… или @username"),
                                );
                                if ui.button("Список чатов").clicked() {
                                    self.load_chats();
                                }
                                if !self.chats.is_empty() {
                                    ui.label(
                                        RichText::new(format!("нашлось {}", self.chats.len()))
                                            .size(10.5)
                                            .color(FAINT),
                                    );
                                }
                            });
                            if !self.chats.is_empty() {
                                ui.add_space(6.0);
                                let chats = self.chats.clone();
                                ui.horizontal_wrapped(|ui| {
                                    for chat in chats.iter().take(14) {
                                        let label = format!("{}", chat.chat_id);
                                        if ui.small_button(label).clicked() {
                                            self.chat_id = chat.chat_id.to_string();
                                        }
                                    }
                                });
                            }
                        });

                        ui.add_space(4.0);
                        card(ui, |ui| {
                            ui.label(RichText::new("ЧТО СКАЗАТЬ").size(10.0).color(FAINT));
                            ui.add_space(4.0);
                            ui.add(
                                egui::TextEdit::multiline(&mut self.fun_text)
                                    .desired_rows(4)
                                    .desired_width(f32::INFINITY)
                                    .hint_text("сообщение от лица бота…"),
                            );
                            ui.add_space(6.0);
                            ui.horizontal(|ui| {
                                let armed = self
                                    .send_armed
                                    .map(|at| at.elapsed().as_secs_f32() < 4.0)
                                    .unwrap_or(false);
                                let title = if armed { "ТОЧНО ОТПРАВИТЬ?" } else { "ОТПРАВИТЬ КАК БОТ" };
                                if action_button(ui, 210.0, title, ACCENT, self.busy == Some("say")) {
                                    if armed {
                                        self.send_as_bot();
                                    } else {
                                        self.send_armed = Some(Instant::now());
                                    }
                                }
                                if ui.button("Вставить").clicked() {
                                    paste_into(&mut self.fun_text);
                                }
                                if ui.button("Очистить").clicked() {
                                    self.fun_text.clear();
                                }
                            });
                        });

                        ui.add_space(4.0);
                        card(ui, |ui| {
                            ui.label(RichText::new("КОНСОЛЬ").size(10.0).color(FAINT));
                            ui.add_space(4.0);
                            egui::ScrollArea::vertical()
                                .stick_to_bottom(true)
                                .auto_shrink([false, true])
                                .max_height(190.0)
                                .show(ui, |ui| {
                                    if self.console.is_empty() {
                                        ui.label(
                                            RichText::new(
                                                "пусто: напиши текст и нажми «Отправить как бот»",
                                            )
                                            .size(11.0)
                                            .color(MUTED),
                                        );
                                    }
                                    for (time, text, good) in &self.console {
                                        ui.label(
                                            RichText::new(format!("{time}  {text}"))
                                                .monospace()
                                                .size(11.0)
                                                .color(if *good { MUTED } else { BAD }),
                                        );
                                    }
                                });
                        });
                    }
                    Tab::Log => {
                        card(ui, |ui| {
                            ui.label(RichText::new("ХВОСТ ЖУРНАЛА").size(10.0).color(FAINT));
                            ui.add_space(6.0);
                            let lines = self
                                .snapshot
                                .as_ref()
                                .map(|snapshot| snapshot.log.clone())
                                .unwrap_or_default();
                            egui::ScrollArea::vertical()
                                .stick_to_bottom(true)
                                .auto_shrink([false, false])
                                .max_height((ui.available_height() - 10.0).max(80.0))
                                .show(ui, |ui| {
                                    if lines.is_empty() {
                                        ui.label(RichText::new("пусто").color(MUTED));
                                    }
                                    for line in &lines {
                                        let color = if line.contains("ERROR") {
                                            BAD
                                        } else if line.contains("WARNING") {
                                            WARN
                                        } else {
                                            MUTED
                                        };
                                        ui.label(
                                            RichText::new(line)
                                                .monospace()
                                                .size(11.0)
                                                .color(color),
                                        );
                                    }
                                });
                        });
                    }
                }

                if let Some(problem) = &self.error {
                    ui.add_space(6.0);
                    ui.label(
                        RichText::new(format!("Связь потеряна: {problem}"))
                            .size(11.5)
                            .color(BAD),
                    );
                }

                if let Some((text, good, moment)) = &self.toast {
                    if moment.elapsed() < Duration::from_secs(6) {
                        ui.add_space(6.0);
                        ui.label(
                            RichText::new(text)
                                .size(12.0)
                                .color(if *good { OK } else { BAD }),
                        );
                    }
                }
                });
            });
    }
}

fn human_uptime(seconds: i64) -> String {
    if seconds <= 0 {
        return "—".into();
    }
    let hours = seconds / 3600;
    let minutes = (seconds % 3600) / 60;
    if hours > 0 {
        format!("{hours} ч {minutes} м")
    } else {
        format!("{minutes} м")
    }
}

fn card<R>(ui: &mut egui::Ui, add: impl FnOnce(&mut egui::Ui) -> R) -> R {
    egui::Frame::new()
        .fill(PANEL)
        .stroke(Stroke::new(1.0, BORDER))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(egui::Margin::same(14))
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.with_layout(Layout::top_down(Align::Min), add).inner
        })
        .inner
}

fn metric_card(
    ui: &mut egui::Ui,
    title: &str,
    value: &str,
    subtitle: &str,
    color: Color32,
    history: &[f32],
) {
    egui::Frame::new()
        .fill(PANEL)
        .stroke(Stroke::new(1.0, BORDER))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(egui::Margin::same(14))
        .show(ui, |ui| {
            ui.with_layout(Layout::top_down(Align::Min), |ui| {
            ui.set_min_width(ui.available_width());
            ui.set_min_height(96.0);
            ui.label(RichText::new(title).size(9.5).color(FAINT));
            ui.add_space(2.0);
            ui.label(RichText::new(value).size(23.0).strong().color(color));
            ui.label(RichText::new(subtitle).size(10.5).color(MUTED));
            ui.add_space(4.0);
            let (line, _) =
                ui.allocate_exact_size(Vec2::new(ui.available_width(), 3.0), Sense::hover());
            ui.painter()
                .rect_filled(line, CornerRadius::same(2), color.gamma_multiply(0.55));
            if !history.is_empty() {
                ui.add_space(2.0);
                sparkline(ui, history, color, 22.0);
            }
            });
        });
}

fn action_button(ui: &mut egui::Ui, width: f32, title: &str, color: Color32, busy: bool) -> bool {
    let label = if busy { "…".to_string() } else { title.to_string() };
    let luminance = 0.299 * color.r() as f32 + 0.587 * color.g() as f32 + 0.114 * color.b() as f32;
    let ink = if luminance > 140.0 { Color32::BLACK } else { TEXT };
    ui.add_sized(
        [width, 40.0],
        egui::Button::new(RichText::new(label).size(12.5).strong().color(ink))
            .fill(color)
            .corner_radius(8),
    )
    .clicked()
}

fn main() -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1020.0, 720.0])
            .with_min_inner_size([820.0, 600.0])
            .with_title("Helix Control"),
        ..Default::default()
    };
    eframe::run_native(
        "Helix Control",
        options,
        Box::new(|cc| Ok(Box::new(App::new(cc)))),
    )
}
