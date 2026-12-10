//! Crossfade: a helper mpv takes over the end of the song that's finishing and fades it out while the main
//! player starts the next one and fades it in. The real end of the sound (before a silent tail) is scanned
//! a minute ahead, so the fade starts where the music does end.

use super::App;
use crate::core::{self, log};
use crate::mpv::{self, Cmd, Ghost, Status};
use parking_lot::Mutex;
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;

#[derive(Default)]
pub(crate) struct Cf {
    ghost: Option<Ghost>,
    gen: u64,
    ends: Arc<Mutex<HashMap<String, Option<f64>>>>,
    done: Option<(String, isize)>,
    /// fading the next song in: when the hand-over happened, and when that song really started
    cf_in: Option<f64>,
    cf_t0: Option<f64>,
    /// last reported position and when, to extrapolate between status updates
    pos_at: (f64, f64),
    runs: bool,
}

impl App {
    fn cf_next_index(&mut self) -> Option<usize> {
        if self.queue.is_empty() || self.s.str("repeat") == "one" || self.sleep_eos || self.lt_follower() {
            return None;
        }
        if self.s.bool("shuffle") && self.queue.len() > 1 {
            return self.upcoming().first().copied();
        }
        if ((self.index + 1) as usize) < self.queue.len() {
            return Some((self.index + 1) as usize);
        }
        if self.s.str("repeat") == "all" {
            return Some(0);
        }
        if self.s.bool("autoplay") {
            self.fetch_radio(); // the radio arrives before the fade starts, most of the time
        }
        None
    }

    fn cf_est_pos(&self) -> f64 {
        let (p, t) = self.x.cf.pos_at;
        if self.x.cf.runs { p + (core::now() - t) } else { p }
    }

    /// Called with every status update: get the crossfade ready ~7 s before it starts.
    pub(super) fn cf_status(&mut self, st: &Status) {
        let now = core::now();
        if let Some(p) = st.pos {
            self.x.cf.pos_at = (p, now);
        }
        self.x.cf.runs = !(st.paused || st.idle || st.buffering || st.loading) && st.pos.is_some();
        if self.x.cf.cf_in.is_some() && self.x.cf.cf_t0.is_none() && st.pos.is_some_and(|p| p < 3.0) && !st.idle && !st.loading
            && now - self.x.cf.cf_in.unwrap_or(now) > 0.15 {
            self.x.cf.cf_t0 = Some(now - st.pos.unwrap_or(0.0));
        }
        let cf = self.s.f64("crossfade");
        if self.x.cf.ghost.as_ref().is_some_and(|g| g.is_dead() && !g.is_started()) {
            self.x.cf.ghost = None;
        }
        let drop_waiting = |a: &mut App| {
            if a.x.cf.ghost.as_ref().is_some_and(|g| !g.is_started()) {
                if let Some(g) = a.x.cf.ghost.take() {
                    g.stop();
                }
            }
        };
        let Some(pos) = st.pos else { return drop_waiting(self) };
        if cf <= 0.0 || self.fade_step.is_some() || st.paused || st.idle || st.buffering || self.dur <= 0.0 {
            return drop_waiting(self);
        }
        let Some(cur) = self.current().cloned() else { return };
        let dur = self.dur;
        if dur < 30f64.max(cf * 3.0) {
            return;
        }
        let ends = self.x.cf.ends.clone();
        let known = ends.lock().contains_key(&cur.id);
        if !known && pos >= dur - 60.0 {
            ends.lock().insert(cur.id.clone(), None); // scanning
            if let Some(res) = self.res.get(&cur.id) {
                let vid = cur.id.clone();
                std::thread::spawn(move || {
                    let e = mpv::sound_end(&res.url, &res.ua, dur);
                    match e {
                        Some(e) => log(format!("crossfade: {vid} sound ends at {e:.1}s of {dur:.1}s")),
                        None => log(format!("crossfade: {vid} plays to the end ({dur:.1}s)")),
                    }
                    ends.lock().insert(vid, e);
                });
            }
        }
        let end = self.x.cf.ends.lock().get(&cur.id).copied().flatten().unwrap_or(dur);
        let at = if self.x.cf.ghost.is_none() && end < dur { (pos + 2.5).max(end - cf) } else { end - cf };
        if let Some(g) = &self.x.cf.ghost {
            if !g.is_started() && (g.vid != cur.id || pos > g.at + 0.5 || pos < g.at - 12.0) {
                g.stop(); // skipped / seeked away
                self.x.cf.ghost = None;
            }
            return;
        }
        if !(at - 7.0 <= pos && pos < at - 2.0) || self.x.cf.done == Some((cur.id.clone(), self.index)) {
            return;
        }
        let nxt = self.cf_next_index();
        let res = self.res.get(&cur.id);
        let (Some(nxt), Some(res)) = (nxt, res) else { return };
        let nid = self.queue[nxt].id.clone();
        if self.res.get(&nid).is_none() {
            self.res.resolve(&nid, 1, None);
            return;
        }
        self.x.cf.done = Some((cur.id.clone(), self.index));
        let vol = if self.muted { 0.0 } else { self.s.f64("volume") };
        self.x.cf.gen += 1;
        let gen = self.x.cf.gen;
        self.x.cf.ghost = Some(Ghost::spawn(res.url, res.ua, at, vol, cf, mpv::af_chain(&self.s, false), cur.id.clone(), gen));
        log(format!("crossfade: ready for {} at {at:.1}s ({cf:.0}s fade)", cur.id));
        // hand over at the exact moment the main player reaches `at`
        let Some(me) = self.x.me.clone() else { return };
        let vid = cur.id.clone();
        std::thread::spawn(move || loop {
            let Some(a) = me.upgrade() else { return };
            let wait = {
                let mut a = a.lock();
                if a.x.cf.ghost.as_ref().is_none_or(|g| g.gen != gen || g.is_dead()) {
                    return;
                }
                if a.current().is_none_or(|t| t.id != vid) {
                    if let Some(g) = a.x.cf.ghost.take() {
                        g.stop();
                    }
                    return;
                }
                let left = at - a.cf_est_pos();
                if left > 0.06 {
                    ((left - 0.03) * 1000.0).clamp(10.0, 250.0) as u64
                } else {
                    a.cf_handover();
                    return;
                }
            };
            drop(a);
            std::thread::sleep(Duration::from_millis(wait));
        });
    }

    fn cf_handover(&mut self) {
        let Some(g) = self.x.cf.ghost.take() else { return };
        if !g.is_ready() || !self.x.cf.runs {
            log("crossfade: helper not ready in time, the song ends normally");
            g.stop();
            return;
        }
        g.go();
        self.x.cf.cf_in = Some(core::now());
        self.x.cf.cf_t0 = None;
        self.send(Cmd::Volume(0.0));
        self.next(true);
        self.ctx.request_repaint_of(egui::ViewportId::ROOT);
        // fade the next song in on the main player, timed by its own position (so a slow start is fine)
        let Some(me) = self.x.me.clone() else { return };
        std::thread::spawn(move || loop {
            std::thread::sleep(Duration::from_millis(60));
            let Some(a) = me.upgrade() else { return };
            let mut a = a.lock();
            let Some(cf_in) = a.x.cf.cf_in else { return };
            let cf = { let c = a.s.f64("crossfade"); if c > 0.0 { c } else { 1.0 } } * 0.6; // the next song comes up quicker
            let target = a.s.f64("volume");
            if a.fade_step.is_some() {
                a.x.cf.cf_in = None; // the sleep timer owns the volume now
                return;
            }
            let now = core::now();
            let pos = a.x.cf.cf_t0.map_or(0.0, |t| now - t);
            if now - cf_in > cf + 20.0 || pos >= cf {
                a.x.cf.cf_in = None;
                a.send(Cmd::Volume(target));
                return;
            }
            let v = target * ((pos / cf).clamp(0.0, 1.0) * std::f64::consts::FRAC_PI_2).sin();
            a.send(Cmd::Volume((v * 10.0).round() / 10.0));
        });
    }

    /// Stop any crossfade in progress (quitting, or the user took over).
    pub(super) fn cf_stop(&mut self) {
        if let Some(g) = self.x.cf.ghost.take() {
            g.stop();
        }
    }
}
