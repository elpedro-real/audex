//! The overlay (an always-on-top mini player you can drag and resize from any side) and the taskbar player
//! (a slim player sitting on the Windows taskbar next to the clock).
//!
//! Both are egui "deferred" viewports: each draws in its own repaint, so they keep working while the main
//! window is hidden in the tray. egui only creates viewports while the main window draws, so both windows
//! are created hidden on the first frame and then shown / hidden / placed with Win32 calls.

use super::{bold, body, icon_font, paint_line, win, App, Page};
use crate::core::{self, OVERLAY_SIZES};
use crate::lyrics;
use crate::mpv::{self, Cmd};
use crate::theme::{c, mix};
use egui::{pos2, vec2, Align2, Color32, Context, Id, Rect, Sense, Stroke, StrokeKind, Vec2, ViewportBuilder, ViewportCommand, ViewportId};
use egui_phosphor::regular as ph;
use serde_json::{json, Value};

const OV_TITLE: &str = "Audex overlay";
const TB_TITLE: &str = "Audex taskbar player";

pub(super) type Act = Box<dyn FnOnce(&mut App) + Send>;

fn ov_id() -> ViewportId {
    ViewportId::from_hash_of("audex-overlay")
}

fn tb_id() -> ViewportId {
    ViewportId::from_hash_of("audex-taskbar")
}

#[derive(Default)]
pub(crate) struct Ov {
    pub on: bool,
    builder: Option<ViewportBuilder>,
    pub(super) hwnd: isize,
    /// the zoom the window's min / max size was last set for
    limits_z: f32,
    created: bool,
    applied: bool,
    size: Vec2,
    settle: f64,
    last_pos: Option<egui::Pos2>,
    dirty_at: f64,
    lyr_on: bool,
    scroll: f32,
}

#[derive(Default)]
pub(crate) struct Tb {
    pub on: bool,
    builder: Option<ViewportBuilder>,
    pub(super) hwnd: isize,
    created: bool,
    shown: bool,
    geo: Option<(i32, i32, i32, i32)>,
    light: bool,
    pub(super) last: f64,
    hover: Option<usize>,
    scroll: f32,
}

impl App {
    fn ov_zoom(&self) -> f32 {
        let n = self.s.str("overlay_size");
        OVERLAY_SIZES.iter().find(|x| x.0 == n).map_or(1.0, |x| x.1)
    }

    /// Width, height and top-left corner of the overlay, in points.
    fn ov_geometry(&self) -> (f32, f32, egui::Pos2) {
        let z = self.ov_zoom();
        let w = (self.s.get("overlay_w").as_f64().map(|v| v as f32).unwrap_or(420.0 * z)).clamp(320.0 * z, 1100.0 * z);
        let h = match self.s.get("overlay_h").as_f64() {
            Some(h) => (h as f32).clamp(64.0 * z, 124.0 * z),
            None => if self.x.ov.lyr_on { 120.0 * z } else { 104.0 * z },
        };
        let k = self.x.ppp.max(0.5);
        let scr = if self.x.screen.x > 100.0 { self.x.screen } else { vec2(1920.0, 1080.0) };
        let saved = self.s.get("overlay_pos").as_array().and_then(|a| Some((a.first()?.as_f64()? as f32 / k, a.get(1)?.as_f64()? as f32 / k)));
        let pos = match saved {
            Some((x, y)) if x >= 0.0 && x < scr.x - 40.0 && y >= 0.0 && y < scr.y - 40.0 => pos2(x.min(scr.x - w), y.min(scr.y - h)),
            _ => pos2(scr.x - w - 24.0, scr.y - h - 72.0),
        };
        (w, h, pos)
    }

    /// Show / hide / place the overlay window to match `x.ov`.
    pub(super) fn ov_apply(&mut self) {
        let on = self.x.ov.on;
        let (w, h, pos) = self.ov_geometry();
        self.x.ov.size = vec2(w, h);
        self.x.ov.settle = core::now() + 0.8;
        self.x.ov.last_pos = None;
        if cfg!(windows) {
            if self.x.ov.hwnd == 0 {
                return; // applied once the window exists
            }
            let k = self.x.ppp.max(0.5);
            let r = (pos.x * k, pos.y * k, w * k, h * k);
            win::place(self.x.ov.hwnd, on.then_some((r.0 as i32, r.1 as i32, r.2.round() as i32, r.3.round() as i32)), Some(on));
        } else {
            if on {
                self.ctx.send_viewport_cmd_to(ov_id(), ViewportCommand::OuterPosition(pos));
                self.ctx.send_viewport_cmd_to(ov_id(), ViewportCommand::InnerSize(vec2(w, h)));
            }
            self.ctx.send_viewport_cmd_to(ov_id(), ViewportCommand::Visible(on));
        }
        self.x.ov.applied = true;
        self.ctx.request_repaint_of(ov_id());
    }

    /// Hide the overlay window for now (Chill mode), keeping it switched on.
    pub(super) fn ov_hide(&mut self) {
        if cfg!(windows) {
            win::place(self.x.ov.hwnd, None, Some(false));
        } else {
            self.ctx.send_viewport_cmd_to(ov_id(), ViewportCommand::Visible(false));
        }
    }

    pub(super) fn toggle_overlay(&mut self) {
        self.x.ov.on = !self.x.ov.on;
        self.s.set("overlay_on", json!(self.x.ov.on));
        self.s.save();
        self.ov_apply();
        self.update_viz();
        if self.x.ov.on {
            self.load_lyrics();
        }
        self.ctx.request_repaint_of(egui::ViewportId::ROOT);
    }

    pub(super) fn set_overlay_size(&mut self, name: &str) {
        if !OVERLAY_SIZES.iter().any(|x| x.0 == name) {
            return;
        }
        self.s.set("overlay_size", json!(name));
        self.s.set("overlay_w", Value::Null);
        self.s.set("overlay_h", Value::Null);
        self.s.save();
        if self.x.ov.on {
            self.ov_apply();
        }
    }

    pub(super) fn set_overlay_alpha(&mut self, a: f64) {
        self.s.set("overlay_alpha", json!(a.clamp(0.4, 1.0)));
        self.s.save();
        self.ctx.request_repaint_of(ov_id());
    }

    pub(super) fn toggle_taskbar(&mut self) {
        self.x.tb.on = !self.x.tb.on;
        self.s.set("taskbar_on", json!(self.x.tb.on));
        self.s.save();
        self.x.tb.last = 0.0;
        self.tb_tick();
    }

    /// The spectrum is measured only while something shows it (Now Playing or the overlay).
    pub(super) fn update_viz(&mut self) {
        let want = (matches!(self.page, Page::Now | Page::Eq) || self.x.ov.on || self.chill) && self.s.get("visualizer").as_bool().unwrap_or(true);
        if want != self.viz_on {
            self.viz_on = want;
            self.send(Cmd::Viz(want));
            self.send(Cmd::Af(mpv::af_chain(&self.s, want)));
        }
    }

    /// A native right-click menu ("-" = separator) whose picks run as jobs on the app.
    pub(super) fn native_menu(&self, items: Vec<(String, Option<Act>)>, checked: Option<usize>) {
        let (names, mut acts): (Vec<String>, Vec<Option<Act>>) = items.into_iter().unzip();
        let tx = self.jobs_tx.clone();
        let ctx = self.ctx.clone();
        win::popup(names, checked, Box::new(move |i| {
            if let Some(Some(a)) = acts.get_mut(i).map(Option::take) {
                let _ = tx.send(a);
                ctx.request_repaint_of(egui::ViewportId::ROOT);
                ctx.request_repaint_of(ov_id());
            }
        }));
    }

    /// Called by the main window every frame: keeps both extra windows alive and finds their handles.
    pub(super) fn overlay_windows(&mut self, ctx: &Context) {
        if let Some(k) = ctx.input(|i| i.viewport().native_pixels_per_point) {
            self.x.ppp = k;
        }
        if let Some(ms) = ctx.input(|i| i.viewport().monitor_size) {
            self.x.screen = ms;
        }
        let Some(me) = self.x.me.clone() else { return };
        let (w, h, pos) = self.ov_geometry();
        if !self.x.ov.created {
            self.x.ov.created = true;
            self.x.ov.builder = Some(ViewportBuilder::default().with_title(OV_TITLE).with_decorations(false).with_transparent(false)
                .with_always_on_top().with_taskbar(false).with_resizable(true)
                .with_visible(self.x.ov.on && !cfg!(windows)).with_inner_size([w, h]).with_position(pos));
            if !cfg!(windows) {
                self.x.ov.applied = true;
                self.x.ov.size = vec2(w, h);
            }
        }
        let m = me.clone();
        let b = self.x.ov.builder.clone().unwrap_or_default();
        ctx.show_viewport_deferred(ov_id(), b, move |ctx, _| {
            if let Some(a) = m.upgrade() {
                match a.try_lock_for(std::time::Duration::from_millis(100)) {
                    Some(mut a) => a.overlay_ui(ctx),
                    None => ctx.request_repaint(),
                }
            }
        });
        if cfg!(windows) {
            if !self.x.tb.created {
                self.x.tb.created = true;
                self.x.tb.builder = Some(ViewportBuilder::default().with_title(TB_TITLE).with_decorations(false).with_transparent(false)
                    .with_always_on_top().with_taskbar(false).with_resizable(false).with_visible(false).with_active(false)
                    .with_inner_size([300.0, 40.0]).with_position(pos2(0.0, 0.0)));
            }
            let m = me.clone();
            let b = self.x.tb.builder.clone().unwrap_or_default();
            ctx.show_viewport_deferred(tb_id(), b, move |ctx, _| {
                if let Some(a) = m.upgrade() {
                    match a.try_lock_for(std::time::Duration::from_millis(100)) {
                        Some(mut a) => a.taskbar_ui(ctx),
                        None => ctx.request_repaint(),
                    }
                }
            });
            if self.x.ov.hwnd == 0 {
                self.x.ov.hwnd = win::find(OV_TITLE);
            }
            if self.x.tb.hwnd == 0 {
                self.x.tb.hwnd = win::find(TB_TITLE);
                if self.x.tb.hwnd != 0 {
                    win::no_activate(self.x.tb.hwnd);
                    self.x.tb.last = 0.0;
                }
            }
        }
        if !self.x.ov.applied && (self.x.ov.hwnd != 0 || !cfg!(windows)) {
            if self.x.ov.on {
                self.ov_apply();
            } else {
                self.x.ov.applied = true;
            }
        }
    }

    // ------------------------------------------------------------------ overlay
    fn overlay_ui(&mut self, ctx: &Context) {
        self.tick();
        self.img.pump(ctx);
        if !self.x.ov.on || self.chill {
            return;
        }
        let p = self.pal;
        let z = self.ov_zoom();
        let now = core::now();
        // dragging an edge can't make it smaller than its contents fit (or silly big)
        if self.x.ov.limits_z != z {
            self.x.ov.limits_z = z;
            ctx.send_viewport_cmd(ViewportCommand::MinInnerSize(vec2(320.0 * z, 64.0 * z)));
            ctx.send_viewport_cmd(ViewportCommand::MaxInnerSize(vec2(1100.0 * z, 124.0 * z)));
        }
        // what the user did to the window: resized it (edges) or moved it
        let (ir, or, k, down) = ctx.input(|i| (i.viewport().inner_rect, i.viewport().outer_rect,
                                               i.viewport().native_pixels_per_point.unwrap_or(1.0), i.pointer.any_down()));
        if let Some(ir) = ir {
            // ended up outside the limits anyway (an old saved size, the system ignoring them): put it back
            let (lo, hi) = (vec2(320.0 * z, 64.0 * z), vec2(1100.0 * z, 124.0 * z));
            let fit = ir.size().clamp(lo, hi);
            if (fit - ir.size()).length() > 1.0 && now > self.x.ov.settle {
                ctx.send_viewport_cmd(ViewportCommand::InnerSize(fit));
                self.x.ov.settle = now + 0.3;
            }
            if now > self.x.ov.settle {
                let sz = ir.size();
                if (sz.x - self.x.ov.size.x).abs() > 1.5 {
                    self.s.set("overlay_w", json!(sz.x.round()));
                    self.x.ov.dirty_at = now;
                }
                if (sz.y - self.x.ov.size.y).abs() > 1.5 {
                    self.s.set("overlay_h", json!(sz.y.round()));
                    self.x.ov.dirty_at = now;
                }
                self.x.ov.size = sz;
            }
        }
        if let Some(or) = or {
            if self.x.ov.last_pos.is_some_and(|q| q != or.min) {
                self.x.ov.dirty_at = now;
            }
            self.x.ov.last_pos = Some(or.min);
            if self.x.ov.dirty_at > 0.0 && now - self.x.ov.dirty_at > 0.6 && !down {
                self.x.ov.dirty_at = 0.0;
                self.s.set("overlay_pos", json!([(or.min.x * k).round(), (or.min.y * k).round()]));
                self.s.save();
            }
        }
        // the lyric line (synced lyrics only)
        let t = self.current().cloned();
        let mut around: Option<(String, String)> = None;
        if self.s.bool("overlay_lyrics") && t.is_some() {
            self.load_lyrics();
            if let Some((id, Some(l))) = &self.lyr {
                if t.as_ref().is_some_and(|t| &t.id == id) {
                    if let Some(i) = lyrics::current_line(l, self.lyr_pos()) {
                        let cur = l.lines[i].1.trim().to_string();
                        if !cur.is_empty() {
                            let next = l.lines.get(i + 1).map(|x| x.1.trim().to_string()).unwrap_or_default();
                            around = Some((cur, next));
                        }
                    }
                }
            }
        }
        let lyr_on = around.is_some();
        if lyr_on != self.x.ov.lyr_on {
            self.x.ov.lyr_on = lyr_on;
            if self.s.get("overlay_h").is_null() {
                let (w, h, _) = self.ov_geometry();
                self.x.ov.size = vec2(w, h);
                self.x.ov.settle = now + 0.8;
                ctx.send_viewport_cmd(ViewportCommand::InnerSize(vec2(w, h)));
            }
        }
        let alpha = self.s.f64("overlay_alpha").clamp(0.4, 1.0) as f32;
        let playing = !self.paused && !self.idle;
        egui::CentralPanel::default().frame(egui::Frame::NONE).show(ctx, |ui| {
            ui.set_opacity(alpha);
            let full = ctx.screen_rect();
            #[allow(non_snake_case)]
            let Z = |v: f32| (v * z).round().max(1.0);
            let line = mix(p.card, p.fg, 0.14);
            if win::round_corners(self.x.ov.hwnd, (Z(20.0) * ctx.pixels_per_point()).round() as i32, rgb(line)) {
                ui.painter().rect_filled(full, 0.0, p.card); // Windows rounds the corners and draws the border
            } else if cfg!(windows) {
                ui.painter().rect_filled(full, 0.0, p.card); // clipped to its rounded shape: fill it to the edge
            } else {
                ui.painter().rect(full.shrink(0.5), Z(20.0), p.card, Stroke::new(1.0_f32, line), StrokeKind::Inside);
            }
            // background: drag to move, edges to resize, wheel for volume, right-click for options
            let bg = ui.interact(full, Id::new("ov-bg"), Sense::click_and_drag());
            let edge = ctx.input(|i| i.pointer.hover_pos()).and_then(|q| edge_of(full, q, 8.0));
            if bg.hovered() || bg.dragged() {
                if let Some(e) = edge {
                    ctx.set_cursor_icon(e.1);
                }
            }
            if bg.drag_started_by(egui::PointerButton::Primary) {
                match edge {
                    Some((d, _)) => ctx.send_viewport_cmd(ViewportCommand::BeginResize(d)),
                    None => ctx.send_viewport_cmd(ViewportCommand::StartDrag),
                }
            }
            if bg.secondary_clicked() {
                self.overlay_menu();
            }
            if ui.rect_contains_pointer(full) {
                self.x.ov.scroll += ctx.input(|i| i.raw_scroll_delta.y);
                while self.x.ov.scroll.abs() >= 30.0 {
                    let d = self.x.ov.scroll.signum();
                    self.x.ov.scroll -= d * 30.0;
                    self.vol_step(4.0 * d as f64);
                }
            }
            // layout: what fits. A custom height hides the visualizer first, then the 2nd lyric line, then the top buttons.
            let prog_h = Z(3.0).max(3.0);
            let inner = Rect::from_min_max(full.min + vec2(Z(12.0), Z(10.0)), pos2(full.right() - Z(12.0), full.bottom() - Z(9.0) - prog_h - Z(6.0)));
            let ih = inner.height();
            let lines = Z(20.0) + Z(16.0);
            let (want_next, want_viz, want_top, cov) = if self.s.get("overlay_h").is_null() {
                (lyr_on, true, true, Z(64.0))
            } else {
                let wn = lyr_on && ih >= lines + Z(15.0);
                (wn, ih >= lines + if wn { Z(15.0) } else { 0.0 } + Z(26.0), ih >= Z(56.0), ih.clamp(Z(28.0), Z(64.0)))
            };
            // cover
            let cr = Rect::from_min_size(pos2(inner.left(), inner.center().y - cov / 2.0), vec2(cov, cov));
            self.cover(ui, cr, t.as_ref().and_then(|t| t.thumb.as_deref()), (cov * k).max(64.0) as u32, Z(10.0) * cov / Z(64.0));
            // controls (right)
            let (b30, b34, b22) = (Z(30.0), Z(34.0), Z(22.0));
            let ctl_w = b30 * 2.0 + b34 + Z(4.0);
            let col_h = b34 + if want_top { b22 + Z(2.0) } else { 0.0 };
            let mut y = inner.center().y - col_h / 2.0;
            let cx = inner.right() - ctl_w;
            if want_top {
                let close = Rect::from_min_size(pos2(inner.right() - b22, y), vec2(b22, b22));
                let open = close.translate(vec2(-b22, 0.0));
                if self.small_btn(ui, open, ph::ARROWS_OUT_SIMPLE, Z(12.0), p.dim, "ov-open") {
                    self.show_window();
                }
                if self.small_btn(ui, close, ph::X, Z(12.0), p.dim, "ov-close") {
                    self.toggle_overlay();
                    return;
                }
                y += b22 + Z(2.0);
            }
            let prev = Rect::from_min_size(pos2(cx, y + (b34 - b30) / 2.0), vec2(b30, b30));
            let play = Rect::from_min_size(pos2(prev.right() + Z(2.0), y), vec2(b34, b34));
            let next = Rect::from_min_size(pos2(play.right() + Z(2.0), prev.top()), vec2(b30, b30));
            if self.small_btn(ui, prev, ph::SKIP_BACK, Z(16.0), p.fg, "ov-prev") {
                self.prev();
            }
            let pr = ui.interact(play, Id::new("ov-play"), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand);
            ui.painter().circle_filled(play.center(), play.width() / 2.0 - if pr.hovered() { 0.0 } else { 1.0 }, p.accent);
            let g = if playing || (self.loading && !self.paused) { ph::PAUSE } else { ph::PLAY };
            ui.painter().text(play.center() + vec2(if g == ph::PLAY { Z(1.0) } else { 0.0 }, 0.0), Align2::CENTER_CENTER, g, icon_font(Z(15.0), true), p.on_accent);
            if pr.clicked() {
                self.toggle();
            }
            if self.small_btn(ui, next, ph::SKIP_FORWARD, Z(16.0), p.fg, "ov-next") {
                self.next(false);
            }
            // song, artist (or the lyric line), visualizer
            let mx = cr.right() + Z(12.0);
            let mw = (cx - Z(6.0) - mx).max(20.0);
            let mut my = inner.top();
            let title = t.as_ref().map_or("Audex".to_string(), |t| t.title.clone());
            paint_line(ui, pos2(mx, my + Z(1.0)), &title, bold(Z(14.0)), p.fg, mw);
            my += Z(20.0);
            match &around {
                Some((cur, nxt)) => {
                    paint_line(ui, pos2(mx, my), &format!("{} {cur}", ph::MUSIC_NOTE), body(Z(11.0)), p.accent, mw);
                    my += Z(16.0);
                    if want_next {
                        paint_line(ui, pos2(mx, my), nxt, body(Z(11.0)), p.faint, mw);
                        my += Z(15.0);
                    }
                }
                None => {
                    let artist = t.as_ref().map_or("Nothing playing".to_string(), |t| t.artist.clone());
                    paint_line(ui, pos2(mx, my), &artist, body(Z(11.0)), p.dim, mw);
                    my += Z(16.0);
                }
            }
            if want_viz {
                let vr = Rect::from_min_size(pos2(mx, my + 4.0), vec2(mw, Z(22.0)));
                self.paint_bars(ui, vr);
            }
            // progress
            let py = full.bottom() - Z(9.0) - prog_h / 2.0;
            let (x0, x1) = (full.left() + Z(18.0), full.right() - Z(18.0));
            let frac = if self.dur > 0.0 { (self.pos / self.dur).clamp(0.0, 1.0) as f32 } else { 0.0 };
            ui.painter().line_segment([pos2(x0, py), pos2(x1, py)], Stroke::new(prog_h, p.card2));
            if frac > 0.0 {
                ui.painter().line_segment([pos2(x0, py), pos2(x0 + (x1 - x0) * frac, py)], Stroke::new(prog_h, p.accent));
            }
        });
        if self.viz_on && playing {
            if self.page != Page::Now || !win::is_visible(self.hwnd) {
                for v in &mut self.viz {
                    *v *= 0.96;
                }
            }
            ctx.request_repaint_after(std::time::Duration::from_millis(33));
        } else {
            ctx.request_repaint_after(std::time::Duration::from_millis(if playing { 250 } else { 600 }));
        }
    }

    /// The overlay's spectrum: bars mirrored around a line, with a softer reflection below.
    fn paint_bars(&self, ui: &egui::Ui, r: Rect) {
        let p = self.pal;
        let n = ((r.width() / 7.5) as usize).clamp(18, 64);
        let slot = r.width() / n as f32;
        let lw = (slot * 0.5).max(2.0);
        let below = 0.6;
        let mid = r.top() + r.height() / (1.0 + below);
        let up = mid - r.top();
        for i in 0..n {
            let f = i as f32 / (n - 1) as f32;
            let band = f * 9.0;
            let (a, b) = (band.floor() as usize, (band.floor() as usize + 1).min(9));
            let v = self.viz[a] + (self.viz[b] - self.viz[a]) * band.fract();
            let col = mix(p.accent, p.accent2, ((f - 0.5).abs() * 2.0).min(1.0));
            let x = r.left() + slot * (i as f32 + 0.5);
            let hu = (v * up).max(lw * 0.6);
            ui.painter().line_segment([pos2(x, mid - hu), pos2(x, mid)], Stroke::new(lw, col));
            ui.painter().line_segment([pos2(x, mid + 1.0), pos2(x, mid + 1.0 + hu * below)], Stroke::new(lw, mix(p.card, col, 0.35)));
        }
    }

    fn small_btn(&self, ui: &egui::Ui, r: Rect, glyph: &str, size: f32, color: Color32, id: &str) -> bool {
        let resp = ui.interact(r, Id::new(id), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand);
        if resp.hovered() {
            ui.painter().rect_filled(r, r.width() * 0.3, self.pal.hover);
        }
        ui.painter().text(r.center(), Align2::CENTER_CENTER, glyph, icon_font(size, false), color);
        resp.clicked()
    }

    fn overlay_menu(&mut self) {
        let mut items: Vec<(String, Option<Act>)> = vec![
            ("Open Audex".into(), Some(Box::new(|a: &mut App| a.show_window()))),
            ("Play / Pause".into(), Some(Box::new(|a: &mut App| a.toggle()))),
            ("Next".into(), Some(Box::new(|a: &mut App| a.next(false)))),
            ("-".into(), None),
        ];
        let cur = self.s.str("overlay_size");
        let mut checked = None;
        for (name, _) in OVERLAY_SIZES {
            if name == cur {
                checked = Some(items.len());
            }
            items.push((format!("Size: {name}"), Some(Box::new(move |a: &mut App| a.set_overlay_size(name)))));
        }
        if !self.s.get("overlay_w").is_null() || !self.s.get("overlay_h").is_null() {
            let c2 = cur.clone();
            items.push(("Reset size".into(), Some(Box::new(move |a: &mut App| a.set_overlay_size(&c2)))));
        }
        items.push(("-".into(), None));
        for pct in [100, 90, 80, 65] {
            items.push((format!("Opacity {pct}%"), Some(Box::new(move |a: &mut App| a.set_overlay_alpha(pct as f64 / 100.0)))));
        }
        items.push(("-".into(), None));
        items.push(("Close overlay".into(), Some(Box::new(|a: &mut App| a.toggle_overlay()))));
        self.native_menu(items, checked);
    }

    // ------------------------------------------------------------------ taskbar player
    /// Where the taskbar player goes (pixels), or None when it shouldn't show (taskbar on a side / auto-hidden).
    fn tb_geo(&mut self) -> Option<(i32, i32, i32, i32)> {
        let ((l, t, r, b), tray_left, light, widgets) = win::taskbar_info()?;
        self.x.tb.light = light;
        if r - l < b - t {
            return None;
        }
        let tbh = b - t;
        let sh = (self.x.screen.y * self.x.ppp) as i32;
        if tbh < 24 || (sh > 100 && t >= sh - 4) {
            return None;
        }
        let sc = self.x.ppp.max(0.5);
        let h = (tbh - 2 * 4.max((tbh as f32 * 0.12) as i32)).max(30);
        let ideal = (h as f32 * 7.4) as i32;
        let least = (h as f32 * 4.2) as i32; // cover, a short title and the three buttons
        let y = t + (tbh - h) / 2;
        let gap = (10.0 * sc) as i32;
        let tray = tray_left.unwrap_or(r - (250.0 * sc) as i32);
        // the free stretches left and right of the taskbar's own buttons (asked from Windows itself;
        // a rough guess until the first answer comes in)
        let (left_free, right_free) = match win::taskbar_buttons() {
            Some((lo, hi, wr)) => ((wr.max(l) + gap, lo - gap), (hi + gap, tray - gap)),
            None => {
                let wl = l + (12.0 * sc) as i32 + if widgets { (150.0 * sc) as i32 } else { 0 };
                let mid = (l + r) / 2;
                ((wl, mid - (300.0 * sc) as i32), (mid + (300.0 * sc) as i32, tray - gap))
            }
        };
        let fit = |(a, b): (i32, i32)| (b - a >= least).then(|| (b - a).min(ideal));
        let left_first = self.s.str("taskbar_side") == "left";
        let order = if left_first { [(left_free, true), (right_free, false)] } else { [(right_free, false), (left_free, true)] };
        // your side if the player fits there, else the other side; narrower when it has to be
        let ((a, b), on_left, w) = order.iter().find_map(|(span, lft)| fit(*span).map(|w| (*span, *lft, w)))?;
        let x = if on_left { a } else { b - w };
        Some((x, y, w, h))
    }

    /// Every half second: follow the taskbar, stay above it, hide for fullscreen apps and Chill mode.
    pub(super) fn tb_tick(&mut self) {
        let hw = self.x.tb.hwnd;
        if hw == 0 || core::now() - self.x.tb.last < 0.5 {
            return;
        }
        self.x.tb.last = core::now();
        let hide = !self.x.tb.on || self.chill || win::fullscreen_app_in_front();
        let geo = if hide { None } else { self.tb_geo() };
        match geo {
            None => {
                if self.x.tb.shown {
                    win::place(hw, None, Some(false));
                    self.x.tb.shown = false;
                }
            }
            Some(g) => {
                let moved = self.x.tb.geo != Some(g);
                self.x.tb.geo = Some(g);
                win::place(hw, moved.then_some(g), Some(true));
                if !self.x.tb.shown || moved {
                    self.x.tb.shown = true;
                    self.ctx.request_repaint_of(tb_id());
                }
            }
        }
    }

    fn tb_buttons(full: Rect) -> [(usize, Rect); 3] {
        let h = full.height();
        let b = h * 0.74;
        let gap = h * 0.06;
        let mut x = full.right() - h * 0.14 - b;
        let mut out = [(0, Rect::NOTHING); 3];
        for (k, i) in [2usize, 1, 0].into_iter().enumerate() {
            out[2 - k] = (i, Rect::from_min_size(pos2(x, full.top() + (h - b) / 2.0), vec2(b, b)));
            x -= b + gap;
        }
        out
    }

    fn taskbar_ui(&mut self, ctx: &Context) {
        self.tick();
        self.img.pump(ctx);
        if !self.x.tb.shown {
            return;
        }
        let dark = !self.x.tb.light;
        let (bgc, line, fgc, dimc, hov) = if dark {
            (c(0x2b2b2b), c(0x3b3b3b), c(0xffffff), c(0xa8a8a8), c(0x3d3d3d))
        } else {
            (c(0xfbfbfb), c(0xdcdcdc), c(0x1a1a1a), c(0x616161), c(0xe9e9e9))
        };
        let accent = self.pal.accent;
        let playing = !self.paused && !self.idle;
        let t = self.current().cloned();
        egui::CentralPanel::default().frame(egui::Frame::NONE).show(ctx, |ui| {
            let full = ctx.screen_rect();
            let h = full.height();
            let rad = (h * 0.24).max(6.0);
            // Windows rounds the corners (and draws the border) or clips the window to its shape: fill to the edge
            win::round_corners(self.x.tb.hwnd, (rad * ctx.pixels_per_point()).round() as i32, rgb(line));
            ui.painter().rect_filled(full, 0.0, bgc);
            let pad = h * 0.16;
            let cs = h - 2.0 * pad;
            let cr = Rect::from_min_size(full.min + vec2(pad, pad), vec2(cs, cs));
            match t.as_ref().and_then(|t| t.thumb.as_deref()).map(|u| crate::images::key(u, 120)).and_then(|u| self.img.get(&u)) {
                Some((tex, _)) => {
                    egui::Image::new((tex, cr.size())).corner_radius(cs / 6.0).paint_at(ui, cr);
                }
                None => {
                    ui.painter().text(cr.center(), Align2::CENTER_CENTER, ph::MUSIC_NOTE, icon_font(cs * 0.6, false), dimc);
                }
            }
            let btns = Self::tb_buttons(full);
            let tx = cr.right() + h * 0.24;
            let room = (btns[0].1.left() - tx - h * 0.14).max(20.0);
            let (title, artist) = t.as_ref().map_or(("Audex".to_string(), "Nothing playing".to_string()), |t| (t.title.clone(), t.artist.clone()));
            let g1 = super::one_line(ui, &title, bold((h * 0.3).max(10.0)), fgc, room);
            ui.painter().galley(pos2(tx, full.top() + h * 0.33 - g1.size().y / 2.0), g1, fgc);
            let g2 = super::one_line(ui, &artist, body((h * 0.26).max(9.0)), dimc, room);
            ui.painter().galley(pos2(tx, full.top() + h * 0.68 - g2.size().y / 2.0), g2, dimc);
            let hp = ctx.input(|i| i.pointer.hover_pos());
            let hit = hp.and_then(|q| btns.iter().find(|b| b.1.contains(q)).map(|b| b.0));
            if hit != self.x.tb.hover {
                self.x.tb.hover = hit;
            }
            for (i, r) in btns {
                if hit == Some(i) {
                    ui.painter().circle_filled(r.center(), r.width() / 2.0, hov);
                }
                let (g, f, sz) = match i {
                    0 => (ph::SKIP_BACK, true, 0.46),
                    1 => (if playing { ph::PAUSE } else { ph::PLAY }, true, 0.56),
                    _ => (ph::SKIP_FORWARD, true, 0.46),
                };
                ui.painter().text(r.center(), Align2::CENTER_CENTER, g, icon_font(r.width() * sz, f), fgc);
            }
            let frac = if self.dur > 0.0 { (self.pos / self.dur).clamp(0.0, 1.0) as f32 } else { 0.0 };
            if frac > 0.0 {
                let y = full.bottom() - 2.0;
                ui.painter().line_segment([pos2(full.left() + rad, y), pos2(full.left() + rad + (full.width() - 2.0 * rad) * frac, y)], Stroke::new(2.0_f32, accent));
            }
            let resp = ui.interact(full, Id::new("tb-bg"), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand);
            if resp.clicked() {
                match hit {
                    Some(0) => self.prev(),
                    Some(1) => self.toggle(),
                    Some(_) => self.next(false),
                    None => self.show_window(),
                }
            }
            if resp.secondary_clicked() {
                let right = self.s.str("taskbar_side") != "left";
                self.native_menu(vec![
                    ("Open Audex".into(), Some(Box::new(|a: &mut App| a.show_window()))),
                    ("-".into(), None),
                    ("Next to the clock".into(), Some(Box::new(|a: &mut App| a.set_taskbar_side("right")))),
                    ("Left side of the taskbar".into(), Some(Box::new(|a: &mut App| a.set_taskbar_side("left")))),
                    ("-".into(), None),
                    ("Hide taskbar player".into(), Some(Box::new(|a: &mut App| a.toggle_taskbar()))),
                ], Some(if right { 2 } else { 3 }));
            }
            if resp.hovered() {
                self.x.tb.scroll += ctx.input(|i| i.raw_scroll_delta.y);
                while self.x.tb.scroll.abs() >= 30.0 {
                    let d = self.x.tb.scroll.signum();
                    self.x.tb.scroll -= d * 30.0;
                    self.vol_step(4.0 * d as f64);
                }
            }
        });
        ctx.request_repaint_after(std::time::Duration::from_millis(if playing { 500 } else { 1000 }));
    }

    fn set_taskbar_side(&mut self, side: &str) {
        self.s.set("taskbar_side", json!(side));
        self.s.save();
        self.x.tb.last = 0.0;
        self.x.tb.geo = None;
        self.tb_tick();
    }
}

/// Which edge(s) of `r` the point is on, as a resize direction + cursor.
fn edge_of(r: Rect, q: egui::Pos2, m: f32) -> Option<(egui::ResizeDirection, egui::CursorIcon)> {
    use egui::{CursorIcon as C, ResizeDirection as D};
    let (l, rt) = (q.x - r.left() <= m, r.right() - q.x <= m);
    let (t, b) = (q.y - r.top() <= m, r.bottom() - q.y <= m);
    Some(match (l, rt, t, b) {
        (true, _, true, _) => (D::NorthWest, C::ResizeNwSe),
        (_, true, _, true) => (D::SouthEast, C::ResizeNwSe),
        (_, true, true, _) => (D::NorthEast, C::ResizeNeSw),
        (true, _, _, true) => (D::SouthWest, C::ResizeNeSw),
        (true, ..) => (D::West, C::ResizeHorizontal),
        (_, true, ..) => (D::East, C::ResizeHorizontal),
        (_, _, true, _) => (D::North, C::ResizeVertical),
        (_, _, _, true) => (D::South, C::ResizeVertical),
        _ => return None,
    })
}

/// 0xRRGGBB of a colour (for Windows' own window border).
fn rgb(c: Color32) -> u32 {
    ((c.r() as u32) << 16) | ((c.g() as u32) << 8) | c.b() as u32
}
