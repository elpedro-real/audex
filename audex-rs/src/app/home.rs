//! Home: mood chips, the Featured spotlight, Quick picks, your mixes and YouTube Music's shelves.
use super::{body, bold, core, mix, paint_line, App};
use crate::ytm::{Item, Shelf};
use egui::{pos2, vec2, Align, Align2, Color32, Rect, RichText, Sense, Stroke, StrokeKind, Ui};
use egui_phosphor::regular as ph;

#[derive(Default)]
pub struct Home {
    pub moods: Vec<(String, String)>,
    pub mood: Option<Shelf>,
    pub mood_loading: Option<String>,
    pub error: Option<String>,
}

impl App {
    /// Your mixes (a radio from the last song, one from a random recent one), YouTube Music's Home
    /// and the mood list, all at once.
    pub(super) fn load_home(&mut self) {
        if self.home_state == 1 {
            return;
        }
        self.home_state = 1;
        let hist: Vec<Item> = self.s.get("history").as_array().map(|a| a.iter().filter_map(Item::from_value).take(20).collect()).unwrap_or_default();
        let seed2 = (hist.len() > 3).then(|| {
            use rand::Rng;
            hist[rand::thread_rng().gen_range(2..hist.len())].clone()
        });
        self.task(move |yt| {
            let mut shelves = vec![];
            let radio = |seed: &Item| yt.watch(Some(&seed.id), None, true, 24)
                .map(|w| w.tracks.into_iter().filter(|t| t.id != seed.id).collect::<Vec<_>>());
            if let Some(h) = hist.first() {
                match radio(h) {
                    Ok(tr) if !tr.is_empty() => shelves.push(Shelf { title: "Mixed for you".into(), sub: format!("Because you played {}", h.title), items: tr }),
                    Err(e) => core::log(format!("mix failed: {e}")),
                    _ => {}
                }
                if let Some(s) = &seed2 {
                    if let Ok(tr) = radio(s) {
                        if !tr.is_empty() {
                            let by = if s.artist.is_empty() { &s.title } else { &s.artist };
                            shelves.push(Shelf { title: "Discover".into(), sub: format!("Inspired by {by}"), items: tr });
                        }
                    }
                }
            }
            let mut err = None;
            match yt.home(10) {
                Ok(h) => shelves.extend(h),
                Err(e) => {
                    core::log(format!("home failed: {e}"));
                    err = Some(e);
                }
            }
            let mut moods = yt.moods().unwrap_or_else(|e| {
                core::log(format!("moods failed: {e}"));
                vec![]
            });
            moods.truncate(12);
            Ok((shelves, moods, err))
        }, |a, r| {
            a.home_state = 2;
            if let Ok((shelves, moods, err)) = r {
                a.home = shelves;
                a.x.home.moods = moods;
                a.x.home.error = if a.home.is_empty() { err } else { None };
            }
        });
    }

    fn open_mood(&mut self, mood: Option<(String, String)>) {
        let Some((title, params)) = mood.filter(|(t, _)| self.x.home.mood.as_ref().map(|m| &m.title) != Some(t)) else {
            self.x.home.mood = None;
            return;
        };
        self.x.home.mood_loading = Some(title.clone());
        self.task(move |yt| yt.mood_playlists(&params), move |a, r| {
            if a.x.home.mood_loading.as_deref() != Some(&title) {
                return;
            }
            a.x.home.mood_loading = None;
            match r {
                Ok(items) => a.x.home.mood = Some(Shelf { title, sub: "Playlists for this mood".into(), items }),
                Err(e) => a.toast(&format!("Couldn't load {title}: {e}"), 5.0),
            }
        });
    }

    /// A song plays with its shelf queued after it; anything else opens.
    fn home_activate(&mut self, it: &Item, group: &[Item]) {
        if it.is_song() {
            let i = group.iter().position(|x| x.id == it.id).unwrap_or(0);
            self.play_list(group, i);
        } else {
            self.open_item(it);
        }
    }

    pub(super) fn page_home(&mut self, ui: &mut Ui) {
        let p = self.pal;
        ui.horizontal(|ui| {
            ui.label(RichText::new(core::greeting()).font(bold(30.0)).color(p.fg));
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                let busy = self.home_state == 1;
                if self.pill(ui, &format!("{}  {}", ph::ARROWS_CLOCKWISE, if busy { "Refreshing…" } else { "Refresh mix" }), false).clicked() && !busy {
                    self.load_home();
                }
            });
        });
        ui.label(RichText::new("Fresh picks from YouTube Music, tuned to what you've been playing.").font(body(13.0)).color(p.dim));
        ui.add_space(14.0);
        if self.home_state != 2 && self.home.is_empty() {
            self.spinner_text(ui, "Loading your recommendations…");
            return;
        }
        // mood chips
        if !self.x.home.moods.is_empty() {
            let moods = self.x.home.moods.clone();
            let cur = self.x.home.mood.as_ref().map(|m| m.title.clone());
            let mut pick = None;
            ui.horizontal_wrapped(|ui| {
                if self.pill(ui, "All", cur.is_none()).clicked() {
                    pick = Some(None);
                }
                for (t, prm) in &moods {
                    let loading = self.x.home.mood_loading.as_deref() == Some(t.as_str());
                    if self.pill(ui, &if loading { format!("{t}…") } else { t.clone() }, cur.as_deref() == Some(t.as_str())).clicked() {
                        pick = Some(Some((t.clone(), prm.clone())));
                    }
                }
            });
            if let Some(m) = pick {
                self.open_mood(m);
            }
            ui.add_space(16.0);
        }
        let hist: Vec<Item> = self.s.get("history").as_array().map(|a| a.iter().filter_map(Item::from_value).take(20).collect()).unwrap_or_default();
        let mut shelves = self.home.clone();
        let songs_in = |s: &Shelf| s.items.iter().filter(|x| x.is_song()).count();
        let mut quick = shelves.iter().position(|s| s.title.to_lowercase().contains("quick") && songs_in(s) >= 4)
            .or_else(|| shelves.iter().position(|s| songs_in(s) >= 4)).map(|i| shelves.remove(i));
        let mut recent = hist.clone();
        if quick.is_none() && !recent.is_empty() {
            quick = Some(Shelf { title: "Jump back in".into(), sub: String::new(), items: std::mem::take(&mut recent) });
        }
        // the spotlight
        let mood = self.x.home.mood.clone();
        let hero = match (&mood, &quick) {
            (Some(m), _) if !m.items.is_empty() => Some((m.items[0].clone(), m.items.clone(), m.title.clone())),
            (_, Some(q)) => {
                let songs: Vec<Item> = q.items.iter().filter(|x| x.is_song()).cloned().collect();
                songs.first().map(|s| (s.clone(), songs.clone(), q.title.clone()))
            }
            _ => None,
        };
        if let Some((it, group, label)) = hero {
            for x in group.iter().take(2).filter(|x| x.is_song()) {
                self.res.resolve(&x.id, 2, None);
            }
            self.hero(ui, &it, &group, &label);
            ui.add_space(26.0);
        }
        if let Some(m) = &mood {
            self.shelf_titled(ui, &m.title, &m.sub);
            self.grid(ui, &m.items);
            return;
        }
        if let Some(q) = &quick {
            self.quick_picks(ui, q);
        }
        if !recent.is_empty() {
            self.shelf_titled(ui, "Jump back in", "Recently played");
            self.shelf_row(ui, &recent, "recent");
        }
        if shelves.is_empty() && quick.is_none() {
            let msg = match &self.x.home.error {
                Some(e) => format!("Couldn't reach YouTube Music: {e}"),
                None => "Play a few songs and your mixes will show up here.".into(),
            };
            ui.label(RichText::new(msg).font(body(14.0)).color(p.dim));
        }
        for (i, s) in shelves.iter().enumerate() {
            self.shelf_titled(ui, &s.title, &s.sub);
            self.shelf_row(ui, &s.items, &format!("home{i}"));
        }
        ui.add_space(20.0);
    }

    fn shelf_titled(&self, ui: &mut Ui, title: &str, sub: &str) {
        let p = self.pal;
        ui.add_space(8.0);
        ui.horizontal(|ui| {
            ui.label(RichText::new(title).font(bold(20.0)).color(p.fg));
            if !sub.is_empty() {
                ui.add(egui::Label::new(RichText::new(sub).font(body(11.5)).color(p.faint)).truncate());
            }
        });
        ui.add_space(10.0);
    }

    /// The Featured card: cover, title, and Play now / Start radio / Chill mode.
    fn hero(&mut self, ui: &mut Ui, it: &Item, group: &[Item], label: &str) {
        let p = self.pal;
        let w = ui.available_width();
        let h = 196.0;
        let (rect, _) = ui.allocate_exact_size(vec2(w, h), Sense::hover());
        let col = it.thumb.as_deref().map(|u| crate::images::sized(u, 400)).and_then(|u| self.img.colour(&u)).unwrap_or(p.accent);
        let (a, b) = if p.light { (mix(Color32::WHITE, col, 0.28), mix(Color32::WHITE, p.accent2, 0.18)) }
                     else { (mix(p.card, col, 0.42), mix(p.card, p.accent2, 0.2)) };
        gradient_card(ui.painter(), rect, a, b, 20);
        let painter = ui.painter();
        painter.rect_stroke(rect, 20.0, Stroke::new(1.0_f32, mix(a, p.fg, 0.12)), StrokeKind::Inside);
        let cs = h - 52.0;
        let cr = Rect::from_min_size(pos2(rect.left() + 26.0, rect.top() + (h - cs) / 2.0), vec2(cs, cs));
        self.cover(ui, cr, it.thumb.as_deref(), 400, cs * 0.08);
        let cresp = ui.interact(cr, ui.id().with(("hero-cover", &it.id)), Sense::click());
        let tx = cr.right() + 24.0;
        let tw = rect.right() - tx - 30.0;
        let top = cr.top();
        let chip = format!("Featured{}", if label.is_empty() { String::new() } else { format!("  ·  {label}") });
        let g = super::one_line(ui, &chip, bold(11.0), p.fg, tw - 30.0);
        let chip_r = Rect::from_min_size(pos2(tx, top + 2.0), vec2(g.size().x + 24.0, 24.0));
        let dark = if p.light { Color32::WHITE } else { Color32::BLACK };
        ui.painter().rect(chip_r, 12.0, mix(a, dark, 0.35), Stroke::new(1.0_f32, mix(a, p.fg, 0.2)), StrokeKind::Inside);
        ui.painter().galley(pos2(tx + 12.0, chip_r.center().y - g.size().y / 2.0), g, p.fg);
        let tsize = if it.title.chars().count() < 34 { 26.0 } else { 21.0 };
        let tr = paint_line(ui, pos2(tx, top + 38.0), &it.title, bold(tsize), p.fg, tw);
        let sub = [it.artist.clone(), if it.is_song() { it.album.clone() } else { title_case(&it.kind) }]
            .into_iter().filter(|x| !x.is_empty()).collect::<Vec<_>>().join(" • ");
        paint_line(ui, pos2(tx, tr.bottom() + 4.0), &sub, body(14.0), mix(a, p.fg, 0.75), tw);
        let by = cr.bottom() - 36.0;
        let mut bar = ui.new_child(egui::UiBuilder::new().max_rect(Rect::from_min_size(pos2(tx, by), vec2(tw, 36.0)))
                                   .layout(egui::Layout::left_to_right(Align::Center)));
        let mut act = 0;
        if self.pill(&mut bar, &format!("{}  Play now", ph::PLAY), true).clicked() || cresp.clicked() {
            act = 1;
        }
        if it.is_song() && self.pill(&mut bar, &format!("{}  Start radio", ph::RADIO), false).clicked() {
            act = 2;
        }
        if self.pill(&mut bar, &format!("{}  Chill mode", ph::COFFEE), false).clicked() {
            act = 3;
        }
        match act {
            1 => self.home_activate(it, group),
            2 => self.start_radio(it),
            3 => {
                self.home_activate(it, group);
                if !self.chill {
                    self.toggle_chill();
                }
            }
            _ => {}
        }
        if cresp.hovered() {
            ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);
        }
    }

    /// Songs in 2–3 columns of rows, with Play all.
    fn quick_picks(&mut self, ui: &mut Ui, q: &Shelf) {
        let p = self.pal;
        let songs: Vec<Item> = q.items.iter().filter(|x| x.is_song()).take(12).cloned().collect();
        let name = if q.title == "Mixed for you" { "Quick picks".to_string() } else { q.title.clone() };
        let mut play_all = false;
        ui.horizontal(|ui| {
            ui.label(RichText::new(&name).font(bold(20.0)).color(p.fg));
            ui.add(egui::Label::new(RichText::new(if q.sub.is_empty() { "Instant stream" } else { &q.sub }).font(body(11.5)).color(p.faint)).truncate());
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                let r = ui.add(egui::Label::new(RichText::new("Play all  →").font(bold(13.0)).color(p.dim)).sense(Sense::click()));
                if r.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                    play_all = true;
                }
            });
        });
        if play_all && !songs.is_empty() {
            self.play_list(&songs, 0);
        }
        ui.add_space(12.0);
        let w = ui.available_width();
        let cols = if w < 1150.0 { 2 } else { 3 };
        let gap = 10.0;
        let rw = (w - gap * (cols as f32 - 1.0)) / cols as f32;
        let rh = 64.0;
        let n = songs.len().min(cols * if cols == 2 { 4 } else { 3 });
        let rows = n.div_ceil(cols);
        let (area, _) = ui.allocate_exact_size(vec2(w, rows as f32 * (rh + gap)), Sense::hover());
        let mut clicked = None;
        for (j, it) in songs.iter().take(n).enumerate() {
            let r = Rect::from_min_size(area.min + vec2((j % cols) as f32 * (rw + gap), (j / cols) as f32 * (rh + gap)), vec2(rw, rh));
            let resp = ui.interact(r, ui.id().with(("qp", j, &it.id)), Sense::click());
            let hov = resp.hovered();
            ui.painter().rect(r, 14.0, mix(p.bg, p.fg, if hov { 0.08 } else { 0.03 }),
                              Stroke::new(1.0_f32, if hov { mix(p.line, p.fg, 0.2) } else { p.line }), StrokeKind::Inside);
            let cov = Rect::from_min_size(pos2(r.left() + 9.0, r.top() + (rh - 46.0) / 2.0), vec2(46.0, 46.0));
            self.cover(ui, cov, it.thumb.as_deref(), 120, 8.0);
            let tx = cov.right() + 12.0;
            let tw = r.right() - tx - 70.0;
            paint_line(ui, pos2(tx, r.center().y - 20.0), &it.title, bold(13.0), p.fg, tw);
            paint_line(ui, pos2(tx, r.center().y + 1.0), &it.artist, body(11.0), p.dim, tw);
            ui.painter().text(pos2(r.right() - 16.0, r.center().y), Align2::RIGHT_CENTER, &it.dur, body(12.0), p.faint);
            if hov {
                self.res.resolve(&it.id, 2, None);
                ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);
            }
            if resp.clicked() {
                clicked = Some(j);
            }
            resp.context_menu(|ui| self.item_menu(ui, it));
        }
        if let Some(j) = clicked {
            self.play_list(&songs, j);
        }
        ui.add_space(16.0);
    }
}

fn title_case(s: &str) -> String {
    let mut c = s.chars();
    c.next().map(|f| f.to_uppercase().collect::<String>() + c.as_str()).unwrap_or_default()
}

/// A rounded card filled with a left-to-right gradient.
pub(super) fn gradient_card(painter: &egui::Painter, rect: Rect, a: Color32, b: Color32, radius: u8) {
    let r = radius as f32;
    painter.rect_filled(Rect::from_min_max(rect.min, pos2(rect.left() + r * 2.0, rect.bottom())), egui::CornerRadius { nw: radius, sw: radius, ne: 0, se: 0 }, a);
    painter.rect_filled(Rect::from_min_max(pos2(rect.right() - r * 2.0, rect.top()), rect.max), egui::CornerRadius { nw: 0, sw: 0, ne: radius, se: radius }, b);
    let inner = rect.shrink2(vec2(r, 0.0));
    let mut mesh = egui::Mesh::default();
    let n = 24;
    for i in 0..=n {
        let t = i as f32 / n as f32;
        let x = inner.left() + inner.width() * t;
        let c = mix(a, b, t);
        let base = mesh.vertices.len() as u32;
        mesh.colored_vertex(pos2(x, rect.top()), c);
        mesh.colored_vertex(pos2(x, rect.bottom()), c);
        if i > 0 {
            mesh.add_triangle(base - 2, base - 1, base);
            mesh.add_triangle(base - 1, base, base + 1);
        }
    }
    painter.add(egui::Shape::mesh(mesh));
}
