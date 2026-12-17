// -*- coding: utf-8 -*-
//! Палитра и оформление в духе диспетчера задач: мягкий тёмно-серый.
use eframe::egui::{self, Color32, CornerRadius, FontFamily, FontId, Stroke, TextStyle, Visuals};

pub const BG: Color32 = Color32::from_rgb(0x19, 0x19, 0x19);
pub const PANEL: Color32 = Color32::from_rgb(0x23, 0x23, 0x23);
pub const PANEL_HI: Color32 = Color32::from_rgb(0x2b, 0x2b, 0x2b);
pub const BORDER: Color32 = Color32::from_rgb(0x33, 0x33, 0x33);
pub const TEXT: Color32 = Color32::from_rgb(0xe8, 0xe8, 0xe8);
pub const MUTED: Color32 = Color32::from_rgb(0x99, 0x99, 0x99);
pub const FAINT: Color32 = Color32::from_rgb(0x6e, 0x6e, 0x6e);
pub const ACCENT: Color32 = Color32::from_rgb(0x4c, 0xc2, 0xff);
pub const ACCENT_DIM: Color32 = Color32::from_rgb(0x2a, 0x5c, 0x78);
pub const OK: Color32 = Color32::from_rgb(0x4c, 0xc3, 0x8a);
pub const BAD: Color32 = Color32::from_rgb(0xff, 0x6b, 0x6b);
pub const WARN: Color32 = Color32::from_rgb(0xe8, 0xb3, 0x39);
pub const RAM: Color32 = Color32::from_rgb(0xa7, 0x8b, 0xfa);

pub fn apply(ctx: &egui::Context) {
    let mut visuals = Visuals::dark();
    visuals.panel_fill = BG;
    visuals.window_fill = PANEL;
    visuals.extreme_bg_color = Color32::from_rgb(0x15, 0x15, 0x15);
    visuals.faint_bg_color = PANEL_HI;
    visuals.window_stroke = Stroke::new(1.0, BORDER);
    visuals.widgets.noninteractive.bg_fill = PANEL;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0, BORDER);
    visuals.widgets.inactive.bg_fill = PANEL_HI;
    visuals.widgets.inactive.weak_bg_fill = PANEL_HI;
    visuals.widgets.hovered.bg_fill = Color32::from_rgb(0x35, 0x35, 0x35);
    visuals.widgets.hovered.weak_bg_fill = Color32::from_rgb(0x35, 0x35, 0x35);
    visuals.widgets.active.bg_fill = Color32::from_rgb(0x3d, 0x3d, 0x3d);
    visuals.widgets.active.weak_bg_fill = Color32::from_rgb(0x3d, 0x3d, 0x3d);
    visuals.widgets.inactive.corner_radius = CornerRadius::same(6);
    visuals.widgets.hovered.corner_radius = CornerRadius::same(6);
    visuals.widgets.active.corner_radius = CornerRadius::same(6);
    visuals.widgets.noninteractive.corner_radius = CornerRadius::same(6);
    visuals.selection.bg_fill = ACCENT_DIM;
    visuals.selection.stroke = Stroke::new(1.0, ACCENT);
    visuals.hyperlink_color = ACCENT;
    ctx.set_theme(egui::ThemePreference::Dark);
    ctx.set_visuals(visuals);

    ctx.all_styles_mut(|style| {
    style.spacing.item_spacing = egui::vec2(10.0, 10.0);
    style.spacing.button_padding = egui::vec2(14.0, 8.0);
    style.text_styles = [
        (TextStyle::Heading, FontId::new(20.0, FontFamily::Proportional)),
        (TextStyle::Body, FontId::new(13.5, FontFamily::Proportional)),
        (TextStyle::Button, FontId::new(13.0, FontFamily::Proportional)),
        (TextStyle::Small, FontId::new(11.0, FontFamily::Proportional)),
        (TextStyle::Monospace, FontId::new(11.5, FontFamily::Monospace)),
    ]
    .into();
    });
}
