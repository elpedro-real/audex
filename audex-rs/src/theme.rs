//! Theme colours and helpers to turn them into egui colours.

use egui::Color32;

include!("theme_data.rs");

pub fn c(hex: u32) -> Color32 {
    Color32::from_rgb((hex >> 16) as u8, (hex >> 8) as u8, hex as u8)
}

/// Blend colour a towards b by t (0..1), like the Python build's mix().
pub fn mix(a: Color32, b: Color32, t: f32) -> Color32 {
    let l = |x: u8, y: u8| (x as f32 + (y as f32 - x as f32) * t).round().clamp(0.0, 255.0) as u8;
    Color32::from_rgb(l(a.r(), b.r()), l(a.g(), b.g()), l(a.b(), b.b()))
}

/// The theme as egui colours, plus the derived ones the Python build computed.
#[derive(Clone, Copy)]
pub struct Pal {
    pub name: &'static str,
    pub bg: Color32,
    pub side: Color32,
    pub card: Color32,
    pub card2: Color32,
    pub hover: Color32,
    pub fg: Color32,
    pub dim: Color32,
    pub faint: Color32,
    pub accent: Color32,
    pub accent2: Color32,
    pub on_accent: Color32,
    pub light: bool,
    pub line: Color32,
    pub shell: Color32,
}

impl Pal {
    pub fn of(name: &str) -> Pal {
        let t = by_name(name).unwrap_or(&THEMES[0]);
        let bg = c(t.bg);
        let fg = c(t.fg);
        Pal {
            name: t.name,
            bg,
            side: c(t.side),
            card: c(t.card),
            card2: c(t.card2),
            hover: c(t.hover),
            fg,
            dim: c(t.dim),
            faint: c(t.faint),
            accent: c(t.accent),
            accent2: c(t.accent2),
            on_accent: c(t.on_accent),
            light: t.light,
            line: mix(bg, fg, 0.09),
            shell: if t.light { mix(bg, c(0xc3c9d4), 0.45) } else { mix(bg, Color32::BLACK, 0.55) },
        }
    }
}
