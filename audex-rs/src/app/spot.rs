//! Spotify in the app: sign in, import a link or one of your own playlists, keep imported playlists in sync.

use super::{bold, body, App, Dialog};
use crate::core::{self, log};
use crate::spotify::{self, SpList, SpTrack, SpotifyAccount};
use crate::ytm::{Item, Yt};
use egui::{Color32, RichText, Ui};
use serde_json::{json, Value};
use std::sync::Arc;

impl App {
    pub(super) fn spotify(&mut self) -> Arc<SpotifyAccount> {
        self.x.spotify.get_or_insert_with(|| Arc::new(SpotifyAccount::load())).clone()
    }

    pub(super) fn spotify_signed_in(&mut self) -> bool {
        self.spotify().signed_in()
    }

    pub(super) fn spotify_desc(&mut self) -> String {
        let sp = self.spotify();
        if sp.signed_in() {
            format!("Signed in as {}. Private playlists and Liked Songs can come over too.", sp.name())
        } else {
            "Sign in to bring over your own playlists, private ones and Liked Songs included.".into()
        }
    }

    pub(super) fn spotify_signout(&mut self) {
        self.spotify().sign_out();
        self.toast("Signed out of Spotify", 3.0);
    }

    pub(super) fn spotify_signin(&mut self) {
        self.toast("Sign in to Spotify in the window that opened…", 6.0);
        let sp = self.spotify();
        self.task(move |_| {
            let r = crate::signin::run("spotify", false)?;
            let tok = r.get("token").and_then(Value::as_str).filter(|t| !t.is_empty()).ok_or("closed")?.to_string();
            sp.set_token(&tok, r.get("expires").and_then(Value::as_f64).unwrap_or(core::now() + 2400.0));
            Ok(())
        }, |a, r| match r {
            Ok(()) => {
                let n = a.spotify().name();
                a.toast(&format!("Spotify connected ({n}). Pick playlists to bring over."), 6.0);
                a.import_my_spotify();
            }
            Err(m) if m != "closed" => a.toast(&format!("Spotify sign-in didn't work: {m}"), 8.0),
            Err(_) => {}
        });
    }

    fn progress_toast(&self) -> impl Fn(usize, usize) + Sync + Send + 'static {
        let (tx, ctx) = (self.jobs_tx.clone(), self.ctx.clone());
        move |n, total| {
            let _ = tx.send(Box::new(move |a: &mut App| a.toast(&format!("Finding the songs on YouTube Music… {n}/{total}"), 8.0)));
            ctx.request_repaint_of(egui::ViewportId::ROOT);
        }
    }

    pub(super) fn import_spotify_prompt(&mut self) {
        self.x.dialog = Some(Dialog::ask("Import from Spotify",
            "Paste a Spotify playlist, album or song link\n(open.spotify.com/… → Share → Copy link). The playlist must be public.",
            "Import", "", Box::new(|a, link| a.import_spotify(&link))));
    }

    pub(super) fn import_spotify(&mut self, link: &str) {
        let Some((kind, sid)) = spotify::spotify_link(link) else {
            self.toast("That doesn't look like a Spotify link (open.spotify.com/playlist/…)", 6.0);
            return;
        };
        self.toast(&format!("Reading the Spotify {kind}…"), 8.0);
        let prog = self.progress_toast();
        let (k2, s2) = (kind.clone(), sid.clone());
        self.task(move |_| {
            let (name, songs) = spotify::spotify_tracks(&k2, &s2)?;
            let found = spotify::match_all(&Yt::anon(), &songs, &prog);
            Ok((name, songs, found))
        }, move |a, r| match r {
            Ok((name, songs, found)) => a.spotify_imported(&kind, &sid, name, songs, found, kind != "track"),
            Err(m) => a.toast(&format!("Couldn't import from Spotify: {m}"), 8.0),
        });
    }

    /// Songs found: save them as a synced YouTube Music playlist (signed in) or just play them.
    fn spotify_imported(&mut self, kind: &str, sid: &str, name: String, songs: Vec<SpTrack>, found: Vec<Option<Item>>, can_save: bool) {
        let tracks: Vec<Item> = found.iter().flatten().cloned().collect();
        if tracks.is_empty() {
            self.toast("Couldn't find those songs on YouTube Music", 6.0);
            return;
        }
        let missed = songs.len() - tracks.len();
        let note = if missed > 0 { format!(" ({missed} not found)") } else { String::new() };
        if can_save && self.authed && !self.x.auth_expired {
            self.spotify_to_playlist(kind, sid, &name, &songs, &tracks, &note);
        } else {
            self.queue = tracks.clone();
            self.play_index(0);
            let hint = if !can_save || self.authed { "" } else { ". Connect your account (Settings) to save it as a synced playlist" };
            self.toast(&format!("Playing “{}” from Spotify: {} songs{note}{hint}", core::short(&name, 30), tracks.len()), 9.0);
        }
    }

    fn spotify_to_playlist(&mut self, kind: &str, sid: &str, name: &str, songs: &[SpTrack], tracks: &[Item], note: &str) {
        let mut vids: Vec<String> = vec![];
        for t in tracks {
            if !vids.contains(&t.id) {
                vids.push(t.id.clone());
            }
        }
        let n = vids.len();
        let (title, desc) = (name.chars().take(150).collect::<String>(), format!("Imported from Spotify with Audex (open.spotify.com/{kind}/{sid})"));
        let link = json!({"kind": kind, "id": sid, "name": name, "known": songs.iter().map(|s| s.key.clone()).collect::<Vec<_>>(), "synced": core::now()});
        let (name, note) = (name.to_string(), note.to_string());
        self.task(move |yt| yt.create_playlist(&title, &desc, &vids), move |a, r| match r {
            Ok(pid) => {
                a.x.my_pl = None;
                let mut links = a.s.get("spotify_links").as_object().cloned().unwrap_or_default();
                links.insert(pid, link);
                a.s.set("spotify_links", Value::Object(links));
                a.s.save();
                a.toast(&format!("“{}” is now a YouTube Music playlist with {n} songs{note}. New songs added on Spotify sync over automatically.",
                                 core::short(&name, 30)), 9.0);
                a.refresh_account_library();
            }
            Err(m) if super::account::is_auth_error(&m) => a.auth_failed(&m, "save the Spotify playlist"),
            Err(m) => a.toast(&format!("Couldn't save the playlist: {m}"), 7.0),
        });
    }

    /// Add songs that were added on Spotify since the last sync to the linked YouTube Music playlists.
    pub(super) fn sync_spotify(&mut self, manual: bool) {
        let links = self.s.get("spotify_links").as_object().cloned().unwrap_or_default();
        if links.is_empty() || !self.authed {
            if manual {
                self.toast(if links.is_empty() { "Nothing to sync: import a Spotify playlist first" } else { "Connect your YouTube Music account first (Settings)" }, 5.0);
            }
            return;
        }
        let sp = self.spotify();
        self.task(move |yt| {
            let mut links = links;
            let mut added = 0usize;
            let anon = Yt::anon();
            for (pid, ln) in links.iter_mut() {
                let kind = ln.get("kind").and_then(Value::as_str).unwrap_or("").to_string();
                let id = ln.get("id").and_then(Value::as_str).unwrap_or("").to_string();
                let songs = if kind == "liked" || (sp.signed_in() && kind == "playlist") {
                    match sp.tracks(&kind, &id) {
                        Ok(r) => Ok(r.1),
                        Err(e) if kind == "liked" => Err(e),
                        Err(_) => spotify::spotify_tracks(&kind, &id).map(|r| r.1),
                    }
                } else {
                    spotify::spotify_tracks(&kind, &id).map(|r| r.1)
                };
                let songs = match songs {
                    Ok(s) => s,
                    Err(e) => {
                        log(format!("spotify sync: {}: {e}", ln.get("name").and_then(Value::as_str).unwrap_or("")));
                        continue;
                    }
                };
                let mut known: Vec<String> = ln.get("known").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default();
                let new: Vec<SpTrack> = songs.iter().filter(|x| !known.contains(&x.key)).cloned().collect();
                if !new.is_empty() {
                    let vids: Vec<String> = spotify::match_all(&anon, &new, &|_, _| {}).into_iter().flatten().map(|t| t.id).collect();
                    if !vids.is_empty() {
                        yt.add_playlist_items(pid, &vids, true)?;
                    }
                    added += vids.len();
                }
                for s in &songs {
                    if !known.contains(&s.key) {
                        known.push(s.key.clone());
                    }
                }
                ln["known"] = json!(known);
                ln["synced"] = json!(core::now());
            }
            Ok((links, added))
        }, move |a, r| match r {
            Ok((links, n)) => {
                let mut cur = a.s.get("spotify_links").as_object().cloned().unwrap_or_default();
                for (pid, ln) in links {
                    if cur.contains_key(&pid) {
                        cur.insert(pid, ln);
                    }
                }
                a.s.set("spotify_links", Value::Object(cur));
                a.s.save();
                if n > 0 {
                    a.x.my_pl = None;
                    a.toast(&format!("Spotify sync: added {n} new song{}", if n > 1 { "s" } else { "" }), 6.0);
                } else if manual {
                    a.toast("Spotify sync: everything is up to date", 4.0);
                }
            }
            Err(m) if super::account::is_auth_error(&m) => a.auth_failed(&m, "sync Spotify playlists"),
            Err(m) => {
                if manual {
                    a.toast(&format!("Spotify sync failed: {m}"), 6.0);
                } else {
                    log(format!("spotify sync failed: {m}"));
                }
            }
        });
    }

    /// Pick one of your own Spotify playlists (private ones and Liked Songs too) to bring over.
    pub(super) fn import_my_spotify(&mut self) {
        if !self.spotify_signed_in() {
            self.spotify_signin();
            return;
        }
        self.toast("Loading your Spotify playlists…", 4.0);
        let sp = self.spotify();
        self.task(move |_| sp.playlists(), |a, r| match r {
            Ok(pls) => {
                a.toast = None;
                a.x.sp_pick = Some(pls.into_iter().take(40).collect());
            }
            Err(m) => a.toast(&format!("Couldn't load your Spotify playlists: {m}"), 8.0),
        });
    }

    fn import_my(&mut self, p: SpList) {
        self.toast(&format!("Reading “{}” from Spotify…", core::short(&p.name, 30)), 8.0);
        let sp = self.spotify();
        let prog = self.progress_toast();
        let (kind, sid) = (p.kind.clone(), p.id.clone());
        self.task(move |_| {
            let (name, songs) = sp.tracks(&kind, &sid)?;
            if songs.is_empty() {
                return Err("that playlist is empty".to_string());
            }
            let found = spotify::match_all(&Yt::anon(), &songs, &prog);
            Ok((name, songs, found))
        }, move |a, r| match r {
            Ok((name, songs, found)) => a.spotify_imported(&p.kind, &p.id, name, songs, found, true),
            Err(m) => a.toast(&format!("Couldn't import from Spotify: {m}"), 8.0),
        });
    }

    /// The playlist picker (after "Import my playlists…").
    pub(super) fn spotify_picker(&mut self, ctx: &egui::Context) {
        let Some(pls) = self.x.sp_pick.clone() else { return };
        let p = self.pal;
        let linked: Vec<(String, String)> = self.s.get("spotify_links").as_object().map(|m| m.values().map(|l| {
            (l.get("kind").and_then(Value::as_str).unwrap_or("").to_string(), l.get("id").and_then(Value::as_str).unwrap_or("").to_string())
        }).collect()).unwrap_or_default();
        let mut pick = None;
        let mut close = false;
        let m = egui::Modal::new(egui::Id::new("sp-pick")).show(ctx, |ui| {
            ui.set_width(440.0);
            ui.label(RichText::new("Bring a Spotify playlist over").font(bold(17.0)).color(p.fg));
            ui.add_space(4.0);
            ui.label(RichText::new("Audex finds every song on YouTube Music. With your account connected it becomes a synced playlist.").font(body(12.5)).color(p.dim));
            ui.add_space(10.0);
            egui::ScrollArea::vertical().max_height(420.0).show(ui, |ui| {
                for pl in &pls {
                    let mark = linked.contains(&(pl.kind.clone(), pl.id.clone()));
                    let count = pl.count.map(|c| format!("   {c} songs")).unwrap_or_default();
                    let text = format!("{}{}{count}", if mark { "✓ " } else { "" }, core::short(&pl.name, 40));
                    let r = ui.add_sized([ui.available_width(), 34.0], egui::Button::new(RichText::new(text).font(body(13.5)).color(p.fg)).fill(Color32::TRANSPARENT));
                    if r.clicked() {
                        pick = Some(pl.clone());
                    }
                }
            });
            ui.add_space(8.0);
            if ui.button("Cancel").clicked() {
                close = true;
            }
        });
        if m.should_close() || close || pick.is_some() {
            self.x.sp_pick = None;
        }
        if let Some(pl) = pick {
            self.import_my(pl);
        }
    }

    pub(super) fn unlink_spotify(&mut self, pid: &str) {
        let mut links = self.s.get("spotify_links").as_object().cloned().unwrap_or_default();
        links.remove(pid);
        self.s.set("spotify_links", Value::Object(links));
        self.s.save();
        self.toast("Stopped syncing that playlist (it stays on YouTube Music)", 4.0);
    }

    /// Settings: the synced playlists.
    pub(super) fn spotify_links_ui(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let links = self.s.get("spotify_links").as_object().cloned().unwrap_or_default();
        ui.add_space(6.0);
        if links.is_empty() {
            ui.label(RichText::new("No synced playlists yet.").font(body(12.5)).color(p.faint));
            return;
        }
        let mut stop = None;
        for (pid, ln) in &links {
            ui.horizontal(|ui| {
                let name = ln.get("name").and_then(Value::as_str).unwrap_or("Playlist");
                let n = ln.get("known").and_then(Value::as_array).map_or(0, |a| a.len());
                let when = ln.get("synced").and_then(Value::as_f64).and_then(|t| chrono::DateTime::from_timestamp(t as i64, 0))
                    .map(|d| d.with_timezone(&chrono::Local).format("%d %b %H:%M").to_string()).unwrap_or_default();
                ui.label(RichText::new(core::short(name, 40)).font(bold(13.0)).color(p.fg));
                ui.label(RichText::new(format!("   {n} songs · synced {when}")).font(body(12.0)).color(p.dim));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.button(RichText::new("Stop syncing").font(body(12.0)).color(p.dim)).clicked() {
                        stop = Some(pid.clone());
                    }
                });
            });
        }
        if let Some(pid) = stop {
            self.unlink_spotify(&pid);
        }
    }
}
