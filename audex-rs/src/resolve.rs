//! Finds direct audio-stream URLs ahead of time with yt-dlp.exe (kept up to date by the app).
//! Three workers; priorities: 0 = the song you just clicked, 1 = next in queue, 2 = songs under the mouse.
//! Starting yt-dlp costs ~1 s, so upcoming songs are always resolved before they are needed.

use crate::core;
use parking_lot::Mutex;
use serde_json::Value;
use std::collections::{BinaryHeap, HashMap, HashSet};
use std::cmp::Reverse;
use std::path::PathBuf;
use std::sync::Arc;

#[derive(Clone, Debug)]
pub struct Stream {
    pub url: String,
    pub ua: String,
    pub expires: f64,
}

type Callback = Box<dyn FnOnce(Option<Stream>) + Send>;

#[derive(Default)]
struct State {
    cache: HashMap<String, Stream>,
    order: Vec<String>,
    waiting: HashMap<String, Vec<Callback>>,
    running: HashSet<String>,
    queue: BinaryHeap<Reverse<(u8, u64, String)>>,
    seq: u64,
    hover_pending: usize,
    errors: HashMap<String, String>,
}

#[derive(Clone)]
pub struct Resolver {
    st: Arc<(Mutex<State>, parking_lot::Condvar)>,
    exe: Option<PathBuf>,
}

impl Resolver {
    pub fn new() -> Resolver {
        let r = Resolver { st: Arc::new((Mutex::new(State::default()), parking_lot::Condvar::new())), exe: core::find_exe("yt-dlp") };
        for _ in 0..3 {
            let me = r.clone();
            std::thread::spawn(move || me.worker());
        }
        r
    }

    pub fn available(&self) -> bool {
        self.exe.is_some()
    }

    pub fn get(&self, vid: &str) -> Option<Stream> {
        let st = self.st.0.lock();
        st.cache.get(vid).filter(|s| s.expires - core::now() > 600.0).cloned()
    }

    pub fn busy(&self, vid: &str) -> bool {
        self.st.0.lock().waiting.contains_key(vid)
    }

    pub fn drop_cached(&self, vid: &str) {
        self.st.0.lock().cache.remove(vid);
    }

    pub fn error(&self, vid: &str) -> Option<String> {
        self.st.0.lock().errors.get(vid).cloned()
    }

    pub fn resolve(&self, vid: &str, prio: u8, cb: Option<Callback>) {
        if vid.is_empty() {
            return;
        }
        if let Some(hit) = self.get(vid) {
            if let Some(cb) = cb {
                cb(Some(hit));
            }
            return;
        }
        let mut st = self.st.0.lock();
        if prio >= 2 {
            if st.waiting.contains_key(vid) || st.hover_pending >= 3 {
                return;
            }
            st.hover_pending += 1;
        }
        let new = !st.waiting.contains_key(vid);
        let w = st.waiting.entry(vid.to_string()).or_default();
        if let Some(cb) = cb {
            w.push(cb);
        }
        st.seq += 1;
        if new || prio == 0 {
            let seq = st.seq;
            st.queue.push(Reverse((prio, seq, vid.to_string())));
            self.st.1.notify_one();
        }
    }

    /// Errors that signing in can fix. Anything else is not retried with the account: with cookies attached
    /// YouTube wants an extra token yt-dlp can't make, and returns no audio at all.
    pub fn needs_account(err: &str) -> bool {
        let e = err.to_lowercase();
        ["sign in", "not a bot", "confirm you", "age-restricted", "age restricted", "inappropriate", "members",
         "private video", "premium", "login", "log in"].iter().any(|x| e.contains(x))
    }

    fn worker(&self) {
        loop {
            let (prio, vid) = {
                let mut st = self.st.0.lock();
                loop {
                    if let Some(Reverse((p, _, v))) = st.queue.pop() {
                        if p >= 2 {
                            st.hover_pending = st.hover_pending.saturating_sub(1);
                        }
                        if st.running.contains(&v) || !st.waiting.contains_key(&v) {
                            continue;
                        }
                        st.running.insert(v.clone());
                        break (p, v);
                    }
                    self.st.1.wait(&mut st);
                }
            };
            let t0 = core::now();
            let mut res = self.run_exe(&vid, None);
            if res.is_none() {
                let err = self.error(&vid).unwrap_or_default();
                if Self::needs_account(&err) {
                    if let Some(ck) = cookie_file() {
                        res = self.run_exe(&vid, Some(ck));
                    }
                }
            }
            let cbs = {
                let mut st = self.st.0.lock();
                st.running.remove(&vid);
                if let Some(r) = &res {
                    st.errors.remove(&vid);
                    st.cache.insert(vid.clone(), r.clone());
                    st.order.push(vid.clone());
                    while st.order.len() > 120 {
                        let old = st.order.remove(0);
                        st.cache.remove(&old);
                    }
                }
                st.waiting.remove(&vid).unwrap_or_default()
            };
            if res.is_some() {
                core::log(format!("resolved {vid} in {:.1}s (exe, p{prio})", core::now() - t0));
            }
            for cb in cbs {
                cb(res.clone());
            }
        }
    }

    fn run_exe(&self, vid: &str, cookies: Option<PathBuf>) -> Option<Stream> {
        let exe = self.exe.as_ref()?;
        let mut c = core::command(exe);
        c.args(["-J", "--no-playlist", "--no-warnings", "-f", "bestaudio/best",
                "--extractor-args", "youtube:skip=hls,dash,translated_subs"]);
        c.arg("--cache-dir").arg(core::data("ytdlp-cache"));
        if let Some(ck) = &cookies {
            c.arg("--cookies").arg(ck);
        }
        c.args(["--", &format!("https://music.youtube.com/watch?v={vid}")]);
        c.stdin(std::process::Stdio::null());
        match run_with_timeout(c, 45) {
            Ok((true, out, _)) => match serde_json::from_slice::<Value>(&out) {
                Ok(v) => pack(&v),
                Err(e) => {
                    self.set_err(vid, format!("bad yt-dlp output: {e}"));
                    None
                }
            },
            Ok((false, _, err)) => {
                let err = String::from_utf8_lossy(&err).trim().to_string();
                let tail: String = err.chars().rev().take(600).collect::<Vec<_>>().into_iter().rev().collect();
                core::log(format!("resolve {vid} failed: {}", &tail[tail.len().saturating_sub(300)..]));
                self.set_err(vid, tail);
                None
            }
            Err(e) => {
                core::log(format!("resolve {vid} error: {e}"));
                self.set_err(vid, e);
                None
            }
        }
    }

    fn set_err(&self, vid: &str, e: String) {
        self.st.0.lock().errors.insert(vid.to_string(), e);
    }
}

/// Run a command, giving up after `secs`: (success, stdout, stderr).
pub fn run_with_timeout(mut c: std::process::Command, secs: u64) -> Result<(bool, Vec<u8>, Vec<u8>), String> {
    use std::io::Read;
    use std::process::Stdio;
    let mut child = c.stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().map_err(|e| e.to_string())?;
    let mut so = child.stdout.take().unwrap();
    let mut se = child.stderr.take().unwrap();
    let t_out = std::thread::spawn(move || {
        let mut b = vec![];
        let _ = so.read_to_end(&mut b);
        b
    });
    let t_err = std::thread::spawn(move || {
        let mut b = vec![];
        let _ = se.read_to_end(&mut b);
        b
    });
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(secs);
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if std::time::Instant::now() > deadline => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("timed out after {secs}s"));
            }
            Ok(None) => std::thread::sleep(std::time::Duration::from_millis(15)),
            Err(e) => return Err(e.to_string()),
        }
    };
    Ok((status.success(), t_out.join().unwrap_or_default(), t_err.join().unwrap_or_default()))
}

pub fn pack(d: &Value) -> Option<Stream> {
    let url = d.get("url")?.as_str()?.to_string();
    let exp = url.split(['?', '&']).find_map(|p| p.strip_prefix("expire=")).and_then(|x| x.parse::<f64>().ok())
        .filter(|x| *x > 0.0).unwrap_or_else(|| core::now() + 3600.0);
    let ua = d.pointer("/http_headers/User-Agent").and_then(Value::as_str).unwrap_or("").to_string();
    Some(Stream { url, ua, expires: exp })
}

/// When signed in, turn the saved YouTube Music cookies into a cookies.txt for yt-dlp: signed-in lookups get
/// past YouTube's "confirm you're not a bot" check that blocks many VPNs / shared networks.
pub fn cookie_file() -> Option<PathBuf> {
    let auth = core::data("browser.json");
    let out = core::data("yt-cookies.txt");
    let mt = |p: &PathBuf| std::fs::metadata(p).and_then(|m| m.modified()).ok();
    let am = mt(&auth)?;
    if mt(&out).is_some_and(|o| o >= am) {
        return Some(out);
    }
    let v: Value = serde_json::from_str(&std::fs::read_to_string(&auth).ok()?).ok()?;
    let raw = v.as_object()?.iter().find(|(k, _)| k.eq_ignore_ascii_case("cookie")).and_then(|(_, v)| v.as_str())?.to_string();
    if raw.is_empty() {
        return None;
    }
    let exp = core::now() as i64 + 365 * 86400;
    let mut rows = vec!["# Netscape HTTP Cookie File".to_string()];
    for part in raw.split(';') {
        if let Some((n, val)) = part.trim().split_once('=') {
            rows.push(format!(".youtube.com\tTRUE\t/\tTRUE\t{exp}\t{n}\t{val}"));
        }
    }
    std::fs::write(&out, rows.join("\n") + "\n").ok()?;
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn pack_and_account() {
        let v = serde_json::json!({"url": "https://x.googlevideo.com/videoplayback?expire=1765400000&id=1",
                                   "http_headers": {"User-Agent": "UA"}});
        let s = pack(&v).unwrap();
        assert_eq!(s.expires, 1765400000.0);
        assert_eq!(s.ua, "UA");
        assert!(Resolver::needs_account("ERROR: Sign in to confirm you're not a bot"));
        assert!(!Resolver::needs_account("HTTP Error 403"));
    }
}
