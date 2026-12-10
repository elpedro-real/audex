//! YouTube Music account: sign-in window, pasted login, checking it, your playlists and editing them.

use super::{App, Dialog};
use crate::core;
use crate::ytm::{self, Item, Yt};
use once_cell::sync::Lazy;
use regex::Regex;
use serde_json::{json, Value};
use std::sync::Arc;

/// Pull the cookie + x-goog-authuser out of whatever was pasted: "Copy request headers" (any browser),
/// "Copy as cURL" (bash or cmd), "Copy as fetch", or just the cookie value.
pub fn parse_login(raw: &str) -> Result<(String, String), String> {
    static CARET: Lazy<Regex> = Lazy::new(|| Regex::new(r"\^(.)").unwrap());
    static CONT: Lazy<Regex> = Lazy::new(|| Regex::new(r"\\\n").unwrap());
    static HDR: Lazy<Regex> = Lazy::new(|| Regex::new(r#"(?s)(?:-H|--header)\s+(?:'([^']*)'|"((?:[^"\\]|\\.)*)")"#).unwrap());
    static CK: Lazy<Regex> = Lazy::new(|| Regex::new(r#"(?s)(?:-b|--cookie)\s+(?:'([^']*)'|"((?:[^"\\]|\\.)*)")"#).unwrap());
    static JS: Lazy<Regex> = Lazy::new(|| Regex::new(r#"(?i)"(cookie|x-goog-authuser)"\s*:\s*"((?:[^"\\]|\\.)*)""#).unwrap());
    let mut txt = raw.replace('\r', "").trim().to_string();
    if txt.contains("^\"") {
        txt = CARET.replace_all(&txt, "$1").into_owned();
    }
    txt = CONT.replace_all(&txt, " ").into_owned();
    let mut found: Vec<(String, String)> = vec![];
    fn put(found: &mut Vec<(String, String)>, name: &str, val: &str) {
        let (n, v) = (name.trim().to_lowercase(), val.trim().to_string());
        if (n == "cookie" || n == "x-goog-authuser") && !v.is_empty() && !found.iter().any(|(k, _)| *k == n) {
            found.push((n, v));
        }
    }
    for c in HDR.captures_iter(&txt) {
        let h = c.get(1).or(c.get(2)).map_or("", |m| m.as_str());
        if let Some((k, v)) = h.split_once(':') {
            put(&mut found, k, v);
        }
    }
    for c in CK.captures_iter(&txt) {
        put(&mut found, "cookie", c.get(1).or(c.get(2)).map_or("", |m| m.as_str()));
    }
    for c in JS.captures_iter(&txt) {
        put(&mut found, &c[1], &c[2].replace("\\\"", "\""));
    }
    let lines: Vec<&str> = txt.split('\n').map(str::trim).collect();
    for (i, ln) in lines.iter().enumerate() {
        let low = ln.to_lowercase();
        for key in ["cookie", "x-goog-authuser"] {
            if low.starts_with(&format!("{key}:")) {
                let mut v = ln[key.len() + 1..].trim().to_string();
                if v.is_empty() && i + 1 < lines.len() {
                    v = lines[i + 1].to_string();
                }
                put(&mut found, key, &v);
            } else if low == key && i + 1 < lines.len() {
                put(&mut found, key, lines[i + 1]);
            }
        }
    }
    if !found.iter().any(|(k, _)| k == "cookie") && txt.contains("SAPISID=") && !txt.contains('\n') {
        let t = txt.trim_start_matches("Cookie:").trim_start_matches("cookie:").to_string();
        put(&mut found, "cookie", &t);
    }
    let get = |k: &str| found.iter().find(|(kk, _)| kk == k).map(|x| x.1.clone());
    let cookie = get("cookie").unwrap_or_default();
    if cookie.is_empty() {
        return Err("No cookie found in what you pasted. Right-click a 'player?prettyPrint=false' (or next / browse) line from music.youtube.com → Copy → Copy as cURL. Not 'videoplayback' lines.".into());
    }
    if !cookie.contains("__Secure-3PAPISID=") {
        return Err("That cookie isn't from a signed-in session. Make sure you're signed in on music.youtube.com, then copy the request again.".into());
    }
    let keep: Vec<String> = cookie.replace('"', "").split(';').map(str::trim)
        .filter(|p| p.split_once('=').is_some_and(|(k, _)| !k.is_empty() && !k.contains(' ')))
        .map(String::from).collect();
    let cookie = keep.join("; ");
    if !cookie.contains("__Secure-3PAPISID=") {
        return Err("Couldn't read the login cookie. Try copying the request again.".into());
    }
    let mut authuser = get("x-goog-authuser").unwrap_or("0".into());
    if !authuser.chars().all(|c| c.is_ascii_digit()) || authuser.is_empty() {
        authuser = "0".into();
    }
    Ok((cookie, authuser))
}

pub fn is_auth_error(m: &str) -> bool {
    let m = m.to_lowercase();
    m.contains("401") || m.contains("unauthorized") || m.contains("unauthenticated") || m.contains("login_required")
}

/// The login file, in the format ytmusicapi writes (so the Python build reads it too).
fn login_json(cookie: &str, authuser: &str) -> Value {
    json!({"user-agent": core::BROWSER_UA, "accept": "*/*", "accept-encoding": "gzip, deflate",
           "content-type": "application/json", "content-encoding": "gzip", "origin": "https://music.youtube.com",
           "x-origin": "https://music.youtube.com", "x-goog-authuser": authuser, "cookie": cookie,
           "authorization": "SAPISIDHASH 0_0"})
}

impl App {
    pub(super) fn set_yt(&mut self, yt: Yt) {
        self.authed = yt.is_signed_in();
        self.yt = Arc::new(yt);
        self.my_playlists = None;
        self.x.my_pl = None;
        self.home_state = 0;
    }

    pub(super) fn auth_failed(&mut self, m: &str, what: &str) {
        core::log(format!("sign-in rejected while trying to {what}: {}", core::short(m, 200)));
        self.x.auth_expired = true;
        self.toast("YouTube Music didn't accept your sign-in (it expired or was signed out in the browser). Connect again in Settings.", 9.0);
    }

    fn fail_toast(&mut self, m: &str, what: &str, msg: &str) {
        if is_auth_error(m) {
            self.auth_failed(m, what);
        } else {
            self.toast(&format!("{msg}: {m}"), 6.0);
        }
    }

    /// Quietly test the saved sign-in at start-up, so an expired one shows in Settings right away.
    pub(super) fn check_sign_in(&mut self) {
        if !self.authed {
            return;
        }
        self.task(|yt| yt.account_name(), |a, r| match r {
            Ok(n) => {
                a.x.acct_name = n;
                a.x.auth_expired = false;
            }
            Err(m) if is_auth_error(&m) => {
                a.x.auth_expired = true;
                core::log(format!("saved sign-in rejected at start-up: {}", core::short(&m, 200)));
            }
            Err(_) => {}
        });
    }

    pub(super) fn google_signin(&mut self) {
        self.x.acct_err.clear();
        self.x.signing_in = true;
        self.task(|_| {
            let r = crate::signin::run("google", false)?;
            r.get("cookie").and_then(Value::as_str).map(String::from).ok_or_else(|| "closed".to_string())
        }, |a, r| {
            a.x.signing_in = false;
            match r {
                Ok(cookie) => a.connect_account(cookie, "0".into()),
                Err(m) if m == "closed" => {}
                Err(m) => {
                    core::log(format!("google sign-in window failed: {m}"));
                    a.x.acct_err = format!("The sign-in window didn't work here ({}). Use “Paste a login instead” below.", core::short(&m, 80));
                    a.x.acct_manual = true;
                }
            }
        });
    }

    pub(super) fn connect_manual(&mut self, raw: &str) {
        match parse_login(raw) {
            Ok((c, u)) => self.connect_account(c, u),
            Err(e) => self.x.acct_err = e,
        }
    }

    pub(super) fn connect_account(&mut self, cookie: String, authuser: String) {
        self.x.acct_err.clear();
        self.toast("Connecting…", 2.0);
        self.task(move |_| {
            let yt = Yt::with_login(&cookie, &authuser).ok_or("That login has no SAPISID cookie.")?;
            yt.library_playlists().map_err(|e| format!("YouTube didn't accept that login. Make sure you're signed in on music.youtube.com, reload the page and copy a fresh 'player' or 'browse' request. ({})", core::short(&e, 120)))?;
            let name = yt.account_name().unwrap_or_default();
            let tmp = core::data("browser.json.new");
            std::fs::write(&tmp, serde_json::to_string_pretty(&login_json(&cookie, &authuser)).unwrap()).map_err(|e| e.to_string())?;
            std::fs::rename(&tmp, core::data("browser.json")).map_err(|e| e.to_string())?;
            Ok((yt, name))
        }, |a, r| match r {
            Ok((yt, name)) => {
                a.set_yt(yt);
                a.x.acct_name = name;
                a.x.auth_expired = false;
                a.x.acct_text.clear();
                a.x.acct_manual = false;
                a.toast("Connected! Your playlists are in Library → From your account.", 4.5);
            }
            Err(m) => a.x.acct_err = m,
        });
    }

    pub(super) fn disconnect_account(&mut self) {
        let _ = std::fs::remove_file(core::data("browser.json"));
        self.set_yt(Yt::anon());
        self.x.acct_name.clear();
        self.toast("Disconnected", 2.0);
    }

    pub(super) fn need_account(&mut self) -> bool {
        if self.authed {
            return false;
        }
        self.toast("Connect your YouTube Music account in Settings to make playlists", 5.0);
        true
    }

    /// Your playlists (and ones saved in Audex) for "Add to playlist", cached for a minute.
    pub(super) fn load_my_playlists(&mut self) {
        if self.x.my_pl.as_ref().is_some_and(|(t, _)| core::now() - t < 60.0) || self.x.my_pl_loading {
            return;
        }
        self.x.my_pl_loading = true;
        let saved: Vec<Item> = self.saved().into_iter().filter(|x| x.kind == "playlist").collect();
        self.task(|yt| {
            let me = yt.account_name().unwrap_or_default();
            let rows = yt.library_playlists()?;
            Ok((me, rows))
        }, move |a, r| {
            a.x.my_pl_loading = false;
            match r {
                Ok((me, rows)) => {
                    let (mut mine, mut others) = (vec![], vec![]);
                    let mut seen = std::collections::HashSet::new();
                    for p in rows {
                        if p.id.is_empty() || p.id == "LM" || p.id == "SE" || p.id.starts_with("RD") || !seen.insert(p.id.clone()) {
                            continue;
                        }
                        if p.artist.is_empty() || me.is_empty() || p.artist == me {
                            mine.push((p.id, p.title));
                        } else {
                            others.push((p.id, p.title));
                        }
                    }
                    for x in saved {
                        if x.id != "LM" && !x.id.starts_with("RD") && seen.insert(x.id.clone()) {
                            others.push((x.id, x.title));
                        }
                    }
                    if a.x.acct_name.is_empty() {
                        a.x.acct_name = me;
                    }
                    mine.extend(others);
                    a.x.my_pl = Some((core::now(), mine));
                }
                Err(m) => a.fail_toast(&m, "load your playlists", "Couldn't load your playlists"),
            }
        });
    }

    /// The "Add to playlist" submenu for one or more songs.
    pub(super) fn playlist_menu(&mut self, ui: &mut egui::Ui, items: &[Item]) {
        ui.menu_button(format!("{}  Add to playlist…", egui_phosphor::regular::PLAYLIST), |ui| {
            if !self.authed {
                ui.label("Connect your account in Settings first");
                return;
            }
            if ui.button(format!("{}  New playlist…", egui_phosphor::regular::PLUS)).clicked() {
                self.new_playlist(items.to_vec());
                ui.close();
            }
            ui.separator();
            self.load_my_playlists();
            match self.x.my_pl.clone() {
                None => {
                    ui.label("Loading…");
                }
                Some((_, l)) => {
                    egui::ScrollArea::vertical().max_height(360.0).show(ui, |ui| {
                        for (pid, title) in l {
                            if ui.button(core::short(&title, 40)).clicked() {
                                self.add_to_playlist(&pid, &title, items.to_vec());
                                ui.close();
                            }
                        }
                    });
                }
            }
        });
    }

    pub(super) fn add_to_playlist(&mut self, pid: &str, title: &str, items: Vec<Item>) {
        let mut vids: Vec<String> = vec![];
        for i in &items {
            if !vids.contains(&i.id) {
                vids.push(i.id.clone());
            }
        }
        let (pid2, title, pid3) = (pid.to_string(), title.to_string(), pid.to_string());
        let what = if vids.len() == 1 { core::short(&items[0].title, 34) } else { format!("{} songs", vids.len()) };
        self.task(move |yt| yt.add_playlist_items(&pid2, &vids, true), move |a, r| match r {
            Ok(()) => {
                a.toast(&format!("Added {what} to {}", core::short(&title, 34)), 3.5);
                if a.page == super::Page::Collection && a.coll.as_ref().is_some_and(|c| c.id == pid3) {
                    let it = Item { kind: "playlist".into(), id: pid3.clone(), ..Default::default() };
                    a.open_collection(&it);
                }
            }
            Err(m) if ["403", "forbidden", "permission", "not allowed", "status"].iter().any(|k| m.to_lowercase().contains(k)) && !is_auth_error(&m) => {
                core::log(format!("add_playlist_items failed: {}", core::short(&m, 400)));
                a.toast(&format!("YouTube Music won't let you change “{}”. Only playlists you made can be edited (use Queue → Save as playlist to make your own copy).", core::short(&title, 30)), 8.0);
            }
            Err(m) => a.fail_toast(&m, "add to a playlist", "Couldn't add to playlist"),
        });
    }

    pub(super) fn new_playlist(&mut self, items: Vec<Item>) {
        if self.need_account() {
            return;
        }
        self.x.dialog = Some(Dialog::ask("New playlist", "Name for the new playlist\n(it's private: change that on YouTube Music any time)", "Create", "",
            Box::new(move |a: &mut App, name: String| {
                let name: String = name.trim().chars().take(150).collect();
                if name.is_empty() {
                    return;
                }
                let mut vids: Vec<String> = vec![];
                for i in &items {
                    if !i.id.is_empty() && !vids.contains(&i.id) {
                        vids.push(i.id.clone());
                    }
                }
                let n = vids.len();
                let nm = name.clone();
                a.task(move |yt| yt.create_playlist(&nm, "Made with Audex", &vids), move |a, r| match r {
                    Ok(_) => {
                        a.x.my_pl = None;
                        a.my_playlists = None;
                        let extra = if n > 0 { format!(" with {n} song{}", if n > 1 { "s" } else { "" }) } else { String::new() };
                        a.toast(&format!("Created “{}”{extra} on YouTube Music", core::short(&name, 34)), 4.5);
                        if a.page == super::Page::Library {
                            a.refresh_account_library();
                        }
                    }
                    Err(m) => a.fail_toast(&m, "create a playlist", "Couldn't create the playlist"),
                });
            })));
    }

    pub(super) fn remove_from_playlist(&mut self, item: &Item) {
        let Some(c) = self.coll.clone() else { return };
        if !c.owned || item.svid.is_empty() {
            return;
        }
        let (pid, vid, svid) = (c.id.clone(), item.id.clone(), item.svid.clone());
        let title = c.title.clone();
        self.task(move |yt| yt.remove_playlist_items(&pid, &[(vid, svid)]), {
            let svid = item.svid.clone();
            move |a, r| match r {
                Ok(()) => {
                    if let Some(cc) = &mut a.coll {
                        cc.tracks.retain(|t| t.svid != svid);
                    }
                    a.toast(&format!("Removed from {}", core::short(&title, 34)), 2.5);
                }
                Err(m) => a.fail_toast(&m, "remove a song", "Couldn't remove it"),
            }
        });
    }

    pub(super) fn delete_playlist(&mut self, item: &Item) {
        let it = item.clone();
        self.x.dialog = Some(Dialog::confirm(&format!("Delete “{}”?", core::short(&item.title, 40)),
            "It's removed from your YouTube Music account. This can't be undone.", "Delete", true,
            Box::new(move |a: &mut App, _| {
                let id = it.id.clone();
                let it2 = it.clone();
                a.task(move |yt| yt.delete_playlist(&id), move |a, r| match r {
                    Ok(()) => {
                        a.x.my_pl = None;
                        a.my_playlists = None;
                        if a.is_saved(&it2) {
                            a.toggle_saved(&it2);
                        }
                        a.toast("Playlist deleted", 2.5);
                        if a.page == super::Page::Library {
                            a.refresh_account_library();
                        } else if a.page == super::Page::Collection && a.coll.as_ref().is_some_and(|c| c.id == it2.id) {
                            a.go(super::Page::Library);
                        }
                    }
                    Err(m) => a.fail_toast(&m, "delete a playlist", "Couldn't delete it"),
                });
            })));
    }

    /// Library → From your account: Liked songs and your playlists.
    pub(super) fn refresh_account_library(&mut self) {
        if !self.authed {
            return;
        }
        self.my_playlists = Some(vec![]);
        self.x.lib_loading = true;
        self.task(|yt| {
            let me = yt.account_name().unwrap_or_default();
            Ok((me, yt.library_playlists()?))
        }, |a, r| {
            a.x.lib_loading = false;
            match r {
                Ok((me, rows)) => {
                    let mut items = vec![Item { kind: "playlist".into(), id: "LM".into(), title: "Liked songs".into(), artist: "Auto playlist".into(), dur: "Playlist".into(), ..Default::default() }];
                    a.x.own.clear();
                    for p in rows {
                        if p.id.is_empty() || p.id == "LM" {
                            continue;
                        }
                        if !me.is_empty() && p.artist == me {
                            a.x.own.insert(p.id.clone());
                        }
                        items.push(Item { dur: if p.dur.is_empty() { "Playlist".into() } else { p.dur.clone() }, ..p });
                    }
                    if a.x.acct_name.is_empty() {
                        a.x.acct_name = me;
                    }
                    a.my_playlists = Some(items);
                }
                Err(m) => {
                    a.my_playlists = None;
                    if is_auth_error(&m) {
                        a.auth_failed(&m, "load your library");
                        a.x.lib_msg = "Your YouTube Music sign-in expired. Connect again in Settings.".into();
                    } else {
                        a.x.lib_msg = format!("Couldn't load your library: {m}");
                    }
                }
            }
        });
    }

    /// Library → "Save link": a YouTube / YouTube Music link (or a Spotify one, which is imported).
    pub(super) fn add_link(&mut self) {
        let text = self.x.link_text.trim().to_string();
        if crate::spotify::spotify_link(&text).is_some() {
            self.import_spotify(&text);
            self.x.link_text.clear();
            return;
        }
        let Some((kind, id)) = ytm::parse_link(&text) else {
            self.toast("That doesn't look like a YouTube or YouTube Music link", 3.0);
            return;
        };
        self.toast("Adding…", 2.0);
        self.task(move |yt| {
            if kind == "song" {
                yt.song_details(&id)
            } else {
                let c = if kind == "album" { yt.album(&id)? } else { yt.playlist(&id, 1)? };
                Ok(Item { kind: c.kind, id: c.id, title: c.title, artist: c.artist, thumb: c.thumb,
                          dur: if kind == "album" { "Album".into() } else { "Playlist".into() }, ..Default::default() })
            }
        }, |a, r| match r {
            Ok(it) => {
                a.x.link_text.clear();
                a.x.lib_tab = 0;
                if !a.is_saved(&it) {
                    a.toggle_saved(&it);
                }
            }
            Err(m) => a.toast(&format!("Couldn't add that link: {m}"), 5.0),
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn logins() {
        let curl = "curl 'https://music.youtube.com/youtubei/v1/browse?prettyPrint=false' \\\n  -H 'accept: */*' \\\n  -H 'cookie: VISITOR=1; SAPISID=abc; __Secure-3PAPISID=abc; X=\"y\"' \\\n  -H 'x-goog-authuser: 1'";
        assert_eq!(parse_login(curl).unwrap(), ("VISITOR=1; SAPISID=abc; __Secure-3PAPISID=abc; X=y".into(), "1".into()));
        let cmd = "curl ^\"https://music.youtube.com/x^\" ^\n  -H ^\"cookie: SAPISID=a; __Secure-3PAPISID=a^\"";
        assert_eq!(parse_login(cmd).unwrap().0, "SAPISID=a; __Secure-3PAPISID=a");
        let hdrs = "accept\n*/*\ncookie\nSAPISID=a; __Secure-3PAPISID=b\nx-goog-authuser\n2";
        assert_eq!(parse_login(hdrs).unwrap(), ("SAPISID=a; __Secure-3PAPISID=b".into(), "2".into()));
        assert!(parse_login("hello").is_err());
        assert!(parse_login("cookie: A=1").is_err());
    }
}
