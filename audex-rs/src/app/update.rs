//! Auto-update: checks the GitHub release every 6 hours, downloads the new exe next to the running one and
//! swaps it in when Audex quits (or right away with "Restart to update"). The Rust build updates from its own
//! release asset. Also keeps the bundled yt-dlp current.

use super::App;
use crate::core::{self, log, GITHUB_URL};
use std::time::Duration;

const ASSET: &str = "Audex-Rust-preview.exe";

fn frozen() -> bool {
    core::build_number() > 0
}

impl App {
    pub(super) fn update_text(&self) -> String {
        let (b, v) = (core::build_number(), core::version_name(core::build_number()));
        let latest = self.x.latest_build;
        if self.x.update_ready.is_some() {
            return format!("Audex {v}  ·  {} is ready: restart to use it", core::version_name(latest.unwrap_or(b)));
        }
        if let Some(n) = latest.filter(|n| *n > b && frozen()) {
            return format!("Audex {v}  ·  {} is out", core::version_name(n));
        }
        if !frozen() {
            return "Running a development build".into();
        }
        format!("Audex {v}{}", if latest.is_some() { "  ·  up to date" } else { "" })
    }

    /// Every 6 hours (first a few seconds after start), when auto-update is on.
    pub(super) fn update_tick(&mut self) {
        let now = core::now();
        if self.x.next_update_check == 0.0 {
            self.x.next_update_check = now + 8.0;
            return;
        }
        if now < self.x.next_update_check {
            return;
        }
        self.x.next_update_check = now + 6.0 * 3600.0;
        if frozen() && self.s.get("auto_update").as_bool().unwrap_or(true) {
            self.check_update(false);
        }
    }

    pub(super) fn check_update(&mut self, manual: bool) {
        if self.x.update_ready.is_some() {
            if manual {
                self.apply_update();
            }
            return;
        }
        self.task(|_| {
            let r = core::http().get(format!("{GITHUB_URL}/releases/download/latest/version.txt"))
                .header("User-Agent", format!("Audex/{}", core::build_number())).timeout(Duration::from_secs(15))
                .send().map_err(|e| e.to_string())?.error_for_status().map_err(|e| e.to_string())?;
            r.text().map_err(|e| e.to_string())?.trim().parse::<i64>().map_err(|e| e.to_string())
        }, move |a, r| match r {
            Ok(n) => {
                a.x.latest_build = Some(n);
                let b = core::build_number();
                log(format!("update check: this is build {b}, latest is {n}"));
                if n <= b {
                    if manual {
                        a.toast(&format!("You have the latest version: Audex {}", core::version_name(b)), 4.0);
                    }
                } else if !frozen() {
                    if manual {
                        a.toast("A newer version is on GitHub (this is a development build)", 6.0);
                    }
                } else {
                    a.download_update(n, manual);
                }
            }
            Err(m) => {
                log(format!("update check failed: {m}"));
                if manual {
                    a.toast(&format!("Couldn't check for updates: {m}"), 6.0);
                }
            }
        });
    }

    fn download_update(&mut self, n: i64, manual: bool) {
        if self.x.upd_busy {
            return;
        }
        self.x.upd_busy = true;
        if manual {
            self.toast(&format!("Downloading Audex {}…", core::version_name(n)), 5.0);
        }
        // downloaded into Audex's data folder, never next to the exe (that's often the desktop)
        let _ = std::fs::create_dir_all(core::data("update"));
        let new = core::data("update").join("new.exe");
        self.task(move |_| {
            use std::io::{Read, Write};
            let mut r = core::http().get(format!("{GITHUB_URL}/releases/download/latest/{ASSET}"))
                .header("User-Agent", format!("Audex/{}", core::build_number())).timeout(Duration::from_secs(900))
                .send().map_err(|e| e.to_string())?.error_for_status().map_err(|e| e.to_string())?;
            let mut f = std::fs::File::create(&new).map_err(|e| e.to_string())?;
            let mut buf = vec![0u8; 1 << 20];
            loop {
                let k = r.read(&mut buf).map_err(|e| e.to_string())?;
                if k == 0 {
                    break;
                }
                f.write_all(&buf[..k]).map_err(|e| e.to_string())?;
            }
            drop(f);
            let head = std::fs::read(&new).map(|b| b.get(..2) == Some(b"MZ")).unwrap_or(false);
            if !head || std::fs::metadata(&new).map_or(0, |m| m.len()) < 5 * 1024 * 1024 {
                let _ = std::fs::remove_file(&new);
                return Err("the download was incomplete".to_string());
            }
            Ok(new)
        }, move |a, r| {
            a.x.upd_busy = false;
            match r {
                Ok(p) => {
                    a.x.update_ready = Some(p);
                    log(format!("update {n} downloaded"));
                    a.toast(&format!("Audex {} is ready  ·  restart from Settings → App, or it installs when you quit", core::version_name(n)), 15.0);
                }
                Err(m) => {
                    log(format!("update download failed: {m}"));
                    if manual || m.to_lowercase().contains("denied") || m.to_lowercase().contains("permission") {
                        a.toast(&format!("Couldn't download the update ({m}). Get it from {GITHUB_URL}/releases/latest"), 8.0);
                    }
                }
            }
        });
    }

    /// "Restart to update" in Settings.
    pub(super) fn apply_update(&mut self) {
        let cur = std::env::current_exe(); // where the new version will be once it's swapped in
        if self.install_update() {
            if let Ok(cur) = cur {
                let mut c = std::process::Command::new(cur);
                c.arg("--after-update");
                #[cfg(windows)]
                {
                    use std::os::windows::process::CommandExt;
                    c.creation_flags(0x0000_0008 | 0x0000_0200); // detached, new process group
                }
                if let Err(e) = c.spawn() {
                    log(format!("restart after update failed: {e}"));
                }
            }
            self.quit();
        }
    }

    /// Swap in the downloaded exe. A running exe can't be overwritten on Windows, but it can be renamed.
    pub(super) fn install_update(&mut self) -> bool {
        let Some(new) = self.x.update_ready.take() else { return false };
        if !new.is_file() {
            return false;
        }
        let Ok(cur) = std::env::current_exe() else { return false };
        let r = (|| -> std::io::Result<()> {
            // a running exe can't be overwritten, but it can be moved: into the data folder, or if that's
            // on another drive, next to it as a hidden file. Either way it's deleted at the next start.
            let parked = core::data("update").join("old.exe");
            let _ = std::fs::remove_file(&parked);
            let old = if std::fs::rename(&cur, &parked).is_ok() {
                parked
            } else {
                let o = cur.with_extension("exe.old");
                let _ = std::fs::remove_file(&o);
                std::fs::rename(&cur, &o)?;
                hide(&o);
                o
            };
            if std::fs::rename(&new, &cur).is_err() {
                // another drive: copy it over instead
                if let Err(e) = std::fs::copy(&new, &cur) {
                    let _ = std::fs::rename(&old, &cur);
                    return Err(e);
                }
                let _ = std::fs::remove_file(&new);
            }
            Ok(())
        })();
        match r {
            Ok(()) => {
                log("update installed");
                true
            }
            Err(e) => {
                log(format!("update install failed: {e}"));
                self.toast(&format!("Couldn't install the update: {e}"), 7.0);
                false
            }
        }
    }
}

fn hide(p: &std::path::Path) {
    #[cfg(windows)]
    {
        let _ = core::command("attrib").arg("+h").arg(p).status();
    }
    let _ = p;
}

/// Old copies left by an update (ours, or the old Python version's "Audex.exe.old" next to the exe).
pub fn remove_leftovers() {
    let _ = std::fs::remove_file(core::data("update").join("old.exe"));
    if let Ok(cur) = std::env::current_exe() {
        for ext in ["exe.old", "exe.new"] {
            let _ = std::fs::remove_file(cur.with_extension(ext));
        }
    }
}

/// Keep the bundled yt-dlp current (YouTube changes often); only for the copy Audex ships.
pub fn update_bundled_ytdlp() {
    let Some(exe) = core::find_exe("yt-dlp") else { return };
    let dir = exe.parent().map(|p| p.to_path_buf()).unwrap_or_default();
    if !frozen() || (dir != *core::HERE && dir != *core::TOOLS_DIR) {
        return;
    }
    std::thread::spawn(move || {
        let mut c = core::command(exe);
        c.arg("-U").stdin(std::process::Stdio::null());
        let _ = crate::resolve::run_with_timeout(c, 120);
    });
}
