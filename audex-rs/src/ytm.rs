//! YouTube Music, spoken to directly (the same "InnerTube" requests the website makes).
//! Results become Audex items: {kind, id, title, artist, album, dur, thumb, aid, svid} like the Python build.

use crate::core::{self, log, BROWSER_UA};
use once_cell::sync::Lazy;
use parking_lot::Mutex;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha1::{Digest, Sha1};

const ORIGIN: &str = "https://music.youtube.com";
const API: &str = "https://music.youtube.com/youtubei/v1/";

// ------------------------------------------------------------------------------------------- items

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Item {
    pub kind: String,
    pub id: String,
    pub title: String,
    pub artist: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub album: String,
    pub dur: String,
    pub thumb: Option<String>,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub aid: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub svid: String,
}

impl Item {
    pub fn from_value(v: &Value) -> Option<Item> {
        let mut it: Item = serde_json::from_value(v.clone()).ok()?;
        if it.id.is_empty() {
            return None;
        }
        if it.kind.is_empty() {
            it.kind = "song".into();
        }
        Some(it)
    }
    pub fn to_value(&self) -> Value {
        serde_json::to_value(self).unwrap_or(Value::Null)
    }
    pub fn is_song(&self) -> bool {
        self.kind == "song"
    }
    pub fn link(&self) -> String {
        match self.kind.as_str() {
            "song" => format!("https://music.youtube.com/watch?v={}", self.id),
            "album" => format!("https://music.youtube.com/browse/{}", self.id),
            "artist" => format!("https://music.youtube.com/channel/{}", self.id),
            _ => format!("https://music.youtube.com/playlist?list={}", self.id),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct Shelf {
    pub title: String,
    pub sub: String,
    pub items: Vec<Item>,
}

#[derive(Clone, Debug, Default)]
pub struct Collection {
    pub kind: String,
    pub id: String,
    pub title: String,
    pub artist: String,
    pub thumb: Option<String>,
    pub sub: String,
    pub owned: bool,
    pub tracks: Vec<Item>,
}

#[derive(Clone, Debug, Default)]
pub struct Artist {
    pub id: String,
    pub name: String,
    pub thumb: Option<String>,
    pub description: String,
    pub subscribers: String,
    pub listeners: String,
    pub songs: Vec<Item>,
    pub songs_playlist: Option<String>,
    pub shelves: Vec<Shelf>,
    pub radio_id: Option<String>,
    pub shuffle_id: Option<String>,
}

#[derive(Clone, Debug, Default)]
pub struct Watch {
    pub tracks: Vec<Item>,
    pub lyrics_id: Option<String>,
    pub related_id: Option<String>,
    pub playlist_id: Option<String>,
}

// ------------------------------------------------------------------------------------------- json paths

/// Follow a path of keys / list indexes ("0") through JSON; None when anything is missing.
pub fn nav<'a>(v: &'a Value, path: &[&str]) -> Option<&'a Value> {
    let mut cur = v;
    for p in path {
        cur = match cur {
            Value::Object(m) => m.get(*p)?,
            Value::Array(a) => a.get(p.parse::<usize>().ok()?)?,
            _ => return None,
        };
    }
    Some(cur)
}

fn s(v: Option<&Value>) -> String {
    v.and_then(Value::as_str).unwrap_or("").to_string()
}

/// All values under `key`, anywhere below `v` (depth first, in order).
pub fn find_all<'a>(v: &'a Value, key: &str, out: &mut Vec<&'a Value>) {
    match v {
        Value::Object(m) => {
            for (k, x) in m {
                if k == key {
                    out.push(x);
                } else {
                    find_all(x, key, out);
                }
            }
        }
        Value::Array(a) => {
            for x in a {
                find_all(x, key, out);
            }
        }
        _ => {}
    }
}

pub fn find<'a>(v: &'a Value, key: &str) -> Option<&'a Value> {
    match v {
        Value::Object(m) => {
            if let Some(x) = m.get(key) {
                return Some(x);
            }
            m.values().find_map(|x| find(x, key))
        }
        Value::Array(a) => a.iter().find_map(|x| find(x, key)),
        _ => None,
    }
}

fn text_of(v: Option<&Value>) -> String {
    let Some(v) = v else { return String::new() };
    if let Some(t) = v.get("simpleText").and_then(Value::as_str) {
        return t.to_string();
    }
    v.get("runs").and_then(Value::as_array).map(|r| r.iter().map(|x| s(x.get("text"))).collect()).unwrap_or_default()
}

#[derive(Clone, Debug)]
pub struct Run {
    pub text: String,
    pub page: String,
    pub browse: String,
    pub video: String,
}

fn runs(v: Option<&Value>) -> Vec<Run> {
    let Some(arr) = v.and_then(|v| v.get("runs")).and_then(Value::as_array) else { return vec![] };
    arr.iter()
        .map(|r| {
            let ne = r.get("navigationEndpoint");
            Run {
                text: s(r.get("text")),
                page: page_type(ne),
                browse: s(ne.and_then(|n| nav(n, &["browseEndpoint", "browseId"]))),
                video: s(ne.and_then(|n| nav(n, &["watchEndpoint", "videoId"]))),
            }
        })
        .collect()
}

fn page_type(ne: Option<&Value>) -> String {
    let p = s(ne.and_then(|n| {
        nav(n, &["browseEndpoint", "browseEndpointContextSupportedConfigs", "browseEndpointContextMusicConfig", "pageType"])
    }));
    p.trim_start_matches("MUSIC_PAGE_TYPE_").to_string()
}

pub fn pick_thumb(thumbs: Option<&Value>, want: i64) -> Option<String> {
    let arr = thumbs?.as_array()?;
    if arr.is_empty() {
        return None;
    }
    for t in arr {
        if t.get("width").and_then(Value::as_i64).unwrap_or(0) >= want {
            return t.get("url").and_then(Value::as_str).map(String::from);
        }
    }
    arr.last()?.get("url").and_then(Value::as_str).map(String::from)
}

fn thumbs_of(r: &Value) -> Option<&Value> {
    nav(r, &["thumbnail", "musicThumbnailRenderer", "thumbnail", "thumbnails"])
        .or_else(|| nav(r, &["thumbnailRenderer", "musicThumbnailRenderer", "thumbnail", "thumbnails"]))
        .or_else(|| nav(r, &["thumbnail", "croppedSquareThumbnailRenderer", "thumbnail", "thumbnails"]))
        .or_else(|| nav(r, &["thumbnail", "thumbnails"]))
        .or_else(|| nav(r, &["foregroundThumbnail", "musicThumbnailRenderer", "thumbnail", "thumbnails"]))
}

static DUR_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"^\d{1,2}(:\d{2}){1,2}$").unwrap());
static YEAR_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"^\d{4}$").unwrap());
static COUNT_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"^([\d,.]+[KM]?)\+? (songs?|tracks?|episodes?)$").unwrap());
const TYPES: [&str; 12] = ["Song", "Video", "Album", "Single", "EP", "Playlist", "Artist", "Episode", "Podcast",
    "Profile", "Station", "Audiobook"];
const SEP: [&str; 4] = [" • ", ", ", " & ", " and "];

fn is_noise(t: &str) -> bool {
    let t = t.trim();
    t.is_empty() || SEP.contains(&t) || t == "•" || TYPES.contains(&t) || DUR_RE.is_match(t) || YEAR_RE.is_match(t)
        || t.ends_with(" views") || t.ends_with(" plays") || t.ends_with(" subscribers") || t.ends_with(" monthly audience")
        || t.ends_with(" monthly listeners") || COUNT_RE.is_match(t)
}

/// A row of a list (search result, playlist / album track, quick pick).
#[derive(Debug, Default)]
struct Row {
    title: String,
    title_run: Option<Run>,
    meta: Vec<Run>,
    fixed: Vec<String>,
    video_id: String,
    set_video_id: String,
    browse_id: String,
    page: String,
    thumbs: Option<String>,
    thumbs_big: Option<String>,
}

fn row(r: &Value) -> Row {
    let cols: Vec<&Value> = r.get("flexColumns").and_then(Value::as_array).map(|a| a.iter().collect()).unwrap_or_default();
    fn col(c: &Value) -> Option<&Value> {
        c.get("musicResponsiveListItemFlexColumnRenderer").and_then(|x| x.get("text"))
    }
    let mut out = Row::default();
    if let Some(c0) = cols.first() {
        let rr = runs(col(c0));
        out.title = rr.iter().map(|x| x.text.as_str()).collect();
        out.title_run = rr.into_iter().next();
    }
    for c in cols.iter().skip(1) {
        let rr = runs(col(c));
        if !out.meta.is_empty() && !rr.is_empty() {
            out.meta.push(Run { text: " • ".into(), page: String::new(), browse: String::new(), video: String::new() });
        }
        out.meta.extend(rr);
    }
    if let Some(fc) = r.get("fixedColumns").and_then(Value::as_array) {
        for c in fc {
            out.fixed.push(text_of(nav(c, &["musicResponsiveListItemFixedColumnRenderer", "text"])));
        }
    }
    out.video_id = s(nav(r, &["playlistItemData", "videoId"]));
    if out.video_id.is_empty() {
        out.video_id = s(nav(r, &["overlay", "musicItemThumbnailOverlayRenderer", "content", "musicPlayButtonRenderer",
            "playNavigationEndpoint", "watchEndpoint", "videoId"]));
    }
    if out.video_id.is_empty() {
        if let Some(t) = &out.title_run {
            out.video_id = t.video.clone();
        }
    }
    out.set_video_id = s(nav(r, &["playlistItemData", "playlistSetVideoId"]));
    out.browse_id = s(nav(r, &["navigationEndpoint", "browseEndpoint", "browseId"]));
    out.page = page_type(r.get("navigationEndpoint"));
    out.thumbs = pick_thumb(thumbs_of(r), 120);
    out.thumbs_big = pick_thumb(thumbs_of(r), 226);
    out
}

fn is_sep(t: &str) -> bool {
    matches!(t.trim(), "" | "," | "&" | "and" | "·" | "•")
}

fn artists_of(meta: &[Run]) -> (String, String) {
    let linked: Vec<&Run> = meta.iter().filter(|r| r.page == "ARTIST" || r.page == "USER_CHANNEL").collect();
    if !linked.is_empty() {
        // keep unlinked names that sit between linked ones ("A, B & C" where B has no page)
        let first = meta.iter().position(|r| r.page == "ARTIST" || r.page == "USER_CHANNEL").unwrap();
        let mut names = vec![];
        for r in &meta[first..] {
            if r.text == " • " {
                break;
            }
            if !is_noise(&r.text) && !is_sep(&r.text) {
                names.push(r.text.trim().to_string());
            }
        }
        let aid = linked.iter().find(|r| r.page == "ARTIST").or(linked.first()).map(|r| r.browse.clone()).unwrap_or_default();
        return (names.join(", "), aid);
    }
    // no links: the first plain text that isn't a type, count, year or length
    for part in meta.split(|r| r.text == " • ") {
        let names: Vec<String> = part.iter().filter(|r| !is_noise(&r.text) && !is_sep(&r.text) && r.page != "ALBUM").map(|r| r.text.trim().to_string()).collect();
        if !names.is_empty() {
            return (names.join(", "), String::new());
        }
    }
    (String::new(), String::new())
}

fn duration_of(row: &Row) -> String {
    for f in &row.fixed {
        if DUR_RE.is_match(f.trim()) {
            return f.trim().to_string();
        }
    }
    row.meta.iter().rev().find(|r| DUR_RE.is_match(r.text.trim())).map(|r| r.text.trim().to_string()).unwrap_or_default()
}

fn track_from_row(r: &Row, thumb: Option<&String>) -> Option<Item> {
    if r.video_id.is_empty() {
        return None;
    }
    let (artist, aid) = artists_of(&r.meta);
    let album = r.meta.iter().find(|x| x.page == "ALBUM").map(|x| x.text.clone()).unwrap_or_default();
    Some(Item {
        kind: "song".into(),
        id: r.video_id.clone(),
        title: if r.title.is_empty() { "Unknown".into() } else { r.title.clone() },
        artist,
        album,
        dur: duration_of(r),
        thumb: r.thumbs.clone().or_else(|| thumb.cloned()),
        aid,
        svid: r.set_video_id.clone(),
    })
}

fn list_items(v: &Value) -> Vec<&Value> {
    let mut out = vec![];
    find_all(v, "musicResponsiveListItemRenderer", &mut out);
    out
}

// ------------------------------------------------------------------------------------------- client

#[derive(Clone)]
struct Auth {
    cookie: String,
    sapisid: String,
    authuser: String,
}

pub struct Yt {
    auth: Option<Auth>,
    visitor: Mutex<Option<String>>,
    /// tests: canned answers handed out in order instead of asking YouTube
    replay: Option<Mutex<std::collections::VecDeque<Value>>>,
}

pub fn client_version() -> String {
    format!("1.{}.01.00", chrono::Local::now().format("%Y%m%d"))
}

impl Yt {
    pub fn anon() -> Yt {
        Yt { auth: None, visitor: Mutex::new(None), replay: None }
    }

    pub fn replay(answers: Vec<Value>) -> Yt {
        Yt { auth: None, visitor: Mutex::new(Some(String::new())), replay: Some(Mutex::new(answers.into())) }
    }

    /// Signed in with the saved login (browser.json, the same file the Python build wrote).
    pub fn signed_in() -> Option<Yt> {
        let txt = std::fs::read_to_string(core::data("browser.json")).ok()?;
        let v: Value = serde_json::from_str(&txt).ok()?;
        let get = |k: &str| {
            v.as_object()?.iter().find(|(kk, _)| kk.eq_ignore_ascii_case(k)).and_then(|(_, x)| x.as_str()).map(String::from)
        };
        let cookie = get("cookie")?;
        let sapisid = cookie_value(&cookie, "__Secure-3PAPISID").or_else(|| cookie_value(&cookie, "SAPISID"))?;
        let authuser = get("x-goog-authuser").unwrap_or_else(|| "0".into());
        Some(Yt { auth: Some(Auth { cookie, sapisid, authuser }), visitor: Mutex::new(None), replay: None })
    }

    /// Signed in with a cookie string (from the sign-in window or a pasted login).
    pub fn with_login(cookie: &str, authuser: &str) -> Option<Yt> {
        let sapisid = cookie_value(cookie, "__Secure-3PAPISID").or_else(|| cookie_value(cookie, "SAPISID"))?;
        Some(Yt { auth: Some(Auth { cookie: cookie.into(), sapisid, authuser: authuser.into() }), visitor: Mutex::new(None), replay: None })
    }

    pub fn is_signed_in(&self) -> bool {
        self.auth.is_some()
    }

    fn visitor_id(&self) -> Option<String> {
        if self.auth.is_some() {
            return None;
        }
        let mut v = self.visitor.lock();
        if v.is_none() {
            static RE: Lazy<Regex> = Lazy::new(|| Regex::new(r#""VISITOR_DATA":"([^"]+)""#).unwrap());
            if let Ok(r) = core::http().get(ORIGIN).header("Accept-Language", "en").send() {
                if let Ok(t) = r.text() {
                    *v = RE.captures(&t).map(|c| c[1].to_string());
                }
            }
            if v.is_none() {
                *v = Some(String::new());
            }
        }
        v.clone().filter(|x| !x.is_empty())
    }

    pub fn post(&self, endpoint: &str, mut body: Value, extra: &str) -> Result<Value, String> {
        if let Some(r) = &self.replay {
            return r.lock().pop_front().ok_or_else(|| format!("no canned answer for {endpoint}"));
        }
        body["context"] = json!({"client": {"clientName": "WEB_REMIX", "clientVersion": client_version(), "hl": "en"},
                                 "user": {}});
        let url = format!("{API}{endpoint}?alt=json&prettyPrint=false{extra}");
        let mut req = core::http()
            .post(&url)
            .header("Content-Type", "application/json")
            .header("Origin", ORIGIN)
            .header("Referer", format!("{ORIGIN}/"))
            .header("User-Agent", BROWSER_UA)
            .header("Accept-Language", "en")
            .header("X-Origin", ORIGIN);
        if let Some(a) = &self.auth {
            let ts = core::now() as u64;
            let mut h = Sha1::new();
            h.update(format!("{ts} {} {ORIGIN}", a.sapisid));
            let hash = hex::encode(h.finalize());
            req = req
                .header("Cookie", &a.cookie)
                .header("Authorization", format!("SAPISIDHASH {ts}_{hash}"))
                .header("X-Goog-AuthUser", &a.authuser);
        } else if let Some(v) = self.visitor_id() {
            req = req.header("X-Goog-Visitor-Id", v);
        }
        let r = req.body(body.to_string()).send().map_err(|e| format!("network error: {e}"))?;
        let status = r.status();
        let txt = r.text().map_err(|e| format!("network error: {e}"))?;
        if !status.is_success() {
            let msg = serde_json::from_str::<Value>(&txt).ok().and_then(|v| nav(&v, &["error", "message"]).cloned());
            return Err(format!("Server returned HTTP {}: {}", status.as_u16(), s(msg.as_ref())));
        }
        serde_json::from_str(&txt).map_err(|e| format!("bad answer from YouTube Music: {e}"))
    }

    // ---------------------------------------------------------------- search
    pub fn search(&self, query: &str, filter: &str, limit: usize) -> Result<Vec<Item>, String> {
        let params = match filter {
            "songs" => "EgWKAQIIAWoMEA4QChADEAQQCRAF",
            "videos" => "EgWKAQIQAWoMEA4QChADEAQQCRAF",
            "albums" => "EgWKAQIYAWoMEA4QChADEAQQCRAF",
            "artists" => "EgWKAQIgAWoMEA4QChADEAQQCRAF",
            _ => "Eg-KAQwIABAAGAAgACgBMABqChAEEAMQCRAFEAo%3D",
        };
        let first = self.post("search", json!({"query": query, "params": params}), "")?;
        let mut out = parse_search(&first, filter);
        let mut resp_cont = continuation(&first);
        let mut guard = 0;
        while out.len() < limit && guard < 4 {
            guard += 1;
            let Some(c) = resp_cont.take() else { break };
            let r = self.post("search", json!({}), &format!("&ctoken={c}&continuation={c}&type=next"))?;
            let more = parse_search(&r, filter);
            if more.is_empty() {
                break;
            }
            out.extend(more);
            resp_cont = continuation(&r);
        }
        out.truncate(limit.max(1));
        dedupe(&mut out);
        Ok(out)
    }

    pub fn suggestions(&self, input: &str) -> Result<Vec<String>, String> {
        let r = self.post("music/get_search_suggestions", json!({"input": input}), "")?;
        let mut out = vec![];
        let mut found = vec![];
        find_all(&r, "searchSuggestionRenderer", &mut found);
        for x in found {
            let t = text_of(x.get("suggestion"));
            if !t.is_empty() {
                out.push(t);
            }
        }
        Ok(out)
    }

    // ---------------------------------------------------------------- up next / radio
    pub fn watch(&self, video_id: Option<&str>, playlist_id: Option<&str>, radio: bool, limit: usize) -> Result<Watch, String> {
        let mut body = json!({"enablePersistentPlaylistPanel": true, "isAudioOnly": true,
                              "tunerSettingValue": "AUTOMIX_SETTING_NORMAL"});
        if let Some(v) = video_id {
            body["videoId"] = json!(v);
            let pl = playlist_id.map(String::from).unwrap_or_else(|| format!("RDAMVM{v}"));
            body["playlistId"] = json!(pl);
            if radio {
                body["params"] = json!("wAEB");
            } else {
                body["watchEndpointMusicSupportedConfigs"] = json!({"watchEndpointMusicConfig": {
                    "hasPersistentPlaylistPanel": true, "musicVideoType": "MUSIC_VIDEO_TYPE_ATV"}});
            }
        } else if let Some(p) = playlist_id {
            let p = p.strip_prefix("VL").unwrap_or(p);
            body["playlistId"] = json!(p);
            if radio {
                body["params"] = json!("wAEB");
            }
        }
        let r = self.post("next", body, "")?;
        let mut w = Watch::default();
        let tabs = find(&r, "watchNextTabbedResultsRenderer").and_then(|t| t.get("tabs")).cloned().unwrap_or(json!([]));
        w.lyrics_id = nav(&tabs, &["1", "tabRenderer", "endpoint", "browseEndpoint", "browseId"]).and_then(Value::as_str).map(String::from);
        w.related_id = nav(&tabs, &["2", "tabRenderer", "endpoint", "browseEndpoint", "browseId"]).and_then(Value::as_str).map(String::from);
        let panel = find(&r, "playlistPanelRenderer").cloned();
        if let Some(p) = &panel {
            w.playlist_id = s(p.get("playlistId")).into();
            w.tracks = parse_panel(p);
            let mut cont = nav(p, &["continuations", "0", "nextRadioContinuationData", "continuation"])
                .or_else(|| nav(p, &["continuations", "0", "nextContinuationData", "continuation"]))
                .and_then(Value::as_str)
                .map(String::from);
            let mut guard = 0;
            while w.tracks.len() < limit && guard < 10 {
                guard += 1;
                let Some(c) = cont.take() else { break };
                let mut b = json!({"enablePersistentPlaylistPanel": true, "isAudioOnly": true,
                                   "tunerSettingValue": "AUTOMIX_SETTING_NORMAL"});
                if let Some(pl) = &w.playlist_id {
                    b["playlistId"] = json!(pl);
                }
                let Ok(rr) = self.post("next", b, &format!("&ctoken={c}&continuation={c}&type=next")) else { break };
                let Some(pc) = nav(&rr, &["continuationContents", "playlistPanelContinuation"]) else { break };
                let more = parse_panel(pc);
                if more.is_empty() {
                    break;
                }
                w.tracks.extend(more);
                cont = nav(pc, &["continuations", "0", "nextRadioContinuationData", "continuation"])
                    .or_else(|| nav(pc, &["continuations", "0", "nextContinuationData", "continuation"]))
                    .and_then(Value::as_str)
                    .map(String::from);
            }
        }
        dedupe(&mut w.tracks);
        w.tracks.truncate(limit.max(1));
        Ok(w)
    }

    /// Lyrics shown under "Lyrics" on YouTube Music (with times when available): (synced lines, plain text, source).
    pub fn lyrics(&self, browse_id: &str) -> Result<(Vec<(f64, String)>, String, String), String> {
        let r = self.post("browse", json!({"browseId": browse_id}), "")?;
        let mut synced = vec![];
        let mut lines = vec![];
        find_all(&r, "timedLyricsData", &mut lines);
        if let Some(arr) = lines.first().and_then(|x| x.as_array()) {
            for l in arr {
                let t = s(l.get("lyricLine"));
                let ms = nav(l, &["cueRange", "startTimeMilliseconds"]).and_then(|x| x.as_str()?.parse::<f64>().ok()).unwrap_or(0.0);
                synced.push((ms / 1000.0, if t == "♪" { String::new() } else { t }));
            }
        }
        let shelf = find(&r, "musicDescriptionShelfRenderer");
        let plain = shelf.map(|d| text_of(d.get("description"))).unwrap_or_default();
        let mut source = find(&r, "sourceMessage").and_then(Value::as_str).map(String::from)
            .or_else(|| shelf.map(|d| text_of(d.get("footer"))))
            .unwrap_or_default();
        source = source.replace("Source:", "Lyrics from").trim().to_string();
        Ok((synced, plain, source))
    }

    // ---------------------------------------------------------------- collections
    pub fn playlist(&self, id: &str, limit: usize) -> Result<Collection, String> {
        let bid = if id.starts_with("VL") { id.to_string() } else { format!("VL{id}") };
        let r = self.post("browse", json!({"browseId": bid}), "")?;
        let header = find(&r, "musicResponsiveHeaderRenderer").or_else(|| find(&r, "musicEditablePlaylistDetailHeaderRenderer"))
            .or_else(|| find(&r, "musicDetailHeaderRenderer"));
        let mut c = Collection { kind: "playlist".into(), id: id.trim_start_matches("VL").into(), ..Default::default() };
        if let Some(h) = header {
            let h = find(h, "musicResponsiveHeaderRenderer").unwrap_or(h);
            c.title = text_of(h.get("title"));
            c.artist = text_of(h.get("straplineTextOne"));
            if c.artist.is_empty() {
                c.artist = s(nav(h, &["facepile", "avatarStackViewModel", "text", "content"]));
            }
            if c.artist.is_empty() {
                let sub = runs(h.get("subtitle"));
                c.artist = sub.iter().find(|x| !x.browse.is_empty()).map(|x| x.text.clone()).unwrap_or_default();
            }
            c.thumb = pick_thumb(find(h, "thumbnails"), 300);
            let sub2 = text_of(h.get("secondSubtitle"));
            c.sub = sub2;
            c.owned = find(&r, "musicEditablePlaylistDetailHeaderRenderer").is_some();
        }
        let shelf = find(&r, "musicPlaylistShelfRenderer").cloned();
        let mut tracks = vec![];
        let mut cont = None;
        if let Some(sh) = &shelf {
            for it in sh.get("contents").and_then(Value::as_array).into_iter().flatten() {
                if let Some(x) = it.get("musicResponsiveListItemRenderer") {
                    if let Some(t) = track_from_row(&row(x), c.thumb.as_ref()) {
                        tracks.push(t);
                    }
                } else if let Some(t) = nav(it, &["continuationItemRenderer", "continuationEndpoint", "continuationCommand", "token"]) {
                    cont = t.as_str().map(String::from);
                }
            }
            if cont.is_none() {
                cont = nav(sh, &["continuations", "0", "nextContinuationData", "continuation"]).and_then(Value::as_str).map(String::from);
            }
        }
        let mut guard = 0;
        while tracks.len() < limit && guard < 60 {
            guard += 1;
            let Some(tok) = cont.take() else { break };
            let rr = self.post("browse", json!({"continuation": tok}), "")?;
            let mut items = vec![];
            find_all(&rr, "continuationItems", &mut items);
            let list: Vec<&Value> = items.iter().filter_map(|x| x.as_array()).flatten().collect();
            let list: Vec<&Value> = if list.is_empty() {
                nav(&rr, &["continuationContents", "musicPlaylistShelfContinuation", "contents"]).and_then(Value::as_array)
                    .map(|a| a.iter().collect()).unwrap_or_default()
            } else {
                list
            };
            let before = tracks.len();
            for it in list {
                if let Some(x) = it.get("musicResponsiveListItemRenderer") {
                    if let Some(t) = track_from_row(&row(x), c.thumb.as_ref()) {
                        tracks.push(t);
                    }
                } else if let Some(t) = nav(it, &["continuationItemRenderer", "continuationEndpoint", "continuationCommand", "token"]) {
                    cont = t.as_str().map(String::from);
                }
            }
            if tracks.len() == before {
                break;
            }
        }
        tracks.truncate(limit);
        if c.title.is_empty() {
            c.title = "Playlist".into();
        }
        let n = tracks.len();
        c.tracks = tracks;
        let count = if c.sub.is_empty() { format!("{n} songs") } else { c.sub.clone() };
        c.sub = [c.artist.clone(), count].into_iter().filter(|x| !x.is_empty()).collect::<Vec<_>>().join(" · ");
        Ok(c)
    }

    pub fn album(&self, id: &str) -> Result<Collection, String> {
        let r = self.post("browse", json!({"browseId": id}), "")?;
        let h = find(&r, "musicResponsiveHeaderRenderer").or_else(|| find(&r, "musicDetailHeaderRenderer"));
        let mut c = Collection { kind: "album".into(), id: id.into(), ..Default::default() };
        let mut year = String::new();
        let mut aid = String::new();
        if let Some(h) = h {
            c.title = text_of(h.get("title"));
            let strap = runs(h.get("straplineTextOne"));
            c.artist = strap.iter().map(|x| x.text.as_str()).collect::<String>();
            aid = strap.iter().find(|x| !x.browse.is_empty()).map(|x| x.browse.clone()).unwrap_or_default();
            for x in runs(h.get("subtitle")) {
                if YEAR_RE.is_match(x.text.trim()) {
                    year = x.text.trim().to_string();
                }
            }
            c.thumb = pick_thumb(find(h, "thumbnails"), 300);
        }
        let shelf = find(&r, "musicShelfRenderer").cloned().unwrap_or(json!({}));
        for it in shelf.get("contents").and_then(Value::as_array).into_iter().flatten() {
            if let Some(x) = it.get("musicResponsiveListItemRenderer") {
                if let Some(mut t) = track_from_row(&row(x), c.thumb.as_ref()) {
                    if t.artist.is_empty() {
                        t.artist = c.artist.clone();
                        t.aid = aid.clone();
                    }
                    if t.album.is_empty() {
                        t.album = c.title.clone();
                    }
                    t.thumb = c.thumb.clone().or(t.thumb);
                    c.tracks.push(t);
                }
            }
        }
        c.sub = [c.artist.clone(), year.clone(), format!("{} songs", c.tracks.len())].into_iter().filter(|x| !x.is_empty())
            .collect::<Vec<_>>().join(" · ");
        if c.title.is_empty() {
            c.title = "Album".into();
        }
        Ok(c)
    }

    pub fn artist(&self, id: &str) -> Result<Artist, String> {
        let r = self.post("browse", json!({"browseId": id}), "")?;
        let mut a = Artist { id: id.into(), ..Default::default() };
        let h = find(&r, "musicImmersiveHeaderRenderer").or_else(|| find(&r, "musicVisualHeaderRenderer"))
            .or_else(|| find(&r, "musicResponsiveHeaderRenderer"));
        if let Some(h) = h {
            a.name = text_of(h.get("title"));
            a.description = text_of(h.get("description"));
            a.thumb = pick_thumb(find(h, "thumbnails"), 540);
            a.subscribers = find(h, "subscriberCountText").map(|x| text_of(Some(x))).unwrap_or_default();
            a.listeners = text_of(h.get("monthlyListenerCount"));
            a.radio_id = find(h, "startRadioButton").and_then(|b| find(b, "playlistId")).and_then(Value::as_str).map(String::from);
            a.shuffle_id = find(h, "playButton").and_then(|b| find(b, "playlistId")).and_then(Value::as_str).map(String::from);
        }
        let sections = find(&r, "sectionListRenderer").and_then(|x| x.get("contents")).and_then(Value::as_array).cloned().unwrap_or_default();
        for sec in &sections {
            if let Some(sh) = sec.get("musicShelfRenderer") {
                if a.songs.is_empty() {
                    for it in sh.get("contents").and_then(Value::as_array).into_iter().flatten() {
                        if let Some(x) = it.get("musicResponsiveListItemRenderer") {
                            if let Some(mut t) = track_from_row(&row(x), None) {
                                if t.artist.is_empty() {
                                    t.artist = a.name.clone();
                                }
                                a.songs.push(t);
                            }
                        }
                    }
                    a.songs_playlist = find(sh, "bottomEndpoint").and_then(|b| nav(b, &["browseEndpoint", "browseId"]))
                        .or_else(|| nav(sh, &["title", "runs", "0", "navigationEndpoint", "browseEndpoint", "browseId"]))
                        .and_then(Value::as_str).map(|x| x.trim_start_matches("VL").to_string());
                }
            } else if let Some(car) = sec.get("musicCarouselShelfRenderer") {
                let hdr = find(car, "musicCarouselShelfBasicHeaderRenderer");
                let title = hdr.map(|h| text_of(h.get("title"))).unwrap_or_default();
                let mut items = carousel_items(car);
                // albums / singles: the page shows a few, the "more" page has them all
                let more = hdr.and_then(|h| nav(h, &["moreContentButton", "buttonRenderer", "navigationEndpoint", "browseEndpoint"]));
                let low = title.to_lowercase();
                if let Some(m) = more.filter(|_| low.contains("album") || low.contains("single")) {
                    let (bid, prm) = (s(m.get("browseId")), s(m.get("params")));
                    if !bid.is_empty() {
                        if let Ok(rr) = self.post("browse", json!({"browseId": bid, "params": prm}), "") {
                            let mut two = vec![];
                            find_all(&rr, "musicTwoRowItemRenderer", &mut two);
                            let mut all: Vec<Item> = two.into_iter().filter_map(two_row).collect();
                            dedupe(&mut all);
                            if all.len() > items.len() {
                                items = all;
                            }
                        }
                    }
                }
                if !items.is_empty() {
                    a.shelves.push(Shelf { title, sub: String::new(), items });
                }
            } else if let Some(d) = sec.get("musicDescriptionShelfRenderer") {
                if a.description.is_empty() {
                    a.description = text_of(d.get("description"));
                }
            }
        }
        Ok(a)
    }

    // ---------------------------------------------------------------- home & moods
    pub fn home(&self, limit: usize) -> Result<Vec<Shelf>, String> {
        let r = self.post("browse", json!({"browseId": "FEmusic_home"}), "")?;
        let mut shelves = parse_home(&r);
        let mut cont = section_cont(&r);
        let mut guard = 0;
        while shelves.len() < limit && guard < 5 {
            guard += 1;
            let Some(c) = cont.take() else { break };
            let Ok(rr) = self.post("browse", json!({}), &format!("&ctoken={c}&continuation={c}&type=next")) else { break };
            let more = parse_home(&rr);
            if more.is_empty() {
                break;
            }
            shelves.extend(more);
            cont = section_cont(&rr);
        }
        shelves.truncate(limit);
        Ok(shelves)
    }

    pub fn moods(&self) -> Result<Vec<(String, String)>, String> {
        let r = self.post("browse", json!({"browseId": "FEmusic_moods_and_genres"}), "")?;
        let mut out = vec![];
        let mut btns = vec![];
        find_all(&r, "musicNavigationButtonRenderer", &mut btns);
        for b in btns {
            let t = text_of(b.get("buttonText"));
            let p = s(nav(b, &["clickCommand", "browseEndpoint", "params"]));
            if !t.is_empty() && !p.is_empty() {
                out.push((t, p));
            }
        }
        Ok(out)
    }

    pub fn mood_playlists(&self, params: &str) -> Result<Vec<Item>, String> {
        let r = self.post("browse", json!({"browseId": "FEmusic_moods_and_genres_category", "params": params}), "")?;
        let mut out = vec![];
        let mut two = vec![];
        find_all(&r, "musicTwoRowItemRenderer", &mut two);
        for x in two {
            if let Some(it) = two_row(x) {
                out.push(it);
            }
        }
        dedupe(&mut out);
        Ok(out)
    }

    pub fn song_details(&self, vid: &str) -> Result<Item, String> {
        let r = self.post("player", json!({"video_id": vid, "videoId": vid}), "")?;
        let d = r.get("videoDetails").cloned().unwrap_or(json!({}));
        Ok(Item {
            kind: "song".into(),
            id: vid.into(),
            title: s(d.get("title")),
            artist: s(d.get("author")).trim_end_matches(" - Topic").to_string(),
            dur: d.get("lengthSeconds").and_then(|x| x.as_str()?.parse::<f64>().ok()).map(core::fmt_time).unwrap_or_default(),
            thumb: pick_thumb(nav(&d, &["thumbnail", "thumbnails"]), 120),
            aid: s(d.get("channelId")),
            ..Default::default()
        })
    }

    // ---------------------------------------------------------------- account
    pub fn account_name(&self) -> Result<String, String> {
        let r = self.post("account/account_menu", json!({}), "")?;
        Ok(find(&r, "accountName").map(|x| text_of(Some(x))).unwrap_or_default())
    }

    pub fn library_playlists(&self) -> Result<Vec<Item>, String> {
        let r = self.post("browse", json!({"browseId": "FEmusic_liked_playlists"}), "")?;
        let mut out = vec![];
        let mut two = vec![];
        find_all(&r, "musicTwoRowItemRenderer", &mut two);
        for x in two {
            if let Some(it) = two_row(x) {
                if it.kind == "playlist" {
                    out.push(it);
                }
            }
        }
        let mut c = section_cont(&r).or_else(|| find(&r, "nextContinuationData").and_then(|x| s(x.get("continuation")).into()));
        let mut guard = 0;
        while let Some(tok) = c.take() {
            guard += 1;
            if guard > 6 || tok.is_empty() {
                break;
            }
            let rr = self.post("browse", json!({}), &format!("&ctoken={tok}&continuation={tok}&type=next"))?;
            let mut two = vec![];
            find_all(&rr, "musicTwoRowItemRenderer", &mut two);
            if two.is_empty() {
                break;
            }
            for x in two {
                if let Some(it) = two_row(x) {
                    out.push(it);
                }
            }
            c = find(&rr, "nextContinuationData").map(|x| s(x.get("continuation")));
        }
        dedupe(&mut out);
        Ok(out)
    }

    pub fn liked_songs(&self, limit: usize) -> Result<Collection, String> {
        let mut c = self.playlist("LM", limit)?;
        c.title = "Liked songs".into();
        Ok(c)
    }

    pub fn rate_song(&self, vid: &str, like: bool) -> Result<(), String> {
        let ep = if like { "like/like" } else { "like/removelike" };
        self.post(ep, json!({"target": {"videoId": vid}}), "").map(|_| ())
    }

    pub fn create_playlist(&self, title: &str, desc: &str, vids: &[String]) -> Result<String, String> {
        let r = self.post("playlist/create", json!({"title": title, "description": desc, "privacyStatus": "PRIVATE",
                                                    "videoIds": vids}), "")?;
        r.get("playlistId").and_then(Value::as_str).map(String::from).ok_or_else(|| short_json(&r))
    }

    pub fn add_playlist_items(&self, pid: &str, vids: &[String], skip_dupes: bool) -> Result<(), String> {
        let actions: Vec<Value> = vids.iter().map(|v| {
            let mut a = json!({"action": "ACTION_ADD_VIDEO", "addedVideoId": v});
            if skip_dupes {
                a["dedupeOption"] = json!("DEDUPE_OPTION_SKIP");
            }
            a
        }).collect();
        let r = self.post("browse/edit_playlist", json!({"playlistId": pid.trim_start_matches("VL"), "actions": actions}), "")?;
        if s(r.get("status")).contains("SUCCEEDED") || r.get("playlistEditResults").is_some() {
            Ok(())
        } else {
            Err(short_json(&r))
        }
    }

    pub fn remove_playlist_items(&self, pid: &str, items: &[(String, String)]) -> Result<(), String> {
        let actions: Vec<Value> = items.iter().map(|(v, sv)| json!({"setVideoId": sv, "removedVideoId": v,
                                                                     "action": "ACTION_REMOVE_VIDEO"})).collect();
        self.post("browse/edit_playlist", json!({"playlistId": pid.trim_start_matches("VL"), "actions": actions}), "").map(|_| ())
    }

    pub fn delete_playlist(&self, pid: &str) -> Result<(), String> {
        self.post("playlist/delete", json!({"playlistId": pid.trim_start_matches("VL")}), "").map(|_| ())
    }
}

fn short_json(v: &Value) -> String {
    core::short(&v.to_string(), 200)
}

pub fn cookie_value(cookie: &str, name: &str) -> Option<String> {
    cookie.split(';').map(str::trim).find_map(|kv| {
        let (k, v) = kv.split_once('=')?;
        (k.trim() == name).then(|| v.trim().to_string())
    })
}

fn dedupe(items: &mut Vec<Item>) {
    let mut seen = std::collections::HashSet::new();
    items.retain(|x| seen.insert((x.kind.clone(), x.id.clone())));
}

fn continuation(r: &Value) -> Option<String> {
    let mut shelves = vec![];
    find_all(r, "musicShelfRenderer", &mut shelves);
    find_all(r, "musicShelfContinuation", &mut shelves);
    for sh in shelves {
        if let Some(c) = nav(sh, &["continuations", "0", "nextContinuationData", "continuation"]).and_then(Value::as_str) {
            return Some(c.into());
        }
    }
    None
}

fn section_cont(r: &Value) -> Option<String> {
    let sl = find(r, "sectionListRenderer").or_else(|| find(r, "sectionListContinuation"))?;
    nav(sl, &["continuations", "0", "nextContinuationData", "continuation"]).and_then(Value::as_str).map(String::from)
}

fn parse_search(r: &Value, filter: &str) -> Vec<Item> {
    let mut out = vec![];
    for x in list_items(r) {
        let rw = row(x);
        let it = match filter {
            "songs" | "videos" => track_from_row(&rw, None),
            "albums" => {
                if rw.browse_id.is_empty() {
                    None
                } else {
                    let (artist, aid) = artists_of(&rw.meta);
                    let year = rw.meta.iter().find(|r| YEAR_RE.is_match(r.text.trim())).map(|r| r.text.trim().to_string());
                    let typ = rw.meta.first().map(|r| r.text.clone()).filter(|t| TYPES.contains(&t.as_str()));
                    Some(Item { kind: "album".into(), id: rw.browse_id.clone(), title: rw.title.clone(), artist,
                                dur: year.or(typ).unwrap_or_else(|| "Album".into()), thumb: rw.thumbs_big.clone(), aid,
                                ..Default::default() })
                }
            }
            "artists" => {
                if rw.browse_id.is_empty() {
                    None
                } else {
                    let subs = rw.meta.iter().find(|r| r.text.contains("subscribers") || r.text.contains("monthly"))
                        .map(|r| r.text.clone()).unwrap_or_default();
                    Some(Item { kind: "artist".into(), id: rw.browse_id.clone(), title: rw.title.clone(), artist: subs,
                                thumb: rw.thumbs_big.clone(), ..Default::default() })
                }
            }
            _ => {
                let pid = rw.browse_id.trim_start_matches("VL").to_string();
                if pid.is_empty() || rw.page != "PLAYLIST" && !rw.browse_id.starts_with("VL") {
                    None
                } else {
                    let (author, _) = artists_of(&rw.meta);
                    let count = rw.meta.iter().find_map(|r| COUNT_RE.captures(r.text.trim()).map(|c| c[1].to_string()));
                    Some(Item { kind: "playlist".into(), id: pid, title: if rw.title.is_empty() { "Playlist".into() } else { rw.title.clone() },
                                artist: author, dur: count.map(|c| format!("{c} songs")).unwrap_or_default(),
                                thumb: rw.thumbs_big.clone(), ..Default::default() })
                }
            }
        };
        if let Some(it) = it {
            out.push(it);
        }
    }
    out
}

fn parse_panel(p: &Value) -> Vec<Item> {
    let mut out = vec![];
    for it in p.get("contents").and_then(Value::as_array).into_iter().flatten() {
        let v = it.get("playlistPanelVideoRenderer")
            .or_else(|| nav(it, &["playlistPanelVideoWrapperRenderer", "primaryRenderer", "playlistPanelVideoRenderer"]));
        let Some(v) = v else { continue };
        let vid = s(v.get("videoId"));
        if vid.is_empty() {
            continue;
        }
        let by = runs(v.get("longBylineText"));
        let (artist, aid) = artists_of(&by);
        let album = by.iter().find(|r| r.page == "ALBUM").map(|r| r.text.clone()).unwrap_or_default();
        out.push(Item {
            kind: "song".into(),
            id: vid,
            title: text_of(v.get("title")),
            artist,
            album,
            dur: text_of(v.get("lengthText")),
            thumb: pick_thumb(nav(v, &["thumbnail", "thumbnails"]), 120),
            aid,
            svid: s(v.get("playlistSetVideoId")),
        });
    }
    out
}

fn two_row(x: &Value) -> Option<Item> {
    let title = text_of(x.get("title"));
    let sub = runs(x.get("subtitle"));
    let thumb = pick_thumb(thumbs_of(x), 226);
    let ne = x.get("navigationEndpoint");
    let vid = s(ne.and_then(|n| nav(n, &["watchEndpoint", "videoId"])));
    if !vid.is_empty() {
        let (artist, aid) = artists_of(&sub);
        return Some(Item { kind: "song".into(), id: vid, title, artist, thumb, aid, ..Default::default() });
    }
    let bid = s(ne.and_then(|n| nav(n, &["browseEndpoint", "browseId"])));
    let page = page_type(ne);
    let subtitle: String = sub.iter().map(|r| r.text.as_str()).collect();
    if bid.starts_with("MPREb") || page == "ALBUM" {
        let (artist, aid) = artists_of(&sub);
        let year = sub.iter().find(|r| YEAR_RE.is_match(r.text.trim())).map(|r| r.text.trim().to_string()).unwrap_or_default();
        return Some(Item { kind: "album".into(), id: bid, title,
                           artist: if artist.is_empty() { if year.is_empty() { "Album".into() } else { year.clone() } } else { artist },
                           dur: year, thumb, aid, ..Default::default() });
    }
    if bid.starts_with("UC") || page == "ARTIST" || page == "USER_CHANNEL" {
        return Some(Item { kind: "artist".into(), id: bid, title, artist: if subtitle.is_empty() { "Artist".into() } else { subtitle },
                           thumb, ..Default::default() });
    }
    if bid.starts_with("VL") || page == "PLAYLIST" {
        return Some(Item { kind: "playlist".into(), id: bid.trim_start_matches("VL").into(), title, artist: core::short(&subtitle, 60),
                           thumb, ..Default::default() });
    }
    let pid = s(ne.and_then(|n| nav(n, &["watchPlaylistEndpoint", "playlistId"])));
    if !pid.is_empty() {
        return Some(Item { kind: "playlist".into(), id: pid, title, artist: core::short(&subtitle, 60), thumb, ..Default::default() });
    }
    None
}

fn carousel_items(car: &Value) -> Vec<Item> {
    let mut out = vec![];
    for it in car.get("contents").and_then(Value::as_array).into_iter().flatten() {
        if let Some(x) = it.get("musicTwoRowItemRenderer") {
            if let Some(i) = two_row(x) {
                out.push(i);
            }
        } else if let Some(x) = it.get("musicResponsiveListItemRenderer") {
            if let Some(i) = track_from_row(&row(x), None) {
                out.push(i);
            }
        } else if let Some(x) = it.get("musicMultiRowListItemRenderer") {
            // podcast episodes and the like: skip
            let _ = x;
        }
    }
    dedupe(&mut out);
    out
}

fn parse_home(r: &Value) -> Vec<Shelf> {
    let mut out = vec![];
    let mut cars = vec![];
    find_all(r, "musicCarouselShelfRenderer", &mut cars);
    for car in cars {
        let h = find(car, "musicCarouselShelfBasicHeaderRenderer");
        let title = h.map(|h| text_of(h.get("title"))).unwrap_or_default();
        let sub = h.map(|h| text_of(h.get("strapline"))).unwrap_or_default();
        let items = carousel_items(car);
        if !items.is_empty() {
            out.push(Shelf { title, sub, items });
        }
    }
    out
}

/// YouTube / YouTube Music link -> (kind, id).
pub fn parse_link(text: &str) -> Option<(String, String)> {
    let t = text.trim();
    if t.is_empty() || t.contains(' ') {
        return None;
    }
    let t = if t.contains("://") { t.to_string() } else { format!("https://{t}") };
    let rest = t.split_once("://")?.1;
    let (host, path_q) = rest.split_once('/').map(|(h, p)| (h, format!("/{p}"))).unwrap_or((rest, "/".into()));
    let host = host.to_lowercase();
    let host = host.split(':').next().unwrap_or("");
    let (path, query) = path_q.split_once('?').map(|(p, q)| (p.to_string(), q.to_string())).unwrap_or((path_q.clone(), String::new()));
    let q = |k: &str| query.split('&').find_map(|kv| kv.split_once('=').filter(|(a, _)| *a == k).map(|(_, b)| b.to_string()));
    if host.ends_with("youtu.be") {
        let vid = path.trim_matches('/').split('/').next().unwrap_or("").to_string();
        return (!vid.is_empty()).then(|| ("song".into(), vid));
    }
    if !host.ends_with("youtube.com") {
        return None;
    }
    let parts: Vec<&str> = path.split('/').collect();
    if path.starts_with("/browse/") && parts.len() > 2 {
        let bid = parts[2];
        if bid.starts_with("MPREb") {
            return Some(("album".into(), bid.into()));
        }
        if let Some(p) = bid.strip_prefix("VL") {
            return Some(("playlist".into(), p.into()));
        }
        return None;
    }
    if path.starts_with("/channel/") && parts.len() > 2 {
        return Some(("artist".into(), parts[2].into()));
    }
    if path.starts_with("/shorts/") && parts.len() > 2 {
        return Some(("song".into(), parts[2].into()));
    }
    let lst = q("list");
    let vid = q("v");
    if let Some(l) = &lst {
        if path.starts_with("/playlist") || !l.starts_with("RD") || vid.is_none() {
            return Some(("playlist".into(), l.clone()));
        }
    }
    vid.map(|v| ("song".into(), v))
}

pub fn log_err<T>(what: &str, r: Result<T, String>) -> Option<T> {
    match r {
        Ok(x) => Some(x),
        Err(e) => {
            log(format!("{what} failed: {e}"));
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fx(name: &str) -> Option<(Value, Yt)> {
        let dir = std::env::var("AUDEX_FIXTURES").ok()?;
        let v: Value = serde_json::from_str(&std::fs::read_to_string(format!("{dir}/{name}.json")).ok()?).ok()?;
        let answers: Vec<Value> = v["raw"].as_array()?.iter().filter_map(|x| x.get("resp").cloned()).collect();
        Some((v["parsed"].clone(), Yt::replay(answers)))
    }

    fn names(a: &Value) -> String {
        a.as_array().map(|a| a.iter().filter_map(|x| x["name"].as_str()).collect::<Vec<_>>().join(", ")).unwrap_or_default()
    }

    fn cmp_tracks(what: &str, got: &[Item], want: &[Value]) {
        let want: Vec<&Value> = want.iter().filter(|x| x["videoId"].is_string()).collect();
        assert!(!got.is_empty(), "{what}: nothing parsed");
        let n = got.len().min(want.len());
        let mut bad = 0;
        for i in 0..n {
            let (g, w) = (&got[i], want[i]);
            let ok = g.id == w["videoId"].as_str().unwrap()
                && g.title == w["title"].as_str().unwrap_or("")
                && g.artist == names(&w["artists"])
                && (w["album"]["name"].as_str().map_or(true, |a| a == g.album))
                && (w["duration"].as_str().map_or(true, |d| d == g.dur) || w["length"].as_str().map_or(false, |d| d == g.dur));
            if !ok {
                bad += 1;
                eprintln!("{what}[{i}] got {:?} / {:?} / {:?} / {:?} / {:?}\n        want {} / {} / {} / {} / {}",
                          g.id, g.title, g.artist, g.album, g.dur, w["videoId"], w["title"], names(&w["artists"]), w["album"]["name"],
                          if w["duration"].is_null() { &w["length"] } else { &w["duration"] });
            }
        }
        eprintln!("{what}: {} parsed, {} expected, {bad} differ", got.len(), want.len());
        assert!(bad * 10 <= n, "{what}: too many differences");
    }

    #[test]
    fn search_songs_videos() {
        for (f, flt) in [("search_songs", "songs"), ("search_videos", "videos")] {
            let Some((want, yt)) = fx(f) else { return };
            let got = yt.search("x", flt, 20).unwrap();
            cmp_tracks(f, &got, want.as_array().unwrap());
        }
    }

    #[test]
    fn search_albums_playlists_artists() {
        let Some((want, yt)) = fx("search_albums") else { return };
        let got = yt.search("x", "albums", 20).unwrap();
        let w = want.as_array().unwrap();
        eprintln!("albums {} vs {}", got.len(), w.len());
        for (g, w) in got.iter().zip(w) {
            assert_eq!(g.id, w["browseId"].as_str().unwrap());
            assert_eq!(g.title, w["title"].as_str().unwrap());
            assert_eq!(g.artist, names(&w["artists"]), "album artist");
            assert_eq!(g.dur, w["year"].as_str().or(w["type"].as_str()).unwrap_or("Album"));
        }
        let Some((want, yt)) = fx("search_playlists") else { return };
        let got = yt.search("x", "playlists", 20).unwrap();
        let w = want.as_array().unwrap();
        eprintln!("playlists {} vs {}", got.len(), w.len());
        for (g, w) in got.iter().zip(w) {
            assert_eq!(g.id, w["browseId"].as_str().unwrap().trim_start_matches("VL"));
            assert_eq!(g.title, w["title"].as_str().unwrap());
            assert_eq!(g.artist, w["author"].as_str().map(String::from).unwrap_or_else(|| names(&w["author"])), "author of {}", g.title);
        }
        let Some((want, yt)) = fx("search_artists") else { return };
        let got = yt.search("x", "artists", 20).unwrap();
        let w = want.as_array().unwrap();
        for (g, w) in got.iter().zip(w) {
            assert_eq!(g.id, w["browseId"].as_str().unwrap());
            assert_eq!(g.title, w["artist"].as_str().unwrap());
        }
    }

    #[test]
    fn watch_and_radio() {
        for f in ["watch", "watch_radio"] {
            let Some((want, yt)) = fx(f) else { return };
            let w = yt.watch(Some("x"), None, f == "watch_radio", 100).unwrap();
            cmp_tracks(f, &w.tracks, want["tracks"].as_array().unwrap());
            assert_eq!(w.lyrics_id.as_deref(), want["lyrics"].as_str(), "lyrics id");
        }
    }

    #[test]
    fn playlists_albums() {
        for f in ["playlist", "playlist_big"] {
            let Some((want, yt)) = fx(f) else { return };
            let c = yt.playlist("PLx", 1000).unwrap();
            assert_eq!(c.title, want["title"].as_str().unwrap());
            cmp_tracks(f, &c.tracks, want["tracks"].as_array().unwrap());
            assert_eq!(c.artist, want["author"]["name"].as_str().unwrap_or(""), "{f} author");
        }
        let Some((want, yt)) = fx("album") else { return };
        let c = yt.album("MPREb").unwrap();
        assert_eq!(c.title, want["title"].as_str().unwrap());
        assert_eq!(c.artist, names(&want["artists"]));
        let tr = want["tracks"].as_array().unwrap();
        assert_eq!(c.tracks.len(), tr.len());
        for (g, w) in c.tracks.iter().zip(tr) {
            assert_eq!(g.id, w["videoId"].as_str().unwrap_or(""));
            assert_eq!(g.title, w["title"].as_str().unwrap());
            assert_eq!(g.dur, w["duration"].as_str().unwrap_or(""));
        }
        eprintln!("album sub {:?}", c.sub);
    }

    #[test]
    fn artist_home_moods() {
        for f in ["artist", "artist2"] {
            let Some((want, yt)) = fx(f) else { return };
            let a = yt.artist("UC").unwrap();
            assert_eq!(a.name, want["name"].as_str().unwrap());
            let top = want["songs"]["results"].as_array().unwrap();
            cmp_tracks(f, &a.songs, top);
            eprintln!("{f}: subs {:?} listeners {:?} radio {:?} shelves {:?} songs pl {:?}", a.subscribers, a.listeners,
                      a.radio_id, a.shelves.iter().map(|s| (s.title.clone(), s.items.len())).collect::<Vec<_>>(), a.songs_playlist);
            assert!(!a.description.is_empty() || want["description"].is_null());
        }
        let Some((want, yt)) = fx("home") else { return };
        let h = yt.home(20).unwrap();
        let w = want.as_array().unwrap();
        eprintln!("home: {:?}", h.iter().map(|s| (s.title.clone(), s.items.len())).collect::<Vec<_>>());
        eprintln!("want: {:?}", w.iter().map(|s| (s["title"].as_str().unwrap_or(""), s["contents"].as_array().map(|a| a.len()))).collect::<Vec<_>>());
        assert!(h.len() >= w.len().min(6));
        let Some((want, yt)) = fx("moods") else { return };
        let m = yt.moods().unwrap();
        let wn: usize = want.as_object().unwrap().values().map(|v| v.as_array().unwrap().len()).sum();
        assert_eq!(m.len(), wn);
        let Some((want, yt)) = fx("mood_playlists") else { return };
        let m = yt.mood_playlists("x").unwrap();
        let uniq: std::collections::HashSet<&str> = want.as_array().unwrap().iter().filter_map(|x| x["playlistId"].as_str()).collect();
        eprintln!("mood playlists {} vs {} unique", m.len(), uniq.len());
        assert_eq!(m.len(), uniq.len());
    }

    #[test]
    fn lyrics_and_links() {
        if let Some((want, yt)) = fx("lyrics_ts") {
            let (synced, _, src) = yt.lyrics("MPLY").unwrap();
            assert_eq!(synced.len(), want["lyrics"].as_array().unwrap().len());
            assert_eq!(synced[3], (38.67, "What keeps the planet spinning (uh)".to_string()));
            assert_eq!(src, "Lyrics from LyricFind");
        }
        if let Some((want, yt)) = fx("lyrics") {
            let (_, plain, src) = yt.lyrics("MPLY").unwrap();
            assert_eq!(src, "Lyrics from LyricFind");
            assert_eq!(plain.trim(), want["lyrics"].as_str().unwrap_or("").trim());
        }
        assert_eq!(parse_link("https://music.youtube.com/watch?v=abc&list=RDAMVMabc"), Some(("song".into(), "abc".into())));
        assert_eq!(parse_link("youtu.be/xyz"), Some(("song".into(), "xyz".into())));
        assert_eq!(parse_link("https://music.youtube.com/playlist?list=PL1"), Some(("playlist".into(), "PL1".into())));
        assert_eq!(parse_link("https://music.youtube.com/browse/MPREb_x"), Some(("album".into(), "MPREb_x".into())));
    }
}

#[cfg(test)]
mod live {
    use super::*;
    #[test]
    fn live_anon() {
        if std::env::var("AUDEX_NET").is_err() {
            return;
        }
        let yt = Yt::anon();
        let h = yt.home(10);
        eprintln!("home: {:?}", h.as_ref().map(|h| h.iter().map(|s| (s.title.clone(), s.items.len())).collect::<Vec<_>>()));
        let s = yt.search("daft punk", "songs", 10);
        eprintln!("songs: {:?}", s.as_ref().map(|v| v.len()));
        let s = yt.search("daft punk", "videos", 10);
        eprintln!("videos: {:?}", s.as_ref().map(|v| v.iter().take(3).map(|x| x.title.clone()).collect::<Vec<_>>()));
    }
}
