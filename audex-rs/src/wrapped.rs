//! Wrapped: listening stats from plays.jsonl and the shareable story-sized card (1080×1920).
use crate::core;
use ab_glyph::{Font, FontVec, PxScale, ScaleFont};
use chrono::{Datelike, Local, TimeZone, Timelike};
use image::{imageops, Rgba, RgbaImage};
use serde_json::Value;
use std::collections::HashMap;

#[derive(Clone, Debug)]
pub struct Song {
    pub id: String,
    pub title: String,
    pub artist: String,
    pub thumb: Option<String>,
    pub n: usize,
    pub s: i64,
}

#[derive(Clone, Debug, Default)]
pub struct Stats {
    pub label: String,
    pub minutes: i64,
    pub plays: usize,
    pub songs: Vec<Song>,
    pub n_songs: usize,
    pub artists: Vec<(String, i64)>,
    pub n_artists: usize,
    pub streak: usize,
    pub vibe: String,
    pub top_day: Option<String>,
}

pub fn load_plays() -> Vec<Value> {
    std::fs::read_to_string(core::data("plays.jsonl")).unwrap_or_default().lines()
        .filter_map(|l| serde_json::from_str(l).ok()).collect()
}

/// Top songs / artists / minutes for "month", "year" or "all".
pub fn stats(plays: &[Value], period: &str) -> Stats {
    let now = Local::now();
    let when = |p: &Value| p["t"].as_f64().and_then(|t| Local.timestamp_opt(t as i64, 0).single());
    let (keep, label): (Vec<&Value>, String) = match period {
        "month" => (plays.iter().filter(|p| when(p).is_some_and(|t| t.year() == now.year() && t.month() == now.month())).collect(),
                    now.format("%B %Y").to_string()),
        "year" => (plays.iter().filter(|p| when(p).is_some_and(|t| t.year() == now.year())).collect(), now.year().to_string()),
        _ => (plays.iter().filter(|p| when(p).is_some()).collect(), "All time".into()),
    };
    let mut songs: HashMap<String, Song> = HashMap::new();
    let mut artists: HashMap<String, i64> = HashMap::new();
    let mut days: HashMap<chrono::NaiveDate, i64> = HashMap::new();
    let mut hours = [0i64; 24];
    for p in &keep {
        let sec = p["s"].as_f64().unwrap_or(0.0) as i64;
        let Some(id) = p["id"].as_str() else { continue };
        let e = songs.entry(id.into()).or_insert_with(|| Song {
            id: id.into(), title: p["title"].as_str().unwrap_or("").into(), artist: p["artist"].as_str().unwrap_or("").into(),
            thumb: p["thumb"].as_str().map(String::from), n: 0, s: 0,
        });
        e.n += 1;
        e.s += sec;
        let a = p["artist"].as_str().unwrap_or("").split(',').next().unwrap_or("").trim().to_string();
        if !a.is_empty() {
            *artists.entry(a).or_default() += sec;
        }
        let t = when(p).unwrap();
        *days.entry(t.date_naive()).or_default() += sec;
        hours[t.hour() as usize] += sec;
    }
    let mut ds: Vec<_> = days.keys().copied().collect();
    ds.sort();
    let (mut streak, mut best) = (0usize, 0usize);
    for (i, d) in ds.iter().enumerate() {
        streak = if i > 0 && (*d - ds[i - 1]).num_days() == 1 { streak + 1 } else { 1 };
        best = best.max(streak);
    }
    let peak = if keep.is_empty() { 12 } else { (0..24).max_by_key(|h| (hours[*h], -(*h as i64))).unwrap_or(12) };
    let vibe = if peak >= 22 || peak < 5 { "Night owl" } else if peak < 10 { "Early bird" } else if peak < 17 { "Daytime listener" } else { "Evening viber" };
    let top_day = days.iter().max_by_key(|(d, s)| (**s, std::cmp::Reverse(**d))).map(|(d, _)| d.format("%a %d %b").to_string());
    let mut sv: Vec<Song> = songs.into_values().collect();
    sv.sort_by(|a, b| (b.n, b.s).cmp(&(a.n, a.s)));
    let n_songs = sv.len();
    sv.truncate(5);
    let mut av: Vec<(String, i64)> = artists.into_iter().collect();
    av.sort_by(|a, b| b.1.cmp(&a.1));
    let n_artists = av.len();
    av.truncate(5);
    Stats {
        label, minutes: keep.iter().map(|p| p["s"].as_f64().unwrap_or(0.0)).sum::<f64>() as i64 / 60, plays: keep.len(),
        songs: sv, n_songs, artists: av, n_artists, streak: best, vibe: vibe.into(), top_day,
    }
}

fn font(bold: bool) -> Option<FontVec> {
    let windir = std::env::var("WINDIR").unwrap_or("C:\\Windows".into());
    let names: &[&str] = if bold { &["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] } else { &["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"] };
    let dirs = [format!("{windir}\\Fonts"), "/usr/share/fonts/truetype/dejavu".into(), "/Library/Fonts".into(),
                "/System/Library/Fonts/Supplemental".into()];
    names.iter().flat_map(|n| dirs.iter().map(move |d| std::path::Path::new(d).join(n)))
        .find_map(|p| std::fs::read(p).ok().and_then(|b| FontVec::try_from_vec(b).ok()))
}

struct Pen {
    reg: Option<FontVec>,
    bold: Option<FontVec>,
}

#[derive(Clone, Copy)]
enum Anchor {
    Left,
    Right,
    Middle,
}

impl Pen {
    fn f(&self, bold: bool) -> Option<&FontVec> {
        if bold { self.bold.as_ref().or(self.reg.as_ref()) } else { self.reg.as_ref().or(self.bold.as_ref()) }
    }
    fn width(&self, text: &str, px: f32, bold: bool) -> f32 {
        let Some(f) = self.f(bold) else { return 0.0 };
        let sf = f.as_scaled(PxScale::from(px));
        let mut w = 0.0;
        let mut prev = None;
        for c in text.chars() {
            let g = sf.glyph_id(c);
            if let Some(p) = prev {
                w += sf.kern(p, g);
            }
            w += sf.h_advance(g);
            prev = Some(g);
        }
        w
    }
    fn fit(&self, text: &str, px: f32, bold: bool, width: f32) -> String {
        let mut t: Vec<char> = text.chars().collect();
        if self.width(text, px, bold) <= width {
            return text.into();
        }
        while !t.is_empty() {
            t.pop();
            let s: String = t.iter().collect::<String>().trim_end().to_string() + "…";
            if self.width(&s, px, bold) <= width {
                return s;
            }
        }
        String::new()
    }
    /// Draws text with its top at y (like PIL's default anchor).
    fn text(&self, im: &mut RgbaImage, x: f32, y: f32, text: &str, px: f32, bold: bool, col: [u8; 4], anchor: Anchor) {
        let Some(f) = self.f(bold) else { return };
        let sf = f.as_scaled(PxScale::from(px));
        let w = self.width(text, px, bold);
        let mut cx = match anchor {
            Anchor::Left => x,
            Anchor::Right => x - w,
            Anchor::Middle => x - w / 2.0,
        };
        let base = y + sf.ascent();
        let mut prev = None;
        for c in text.chars() {
            let gid = sf.glyph_id(c);
            if let Some(p) = prev {
                cx += sf.kern(p, gid);
            }
            let g = gid.with_scale_and_position(PxScale::from(px), ab_glyph::point(cx, base));
            if let Some(o) = f.outline_glyph(g) {
                let b = o.px_bounds();
                o.draw(|gx, gy, v| {
                    let (px_, py_) = (b.min.x as i32 + gx as i32, b.min.y as i32 + gy as i32);
                    if px_ >= 0 && py_ >= 0 && (px_ as u32) < im.width() && (py_ as u32) < im.height() {
                        blend(im.get_pixel_mut(px_ as u32, py_ as u32), col, v);
                    }
                });
            }
            cx += sf.h_advance(gid);
            prev = Some(gid);
        }
    }
}

fn blend(p: &mut Rgba<u8>, c: [u8; 4], cov: f32) {
    let a = (c[3] as f32 / 255.0) * cov.clamp(0.0, 1.0);
    for i in 0..3 {
        p.0[i] = (p.0[i] as f32 * (1.0 - a) + c[i] as f32 * a).round() as u8;
    }
}

fn lerp(a: [u8; 3], b: [u8; 3], t: f32) -> [u8; 3] {
    [0, 1, 2].map(|i| (a[i] as f32 + (b[i] as f32 - a[i] as f32) * t).round() as u8)
}

fn rounded_rect(im: &mut RgbaImage, x: i32, y: i32, w: i32, h: i32, r: f32, col: [u8; 4]) {
    for yy in 0..h {
        for xx in 0..w {
            let (fx, fy) = (xx as f32 + 0.5, yy as f32 + 0.5);
            let dx = (r - fx).max(fx - (w as f32 - r)).max(0.0);
            let dy = (r - fy).max(fy - (h as f32 - r)).max(0.0);
            let cov = (r - (dx * dx + dy * dy).sqrt() + 0.5).clamp(0.0, 1.0);
            let (px, py) = (x + xx, y + yy);
            if cov > 0.0 && px >= 0 && py >= 0 && (px as u32) < im.width() && (py as u32) < im.height() {
                blend(im.get_pixel_mut(px as u32, py as u32), col, cov);
            }
        }
    }
}

fn paste_rounded(im: &mut RgbaImage, src: &RgbaImage, x: i32, y: i32, size: u32, r: f32) {
    let s = imageops::resize(src, size, size, imageops::FilterType::Lanczos3);
    for (xx, yy, p) in s.enumerate_pixels() {
        let (fx, fy, w) = (xx as f32 + 0.5, yy as f32 + 0.5, size as f32);
        let dx = (r - fx).max(fx - (w - r)).max(0.0);
        let dy = (r - fy).max(fy - (w - r)).max(0.0);
        let cov = (r - (dx * dx + dy * dy).sqrt() + 0.5).clamp(0.0, 1.0) * p.0[3] as f32 / 255.0;
        let (px, py) = (x + xx as i32, y + yy as i32);
        if cov > 0.0 && px >= 0 && py >= 0 && (px as u32) < im.width() && (py as u32) < im.height() {
            blend(im.get_pixel_mut(px as u32, py as u32), [p.0[0], p.0[1], p.0[2], 255], cov);
        }
    }
}

fn thousands(n: i64) -> String {
    let s = n.abs().to_string();
    let mut out = String::new();
    for (i, c) in s.chars().enumerate() {
        if i > 0 && (s.len() - i) % 3 == 0 {
            out.push(',');
        }
        out.push(c);
    }
    if n < 0 { format!("-{out}") } else { out }
}

/// The shareable Wrapped card, story-sized (9:16) for Instagram / Discord / TikTok.
pub fn render(st: &Stats, covers: &HashMap<String, RgbaImage>, c1: [u8; 3], c2: [u8; 3]) -> RgbaImage {
    const W: u32 = 1080;
    const H: u32 = 1920;
    let dark = [5u8, 6, 11];
    let (g1, g2) = (lerp(dark, c1, 0.6), lerp(dark, c2, 0.62));
    let glow_c = lerp(c1, [255, 255, 255], 0.25);
    let (ang_c, ang_s) = ((-35f32).to_radians().cos(), (-35f32).to_radians().sin());
    // the gradient runs along a line turned 35°, a soft glow sits top right, and the bottom fades dark
    let (gx0, gx1, gy0, gy1) = (W as f32 * 0.4, W as f32 * 1.35, -(H as f32) * 0.12, H as f32 * 0.32);
    let (ecx, ecy, erx, ery) = ((gx0 + gx1) / 2.0, (gy0 + gy1) / 2.0, (gx1 - gx0) / 2.0, (gy1 - gy0) / 2.0);
    let mut im = RgbaImage::from_fn(W, H, |x, y| {
        let (dx, dy) = (x as f32 - W as f32 / 2.0, y as f32 - H as f32 / 2.0);
        let u = dx * ang_c - dy * ang_s; // position along the turned gradient
        let t = ((u + W as f32) / (2.0 * W as f32)).clamp(0.0, 1.0);
        let mut c = lerp(g1, g2, t);
        let e = (((x as f32 - ecx) / erx).powi(2) + ((y as f32 - ecy) / ery).powi(2)).sqrt();
        let glow = (150.0 / 255.0) * (1.0 - ((e - 0.55) / 0.9).clamp(0.0, 1.0)).powf(1.6);
        c = lerp(c, glow_c, glow);
        let f = ((y as f32 / H as f32 - 0.22) / 0.5).clamp(0.0, 1.0) * 150.0 / 255.0;
        c = lerp(c, dark, f);
        Rgba([c[0], c[1], c[2], 255])
    });
    let pen = Pen { reg: font(false), bold: font(true) };
    let white = [255, 255, 255, 255];
    let soft = [255, 255, 255, 185];
    let m = 84.0;
    if let Ok(logo) = image::load_from_memory(include_bytes!("../../icon.ico")) {
        paste_rounded(&mut im, &logo.to_rgba8(), m as i32 - 6, 92, 100, 50.0);
    }
    pen.text(&mut im, m + 122.0, 100.0, "AUDEX WRAPPED", 46.0, true, white, Anchor::Left);
    pen.text(&mut im, m + 122.0, 156.0, &st.label, 34.0, false, soft, Anchor::Left);
    if st.plays == 0 {
        pen.text(&mut im, m, 420.0, "Nothing here yet", 96.0, true, white, Anchor::Left);
        pen.text(&mut im, m, 560.0, "Listen to some music and come back:", 40.0, false, soft, Anchor::Left);
        pen.text(&mut im, m, 614.0, "your top songs and artists show up here.", 40.0, false, soft, Anchor::Left);
        return im;
    }
    pen.text(&mut im, m - 6.0, 300.0, &thousands(st.minutes), 200.0, true, white, Anchor::Left);
    pen.text(&mut im, m, 530.0, "minutes of music", 46.0, true, soft, Anchor::Left);
    let mut y = 660.0;
    pen.text(&mut im, m, y, "TOP SONGS", 32.0, true, soft, Anchor::Left);
    y += 62.0;
    let tw = W as f32 - m * 2.0 - 250.0;
    for (i, e) in st.songs.iter().enumerate() {
        match covers.get(&e.id) {
            Some(cv) => paste_rounded(&mut im, cv, m as i32, y as i32, 104, 16.0),
            None => rounded_rect(&mut im, m as i32, y as i32, 104, 104, 16.0, [255, 255, 255, 40]),
        }
        let t = pen.fit(&format!("{}. {}", i + 1, e.title), 40.0, true, tw);
        pen.text(&mut im, m + 132.0, y + 10.0, &t, 40.0, true, white, Anchor::Left);
        let a = pen.fit(&e.artist, 31.0, false, tw);
        pen.text(&mut im, m + 132.0, y + 60.0, &a, 31.0, false, soft, Anchor::Left);
        pen.text(&mut im, W as f32 - m, y + 34.0, &format!("{}×", e.n), 36.0, true, soft, Anchor::Right);
        y += 128.0;
    }
    y += 46.0;
    let col2 = W as f32 / 2.0 + 30.0;
    pen.text(&mut im, m, y, "TOP ARTISTS", 32.0, true, soft, Anchor::Left);
    pen.text(&mut im, col2, y, "YOUR STATS", 32.0, true, soft, Anchor::Left);
    let y0 = y + 62.0;
    for (i, (a, _)) in st.artists.iter().enumerate() {
        let t = pen.fit(&format!("{}. {a}", i + 1), 36.0, true, col2 - m - 40.0);
        pen.text(&mut im, m, y0 + i as f32 * 58.0, &t, 36.0, true, white, Anchor::Left);
    }
    let mut rows = vec![("Songs", thousands(st.n_songs as i64)), ("Artists", thousands(st.n_artists as i64)),
                        ("Best streak", format!("{} day{}", st.streak, if st.streak != 1 { "s" } else { "" })),
                        ("Vibe", st.vibe.clone())];
    if let Some(d) = &st.top_day {
        rows.push(("Top day", d.clone()));
    }
    for (i, (k, v)) in rows.iter().enumerate() {
        pen.text(&mut im, col2, y0 + i as f32 * 58.0 + 3.0, k, 31.0, false, soft, Anchor::Left);
        pen.text(&mut im, W as f32 - m, y0 + i as f32 * 58.0, v, 34.0, true, white, Anchor::Right);
    }
    pen.text(&mut im, W as f32 / 2.0, H as f32 - 84.0, &format!("made with Audex  ·  github.com/{}", core::GITHUB_REPO),
             28.0, false, soft, Anchor::Middle);
    im
}

/// Covers for the top songs (small, from the thumbnail URLs).
pub fn covers(st: &Stats, cache: &mut HashMap<String, RgbaImage>) -> HashMap<String, RgbaImage> {
    let mut out = HashMap::new();
    for e in &st.songs {
        if let Some(c) = cache.get(&e.id) {
            out.insert(e.id.clone(), c.clone());
            continue;
        }
        let Some(url) = &e.thumb else { continue };
        let url = crate::images::sized(url, 226);
        if let Ok(b) = core::http().get(&url).send().and_then(|r| r.bytes()) {
            if let Ok(img) = image::load_from_memory(&b) {
                let img = img.to_rgba8();
                cache.insert(e.id.clone(), img.clone());
                out.insert(e.id.clone(), img);
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn card() {
        let now = Local::now().timestamp();
        let mut plays = vec![];
        for (i, (t, a)) in [("Get Lucky", "Daft Punk, Pharrell Williams"), ("Instant Crush", "Daft Punk"), ("Midnight City", "M83")].iter().enumerate() {
            for k in 0..(5 - i) {
                plays.push(json!({"t": now - 86400 * k as i64, "s": 200, "id": format!("id{i}"), "title": t, "artist": a}));
            }
        }
        let st = stats(&plays, "all");
        assert_eq!(st.plays, 12);
        assert_eq!(st.songs[0].title, "Get Lucky");
        assert_eq!(st.artists[0].0, "Daft Punk");
        assert_eq!(st.minutes, 40);
        assert!(st.streak >= 4, "{}", st.streak);
        assert_eq!(thousands(1234567), "1,234,567");
        let im = render(&st, &HashMap::new(), [0x4f, 0x8c, 0xff], [0xa8, 0x55, 0xff]);
        assert_eq!(im.dimensions(), (1080, 1920));
        if let Ok(p) = std::env::var("AUDEX_WRAPPED_OUT") {
            im.save(p).unwrap();
        }
    }
}
