//! Small drawn controls shared by the pages: switch, segmented buttons, settings cards and rows.

use super::{body, bold, icon_font, App};
use crate::theme::mix;
use egui::{pos2, vec2, Align, Align2, Color32, Rect, Response, RichText, Sense, Stroke, StrokeKind, Ui};

impl App {
    /// An on/off switch. Returns true when flipped.
    pub(super) fn switch(&self, ui: &mut Ui, on: &mut bool) -> bool {
        let p = self.pal;
        let (r, resp) = ui.allocate_exact_size(vec2(42.0, 24.0), Sense::click());
        let t = ui.ctx().animate_bool_with_time(resp.id, *on, 0.12);
        let track = mix(mix(p.card, p.fg, 0.2), p.accent, t);
        ui.painter().rect_filled(r, 12.0, track);
        let x = r.left() + 12.0 + t * (r.width() - 24.0);
        ui.painter().circle_filled(pos2(x, r.center().y), 9.0, if *on { p.on_accent } else { p.fg });
        let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
        if resp.clicked() {
            *on = !*on;
            return true;
        }
        false
    }

    /// Segmented buttons; returns the index picked this frame.
    pub(super) fn segmented(&self, ui: &mut Ui, opts: &[&str], cur: usize) -> Option<usize> {
        let p = self.pal;
        let font = bold(12.5);
        let widths: Vec<f32> = opts.iter().map(|o| ui.fonts(|f| f.layout_no_wrap(o.to_string(), font.clone(), p.fg).size().x) + 24.0).collect();
        let total: f32 = widths.iter().sum::<f32>() + 6.0;
        let (r, _) = ui.allocate_exact_size(vec2(total, 34.0), Sense::hover());
        ui.painter().rect_filled(r, 12.0, mix(p.card, p.fg, 0.06));
        let mut x = r.left() + 3.0;
        let mut out = None;
        for (i, (o, w)) in opts.iter().zip(&widths).enumerate() {
            let br = Rect::from_min_size(pos2(x, r.top() + 3.0), vec2(*w, 28.0));
            let resp = ui.interact(br, ui.id().with(("seg", o, i)), Sense::click());
            if i == cur {
                ui.painter().rect_filled(br, 10.0, p.accent);
            } else if resp.hovered() {
                ui.painter().rect_filled(br, 10.0, p.hover);
            }
            ui.painter().text(br.center(), Align2::CENTER_CENTER, *o, font.clone(), if i == cur { p.on_accent } else { p.dim });
            if resp.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() && i != cur {
                out = Some(i);
            }
            x += w;
        }
        out
    }

    /// A settings group: card with an icon badge, title and one-line summary.
    pub(super) fn section(&mut self, ui: &mut Ui, title: &str, icon: &str, sub: &str, add: impl FnOnce(&mut App, &mut Ui)) {
        let p = self.pal;
        ui.add_space(18.0);
        egui::Frame::new().fill(p.card).corner_radius(18.0).stroke(Stroke::new(1.0, p.line))
            .inner_margin(egui::Margin { left: 22, right: 22, top: 18, bottom: 8 }).show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.horizontal(|ui| {
                    let (b, _) = ui.allocate_exact_size(vec2(38.0, 38.0), Sense::hover());
                    ui.painter().rect_filled(b, 12.0, mix(p.card, p.accent, 0.16));
                    ui.painter().text(b.center(), Align2::CENTER_CENTER, icon, icon_font(19.0, false), p.accent);
                    ui.add_space(8.0);
                    ui.vertical(|ui| {
                        ui.add_space(1.0);
                        ui.label(RichText::new(title).font(bold(17.0)).color(p.fg));
                        if !sub.is_empty() {
                            ui.label(RichText::new(sub).font(body(12.0)).color(p.dim));
                        }
                    });
                });
                ui.add_space(6.0);
                add(self, ui);
            });
    }

    /// One setting: name and explanation on the left, its control on the right.
    pub(super) fn row(&mut self, ui: &mut Ui, title: &str, desc: &str, ctl: impl FnOnce(&mut App, &mut Ui)) {
        let p = self.pal;
        let w = ui.available_width();
        let (line, _) = ui.allocate_exact_size(vec2(w, 1.0), Sense::hover());
        ui.painter().rect_filled(line, 0.0, mix(p.card, p.fg, 0.1));
        ui.add_space(10.0);
        ui.horizontal(|ui| {
            ui.set_width(w);
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                ctl(self, ui);
                ui.add_space(18.0);
                ui.with_layout(egui::Layout::top_down(Align::Min), |ui| {
                    ui.label(RichText::new(title).font(bold(13.5)).color(p.fg));
                    if !desc.is_empty() {
                        ui.add(egui::Label::new(RichText::new(desc).font(body(12.0)).color(p.dim)).wrap());
                    }
                });
            });
        });
        ui.add_space(10.0);
    }

    pub(super) fn note(&self, ui: &mut Ui, text: &str) {
        ui.add(egui::Label::new(RichText::new(text).font(body(12.0)).color(self.pal.faint)).wrap());
        ui.add_space(8.0);
    }

    /// A pill button with an optional icon; primary = filled with the accent colour.
    pub(super) fn button(&self, ui: &mut Ui, icon: &str, text: &str, primary: bool) -> Response {
        let label = if icon.is_empty() { text.to_string() } else { format!("{icon}  {text}") };
        self.pill(ui, &label, primary)
    }

    pub(super) fn danger_text(&self) -> Color32 {
        Color32::from_rgb(0xff, 0x6b, 0x6b)
    }
}
