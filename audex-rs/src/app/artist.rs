//! Artist pages: the full top-songs list, every album and single, and a fallback for artists
//! YouTube Music has no regular page for (search by name).
use super::{body, bold, mix, paint_line, App, Page};
use crate::ytm::{Artist, Item};
use egui::{pos2, vec2, Align, Align2, Color32, Rect, RichText, Sense, Stroke, StrokeKind, Ui};
use egui_phosphor::regular as ph;

impl App {
    pub(super) fn open_artist(&mut self, id: &str) {
        let hint = std::mem::take(&mut self.x.artist_hint);
        if id.is_empty() {
            return;
        }
        if self.page == Page::Artist && self.artist.as_ref().is_some_and(|a| a.id == id) && !self.artist_loading {
            return;
        }
        self.artist = None;
        self.artist_loading = true;
        self.x.artist_open.clear();
        self.go(Page::Artist);
        let id = id.to_string();
        self.task(move |yt| {
            let full = yt.artist(&id).and_then(|a| if a.name.is_empty() && a.songs.is_empty() && a.shelves.is_empty() {
                Err("no artist page".to_string())
            } else {
                Ok(a)
            });
            match full {
                Ok(mut a) => {
                    // the full "top songs" playlist: the artist page itself only lists 5
                    if let Some(pid) = a.songs_playlist.clone().filter(|p| !p.is_empty()) {
                        if let Ok(c) = yt.playlist(&pid, 40) {
                            if c.tracks.len() > a.songs.len() {
                                a.songs = c.tracks;
                            }
                        }
                    }
                    for t in &mut a.songs {
                        if t.aid.is_empty() {
                            t.aid = id.clone();
                        }
                    }
                    Ok(a)
                }
                Err(e) => {
                    crate::core::log(format!("artist page for {id} failed ({e}), searching by name"));
                    let name = if hint.is_empty() { return Err(e) } else { hint };
                    let key = name.to_lowercase();
                    let found = yt.search(&name, "songs", 40).unwrap_or_default();
                    let mine: Vec<Item> = found.iter().filter(|t| t.artist.to_lowercase().contains(&key)).cloned().collect();
                    let facts = if mine.is_empty() { "Search results" } else { "Songs found for this artist" };
                    let songs = if mine.is_empty() { found.into_iter().take(20).collect() } else { mine };
                    let albums: Vec<Item> = yt.search(&name, "albums", 20).unwrap_or_default().into_iter()
                        .filter(|x| x.artist.to_lowercase().contains(&key)).collect();
                    if songs.is_empty() && albums.is_empty() {
                        return Err(e);
                    }
                    let mut a = Artist { id: id.clone(), name, subscribers: facts.into(), songs, ..Default::default() };
                    if !albums.is_empty() {
                        a.shelves.push(crate::ytm::Shelf { title: "Albums".into(), sub: String::new(), items: albums });
                    }
                    Ok(a)
                }
            }
        }, move |a, r| {
            if a.page != Page::Artist || a.artist.is_some() {
                return;
            }
            a.artist_loading = false;
            match r {
                Ok(x) => {
                    for t in x.songs.iter().take(2) {
                        a.res.resolve(&t.id, 2, None);
                    }
                    a.artist = Some(x);
                }
                Err(e) => {
                    a.toast(&format!("Couldn't open the artist: {e}"), 5.0);
                }
            }
        });
    }

    /// Open an artist knowing its name too (the name is used if YouTube Music has no page for it).
    pub(super) fn open_artist_named(&mut self, id: &str, name: &str) {
        self.x.artist_hint = name.to_string();
        self.open_artist(id);
    }

    pub(super) fn page_artist(&mut self, ui: &mut Ui) {
        let p = self.pal;
        if self.artist_loading {
            self.spinner_text(ui, "Loading songs and albums…");
            return;
        }
        let Some(a) = self.artist.clone() else { return };
        // header banner in the artist's colour
        let w = ui.available_width();
        let hh = 232.0;
        let (rect, _) = ui.allocate_exact_size(vec2(w, hh), Sense::hover());
        let col = a.thumb.as_deref().map(|u| crate::images::sized(u, 544)).and_then(|u| self.img.colour(&u)).unwrap_or(p.accent);
        let (ca, cb) = if p.light { (mix(Color32::WHITE, col, 0.28), mix(Color32::WHITE, p.accent2, 0.18)) }
                       else { (mix(p.card, col, 0.42), mix(p.card, p.accent2, 0.2)) };
        super::home::gradient_card(ui.painter(), rect, ca, cb, 22);
        ui.painter().rect_stroke(rect, 22.0, Stroke::new(1.0_f32, mix(ca, p.fg, 0.12)), StrokeKind::Inside);
        let cs = hh - 48.0;
        let cr = Rect::from_min_size(pos2(rect.left() + 24.0, rect.top() + 24.0), vec2(cs, cs));
        self.cover(ui, cr, a.thumb.as_deref(), 544, cs / 2.0);
        let tx = cr.right() + 26.0;
        let tw = rect.right() - tx - 24.0;
        ui.painter().text(pos2(tx, rect.top() + 34.0), Align2::LEFT_CENTER, "ARTIST", bold(11.0), mix(ca, p.fg, 0.7));
        let nr = paint_line(ui, pos2(tx, rect.top() + 46.0), &a.name, bold(if a.name.chars().count() < 22 { 38.0 } else { 30.0 }), p.fg, tw);
        let facts = [a.listeners.clone(), a.subscribers.clone()].into_iter().filter(|x| !x.is_empty()).collect::<Vec<_>>().join(" · ");
        let fr = paint_line(ui, pos2(tx, nr.bottom() + 4.0), &facts, body(13.0), mix(ca, p.fg, 0.75), tw);
        // a short bio, clear of the buttons
        if !a.description.is_empty() {
            let room = (rect.bottom() - 24.0 - 36.0 - 10.0) - (fr.bottom() + 8.0);
            let lines = (room / 18.0).floor().max(0.0) as usize;
            if lines > 0 {
                let mut job = egui::text::LayoutJob::simple(a.description.replace('\n', " "), body(12.5), mix(ca, p.fg, 0.8), tw);
                job.wrap.max_rows = lines;
                job.wrap.overflow_character = Some('…');
                let g = ui.painter().layout_job(job);
                ui.painter().galley(pos2(tx, fr.bottom() + 8.0), g, p.fg);
            }
        }
        let mut b = ui.new_child(egui::UiBuilder::new().max_rect(Rect::from_min_size(pos2(tx, rect.bottom() - 24.0 - 36.0), vec2(tw, 36.0)))
                                 .layout(egui::Layout::left_to_right(Align::Center)));
        if !a.songs.is_empty() && self.pill(&mut b, &format!("{}  Play", ph::PLAY), true).clicked() {
            self.s.set("shuffle", serde_json::json!(false));
            self.play_list(&a.songs, 0);
        }
        if !a.songs.is_empty() && self.pill(&mut b, &format!("{}  Shuffle", ph::SHUFFLE), false).clicked() {
            self.s.set("shuffle", serde_json::json!(true));
            self.shuffle_next = None;
            use rand::Rng;
            let i = rand::thread_rng().gen_range(0..a.songs.len());
            self.play_list(&a.songs, i);
        }
        if let Some(rid) = a.radio_id.clone() {
            if self.pill(&mut b, &format!("{}  Radio", ph::RADIO), false).clicked() {
                self.task(move |yt| yt.watch(None, Some(&rid), true, 50), |app, r| match r {
                    Ok(w) if !w.tracks.is_empty() => {
                        app.queue = w.tracks;
                        app.play_index(0);
                    }
                    _ => app.toast("Couldn't start the artist radio", 4.0),
                });
            }
        }
        let it = Item { kind: "artist".into(), id: a.id.clone(), title: a.name.clone(), thumb: a.thumb.clone(), ..Default::default() };
        let saved = self.is_saved(&it);
        if self.pill(&mut b, &format!("{}  {}", ph::PUSH_PIN, if saved { "Saved" } else { "Save" }), false).clicked() {
            self.toggle_saved(&it);
        }
        ui.add_space(22.0);
        if a.songs.is_empty() && a.shelves.is_empty() {
            ui.label(RichText::new("Nothing to show for this artist yet.").font(body(14.0)).color(p.dim));
            return;
        }
        // top songs: numbered, two columns that read top to bottom, Show all for the rest
        if !a.songs.is_empty() {
            let open = self.x.artist_open.contains("songs");
            if self.artist_heading(ui, "Top songs", a.songs.len() > 10, open) {
                self.artist_toggle("songs");
            }
            let n = if open { a.songs.len() } else { a.songs.len().min(10) };
            self.numbered_rows(ui, &a.songs, n);
            ui.add_space(14.0);
        }
        let row_w = ui.available_width();
        let per_row = ((row_w + 16.0) / (164.0 + 16.0)).floor().max(1.0) as usize;
        for s in &a.shelves {
            let key = format!("s:{}", s.title);
            let open = self.x.artist_open.contains(&key);
            if self.artist_heading(ui, &s.title, s.items.len() > per_row, open) {
                self.artist_toggle(&key);
            }
            if open {
                self.grid(ui, &s.items);
            } else {
                let few: Vec<Item> = s.items.iter().take(per_row).cloned().collect();
                self.grid(ui, &few);
            }
            ui.add_space(6.0);
        }
        if !a.description.is_empty() {
            ui.add_space(12.0);
            ui.label(RichText::new("About").font(bold(20.0)).color(p.fg));
            ui.add_space(6.0);
            ui.add(egui::Label::new(RichText::new(&a.description).font(body(14.0)).color(p.dim)).wrap());
        }
        ui.add_space(20.0);
    }

    fn artist_toggle(&mut self, key: &str) {
        if !self.x.artist_open.remove(key) {
            self.x.artist_open.insert(key.to_string());
        }
    }

    /// A section title with "Show all →" / "Show less" on the right; true when that was clicked.
    fn artist_heading(&self, ui: &mut Ui, title: &str, more: bool, open: bool) -> bool {
        let p = self.pal;
        let mut hit = false;
        ui.horizontal(|ui| {
            ui.label(RichText::new(title).font(bold(20.0)).color(p.fg));
            if more {
                ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                    let r = ui.add(egui::Label::new(RichText::new(if open { "Show less" } else { "Show all  →" }).font(bold(13.0)).color(p.dim)).sense(Sense::click()));
                    hit = r.on_hover_cursor(egui::CursorIcon::PointingHand).clicked();
                });
            }
        });
        ui.add_space(10.0);
        hit
    }

    /// Songs as numbered rows in two columns, read top to bottom per column, like a chart.
    fn numbered_rows(&mut self, ui: &mut Ui, songs: &[Item], n: usize) {
        let p = self.pal;
        let w = ui.available_width();
        let cols = if w > 700.0 { 2 } else { 1 };
        let gap = 10.0;
        let rw = (w - gap * (cols as f32 - 1.0)) / cols as f32;
        let rh = 60.0;
        let rows = n.div_ceil(cols);
        let (area, _) = ui.allocate_exact_size(vec2(w, rows as f32 * (rh + 6.0)), Sense::hover());
        let mut clicked = None;
        for (j, it) in songs.iter().take(n).enumerate() {
            let (c, r) = (j / rows, j % rows);
            let rr = Rect::from_min_size(area.min + vec2(c as f32 * (rw + gap), r as f32 * (rh + 6.0)), vec2(rw, rh));
            let resp = ui.interact(rr, ui.id().with(("art-song", j, &it.id)), Sense::click());
            let hov = resp.hovered();
            let playing = self.current().is_some_and(|c| c.id == it.id);
            if hov || playing {
                ui.painter().rect_filled(rr, 12.0, mix(p.bg, p.fg, if hov { 0.07 } else { 0.04 }));
            }
            ui.painter().text(pos2(rr.left() + 22.0, rr.center().y), Align2::CENTER_CENTER, (j + 1).to_string(), bold(15.0),
                              if playing { p.accent } else { p.dim });
            let cov = Rect::from_min_size(pos2(rr.left() + 44.0, rr.center().y - 22.0), vec2(44.0, 44.0));
            self.cover(ui, cov, it.thumb.as_deref(), 120, 8.0);
            let tx = cov.right() + 12.0;
            let tw = rr.right() - tx - 64.0;
            paint_line(ui, pos2(tx, rr.center().y - 19.0), &it.title, bold(13.5), if playing { p.accent } else { p.fg }, tw);
            let sub = if it.album.is_empty() { it.artist.clone() } else { it.album.clone() };
            paint_line(ui, pos2(tx, rr.center().y + 1.0), &sub, body(11.5), p.dim, tw);
            ui.painter().text(pos2(rr.right() - 14.0, rr.center().y), Align2::RIGHT_CENTER, &it.dur, body(12.0), p.faint);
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
            self.play_list(songs, j);
        }
    }
}
