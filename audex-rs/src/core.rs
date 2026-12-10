//! Paths, logging, settings and other small things every part of Audex uses.
//! Everything lives in the same folder as the Python version used (settings, sign-in, history, plays), so the
//! Rust build picks up exactly where the old one left off.

use once_cell::sync::Lazy;
use parking_lot::Mutex;
use serde_json::{json, Map, Value};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub const APP: &str = "Audex";
pub const GITHUB_REPO: &str = "elpedro-real/audex";
pub const GITHUB_URL: &str = "https://github.com/elpedro-real/audex";
pub const INSTANCE_PORT: u16 = 47813;
pub const VERSION_START: i64 = 59;
pub const BROWSER_UA: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) \
                              Chrome/131.0 Safari/537.36";

pub fn build_number() -> i64 {
    option_env!("AUDEX_BUILD").and_then(|s| s.trim().parse().ok()).unwrap_or(0)
}

pub fn version_name(build: i64) -> String {
    if build == 0 {
        "dev".into()
    } else if build >= VERSION_START {
        format!("v1.{}", build - VERSION_START)
    } else {
        format!("v0.{build}")
    }
}

pub static DATA_DIR: Lazy<PathBuf> = Lazy::new(|| {
    let base = if cfg!(windows) {
        std::env::var_os("APPDATA").map(PathBuf::from).unwrap_or_else(home).join(APP)
    } else if cfg!(target_os = "macos") {
        home().join("Library/Application Support").join(APP)
    } else {
        std::env::var_os("XDG_CONFIG_HOME").map(PathBuf::from).unwrap_or_else(|| home().join(".config")).join("audex")
    };
    if fs::create_dir_all(&base).is_ok() {
        base
    } else {
        let t = std::env::temp_dir().join(APP);
        let _ = fs::create_dir_all(&t);
        t
    }
});

fn home() -> PathBuf {
    std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(PathBuf::from).unwrap_or_else(|| ".".into())
}

pub fn data(name: &str) -> PathBuf {
    DATA_DIR.join(name)
}

/// Where mpv.exe / yt-dlp.exe are unpacked (the same place the Python build used).
pub static TOOLS_DIR: Lazy<PathBuf> = Lazy::new(|| {
    if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA").map(PathBuf::from).unwrap_or_else(|| DATA_DIR.clone()).join(APP).join("bin")
    } else {
        DATA_DIR.join("bin")
    }
});

pub static HERE: Lazy<PathBuf> = Lazy::new(|| {
    std::env::current_exe().ok().and_then(|p| p.parent().map(Path::to_path_buf)).unwrap_or_else(|| ".".into())
});

static LOG_LOCK: Lazy<Mutex<()>> = Lazy::new(|| Mutex::new(()));

pub fn log_file() -> PathBuf {
    data("audex.log")
}

pub fn log(msg: impl AsRef<str>) {
    let _g = LOG_LOCK.lock();
    if let Ok(mut f) = fs::OpenOptions::new().create(true).append(true).open(log_file()) {
        let t = chrono::Local::now().format("%H:%M:%S");
        let _ = writeln!(f, "{t} {}", msg.as_ref().trim_end());
    }
}

pub fn now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or(Duration::ZERO).as_secs_f64()
}

pub fn find_exe(name: &str) -> Option<PathBuf> {
    let exe = if cfg!(windows) { format!("{name}.exe") } else { name.to_string() };
    let mut cands = vec![HERE.join(&exe), TOOLS_DIR.join(&exe), HERE.join(name).join(&exe)];
    if let Some(paths) = std::env::var_os("PATH") {
        for p in std::env::split_paths(&paths) {
            cands.push(p.join(&exe));
        }
    }
    cands.into_iter().find(|c| c.is_file())
}

/// Windows ends this child process the moment Audex exits, however it exits (a job object that
/// kills what's in it when its last handle closes, which is when this process goes away).
pub fn end_with_app(child: &std::process::Child) {
    #[cfg(windows)]
    unsafe {
        use std::os::windows::io::AsRawHandle;
        use windows_sys::Win32::System::JobObjects::*;
        static JOB: Lazy<isize> = Lazy::new(|| unsafe {
            let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if job.is_null() {
                return 0;
            }
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(job, JobObjectExtendedLimitInformation, &info as *const _ as *const _,
                                    std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32);
            job as isize
        });
        if *JOB != 0 {
            AssignProcessToJobObject(*JOB as _, child.as_raw_handle() as _);
        }
    }
    let _ = child;
}

/// Commands without a console window popping up on Windows.
pub fn command(prog: impl AsRef<std::ffi::OsStr>) -> std::process::Command {
    #[allow(unused_mut)]
    let mut c = std::process::Command::new(prog);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    c
}

/// The single exe carries mpv + yt-dlp inside; unpack them once (or when they changed).
pub fn unpack_tools() {
    static ZIP: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/tools.zip"));
    if ZIP.is_empty() {
        return;
    }
    let res = (|| -> Result<(), Box<dyn std::error::Error>> {
        let mut z = zip::ZipArchive::new(std::io::Cursor::new(ZIP))?;
        let mut stamp = String::new();
        std::io::Read::read_to_string(&mut z.by_name("stamp.txt")?, &mut stamp)?;
        let have = fs::read_to_string(TOOLS_DIR.join("stamp.txt")).unwrap_or_default();
        let names: Vec<String> = z.file_names().filter(|n| *n != "stamp.txt").map(String::from).collect();
        if have == stamp && names.iter().all(|n| TOOLS_DIR.join(n).is_file()) {
            return Ok(());
        }
        log(format!("unpacking tools to {}", TOOLS_DIR.display()));
        fs::create_dir_all(&*TOOLS_DIR)?;
        if cfg!(windows) {
            let _ = command("taskkill").args(["/f", "/im", "mpv.exe"]).output();
        }
        for n in names {
            let tmp = TOOLS_DIR.join(format!("{n}.new"));
            {
                let mut fi = z.by_name(&n)?;
                let mut fo = fs::File::create(&tmp)?;
                std::io::copy(&mut fi, &mut fo)?;
            }
            for _ in 0..20 {
                if fs::rename(&tmp, TOOLS_DIR.join(&n)).is_ok() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(250));
            }
        }
        fs::write(TOOLS_DIR.join("stamp.txt"), stamp)?;
        Ok(())
    })();
    if let Err(e) = res {
        log(format!("unpacking tools failed: {e}"));
    }
}

// ------------------------------------------------------------------------------------------- settings

pub const OVERLAY_SIZES: [(&str, f32); 4] = [("Small", 0.82), ("Medium", 1.0), ("Large", 1.25), ("Huge", 1.55)];

fn defaults() -> Value {
    json!({"volume": 70, "eq_enabled": false, "eq_gains": [0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],
        "eq_preset": "Flat", "saved": [], "eq_bass": 0.0, "eq_treble": 0.0, "eq_preamp": 0.0, "eq_width": 1.0,
        "eq_leveler": false, "eq_crossfeed": false, "eq_custom": {}, "theme": "Graphite", "visualizer": true,
        "overlay_on": false, "overlay_alpha": 0.94, "overlay_pos": null, "start_page": "home",
        "overlay_lyrics": true, "history": [], "chill_view": "cover", "chill_idle": 0, "awake_playing": false,
        "clock_24h": true, "notify_track": false, "sidebar_small": false, "layout": "Classic", "panel_on": false,
        "lyr_offsets": {}, "overlay_size": "Medium", "overlay_w": null, "overlay_h": null, "taskbar_on": false,
        "taskbar_side": "right", "discord_rpc": true, "discord_app_id": "", "download_dir": null, "crossfade": 6,
        "karaoke": false, "auto_update": true, "shuffle": false, "repeat": "off", "autoplay": true,
        "close_to_tray": true, "tray_notified": false, "geometry": null})
}

/// The settings file, shared with the Python build: unknown keys are kept as they are.
#[derive(Clone)]
pub struct Settings {
    pub v: Map<String, Value>,
}

impl Settings {
    pub fn load() -> Self {
        let mut v = match defaults() {
            Value::Object(m) => m,
            _ => unreachable!(),
        };
        if let Ok(txt) = fs::read_to_string(data("settings.json")) {
            if let Ok(Value::Object(m)) = serde_json::from_str::<Value>(&txt) {
                for (k, x) in m {
                    v.insert(k, x);
                }
            }
        }
        let mut s = Settings { v };
        s.sanitize();
        s
    }

    fn sanitize(&mut self) {
        let g: Vec<f64> = self.v.get("eq_gains").and_then(Value::as_array).map(|a| {
            a.iter().filter_map(Value::as_f64).map(|x| x.clamp(-15.0, 15.0)).collect()
        }).unwrap_or_default();
        self.v.insert("eq_gains".into(), json!(if g.len() == 10 { g } else { vec![0.0; 10] }));
        for (k, lo, hi, d) in [("eq_bass", 0.0, 15.0, 0.0), ("eq_treble", -12.0, 12.0, 0.0), ("eq_preamp", -12.0, 12.0, 0.0),
                               ("eq_width", 0.0, 2.5, 1.0), ("overlay_alpha", 0.4, 1.0, 0.94)] {
            let x = self.v.get(k).and_then(Value::as_f64).unwrap_or(d).clamp(lo, hi);
            self.v.insert(k.into(), json!(x));
        }
        for k in ["eq_custom", "lyr_offsets"] {
            if !self.v.get(k).map(Value::is_object).unwrap_or(false) {
                self.v.insert(k.into(), json!({}));
            }
        }
        if !OVERLAY_SIZES.iter().any(|(n, _)| Some(*n) == self.v.get("overlay_size").and_then(Value::as_str)) {
            self.v.insert("overlay_size".into(), json!("Medium"));
        }
        for k in ["saved", "history"] {
            let keep: Vec<Value> = self.v.get(k).and_then(Value::as_array).map(|a| {
                a.iter().filter(|x| x.get("id").and_then(Value::as_str).is_some()).cloned().collect()
            }).unwrap_or_default();
            self.v.insert(k.into(), Value::Array(keep));
        }
        if !matches!(self.str("repeat").as_str(), "off" | "all" | "one") {
            self.set("repeat", json!("off"));
        }
        if !matches!(self.str("start_page").as_str(), "home" | "now") {
            self.set("start_page", json!("home"));
        }
        if !self.bool("design_v2") {
            self.set("design_v2", json!(true));
            self.set("theme", json!("Graphite"));
        }
        if crate::theme::by_name(&self.str("theme")).is_none() {
            self.set("theme", json!("Graphite"));
        }
        let vol = self.v.get("volume").and_then(Value::as_f64).unwrap_or(70.0).clamp(0.0, 100.0);
        self.set("volume", json!(vol.round() as i64));
    }

    pub fn save(&self) {
        let path = data("settings.json");
        let tmp = data("settings.json.tmp");
        if let Ok(txt) = serde_json::to_string(&Value::Object(self.v.clone())) {
            if fs::write(&tmp, txt).is_ok() {
                let _ = fs::rename(&tmp, &path);
            }
        }
    }

    pub fn get(&self, k: &str) -> &Value {
        static NULL: Value = Value::Null;
        self.v.get(k).unwrap_or(&NULL)
    }
    pub fn set(&mut self, k: &str, x: Value) {
        self.v.insert(k.into(), x);
    }
    pub fn str(&self, k: &str) -> String {
        self.get(k).as_str().unwrap_or("").to_string()
    }
    pub fn bool(&self, k: &str) -> bool {
        self.get(k).as_bool().unwrap_or(false)
    }
    pub fn f64(&self, k: &str) -> f64 {
        self.get(k).as_f64().unwrap_or(0.0)
    }
    pub fn i64(&self, k: &str) -> i64 {
        self.get(k).as_i64().or_else(|| self.get(k).as_f64().map(|x| x as i64)).unwrap_or(0)
    }
}

// ------------------------------------------------------------------------------------------- one copy only

/// Only one Audex at a time: a second start asks the running one to show itself and quits.
pub fn single_instance() -> Option<std::net::TcpListener> {
    match std::net::TcpListener::bind(("127.0.0.1", INSTANCE_PORT)) {
        Ok(l) => Some(l),
        Err(_) => {
            if let Ok(mut c) = std::net::TcpStream::connect_timeout(
                &std::net::SocketAddr::from(([127, 0, 0, 1], INSTANCE_PORT)), Duration::from_secs(1)) {
                let _ = c.write_all(b"show");
                None
            } else {
                // something else holds the port: run anyway
                Some(std::net::TcpListener::bind(("127.0.0.1", 0)).ok()?)
            }
        }
    }
}

// ------------------------------------------------------------------------------------------- text helpers

pub fn fmt_time(sec: f64) -> String {
    if !(sec > 0.0) {
        return "0:00".into();
    }
    let s = sec as i64;
    if s >= 3600 {
        format!("{}:{:02}:{:02}", s / 3600, s % 3600 / 60, s % 60)
    } else {
        format!("{}:{:02}", s / 60, s % 60)
    }
}

/// "3:21" / "1:02:03" -> seconds
pub fn secs(text: &str) -> f64 {
    let mut t = 0.0;
    for p in text.trim().split(':') {
        match p.trim().parse::<f64>() {
            Ok(x) => t = t * 60.0 + x,
            Err(_) => return 0.0,
        }
    }
    t
}

pub fn short(text: &str, n: usize) -> String {
    if text.chars().count() <= n {
        text.to_string()
    } else {
        let s: String = text.chars().take(n.saturating_sub(1)).collect();
        format!("{}…", s.trim_end())
    }
}

pub fn greeting() -> &'static str {
    use chrono::Timelike;
    match chrono::Local::now().hour() {
        5..=11 => "Good morning",
        12..=17 => "Good afternoon",
        _ => "Good evening",
    }
}

pub fn http() -> &'static reqwest::blocking::Client {
    static C: Lazy<reqwest::blocking::Client> = Lazy::new(|| {
        reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(20))
            .user_agent(BROWSER_UA)
            .gzip(true)
            .pool_max_idle_per_host(4)
            .build()
            .expect("http client")
    });
    &C
}
