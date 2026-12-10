//! Cover art: downloaded and decoded on worker threads, uploaded as textures on the UI thread.

use crate::core;
use crossbeam_channel::{Receiver, Sender};
use egui::{ColorImage, TextureHandle, TextureOptions};
use std::collections::HashMap;

enum Slot {
    Loading,
    Ready(TextureHandle, egui::Color32, Option<TextureHandle>),
    Failed,
}

pub struct Images {
    /// slot and the frame it was last drawn in
    map: HashMap<String, (Slot, u64)>,
    req: Sender<String>,
    done: Receiver<(String, Option<(ColorImage, egui::Color32, ColorImage)>)>,
    frame: u64,
}

/// Covers kept in memory: more than any page shows at once, and the least recently drawn go first.
const KEEP: usize = 160;
/// Sizes covers are kept at (pixels): every request rounds up to one, so a cover drawn at a few sizes shares copies.
const STEPS: [u32; 5] = [128, 256, 400, 544, 640];

/// The cache key for a cover drawn about `px` pixels wide: the URL asked for that size, plus the size it is kept
/// at after the `#` (a fragment never goes to the server).
pub fn key(url: &str, px: u32) -> String {
    let px = STEPS.iter().copied().find(|&s| s >= px).unwrap_or(STEPS[STEPS.len() - 1]);
    format!("{}#{px}", sized(url, px))
}

/// googleusercontent / ytimg thumbnails can be asked for at any size.
pub fn sized(url: &str, px: u32) -> String {
    static RE: once_cell::sync::Lazy<regex::Regex> =
        once_cell::sync::Lazy::new(|| regex::Regex::new(r"=w\d+-h\d+[^/]*$").unwrap());
    if url.contains("googleusercontent.com") || url.contains("ggpht.com") {
        if RE.is_match(url) {
            return RE.replace(url, format!("=w{px}-h{px}-l90-rj").as_str()).into_owned();
        }
        if let Some(i) = url.rfind("=s") {
            if url[i + 2..].chars().take_while(|c| c.is_ascii_digit()).count() > 0 {
                return format!("{}=w{px}-h{px}-l90-rj", &url[..i]);
            }
        }
    }
    if url.contains("i.ytimg.com") && px > 200 {
        if let Some(i) = url.rfind('/') {
            let name = &url[i + 1..];
            if name.starts_with("sddefault") || name.starts_with("hqdefault") || name.starts_with("mqdefault") || name.starts_with("default") {
                return format!("{}/hqdefault.jpg", &url[..i]);
            }
        }
    }
    url.to_string()
}

fn average(img: &image::RgbaImage) -> egui::Color32 {
    let (mut r, mut g, mut b, mut n) = (0u64, 0u64, 0u64, 0u64);
    for p in img.pixels().step_by(7) {
        r += p[0] as u64;
        g += p[1] as u64;
        b += p[2] as u64;
        n += 1;
    }
    let n = n.max(1);
    egui::Color32::from_rgb((r / n) as u8, (g / n) as u8, (b / n) as u8)
}

fn fetch(key: &str) -> Option<(ColorImage, egui::Color32, ColorImage)> {
    let (url, max) = match key.rsplit_once('#') {
        Some((u, px)) => (u, px.parse().unwrap_or(600u32)),
        None => (key, 600),
    };
    let bytes = core::http().get(url).send().ok()?.error_for_status().ok()?.bytes().ok()?;
    let img = image::load_from_memory(&bytes).ok()?;
    // video thumbnails are 16:9 with black bars: keep the middle square
    let img = if img.width() > img.height() + 8 {
        let s = img.height();
        img.crop_imm((img.width() - s) / 2, 0, s, s)
    } else {
        img
    };
    // decoded at the size it's drawn at, not the (often much bigger) size it was downloaded at
    let img = if img.width() > max { img.resize(max, max, image::imageops::FilterType::Triangle) } else { img };
    let rgba = img.to_rgba8();
    let col = average(&rgba);
    let size = [rgba.width() as usize, rgba.height() as usize];
    // a 12×12 copy: stretched over a whole screen it is a soft, blurred colour field (Chill mode's backdrop)
    let tiny = img.resize_exact(12, 12, image::imageops::FilterType::Triangle).to_rgba8();
    Some((ColorImage::from_rgba_unmultiplied(size, rgba.as_raw()), col, ColorImage::from_rgba_unmultiplied([12, 12], tiny.as_raw())))
}

impl Images {
    pub fn new(ctx: egui::Context) -> Images {
        let (req, rx) = crossbeam_channel::unbounded::<String>();
        let (tx, done) = crossbeam_channel::unbounded();
        for _ in 0..4 {
            let rx = rx.clone();
            let tx = tx.clone();
            let ctx = ctx.clone();
            std::thread::spawn(move || {
                for url in rx {
                    let r = fetch(&url);
                    let _ = tx.send((url, r));
                    ctx.request_repaint_of(egui::ViewportId::ROOT);
                }
            });
        }
        Images { map: HashMap::new(), req, done, frame: 0 }
    }

    /// Upload finished downloads (call once per frame).
    pub fn pump(&mut self, ctx: &egui::Context) {
        self.frame += 1;
        while let Ok((url, r)) = self.done.try_recv() {
            let slot = match r {
                Some((img, col, tiny)) => {
                    let t = ctx.load_texture(&url, img, TextureOptions::LINEAR);
                    let tt = ctx.load_texture(format!("{url}#tiny"), tiny, TextureOptions::LINEAR);
                    Slot::Ready(t, col, Some(tt))
                }
                None => Slot::Failed,
            };
            // only if still wanted: a slot dropped while loading stays dropped
            if let Some(e) = self.map.get_mut(&url) {
                e.0 = slot;
            }
        }
        // keep memory bounded: forget the covers drawn longest ago (their textures go with them)
        if self.map.len() > KEEP + 40 {
            let mut ages: Vec<(u64, String)> = self.map.iter().filter(|(_, (s, _))| !matches!(s, Slot::Loading)).map(|(k, (_, f))| (*f, k.clone())).collect();
            ages.sort_unstable();
            let drop = self.map.len().saturating_sub(KEEP);
            for (_, k) in ages.into_iter().take(drop) {
                self.map.remove(&k);
            }
        }
    }

    /// Keep only the `n` covers drawn most recently (while the window is hidden).
    pub fn trim(&mut self, n: usize) {
        let mut ages: Vec<(u64, String)> = self.map.iter().filter(|(_, (s, _))| !matches!(s, Slot::Loading)).map(|(k, (_, f))| (*f, k.clone())).collect();
        ages.sort_unstable_by(|a, b| b.0.cmp(&a.0));
        for (_, k) in ages.into_iter().skip(n) {
            self.map.remove(&k);
        }
    }

    pub fn get(&mut self, url: &str) -> Option<(egui::TextureId, egui::Color32)> {
        let frame = self.frame;
        match self.map.get_mut(url) {
            Some((s, f)) => {
                *f = frame;
                match s {
                    Slot::Ready(t, c, _) => Some((t.id(), *c)),
                    _ => None,
                }
            }
            None => {
                self.map.insert(url.to_string(), (Slot::Loading, frame));
                let _ = self.req.send(url.to_string());
                None
            }
        }
    }

    /// The blurred backdrop version (12×12) of a cover already asked for with `get`.
    pub fn tiny(&mut self, url: &str) -> Option<egui::TextureId> {
        self.get(url)?;
        match self.map.get(url) {
            Some((Slot::Ready(_, _, Some(t)), _)) => Some(t.id()),
            _ => None,
        }
    }

    pub fn colour(&mut self, url: &str) -> Option<egui::Color32> {
        self.get(url).map(|x| x.1)
    }
}
