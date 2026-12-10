//! Spotify: links, reading playlists, matching songs on YouTube Music, the signed-in account.

use once_cell::sync::Lazy;
use regex::Regex;

/// ("playlist" | "album" | "track", id) from an open.spotify.com link or spotify: URI.
pub fn spotify_link(text: &str) -> Option<(String, String)> {
    static RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?|spotify:)(playlist|album|track)[/:]([A-Za-z0-9]{10,})").unwrap());
    let c = RE.captures(text)?;
    Some((c[1].to_string(), c[2].to_string()))
}

use crate::core::{self, log};
use crate::ytm::{Item, Yt};
use parking_lot::Mutex;
use serde_json::{json, Map, Value};

/// One Spotify song: a stable key (its URI) and what's needed to find it on YouTube Music.
#[derive(Clone, Debug, Default)]
pub struct SpTrack {
    pub key: String,
    pub title: String,
    pub artist: String,
    pub ms: f64,
}

/// One of your own Spotify playlists (or Liked Songs).
#[derive(Clone, Debug)]
pub struct SpList {
    pub kind: String,
    pub id: String,
    pub name: String,
    pub count: Option<i64>,
}

fn find_key<'a>(o: &'a Value, key: &str) -> Option<&'a Value> {
    match o {
        Value::Object(m) => {
            if m.contains_key(key) {
                return Some(o);
            }
            m.values().find_map(|v| find_key(v, key))
        }
        Value::Array(a) => a.iter().find_map(|v| find_key(v, key)),
        _ => None,
    }
}

fn spaces(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Name + songs of a public Spotify playlist / album / track, read from Spotify's embed player page (no
/// Spotify account or API key needed).
pub fn spotify_tracks(kind: &str, sid: &str) -> Result<(String, Vec<SpTrack>), String> {
    let html = core::http().get(format!("https://open.spotify.com/embed/{kind}/{sid}")).header("Accept-Language", "en")
        .send().map_err(|e| e.to_string())?.error_for_status().map_err(|e| e.to_string())?.text().map_err(|e| e.to_string())?;
    parse_embed(&html, kind)
}

pub fn parse_embed(html: &str, kind: &str) -> Result<(String, Vec<SpTrack>), String> {
    static RE: Lazy<Regex> = Lazy::new(|| Regex::new(r#"(?s)<script id="__NEXT_DATA__" type="application/json">(.*?)</script>"#).unwrap());
    let c = RE.captures(html).ok_or("Spotify's page changed (no data found)")?;
    let data: Value = serde_json::from_str(&c[1]).map_err(|e| e.to_string())?;
    let ent = find_key(&data, "trackList").cloned()
        .or_else(|| find_key(&data, "entity").and_then(|e| e.get("entity")).cloned())
        .unwrap_or(json!({}));
    let s = |v: &Value, k: &str| v.get(k).and_then(Value::as_str).unwrap_or("").to_string();
    let mut name = s(&ent, "name");
    if name.is_empty() {
        name = s(&ent, "title");
    }
    if name.is_empty() {
        name = format!("Spotify {kind}");
    }
    let rows: Vec<Value> = match ent.get("trackList").and_then(Value::as_array) {
        Some(a) => a.clone(),
        None if kind == "track" => vec![ent.clone()],
        None => vec![],
    };
    let mut out = vec![];
    for t in rows {
        let mut title = s(&t, "title");
        if title.is_empty() {
            title = s(&t, "name");
        }
        let mut artist = s(&t, "subtitle");
        if artist.is_empty() {
            artist = t.get("artists").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.get("name").and_then(Value::as_str)).collect::<Vec<_>>().join(", ")).unwrap_or_default();
        }
        if !title.is_empty() {
            let mut key = s(&t, "uri");
            if key.is_empty() {
                key = format!("{title}|{artist}");
            }
            out.push(SpTrack { key, title, artist: spaces(&artist), ms: t.get("duration").and_then(Value::as_f64).unwrap_or(0.0) });
        }
    }
    if out.is_empty() {
        return Err("no songs found (is the playlist public?)".into());
    }
    Ok((name, out))
}

fn norm(t: &str) -> String {
    static A: Lazy<Regex> = Lazy::new(|| Regex::new(r"\(.*?\)|\[.*?\]|- .*remaster.*|feat\..*").unwrap());
    static B: Lazy<Regex> = Lazy::new(|| Regex::new(r"[^a-z0-9\u{00c0}-\u{ffff}]+").unwrap());
    let t = A.replace_all(&t.to_lowercase(), "").into_owned();
    B.replace_all(&t, " ").trim().to_string()
}

/// Best YouTube Music song for a Spotify track: same title and artist, length within a few seconds.
pub fn match_on_youtube(yt: &Yt, st: &SpTrack) -> Option<Item> {
    let first = st.artist.split(',').next().unwrap_or("").trim();
    let cands = yt.search(&format!("{} {first}", st.title), "songs", 5).ok()?;
    let cands: Vec<Item> = cands.into_iter().filter(|t| !t.id.is_empty()).take(5).collect();
    let (wt, wa, ws) = (norm(&st.title), norm(first), st.ms / 1000.0);
    let score = |t: &Item| {
        let mut sc = 0.0;
        let nt = norm(&t.title);
        if nt == wt {
            sc += 3.0;
        } else if !wt.is_empty() && (nt.contains(&wt) || wt.contains(&nt)) {
            sc += 1.5;
        }
        if !wa.is_empty() && norm(&t.artist).contains(&wa) {
            sc += 2.0;
        }
        let d = core::secs(&t.dur);
        if ws > 0.0 && d > 0.0 {
            sc += (2.0 - (d - ws).abs() / 4.0).max(0.0);
        }
        sc
    };
    let best = cands.into_iter().max_by(|a, b| score(a).partial_cmp(&score(b)).unwrap_or(std::cmp::Ordering::Equal))?;
    (score(&best) >= 2.0).then_some(best)
}

/// Match many songs, 6 at a time; `progress(done, total)` every 5 songs.
pub fn match_all(yt: &Yt, songs: &[SpTrack], progress: &(dyn Fn(usize, usize) + Sync)) -> Vec<Option<Item>> {
    let out: Mutex<Vec<Option<Item>>> = Mutex::new(vec![None; songs.len()]);
    let next = std::sync::atomic::AtomicUsize::new(0);
    let done = std::sync::atomic::AtomicUsize::new(0);
    std::thread::scope(|sc| {
        for _ in 0..6 {
            sc.spawn(|| loop {
                let i = next.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                if i >= songs.len() {
                    break;
                }
                let m = match_on_youtube(yt, &songs[i]);
                out.lock()[i] = m;
                let n = done.fetch_add(1, std::sync::atomic::Ordering::SeqCst) + 1;
                if n % 5 == 0 || n == songs.len() {
                    progress(n, songs.len());
                }
            });
        }
    });
    out.into_inner()
}

// ------------------------------------------------------------------------------------------- the account

/// The signed-in Spotify account: a web player token, renewed quietly in the background when it runs out.
pub struct SpotifyAccount {
    data: Mutex<Map<String, Value>>,
    renew: Mutex<()>,
}

fn file() -> std::path::PathBuf {
    core::data("spotify.json")
}

impl SpotifyAccount {
    pub fn load() -> SpotifyAccount {
        let data = std::fs::read_to_string(file()).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default();
        SpotifyAccount { data: Mutex::new(data), renew: Mutex::new(()) }
    }

    pub fn signed_in(&self) -> bool {
        self.data.lock().get("signed_in").and_then(Value::as_bool).unwrap_or(false)
    }

    pub fn name(&self) -> String {
        self.data.lock().get("name").and_then(Value::as_str).filter(|s| !s.is_empty()).unwrap_or("Spotify").to_string()
    }

    fn save(&self) {
        let d = Value::Object(self.data.lock().clone());
        let _ = std::fs::write(file(), d.to_string());
    }

    pub fn set_token(&self, tok: &str, expires: f64) {
        {
            let mut d = self.data.lock();
            d.insert("token".into(), json!(tok));
            d.insert("expires".into(), json!(expires));
            d.insert("signed_in".into(), json!(true));
        }
        match self.get("https://api.spotify.com/v1/me", false) {
            Ok(me) => {
                let n = me.get("display_name").and_then(Value::as_str).filter(|s| !s.is_empty()).or(me.get("id").and_then(Value::as_str)).unwrap_or("").to_string();
                self.data.lock().insert("name".into(), json!(n));
            }
            Err(e) => log(format!("spotify: /me failed: {e}")),
        }
        self.save();
    }

    pub fn sign_out(&self) {
        self.data.lock().clear();
        let _ = std::fs::remove_file(file());
    }

    fn token(&self, fresh: bool) -> Result<String, String> {
        let _g = self.renew.lock();
        {
            let d = self.data.lock();
            let exp = d.get("expires").and_then(Value::as_f64).unwrap_or(0.0);
            if let Some(t) = d.get("token").and_then(Value::as_str) {
                if !fresh && core::now() < exp {
                    return Ok(t.to_string());
                }
            }
        }
        let r = crate::signin::run("spotify", true)?; // the saved browser session gets a new token
        let tok = r.get("token").and_then(Value::as_str).filter(|t| !t.is_empty()).ok_or("Spotify sign-in expired: sign in again in Settings")?.to_string();
        let exp = r.get("expires").and_then(Value::as_f64).unwrap_or(core::now() + 2400.0);
        {
            let mut d = self.data.lock();
            d.insert("token".into(), json!(tok));
            d.insert("expires".into(), json!(exp));
        }
        self.save();
        Ok(tok)
    }

    fn get(&self, url: &str, renew: bool) -> Result<Value, String> {
        let mut tok = if renew { self.token(false)? } else { self.data.lock().get("token").and_then(Value::as_str).unwrap_or("").to_string() };
        let mut last = String::new();
        for attempt in 0..3 {
            let r = core::http().get(url).bearer_auth(&tok).send().map_err(|e| e.to_string())?;
            let st = r.status().as_u16();
            if st == 401 && renew && attempt == 0 {
                tok = self.token(true)?;
                continue;
            }
            if st == 429 {
                let wait = r.headers().get("Retry-After").and_then(|v| v.to_str().ok()).and_then(|v| v.parse().ok()).unwrap_or(2u64).min(10);
                std::thread::sleep(std::time::Duration::from_secs(wait));
                last = "Spotify is busy (429)".into();
                continue;
            }
            let r = r.error_for_status().map_err(|e| e.to_string())?;
            return r.json().map_err(|e| e.to_string());
        }
        Err(last)
    }

    pub fn playlists(&self) -> Result<Vec<SpList>, String> {
        let mut out = vec![SpList { kind: "liked".into(), id: "liked".into(), name: "Liked Songs".into(), count: None }];
        let mut url = Some("https://api.spotify.com/v1/me/playlists?limit=50".to_string());
        while let Some(u) = url.take() {
            if out.len() >= 500 {
                break;
            }
            let j = self.get(&u, true)?;
            for p in j.get("items").and_then(Value::as_array).into_iter().flatten() {
                if let Some(id) = p.get("id").and_then(Value::as_str) {
                    out.push(SpList { kind: "playlist".into(), id: id.into(),
                                      name: p.get("name").and_then(Value::as_str).unwrap_or("Playlist").into(),
                                      count: p.pointer("/tracks/total").and_then(Value::as_i64) });
                }
            }
            url = j.get("next").and_then(Value::as_str).map(String::from);
        }
        Ok(out)
    }

    pub fn tracks(&self, kind: &str, sid: &str) -> Result<(String, Vec<SpTrack>), String> {
        let (name, mut url) = if kind == "liked" {
            ("Liked Songs".to_string(), Some("https://api.spotify.com/v1/me/tracks?limit=50".to_string()))
        } else {
            let meta = self.get(&format!("https://api.spotify.com/v1/playlists/{sid}?fields=name"), true)?;
            (meta.get("name").and_then(Value::as_str).unwrap_or("Playlist").to_string(),
             Some(format!("https://api.spotify.com/v1/playlists/{sid}/tracks?limit=100")))
        };
        let mut out = vec![];
        while let Some(u) = url.take() {
            if out.len() >= 10000 {
                break;
            }
            let j = self.get(&u, true)?;
            for it in j.get("items").and_then(Value::as_array).into_iter().flatten() {
                let Some(t) = it.get("track") else { continue };
                let Some(n) = t.get("name").and_then(Value::as_str).filter(|n| !n.is_empty()) else { continue };
                if t.get("type").and_then(Value::as_str).unwrap_or("track") != "track" {
                    continue;
                }
                out.push(SpTrack {
                    key: t.get("uri").and_then(Value::as_str).map(String::from).unwrap_or(format!("{n}|")),
                    title: n.into(),
                    artist: t.get("artists").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.get("name").and_then(Value::as_str)).collect::<Vec<_>>().join(", ")).unwrap_or_default(),
                    ms: t.get("duration_ms").and_then(Value::as_f64).unwrap_or(0.0),
                });
            }
            url = j.get("next").and_then(Value::as_str).map(String::from);
        }
        Ok((name, out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn embed() {
        let html = r#"<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"state":{"data":{"entity":{"name":"Chill Mix","trackList":[{"uri":"spotify:track:1","title":"Get Lucky","subtitle":"Daft Punk,  Pharrell Williams","duration":369000}]}}}}}}</script></html>"#;
        let (n, t) = parse_embed(html, "playlist").unwrap();
        assert_eq!(n, "Chill Mix");
        assert_eq!(t[0].artist, "Daft Punk, Pharrell Williams");
        assert_eq!(norm("Get Lucky (feat. Pharrell) - 2013 Remaster"), "get lucky");
        assert_eq!(spotify_link("https://open.spotify.com/intl-de/playlist/37i9dQZF1DXcBWIGoYBM5M?si=x"), Some(("playlist".into(), "37i9dQZF1DXcBWIGoYBM5M".into())));
    }
}

#[cfg(test)]
mod live {
    #[test]
    fn embed_live() {
        if std::env::var("AUDEX_NET").is_err() {
            return;
        }
        let (n, t) = super::spotify_tracks("playlist", "37i9dQZF1DXcBWIGoYBM5M").unwrap();
        eprintln!("{n}: {} songs, first {:?}", t.len(), t.first());
        let m = super::match_on_youtube(&crate::ytm::Yt::anon(), &t[0]);
        eprintln!("match: {:?}", m.map(|m| (m.title, m.artist)));
    }
}
