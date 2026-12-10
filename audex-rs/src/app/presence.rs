//! Discord "Listening to" card: what's playing, with a link to the song.

use super::App;
use crate::core::{self, GITHUB_URL};
use crate::discord::{self, Rpc};
use serde_json::{json, Value};

#[derive(Default)]
pub(crate) struct Presence {
    rpc: Option<Rpc>,
    /// (song id, start time, has timestamps) of what Discord shows
    last: Option<(String, f64, bool, Value)>,
    quiet: f64,
    next: f64,
}

fn clip(x: &str, n: usize) -> String {
    let x = x.trim();
    let mut s: String = if x.chars().count() <= n { x.to_string() } else { x.chars().take(n - 1).collect::<String>() + "…" };
    while s.chars().count() < 2 {
        s.push(' ');
    }
    s
}

impl App {
    fn rpc_id(&self) -> String {
        let id = self.s.str("discord_app_id");
        if id.trim().is_empty() { discord::DISCORD_APP_ID.to_string() } else { id.trim().to_string() }
    }

    pub(super) fn rpc_setup(&mut self) {
        let on = self.s.get("discord_rpc").as_bool().unwrap_or(true) && !self.rpc_id().is_empty();
        if on && self.x.rpc.rpc.is_none() {
            self.x.rpc.rpc = Some(Rpc::start(self.rpc_id()));
            self.x.rpc.last = None;
            self.x.rpc.next = core::now() + 1.5;
        } else if !on {
            if let Some(r) = self.x.rpc.rpc.take() {
                r.close();
            }
        }
    }

    pub(super) fn rpc_close(&mut self) {
        if let Some(r) = self.x.rpc.rpc.take() {
            r.close();
            std::thread::sleep(std::time::Duration::from_millis(150));
        }
    }

    fn rpc_activity(&mut self) -> Option<(String, f64, bool, Value)> {
        let t = self.current()?.clone();
        let now = core::now();
        let playing = !self.paused && !self.idle;
        if !playing {
            // paused clears it (like Spotify); short gaps while the next song loads don't
            let last = self.x.rpc.last.clone();
            if now - self.x.rpc.quiet > 4.0 || last.as_ref().is_none_or(|l| l.0 != t.id) {
                return None;
            }
            return last;
        }
        self.x.rpc.quiet = now;
        let dur = if self.dur > 0.0 { self.dur } else { core::secs(&t.dur) };
        let start = now - self.pos.max(0.0);
        let (song, artist) = discord::clean_track_text(&t.title, &t.artist);
        let mut thumb = t.thumb.as_deref().map(|u| crate::images::sized(u, 512)).unwrap_or_default();
        if !thumb.starts_with("https://") || thumb.len() > 250 {
            thumb = format!("https://i.ytimg.com/vi/{}/hqdefault.jpg", t.id);
        }
        let mut act = json!({
            "type": 2, "status_display_type": 2,   // "Listening to <song title>" in the member list
            "details": clip(&song, 128),
            "state": clip(if artist.is_empty() { "YouTube Music" } else { &artist }, 128),
            "assets": {"large_image": thumb},
            "buttons": [{"label": "Listen on YouTube Music", "url": format!("https://music.youtube.com/watch?v={}", t.id)},
                        {"label": "Get Audex (free)", "url": GITHUB_URL}],
        });
        let album = t.album.trim();
        if !album.is_empty() && album.to_lowercase() != song.to_lowercase() && album.to_lowercase() != t.title.to_lowercase() {
            act["assets"]["large_text"] = json!(clip(album, 128)); // third line: only when it adds something
        }
        if dur > 0.0 {
            act["timestamps"] = json!({"start": (start * 1000.0) as i64, "end": ((start + dur) * 1000.0) as i64});
        }
        Some((t.id.clone(), start, dur > 0.0, act))
    }

    /// Once a second: tell Discord when the song, its position (seeks) or its length changed.
    pub(super) fn rpc_tick(&mut self) {
        if self.x.rpc.rpc.is_none() || core::now() < self.x.rpc.next {
            return;
        }
        self.x.rpc.next = core::now() + 1.0;
        let act = self.rpc_activity();
        let last = &self.x.rpc.last;
        let changed = match (&act, last) {
            (None, None) => false,
            (Some(a), Some(l)) => a.0 != l.0 || (a.1 - l.1).abs() > 2.5 || a.2 != l.2,
            _ => true,
        };
        if changed {
            if let Some(r) = &self.x.rpc.rpc {
                r.set(act.as_ref().map(|a| a.3.clone()));
            }
            self.x.rpc.last = act;
        }
    }
}
