//! Settings page.

use super::{body, bold, open_path, App};
use crate::core;
use crate::mpv::{self, Cmd};
use crate::theme::{Pal, THEMES};
use egui::{vec2, Align2, Rect, RichText, Sense, Stroke, StrokeKind, Ui};
use egui_phosphor::regular as ph;
use serde_json::json;

pub const DISCORD: &str = "pedrosalt";

pub fn default_download_dir() -> std::path::PathBuf {
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(std::path::PathBuf::from).unwrap_or(".".into());
    let base = home.join("Downloads");
    if base.is_dir() { base.join("Audex") } else { home.join("Audex") }
}

impl App {
    pub(super) fn download_dir(&self) -> std::path::PathBuf {
        self.s.get("download_dir").as_str().filter(|s| !s.is_empty()).map(Into::into).unwrap_or_else(default_download_dir)
    }

    fn set_bool(&mut self, k: &str, v: bool) {
        self.s.set(k, json!(v));
        self.s.save();
    }

    pub(super) fn set_karaoke(&mut self, on: bool) {
        self.s.set("karaoke", json!(on));
        self.s.save();
        self.send(Cmd::Af(mpv::af_chain(&self.s, self.viz_on)));
        self.toast(if on { "Karaoke on: vocals turned down" } else { "Karaoke off" }, 2.0);
    }

    fn theme_grid(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let w = ui.available_width();
        let cols = ((w + 12.0) / 150.0).floor().max(1.0) as usize;
        let tw = (w - 12.0 * (cols as f32 - 1.0)) / cols as f32;
        for row in THEMES.chunks(cols) {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 12.0;
                for t in row {
                    let tp = Pal::of(t.name);
                    let (r, resp) = ui.allocate_exact_size(vec2(tw, 64.0), Sense::click());
                    ui.painter().rect_filled(r, 12.0, tp.bg);
                    let on = self.pal.name == t.name;
                    ui.painter().rect_stroke(r, 12.0, Stroke::new(if on { 2.0_f32 } else { 1.0 }, if on { p.accent } else { p.line }), StrokeKind::Inside);
                    ui.painter().rect_filled(Rect::from_min_size(r.min + vec2(10.0, 10.0), vec2(30.0, 44.0)), 6.0, tp.side);
                    ui.painter().circle_filled(r.min + vec2(56.0, 22.0), 7.0, tp.accent);
                    ui.painter().circle_filled(r.min + vec2(74.0, 22.0), 7.0, tp.accent2);
                    ui.painter().text(r.min + vec2(48.0, 44.0), Align2::LEFT_CENTER, t.name, bold(12.0), tp.fg);
                    if resp.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                        self.set_theme(t.name);
                    }
                }
            });
            ui.add_space(10.0);
        }
    }

    pub(super) fn page_settings(&mut self, ui: &mut Ui) {
        let p = self.pal;
        // one centred column on wide windows
        let maxw = 920.0;
        let pad = ((ui.available_width() - maxw) / 2.0).max(0.0);
        // the column is its own Ui; its size is handed back to the page below so the page scrolls
        let parent = ui;
        let mut col = parent.new_child(egui::UiBuilder::new().max_rect(Rect::from_min_size(parent.cursor().min + vec2(pad, 0.0), vec2(parent.available_width().min(maxw), f32::INFINITY))));
        let ui = &mut col;
        ui.label(RichText::new("Settings").font(bold(28.0)).color(p.fg));

        // ---- account
        ui.add_space(8.0);
        egui::Frame::new().fill(p.card).corner_radius(18.0).stroke(Stroke::new(1.0_f32, p.line)).inner_margin(22).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                let (b, _) = ui.allocate_exact_size(vec2(38.0, 38.0), Sense::hover());
                ui.painter().rect_filled(b, 12.0, crate::theme::mix(p.card, p.accent, 0.16));
                ui.painter().text(b.center(), Align2::CENTER_CENTER, ph::USER_CIRCLE, super::icon_font(19.0, false), p.accent);
                ui.add_space(8.0);
                let status = if self.authed {
                    if self.x.acct_name.is_empty() { "Connected to YouTube Music".to_string() } else { format!("Signed in as {}", self.x.acct_name) }
                } else {
                    "Connect your YouTube Music account".to_string()
                };
                ui.label(RichText::new(status).font(bold(17.0)).color(p.fg));
            });
            ui.add_space(10.0);
            if self.authed {
                ui.label(RichText::new("Your playlists and Liked songs are in Library → From your account.").color(p.dim));
                ui.add_space(10.0);
                ui.horizontal(|ui| {
                    if self.button(ui, ph::BOOKS, "Open my library", true).clicked() {
                        self.go(super::Page::Library);
                    }
                    if self.button(ui, "", "Disconnect", false).clicked() {
                        self.disconnect_account();
                    }
                });
            } else {
                ui.add(egui::Label::new(RichText::new("See your own playlists, Liked songs and mixes. Google's sign-in page opens in a window; your login stays on this PC.").color(p.dim)).wrap());
                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    if self.button(ui, ph::USER_CIRCLE, if self.x.signing_in { "Signing in…" } else { "Sign in with Google" }, true).clicked() && !self.x.signing_in {
                        self.google_signin();
                    }
                    if !self.x.acct_err.is_empty() {
                        ui.add(egui::Label::new(RichText::new(&self.x.acct_err).color(p.accent)).wrap());
                    }
                });
                ui.add_space(8.0);
                let arrow = if self.x.acct_manual { "▾" } else { "▸" };
                if ui.add(egui::Label::new(RichText::new(format!("{arrow}  Paste a login instead (advanced)")).font(body(12.0)).color(p.dim)).sense(Sense::click()))
                    .on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                    self.x.acct_manual = !self.x.acct_manual;
                }
                if self.x.acct_manual {
                    ui.add_space(6.0);
                    ui.add(egui::Label::new(RichText::new(
                        "If the sign-in window doesn't work on this PC, copy your login from a browser:\n  1.  Open  music.youtube.com  in your browser (Chrome, Edge, Firefox…) and sign in.\n  2.  Press  F12  to open developer tools and click the  Network  tab.\n  3.  Type  prettyPrint  in the Network filter box, then play any song or click Library / Explore.\n  4.  Right-click a line that appears (player?…, next?…, browse?… all work) → Copy → Copy as cURL\n        (bash or cmd, either works; Copy request headers works too).\n  5.  Click in the box below, press Ctrl+V, then Connect.\nYour login stays on this PC (in your user folder) and is only ever sent to YouTube.").color(p.dim)).wrap());
                    ui.add_space(8.0);
                    ui.add(egui::TextEdit::multiline(&mut self.x.acct_text).font(egui::FontId::monospace(11.0)).desired_rows(5).desired_width(f32::INFINITY));
                    ui.add_space(8.0);
                    if self.button(ui, "", "Connect", false).clicked() {
                        let t = self.x.acct_text.clone();
                        self.connect_manual(&t);
                    }
                }
            }
        });

        // ---- spotify
        self.section(ui, "Spotify sync", ph::LINK, "Bring your Spotify playlists over", |a, ui| {
            let desc = a.spotify_desc();
            a.row(ui, "Spotify account", &desc, |a, ui| {
                if a.spotify_signed_in() {
                    if a.button(ui, "", "Sign out", false).clicked() {
                        a.spotify_signout();
                    }
                    if a.button(ui, ph::PLAYLIST, "Import my playlists…", true).clicked() {
                        a.import_my_spotify();
                    }
                } else if a.button(ui, ph::USER_CIRCLE, "Sign in with Spotify", true).clicked() {
                    a.spotify_signin();
                }
            });
            a.row(ui, "Import a playlist link", "Paste a Spotify link: Audex finds every song on YouTube Music. With your YouTube Music account connected it becomes a real playlist.", |a, ui| {
                if a.button(ui, ph::LINK, "Import…", false).clicked() {
                    a.import_spotify_prompt();
                }
            });
            a.row(ui, "Keep in sync", "Songs you add on Spotify later are copied over every time Audex starts.", |a, ui| {
                if a.button(ui, ph::ARROWS_CLOCKWISE, "Sync now", false).clicked() {
                    a.sync_spotify(true);
                }
            });
            a.spotify_links_ui(ui);
        });

        // ---- playback
        self.section(ui, "Playback", ph::DISC, "How songs flow into each other", |a, ui| {
            let names = ["Off", "3 s", "6 s", "10 s", "15 s"];
            let vals = [0, 3, 6, 10, 15];
            let cur = vals.iter().position(|v| *v == a.s.i64("crossfade")).unwrap_or(2);
            a.row(ui, "Crossfade", "The end of a song blends smoothly into the next one, like a DJ mix.", |a, ui| {
                if let Some(i) = a.segmented(ui, &names, cur) {
                    a.s.set("crossfade", json!(vals[i]));
                    a.s.save();
                }
            });
            a.row(ui, "Karaoke mode", "Takes the singer's voice out so you can sing along. Also on the Lyrics page.", |a, ui| {
                let mut v = a.s.bool("karaoke");
                if a.switch(ui, &mut v) {
                    a.set_karaoke(v);
                }
            });
            a.row(ui, "Autoplay", "Keep playing similar songs when the queue ends.", |a, ui| {
                let mut v = a.s.bool("autoplay");
                if a.switch(ui, &mut v) {
                    a.set_bool("autoplay", v);
                }
            });
            a.row(ui, "Open on Now Playing", "Start Audex on the Now Playing screen instead of Home.", |a, ui| {
                let mut v = a.s.str("start_page") == "now";
                if a.switch(ui, &mut v) {
                    a.s.set("start_page", json!(if v { "now" } else { "home" }));
                    a.s.save();
                }
            });
        });

        // ---- downloads
        self.section(ui, "Downloads", ph::DOWNLOAD_SIMPLE, "MP3, 256 kbps, with title, artist and cover art", |a, ui| {
            let dir = a.download_dir().display().to_string();
            a.row(ui, "Save songs to", &dir, |a, ui| {
                if a.button(ui, ph::DOWNLOAD_SIMPLE, "Change…", false).clicked() {
                    if let Some(d) = rfd::FileDialog::new().set_directory(a.download_dir()).pick_folder() {
                        a.s.set("download_dir", json!(d.display().to_string()));
                        a.s.save();
                    }
                }
            });
            a.row(ui, "Downloaded songs", "Right-click a song → Download MP3, the download button in the player bar, or Ctrl+D.", |a, ui| {
                if a.button(ui, "", "Open folder", false).clicked() {
                    let d = a.download_dir();
                    let _ = std::fs::create_dir_all(&d);
                    open_path(&d);
                }
            });
        });

        // ---- look
        self.section(ui, "Look", ph::PALETTE, "Layout and colours for the whole app, the overlay and chill mode", |a, ui| {
            a.row(ui, "Layout", "Classic: sidebar on the left.  Flow: navigation in the top bar, full-width pages and a floating player. Every theme works with both.", |a, ui| {
                let cur = if a.s.str("layout") == "Flow" { 1 } else { 0 };
                if let Some(i) = a.segmented(ui, &["Classic", "Flow"], cur) {
                    a.s.set("layout", json!(["Classic", "Flow"][i]));
                    a.s.save();
                }
            });
            let w = ui.available_width();
            let (line, _) = ui.allocate_exact_size(vec2(w, 1.0), Sense::hover());
            ui.painter().rect_filled(line, 0.0, crate::theme::mix(a.pal.card, a.pal.fg, 0.1));
            ui.add_space(12.0);
            ui.label(RichText::new("Theme").font(bold(13.5)).color(a.pal.fg));
            ui.add_space(6.0);
            a.theme_grid(ui);
        });

        // ---- overlay & visuals
        self.section(ui, "Overlay & visuals", ph::PICTURE_IN_PICTURE, "A mini player that floats over games and other apps", |a, ui| {
            a.row(ui, "Overlay", "Ctrl+Shift+O shows or hides it from anywhere, even in games.", |a, ui| {
                if a.button(ui, ph::PICTURE_IN_PICTURE, "Show / hide", true).clicked() {
                    a.toggle_overlay();
                }
            });
            a.row(ui, "Size", "Or drag the overlay's edges to resize it.", |a, ui| {
                let names: Vec<&str> = core::OVERLAY_SIZES.iter().map(|x| x.0).collect();
                let cur = names.iter().position(|n| *n == a.s.str("overlay_size")).unwrap_or(1);
                if let Some(i) = a.segmented(ui, &names, cur) {
                    a.set_overlay_size(names[i]);
                }
            });
            a.row(ui, "Opacity", "How see-through the overlay is.", |a, ui| {
                let mut v = a.s.f64("overlay_alpha");
                ui.spacing_mut().slider_width = 200.0;
                if ui.add(egui::Slider::new(&mut v, 0.4..=1.0).step_by(0.05).show_value(false)).changed() {
                    a.s.set("overlay_alpha", json!(v));
                }
                if ui.input(|i| i.pointer.any_released()) {
                    a.s.save();
                }
            });
            a.row(ui, "Taskbar player", "A slim player on the Windows taskbar, next to the clock. Right-click it to move it to the left side.", |a, ui| {
                let mut v = a.s.bool("taskbar_on");
                if a.switch(ui, &mut v) {
                    a.toggle_taskbar();
                }
            });
            a.row(ui, "Open with Audex", "Show the overlay when Audex starts.", |a, ui| {
                let mut v = a.s.bool("overlay_on");
                if a.switch(ui, &mut v) {
                    a.set_bool("overlay_on", v);
                }
            });
            a.row(ui, "Lyrics in the overlay", "Show the current lyric line under the song.", |a, ui| {
                let mut v = a.s.bool("overlay_lyrics");
                if a.switch(ui, &mut v) {
                    a.set_bool("overlay_lyrics", v);
                }
            });
            a.row(ui, "Spectrum visualizer", "Live bars that move with the music (uses about 1% CPU).", |a, ui| {
                let mut v = a.s.get("visualizer").as_bool().unwrap_or(true);
                if a.switch(ui, &mut v) {
                    a.set_bool("visualizer", v);
                    a.update_viz();
                }
            });
            a.note(ui, "Global hotkeys:  Ctrl+Shift+O overlay  ·  Ctrl+Shift+Space play / pause  ·  Ctrl+Shift+→ / ← next / previous  ·  media keys");
        });

        // ---- chill & sleep
        self.section(ui, "Chill mode & sleep", ph::COFFEE, "A calm fullscreen clock, cover and live lyrics", |a, ui| {
            a.row(ui, "Chill mode", "Big clock, cover, live lyrics and a soft visualizer. F11 opens it; Esc or a double-click closes it, L switches cover / lyrics.", |a, ui| {
                if a.button(ui, ph::COFFEE, "Open", true).clicked() {
                    a.toggle_chill();
                }
            });
            a.row(ui, "Start by itself", "Open chill mode when you've been away from the PC for a while.", |a, ui| {
                let opts = [("Never", 0), ("2 minutes", 2), ("5 minutes", 5), ("10 minutes", 10), ("15 minutes", 15), ("30 minutes", 30)];
                let cur = a.s.i64("chill_idle");
                let label = opts.iter().find(|o| o.1 == cur).map_or("Never", |o| o.0);
                egui::ComboBox::from_id_salt("chill_idle").selected_text(label).width(150.0).show_ui(ui, |ui| {
                    for (l, v) in opts {
                        if ui.selectable_label(cur == v, l).clicked() {
                            a.s.set("chill_idle", json!(v));
                            a.s.save();
                        }
                    }
                });
            });
            a.row(ui, "Keep the screen on", "While music is playing, the screen won't sleep.", |a, ui| {
                let mut v = a.s.bool("awake_playing");
                if a.switch(ui, &mut v) {
                    a.set_bool("awake_playing", v);
                }
            });
            a.row(ui, "24-hour clock", "13:45 instead of 1:45 PM.", |a, ui| {
                let mut v = a.s.bool("clock_24h");
                if a.switch(ui, &mut v) {
                    a.set_bool("clock_24h", v);
                }
            });
            a.row(ui, "Song change notifications", "A small Windows notification for each new song while Audex is hidden.", |a, ui| {
                let mut v = a.s.bool("notify_track");
                if a.switch(ui, &mut v) {
                    a.set_bool("notify_track", v);
                }
            });
            a.note(ui, "Sleep timer: click the moon in the player bar.");
        });

        // ---- app
        self.section(ui, "App", ph::GEAR, "", |a, ui| {
            a.row(ui, "Keep playing in the tray", "Closing the window keeps the music going in the system tray.", |a, ui| {
                let mut v = a.s.bool("close_to_tray");
                if a.switch(ui, &mut v) {
                    a.set_bool("close_to_tray", v);
                }
            });
            a.row(ui, "Discord status", "Show what you're listening to on your Discord profile (cover, song, progress).", |a, ui| {
                let mut v = a.s.bool("discord_rpc");
                if a.switch(ui, &mut v) {
                    a.set_bool("discord_rpc", v);
                    a.rpc_setup();
                }
            });
            a.row(ui, "Automatic updates", "Downloads new versions in the background and installs them when you restart.", |a, ui| {
                let mut v = a.s.get("auto_update").as_bool().unwrap_or(true);
                if a.switch(ui, &mut v) {
                    a.set_bool("auto_update", v);
                }
            });
            let ut = a.update_text();
            a.row(ui, "Version", &ut, |a, ui| {
                let ready = a.x.update_ready.is_some();
                if a.button(ui, ph::ARROWS_CLOCKWISE, if ready { "Restart to update" } else { "Check for updates" }, ready).clicked() {
                    if ready { a.apply_update() } else { a.check_update(true) }
                }
            });
            let dd = core::DATA_DIR.display().to_string();
            a.row(ui, "Data folder", &dd, |_a, ui| {
                if ui.button("Open").clicked() {
                    open_path(&core::DATA_DIR);
                }
            });
        });

        // ---- credits
        ui.add_space(26.0);
        let w = ui.available_width();
        let (line, _) = ui.allocate_exact_size(vec2(w, 1.0), Sense::hover());
        ui.painter().rect_filled(line, 0.0, p.line);
        ui.add_space(18.0);
        ui.vertical_centered(|ui| {
            ui.label(RichText::new("Audex").font(bold(16.0)).color(p.fg));
            ui.label(RichText::new("Made with ♥ by Pedro").color(p.dim));
            ui.add_space(8.0);
            ui.horizontal(|ui| {
                let total = 330.0;
                ui.add_space(((ui.available_width() - total) / 2.0).max(0.0));
                if self.pill(ui, &format!("Discord  ·  {DISCORD}"), false).clicked() {
                    ui.ctx().copy_text(DISCORD.into());
                    self.toast(&format!("Discord name copied: {DISCORD}"), 2.5);
                }
                if self.pill(ui, &format!("GitHub  ·  {}", core::GITHUB_REPO), false).clicked() {
                    open_path(std::path::Path::new(core::GITHUB_URL));
                }
            });
            ui.add_space(8.0);
            ui.label(RichText::new(core::GITHUB_URL.replace("https://", "")).font(body(12.0)).color(p.faint));
            ui.add_space(22.0);
        });
        parent.allocate_rect(col.min_rect(), Sense::hover());
    }
}
