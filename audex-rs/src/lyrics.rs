//! Time-synced lyrics: YouTube Music first, then LRCLIB (same rules as the Python build).

use crate::core;
use crate::ytm::{Item, Yt};
use once_cell::sync::Lazy;
use regex::Regex;
use serde_json::Value;

#[derive(Clone, Debug, Default)]
pub struct Lyrics {
    pub synced: bool,
    /// (time, line); time is None for unsynced lyrics
    pub lines: Vec<(Option<f64>, String)>,
    pub source: String,
}

static TAG: Lazy<Regex> = Lazy::new(|| Regex::new(r"\[(\d+):(\d+(?:[.:]\d+)?)\]").unwrap());
static ANY_TAG: Lazy<Regex> = Lazy::new(|| Regex::new(r"\[[^\]]*\]").unwrap());
static NOISE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\s*[\(\[][^)\]]*(official|video|audio|lyric|visuali[sz]er|\bmv\b|\bhd\b|4k|remaster)[^)\]]*[\)\]]").unwrap()
});
static SPLIT_ARTIST: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?i),| & | x | feat\.? | ft\.? ").unwrap());
static WS: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+").unwrap());

pub fn parse_lrc(text: &str) -> Vec<(f64, String)> {
    let mut out = vec![];
    for ln in text.lines() {
        let words = ANY_TAG.replace_all(ln, "").trim().to_string();
        for c in TAG.captures_iter(ln) {
            let m: f64 = c[1].parse().unwrap_or(0.0);
            let s: f64 = c[2].replace(':', ".").parse().unwrap_or(0.0);
            out.push((m * 60.0 + s, words.clone()));
        }
    }
    out.sort_by(|a, b| a.0.total_cmp(&b.0));
    out
}

pub fn clean_title(title: &str) -> String {
    let t = NOISE.replace_all(title, "");
    let t = WS.replace_all(&t, " ").trim().to_string();
    if t.is_empty() { title.to_string() } else { t }
}

fn plain(lines: impl IntoIterator<Item = String>, source: &str) -> Lyrics {
    Lyrics { synced: false, lines: lines.into_iter().map(|x| (None, x)).collect(), source: source.into() }
}

/// Free lyrics database with time-synced lyrics (lrclib.net).
pub fn lrclib(t: &Item) -> Result<Option<Lyrics>, String> {
    let ua = format!("Audex ({})", core::GITHUB_URL);
    let mut title = clean_title(&t.title);
    let mut artist = SPLIT_ARTIST.split(&t.artist).next().unwrap_or("").trim().to_string();
    if artist.is_empty() {
        if let Some((a, b)) = title.clone().split_once(" - ") {
            artist = a.trim().into();
            title = b.trim().into();
        }
    }
    let dur = core::secs(&t.dur);
    let get = |url: &str, q: &[(&str, String)]| -> Result<Option<Value>, String> {
        let r = core::http().get(url).header("User-Agent", &ua).query(q).timeout(std::time::Duration::from_secs(10))
            .send().map_err(|e| e.to_string())?;
        if r.status().as_u16() != 200 {
            return Ok(None);
        }
        r.json::<Value>().map(Some).map_err(|e| e.to_string())
    };
    let mut data: Option<Value> = None;
    if dur > 0.0 && !artist.is_empty() {
        data = get("https://lrclib.net/api/get", &[("track_name", title.clone()), ("artist_name", artist.clone()),
                                                   ("duration", (dur as i64).to_string())])?;
    }
    if data.is_none() {
        let q: Vec<(&str, String)> = if artist.is_empty() { vec![("q", title.clone())] }
            else { vec![("track_name", title.clone()), ("artist_name", artist.clone())] };
        if let Some(Value::Array(hits)) = get("https://lrclib.net/api/search", &q)? {
            let mut hits: Vec<Value> = hits.into_iter().filter(|h| !h["instrumental"].as_bool().unwrap_or(false)).collect();
            if dur > 0.0 {
                hits.sort_by(|a, b| {
                    let d = |h: &Value| (h["duration"].as_f64().unwrap_or(0.0) - dur).abs();
                    d(a).total_cmp(&d(b))
                });
            }
            hits.sort_by_key(|h| h["syncedLyrics"].as_str().map_or(true, str::is_empty)); // stable: keeps duration order
            data = hits.into_iter().next();
        }
    }
    Ok(data.and_then(|d| from_lrclib(&d, dur)))
}

pub fn from_lrclib(d: &Value, dur: f64) -> Option<Lyrics> {
    const SRC: &str = "Lyrics from LRCLIB";
    let synced = d["syncedLyrics"].as_str().unwrap_or("");
    let plain_txt = d["plainLyrics"].as_str().unwrap_or("");
    let ld = d["duration"].as_f64().unwrap_or(0.0);
    let same_version = dur <= 0.0 || ld <= 0.0 || (ld - dur).abs() <= 3.0;
    if !synced.is_empty() && same_version {
        let lines = parse_lrc(synced);
        if !lines.is_empty() {
            return Some(Lyrics { synced: true, lines: lines.into_iter().map(|(t, x)| (Some(t), x)).collect(), source: SRC.into() });
        }
    }
    if !synced.is_empty() && plain_txt.is_empty() {
        let lines = parse_lrc(synced);
        if !lines.is_empty() {
            // timed for another version (remix / sped up / longer intro): show it, but don't follow it
            return Some(plain(lines.into_iter().map(|x| x.1), SRC));
        }
    }
    if !plain_txt.is_empty() {
        return Some(plain(plain_txt.lines().map(String::from), SRC));
    }
    None
}

/// Time-synced lyrics when possible: YouTube Music first, then LRCLIB.
pub fn fetch(yt: &Yt, t: &Item) -> Option<Lyrics> {
    let mut res: Option<Lyrics> = None;
    match yt.watch(Some(&t.id), None, false, 1) {
        Ok(w) => {
            if let Some(bid) = w.lyrics_id {
                match yt.lyrics(&bid) {
                    Ok((synced, text, src)) => {
                        if !synced.is_empty() {
                            let dur = core::secs(&t.dur);
                            let ok = dur <= 0.0 || synced.last().is_none_or(|l| l.0 <= dur + 2.0);
                            res = Some(if ok {
                                Lyrics { synced: true, lines: synced.into_iter().map(|(a, b)| (Some(a), b)).collect(), source: src }
                            } else {
                                plain(synced.into_iter().map(|x| x.1), &src)
                            });
                        } else if !text.is_empty() {
                            res = Some(plain(text.lines().map(String::from), &src));
                        }
                    }
                    Err(e) => core::log(format!("youtube lyrics failed: {e}")),
                }
            }
        }
        Err(e) => core::log(format!("youtube lyrics failed: {e}")),
    }
    if res.as_ref().is_none_or(|r| !r.synced) {
        match lrclib(t) {
            Ok(Some(lr)) if lr.synced || res.is_none() => res = Some(lr),
            Ok(_) => {}
            Err(e) => core::log(format!("lrclib failed: {e}")),
        }
    }
    res
}

/// Index of the line playing at `pos` (synced lyrics only).
pub fn current_line(l: &Lyrics, pos: f64) -> Option<usize> {
    if !l.synced {
        return None;
    }
    let mut cur = None;
    for (i, (t, _)) in l.lines.iter().enumerate() {
        match t {
            Some(t) if *t <= pos + 0.15 => cur = Some(i),
            Some(_) => break,
            None => {}
        }
    }
    cur
}

/// 0..1: how far through line i's words the singer is (lines only carry start times, so estimate).
pub fn line_progress(lines: &[(Option<f64>, String)], i: usize, pos: f64) -> f32 {
    let Some(Some(st)) = lines.get(i).map(|l| l.0) else { return 0.0 };
    let nxt = lines[i + 1..].iter().find_map(|l| l.0);
    let n = lines[i].1.trim().chars().count().max(1) as f64;
    let gap = nxt.map_or(n * 0.12 + 1.0, |t| t - st);
    let sing = if gap <= n * 0.2 + 1.6 { gap * 0.86 } else { n * 0.11 + 0.8 }; // long gap = instrumental after the line
    ((pos - st) / sing.max(0.5)).clamp(0.0, 1.0) as f32
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn lrc() {
        let l = parse_lrc("[00:12.50]hello\n[01:02.00][00:05.00]twice\n[ar:x]\nplain");
        assert_eq!(l, vec![(5.0, "twice".into()), (12.5, "hello".into()), (62.0, "twice".into())]);
        assert_eq!(clean_title("Song (Official Music Video) [HD]"), "Song");
        let d = serde_json::json!({"syncedLyrics": "[00:01.00]a\n[00:02.00]b", "plainLyrics": "a\nb", "duration": 200.0});
        assert!(from_lrclib(&d, 201.0).unwrap().synced);
        assert!(!from_lrclib(&d, 230.0).unwrap().synced);
        let ly = from_lrclib(&d, 0.0).unwrap();
        assert_eq!(current_line(&ly, 1.5), Some(0));
        assert_eq!(current_line(&ly, 0.2), None);
    }

    #[test]
    fn lrclib_live() {
        if std::env::var("AUDEX_NET").is_err() {
            return;
        }
        let t = Item { title: "Get Lucky (feat. Pharrell Williams and Nile Rodgers)".into(), artist: "Daft Punk, Pharrell Williams".into(),
                       dur: "6:10".into(), ..Default::default() };
        let l = lrclib(&t).unwrap().unwrap();
        eprintln!("{} lines synced={}", l.lines.len(), l.synced);
        assert!(l.lines.len() > 20);
    }
}
