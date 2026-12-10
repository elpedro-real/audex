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
    map: HashMap<String, Slot>,
    req: Sender<String>,
    done: Receiver<(String, Option<(ColorImage, egui::Color32, ColorImage)>)>,
    used: Vec<String>,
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

fn fetch(url: &str) -> Option<(ColorImage, egui::Color32, ColorImage)> {
    let bytes = core::http().get(url).send().ok()?.error_for_status().ok()?.bytes().ok()?;
    let img = image::load_from_memory(&bytes).ok()?;
    // video thumbnails are 16:9 with black bars: keep the middle square
    let img = if img.width() > img.height() + 8 {
        let s = img.height();
        img.crop_imm((img.width() - s) / 2, 0, s, s)
    } else {
        img
    };
    let img = if img.width() > 600 { img.resize(600, 600, image::imageops::FilterType::Triangle) } else { img };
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
        for _ in 0..6 {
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
        Images { map: HashMap::new(), req, done, used: vec![] }
    }

    /// Upload finished downloads (call once per frame).
    pub fn pump(&mut self, ctx: &egui::Context) {
        while let Ok((url, r)) = self.done.try_recv() {
            let slot = match r {
                Some((img, col, tiny)) => {
                    let t = ctx.load_texture(&url, img, TextureOptions::LINEAR);
                    let tt = ctx.load_texture(format!("{url}#tiny"), tiny, TextureOptions::LINEAR);
                    Slot::Ready(t, col, Some(tt))
                }
                None => Slot::Failed,
            };
            self.map.insert(url.clone(), slot);
            self.used.push(url);
            // keep memory bounded: forget the oldest covers
            if self.used.len() > 400 {
                let old = self.used.remove(0);
                self.map.remove(&old);
            }
        }
    }

    pub fn get(&mut self, url: &str) -> Option<(egui::TextureId, egui::Color32)> {
        match self.map.get(url) {
            Some(Slot::Ready(t, c, _)) => Some((t.id(), *c)),
            Some(_) => None,
            None => {
                self.map.insert(url.to_string(), Slot::Loading);
                let _ = self.req.send(url.to_string());
                None
            }
        }
    }

    /// The blurred backdrop version (12×12) of a cover already asked for with `get`.
    pub fn tiny(&mut self, url: &str) -> Option<egui::TextureId> {
        self.get(url)?;
        match self.map.get(url) {
            Some(Slot::Ready(_, _, Some(t))) => Some(t.id()),
            _ => None,
        }
    }

    pub fn colour(&mut self, url: &str) -> Option<egui::Color32> {
        self.get(url).map(|x| x.1)
    }
}
