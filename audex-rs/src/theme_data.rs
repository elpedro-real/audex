// The colour themes (same names and colours as older Audex versions, so saved choices carry over).

#[derive(Clone, Copy, Debug)]
pub struct Theme {
    pub name: &'static str,
    pub bg: u32, pub side: u32, pub card: u32, pub card2: u32, pub hover: u32,
    pub fg: u32, pub dim: u32, pub faint: u32, pub accent: u32, pub accent2: u32, pub on_accent: u32,
    pub light: bool,
}

pub const THEMES: &[Theme] = &[
    Theme { name: "Graphite", bg: 0x111214, side: 0x151618, card: 0x1a1b1e, card2: 0x222327, hover: 0x2b2c31, fg: 0xececee, dim: 0x9b9da4, faint: 0x5e6068, accent: 0x4f8cff, accent2: 0x4683f5, on_accent: 0xffffff, light: false },
    Theme { name: "Slate", bg: 0x0f141a, side: 0x121820, card: 0x161d26, card2: 0x1d2530, hover: 0x26303d, fg: 0xe8edf3, dim: 0x94a1b1, faint: 0x566273, accent: 0x62a8e8, accent2: 0x579ddd, on_accent: 0x06121d, light: false },
    Theme { name: "Charcoal", bg: 0x0e0e0f, side: 0x131314, card: 0x18181a, card2: 0x202022, hover: 0x29292c, fg: 0xf2f2f2, dim: 0xa1a1a6, faint: 0x5d5d62, accent: 0xe8e8ea, accent2: 0xd6d6d9, on_accent: 0x111111, light: false },
    Theme { name: "Daylight", bg: 0xf5f5f7, side: 0xececef, card: 0xffffff, card2: 0xf0f0f3, hover: 0xe4e4e9, fg: 0x1d1d1f, dim: 0x6e6e73, faint: 0xa1a1a6, accent: 0x0a66d9, accent2: 0x095dc6, on_accent: 0xffffff, light: true },
    Theme { name: "Neon", bg: 0x07080d, side: 0x0a0c13, card: 0x0f121b, card2: 0x171b28, hover: 0x20263a, fg: 0xeef1ff, dim: 0x8a92b2, faint: 0x4d5472, accent: 0x00e5ff, accent2: 0xa855ff, on_accent: 0x03141b, light: false },
    Theme { name: "Synthwave", bg: 0x0c0614, side: 0x100819, card: 0x160c22, card2: 0x21132f, hover: 0x2d1a42, fg: 0xfbefff, dim: 0xab93c4, faint: 0x5f4b78, accent: 0xff3ea5, accent2: 0xffb13b, on_accent: 0x1a0010, light: false },
    Theme { name: "Crimson", bg: 0x0b0b0d, side: 0x101013, card: 0x151519, card2: 0x1d1d23, hover: 0x28282f, fg: 0xf4f4f5, dim: 0x9b9ba6, faint: 0x5c5c66, accent: 0xff2e55, accent2: 0xff8a3d, on_accent: 0xffffff, light: false },
    Theme { name: "Aurora", bg: 0x050d0f, side: 0x071315, card: 0x0b1a1d, card2: 0x102427, hover: 0x173337, fg: 0xe8fffb, dim: 0x86b3ad, faint: 0x45645f, accent: 0x3dffb0, accent2: 0x2f8bff, on_accent: 0x002a1c, light: false },
    Theme { name: "Matrix", bg: 0x020703, side: 0x040b05, card: 0x071109, card2: 0x0c1a0f, hover: 0x122617, fg: 0xd9ffe0, dim: 0x6fae7c, faint: 0x3a5e42, accent: 0x39ff6a, accent2: 0x00b894, on_accent: 0x00170a, light: false },
    Theme { name: "Sunset", bg: 0x0e0808, side: 0x140b0b, card: 0x1b0f0f, card2: 0x261616, hover: 0x341d1d, fg: 0xfff1e8, dim: 0xc49a8a, faint: 0x6e4d45, accent: 0xffb547, accent2: 0xff4f6d, on_accent: 0x2a1400, light: false },
    Theme { name: "Ocean", bg: 0x050a14, side: 0x08101d, card: 0x0c1627, card2: 0x122036, hover: 0x1a2c48, fg: 0xe9f2ff, dim: 0x87a0c4, faint: 0x445a7a, accent: 0x4da3ff, accent2: 0x00e0c6, on_accent: 0x03162d, light: false },
    Theme { name: "OLED", bg: 0x000000, side: 0x000000, card: 0x0a0a0a, card2: 0x151515, hover: 0x202020, fg: 0xffffff, dim: 0x9a9a9a, faint: 0x555555, accent: 0xffffff, accent2: 0x8c8c8c, on_accent: 0x000000, light: false },
    Theme { name: "Cyberpunk", bg: 0x08080b, side: 0x0c0c10, card: 0x121217, card2: 0x1a1a21, hover: 0x25252e, fg: 0xf7f7ef, dim: 0xa3a39a, faint: 0x5b5b55, accent: 0xfcee0a, accent2: 0x00f0ff, on_accent: 0x111100, light: false },
    Theme { name: "Vaporwave", bg: 0x110a1d, side: 0x150d24, card: 0x1c122f, card2: 0x26183d, hover: 0x33214f, fg: 0xfdf0ff, dim: 0xb49bd1, faint: 0x634c80, accent: 0xff71ce, accent2: 0x01cdfe, on_accent: 0x25001a, light: false },
    Theme { name: "Dracula", bg: 0x1b1c25, side: 0x20212c, card: 0x262835, card2: 0x2e3141, hover: 0x3a3d52, fg: 0xf8f8f2, dim: 0xa3a8c3, faint: 0x62677f, accent: 0xbd93f9, accent2: 0xff79c6, on_accent: 0x1a1033, light: false },
    Theme { name: "Nord", bg: 0x20242c, side: 0x242933, card: 0x2b303b, card2: 0x333a47, hover: 0x3d4555, fg: 0xeceff4, dim: 0xa7b1c2, faint: 0x667085, accent: 0x88c0d0, accent2: 0xb48ead, on_accent: 0x10222a, light: false },
    Theme { name: "Rose Gold", bg: 0x120d0e, side: 0x171112, card: 0x1e1617, card2: 0x281d1f, hover: 0x35272a, fg: 0xfff3f0, dim: 0xc4a39f, faint: 0x6e5753, accent: 0xf6a5b4, accent2: 0xe8c39e, on_accent: 0x2a0d14, light: false },
    Theme { name: "Gold", bg: 0x0a0907, side: 0x0e0d0a, card: 0x15130e, card2: 0x1d1a13, hover: 0x29251b, fg: 0xfbf6ea, dim: 0xb3a98f, faint: 0x625b49, accent: 0xe9c46a, accent2: 0xc08a3e, on_accent: 0x1d1400, light: false },
    Theme { name: "Blood Moon", bg: 0x0b0505, side: 0x100707, card: 0x170a0a, card2: 0x210e0e, hover: 0x2e1414, fg: 0xfff0f0, dim: 0xc08f8f, faint: 0x6b4545, accent: 0xff3b3b, accent2: 0xff9b3b, on_accent: 0xffffff, light: false },
    Theme { name: "Ice", bg: 0x060b10, side: 0x081017, card: 0x0c1720, card2: 0x12202c, hover: 0x1a2c3c, fg: 0xeffaff, dim: 0x8fb3c7, faint: 0x4a6677, accent: 0x9be7ff, accent2: 0xc8b6ff, on_accent: 0x04202b, light: false },
    Theme { name: "Sakura", bg: 0xfff6f8, side: 0xfdecf1, card: 0xffffff, card2: 0xfceef2, hover: 0xf8e0e8, fg: 0x2a1520, dim: 0x8a6474, faint: 0xc3a3b0, accent: 0xe64980, accent2: 0xff8fab, on_accent: 0xffffff, light: true },
    Theme { name: "Paper", bg: 0xf6f4ef, side: 0xefece5, card: 0xfffdf9, card2: 0xf1eee7, hover: 0xe8e4da, fg: 0x1c1b18, dim: 0x6b675e, faint: 0xa8a397, accent: 0x1c1b18, accent2: 0x8a6a3c, on_accent: 0xffffff, light: true },
    Theme { name: "Midnight", bg: 0x070914, side: 0x0a0d1c, card: 0x0f1326, card2: 0x161b33, hover: 0x1f2644, fg: 0xeef0ff, dim: 0x8f97c4, faint: 0x4a5180, accent: 0x7c8cff, accent2: 0x38bdf8, on_accent: 0x070a2a, light: false },
    Theme { name: "Lime", bg: 0x080a05, side: 0x0b0e07, card: 0x11150b, card2: 0x181e10, hover: 0x222a17, fg: 0xf3ffe6, dim: 0x9cad86, faint: 0x566147, accent: 0xc6ff3d, accent2: 0x3dffd2, on_accent: 0x142000, light: false },
    Theme { name: "Coral Reef", bg: 0x061012, side: 0x081518, card: 0x0c1d21, card2: 0x11272c, hover: 0x18343a, fg: 0xeefcfb, dim: 0x88aeb0, faint: 0x466265, accent: 0xff7a59, accent2: 0xffc15e, on_accent: 0x2a0c00, light: false },
    Theme { name: "Mint", bg: 0xf1faf6, side: 0xe6f4ee, card: 0xffffff, card2: 0xebf6f1, hover: 0xdcefe6, fg: 0x0f1f19, dim: 0x557067, faint: 0x9db5ac, accent: 0x0fa37f, accent2: 0x3a86ff, on_accent: 0xffffff, light: true },
    Theme { name: "Mono", bg: 0xf4f4f5, side: 0xebebed, card: 0xffffff, card2: 0xefeff1, hover: 0xe2e2e6, fg: 0x09090b, dim: 0x5f5f68, faint: 0xa1a1aa, accent: 0x09090b, accent2: 0x52525b, on_accent: 0xffffff, light: true },
    Theme { name: "Frost", bg: 0xeef2f8, side: 0xe3e8f1, card: 0xffffff, card2: 0xeef1f7, hover: 0xe1e7f1, fg: 0x11151f, dim: 0x5d6680, faint: 0x9aa3b8, accent: 0x3a6bff, accent2: 0x00b8ff, on_accent: 0xffffff, light: true },
];

pub fn by_name(name: &str) -> Option<&'static Theme> {
    THEMES.iter().find(|t| t.name == name)
}

