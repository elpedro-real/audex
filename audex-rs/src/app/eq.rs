//! Studio EQ extras: the live response curve with draggable band nodes, and saved custom presets.
use super::{mix, App, Dialog, EQ_PRESETS};
use crate::mpv::{BASS_F, BASS_Q, EQ_FREQS, EQ_LABELS, TREBLE_F, TREBLE_Q};
use egui::{pos2, vec2, Align2, Color32, FontId, Pos2, Rect, Sense, Shape, Stroke, Ui};
use serde_json::{json, Value};
use std::f64::consts::PI;

const FMIN: f64 = 20.0;
const FMAX: f64 = 20000.0;
const SPAN: f64 = 21.0; // dB shown above/below 0 (bands + shelves can stack past +15)
const RANGE: f64 = 15.0;
const FS: f64 = 48000.0;

type Biquad = [f64; 6];

fn peaking(f0: f64, g: f64) -> Biquad {
    let a = 10f64.powf(g / 40.0);
    let w0 = 2.0 * PI * f0 / FS;
    let al = w0.sin() * ((2f64).ln() / 2.0 * w0 / w0.sin()).sinh();
    let c = w0.cos();
    [1.0 + al * a, -2.0 * c, 1.0 - al * a, 1.0 + al / a, -2.0 * c, 1.0 - al / a]
}

fn shelf(f0: f64, g: f64, q: f64, high: bool) -> Biquad {
    let a = 10f64.powf(g / 40.0);
    let w0 = 2.0 * PI * f0 / FS;
    let al = w0.sin() / (2.0 * q);
    let c = w0.cos();
    let sa = 2.0 * a.sqrt() * al;
    if !high {
        [a * ((a + 1.0) - (a - 1.0) * c + sa), 2.0 * a * ((a - 1.0) - (a + 1.0) * c), a * ((a + 1.0) - (a - 1.0) * c - sa),
         (a + 1.0) + (a - 1.0) * c + sa, -2.0 * ((a - 1.0) + (a + 1.0) * c), (a + 1.0) + (a - 1.0) * c - sa]
    } else {
        [a * ((a + 1.0) + (a - 1.0) * c + sa), -2.0 * a * ((a - 1.0) + (a + 1.0) * c), a * ((a + 1.0) + (a - 1.0) * c - sa),
         (a + 1.0) - (a - 1.0) * c + sa, 2.0 * ((a - 1.0) - (a + 1.0) * c), (a + 1.0) - (a - 1.0) * c - sa]
    }
}

/// dB response of the whole EQ at the given frequencies (the same filters ffmpeg runs).
pub fn eq_response(freqs: &[f64], gains: &[f64], bass: f64, treble: f64) -> Vec<f64> {
    let mut filt: Vec<Biquad> = EQ_FREQS.iter().zip(gains).filter(|(_, g)| g.abs() >= 0.05).map(|(f, g)| peaking(*f as f64, *g)).collect();
    if bass.abs() >= 0.05 {
        filt.push(shelf(BASS_F, bass, BASS_Q, false));
    }
    if treble.abs() >= 0.05 {
        filt.push(shelf(TREBLE_F, treble, TREBLE_Q, true));
    }
    freqs.iter().map(|f| {
        let w = -2.0 * PI * f / FS;
        let (z1, z2) = ((w.cos(), w.sin()), ((2.0 * w).cos(), (2.0 * w).sin()));
        filt.iter().map(|[b0, b1, b2, a0, a1, a2]| {
            let num = (b0 + b1 * z1.0 + b2 * z2.0, b1 * z1.1 + b2 * z2.1);
            let den = (a0 + a1 * z1.0 + a2 * z2.0, a1 * z1.1 + a2 * z2.1);
            let m = ((num.0 * num.0 + num.1 * num.1) / (den.0 * den.0 + den.1 * den.1).max(1e-30)).sqrt();
            20.0 * m.max(1e-9).log10()
        }).sum()
    }).collect()
}

impl App {
    pub(super) fn eq_gains(&self) -> Vec<f64> {
        let mut g: Vec<f64> = self.s.get("eq_gains").as_array().map(|a| a.iter().filter_map(Value::as_f64).collect()).unwrap_or_default();
        g.resize(10, 0.0);
        g
    }

    /// A band moved by hand: that's a custom sound now.
    fn eq_set_band(&mut self, i: usize, g: f64) {
        let mut gains = self.eq_gains();
        if (gains[i] - g).abs() < 0.01 {
            return;
        }
        gains[i] = g;
        self.s.set("eq_gains", json!(gains));
        self.s.set("eq_preset", json!("Custom"));
        self.s.set("eq_enabled", json!(true));
        self.eq_dirty = Some(super::core::now() + 0.14);
    }

    /// Frequency-response curve over the live spectrum, with 10 draggable band nodes.
    pub(super) fn eq_curve(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let w = ui.available_width();
        let (rect, resp) = ui.allocate_exact_size(vec2(w, 250.0), Sense::click_and_drag());
        let pt = ui.painter_at(rect);
        pt.rect_filled(rect, 16.0, p.card);
        let bx = Rect::from_min_max(rect.min + vec2(44.0, 16.0), rect.max - vec2(18.0, 30.0));
        let lmin = FMIN.log10();
        let lspan = FMAX.log10() - lmin;
        let x_of = |f: f64| bx.left() + ((f.log10() - lmin) / lspan) as f32 * bx.width();
        let y_of = |db: f64| bx.top() + ((SPAN - db) / (2.0 * SPAN)) as f32 * bx.height();
        let db_of = |y: f32| (SPAN - ((y - bx.top()) / bx.height()) as f64 * 2.0 * SPAN).clamp(-RANGE, RANGE);
        let grid = mix(p.card, p.fg, 0.07);
        let lab = mix(p.card, p.fg, 0.35);
        let small = FontId::proportional(11.0);
        for db in [-20, -15, -10, -5, 0, 5, 10, 15, 20] {
            let y = y_of(db as f64);
            let col = if db == 0 { mix(p.card, p.fg, 0.16) } else { grid };
            if db == 0 {
                pt.line_segment([pos2(bx.left(), y), pos2(bx.right(), y)], Stroke::new(1.0_f32, col));
            } else {
                pt.extend(Shape::dashed_line(&[pos2(bx.left(), y), pos2(bx.right(), y)], Stroke::new(1.0_f32, col), 2.0, 4.0));
            }
            let t = if db == 0 { "0".to_string() } else { format!("{db:+}") };
            pt.text(pos2(bx.left() - 8.0, y), Align2::RIGHT_CENTER, t, small.clone(), lab);
        }
        for f in [50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0] {
            let x = x_of(f);
            pt.extend(Shape::dashed_line(&[pos2(x, bx.top()), pos2(x, bx.bottom())], Stroke::new(1.0_f32, grid), 2.0, 4.0));
        }
        // live spectrum bars
        let bw = bx.width() / 10.0 * 0.36;
        for (i, f) in EQ_FREQS.iter().enumerate() {
            let x = x_of(*f as f64);
            let col = mix(p.card, mix(p.accent, p.accent2, i as f32 / 9.0), 0.22);
            let lv = self.viz.get(i).copied().unwrap_or(0.0).clamp(0.0, 1.0);
            if lv > 0.0 {
                pt.rect_filled(Rect::from_min_max(pos2(x - bw, bx.bottom() - bx.height() * lv), pos2(x + bw, bx.bottom())), 2.0, col);
            }
            pt.text(pos2(x, bx.bottom() + 15.0), Align2::CENTER_CENTER, EQ_LABELS[i], small.clone(), lab);
        }
        // the curve
        let enabled = self.s.bool("eq_enabled");
        let gains = self.eq_gains();
        let n = ((bx.width() / 5.0) as usize).max(60);
        let freqs: Vec<f64> = (0..n).map(|i| 10f64.powf(lmin + i as f64 / (n - 1) as f64 * lspan)).collect();
        let resp_db = if enabled { eq_response(&freqs, &gains, self.s.f64("eq_bass"), self.s.f64("eq_treble")) } else { vec![0.0; n] };
        let pts: Vec<Pos2> = freqs.iter().zip(&resp_db).map(|(f, d)| pos2(x_of(*f), y_of(d.clamp(-SPAN, SPAN)))).collect();
        let zero = y_of(0.0);
        let (a1, a2) = if enabled { (p.accent, p.accent2) } else { (p.faint, p.faint) };
        // fill between curve and 0 dB, one thin quad per step (works for both signs)
        let fill = mix(p.card, a1, 0.13);
        let mut mesh = egui::Mesh::default();
        for (i, q) in pts.iter().enumerate() {
            let b = mesh.vertices.len() as u32;
            mesh.colored_vertex(*q, fill);
            mesh.colored_vertex(pos2(q.x, zero), fill);
            if i > 0 {
                mesh.add_triangle(b - 2, b - 1, b);
                mesh.add_triangle(b - 1, b, b + 1);
            }
        }
        pt.add(Shape::mesh(mesh));
        pt.add(Shape::line(pts.clone(), Stroke::new(9.0_f32, mix(p.card, a1, 0.25))));
        pt.add(Shape::line(pts.clone(), Stroke::new(4.5_f32, mix(p.card, a1, 0.5))));
        let seg = (pts.len() / 40).max(1);
        let mut i = 0;
        while i + 1 < pts.len() {
            let j = (i + seg).min(pts.len() - 1);
            pt.line_segment([pts[i], pts[j]], Stroke::new(2.2_f32, mix(a1, a2, i as f32 / pts.len() as f32)));
            i = j;
        }
        // nodes: drag, double-click resets, wheel nudges
        let node = |i: usize, g: f64| pos2(x_of(EQ_FREQS[i] as f64), y_of(g));
        let nearest = |at: Pos2, tol: f32, gains: &[f64]| -> Option<usize> {
            let (mut best, mut bd) = (None, f32::MAX);
            for (i, g) in gains.iter().enumerate() {
                let q = node(i, *g);
                let d = ((q.x - at.x).powi(2) + ((q.y - at.y) * 0.35).powi(2)).sqrt();
                if d < bd {
                    best = Some(i);
                    bd = d;
                }
            }
            best.filter(|_| bd <= tol)
        };
        let hover = resp.hover_pos();
        let drag_id = resp.id.with("drag");
        let mut drag: Option<usize> = ui.data(|d| d.get_temp(drag_id)).flatten();
        if resp.drag_started() || resp.is_pointer_button_down_on() && drag.is_none() {
            drag = resp.interact_pointer_pos().and_then(|q| nearest(q, 40.0, &gains));
        }
        if let (Some(i), Some(q)) = (drag, resp.interact_pointer_pos()) {
            if resp.dragged() || resp.is_pointer_button_down_on() {
                self.eq_set_band(i, (db_of(q.y) * 2.0).round() / 2.0);
            }
        }
        if !resp.is_pointer_button_down_on() && !resp.dragged() {
            drag = None;
        }
        ui.data_mut(|d| d.insert_temp(drag_id, drag));
        if resp.double_clicked() {
            if let Some(i) = resp.interact_pointer_pos().and_then(|q| nearest(q, 40.0, &gains)) {
                self.eq_set_band(i, 0.0);
            }
        }
        if let Some(h) = hover {
            let sc = ui.input(|i| i.raw_scroll_delta.y);
            if sc != 0.0 {
                if let Some(i) = nearest(h, 60.0, &gains) {
                    self.eq_set_band(i, (gains[i] + 0.5 * sc.signum() as f64).clamp(-RANGE, RANGE));
                }
            }
        }
        let hot = hover.and_then(|h| nearest(h, 26.0, &gains));
        let gains = self.eq_gains();
        for (i, g) in gains.iter().enumerate() {
            let q = node(i, *g);
            let col = mix(a1, a2, i as f32 / 9.0);
            let big = 7.0 * if Some(i) == hot || Some(i) == drag { 1.35 } else { 1.0 };
            pt.circle_filled(q, big * 1.9, mix(p.card, col, 0.14));
            pt.circle(q, big, col, Stroke::new(2.0_f32, p.card));
            if g.abs() >= 0.05 || Some(i) == hot || Some(i) == drag {
                pt.text(q - vec2(0.0, big + 10.0), Align2::CENTER_CENTER, format!("{g:+.1}"), FontId::proportional(11.0), p.fg);
            }
        }
        if hot.is_some() || drag.is_some() {
            ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);
        }
        if self.viz_on {
            ui.ctx().request_repaint_after(std::time::Duration::from_millis(60));
        }
        let _ = Color32::TRANSPARENT;
    }

    /// Built-in and saved presets as pills; Save / Delete for your own.
    pub(super) fn eq_presets(&mut self, ui: &mut Ui) -> bool {
        let mut changed = false;
        let cur = self.s.str("eq_preset");
        let custom = self.s.get("eq_custom").as_object().cloned().unwrap_or_default();
        ui.horizontal_wrapped(|ui| {
            for (name, g, bass, treble) in EQ_PRESETS {
                if self.pill(ui, name, cur == name).clicked() {
                    self.s.set("eq_preset", json!(name));
                    self.s.set("eq_gains", json!(g));
                    self.s.set("eq_bass", json!(bass));
                    self.s.set("eq_treble", json!(treble));
                    if name != "Flat" {
                        self.s.set("eq_enabled", json!(true));
                    }
                    changed = true;
                }
            }
            for (name, v) in &custom {
                if self.pill(ui, &format!("★ {name}"), cur == *name).clicked() {
                    self.s.set("eq_preset", json!(name));
                    self.s.set("eq_gains", v["bands"].clone());
                    self.s.set("eq_bass", json!(v["bass"].as_f64().unwrap_or(0.0)));
                    self.s.set("eq_treble", json!(v["treble"].as_f64().unwrap_or(0.0)));
                    self.s.set("eq_enabled", json!(true));
                    changed = true;
                }
            }
            if cur == "Custom" {
                let _ = self.pill(ui, "Custom", true);
            }
            if self.pill(ui, "+ Save preset", false).clicked() {
                self.x.dialog = Some(Dialog::ask("Save preset", "Name for this sound preset", "Save", "", Box::new(|a, name| {
                    let name: String = name.trim().chars().take(30).collect();
                    if name.is_empty() {
                        return;
                    }
                    if name == "Custom" || EQ_PRESETS.iter().any(|p| p.0 == name) {
                        a.toast("Pick a different name", 3.0);
                        return;
                    }
                    let mut c = a.s.get("eq_custom").as_object().cloned().unwrap_or_default();
                    c.insert(name.clone(), json!({"bands": a.eq_gains(), "bass": a.s.f64("eq_bass"), "treble": a.s.f64("eq_treble")}));
                    a.s.set("eq_custom", Value::Object(c));
                    a.s.set("eq_preset", json!(name));
                    a.save();
                    a.toast(&format!("Saved preset “{name}”"), 3.0);
                })));
            }
            if custom.contains_key(&cur) && self.pill(ui, "Delete preset", false).clicked() {
                let mut c = custom.clone();
                c.remove(&cur);
                self.s.set("eq_custom", Value::Object(c));
                self.s.set("eq_preset", json!("Custom"));
                self.save();
                self.toast(&format!("Deleted preset “{cur}”"), 3.0);
            }
        });
        changed
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn response() {
        let mut g = [0.0; 10];
        g[5] = 6.0; // +6 dB at 1 kHz
        let r = super::eq_response(&[1000.0, 20.0, 16000.0], &g, 0.0, 0.0);
        assert!((r[0] - 6.0).abs() < 0.1, "{r:?}");
        assert!(r[1].abs() < 0.2 && r[2].abs() < 0.2, "{r:?}");
        let r = super::eq_response(&[30.0], &[0.0; 10], 8.0, 0.0);
        assert!(r[0] > 6.0, "{r:?}");
    }
}
