//! mpv plays the audio. Audex talks to it over its JSON IPC pipe; one engine thread owns the connection.

use crate::core::{self, log};
use crossbeam_channel::{Receiver, Sender};
use serde_json::{json, Value};
use std::io::{Read, Write};
use std::process::Child;
use std::time::{Duration, Instant};

pub const EQ_FREQS: [u32; 10] = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
pub const EQ_LABELS: [&str; 10] = ["32", "64", "125", "250", "500", "1K", "2K", "4K", "8K", "16K"];
pub const BASS_F: f64 = 105.0;
pub const BASS_Q: f64 = 0.7;
pub const TREBLE_F: f64 = 5500.0;
pub const TREBLE_Q: f64 = 0.7;

#[cfg(windows)]
type Conn = std::fs::File;
#[cfg(unix)]
type Conn = std::os::unix::net::UnixStream;

pub struct Mpv {
    proc: Child,
    conn: Conn,
    path: String,
    buf: Vec<u8>,
    rid: u64,
    pub last_error: Option<String>,
}

impl Mpv {
    pub fn start(name: &str, volume: i64) -> Result<Mpv, String> {
        let mpv = core::find_exe("mpv").ok_or_else(|| {
            if cfg!(windows) {
                "mpv.exe is missing: an antivirus may have quarantined it. Allow Audex in your antivirus and start \
                 it again."
                    .to_string()
            } else {
                "mpv was not found. Install mpv (https://mpv.io/installation/) and make sure it is on your PATH."
                    .to_string()
            }
        })?;
        let tag = format!("audex-{}{}", std::process::id(), name);
        let path = if cfg!(windows) {
            format!(r"\\.\pipe\{tag}")
        } else {
            std::env::temp_dir().join(format!("{tag}.sock")).to_string_lossy().into_owned()
        };
        let mut base: Vec<String> = [
            "--idle=yes", "--no-config", "--no-video", "--no-terminal", "--audio-display=no", "--ytdl=yes",
            "--ytdl-format=bestaudio/best", "--cache=yes", "--demuxer-max-bytes=6MiB", "--demuxer-max-back-bytes=2MiB",
            "--audio-client-name=Audex", "--title=Audex",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect();
        base.push(format!("--input-ipc-server={path}"));
        base.push(format!("--volume={volume}"));
        if let Ok(ao) = std::env::var("AUDEX_MPV_AO") {
            base.push(format!("--ao={ao}")); // tests / machines without a sound device
        }
        if name.is_empty() {
            base.push(format!("--log-file={}", core::data("mpv.log").display()));
        }
        if let Some(y) = core::find_exe("yt-dlp") {
            base.push(format!("--script-opts=ytdl_hook-ytdl_path={}", y.display()));
        }
        // media keys are handled by Audex itself; older mpv lacks the option, so retry without it
        for extra in [vec!["--media-controls=no".to_string()], vec![]] {
            let mut cmd = core::command(&mpv);
            cmd.args(&base).args(&extra);
            cmd.stdin(std::process::Stdio::null()).stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null());
            let mut proc = cmd.spawn().map_err(|e| format!("Could not start mpv: {e}"))?;
            core::end_with_app(&proc);
            match connect(&path, &mut proc) {
                Ok(conn) => {
                    return Ok(Mpv { proc, conn, path, buf: Vec::new(), rid: 0, last_error: None });
                }
                Err(e) => {
                    if proc.try_wait().ok().flatten().is_none() {
                        let _ = proc.kill();
                        return Err(e);
                    }
                    log(format!("mpv exited with {extra:?}, retrying without"));
                }
            }
        }
        Err("Could not start mpv.".into())
    }

    pub fn request(&mut self, command: Value) -> Result<Value, String> {
        self.rid += 1;
        let rid = self.rid;
        let line = json!({"command": command, "request_id": rid}).to_string() + "\n";
        self.conn.write_all(line.as_bytes()).map_err(|e| format!("mpv pipe: {e}"))?;
        let mut chunk = [0u8; 65536];
        loop {
            while let Some(i) = self.buf.iter().position(|&b| b == b'\n') {
                let line: Vec<u8> = self.buf.drain(..=i).collect();
                if let Ok(msg) = serde_json::from_slice::<Value>(&line) {
                    if msg.get("request_id").and_then(Value::as_u64) == Some(rid) {
                        let err = msg.get("error").and_then(Value::as_str).unwrap_or("").to_string();
                        let ok = err == "success";
                        self.last_error = Some(err);
                        return Ok(if ok { msg.get("data").cloned().unwrap_or(Value::Null) } else { Value::Null });
                    }
                }
            }
            let n = self.conn.read(&mut chunk).map_err(|e| format!("mpv pipe: {e}"))?;
            if n == 0 {
                return Err("mpv closed the connection".into());
            }
            self.buf.extend_from_slice(&chunk[..n]);
        }
    }

    pub fn cmd(&mut self, args: &[Value]) -> Result<Value, String> {
        self.request(Value::Array(args.to_vec()))
    }

    pub fn get(&mut self, prop: &str) -> Result<Value, String> {
        self.request(json!(["get_property", prop]))
    }

    pub fn ok(&self) -> bool {
        self.last_error.as_deref() == Some("success")
    }

    pub fn quit(&mut self) {
        let _ = self.request(json!(["quit"]));
        let t = Instant::now();
        while t.elapsed() < Duration::from_secs(2) {
            if self.proc.try_wait().ok().flatten().is_some() {
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = self.proc.kill();
        if cfg!(unix) {
            let _ = std::fs::remove_file(&self.path);
        }
    }
}

fn connect(path: &str, proc: &mut Child) -> Result<Conn, String> {
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        #[cfg(windows)]
        let r = std::fs::OpenOptions::new().read(true).write(true).open(path);
        #[cfg(unix)]
        let r = std::os::unix::net::UnixStream::connect(path);
        match r {
            Ok(c) => return Ok(c),
            Err(_) => {
                if Instant::now() > deadline || proc.try_wait().ok().flatten().is_some() {
                    return Err("Could not start / connect to mpv.".into());
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        }
    }
}

// ------------------------------------------------------------------------------------------- filters

pub fn eq_filter(s: &core::Settings) -> String {
    if !s.bool("eq_enabled") {
        return String::new();
    }
    let gains: Vec<f64> = s.get("eq_gains").as_array().map(|a| a.iter().filter_map(Value::as_f64).collect()).unwrap_or_default();
    let gains = if gains.len() == 10 { gains } else { vec![0.0; 10] };
    let (bass, treble, preamp, width) = (s.f64("eq_bass"), s.f64("eq_treble"), s.f64("eq_preamp"), s.get("eq_width").as_f64().unwrap_or(1.0));
    let (leveler, crossfeed) = (s.bool("eq_leveler"), s.bool("eq_crossfeed"));
    let gmax = gains.iter().cloned().fold(f64::MIN, f64::max);
    let low3 = gains[..3].iter().cloned().fold(f64::MIN, f64::max).max(0.0);
    let boost = 0f64.max(gmax).max(bass + low3 * 0.5).max(treble);
    let mut parts: Vec<String> = Vec::new();
    let pre = preamp - boost * 0.3;
    if pre.abs() >= 0.05 {
        parts.push(format!("volume={pre:.1}dB"));
    }
    if bass.abs() >= 0.05 {
        parts.push(format!("bass=g={bass:.1}:f={BASS_F}:width_type=q:w={BASS_Q}"));
    }
    for (f, g) in EQ_FREQS.iter().zip(&gains) {
        if g.abs() >= 0.05 {
            parts.push(format!("equalizer=f={f}:width_type=o:width=1:g={g:.1}"));
        }
    }
    if treble.abs() >= 0.05 {
        parts.push(format!("treble=g={treble:.1}:f={TREBLE_F}:width_type=q:w={TREBLE_Q}"));
    }
    if (width - 1.0).abs() >= 0.02 {
        parts.push(format!("extrastereo=m={width:.2}:c=0"));
    }
    if crossfeed {
        parts.push("crossfeed=strength=0.35:range=0.5".into());
    }
    if leveler {
        parts.push("dynaudnorm=f=200:g=11:p=0.9:m=8".into());
    }
    if !parts.is_empty() && (boost > 0.0 || preamp > 0.0 || width > 1.0 || leveler) {
        parts.push("alimiter=limit=0.97:attack=4:release=60:level=0".into());
    }
    if parts.is_empty() {
        String::new()
    } else {
        format!("@eq:lavfi=[{}]", parts.join(","))
    }
}

/// Real spectrum analyser: the 10 EQ bands of a mono copy, measured by astats (read back as metadata).
pub fn viz_filter() -> String {
    let outs: String = (0..10).map(|i| format!("[b{i}]")).collect();
    let bands: Vec<String> = EQ_FREQS.iter().enumerate().map(|(i, f)| format!("[b{i}]bandpass=f={f}:width_type=o:w=1[o{i}]")).collect();
    let ins: String = (0..10).map(|i| format!("[o{i}]")).collect();
    let g = format!(
        "aformat=channel_layouts=stereo,asplit=2[m][a];[a]pan=mono|c0=0.5*c0+0.5*c1,asplit=10{outs};{};[m]{ins}amerge=inputs=11,\
         astats=metadata=1:reset=1:measure_overall=none:measure_perchannel=RMS_level,pan=stereo|c0=c0|c1=c1",
        bands.join(";")
    );
    format!("@viz:lavfi=[{g}]")
}

pub fn karaoke_filter() -> &'static str {
    "@karaoke:lavfi=[aformat=channel_layouts=stereo,asplit=2[k0][k1];[k0]lowpass=f=160,lowpass=f=160[lo];\
     [k1]highpass=f=160,highpass=f=160,stereotools=mlev=0.02[hi];[lo][hi]amerge=inputs=2,pan=stereo|c0=c0+c2|c1=c1+c3]"
}

pub fn af_chain(s: &core::Settings, viz: bool) -> String {
    let mut parts = vec![];
    if s.bool("karaoke") {
        parts.push(karaoke_filter().to_string());
    }
    parts.push(eq_filter(s));
    if viz && s.get("visualizer").as_bool().unwrap_or(true) {
        parts.push(viz_filter());
    }
    parts.into_iter().filter(|p| !p.is_empty()).collect::<Vec<_>>().join(",")
}

pub fn parse_viz(md: &Value) -> Option<Vec<f32>> {
    let m = md.as_object()?;
    let mut out = Vec::with_capacity(10);
    for ch in 3..13 {
        let v = m.get(&format!("lavfi.astats.{ch}.RMS_level"))?;
        let x = v.as_str().and_then(|s| s.parse::<f32>().ok()).or_else(|| v.as_f64().map(|f| f as f32)).unwrap_or(-100.0);
        out.push(x.max(-100.0));
    }
    Some(out)
}

// ------------------------------------------------------------------------------------------- engine

pub enum Cmd {
    Load { url: String, ua: String, direct: bool },
    Toggle,
    Pause(bool),
    Seek(f64),
    Volume(f64),
    Mute(bool),
    Af(String),
    Stop,
    Viz(bool),
    Quit,
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Status {
    pub pos: Option<f64>,
    pub dur: Option<f64>,
    pub paused: bool,
    pub idle: bool,
    pub buffering: bool,
    pub loading: bool,
    pub channels: Option<i64>,
}

pub enum Event {
    Status(Status),
    Viz(Vec<f32>),
    Ended(&'static str),
    Fatal(String),
}

pub struct Engine {
    pub tx: Sender<Cmd>,
}

impl Engine {
    pub fn start(mpv: Mpv, out: Sender<Event>, wake: impl Fn() + Send + 'static) -> Engine {
        let (tx, rx) = crossbeam_channel::unbounded();
        std::thread::Builder::new().name("engine".into()).spawn(move || run(mpv, rx, out, wake)).unwrap();
        Engine { tx }
    }
    pub fn send(&self, c: Cmd) {
        let _ = self.tx.send(c);
    }
}

fn run(mut m: Mpv, rx: Receiver<Cmd>, out: Sender<Event>, wake: impl Fn()) {
    let mut state = "idle";
    let mut t0 = Instant::now();
    let mut direct = false;
    let mut heard = false;
    let mut viz = false;
    let mut last_status = Instant::now() - Duration::from_secs(1);
    let mut last_sent: Option<Status> = None;
    let _ = m.request(json!(["disable_event", "all"]));
    let res: Result<(), String> = (|| loop {
        let timeout = Duration::from_millis(if viz { 33 } else { 500 });
        let mut cmds = vec![];
        match rx.recv_timeout(timeout) {
            Ok(c) => {
                cmds.push(c);
                while let Ok(c) = rx.try_recv() {
                    cmds.push(c);
                }
            }
            Err(crossbeam_channel::RecvTimeoutError::Timeout) => {}
            Err(_) => return Ok(()),
        }
        for c in cmds {
            match c {
                Cmd::Load { url, ua, direct: d } => {
                    if d {
                        let mut opts = "ytdl=no".to_string();
                        if !ua.is_empty() {
                            opts += &format!(",user-agent=%{}%{}", ua.len(), ua);
                        }
                        m.request(json!(["loadfile", url, "replace", -1, opts]))?;
                        if !m.ok() {
                            m.request(json!(["loadfile", url, "replace"]))?;
                        }
                    } else {
                        m.request(json!(["loadfile", url, "replace"]))?;
                    }
                    m.request(json!(["set_property", "pause", false]))?;
                    state = "loading";
                    t0 = Instant::now();
                    direct = d;
                    heard = false;
                }
                Cmd::Toggle => {
                    m.request(json!(["cycle", "pause"]))?;
                }
                Cmd::Pause(p) => {
                    m.request(json!(["set_property", "pause", p]))?;
                }
                Cmd::Seek(s) => {
                    m.request(json!(["seek", s, "absolute"]))?;
                }
                Cmd::Volume(v) => {
                    m.request(json!(["set_property", "volume", v]))?;
                }
                Cmd::Mute(b) => {
                    m.request(json!(["set_property", "mute", b]))?;
                }
                Cmd::Af(a) => {
                    m.request(json!(["set_property", "af", a]))?;
                    if !m.ok() {
                        log(format!("audio filter rejected: {:?}", m.last_error));
                    }
                }
                Cmd::Stop => {
                    m.request(json!(["stop"]))?;
                    state = "idle";
                }
                Cmd::Viz(v) => viz = v,
                Cmd::Quit => {
                    m.quit();
                    return Ok(());
                }
            }
        }
        if viz {
            if let Some(lv) = parse_viz(&m.get("af-metadata/viz")?) {
                let _ = out.send(Event::Viz(lv));
                wake();
            }
        }
        if last_status.elapsed() < Duration::from_millis(400) {
            continue;
        }
        last_status = Instant::now();
        let idle = m.get("idle-active")?.as_bool().unwrap_or(true);
        if state == "loading" {
            if !idle {
                state = "playing";
            } else if direct && t0.elapsed() > Duration::from_millis(2500) {
                state = "idle";
                let _ = out.send(Event::Ended("failed-direct"));
            } else if t0.elapsed() > Duration::from_secs(30) {
                state = "idle";
                let _ = out.send(Event::Ended("failed"));
            }
        }
        let pos = m.get("time-pos")?.as_f64();
        if pos.unwrap_or(0.0) > 0.3 && !idle {
            heard = true;
        }
        if state == "playing" && idle {
            state = "idle";
            let _ = out.send(Event::Ended(if heard { "eof" } else if direct { "failed-direct" } else { "failed" }));
        }
        let st = Status {
            pos,
            dur: m.get("duration")?.as_f64(),
            paused: m.get("pause")?.as_bool().unwrap_or(false),
            idle,
            buffering: m.get("paused-for-cache")?.as_bool().unwrap_or(false),
            channels: if idle { None } else { m.get("audio-params/channel-count")?.as_i64() },
            loading: state == "loading" || (!idle && pos.is_none()),
        };
        // only wake the window when something changed (an idle window then costs no CPU)
        if last_sent.as_ref() != Some(&st) {
            last_sent = Some(st.clone());
            let _ = out.send(Event::Status(st));
            wake();
        }
    })();
    if let Err(e) = res {
        let _ = out.send(Event::Fatal(format!("Lost connection to mpv: {e}")));
        wake();
    }
}

// ------------------------------------------------------------------------------------------- crossfade

/// Crossfade helper: a second mpv that takes over the *end* of the song that's finishing and fades it out,
/// while the main player starts the next song. It loads the stream paused exactly at the hand-over point,
/// so the switch is seamless; then `go()` unpauses it and the fade runs on its own thread.
pub struct Ghost {
    pub vid: String,
    pub at: f64,
    pub gen: u64,
    ready: std::sync::Arc<std::sync::atomic::AtomicBool>,
    started: std::sync::Arc<std::sync::atomic::AtomicBool>,
    dead: std::sync::Arc<std::sync::atomic::AtomicBool>,
}

impl Ghost {
    #[allow(clippy::too_many_arguments)]
    pub fn spawn(url: String, ua: String, at: f64, vol: f64, secs: f64, af: String, vid: String, gen: u64) -> Ghost {
        use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
        use std::sync::Arc;
        let (ready, started, dead) = (Arc::new(AtomicBool::new(false)), Arc::new(AtomicBool::new(false)), Arc::new(AtomicBool::new(false)));
        let (r, s, d) = (ready.clone(), started.clone(), dead.clone());
        std::thread::Builder::new().name("crossfade".into()).spawn(move || {
            let mut mpv = None;
            let res: Result<(), String> = (|| {
                let m = mpv.insert(Mpv::start("-xf", vol.round() as i64)?);
                m.request(json!(["set_property", "pause", true]))?;
                if !af.is_empty() {
                    m.request(json!(["set_property", "af", af]))?;
                }
                let mut opts = format!("start={at:.2},ytdl=no");
                if !ua.is_empty() {
                    opts += &format!(",user-agent=%{}%{}", ua.len(), ua);
                }
                m.request(json!(["loadfile", url, "replace", -1, opts]))?;
                if !m.ok() {
                    m.request(json!(["set_property", "start", format!("{at:.2}")]))?;
                    m.request(json!(["loadfile", url, "replace"]))?;
                }
                let t0 = Instant::now();
                while !d.load(SeqCst) && t0.elapsed() < Duration::from_secs(15) {
                    let p = m.get("time-pos")?.as_f64();
                    if p.is_some_and(|p| (p - at).abs() < 1.0) && !m.get("seeking")?.as_bool().unwrap_or(false) {
                        r.store(true, SeqCst);
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(50));
                }
                if !r.load(SeqCst) {
                    return Ok(());
                }
                while !d.load(SeqCst) && !s.load(SeqCst) {
                    std::thread::sleep(Duration::from_millis(10));
                }
                if d.load(SeqCst) {
                    return Ok(());
                }
                m.request(json!(["set_property", "pause", false]))?;
                let t0 = Instant::now();
                while !d.load(SeqCst) {
                    let k = t0.elapsed().as_secs_f64() / secs.max(0.5);
                    if k >= 1.0 {
                        break;
                    }
                    m.request(json!(["set_property", "volume", (vol * (k * std::f64::consts::FRAC_PI_2).cos() * 10.0).round() / 10.0]))?;
                    std::thread::sleep(Duration::from_millis(50));
                }
                Ok(())
            })();
            if let Err(e) = res {
                log(format!("crossfade helper failed: {e}"));
            }
            d.store(true, SeqCst);
            if let Some(mut m) = mpv {
                m.quit();
            }
        }).ok();
        Ghost { vid, at, gen, ready, started, dead }
    }

    pub fn go(&self) {
        self.started.store(true, std::sync::atomic::Ordering::SeqCst);
    }
    pub fn stop(&self) {
        self.dead.store(true, std::sync::atomic::Ordering::SeqCst);
    }
    pub fn is_ready(&self) -> bool {
        self.ready.load(std::sync::atomic::Ordering::SeqCst)
    }
    pub fn is_started(&self) -> bool {
        self.started.load(std::sync::atomic::Ordering::SeqCst)
    }
    pub fn is_dead(&self) -> bool {
        self.dead.load(std::sync::atomic::Ordering::SeqCst)
    }
}

/// Where a song's sound really ends: the start of its fade-out tail / closing silence (None = at the end).
/// Scans the last 30 s with ffmpeg's silencedetect inside mpv, as fast as it can (about a second).
pub fn sound_end(url: &str, ua: &str, dur: f64) -> Option<f64> {
    let mpv = core::find_exe("mpv")?;
    if dur <= 0.0 {
        return None;
    }
    let logf = std::env::temp_dir().join(format!("audex-tail-{}-{:?}.log", std::process::id(), std::thread::current().id()));
    let mut c = core::command(&mpv);
    c.args(["--no-config", "--ao=null", "--ao-null-untimed", "--no-video", "--ytdl=no", "--audio-display=no"])
        .arg(format!("--start={:.1}", (dur - 30.0).max(0.0)))
        .arg(format!("--log-file={}", logf.display()))
        .args(["--af=lavfi=[silencedetect=n=-32dB:d=0.6]", "--msg-level=all=no,ffmpeg=v", "--terminal=yes"]);
    if !ua.is_empty() {
        c.arg(format!("--user-agent={ua}"));
    }
    c.arg(url).stdin(std::process::Stdio::null());
    let r = crate::resolve::run_with_timeout(c, 25);
    let mut text = String::new();
    match r {
        Ok((_, o, e)) => {
            text += &String::from_utf8_lossy(&o);
            text += &String::from_utf8_lossy(&e);
        }
        Err(e) => {
            log(format!("crossfade: couldn't scan the song's ending: {e}"));
            let _ = std::fs::remove_file(&logf);
            return None;
        }
    }
    text += &std::fs::read_to_string(&logf).unwrap_or_default();
    let _ = std::fs::remove_file(&logf);
    silence_end(&text, dur)
}

pub fn silence_end(text: &str, dur: f64) -> Option<f64> {
    static RE: once_cell::sync::Lazy<regex::Regex> =
        once_cell::sync::Lazy::new(|| regex::Regex::new(r"silence_(start|end): (-?[\d.]+)").unwrap());
    let mut end = None;
    for c in RE.captures_iter(text) {
        let Ok(t) = c[2].parse::<f64>() else { continue };
        if &c[1] == "start" {
            end = Some(t);
        } else if t < dur - 0.8 {
            end = None; // the quiet part ended: the music came back, so that wasn't the ending
        }
    }
    end.filter(|e| dur - 25.0 <= *e && *e < dur - 0.3)
}

#[cfg(test)]
mod xf_tests {
    #[test]
    fn silence() {
        let t = "[ffmpeg] silencedetect: silence_start: 150.2\n[ffmpeg] silence_end: 151.0\n[ffmpeg] silence_start: 176.5\n";
        assert_eq!(super::silence_end(t, 180.0), Some(176.5));
        assert_eq!(super::silence_end("", 180.0), None);
        assert_eq!(super::silence_end("silence_start: 179.9", 180.0), None);
    }
}

#[cfg(test)]
mod xf_live {
    #[test]
    fn scan_file() {
        let Ok(f) = std::env::var("AUDEX_TAIL") else { return };
        let e = super::sound_end(&f, "", 180.0);
        eprintln!("end = {e:?}");
        assert!(e.is_some_and(|e| (e - 170.0).abs() < 1.0));
        let g = super::Ghost::spawn(f, String::new(), 160.0, 50.0, 2.0, String::new(), "x".into(), 1);
        let t = std::time::Instant::now();
        while !g.is_ready() && t.elapsed().as_secs() < 8 {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        eprintln!("ready after {:?}", t.elapsed());
        assert!(g.is_ready());
        g.go();
        let t = std::time::Instant::now();
        while !g.is_dead() && t.elapsed().as_secs() < 8 {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        eprintln!("faded out after {:?}", t.elapsed());
        assert!(g.is_dead());
    }
}
