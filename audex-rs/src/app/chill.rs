//! Chill mode: a clean fullscreen "just vibing" screen with a big clock, the cover, title, live lyrics and a
//! soft visualizer. Keeps the screen awake, hides the mouse, and drifts slowly so nothing burns into OLED
//! screens. Drawn in the main window, switched to fullscreen.

use super::{bold, body, icon_font, win, App};
use crate::core;
use crate::lyrics;
use egui::epaint::{Mesh, Vertex, WHITE_UV};
use egui::{pos2, vec2, Align2, Color32, Context, FontId, Key, Painter, Pos2, Rect, Sense, Stroke};
use egui_phosphor::regular as ph;
use serde_json::json;

use crate::theme::mix;

#[derive(Default)]
pub(crate) struct Chill {
    was_hidden: bool,
    wake_until: f64,
    last_mouse: Option<Pos2>,
    /// the lyric line shown, and when it last moved on by one (for the slide)
    line: Option<usize>,
    slide: Option<(f64, usize)>,
    scroll: f32,
}

fn grey(v: u32) -> Color32 {
    crate::theme::c(v)
}

/// A lyric line laid out word by word so the word being sung lights up (karaoke sweep).
/// Returns the rect the words took.
#[allow(clippy::too_many_arguments)]
pub(super) fn word_line(p: &Painter, text: &str, at: Pos2, font: FontId, width: f32, center: bool, middle: bool,
                        progress: f32, sung: Color32, todo: Color32) -> Rect {
    let words: Vec<&str> = if text.split_whitespace().next().is_none() { vec!["♪"] } else { text.split_whitespace().collect() };
    let (space, lh) = p.fonts(|f| (f.glyph_width(&font, ' '), f.row_height(&font)));
    let galleys: Vec<_> = words.iter().map(|w| p.layout_no_wrap(w.to_string(), font.clone(), Color32::WHITE)).collect();
    let mut rows: Vec<Vec<(usize, f32)>> = vec![vec![]];
    let mut rw = vec![0.0f32];
    for (i, g) in galleys.iter().enumerate() {
        let ww = g.size().x;
        if !rows.last().unwrap().is_empty() && rw.last().unwrap() + space + ww > width {
            rows.push(vec![]);
            rw.push(0.0);
        }
        let r = rows.len() - 1;
        if !rows[r].is_empty() {
            rw[r] += space;
        }
        rows[r].push((i, rw[r]));
        rw[r] += ww;
    }
    let mut y = at.y;
    if middle {
        y -= rows.len() as f32 * lh / 2.0;
    }
    let total = words.iter().map(|w| w.chars().count()).sum::<usize>().max(1) as f32;
    let mut done = 0usize;
    let mut out = Rect::NOTHING;
    for (r, row) in rows.iter().enumerate() {
        let ox = if center { at.x - rw[r] / 2.0 } else { at.x };
        for &(i, off) in row {
            let n = words[i].chars().count();
            let (a, b) = (done as f32 / total, (done + n) as f32 / total);
            done += n;
            let col = if progress >= b {
                sung
            } else if progress <= a {
                todo
            } else {
                mix(todo, sung, ((progress - a) / (b - a).max(1e-6) * 1.4).min(1.0))
            };
            let pos = pos2(ox + off, y + r as f32 * lh);
            out = out.union(Rect::from_min_size(pos, galleys[i].size()));
            p.galley_with_override_text_color(pos, galleys[i].clone(), col);
        }
    }
    out
}

/// Darkens the edges: transparent in the middle, black in the corners.
fn vignette(p: &Painter, r: Rect) {
    let mut m = Mesh::default();
    let rings = [(0.5f32, 0u8), (0.95, 150), (1.6, 255)];
    let n = 64;
    let c = r.center();
    for (k, (f, a)) in rings.iter().enumerate() {
        for i in 0..n {
            let t = i as f32 / n as f32 * std::f32::consts::TAU;
            let pt = pos2(c.x + t.cos() * r.width() / 2.0 * f, c.y + t.sin() * r.height() / 2.0 * f);
            m.vertices.push(Vertex { pos: pt, uv: WHITE_UV, color: Color32::from_black_alpha(*a) });
        }
        if k > 0 {
            let (b0, b1) = (((k - 1) * n) as u32, (k * n) as u32);
            for i in 0..n as u32 {
                let j = (i + 1) % n as u32;
                m.add_triangle(b0 + i, b0 + j, b1 + i);
                m.add_triangle(b0 + j, b1 + j, b1 + i);
            }
        }
    }
    p.with_clip_rect(r).add(m);
}

fn ease(f: f32) -> f32 {
    if f < 0.5 { 4.0 * f * f * f } else { 1.0 - (-2.0 * f + 2.0).powi(3) / 2.0 }
}

impl App {
    pub(super) fn toggle_chill(&mut self) {
        let root = egui::ViewportId::ROOT;
        if self.chill {
            self.chill = false;
            self.ctx.send_viewport_cmd_to(root, egui::ViewportCommand::Fullscreen(false));
            self.ctx.send_viewport_cmd_to(root, egui::ViewportCommand::CursorVisible(true));
            if self.x.chill.was_hidden {
                win::hide_window(self.hwnd);
            }
            if self.x.ov.on {
                self.ov_apply(); // the overlay comes back
            }
        } else {
            self.chill = true;
            self.x.chill = Chill { was_hidden: !win::is_visible(self.hwnd), wake_until: core::now() + 3.0, ..Default::default() };
            if self.x.ov.on {
                self.ov_hide();
            }
            self.show_window();
            self.ctx.send_viewport_cmd_to(root, egui::ViewportCommand::Fullscreen(true));
            self.load_lyrics();
        }
        self.x.tb.last = 0.0;
        self.update_viz();
        self.ctx.request_repaint_of(root);
    }

    pub(super) fn sleep_label(&self) -> String {
        if self.sleep_eos {
            return "☾  SLEEP AFTER THIS SONG".into();
        }
        match self.sleep_at {
            Some(at) => format!("☾  SLEEP IN {} MIN", (((at - core::now()) / 60.0).floor() as i64 + 1).max(1)),
            None => String::new(),
        }
    }

    pub(super) fn chill_ui(&mut self, ctx: &Context) {
        let now = core::now();
        let playing = !self.paused && !self.idle;
        // keys
        let (esc, sp, right, left, up, down, l, dbl, mouse) = ctx.input(|i| (
            i.key_pressed(Key::Escape) || i.key_pressed(Key::F11), i.key_pressed(Key::Space),
            i.key_pressed(Key::ArrowRight), i.key_pressed(Key::ArrowLeft), i.key_pressed(Key::ArrowUp),
            i.key_pressed(Key::ArrowDown), i.key_pressed(Key::L),
            i.pointer.button_double_clicked(egui::PointerButton::Primary), i.pointer.latest_pos()));
        if esc || dbl {
            self.toggle_chill();
            return;
        }
        if sp {
            self.toggle();
        }
        if right {
            self.next(false);
        }
        if left {
            self.prev();
        }
        if up {
            self.vol_step(5.0);
        }
        if down {
            self.vol_step(-5.0);
        }
        if l {
            self.chill_toggle_view();
        }
        self.x.chill.scroll += ctx.input(|i| i.raw_scroll_delta.y);
        while self.x.chill.scroll.abs() >= 30.0 {
            let d = self.x.chill.scroll.signum();
            self.x.chill.scroll -= d * 30.0;
            self.vol_step(4.0 * d as f64);
        }
        if mouse.is_some() && mouse != self.x.chill.last_mouse {
            if self.x.chill.last_mouse.is_some() {
                self.x.chill.wake_until = now + 3.0;
            }
            self.x.chill.last_mouse = mouse;
        }
        let awake_ui = now < self.x.chill.wake_until;
        if !awake_ui {
            ctx.set_cursor_icon(egui::CursorIcon::None);
        }
        let t = self.current().cloned();
        let thumb = t.as_ref().and_then(|t| t.thumb.clone());
        let big = thumb.as_deref().map(|u| crate::images::sized(u, 544));
        let (tiny, colour) = match &big {
            Some(u) => (self.img.tiny(u), self.img.colour(u)),
            None => (None, None),
        };
        let base = colour.unwrap_or(self.pal.accent);
        let lyrics_view = self.s.str("chill_view") == "lyrics";
        // lyrics around the current line
        let lyr = self.lyr.clone().filter(|(id, _)| t.as_ref().is_some_and(|t| &t.id == id));
        let synced = lyr.as_ref().and_then(|l| l.1.clone()).filter(|l| l.synced);
        let lpos = self.lyr_pos();
        let cur = synced.as_ref().and_then(|l| lyrics::current_line(l, lpos));
        if cur != self.x.chill.line {
            if let (Some(a), Some(b)) = (self.x.chill.line, cur) {
                if b == a + 1 {
                    self.x.chill.slide = Some((now, a));
                }
            }
            self.x.chill.line = cur;
        }
        let line_text = |i: Option<usize>| -> String {
            match (i, &synced) {
                (Some(i), Some(l)) => l.lines.get(i).map(|x| x.1.trim().to_string()).unwrap_or_default(),
                _ => String::new(),
            }
        };
        let mut animating = false;
        egui::CentralPanel::default().frame(egui::Frame::NONE.fill(Color32::BLACK)).show(ctx, |ui| {
            let full = ctx.screen_rect();
            let (w, h) = (full.width().max(400.0), full.height().max(300.0));
            let p = ui.painter().clone();
            // backdrop: the cover blown up into a soft colour field, darkened, with a vignette
            match tiny {
                Some(tex) => {
                    p.image(tex, full, Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)), Color32::from_gray(107));
                }
                None => {
                    p.rect_filled(full, 0.0, mix(self.pal.bg, Color32::BLACK, 0.4));
                    for k in 0..10 {
                        let f = 1.0 - k as f32 / 10.0;
                        p.circle_filled(full.min + vec2(w * 0.06, h * 0.03), h * 0.5 * f, mix(Color32::BLACK, self.pal.accent, 0.5).gamma_multiply(0.06));
                        p.circle_filled(full.min + vec2(w * 0.2, h * 0.19), h * 0.4 * f, mix(Color32::BLACK, self.pal.accent2, 0.45).gamma_multiply(0.05));
                    }
                }
            }
            vignette(&p, full);
            // drift a few pixels every 40 s so static text never burns in
            let k = (now / 40.0).floor();
            let d = vec2((10.0 * (k * 1.7).sin()) as f32, (8.0 * (k * 1.3).cos()) as f32);
            let o = full.min + d;
            let pad = w.min(h) * 0.07;
            // clock, date, sleep timer
            let fmt = if self.s.get("clock_24h").as_bool().unwrap_or(true) { "%H:%M" } else { "%-I:%M %p" };
            let nowl = chrono::Local::now();
            p.text(o + vec2(pad, pad), Align2::LEFT_TOP, nowl.format(fmt).to_string(), bold(h * 0.085), Color32::WHITE);
            p.text(o + vec2(pad, pad + h * 0.1), Align2::LEFT_TOP, nowl.format("%A, %d %B").to_string(), body(h * 0.026), grey(0xd8d8e0));
            p.text(o + vec2(w - pad, pad), Align2::RIGHT_TOP, self.sleep_label(), bold(h * 0.022), mix(base, Color32::WHITE, 0.55));
            let cy = h * 0.52;
            let todo_cover = mix(base, Color32::WHITE, 0.42);
            if !lyrics_view {
                let size = (h * 0.4).min(w * 0.28);
                let x0 = w * 0.12;
                let cr = Rect::from_min_size(o + vec2(x0, cy - size / 2.0), vec2(size, size));
                for s in 0..8 {
                    let g = size * 0.14 * (1.0 - s as f32 / 8.0);
                    p.rect_filled(cr.translate(vec2(0.0, size * 0.04)).expand(g), size * 0.08 + g, Color32::from_black_alpha(14));
                }
                match big.as_deref().and_then(|u| self.img.get(u)) {
                    Some((tex, _)) => {
                        egui::Image::new((tex, cr.size())).corner_radius(size * 0.06).paint_at(ui, cr);
                    }
                    None => {
                        p.rect_filled(cr, size * 0.06, mix(self.pal.card2, base, 0.3));
                        p.text(cr.center(), Align2::CENTER_CENTER, ph::MUSIC_NOTES, icon_font(size * 0.3, false), Color32::from_white_alpha(120));
                    }
                }
                let tx = x0 + size + w * 0.04;
                let tw = w - tx - pad;
                let title = t.as_ref().map_or("Nothing playing".to_string(), |t| t.title.clone());
                let tsz = h * if title.chars().count() < 28 { 0.06 } else { 0.045 };
                let g = p.layout(title, bold(tsz), Color32::WHITE, tw);
                let tpos = o + vec2(tx, cy - size * 0.34);
                let tb = g.size().y;
                p.galley(tpos, g, Color32::WHITE);
                let artist = t.as_ref().map_or("Pick something to play".to_string(), |t| t.artist.clone());
                let g = p.layout(artist, body(h * 0.03), grey(0xe6e6ee), tw);
                p.galley(tpos + vec2(0.0, tb + h * 0.012), g, grey(0xe6e6ee));
                // progress
                let py = cy + size * 0.36;
                let x1 = tx + tw.min(w * 0.45);
                let dur = if self.dur > 0.0 { self.dur } else { t.as_ref().map_or(0.0, |t| core::secs(&t.dur)) };
                let pos = if dur > 0.0 { self.pos.min(dur) } else { 0.0 };
                let frac = if dur > 0.0 { (pos / dur) as f32 } else { 0.0 };
                let lw = 3.0f32;
                p.line_segment([o + vec2(tx, py), o + vec2(x1, py)], Stroke::new(lw, grey(0x6b6b78)));
                if frac > 0.0 {
                    p.line_segment([o + vec2(tx, py), o + vec2(tx + (x1 - tx) * frac, py)], Stroke::new(lw, Color32::WHITE));
                }
                p.text(o + vec2(tx, py + 14.0), Align2::LEFT_TOP, core::fmt_time(pos), bold(h * 0.018), grey(0xcfcfd8));
                p.text(o + vec2(x1, py + 14.0), Align2::RIGHT_TOP, core::fmt_time(dur), bold(h * 0.018), grey(0xcfcfd8));
                // the line being sung, then the next one
                if let Some(i) = cur {
                    let txt = line_text(Some(i));
                    if !txt.is_empty() {
                        let prog = synced.as_ref().map_or(0.0, |l| lyrics::line_progress(&l.lines, i, lpos));
                        let r = word_line(&p, &txt, o + vec2(tx, py + h * 0.07), bold(h * 0.032), tw, false, false, prog, Color32::WHITE, todo_cover);
                        let nx = line_text(Some(i + 1));
                        let g = p.layout(nx, bold(h * 0.024), grey(0x9a9aa6), tw);
                        p.galley(pos2(r.left(), r.bottom() + 6.0), g, grey(0x9a9aa6));
                    }
                }
            } else {
                // lyrics view: previous / current / next, gliding up one slot when the song moves on
                let fw = w * 0.8;
                let cx = o.x + w / 2.0;
                let fade = Color32::TRANSPARENT;
                let slots = [(-h * 0.22, h * 0.034, fade), (-h * 0.14, h * 0.04, grey(0x9a9aa6)), (0.0, h * 0.07, Color32::WHITE),
                             (h * 0.15, h * 0.04, grey(0x9a9aa6)), (h * 0.22, h * 0.036, fade)];
                let slide = self.x.chill.slide.filter(|(t0, _)| now - t0 < 0.76);
                match (cur, slide) {
                    (Some(i), Some((t0, a))) => {
                        animating = true;
                        let e = ease(((now - t0) / 0.76) as f32);
                        let prev = |k: Option<usize>| line_text(k);
                        let moves = [(prev(a.checked_sub(1)), 1usize, 0usize), (prev(Some(a)), 2, 1), (prev(Some(i)), 3, 2), (prev(Some(i + 1)), 4, 3)];
                        for (text, sa, sb) in moves {
                            if text.is_empty() {
                                continue;
                            }
                            let (ya, fa, ca) = slots[sa];
                            let (yb, fb, mut cb) = slots[sb];
                            if sb == 2 {
                                cb = grey(0x6e6e7a); // lands as the not-yet-sung colour, so the word sweep takes over smoothly
                            }
                            let col = mix(ca, cb, (e * 1.15).min(1.0));
                            let g = p.layout(text, bold(fa + (fb - fa) * e), col, fw);
                            let y = o.y + cy + ya + (yb - ya) * e - g.size().y / 2.0;
                            p.galley(pos2(cx - g.size().x / 2.0, y), g, col);
                        }
                    }
                    (Some(i), None) => {
                        for (k, slot) in [(i.checked_sub(1), 1usize), (Some(i + 1), 3)] {
                            let text = line_text(k);
                            let (y, f, c) = slots[slot];
                            let g = p.layout(text, bold(f), c, fw);
                            p.galley(pos2(cx - g.size().x / 2.0, o.y + cy + y - g.size().y / 2.0), g, c);
                        }
                        let prog = synced.as_ref().map_or(0.0, |l| lyrics::line_progress(&l.lines, i, lpos));
                        word_line(&p, &line_text(Some(i)), pos2(cx, o.y + cy), bold(h * 0.07), fw, true, true, prog, Color32::WHITE, grey(0x6e6e7a));
                    }
                    (None, _) => {
                        let none = lyr.as_ref().is_some_and(|l| l.1.as_ref().is_none_or(|l| !l.synced));
                        p.text(pos2(cx, o.y + cy), Align2::CENTER_CENTER, if none { "No synced lyrics" } else { "♪" }, bold(h * 0.07), Color32::WHITE);
                    }
                }
                if let Some(t) = &t {
                    p.text(pos2(cx, o.y + h - pad * 2.6), Align2::CENTER_CENTER, core::short(&format!("{}  ·  {}", t.title, t.artist), 90), body(h * 0.022), grey(0xcfcfd8));
                }
            }
            // soft visualizer along the bottom edge
            let n = 72;
            let (vx0, vx1) = (full.left() + w * 0.03, full.left() + w * 0.97);
            let vb = full.bottom() - h * 0.012;
            let vh = h * 0.075;
            let slot = (vx1 - vx0) / n as f32;
            let under = mix(Color32::BLACK, base, 0.2);
            for i in 0..n {
                let f = i as f32 / (n - 1) as f32;
                let band = f * 9.0;
                let (a, b) = (band.floor() as usize, (band.floor() as usize + 1).min(9));
                let v = self.viz[a] + (self.viz[b] - self.viz[a]) * band.fract();
                let taper = 1.0 - 0.7 * ((f - 0.5).abs() * 2.0).powi(2);
                let col = mix(under, mix(Color32::WHITE, base, 0.35), 0.42 - 0.2 * (f - 0.5).abs() * 2.0);
                let x = vx0 + slot * (i as f32 + 0.5);
                let bh = (v * vh * taper).max(2.0);
                p.line_segment([pos2(x, vb - bh), pos2(x, vb)], Stroke::new((slot * 0.46).max(2.0), col));
            }
            // controls (shown when the mouse moves)
            if awake_ui {
                let bsz = h * 0.055;
                let by = full.bottom() - pad * 0.9 - bsz;
                let cx = full.center().x;
                for (k, off) in [(0, -1.6f32), (1, 0.0), (2, 1.6)] {
                    let r = Rect::from_center_size(pos2(cx + off * bsz, by), vec2(bsz, bsz));
                    let resp = ui.interact(r, egui::Id::new(("chill-btn", k)), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand);
                    match k {
                        1 => {
                            p.circle_filled(r.center(), bsz / 2.0, self.pal.accent);
                            let g = if playing { ph::PAUSE } else { ph::PLAY };
                            p.text(r.center(), Align2::CENTER_CENTER, g, icon_font(bsz * 0.42, true), self.pal.on_accent);
                        }
                        _ => {
                            let g = if k == 0 { ph::SKIP_BACK } else { ph::SKIP_FORWARD };
                            p.text(r.center(), Align2::CENTER_CENTER, g, icon_font(bsz * 0.5, true), Color32::WHITE);
                        }
                    }
                    if resp.clicked() {
                        match k {
                            0 => self.prev(),
                            1 => self.toggle(),
                            _ => self.next(false),
                        }
                    }
                }
                let f = bold(h * 0.02);
                let view = if lyrics_view { "COVER VIEW" } else { "LYRICS VIEW" };
                let vr = p.text(pos2(full.right() - pad * 2.6, by), Align2::RIGHT_CENTER, view, f.clone(), Color32::WHITE);
                if ui.interact(vr.expand(6.0), egui::Id::new("chill-view"), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                    self.chill_toggle_view();
                }
                let er = p.text(pos2(full.right() - pad, by), Align2::RIGHT_CENTER, "EXIT  ✕", f, Color32::WHITE);
                if ui.interact(er.expand(6.0), egui::Id::new("chill-exit"), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                    self.toggle_chill();
                    return;
                }
                p.text(pos2(full.left() + pad, by), Align2::LEFT_CENTER, "Space play/pause  ·  ← → skip  ·  ↑ ↓ volume  ·  L lyrics view  ·  Esc exit",
                       body(h * 0.016), grey(0xbdbdc8));
            }
        });
        let fast = animating || (self.viz_on && playing) || (playing && cur.is_some());
        ctx.request_repaint_after(std::time::Duration::from_millis(if fast { 33 } else if awake_ui { 200 } else { 1000 }));
    }

    fn chill_toggle_view(&mut self) {
        let v = if self.s.str("chill_view") == "lyrics" { "cover" } else { "lyrics" };
        self.s.set("chill_view", json!(v));
        self.s.save();
        self.x.chill.slide = None;
    }
}
