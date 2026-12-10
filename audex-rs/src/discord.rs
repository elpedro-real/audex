//! Discord Rich Presence over Discord's local IPC pipe, like Spotify's "Listening to" card.
//! Runs on its own thread; `set()` just stores the wanted activity (None clears it). If Discord isn't running
//! it quietly retries every 20 s.

use crate::core::log;
use crossbeam_channel::{Receiver, RecvTimeoutError, Sender};
use once_cell::sync::Lazy;
use regex::Regex;
use serde_json::{json, Value};
use std::io::{Read, Write};
use std::time::{Duration, Instant};

pub const DISCORD_APP_ID: &str = "1579830737090248706";

enum Msg {
    Set(Option<Value>),
    Close,
}

pub struct Rpc {
    tx: Sender<Msg>,
}

impl Rpc {
    pub fn start(client_id: String) -> Rpc {
        let (tx, rx) = crossbeam_channel::unbounded();
        std::thread::Builder::new().name("discord".into()).spawn(move || run(client_id, rx)).ok();
        Rpc { tx }
    }
    pub fn set(&self, activity: Option<Value>) {
        let _ = self.tx.send(Msg::Set(activity));
    }
    pub fn close(&self) {
        let _ = self.tx.send(Msg::Close);
    }
}

#[cfg(windows)]
type Io = std::fs::File;
#[cfg(unix)]
type Io = std::os::unix::net::UnixStream;

fn paths() -> Vec<String> {
    if cfg!(windows) {
        return (0..10).map(|i| format!(r"\\?\pipe\discord-ipc-{i}")).collect();
    }
    let mut out = vec![];
    let mut dirs: Vec<String> = ["XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"].iter().filter_map(|k| std::env::var(k).ok()).collect();
    dirs.push("/tmp".into());
    for d in dirs {
        for sub in ["", "app/com.discordapp.Discord", "snap.discord", ".flatpak/com.discordapp.Discord/xdg-run"] {
            for i in 0..10 {
                out.push(std::path::Path::new(&d).join(sub).join(format!("discord-ipc-{i}")).to_string_lossy().into_owned());
            }
        }
    }
    out
}

fn open(p: &str) -> Option<Io> {
    #[cfg(windows)]
    {
        std::fs::OpenOptions::new().read(true).write(true).open(p).ok()
    }
    #[cfg(unix)]
    {
        if !std::path::Path::new(p).exists() {
            return None;
        }
        let s = std::os::unix::net::UnixStream::connect(p).ok()?;
        let _ = s.set_read_timeout(Some(Duration::from_secs(10)));
        Some(s)
    }
}

fn write(io: &mut Io, op: u32, obj: &Value) -> std::io::Result<()> {
    let data = obj.to_string().into_bytes();
    let mut buf = Vec::with_capacity(8 + data.len());
    buf.extend_from_slice(&op.to_le_bytes());
    buf.extend_from_slice(&(data.len() as u32).to_le_bytes());
    buf.extend_from_slice(&data);
    io.write_all(&buf)
}

fn read(io: &mut Io) -> std::io::Result<(u32, Value)> {
    let mut h = [0u8; 8];
    io.read_exact(&mut h)?;
    let op = u32::from_le_bytes([h[0], h[1], h[2], h[3]]);
    let n = u32::from_le_bytes([h[4], h[5], h[6], h[7]]) as usize;
    let mut b = vec![0u8; n];
    io.read_exact(&mut b)?;
    Ok((op, serde_json::from_slice(&b).unwrap_or(json!({}))))
}

fn connect(cid: &str) -> Option<Io> {
    for p in paths() {
        let Some(mut io) = open(&p) else { continue };
        let r = write(&mut io, 0, &json!({"v": 1, "client_id": cid})).and_then(|_| read(&mut io));
        match r {
            Ok((1, m)) if m.get("evt").and_then(Value::as_str) == Some("READY") => {
                log("discord: connected");
                return Some(io);
            }
            Ok((_, m)) => log(format!("discord: handshake refused: {}", crate::core::short(&m.to_string(), 200))),
            Err(e) => log(format!("discord: handshake failed: {e}")),
        }
    }
    None
}

fn send(io: &mut Io, activity: &Option<Value>, no_sdt: &mut bool) -> std::io::Result<()> {
    let mut act = activity.clone();
    if *no_sdt {
        if let Some(Value::Object(m)) = &mut act {
            m.remove("status_display_type");
        }
    }
    static N: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(1);
    let nonce = format!("{}-{}", std::process::id(), N.fetch_add(1, std::sync::atomic::Ordering::Relaxed));
    write(io, 1, &json!({"cmd": "SET_ACTIVITY", "args": {"pid": std::process::id(), "activity": act}, "nonce": nonce}))?;
    let msg = loop {
        let (op, msg) = read(io)?;
        if op == 2 {
            return Err(std::io::Error::other(format!("Discord closed: {msg}")));
        }
        if msg.get("cmd").and_then(Value::as_str) == Some("SET_ACTIVITY") || msg.get("evt").and_then(Value::as_str) == Some("ERROR") {
            break msg;
        }
    };
    if msg.get("evt").and_then(Value::as_str) == Some("ERROR") {
        let has_sdt = act.as_ref().and_then(|a| a.get("status_display_type")).is_some();
        if has_sdt && !*no_sdt {
            *no_sdt = true; // older Discord doesn't know status_display_type
            log("discord: retrying without status_display_type");
            return send(io, activity, no_sdt);
        }
        log(format!("discord: activity rejected: {}", crate::core::short(&msg.get("data").map(|d| d.to_string()).unwrap_or_default(), 300)));
    }
    Ok(())
}

fn run(cid: String, rx: Receiver<Msg>) {
    let mut io: Option<Io> = None;
    let mut want: Option<Value> = None;
    let mut sent: Option<Option<Value>> = None; // None = nothing sent yet
    let mut no_sdt = false;
    let mut last_try: Option<Instant> = None;
    loop {
        match rx.recv_timeout(Duration::from_secs(20)) {
            Ok(Msg::Set(a)) => {
                want = a;
                while let Ok(m) = rx.try_recv() {
                    match m {
                        Msg::Set(a) => want = a,
                        Msg::Close => return close(io, &mut no_sdt),
                    }
                }
            }
            Ok(Msg::Close) | Err(RecvTimeoutError::Disconnected) => return close(io, &mut no_sdt),
            Err(RecvTimeoutError::Timeout) => {}
        }
        if sent.as_ref() == Some(&want) {
            continue;
        }
        if io.is_none() {
            if last_try.is_some_and(|t| t.elapsed() < Duration::from_secs(15)) {
                continue; // Discord isn't running: try again on the next 20 s wake-up
            }
            last_try = Some(Instant::now());
            io = connect(&cid);
            sent = None;
            if io.is_none() {
                continue;
            }
        }
        let r = send(io.as_mut().unwrap(), &want, &mut no_sdt);
        match r {
            Ok(()) => sent = Some(want.clone()),
            Err(e) => {
                log(format!("discord: lost connection ({e})"));
                io = None;
            }
        }
    }
}

fn close(io: Option<Io>, no_sdt: &mut bool) {
    if let Some(mut io) = io {
        let _ = send(&mut io, &None, no_sdt); // clears "Listening to" right away
    }
}

static TITLE_NOISE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\s*[\(\[](?:official\s*)?(?:music\s*)?(?:video|audio|lyric(?:s)?(?:\s*video)?|visuali[sz]er|mv|m/v|hd|hq|4k|official|clip(?:\s*officiel)?|premiere|explicit|audio\s*only)[^\)\]]*[\)\]]").unwrap()
});

/// YouTube *videos* are often titled "Artist - Song (Official Video)" with the channel as the artist.
/// Returns a clean (song, artist) for places like the Discord card.
pub fn clean_track_text(title: &str, artist: &str) -> (String, String) {
    static DASH: Lazy<Regex> = Lazy::new(|| Regex::new(r"^(.+?)\s+[-–—]\s+(.+)$").unwrap());
    static SPLIT: Lazy<Regex> = Lazy::new(|| Regex::new(r",| & | x | feat\.? | ft\.? ").unwrap());
    static TOPIC: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s*-\s*Topic$|VEVO$").unwrap());
    let mut title = TITLE_NOISE.replace_all(title, "").trim().to_string();
    let mut artist = artist.trim().to_string();
    if let Some(c) = DASH.captures(&title.clone()) {
        let (left, right) = (c[1].trim().to_string(), c[2].trim().to_string());
        let a = artist.to_lowercase();
        let first = if a.is_empty() { String::new() } else { SPLIT.split(&a).next().unwrap_or("").trim().to_string() };
        if !a.is_empty() && a == right.to_lowercase() {
            let r = TITLE_NOISE.replace_all(&right, "").trim().to_string();
            return (if r.is_empty() { right } else { r }, left);
        }
        let (ll, rl) = (left.to_lowercase(), right.to_lowercase());
        if a.is_empty() || (!first.is_empty() && ll.contains(&first)) || (!rl.contains(&a) && !ll.contains(&a))
            || a.ends_with(" - topic") || a.ends_with("vevo") {
            title = right;
            if !(!first.is_empty() && ll.contains(&first) && artist.chars().count() >= left.chars().count()) {
                artist = left;
            }
        }
    }
    let title = TITLE_NOISE.replace_all(&title, "").trim_matches([' ', '-', '–', '—']).to_string();
    (if title.is_empty() { "Unknown".into() } else { title }, TOPIC.replace(&artist, "").trim().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn clean() {
        assert_eq!(clean_track_text("Daft Punk - Get Lucky (Official Video)", "DaftPunkVEVO"), ("Get Lucky".into(), "Daft Punk".into()));
        assert_eq!(clean_track_text("Get Lucky", "Daft Punk"), ("Get Lucky".into(), "Daft Punk".into()));
        assert_eq!(clean_track_text("Song [Lyrics]", "Artist - Topic"), ("Song".into(), "Artist".into()));
    }
}

#[cfg(all(test, unix))]
mod fake {
    use super::*;
    #[test]
    fn talks_to_discord() {
        let dir = std::env::temp_dir().join(format!("audex-fake-discord-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let sock = dir.join("discord-ipc-0");
        let _ = std::fs::remove_file(&sock);
        let l = std::os::unix::net::UnixListener::bind(&sock).unwrap();
        std::env::set_var("XDG_RUNTIME_DIR", &dir);
        let srv = std::thread::spawn(move || {
            let (mut c, _) = l.accept().unwrap();
            let (op, hello) = read(&mut c).unwrap();
            assert_eq!(op, 0);
            assert_eq!(hello["client_id"], "123");
            write(&mut c, 1, &json!({"evt": "READY"})).unwrap();
            let mut seen = vec![];
            for _ in 0..2 {
                let (_, m) = read(&mut c).unwrap();
                seen.push(m["args"]["activity"].clone());
                write(&mut c, 1, &json!({"cmd": "SET_ACTIVITY"})).unwrap();
            }
            seen
        });
        let rpc = Rpc::start("123".into());
        rpc.set(Some(json!({"type": 2, "details": "Get Lucky"})));
        std::thread::sleep(Duration::from_millis(400));
        rpc.close();
        let seen = srv.join().unwrap();
        assert_eq!(seen[0]["details"], "Get Lucky");
        assert!(seen[1].is_null()); // cleared on close
    }
}
