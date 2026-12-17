// -*- coding: utf-8 -*-
//! Палитра: чёрно-серый графит без цветных акцентов.
use eframe::egui::{self, Color32, CornerRadius, FontFamily, FontId, Stroke, TextStyle, Visuals};

pub const BG: Color32 = Color32::from_rgb(0x08, 0x08, 0x08);
pub const PANEL: Color32 = Color32::from_rgb(0x13, 0x13, 0x13);
pub const PANEL_HI: Color32 = Color32::from_rgb(0x19, 0x19, 0x19);
pub const BORDER: Color32 = Color32::from_rgb(0x2a, 0x2a, 0x2a);
pub const TEXT: Color32 = Color32::from_rgb(0xed, 0xed, 0xed);
pub const MUTED: Color32 = Color32::from_rgb(0x8f, 0x8f, 0x8f);
pub const FAINT: Color32 = Color32::from_rgb(0x5e, 0x5e, 0x5e);
pub const ACCENT: Color32 = Color32::from_rgb(0xe6, 0xe6, 0xe6);
pub const ACCENT_DIM: Color32 = Color32::from_rgb(0x3a, 0x3a, 0x3a);
pub const OK: Color32 = Color32::from_rgb(0xd4, 0xd4, 0xd4);
pub const BAD: Color32 = Color32::from_rgb(0xb4, 0x54, 0x54);
pub const DANGER_FILL: Color32 = Color32::from_rgb(0x24, 0x1c, 0x1c);
pub const WARN: Color32 = Color32::from_rgb(0xcf, 0xcf, 0xcf);
pub const RAM: Color32 = Color32::from_rgb(0x6f, 0x6f, 0x6f);

pub fn apply(ctx: &egui::Context) {
    let mut visuals = Visuals::dark();
    visuals.panel_fill = BG;
    visuals.window_fill = PANEL;
    visuals.extreme_bg_color = Color32::from_rgb(0x0e, 0x0e, 0x0e);
    visuals.faint_bg_color = PANEL_HI;
    visuals.window_stroke = Stroke::new(1.0, BORDER);
    visuals.widgets.noninteractive.bg_fill = PANEL;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0, BORDER);
    visuals.widgets.inactive.bg_fill = PANEL_HI;
    visuals.widgets.inactive.weak_bg_fill = PANEL_HI;
    visuals.widgets.hovered.bg_fill = Color32::from_rgb(0x2a, 0x2a, 0x2a);
    visuals.widgets.hovered.weak_bg_fill = Color32::from_rgb(0x2a, 0x2a, 0x2a);
    visuals.widgets.active.bg_fill = Color32::from_rgb(0x33, 0x33, 0x33);
    visuals.widgets.active.weak_bg_fill = Color32::from_rgb(0x33, 0x33, 0x33);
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
