//! Listen together: everyone in a room hears the same song at the same moment.
//! Messages are small JSON objects passed through the ntfy.sh relay under a topic made from the
//! room code, exactly like the Python app, so both versions can share a room.
use super::{App, Dialog};
use crate::core;
use crate::mpv::{Cmd, Status};
use crate::ytm::Item;
use crossbeam_channel::{Receiver, Sender};
use egui::{RichText, Ui};
use egui_phosphor::regular as ph;
use serde_json::{json, Map, Value};
use std::io::BufRead;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

const RELAY: &str = "https://ntfy.sh";
const ROOM_CHARS: &[u8] = b"23456789ABCDEFGHJKLMNPQRSTUVWXYZ";

pub fn new_room_code() -> String {
    use rand::Rng;
    let mut r = rand::thread_rng();
    let c: String = (0..8).map(|_| ROOM_CHARS[r.gen_range(0..ROOM_CHARS.len())] as char).collect();
    format!("{}-{}", &c[..4], &c[4..])
}

/// "k7p2 9qxm", "K7P2-9QXM" or a whole pasted invite -> "K7P2-9QXM".
pub fn clean_room_code(text: &str) -> Option<String> {
    let up = text.to_uppercase();
    // a whole pasted invite: pick the code out of it
    static CODE: once_cell::sync::Lazy<regex::Regex> =
        once_cell::sync::Lazy::new(|| regex::Regex::new(r"\b([2-9A-HJ-NP-Z]{4})-([2-9A-HJ-NP-Z]{4})\b").unwrap());
    if let Some(c) = CODE.captures(&up) {
        return Some(format!("{}-{}", &c[1], &c[2]));
    }
    let tail = up.rsplit("AUDEX").next().unwrap_or("");
    let c: String = tail.chars().filter(|c| c.is_ascii_alphanumeric()).collect();
    (c.len() >= 8).then(|| format!("{}-{}", &c[..4], &c[4..8]))
}

fn ua() -> String {
    format!("{}/{}", core::APP, core::build_number())
}

/// A room: sends go out on one kept-open connection; a listener streams everyone else's messages.
pub struct Room {
    pub code: String,
    pub me: String,
    open: Arc<AtomicBool>,
    tx: Sender<Option<Value>>,
}

impl Room {
    pub fn new(code: &str, on_msg: impl Fn(Value) + Send + 'static, on_state: impl Fn(bool) + Send + 'static) -> Room {
        let topic = format!("audex-lt-{}", code.replace('-', "").to_lowercase());
        let me: String = {
            use rand::Rng;
            let mut r = rand::thread_rng();
            (0..10).map(|_| format!("{:x}", r.gen_range(0..16u8))).collect()
        };
        let open = Arc::new(AtomicBool::new(true));
        let connected = Arc::new(AtomicBool::new(false));
        let (tx, rx) = crossbeam_channel::unbounded();
        {
            let (topic, open, connected, me) = (topic.clone(), open.clone(), connected.clone(), me.clone());
            std::thread::Builder::new().name("lt-listen".into())
                .spawn(move || listen(&topic, &me, &open, &connected, on_msg, on_state)).ok();
        }
        std::thread::Builder::new().name("lt-send".into()).spawn(move || sender(&topic, rx, &connected)).ok();
        Room { code: code.into(), me, open, tx }
    }

    pub fn send(&self, mut msg: Value) {
        if self.open.load(Ordering::Relaxed) {
            msg["from"] = json!(self.me);
            let _ = self.tx.send(Some(msg));
        }
    }

    pub fn close(&self) {
        self.open.store(false, Ordering::Relaxed);
        let _ = self.tx.send(None);
    }
}

fn sender(topic: &str, rx: Receiver<Option<Value>>, connected: &AtomicBool) {
    // nothing goes out before we're listening, or the replies would be missed
    for _ in 0..300 {
        if connected.load(Ordering::Relaxed) {
            break;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    let http = reqwest::blocking::Client::builder().timeout(Duration::from_secs(10)).user_agent(ua()).build();
    let Ok(http) = http else { return };
    let mut held: Option<Option<Value>> = None;
    loop {
        let msg = match held.take() {
            Some(m) => m,
            None => match rx.recv() {
                Ok(m) => m,
                Err(_) => return,
            },
        };
        let Some(mut msg) = msg else { return };
        // several updates queued up: only the newest one matters
        if msg["t"] == "state" {
            while let Ok(nxt) = rx.try_recv() {
                match nxt {
                    Some(n) if n["t"] == "state" => msg = n,
                    other => {
                        held = Some(other);
                        break;
                    }
                }
            }
        }
        let body = msg.to_string();
        for attempt in 0..3u64 {
            match http.post(format!("{RELAY}/{topic}")).body(body.clone()).send() {
                Ok(r) if r.status().as_u16() < 400 => break,
                Ok(r) => core::log(format!("together: relay answered {}", r.status().as_u16())),
                Err(e) => core::log(format!("together: send failed: {e}")),
            }
            std::thread::sleep(Duration::from_secs(1 + attempt * 2));
        }
    }
}

fn listen(topic: &str, me: &str, open: &AtomicBool, connected: &AtomicBool, on_msg: impl Fn(Value), on_state: impl Fn(bool)) {
    // blocking reqwest has no read timeout: cap each stream at 5 minutes and pick up where it left off
    const SPAN: u64 = 300;
    let http = reqwest::blocking::Client::builder().connect_timeout(Duration::from_secs(10))
        .timeout(Duration::from_secs(SPAN)).user_agent(ua()).build();
    let Ok(http) = http else { return };
    let mut last: Option<String> = None;
    let mut fails = 0u32;
    let mut lost = false;
    while open.load(Ordering::Relaxed) {
        let url = format!("{RELAY}/{topic}/json{}", last.as_ref().map(|l| format!("?since={l}")).unwrap_or_default());
        let t0 = core::now();
        let res = http.get(&url).send().and_then(|r| r.error_for_status());
        let err = match res {
            Ok(r) => {
                connected.store(true, Ordering::Relaxed);
                fails = 0;
                if lost {
                    lost = false;
                    on_state(true);
                }
                let mut err = None;
                for line in std::io::BufReader::new(r).lines() {
                    if !open.load(Ordering::Relaxed) {
                        return;
                    }
                    let line = match line {
                        Ok(l) => l,
                        Err(e) => {
                            err = Some(e.to_string());
                            break;
                        }
                    };
                    let Ok(ev) = serde_json::from_str::<Value>(&line) else { continue };
                    if ev["event"] != "message" {
                        continue;
                    }
                    if let Some(id) = ev["id"].as_str() {
                        last = Some(id.to_string());
                    }
                    let Ok(mut msg) = serde_json::from_str::<Value>(ev["message"].as_str().unwrap_or("{}")) else { continue };
                    if msg.is_object() && msg["from"].as_str() != Some(me) {
                        msg["_rx"] = json!(core::now());
                        on_msg(msg);
                    }
                }
                err.unwrap_or_else(|| "stream ended".into())
            }
            Err(e) => e.to_string(),
        };
        if !open.load(Ordering::Relaxed) {
            return;
        }
        if core::now() - t0 >= SPAN as f64 - 5.0 {
            continue; // the planned reconnect
        }
        fails += 1;
        core::log(format!("together: connection lost ({err}), reconnecting"));
        if fails == 2 {
            lost = true;
            on_state(false);
        }
        std::thread::sleep(Duration::from_secs((2 * fails as u64).min(15)));
    }
}

/// Where the leader's player is, so ours can line up with it once the song is playing.
#[derive(Clone)]
struct Target {
    pos: f64,
    at: f64,
    paused: bool,
    id: String,
}

#[derive(Default)]
pub struct Lt {
    room: Option<Room>,
    host: bool,
    /// (id, name) in the order people arrived
    names: Vec<(String, String)>,
    host_id: Option<String>,
    leader: Option<String>,
    target: Option<Target>,
    last_sent: Option<(String, f64, f64)>,
    applying: bool,
    ver: (i64, String),
    seek_at: f64,
    toggle_at: f64,
}

impl Lt {
    fn set_name(&mut self, id: &str, name: String) {
        match self.names.iter_mut().find(|(k, _)| k == id) {
            Some(e) => e.1 = name,
            None => self.names.push((id.into(), name)),
        }
    }
    fn has(&self, id: &str) -> bool {
        self.names.iter().any(|(k, _)| k == id)
    }
    fn name_of(&self, id: &str) -> Option<String> {
        self.names.iter().find(|(k, _)| k == id).map(|(_, n)| n.clone())
    }
}

fn lt_track(t: &Item) -> Value {
    let mut m = Map::new();
    for (k, v) in [("kind", &t.kind), ("id", &t.id), ("title", &t.title), ("artist", &t.artist), ("album", &t.album),
                   ("dur", &t.dur), ("aid", &t.aid)] {
        if !v.is_empty() {
            m.insert(k.into(), json!(v));
        }
    }
    if let Some(th) = t.thumb.as_ref().filter(|s| !s.is_empty()) {
        m.insert("thumb".into(), json!(th));
    }
    Value::Object(m)
}

impl App {
    pub(super) fn together_on(&self) -> bool {
        self.x.lt.room.is_some()
    }

    pub(super) fn together_label(&self) -> String {
        if self.together_on() { format!("Together · {}", self.x.lt.names.len()) } else { "Together".into() }
    }

    /// In a room and someone else's player is the one to follow: don't move on or fetch radio by yourself.
    pub(super) fn lt_follower(&self) -> bool {
        self.x.lt.room.as_ref().is_some_and(|r| self.x.lt.leader.as_deref() != Some(r.me.as_str()))
    }

    /// The menu under the Together pill.
    pub(super) fn together_menu(&mut self, ui: &mut Ui) {
        ui.set_min_width(260.0);
        let Some(code) = self.x.lt.room.as_ref().map(|r| r.code.clone()) else {
            if ui.button(format!("{}  Start a session", ph::PLAY_CIRCLE)).clicked() {
                ui.close();
                self.lt_with_name(|a| a.lt_host_start());
            }
            if ui.button(format!("{}  Join a friend's session…", ph::SIGN_IN)).clicked() {
                ui.close();
                self.lt_with_name(|a| a.lt_join());
            }
            return;
        };
        if ui.button(format!("{}  Code: {code}   (click to copy the invite)", ph::COPY)).clicked() {
            ui.close();
            self.lt_copy_invite();
        }
        ui.separator();
        if self.x.lt.names.is_empty() {
            ui.label(RichText::new("Waiting for friends to join…").color(self.pal.dim));
        }
        for (k, n) in self.x.lt.names.clone() {
            let star = if Some(&k) == self.x.lt.host_id.as_ref() { "★ " } else { "• " };
            ui.label(RichText::new(format!("{star}{n}")).color(self.pal.fg));
        }
        ui.separator();
        if ui.button(if self.x.lt.host { "End the session" } else { "Leave the session" }).clicked() {
            ui.close();
            self.lt_leave();
        }
    }

    /// Friends in the session see this name: ask for it once.
    fn lt_with_name(&mut self, then: fn(&mut App)) {
        if !self.s.str("display_name").is_empty() {
            then(self);
            return;
        }
        self.x.dialog = Some(Dialog::ask("Listen together", "Your name (friends in the session see it)", "OK", "",
            Box::new(move |a, name| {
                let n: String = name.trim().chars().take(24).collect();
                a.s.set("display_name", json!(if n.is_empty() { "Friend".to_string() } else { n }));
                a.s.save();
                then(a);
            })));
    }

    fn lt_copy_invite(&mut self) {
        let Some(code) = self.x.lt.room.as_ref().map(|r| r.code.clone()) else { return };
        self.ctx.copy_text(format!("Listen with me on Audex! Open Audex → Together → Join, and enter the code {code}\n\
                                    Get Audex (free): {}", core::GITHUB_URL));
        self.toast(&format!("Invite copied: send it to your friends (code {code})"), 6.0);
    }

    fn lt_open(&mut self, code: &str, host: bool) {
        let name = self.s.str("display_name");
        let (tx, ctx) = (self.jobs_tx.clone(), self.ctx.clone());
        let (tx2, ctx2) = (tx.clone(), ctx.clone());
        let room = Room::new(code, move |m| {
            let _ = tx.send(Box::new(move |a: &mut App| a.lt_msg(m)));
            ctx.request_repaint_of(egui::ViewportId::ROOT);
        }, move |ok| {
            let _ = tx2.send(Box::new(move |a: &mut App| a.lt_conn(ok)));
            ctx2.request_repaint_of(egui::ViewportId::ROOT);
        });
        let me = room.me.clone();
        // everyone in the room can steer; whoever changed something last is the "leader" whose player
        // the others follow (the host leads until someone else touches the controls)
        self.x.lt = Lt {
            host,
            leader: host.then(|| me.clone()),
            host_id: host.then(|| me.clone()),
            names: vec![(me, format!("{name} (you)"))],
            ..Default::default()
        };
        room.send(json!({"t": "hello", "name": name, "host": host}));
        self.x.lt.room = Some(room);
    }

    fn lt_host_start(&mut self) {
        self.lt_open(&new_room_code(), true);
        self.lt_copy_invite();
        let code = self.x.lt.room.as_ref().map(|r| r.code.clone()).unwrap_or_default();
        self.toast(&format!("Session started: code {code} (invite copied). Anyone who joins can pick songs too."), 9.0);
        self.lt_broadcast(true, None);
    }

    fn lt_join(&mut self) {
        self.x.dialog = Some(Dialog::ask("Join a session", "Enter the code your friend sent you (like K7P2-9QXM)", "Join", "",
            Box::new(|a, text| {
                let Some(code) = clean_room_code(&text) else {
                    if !text.trim().is_empty() {
                        a.toast("That code doesn't look right: it has 8 letters and numbers, like K7P2-9QXM", 6.0);
                    }
                    return;
                };
                a.lt_leave_quiet();
                a.lt_open(&code, false);
                a.toast(&format!("Joining {code}…"), 6.0);
            })));
    }

    fn lt_leave_quiet(&mut self) {
        if let Some(room) = self.x.lt.room.take() {
            room.send(json!({"t": if self.x.lt.host { "end" } else { "bye" }}));
            // let the goodbye go out
            std::thread::spawn(move || {
                std::thread::sleep(Duration::from_secs(2));
                room.close();
            });
        }
        self.x.lt = Lt::default();
    }

    pub(super) fn lt_leave(&mut self) {
        if self.x.lt.room.is_none() {
            return;
        }
        self.lt_leave_quiet();
        self.toast("Left the listening session", 3.0);
    }

    /// On the way out: say goodbye so the others don't wait for us.
    pub(super) fn lt_shutdown(&mut self) {
        if let Some(room) = self.x.lt.room.take() {
            room.send(json!({"t": if self.x.lt.host { "end" } else { "bye" }}));
            std::thread::sleep(Duration::from_millis(600));
        }
    }

    fn lt_conn(&mut self, ok: bool) {
        let Some(me) = self.x.lt.room.as_ref().map(|r| r.me.clone()) else { return };
        self.toast(if ok { "Listen together: reconnected" } else { "Listen together: connection lost, retrying…" }, 4.0);
        if ok && self.x.lt.leader.as_deref() == Some(&me) {
            self.lt_broadcast(true, None);
        }
    }

    /// This user changed something (song, pause, seek, queue): it happened here straight away; now
    /// tell everyone, and become the one the others follow.
    pub(super) fn lt_acted(&mut self, paused: Option<bool>) {
        let Some(me) = self.x.lt.room.as_ref().map(|r| r.me.clone()) else { return };
        if self.x.lt.applying {
            return;
        }
        self.x.lt.leader = Some(me.clone());
        self.x.lt.target = None;
        self.x.lt.ver = (self.x.lt.ver.0 + 1, me);
        self.lt_broadcast(true, paused);
    }

    /// Leader: send the playback state when it changed (song, pause, a seek or the queue).
    pub(super) fn lt_broadcast(&mut self, force: bool, paused: Option<bool>) {
        let Some(room) = self.x.lt.room.as_ref() else { return };
        if self.x.lt.leader.as_deref() != Some(room.me.as_str()) {
            return;
        }
        let paused = paused.unwrap_or(self.paused);
        let pos = self.pos;
        let now = core::now();
        let next: Vec<Item> = self.up_next(40).into_iter().map(|(_, t)| t).collect();
        let cur = self.current().cloned();
        let key = format!("{}|{}|{}", cur.as_ref().map(|t| t.id.as_str()).unwrap_or(""), paused,
                          next.iter().take(8).map(|t| t.id.as_str()).collect::<Vec<_>>().join(","));
        if !force {
            if let Some((k, p, t)) = &self.x.lt.last_sent {
                if *k == key {
                    let exp = p + if paused { 0.0 } else { now - t };
                    if (exp - pos).abs() < 2.0 && now - t < 20.0 {
                        return;
                    }
                }
            }
        }
        self.x.lt.last_sent = Some((key, pos, now));
        let msg = json!({
            "t": "state", "v": self.x.lt.ver.0, "name": self.s.str("display_name"),
            "track": cur.as_ref().map(lt_track), "pos": (pos * 100.0).round() / 100.0, "at": now,
            "paused": paused, "next": next.iter().map(lt_track).collect::<Vec<_>>(),
        });
        room.send(msg);
    }

    fn lt_roster(&self) {
        let Some(room) = self.x.lt.room.as_ref() else { return };
        let names: Map<String, Value> = self.x.lt.names.iter().map(|(k, v)| (k.clone(), json!(v.replace(" (you)", "")))).collect();
        room.send(json!({"t": "roster", "names": names, "host": room.me}));
    }

    fn lt_msg(&mut self, m: Value) {
        let Some(me) = self.x.lt.room.as_ref().map(|r| r.me.clone()) else { return };
        let t = m["t"].as_str().unwrap_or("");
        let who = m["from"].as_str().unwrap_or("").to_string();
        let name: String = m["name"].as_str().map(String::from).or_else(|| self.x.lt.name_of(&who))
            .unwrap_or("Someone".into()).chars().take(24).collect();
        let host = self.x.lt.host;
        match t {
            "hello" => {
                let new = !self.x.lt.has(&who);
                self.x.lt.set_name(&who, name.clone());
                if m["host"].as_bool() == Some(true) {
                    self.x.lt.host_id = Some(who.clone());
                    if self.x.lt.leader.is_none() {
                        self.x.lt.leader = Some(who.clone());
                    }
                }
                if host {
                    self.lt_roster();
                }
                if self.x.lt.leader.as_deref() == Some(&me) {
                    self.lt_broadcast(true, None);
                }
                if new {
                    self.toast(&format!("{name} joined"), 4.0);
                }
            }
            "roster" if !host => {
                let mut names: Vec<(String, String)> = m["names"].as_object().into_iter().flatten()
                    .map(|(k, v)| {
                        let n = v.as_str().unwrap_or("Friend").to_string();
                        let n = if *k == me { format!("{n} (you)") } else { n };
                        (k.clone(), n)
                    }).collect();
                if !names.iter().any(|(k, _)| *k == me) {
                    let mine = self.s.str("display_name");
                    names.push((me.clone(), format!("{} (you)", if mine.is_empty() { "You".into() } else { mine })));
                }
                self.x.lt.names = names;
                self.x.lt.host_id = m["host"].as_str().map(String::from);
            }
            "bye" => {
                let before = self.x.lt.names.len();
                self.x.lt.names.retain(|(k, _)| *k != who);
                if self.x.lt.names.len() != before {
                    self.toast(&format!("{name} left"), 3.5);
                    if host {
                        self.lt_roster();
                        if self.x.lt.leader.as_deref() == Some(&who) {
                            self.lt_acted(None); // whoever led left: the host carries on from where it is
                        }
                    }
                }
            }
            "end" if !host => {
                if let Some(r) = self.x.lt.room.take() {
                    r.close();
                }
                self.x.lt = Lt::default();
                self.toast("The host ended the listening session", 6.0);
            }
            "state" => {
                let ver = (m["v"].as_i64().unwrap_or(0), who.clone());
                if ver < self.x.lt.ver {
                    return; // older than what we already have (two people pressed at once: the later one wins)
                }
                let changed = ver != self.x.lt.ver && self.x.lt.ver.0 > 0; // someone pressed something (not a resync)
                self.x.lt.ver = ver;
                self.x.lt.leader = Some(who.clone());
                if !self.x.lt.has(&who) {
                    self.x.lt.set_name(&who, name.clone());
                }
                self.lt_apply(&m, changed.then_some(name));
            }
            // older Audex versions send their buttons to the host instead of playing them themselves
            "ctl" | "play" | "add" if host => {
                let tr = Item::from_value(&m["track"]);
                match (t, tr) {
                    ("play", Some(tr)) => self.play_now(&tr),
                    ("add", Some(tr)) => self.enqueue(&tr, m["next"].as_bool().unwrap_or(false)),
                    ("ctl", _) => match m["do"].as_str() {
                        Some("toggle") => self.toggle(),
                        Some("next") => self.next(false),
                        Some("prev") => self.prev(),
                        _ => {}
                    },
                    _ => {}
                }
            }
            _ => {}
        }
    }

    /// Follow the leader's song, position and pause state (as fast as the message got here).
    fn lt_apply(&mut self, m: &Value, by: Option<String>) {
        let Some(tr) = Item::from_value(&m["track"]) else { return };
        let now = core::now();
        let at = m["at"].as_f64().unwrap_or(0.0);
        let rx = m["_rx"].as_f64().unwrap_or(now);
        // the sender's clock may be off: trust its timestamp only if it's close to when the message arrived
        let t0 = if (0.0..3.0).contains(&(rx - at)) { at } else { rx - 0.25 };
        let paused = m["paused"].as_bool().unwrap_or(false);
        let pos = m["pos"].as_f64().unwrap_or(0.0) + if paused { 0.0 } else { now - t0 };
        self.x.lt.target = Some(Target { pos, at: now, paused, id: tr.id.clone() });
        let nxt: Vec<Item> = m["next"].as_array().into_iter().flatten().filter_map(Item::from_value).collect();
        self.x.lt.applying = true;
        let keep_to = (self.index + 1).max(0) as usize;
        if self.current().map(|c| c.id.as_str()) != Some(tr.id.as_str()) {
            let mut keep: Vec<Item> = if self.queue.get(keep_to).is_some_and(|x| x.id == tr.id) {
                self.queue[..keep_to + 1].to_vec()
            } else {
                let mut k = self.queue[..keep_to.min(self.queue.len())].to_vec();
                k.push(tr.clone());
                k
            };
            if keep.len() > 100 {
                keep.drain(..keep.len() - 100);
            }
            let at = keep.len() - 1;
            keep.extend(nxt);
            self.queue = keep;
            self.shuffle_next = None;
            self.play_index(at);
            if let Some(by) = by {
                self.toast(&format!("{by} played “{}”", core::short(&tr.title, 34)), 3.5);
            }
        } else {
            self.queue.truncate(keep_to);
            self.queue.extend(nxt);
            self.shuffle_next = None;
            self.prefetch();
        }
        self.x.lt.applying = false;
        self.ctx.request_repaint_of(egui::ViewportId::ROOT);
    }

    /// Every player status: the leader tells the others when something drifted; a follower lines
    /// its song up with the leader (seek / pause) once it's actually playing.
    pub(super) fn lt_status(&mut self, s: &Status) {
        if self.x.lt.room.is_none() {
            return;
        }
        if !self.lt_follower() {
            self.lt_broadcast(false, None);
            return;
        }
        let Some(tg) = self.x.lt.target.clone() else { return };
        if self.current().map(|c| c.id.as_str()) != Some(tg.id.as_str()) {
            return;
        }
        let Some(p) = s.pos else { return };
        if s.loading || s.idle {
            return;
        }
        let now = core::now();
        let want = tg.pos + if tg.paused { 0.0 } else { now - tg.at };
        let mut busy = false;
        // a seek or a pause takes a moment to show up in the status: don't send it twice
        if (p - want).abs() > 0.8 && (self.dur <= 0.0 || want < self.dur - 1.0) {
            if now - self.x.lt.seek_at > 1.2 {
                self.x.lt.seek_at = now;
                self.send(Cmd::Seek((want + 0.15).max(0.0)));
                self.pos = want;
                self.last_pos = want;
            }
            busy = true;
        }
        if s.paused != tg.paused {
            if now - self.x.lt.toggle_at > 1.2 {
                self.x.lt.toggle_at = now;
                self.send(Cmd::Pause(tg.paused));
                self.paused = tg.paused;
            }
            busy = true;
        }
        self.x.lt.target = if busy { Some(Target { pos: want, at: now, ..tg }) } else { None }; // in sync: stop correcting
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn codes() {
        let c = new_room_code();
        assert_eq!(c.len(), 9);
        assert_eq!(clean_room_code(&c), Some(c.clone()));
        assert_eq!(clean_room_code("k7p2 9qxm"), Some("K7P2-9QXM".into()));
        assert_eq!(clean_room_code("Listen with me on Audex! Open Audex → Together → Join, and enter the code K7P2-9QXM\nGet Audex (free): https://github.com/x/audex"), Some("K7P2-9QXM".into()));
        assert_eq!(clean_room_code("abc"), None);
        let t = Item { kind: "song".into(), id: "x".into(), title: "T".into(), ..Default::default() };
        assert_eq!(lt_track(&t), json!({"kind": "song", "id": "x", "title": "T"}));
    }

    /// Two rooms on the real relay: a message from one reaches the other.
    #[test]
    fn relay_live() {
        if std::env::var("AUDEX_NET").is_err() {
            return;
        }
        let code = new_room_code();
        let (tx, rx) = crossbeam_channel::unbounded();
        let a = Room::new(&code, |_| {}, |_| {});
        let _b = Room::new(&code, move |m| { let _ = tx.send(m); }, |_| {});
        std::thread::sleep(Duration::from_secs(3));
        a.send(json!({"t": "hello", "name": "Test", "host": true}));
        let m = rx.recv_timeout(Duration::from_secs(20)).expect("message through the relay");
        assert_eq!(m["t"], "hello");
        assert_eq!(m["from"].as_str(), Some(a.me.as_str()));
        a.close();
    }
}

#[cfg(test)]
mod python {
    use super::*;
    /// The Python app's own Room class and ours share a room both ways.
    #[test]
    fn with_python() {
        let Ok(code) = std::env::var("AUDEX_LT_CODE") else { return };
        let (tx, rx) = crossbeam_channel::unbounded();
        let r = Room::new(&code, move |m| { let _ = tx.send(m); }, |_| {});
        std::thread::sleep(Duration::from_secs(3));
        r.send(json!({"t": "hello", "name": "RustUser", "host": false}));
        let m = rx.recv_timeout(Duration::from_secs(25)).expect("state from python");
        eprintln!("RUST GOT {m}");
        assert_eq!(m["t"], "state");
        assert_eq!(Item::from_value(&m["track"]).unwrap().id, "abc");
        std::thread::sleep(Duration::from_secs(4)); // let ours go out
        r.close();
    }
}
