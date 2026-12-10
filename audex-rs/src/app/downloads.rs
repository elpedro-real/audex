//! Downloads: songs saved as tagged MP3s (title, artist, album, cover), one after another in the background.
//! yt-dlp fetches the best audio (anonymous first, the account only if YouTube asks for it); the ffmpeg built
//! into mpv encodes it; the ID3 tag is written here.

use super::App;
use crate::core::{self, log};
use crate::resolve::{self, Resolver};
use crate::ytm::Item;
use parking_lot::Mutex;
use std::collections::HashSet;
use std::io::{BufRead, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;

#[derive(Default)]
struct DlState {
    pending: HashSet<String>,
    total: usize,
    finished: usize,
    folder: PathBuf,
}

pub(crate) struct Downloader {
    tx: crossbeam_channel::Sender<Item>,
    st: Arc<Mutex<DlState>>,
}

enum DlEvent {
    Start,
    Progress(f32),
    Done(PathBuf),
    Exists(PathBuf),
    Failed(String),
}

/// A file name Windows accepts.
pub fn safe_name(text: &str) -> String {
    static BAD: once_cell::sync::Lazy<regex::Regex> = once_cell::sync::Lazy::new(|| regex::Regex::new(r#"[\\/:*?"<>|\x00-\x1f]+"#).unwrap());
    static WS: once_cell::sync::Lazy<regex::Regex> = once_cell::sync::Lazy::new(|| regex::Regex::new(r"\s+").unwrap());
    let t = BAD.replace_all(text, " ");
    let t = WS.replace_all(&t, " ");
    let mut t = t.trim().trim_end_matches(['.', ' ']).to_string();
    let stem = t.to_uppercase();
    let stem = stem.split('.').next().unwrap_or("");
    let reserved = ["CON", "PRN", "AUX", "NUL"].contains(&stem)
        || ((stem.starts_with("COM") || stem.starts_with("LPT")) && stem.len() == 4 && stem[3..].chars().all(|c| ('1'..='9').contains(&c)));
    if reserved {
        t.insert(0, '_');
    }
    let t: String = t.chars().take(140).collect();
    if t.is_empty() { "song".into() } else { t }
}

pub fn target(folder: &Path, t: &Item) -> PathBuf {
    let name = if t.artist.is_empty() { t.title.clone() } else { format!("{} - {}", t.artist, t.title) };
    folder.join(safe_name(&name) + ".mp3")
}

/// An ID3v2.3 tag (title, artist, album, front cover) to put in front of an MP3.
pub fn id3_tag(title: &str, artist: &str, album: &str, cover: Option<&[u8]>) -> Vec<u8> {
    fn frame(out: &mut Vec<u8>, id: &str, data: &[u8]) {
        out.extend_from_slice(id.as_bytes());
        out.extend_from_slice(&(data.len() as u32).to_be_bytes());
        out.extend_from_slice(&[0, 0]);
        out.extend_from_slice(data);
    }
    let mut body = vec![];
    for (id, val) in [("TIT2", title), ("TPE1", artist), ("TALB", album), ("TSSE", "Audex")] {
        if !val.is_empty() {
            let mut d = vec![1u8, 0xff, 0xfe]; // UTF-16 with BOM (little endian)
            for u in val.encode_utf16() {
                d.extend_from_slice(&u.to_le_bytes());
            }
            frame(&mut body, id, &d);
        }
    }
    if let Some(c) = cover {
        let mut d = b"\x00image/jpeg\x00\x03\x00".to_vec();
        d.extend_from_slice(c);
        frame(&mut body, "APIC", &d);
    }
    body.extend(std::iter::repeat_n(0u8, 512)); // padding, so tag editors can change it in place
    let n = body.len();
    let mut out = b"ID3\x03\x00\x00".to_vec();
    out.extend_from_slice(&[((n >> 21) & 127) as u8, ((n >> 14) & 127) as u8, ((n >> 7) & 127) as u8, (n & 127) as u8]);
    out.extend(body);
    out
}

/// Re-encode any audio file to MP3 with the ffmpeg that's built into mpv (no separate ffmpeg needed).
fn encode_mp3(src: &Path, out: &Path) -> Result<(), String> {
    let mpv = core::find_exe("mpv").ok_or("mpv was not found")?;
    let mut c = core::command(mpv);
    c.args(["--no-config", "--no-terminal", "--no-video", "--audio-display=no", "--ytdl=no"])
        .arg(format!("--o={}", out.display()))
        .args(["--of=mp3", "--oac=libmp3lame", "--oacopts=b=256000", "--ocopy-metadata=no", "--ofopts=id3v2_version=0", "--msg-level=all=error"])
        .arg(src)
        .stdin(std::process::Stdio::null());
    let (ok, o, e) = resolve::run_with_timeout(c, 900)?;
    if !ok || std::fs::metadata(out).map_or(0, |m| m.len()) < 4096 {
        let msg = format!("{}{}", String::from_utf8_lossy(&o), String::from_utf8_lossy(&e));
        let msg = msg.trim();
        return Err(if msg.is_empty() { "mpv couldn't encode it".into() } else { msg.chars().rev().take(300).collect::<String>().chars().rev().collect() });
    }
    Ok(())
}

/// Square 600px JPEG of a thumbnail, for the MP3's cover art.
fn cover_jpeg(url: Option<&str>) -> Option<Vec<u8>> {
    let url = crate::images::sized(url?, 600);
    let r = (|| -> Result<Vec<u8>, String> {
        let b = core::http().get(&url).send().map_err(|e| e.to_string())?.error_for_status().map_err(|e| e.to_string())?.bytes().map_err(|e| e.to_string())?;
        let img = image::load_from_memory(&b).map_err(|e| e.to_string())?;
        let (w, h) = (img.width(), img.height());
        let img = if w.abs_diff(h) > 4 {
            let k = w.min(h);
            img.crop_imm((w - k) / 2, (h - k) / 2, k, k)
        } else {
            img
        };
        let img = if img.width() > 600 { img.resize_exact(600, 600, image::imageops::FilterType::Lanczos3) } else { img };
        let mut out = std::io::Cursor::new(vec![]);
        image::codecs::jpeg::JpegEncoder::new_with_quality(&mut out, 90).encode_image(&img.to_rgb8()).map_err(|e| e.to_string())?;
        Ok(out.into_inner())
    })();
    r.map_err(|e| log(format!("cover art for download failed: {e}"))).ok()
}

/// Download the best audio stream into `tmp` (anonymous first, the account only if YouTube asks for it).
fn fetch(vid: &str, tmp: &Path, progress: &dyn Fn(f32)) -> Result<PathBuf, String> {
    let exe = core::find_exe("yt-dlp").ok_or("yt-dlp is missing")?;
    let url = format!("https://music.youtube.com/watch?v={vid}");
    let found = || {
        std::fs::read_dir(tmp).ok()?.flatten().map(|e| e.path())
            .filter(|p| p.file_name().and_then(|n| n.to_str()).is_some_and(|n| n.starts_with("src.") && !n.ends_with(".part")))
            .max_by_key(|p| std::fs::metadata(p).map_or(0, |m| m.len()))
    };
    let ck = resolve::cookie_file();
    let mut err = String::new();
    for c in [None, ck.clone()] {
        if c.is_some() && !Resolver::needs_account(&err) {
            break;
        }
        if c.is_none() && ck.is_none() && !err.is_empty() {
            break;
        }
        let mut cmd = core::command(&exe);
        cmd.args(["--no-playlist", "--no-warnings", "--newline", "-f", "bestaudio[ext=m4a]/bestaudio/best", "--fixup", "never",
                  "--progress-template", "download:AUDEXP %(progress.downloaded_bytes)s %(progress.total_bytes)s %(progress.total_bytes_estimate)s",
                  "-o"])
            .arg(tmp.join("src.%(ext)s"));
        if let Some(c) = &c {
            cmd.arg("--cookies").arg(c);
        }
        cmd.arg("--").arg(&url);
        cmd.stdin(std::process::Stdio::null()).stdout(std::process::Stdio::piped()).stderr(std::process::Stdio::piped());
        let mut child = match cmd.spawn() {
            Ok(ch) => ch,
            Err(e) => {
                err = e.to_string();
                continue;
            }
        };
        let se = child.stderr.take();
        let t_err = std::thread::spawn(move || {
            let mut s = String::new();
            if let Some(mut se) = se {
                use std::io::Read;
                let _ = se.read_to_string(&mut s);
            }
            s
        });
        let mut last = 0.0;
        if let Some(so) = child.stdout.take() {
            for line in std::io::BufReader::new(so).lines().map_while(Result::ok) {
                let Some(rest) = line.strip_prefix("AUDEXP ") else { continue };
                let v: Vec<f64> = rest.split_whitespace().map(|x| x.parse().unwrap_or(0.0)).collect();
                let (done, tot) = (v.first().copied().unwrap_or(0.0), v.get(1).copied().filter(|t| *t > 0.0).or(v.get(2).copied()).unwrap_or(0.0));
                if tot > 0.0 && core::now() - last > 0.4 {
                    last = core::now();
                    progress((done / tot).min(0.99) as f32);
                }
            }
        }
        let ok = child.wait().map(|s| s.success()).unwrap_or(false);
        let e = t_err.join().unwrap_or_default();
        if ok {
            if let Some(f) = found() {
                return Ok(f);
            }
        }
        err = e.trim().lines().last().unwrap_or("").chars().take(200).collect();
        log(format!("download {vid}{} failed: {err}", if c.is_some() { " (account)" } else { "" }));
    }
    Err(if err.is_empty() { "YouTube didn't send the audio".into() } else { err })
}

fn one(t: &Item, folder: &Path, report: &dyn Fn(DlEvent)) -> DlEvent {
    let dest = target(folder, t);
    if dest.is_file() {
        return DlEvent::Exists(dest);
    }
    if let Err(e) = std::fs::create_dir_all(folder) {
        return DlEvent::Failed(e.to_string());
    }
    report(DlEvent::Start);
    let tmp = std::env::temp_dir().join(format!("audex-dl-{}-{}", std::process::id(), t.id));
    let _ = std::fs::create_dir_all(&tmp);
    let r = (|| -> Result<PathBuf, String> {
        let src = fetch(&t.id, &tmp, &|f| report(DlEvent::Progress(f)))?;
        report(DlEvent::Progress(1.0));
        let out = tmp.join("out.mp3");
        if let Err(e) = encode_mp3(&src, &out) {
            // no MP3 encoder: keep the original audio instead of nothing
            log(format!("mp3 encode failed ({e}); keeping the original audio"));
            let ext = src.extension().and_then(|x| x.to_str()).unwrap_or("m4a");
            let d2 = dest.with_extension(ext);
            std::fs::copy(&src, &d2).map_err(|e| e.to_string())?;
            return Ok(d2);
        }
        let tag = id3_tag(&t.title, &t.artist, &t.album, cover_jpeg(t.thumb.as_deref()).as_deref());
        let part = PathBuf::from(format!("{}.part", dest.display()));
        {
            let mut f = std::fs::File::create(&part).map_err(|e| e.to_string())?;
            f.write_all(&tag).map_err(|e| e.to_string())?;
            let mut g = std::fs::File::open(&out).map_err(|e| e.to_string())?;
            std::io::copy(&mut g, &mut f).map_err(|e| e.to_string())?;
        }
        std::fs::rename(&part, &dest).map_err(|e| e.to_string())?;
        log(format!("downloaded {} -> {}", t.id, dest.display()));
        Ok(dest.clone())
    })();
    let _ = std::fs::remove_dir_all(&tmp);
    match r {
        Ok(p) => DlEvent::Done(p),
        Err(e) => DlEvent::Failed(e),
    }
}

/// Show a file (selected) or a folder in Explorer / the file manager.
pub(crate) fn open_in_folder(p: &Path) {
    let r = if cfg!(windows) {
        if p.is_file() {
            let mut c = core::command("explorer");
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                c.raw_arg(format!("/select,\"{}\"", p.display()));
            }
            c.spawn()
        } else {
            core::command("explorer").arg(p).spawn()
        }
    } else {
        let d = if p.is_dir() { p.to_path_buf() } else { p.parent().map(Path::to_path_buf).unwrap_or_default() };
        core::command(if cfg!(target_os = "macos") { "open" } else { "xdg-open" }).arg(d).spawn()
    };
    if let Err(e) = r {
        log(format!("open folder failed: {e}"));
    }
}

impl App {
    fn downloader(&mut self) -> &Downloader {
        if self.x.dl.is_none() {
            let (tx, rx) = crossbeam_channel::unbounded::<Item>();
            let st = Arc::new(Mutex::new(DlState::default()));
            let (st2, jobs, ctx) = (st.clone(), self.jobs_tx.clone(), self.ctx.clone());
            std::thread::Builder::new().name("downloads".into()).spawn(move || {
                for t in rx {
                    let folder = st2.lock().folder.clone();
                    let send = |ev: DlEvent| {
                        let t = t.clone();
                        let _ = jobs.send(Box::new(move |a: &mut App| a.dl_event(ev, &t)));
                        ctx.request_repaint_of(egui::ViewportId::ROOT);
                    };
                    let ev = one(&t, &folder, &send);
                    {
                        let mut s = st2.lock();
                        s.pending.remove(&t.id);
                        s.finished += 1;
                    }
                    send(ev);
                }
            }).ok();
            self.x.dl = Some(Downloader { tx, st });
        }
        self.x.dl.as_ref().unwrap()
    }

    /// Save songs as MP3 files in the downloads folder (Settings → Downloads).
    pub(super) fn download(&mut self, items: &[Item]) {
        self.download_what(items, "");
    }

    fn download_what(&mut self, items: &[Item], what: &str) {
        let tracks: Vec<Item> = items.iter().filter(|t| !t.id.is_empty() && (t.kind.is_empty() || t.kind == "song" || t.kind == "video")).cloned().collect();
        if tracks.is_empty() {
            self.toast("Nothing to download", 3.0);
            return;
        }
        let folder = self.download_dir();
        if tracks.len() == 1 && target(&folder, &tracks[0]).is_file() {
            let p = target(&folder, &tracks[0]);
            let name = p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
            self.toast_open(&format!("Already downloaded: {name}  ·  click to show"), 5.0, p);
            return;
        }
        let dl = self.downloader();
        let n = {
            let mut s = dl.st.lock();
            s.folder = folder;
            if s.pending.is_empty() {
                s.total = 0;
                s.finished = 0;
            }
            let mut n = 0;
            for t in &tracks {
                if s.pending.insert(t.id.clone()) {
                    let _ = dl.tx.send(t.clone());
                    n += 1;
                }
            }
            s.total += n;
            n
        };
        if n == 0 {
            self.toast("Already downloading", 3.0);
        } else if tracks.len() == 1 {
            self.toast(&format!("Downloading “{}”…", core::short(&tracks[0].title, 40)), 4.0);
        } else {
            let from = if what.is_empty() { String::new() } else { format!(" from {}", core::short(what, 30)) };
            self.toast(&format!("Downloading {n} songs{from}…"), 4.0);
        }
    }

    pub(super) fn download_collection(&mut self, it: &Item) {
        if self.coll.as_ref().is_some_and(|c| c.id == it.id && !c.tracks.is_empty()) {
            let tracks = self.coll.as_ref().unwrap().tracks.clone();
            self.download_what(&tracks, &it.title);
            return;
        }
        self.toast(&format!("Loading {}…", core::short(&it.title, 40)), 4.0);
        let it2 = it.clone();
        self.task(move |yt| {
            if it2.kind == "album" || it2.id.starts_with("MPREb") {
                yt.album(&it2.id)
            } else if it2.id == "LM" {
                yt.liked_songs(2000)
            } else {
                yt.playlist(&it2.id, 2000)
            }
        }, move |a, r| match r {
            Ok(c) => {
                let mut tracks = c.tracks;
                for t in &mut tracks {
                    if t.thumb.is_none() {
                        t.thumb = c.thumb.clone();
                    }
                }
                a.download_what(&tracks, &c.title);
            }
            Err(e) => a.toast(&format!("Couldn't load it: {e}"), 5.0),
        });
    }

    fn dl_event(&mut self, ev: DlEvent, t: &Item) {
        let Some(dl) = &self.x.dl else { return };
        let (total, finished, pending, folder) = {
            let s = dl.st.lock();
            (s.total, s.finished, s.pending.len(), s.folder.clone())
        };
        let many = total > 1;
        let pos = if many { format!("{}/{}  ", (finished + 1).min(total), total) } else { String::new() };
        match ev {
            DlEvent::Start => {
                self.x.dl_cur = t.id.clone();
                self.toast(&format!("⬇  {pos}{}…", core::short(&t.title, 40)), 8.0);
            }
            DlEvent::Progress(f) => {
                if self.x.dl_cur == t.id {
                    self.toast(&format!("⬇  {pos}{}  {}%", core::short(&t.title, 40), (f * 100.0) as i32), 8.0);
                }
            }
            DlEvent::Done(p) | DlEvent::Exists(p) if pending > 0 => {
                let _ = p;
            }
            DlEvent::Done(p) => {
                if many {
                    self.toast_open(&format!("Downloaded {total} songs to {}  ·  click to open", folder.display()), 7.0, folder);
                } else {
                    let name = p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
                    self.toast_open(&format!("Saved {name}  ·  click to show"), 7.0, p);
                }
            }
            DlEvent::Exists(p) => {
                if many {
                    self.toast_open(&format!("Downloaded {total} songs to {}  ·  click to open", folder.display()), 7.0, folder);
                } else {
                    let name = p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
                    self.toast_open(&format!("Already downloaded: {name}  ·  click to show"), 7.0, p);
                }
            }
            DlEvent::Failed(mut e) => {
                if e.to_lowercase().contains("antivirus") {
                    e = "your antivirus blocked it".into();
                }
                self.toast(&format!("Couldn't download “{}”: {e}", core::short(&t.title, 30)), 7.0);
            }
        }
    }

    /// A toast that shows a file or folder when clicked.
    pub(super) fn toast_open(&mut self, text: &str, secs: f64, path: PathBuf) {
        self.toast(text, secs);
        self.x.toast_open = Some(path);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn names_and_tags() {
        assert_eq!(safe_name("AC/DC: Back in Black?"), "AC DC Back in Black");
        assert_eq!(safe_name("con"), "_con");
        assert_eq!(safe_name("..."), "song");
        let tag = id3_tag("Song", "Artist", "", Some(b"\xff\xd8jpeg"));
        assert_eq!(&tag[..3], b"ID3");
        let n = ((tag[6] as usize) << 21) | ((tag[7] as usize) << 14) | ((tag[8] as usize) << 7) | tag[9] as usize;
        assert_eq!(n + 10, tag.len());
        assert!(tag.windows(4).any(|w| w == b"APIC"));
    }

    #[test]
    fn download_live() {
        if std::env::var("AUDEX_NET").is_err() {
            return;
        }
        let dir = std::env::temp_dir().join("audex-dl-test");
        let t = Item { id: "5NV6Rdv1a3I".into(), title: "Get Lucky".into(), artist: "Daft Punk".into(), kind: "song".into(), ..Default::default() };
        let ev = one(&t, &dir, &|_| {});
        match ev {
            DlEvent::Done(p) | DlEvent::Exists(p) => eprintln!("saved {}", p.display()),
            DlEvent::Failed(e) => panic!("{e}"),
            _ => {}
        }
    }
}

#[cfg(test)]
mod offline {
    #[test]
    fn encode_and_tag() {
        let Ok(f) = std::env::var("AUDEX_TAIL") else { return };
        let dir = std::env::temp_dir().join("audex-enc-test");
        let _ = std::fs::create_dir_all(&dir);
        let out = dir.join("out.mp3");
        super::encode_mp3(std::path::Path::new(&f), &out).unwrap();
        let tag = super::id3_tag("Tëst Sõng", "Ärtist", "Album", Some(&[0xff, 0xd8, 0xff, 0xe0]));
        let mut all = tag;
        all.extend(std::fs::read(&out).unwrap());
        std::fs::write(dir.join("tagged.mp3"), all).unwrap();
    }
}
