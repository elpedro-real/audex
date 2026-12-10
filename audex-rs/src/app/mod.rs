//! The window: Classic layout (top bar, sidebar, page, Now playing panel, player bar).

pub mod win;

pub fn remove_update_leftovers() {
    update::remove_leftovers();
}
mod account;
mod artist;
mod chill;
mod crossfade;
mod downloads;
mod eq;
mod home;
mod update;
mod overlay;
mod presence;
mod settings;
mod spot;
mod together;
mod widgets;

use crate::core::{self, Settings};
use crate::images::{key, Images};
use crate::lyrics::{self, Lyrics};
use crate::mpv::{self, Cmd, Engine, Event};
use crate::resolve::Resolver;
use crate::theme::{mix, Pal};
use crate::ytm::{self, Artist, Collection, Item, Shelf, Yt};
use crossbeam_channel::{Receiver, Sender};
use egui::{pos2, vec2, Align, Align2, Color32, CornerRadius, FontFamily, FontId, Rect, Response, RichText, Sense, Stroke, StrokeKind, Ui};
use egui_phosphor::regular as ph;
use serde_json::{json, Value};
use std::sync::Arc;

type Job = Box<dyn FnOnce(&mut App) + Send>;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Page {
    Home,
    Now,
    Lyrics,
    Search,
    Library,
    Queue,
    Eq,
    Wrapped,
    Settings,
    Collection,
    Artist,
}

const NAV: [(Page, &str, &str); 9] = [
    (Page::Home, "Home", ph::HOUSE),
    (Page::Now, "Now Playing", ph::DISC),
    (Page::Lyrics, "Lyrics", ph::MICROPHONE_STAGE),
    (Page::Search, "Search", ph::MAGNIFYING_GLASS),
    (Page::Library, "Library", ph::BOOKS),
    (Page::Queue, "Queue", ph::QUEUE),
    (Page::Eq, "Studio EQ", ph::SLIDERS),
    (Page::Wrapped, "Wrapped", ph::CHART_BAR),
    (Page::Settings, "Settings", ph::GEAR),
];

pub const EQ_PRESETS: [(&str, [f64; 10], f64, f64); 18] = [
    ("Flat", [0., 0., 0., 0., 0., 0., 0., 0., 0., 0.], 0., 0.),
    ("Bass Boost", [6., 7., 6., 3., 0.5, 0., 0., 0., 0., 0.], 5., 0.),
    ("Bass Boost+", [9., 10., 8., 4., 0., -1., 0., 0., 1., 1.], 8., 1.),
    ("Sub Bass", [12., 10., 5., 1., 0., 0., 0., 0., 0., 0.], 4., 0.),
    ("Bass Reducer", [-8., -7., -5., -2., -0.5, 0., 0., 0., 0., 0.], 0., 0.),
    ("Treble Boost", [0., 0., 0., 0., 0., 1., 3., 5., 7., 8.], 0., 2.),
    ("Vocal", [-3., -3., -2., 1., 4., 5., 4., 2., 0., -1.], 0., 0.),
    ("Rock", [6., 5., 3., 1., -1., -1., 1., 3., 5., 6.], 2., 1.),
    ("Pop", [-1., 2., 4., 5., 3., 0., -1., -1., 0., 1.], 1., 1.),
    ("Electronic", [7., 6., 2., 0., -2., 1., 0., 2., 5., 6.], 3., 1.),
    ("Hip-Hop", [7., 6., 3., 3., -1., -1., 1., -1., 2., 3.], 4., 0.),
    ("Jazz", [3., 2., 1., 2., -1., -1., 0., 1., 2., 3.], 0., 1.),
    ("Classical", [4., 3., 2., 1., -1., -1., 0., 2., 3., 4.], 0., 0.),
    ("Acoustic", [4., 4., 3., 1., 2., 2., 3., 3., 3., 2.], 0., 0.),
    ("Loudness", [7., 5., 1., 0., -2., -1., 0., 2., 5., 6.], 3., 2.),
    ("Car", [6., 5., 3., 0., -1., 0., 1., 2., 3., 3.], 4., 1.),
    ("Headphones", [4., 3., 1., 0., -1., 0., 1., 2., 3., 2.], 2., 0.),
    ("Late Night", [2., 2., 1., 0., 0., 0., 0., 0., 0., -1.], 1., -2.),
];

pub fn explain_play_error(err: &str) -> Option<String> {
    let e = err.to_lowercase();
    let s = if e.contains("not a bot") || e.contains("confirm you") || e.contains("sign in to confirm") {
        "YouTube wants to confirm you're not a bot (common on VPNs and shared networks). Turn off any VPN/proxy, or connect your account in Settings."
    } else if e.contains("not available in your country") || e.contains("blocked it in your country") {
        "This song isn't available in your country."
    } else if e.contains("private video") || e.contains("video unavailable") || e.contains("removed") {
        "This song is unavailable on YouTube."
    } else if e.contains("age") && (e.contains("confirm your age") || e.contains("age-restricted")) {
        "This song is age-restricted: connect your account in Settings to play it."
    } else if ["getaddrinfo", "name resolution", "timed out", "connection", "network is unreachable", "ssl", "certificate"].iter().any(|x| e.contains(x)) {
        "Can't reach YouTube: check your internet connection, firewall or antivirus."
    } else if e.contains("403") {
        "YouTube refused the stream (403). Try again in a moment; if it keeps happening, turn off any VPN."
    } else {
        return None;
    };
    Some(s.into())
}

pub fn bold(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("bold".into()))
}

fn body(size: f32) -> FontId {
    FontId::proportional(size)
}

fn icon_font(size: f32, fill: bool) -> FontId {
    if fill { FontId::new(size, FontFamily::Name("fill".into())) } else { FontId::proportional(size) }
}

/// One line of text cut with "…" to fit.
fn one_line(ui: &Ui, text: &str, font: FontId, color: Color32, max_w: f32) -> Arc<egui::Galley> {
    let mut job = egui::text::LayoutJob::single_section(text.to_string(), egui::TextFormat::simple(font, color));
    job.wrap = egui::text::TextWrapping { max_width: max_w.max(4.0), max_rows: 1, break_anywhere: true, overflow_character: Some('…') };
    ui.fonts(|f| f.layout_job(job))
}

fn paint_line(ui: &Ui, pos: egui::Pos2, text: &str, font: FontId, color: Color32, max_w: f32) -> Rect {
    let g = one_line(ui, text, font, color, max_w);
    let r = Rect::from_min_size(pos, g.size());
    ui.painter().galley(pos, g, color);
    r
}

#[derive(Default)]
struct PlayRec {
    item: Item,
    started: f64,
    listened: f64,
}

pub struct App {
    s: Settings,
    pal: Pal,
    yt: Arc<Yt>,
    authed: bool,
    res: Resolver,
    eng: Option<Engine>,
    events: Receiver<Event>,
    jobs_tx: Sender<Job>,
    jobs: Receiver<Job>,
    img: Images,
    ctx: egui::Context,

    page: Page,
    back: Vec<Page>,

    queue: Vec<Item>,
    index: isize,
    pos: f64,
    dur: f64,
    paused: bool,
    idle: bool,
    loading: bool,
    seek_drag: Option<f64>,
    vol_drag: bool,
    muted: bool,
    load_token: u64,
    load_wait: Option<(u64, f64, String)>,
    radio_loading: Option<String>,
    pending_next: bool,
    shuffle_next: Option<usize>,
    fails: u32,
    rec: Option<PlayRec>,
    last_pos: f64,

    query: String,
    search_for: String,
    search_kind: &'static str,
    results: Vec<Item>,
    searching: bool,
    search_token: u64,
    focus_search: bool,

    home: Vec<Shelf>,
    home_state: u8, // 0 not loaded, 1 loading, 2 done
    coll: Option<Collection>,
    coll_loading: bool,
    artist: Option<Artist>,
    artist_loading: bool,
    my_playlists: Option<Vec<Item>>,

    lyr: Option<(String, Option<Lyrics>)>,
    lyr_loading: Option<String>,
    lyr_follow: bool,

    viz: [f32; 10],
    viz_on: bool,
    toast: Option<(String, f64)>,
    sleep_at: Option<f64>,
    sleep_eos: bool,
    fade_step: Option<(u32, f64)>,
    wrapped_period: &'static str,
    eq_dirty: Option<f64>,
    title_set: String,
    hwnd: isize,
    last_frame: f64,
    focused: bool,
    awake: bool,
    last_idle_check: f64,
    chill: bool,
    quitting: bool,
    x: Extra,
}

/// Page and feature state added on top of the core player.
#[derive(Default)]
pub(crate) struct Extra {
    /// when the window was last seen on screen, and whether memory was handed back since it was hidden
    pub shown_at: f64,
    pub trimmed: bool,
    pub acct_name: String,
    pub acct_manual: bool,
    pub acct_text: String,
    pub acct_err: String,
    pub signing_in: bool,
    pub update_ready: Option<std::path::PathBuf>,
    pub latest_build: Option<i64>,
    pub auth_expired: bool,
    pub my_pl: Option<(f64, Vec<(String, String)>)>,
    pub my_pl_loading: bool,
    pub lib_loading: bool,
    pub lib_msg: String,
    pub lib_tab: usize,
    pub own: std::collections::HashSet<String>,
    pub link_text: String,
    pub dialog: Option<Dialog>,
    pub ov: overlay::Ov,
    pub chill: chill::Chill,
    pub cf: crossfade::Cf,
    pub dl: Option<downloads::Downloader>,
    pub dl_cur: String,
    pub next_update_check: f64,
    pub upd_busy: bool,
    pub rpc: presence::Presence,
    pub spotify: Option<Arc<crate::spotify::SpotifyAccount>>,
    pub sp_pick: Option<Vec<crate::spotify::SpList>>,
    pub lt: together::Lt,
    pub home: home::Home,
    pub artist_hint: String,
    pub tb_right_x: f32,
    pub flow_compact: bool,
    pub artist_open: std::collections::HashSet<String>,
    pub wr_key: String,
    pub wr_busy: bool,
    pub wr_card: Option<(String, egui::TextureHandle, image::RgbaImage)>,
    pub wr_covers: Arc<parking_lot::Mutex<std::collections::HashMap<String, image::RgbaImage>>>,
    pub sp_sync_at: f64,
    pub toast_open: Option<std::path::PathBuf>,
    pub tb: overlay::Tb,
    pub ppp: f32,
    pub screen: egui::Vec2,
    pub me: Option<std::sync::Weak<parking_lot::Mutex<App>>>,
}

type DialogCb = Box<dyn FnOnce(&mut App, String) + Send>;

/// A small modal: a question (OK / Cancel) or a text prompt.
pub(crate) struct Dialog {
    title: String,
    message: String,
    entry: Option<String>,
    ok: String,
    danger: bool,
    on_ok: Option<DialogCb>,
    focus: bool,
}

impl Dialog {
    pub fn ask(title: &str, message: &str, ok: &str, initial: &str, cb: DialogCb) -> Dialog {
        Dialog { title: title.into(), message: message.into(), entry: Some(initial.into()), ok: ok.into(), danger: false, on_ok: Some(cb), focus: true }
    }
    pub fn confirm(title: &str, message: &str, ok: &str, danger: bool, cb: DialogCb) -> Dialog {
        Dialog { title: title.into(), message: message.into(), entry: None, ok: ok.into(), danger, on_ok: Some(cb), focus: false }
    }
}

/// The app lives behind a lock: the window draws it, and a background tick keeps playback going
/// (next song, radio, Together …) while the window is hidden in the tray, when egui doesn't run.
pub struct Shell(pub Arc<parking_lot::Mutex<App>>);

impl Shell {
    pub fn new(cc: &eframe::CreationContext, listener: Option<std::net::TcpListener>) -> Shell {
        let app = Arc::new(parking_lot::Mutex::new(App::new(cc, listener)));
        app.lock().x.me = Some(Arc::downgrade(&app));
        let a2 = app.clone();
        std::thread::Builder::new().name("tick".into()).spawn(move || loop {
            std::thread::sleep(std::time::Duration::from_millis(200));
            let mut a = a2.lock();
            if a.quitting {
                return;
            }
            if core::now() - a.last_frame > 0.6 {
                a.tick();
            }
        }).ok();
        Shell(app)
    }
}

impl eframe::App for Shell {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        let mut a = self.0.lock();
        a.last_frame = core::now();
        a.frame(ctx);
    }

    /// The card colour: whatever a resize uncovers before the next frame looks like the window, not a hole.
    /// (The overlay's and taskbar player's rounded corners come from their window shape.)
    fn clear_color(&self, v: &egui::Visuals) -> [f32; 4] {
        let c = self.0.try_lock().map_or(v.panel_fill, |a| a.pal.card);
        egui::Rgba::from(c).to_array()
    }

    fn on_exit(&mut self, _gl: Option<&eframe::glow::Context>) {
        self.0.lock().shutdown();
    }
}

impl App {
    pub fn new(cc: &eframe::CreationContext, listener: Option<std::net::TcpListener>) -> App {
        let ctx = cc.egui_ctx.clone();
        egui_extras_fonts(&ctx);
        let s = Settings::load();
        let pal = Pal::of(&s.str("theme"));
        apply_style(&ctx, &pal);
        let (ev_tx, events) = crossbeam_channel::unbounded();
        let (jobs_tx, jobs) = crossbeam_channel::unbounded::<Job>();
        let signed = Yt::signed_in();
        let authed = signed.is_some();
        let yt = Arc::new(signed.unwrap_or_else(Yt::anon));
        let mut app = App {
            pal,
            yt,
            authed,
            res: Resolver::new(),
            eng: None,
            events,
            jobs_tx: jobs_tx.clone(),
            jobs,
            img: Images::new(ctx.clone()),
            ctx: ctx.clone(),
            page: if s.str("start_page") == "now" { Page::Now } else { Page::Home },
            back: vec![],
            queue: vec![],
            index: -1,
            pos: 0.0,
            dur: 0.0,
            paused: true,
            idle: true,
            loading: false,
            seek_drag: None,
            vol_drag: false,
            muted: false,
            load_token: 0,
            load_wait: None,
            radio_loading: None,
            pending_next: false,
            shuffle_next: None,
            fails: 0,
            rec: None,
            last_pos: 0.0,
            query: String::new(),
            search_for: String::new(),
            search_kind: "songs",
            results: vec![],
            searching: false,
            search_token: 0,
            focus_search: false,
            home: vec![],
            home_state: 0,
            coll: None,
            coll_loading: false,
            artist: None,
            artist_loading: false,
            my_playlists: None,
            lyr: None,
            lyr_loading: None,
            lyr_follow: true,
            viz: [0.0; 10],
            viz_on: false,
            toast: None,
            sleep_at: None,
            sleep_eos: false,
            fade_step: None,
            wrapped_period: "month",
            eq_dirty: None,
            title_set: String::new(),
            hwnd: win::hwnd_of(cc),
            last_frame: core::now(),
            focused: true,
            awake: false,
            last_idle_check: core::now(),
            chill: false,
            quitting: false,
            x: Extra::default(),
            s,
        };
        // tray icon, its menu, and the system-wide hotkeys
        {
            let tx = jobs_tx.clone();
            let c = ctx.clone();
            win::start(Box::new(move |cmd| {
                let _ = tx.send(Box::new(move |a: &mut App| a.tray_cmd(cmd)));
                c.request_repaint_of(egui::ViewportId::ROOT);
            }), true);
        }
        // the player
        let vol = app.s.i64("volume");
        let wake = ctx.clone();
        match mpv::Mpv::start("main", vol) {
            Ok(m) => {
                let e = Engine::start(m, ev_tx, move || wake.request_repaint_of(egui::ViewportId::ROOT));
                let _ = e.tx.send(Cmd::Af(mpv::af_chain(&app.s, false)));
                app.eng = Some(e);
            }
            Err(e) => {
                core::log(format!("mpv failed: {e}"));
                app.toast(&e, 15.0);
            }
        }
        // a second start of the app brings this window forward
        if let Some(l) = listener {
            let tx = jobs_tx.clone();
            let c = ctx.clone();
            std::thread::spawn(move || {
                for conn in l.incoming().flatten() {
                    let mut buf = [0u8; 16];
                    let n = std::io::Read::read(&mut &conn, &mut buf).unwrap_or(0);
                    if &buf[..n] == b"show" {
                        let _ = tx.send(Box::new(|a: &mut App| a.show_window()));
                        c.request_repaint_of(egui::ViewportId::ROOT);
                    }
                }
            });
        }
        // put back the last queue
        if let Some(q) = app.s.get("last_queue").as_array() {
            app.queue = q.iter().filter_map(Item::from_value).collect();
            let i = app.s.i64("last_index");
            app.index = if (0..app.queue.len() as i64).contains(&i) { i as isize } else { -1 };
        }
        // screenshot tours / tests: AUDEX_PAGE=search AUDEX_SEARCH="daft punk"
        if let Ok(q) = std::env::var("AUDEX_SEARCH") {
            app.query = q;
            if let Ok(k) = std::env::var("AUDEX_SEARCH_KIND") {
                app.search_kind = match k.as_str() { "videos" => "videos", "albums" => "albums", "artists" => "artists", "playlists" => "playlists", _ => "songs" };
            }
            app.do_search();
        }
        if let Ok(pg) = std::env::var("AUDEX_PAGE") {
            if let Some((p, _, _)) = NAV.iter().find(|(_, l, _)| l.to_lowercase().replace(' ', "") == pg.to_lowercase()) {
                app.go(*p);
            }
        }
        if let Ok(name) = std::env::var("AUDEX_ARTIST") {
            app.go_to_artist(&Item { artist: name, ..Default::default() });
        }
        if let Ok(v) = std::env::var("AUDEX_CHILL") {
            app.s.set("chill_view", json!(if v == "lyrics" { "lyrics" } else { "cover" }));
            app.toggle_chill();
        }
        app.check_sign_in();
        update::update_bundled_ytdlp();
        app.rpc_setup();
        app.x.ov.on = app.s.bool("overlay_on");
        app.x.tb.on = app.s.bool("taskbar_on");
        app.update_viz();
        app
    }

    // ------------------------------------------------------------------ background work
    fn task<T: Send + 'static>(&self, work: impl FnOnce(Arc<Yt>) -> Result<T, String> + Send + 'static,
                               done: impl FnOnce(&mut App, Result<T, String>) + Send + 'static) {
        let tx = self.jobs_tx.clone();
        let yt = self.yt.clone();
        let ctx = self.ctx.clone();
        std::thread::spawn(move || {
            let r = work(yt);
            let _ = tx.send(Box::new(move |a: &mut App| done(a, r)));
            ctx.request_repaint_of(egui::ViewportId::ROOT);
        });
    }

    fn send(&self, c: Cmd) {
        if let Some(e) = &self.eng {
            let _ = e.tx.send(c);
        }
    }

    fn toast(&mut self, text: &str, secs: f64) {
        self.toast = Some((text.to_string(), core::now() + secs));
        self.x.toast_open = None;
        self.ctx.request_repaint_of(egui::ViewportId::ROOT);
    }

    fn show_window(&self) {
        win::show_window(self.hwnd);
        for c in [egui::ViewportCommand::Visible(true), egui::ViewportCommand::Minimized(false), egui::ViewportCommand::Focus] {
            self.ctx.send_viewport_cmd_to(egui::ViewportId::ROOT, c);
        }
        self.ctx.request_repaint_of(egui::ViewportId::ROOT);
    }

    fn tray_cmd(&mut self, c: win::Cmd) {
        match c {
            win::Cmd::Show => self.show_window(),
            win::Cmd::Toggle => self.toggle(),
            win::Cmd::Next => self.next(false),
            win::Cmd::Prev => self.prev(),
            win::Cmd::Overlay => self.toggle_overlay(),
            win::Cmd::Taskbar => self.toggle_taskbar(),
            win::Cmd::Chill => self.toggle_chill(),
            win::Cmd::Quit => self.quit(),
        }
    }

    /// Hidden in the tray or minimized for a while: drop most covers and give the memory back to Windows.
    fn trim_tick(&mut self) {
        let now = core::now();
        if self.chill || win::is_visible(self.hwnd) {
            self.x.shown_at = now;
            self.x.trimmed = false;
        } else if !self.x.trimmed && now - self.x.shown_at > 8.0 {
            self.x.trimmed = true;
            self.img.trim(16);
            win::trim_memory();
        }
    }

    /// Work that must happen whether or not the window is drawn.
    fn tick(&mut self) {
        while let Ok(j) = self.jobs.try_recv() {
            j(self);
        }
        self.handle_events();
        self.trim_tick();
        self.tb_tick();
        self.update_tick();
        self.rpc_tick();
        // songs added on Spotify come over a little after start
        if self.x.sp_sync_at == 0.0 {
            self.x.sp_sync_at = core::now() + 20.0;
        } else if self.x.sp_sync_at > 0.0 && core::now() >= self.x.sp_sync_at {
            self.x.sp_sync_at = -1.0;
            self.sync_spotify(false);
        }
        let playing = !self.paused && !self.idle;
        win::set_state(playing, self.current().is_some());
        let song = self.current().map(|t| if t.artist.is_empty() { t.title.clone() } else { format!("{}  ·  {}", t.title, t.artist) }).unwrap_or_default();
        win::set_menu(&song, [self.x.ov.on, self.x.tb.on, self.chill]);
        // keep the PC awake while playing (if asked) or in Chill mode
        let want = self.chill || (playing && (self.s.bool("awake_playing") || self.s.i64("chill_idle") > 0));
        if want != self.awake {
            self.awake = want;
            win::keep_awake(want);
        }
        if core::now() - self.last_idle_check > 10.0 {
            self.last_idle_check = core::now();
            let mins = self.s.i64("chill_idle");
            if mins > 0 && playing && !self.chill && win::idle_seconds() >= mins as f64 * 60.0 {
                core::log("idle -> chill mode");
                self.toggle_chill();
            }
        }
    }

    fn quit(&mut self) {
        self.shutdown();
        std::process::exit(0);
    }

    fn shutdown(&mut self) {
        if self.quitting {
            return;
        }
        self.quitting = true;
        // Gone from the screen at once; the saving below happens out of sight.
        win::hide_window(self.hwnd);
        for h in [self.x.ov.hwnd, self.x.tb.hwnd] {
            if h != 0 {
                win::hide_window(h);
            }
        }
        self.flush_play();
        self.save();
        self.cf_stop();
        self.install_update(); // a downloaded update installs on the way out
        self.rpc_close();
        self.lt_shutdown();
        self.send(Cmd::Quit);
        win::keep_awake(false);
        win::remove();
        // mpv is in the app's job object and goes with it; a moment lets it take the quit cleanly.
        std::thread::sleep(std::time::Duration::from_millis(60));
    }

    fn on_close_requested(&mut self, ctx: &egui::Context) {
        if win::running() && self.s.bool("close_to_tray") {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.s.save();
            win::hide_window(self.hwnd);
            if !self.s.bool("tray_notified") {
                self.s.set("tray_notified", json!(true));
                self.s.save();
                win::notify("Audex", "Still playing here. Click the icon to open it, right-click to quit. Ctrl+Shift+O shows the overlay.");
            }
        } else {
            self.shutdown();
        }
    }

    /// This song's manual lyrics timing (+ = lines show sooner).
    fn lyr_offset(&self) -> f64 {
        self.current().and_then(|t| self.s.get("lyr_offsets").get(&t.id).and_then(Value::as_f64)).unwrap_or(0.0)
    }

    fn lyr_nudge(&mut self, d: f64) {
        let Some(id) = self.current().map(|t| t.id.clone()) else { return };
        let mut offs = self.s.get("lyr_offsets").as_object().cloned().unwrap_or_default();
        let v = ((offs.get(&id).and_then(Value::as_f64).unwrap_or(0.0) + d) * 100.0).round() / 100.0;
        if v.abs() < 0.01 {
            offs.remove(&id);
        } else {
            offs.insert(id, json!(v));
        }
        while offs.len() > 300 {
            let k = offs.keys().next().cloned().unwrap();
            offs.remove(&k);
        }
        self.s.set("lyr_offsets", Value::Object(offs));
        self.save();
        let how = if v < 0.0 { "  (later)" } else if v > 0.0 { "  (earlier)" } else { "" };
        self.toast(&format!("Lyrics timing {v:+.1}s{how}"), 1.5);
    }

    /// Song position for lyrics, with this song's manual sync offset.
    fn lyr_pos(&self) -> f64 {
        self.pos + 0.15 + self.lyr_offset()
    }


    fn vol_step(&mut self, d: f64) {
        let v = (self.s.f64("volume") + d).clamp(0.0, 100.0);
        self.set_volume(v);
        self.s.save();
        self.toast(&format!("Volume {}%", v.round()), 1.2);
    }

    fn save(&mut self) {
        self.s.set("last_queue", Value::Array(self.queue.iter().take(300).map(Item::to_value).collect()));
        self.s.set("last_index", json!(self.index));
        self.s.save();
    }

    fn go(&mut self, p: Page) {
        if self.page != p {
            self.back.push(self.page);
            if self.back.len() > 30 {
                self.back.remove(0);
            }
        }
        self.page = p;
        if p == Page::Home && self.home_state == 0 {
            self.load_home();
        }
        if p == Page::Library && self.x.lib_tab == 1 && self.authed && self.my_playlists.is_none() {
            self.refresh_account_library();
        }
        self.update_viz();
    }

    // ------------------------------------------------------------------ playback
    fn current(&self) -> Option<&Item> {
        if self.index >= 0 { self.queue.get(self.index as usize) } else { None }
    }

    fn up_next(&self, n: usize) -> Vec<(usize, Item)> {
        let from = (self.index + 1).max(0) as usize;
        (from..self.queue.len().min(from + n)).map(|j| (j, self.queue[j].clone())).collect()
    }

    fn flush_play(&mut self) {
        if let Some(r) = self.rec.take() {
            if r.listened >= 30.0 {
                let row = json!({"t": r.started as i64, "s": r.listened as i64, "id": r.item.id, "title": r.item.title,
                                 "artist": r.item.artist, "thumb": r.item.thumb});
                use std::io::Write;
                if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(core::data("plays.jsonl")) {
                    let _ = writeln!(f, "{row}");
                }
            }
        }
    }

    fn play_now(&mut self, it: &Item) {
        self.queue = vec![it.clone()];
        self.play_index(0);
    }

    fn play_list(&mut self, list: &[Item], i: usize) {
        self.queue = list.iter().filter(|x| x.is_song()).cloned().collect();
        let id = &list[i].id;
        let j = self.queue.iter().position(|x| &x.id == id).unwrap_or(0);
        self.play_index(j);
    }

    fn enqueue(&mut self, it: &Item, next: bool) {
        if next && self.index >= 0 {
            self.queue.insert(self.index as usize + 1, it.clone());
        } else {
            self.queue.push(it.clone());
        }
        self.toast(if next { "Playing next" } else { "Added to queue" }, 2.0);
        self.prefetch();
        if self.index < 0 {
            self.play_index(self.queue.len() - 1);
        } else {
            self.lt_acted(None);
        }
    }

    fn play_index(&mut self, i: usize) {
        if i >= self.queue.len() {
            return;
        }
        self.flush_play();
        self.index = i as isize;
        let t = self.queue[i].clone();
        self.rec = Some(PlayRec { item: t.clone(), started: core::now(), listened: 0.0 });
        self.start_track(&t.id);
        self.pos = 0.0;
        self.last_pos = 0.0;
        self.dur = core::secs(&t.dur);
        self.paused = false;
        self.loading = true;
        if self.s.bool("notify_track") && !self.focused {
            win::notify(if t.artist.is_empty() { " " } else { &t.artist }, &core::short(&t.title, 60));
        }
        win::tooltip(&format!("{} – {}", t.title, t.artist));
        // history
        let mut h: Vec<Value> = self.s.get("history").as_array().cloned().unwrap_or_default();
        h.retain(|x| x["id"].as_str() != Some(&t.id));
        let mut rec = Item { kind: "song".into(), ..t.clone() };
        rec.svid.clear();
        h.insert(0, rec.to_value());
        h.truncate(60);
        self.s.set("history", Value::Array(h));
        self.save();
        if self.s.bool("autoplay") && self.queue.len() - i <= 2 && !self.lt_follower() {
            self.fetch_radio();
        }
        self.prefetch();
        self.load_lyrics();
        self.lt_acted(Some(false));
    }

    fn start_track(&mut self, vid: &str) {
        self.load_token += 1;
        let token = self.load_token;
        if let Some(hit) = self.res.get(vid) {
            self.send(Cmd::Load { url: hit.url, ua: hit.ua, direct: true });
            self.load_wait = None;
        } else if self.res.available() {
            self.load_wait = Some((token, core::now() + 12.0, vid.to_string()));
            let tx = self.jobs_tx.clone();
            let ctx = self.ctx.clone();
            self.res.resolve(vid, 0, Some(Box::new(move |r| {
                let _ = tx.send(Box::new(move |a: &mut App| a.loaded(token, r)));
                ctx.request_repaint_of(egui::ViewportId::ROOT);
            })));
        } else {
            self.send(Cmd::Load { url: format!("https://music.youtube.com/watch?v={vid}"), ua: String::new(), direct: false });
        }
    }

    fn loaded(&mut self, token: u64, r: Option<crate::resolve::Stream>) {
        let Some((t, _, vid)) = self.load_wait.clone() else { return };
        if t != token {
            return;
        }
        self.load_wait = None;
        match r {
            Some(s) => self.send(Cmd::Load { url: s.url, ua: s.ua, direct: true }),
            None => {
                if let Some(why) = self.res.error(&vid).and_then(|e| explain_play_error(&e)) {
                    self.toast(&why, 7.0);
                }
                self.send(Cmd::Load { url: format!("https://music.youtube.com/watch?v={vid}"), ua: String::new(), direct: false });
            }
        }
    }

    fn upcoming(&mut self) -> Vec<usize> {
        if self.queue.is_empty() {
            return vec![];
        }
        if self.s.bool("shuffle") && self.queue.len() > 1 {
            let bad = |n: Option<usize>| n.is_none_or(|n| n as isize == self.index || n >= self.queue.len());
            if bad(self.shuffle_next) {
                use rand::Rng;
                let mut r = rand::thread_rng();
                loop {
                    let j = r.gen_range(0..self.queue.len());
                    if j as isize != self.index {
                        self.shuffle_next = Some(j);
                        break;
                    }
                }
            }
            return vec![self.shuffle_next.unwrap()];
        }
        [self.index + 1, self.index + 2].into_iter().filter(|j| *j >= 0 && (*j as usize) < self.queue.len()).map(|j| j as usize).collect()
    }

    fn prefetch(&mut self) {
        for j in self.upcoming() {
            let id = self.queue[j].id.clone();
            self.res.resolve(&id, 1, None);
        }
    }

    fn fetch_radio(&mut self) {
        let Some(vid) = self.current().map(|t| t.id.clone()) else { return };
        if self.radio_loading.as_deref() == Some(&vid) {
            return;
        }
        self.radio_loading = Some(vid.clone());
        let v2 = vid.clone();
        self.task(move |yt| yt.watch(Some(&v2), None, true, 25), move |a, r| {
            if a.radio_loading.as_deref() == Some(&vid) {
                a.radio_loading = None;
            }
            let Ok(w) = r else {
                core::log(format!("radio failed: {}", r.err().unwrap_or_default()));
                return;
            };
            if !a.queue.iter().any(|t| t.id == vid) {
                return;
            }
            let have: std::collections::HashSet<String> = a.queue.iter().map(|t| t.id.clone()).collect();
            let new: Vec<Item> = w.tracks.into_iter().filter(|t| !have.contains(&t.id)).collect();
            let any = !new.is_empty();
            a.queue.extend(new);
            a.prefetch();
            if a.pending_next {
                a.pending_next = false;
                if any {
                    a.play_index((a.index + 1) as usize);
                }
            }
        });
    }

    fn next(&mut self, auto: bool) {
        if auto && self.lt_follower() {
            return; // in a room, only the player everyone follows moves on by itself
        }
        if self.queue.is_empty() {
            return;
        }
        if auto && self.sleep_eos {
            self.sleep_eos = false;
            self.toast("Sleep timer: stopped after the song. Good night", 6.0);
            self.send(Cmd::Stop);
            return;
        }
        let rep = self.s.str("repeat");
        if auto && rep == "one" {
            self.play_index(self.index.max(0) as usize);
        } else if self.s.bool("shuffle") && self.queue.len() > 1 {
            let n = self.upcoming()[0];
            self.shuffle_next = None;
            self.play_index(n);
        } else if ((self.index + 1) as usize) < self.queue.len() {
            self.play_index((self.index + 1) as usize);
        } else if rep == "all" {
            self.play_index(0);
        } else if self.s.bool("autoplay") {
            self.pending_next = true;
            self.fetch_radio();
        } else if auto {
            self.send(Cmd::Stop);
        }
    }

    fn prev(&mut self) {
        if self.pos > 3.0 || self.index <= 0 {
            self.seek_to(0.0);
        } else {
            self.play_index((self.index - 1) as usize);
        }
    }

    fn seek_to(&mut self, t: f64) {
        self.pos = t;
        self.last_pos = t;
        self.send(Cmd::Seek(t));
        self.lt_acted(None);
    }

    fn toggle(&mut self) {
        if self.index < 0 {
            if !self.queue.is_empty() {
                self.play_index(0);
            }
            return;
        }
        if self.idle && self.paused || self.idle && !self.loading {
            self.play_index(self.index as usize);
            return;
        }
        let was_playing = !self.paused;
        self.send(Cmd::Toggle);
        self.paused = !self.paused;
        self.lt_acted(Some(was_playing));
    }

    fn start_radio(&mut self, it: &Item) {
        self.toast(&format!("Starting radio from {}…", core::short(&it.title, 40)), 3.0);
        let it2 = it.clone();
        let id = it.id.clone();
        self.task(move |yt| yt.watch(Some(&id), None, true, 50), move |a, r| match r {
            Ok(w) => {
                let mut q = vec![Item { kind: "song".into(), ..it2.clone() }];
                q.extend(w.tracks.into_iter().filter(|t| t.id != it2.id));
                a.queue = q;
                a.play_index(0);
            }
            Err(e) => a.toast(&format!("Couldn't start radio: {e}"), 5.0),
        });
    }

    fn set_volume(&mut self, v: f64) {
        self.s.set("volume", json!(v.round() as i64));
        self.send(Cmd::Volume(v));
    }

    fn handle_events(&mut self) {
        while let Ok(ev) = self.events.try_recv() {
            match ev {
                Event::Status(st) => {
                    if let Some(p) = st.pos {
                        if self.seek_drag.is_none() {
                            if !st.paused && !st.idle {
                                let d = p - self.last_pos;
                                if (0.0..3.0).contains(&d) {
                                    if let Some(r) = &mut self.rec {
                                        r.listened += d;
                                    }
                                }
                            }
                            self.pos = p;
                            self.last_pos = p;
                        }
                    }
                    if let Some(d) = st.dur.filter(|d| *d > 0.0) {
                        self.dur = d;
                    }
                    self.paused = st.paused;
                    self.idle = st.idle;
                    self.loading = st.loading || st.buffering;
                    self.cf_status(&st);
                    self.lt_status(&st);
                }
                Event::Viz(v) => {
                    for (i, x) in v.iter().enumerate().take(10) {
                        let lvl = ((x + 60.0) / 50.0).clamp(0.0, 1.0);
                        self.viz[i] = if lvl > self.viz[i] { lvl } else { self.viz[i] * 0.82 + lvl * 0.18 };
                    }
                }
                Event::Ended(why) => {
                    if why == "failed-direct" {
                        if let Some(t) = self.current().cloned() {
                            core::log(format!("prefetched stream failed for {}, falling back", t.id));
                            self.res.drop_cached(&t.id);
                            self.send(Cmd::Load { url: format!("https://music.youtube.com/watch?v={}", t.id), ua: String::new(), direct: false });
                        }
                        continue;
                    }
                    if why == "failed" {
                        let why = self.current().and_then(|t| self.res.error(&t.id)).and_then(|e| explain_play_error(&e));
                        self.fails += 1;
                        core::log(format!("playback failed ({} in a row): {}", self.fails, why.clone().unwrap_or("unknown".into())));
                        if self.fails >= 3 {
                            self.fails = 0;
                            self.toast(&format!("Playback keeps failing. {}", why.unwrap_or("Details are in audex.log in the data folder (Settings → App).".into())), 12.0);
                            continue;
                        }
                        self.toast(&why.map(|w| format!("{w}  Skipping…")).unwrap_or("Couldn't play that one, skipping".into()), 6.0);
                    } else {
                        self.fails = 0;
                    }
                    self.next(true);
                }
                Event::Fatal(e) => {
                    self.toast(&e, 30.0);
                    self.eng = None;
                }
            }
        }
        // the stream lookup is taking too long: let mpv find it itself
        if let Some((t, at, _)) = &self.load_wait {
            if core::now() > *at {
                let t = *t;
                self.loaded(t, None);
            }
        }
        // sleep timer (fades out over 12 s)
        if let Some(at) = self.sleep_at {
            if core::now() >= at && self.fade_step.is_none() {
                self.sleep_at = None;
                self.fade_step = Some((0, core::now()));
            }
        }
        if let Some((step, t)) = self.fade_step {
            if core::now() - t >= 0.5 {
                let vol = self.s.f64("volume");
                if step < 24 {
                    self.send(Cmd::Volume(vol * (1.0 - (step + 1) as f64 / 24.0)));
                    self.fade_step = Some((step + 1, core::now()));
                } else {
                    self.fade_step = None;
                    self.send(Cmd::Pause(true));
                    self.send(Cmd::Volume(vol));
                    self.toast("Sleep timer: music paused. Good night", 6.0);
                }
            }
            self.ctx.request_repaint_after(std::time::Duration::from_millis(500));
        }
        if let Some(t) = self.eq_dirty {
            if core::now() >= t {
                self.eq_dirty = None;
                self.send(Cmd::Af(mpv::af_chain(&self.s, self.viz_on)));
                self.s.save();
            }
        }
    }

    // ------------------------------------------------------------------ data loading
    fn do_search(&mut self) {
        let q = self.query.trim().to_string();
        if q.is_empty() {
            return;
        }
        if let Some((kind, id)) = ytm::parse_link(&q) {
            self.open_link(&kind, &id);
            return;
        }
        self.go(Page::Search);
        self.search_for = q.clone();
        self.searching = true;
        self.search_token += 1;
        let tok = self.search_token;
        let kind = self.search_kind;
        self.task(move |yt| yt.search(&q, kind, 40), move |a, r| {
            if a.search_token != tok {
                return;
            }
            a.searching = false;
            match r {
                Ok(v) => a.results = v,
                Err(e) => {
                    a.results.clear();
                    a.toast(&format!("Search failed: {e}"), 5.0);
                }
            }
        });
    }

    fn open_link(&mut self, kind: &str, id: &str) {
        match kind {
            "song" => {
                let id = id.to_string();
                self.task(move |yt| yt.song_details(&id), |a, r| match r {
                    Ok(it) => a.start_radio(&it),
                    Err(e) => a.toast(&format!("Couldn't open that link: {e}"), 5.0),
                });
            }
            "artist" => self.open_artist(id),
            k => self.open_collection(&Item { kind: k.into(), id: id.into(), ..Default::default() }),
        }
    }

    fn open_item(&mut self, it: &Item) {
        match it.kind.as_str() {
            "song" | "video" => self.start_radio(it),
            "artist" => self.open_artist_named(&it.id, &it.title),
            _ => self.open_collection(it),
        }
    }

    fn open_collection(&mut self, it: &Item) {
        self.coll = Some(Collection { kind: it.kind.clone(), id: it.id.clone(), title: it.title.clone(), artist: it.artist.clone(),
                                      thumb: it.thumb.clone(), ..Default::default() });
        self.coll_loading = true;
        self.go(Page::Collection);
        let it = it.clone();
        self.task(move |yt| {
            if it.kind == "album" || it.id.starts_with("MPREb") {
                yt.album(&it.id)
            } else if it.id == "LM" {
                yt.liked_songs(2000)
            } else {
                yt.playlist(&it.id, 2000)
            }
        }, |a, r| {
            a.coll_loading = false;
            match r {
                Ok(mut c) => {
                    if let Some(old) = &a.coll {
                        if c.thumb.is_none() {
                            c.thumb = old.thumb.clone();
                        }
                    }
                    for t in &mut c.tracks {
                        if t.thumb.is_none() {
                            t.thumb = c.thumb.clone();
                        }
                    }
                    a.coll = Some(c);
                }
                Err(e) => a.toast(&format!("Couldn't open it: {e}"), 5.0),
            }
        });
    }

    fn load_lyrics(&mut self) {
        let Some(t) = self.current().cloned() else { return };
        if self.lyr.as_ref().is_some_and(|l| l.0 == t.id) || self.lyr_loading.as_deref() == Some(&t.id) {
            return;
        }
        self.lyr = None;
        self.lyr_loading = Some(t.id.clone());
        self.lyr_follow = true;
        let t2 = t.clone();
        self.task(move |yt| Ok(lyrics::fetch(&yt, &t2)), move |a, r| {
            if a.lyr_loading.as_deref() == Some(&t.id) {
                a.lyr_loading = None;
            }
            if a.current().is_some_and(|c| c.id == t.id) {
                a.lyr = Some((t.id.clone(), r.ok().flatten()));
            }
        });
    }

    // ------------------------------------------------------------------ library
    fn saved(&self) -> Vec<Item> {
        self.s.get("saved").as_array().map(|a| a.iter().filter_map(Item::from_value).collect()).unwrap_or_default()
    }

    fn is_saved(&self, it: &Item) -> bool {
        self.s.get("saved").as_array().is_some_and(|a| a.iter().any(|x| x["id"].as_str() == Some(&it.id)))
    }

    fn toggle_saved(&mut self, it: &Item) {
        let mut a: Vec<Value> = self.s.get("saved").as_array().cloned().unwrap_or_default();
        let on = if let Some(i) = a.iter().position(|x| x["id"].as_str() == Some(&it.id)) {
            a.remove(i);
            false
        } else {
            a.insert(0, it.to_value());
            true
        };
        self.s.set("saved", Value::Array(a));
        self.s.save();
        let what = if it.is_song() { "Liked songs" } else { "your Library" };
        self.toast(&if on { format!("Saved to {what}") } else { format!("Removed from {what}") }, 2.0);
        if it.is_song() && self.authed {
            let id = it.id.clone();
            self.task(move |yt| yt.rate_song(&id, on), |_, r| {
                if let Err(e) = r {
                    core::log(format!("rate failed: {e}"));
                }
            });
        }
    }

    fn set_theme(&mut self, name: &str) {
        self.s.set("theme", json!(name));
        self.s.save();
        self.pal = Pal::of(name);
        apply_style(&self.ctx, &self.pal);
    }

    // ------------------------------------------------------------------ widgets
    fn icon_btn(&self, ui: &mut Ui, glyph: &str, size: f32, color: Color32, bx: f32, tip: &str) -> Response {
        let (rect, resp) = ui.allocate_exact_size(vec2(bx, bx), Sense::click());
        if resp.hovered() {
            ui.painter().rect_filled(rect, 9.0, self.pal.hover);
        }
        ui.painter().text(rect.center(), Align2::CENTER_CENTER, glyph, icon_font(size, false), color);
        let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
        if tip.is_empty() { resp } else { resp.on_hover_text(tip) }
    }

    fn cover(&mut self, ui: &mut Ui, rect: Rect, url: Option<&str>, px: u32, radius: f32) {
        let p = self.pal;
        match url.map(|u| key(u, px)).and_then(|u| self.img.get(&u)) {
            Some((tex, _)) => {
                egui::Image::new((tex, rect.size())).corner_radius(radius).paint_at(ui, rect);
            }
            None => {
                ui.painter().rect_filled(rect, radius, p.card2);
                ui.painter().text(rect.center(), Align2::CENTER_CENTER, ph::MUSIC_NOTES, icon_font(rect.width() * 0.32, false), p.faint);
            }
        }
    }

    fn item_menu(&mut self, ui: &mut Ui, it: &Item) {
        let saved = self.is_saved(it);
        if it.is_song() {
            if ui.button(format!("{}  Play", ph::PLAY)).clicked() {
                self.play_now(it);
                ui.close();
            }
            if ui.button(format!("{}  Start radio", ph::RADIO)).clicked() {
                self.start_radio(it);
                ui.close();
            }
            if ui.button(format!("{}  Play next", ph::QUEUE)).clicked() {
                self.enqueue(it, true);
                ui.close();
            }
            if ui.button(format!("{}  Add to queue", ph::LIST_PLUS)).clicked() {
                self.enqueue(it, false);
                ui.close();
            }
            ui.separator();
            self.playlist_menu(ui, std::slice::from_ref(it));
            let in_mine = self.page == Page::Collection && !it.svid.is_empty()
                && self.coll.as_ref().is_some_and(|c| c.owned && c.tracks.iter().any(|t| t.svid == it.svid));
            if in_mine && ui.button(format!("{}  Remove from this playlist", ph::TRASH)).clicked() {
                self.remove_from_playlist(it);
                ui.close();
            }
            if ui.button(format!("{}  Go to artist", ph::USER)).clicked() {
                self.go_to_artist(it);
                ui.close();
            }
            if ui.button(format!("{}  {}", ph::HEART, if saved { "Remove from library" } else { "Save to library" })).clicked() {
                self.toggle_saved(it);
                ui.close();
            }
            if ui.button(format!("{}  Download MP3", ph::DOWNLOAD_SIMPLE)).clicked() {
                self.download(std::slice::from_ref(it));
                ui.close();
            }
        } else if it.kind == "artist" {
            if ui.button(format!("{}  Open", ph::USER)).clicked() {
                self.open_artist_named(&it.id, &it.title);
                ui.close();
            }
        } else {
            if ui.button(format!("{}  Open", ph::PLAYLIST)).clicked() {
                self.open_collection(it);
                ui.close();
            }
            if ui.button(format!("{}  Play", ph::PLAY)).clicked() {
                self.play_item_collection(it, false);
                ui.close();
            }
            if ui.button(format!("{}  Shuffle play", ph::SHUFFLE)).clicked() {
                self.play_item_collection(it, true);
                ui.close();
            }
            ui.separator();
            if ui.button(format!("{}  {}", ph::PUSH_PIN, if saved { "Remove from library" } else { "Save to library" })).clicked() {
                self.toggle_saved(it);
                ui.close();
            }
            if ui.button(format!("{}  Download all as MP3", ph::DOWNLOAD_SIMPLE)).clicked() {
                self.download_collection(it);
                ui.close();
            }
        }
        if ui.button(format!("{}  Copy link", ph::LINK)).clicked() {
            ui.ctx().copy_text(it.link());
            self.toast("Link copied", 1.5);
            ui.close();
        }
        if it.kind == "playlist" && self.x.own.contains(&it.id) {
            ui.separator();
            if ui.button(RichText::new(format!("{}  Delete playlist…", ph::TRASH)).color(self.danger_text())).clicked() {
                self.delete_playlist(it);
                ui.close();
            }
        }
    }

    /// Fetch a playlist / album and play it (from the menu, without opening it).
    fn play_item_collection(&mut self, it: &Item, shuffle: bool) {
        let it = it.clone();
        self.toast("Loading…", 2.0);
        self.task(move |yt| if it.kind == "album" || it.id.starts_with("MPREb") { yt.album(&it.id) } else if it.id == "LM" { yt.liked_songs(2000) } else { yt.playlist(&it.id, 2000) },
            move |a, r| match r {
                Ok(c) if !c.tracks.is_empty() => {
                    a.s.set("shuffle", json!(shuffle));
                    a.shuffle_next = None;
                    let mut t = c.tracks;
                    for x in &mut t {
                        if x.thumb.is_none() {
                            x.thumb = c.thumb.clone();
                        }
                    }
                    let i = if shuffle { use rand::Rng; rand::thread_rng().gen_range(0..t.len()) } else { 0 };
                    a.play_list(&t, i);
                }
                Ok(_) => a.toast("It's empty", 2.0),
                Err(e) => a.toast(&format!("Couldn't load it: {e}"), 5.0),
            });
    }

    fn go_to_artist(&mut self, it: &Item) {
        // the first name of "A, B & C feat. D"
        static SPLIT: once_cell::sync::Lazy<regex::Regex> =
            once_cell::sync::Lazy::new(|| regex::Regex::new(r"(?i),| & | x | feat\.? | ft\.? ").unwrap());
        let name = SPLIT.split(&it.artist).next().unwrap_or("").trim().to_string();
        if !it.aid.is_empty() {
            let a = it.aid.clone();
            self.open_artist_named(&a, &name);
            return;
        }
        // no artist id (e.g. from history): look the name up
        if name.is_empty() {
            return;
        }
        let n2 = name.clone();
        self.task(move |yt| yt.search(&name, "artists", 1), move |a, r| match r.ok().and_then(|v| v.into_iter().next()) {
            Some(x) => a.open_artist_named(&x.id, &n2),
            None => a.toast("Couldn't find that artist", 3.0),
        });
    }

    /// A list of songs; clicking one plays the list from there.
    fn track_rows(&mut self, ui: &mut Ui, list: &[Item], numbered: bool, queue_rows: bool) {
        let p = self.pal;
        let w = ui.available_width();
        let cur = self.current().map(|t| t.id.clone());
        let mut remove = None;
        for (i, it) in list.iter().enumerate() {
            let (rect, resp) = ui.allocate_exact_size(vec2(w, 56.0), Sense::click());
            if !ui.is_rect_visible(rect) {
                continue;
            }
            let playing = cur.as_deref() == Some(&it.id) && (!queue_rows || i as isize == self.index);
            if resp.hovered() || playing {
                ui.painter().rect_filled(rect, 12.0, if playing { mix(p.card, p.accent, 0.10) } else { p.hover });
            }
            let mut x = rect.left() + 10.0;
            if numbered {
                let n = if playing { ph::SPEAKER_HIGH.to_string() } else { (i + 1).to_string() };
                ui.painter().text(pos2(x + 12.0, rect.center().y), Align2::CENTER_CENTER, n, body(13.0), if playing { p.accent } else { p.faint });
                x += 32.0;
            }
            let cr = Rect::from_min_size(pos2(x, rect.top() + 8.0), vec2(40.0, 40.0));
            self.cover(ui, cr, it.thumb.as_deref(), 120, if it.kind == "artist" { 20.0 } else { 8.0 });
            x += 54.0;
            let right_w = 70.0 + if queue_rows { 36.0 } else { 0.0 };
            let avail = rect.right() - x - right_w;
            let (tw, aw) = if avail > 520.0 { (avail * 0.55, avail * 0.40) } else { (avail, 0.0) };
            paint_line(ui, pos2(x, rect.top() + 10.0), &it.title, bold(14.0), if playing { p.accent } else { p.fg }, tw);
            paint_line(ui, pos2(x, rect.top() + 30.0), &it.artist, body(12.5), p.dim, tw);
            if aw > 0.0 && !it.album.is_empty() {
                paint_line(ui, pos2(x + tw + 16.0, rect.center().y - 8.0), &it.album, body(13.0), p.dim, aw - 16.0);
            }
            ui.painter().text(pos2(rect.right() - 14.0 - if queue_rows { 36.0 } else { 0.0 }, rect.center().y), Align2::RIGHT_CENTER,
                              &it.dur, body(12.5), p.dim);
            if queue_rows && resp.hovered() {
                let xr = Rect::from_center_size(pos2(rect.right() - 24.0, rect.center().y), vec2(28.0, 28.0));
                let xresp = ui.interact(xr, resp.id.with("x"), Sense::click());
                ui.painter().text(xr.center(), Align2::CENTER_CENTER, ph::X, icon_font(15.0, false), if xresp.hovered() { p.fg } else { p.dim });
                if xresp.clicked() {
                    remove = Some(i);
                    continue;
                }
            }
            if resp.clicked() {
                if !it.is_song() {
                    self.open_item(it);
                } else if queue_rows {
                    self.play_index(i);
                } else {
                    self.play_list(list, i);
                }
            }
            if resp.hovered() && it.is_song() {
                self.res.resolve(&it.id, 2, None);
            }
            resp.context_menu(|ui| self.item_menu(ui, it));
        }
        if let Some(i) = remove {
            self.queue.remove(i);
            if (i as isize) < self.index {
                self.index -= 1;
            } else if i as isize == self.index {
                if (i) < self.queue.len() {
                    self.play_index(i);
                } else {
                    self.index = -1;
                    self.send(Cmd::Stop);
                }
            }
            self.save();
            self.lt_acted(None);
        }
    }

    /// A square card (cover, title, subtitle). Returns true when clicked.
    fn card(&mut self, ui: &mut Ui, it: &Item, w: f32) {
        let p = self.pal;
        let (rect, resp) = ui.allocate_exact_size(vec2(w, w + 50.0), Sense::click());
        if !ui.is_rect_visible(rect) {
            return;
        }
        let cr = Rect::from_min_size(rect.min, vec2(w, w));
        let round = if it.kind == "artist" { w / 2.0 } else { 14.0 };
        self.cover(ui, cr, it.thumb.as_deref(), 300, round);
        if resp.hovered() {
            ui.painter().rect_filled(cr, round, Color32::from_black_alpha(60));
            let c = pos2(cr.right() - 26.0, cr.bottom() - 26.0);
            ui.painter().circle_filled(c, 18.0, p.accent);
            ui.painter().text(c + vec2(1.0, 0.0), Align2::CENTER_CENTER, ph::PLAY, icon_font(16.0, true), p.on_accent);
        }
        paint_line(ui, pos2(rect.left() + 2.0, cr.bottom() + 8.0), &it.title, bold(13.5), p.fg, w - 4.0);
        let sub = if it.kind == "artist" { "Artist".to_string() } else { it.artist.clone() };
        paint_line(ui, pos2(rect.left() + 2.0, cr.bottom() + 28.0), &sub, body(12.0), p.dim, w - 4.0);
        let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
        if resp.clicked() {
            self.open_item(it);
        }
        if resp.hovered() && it.is_song() {
            self.res.resolve(&it.id, 2, None);
        }
        resp.context_menu(|ui| self.item_menu(ui, it));
    }

    fn shelf(&mut self, ui: &mut Ui, title: &str, items: &[Item], salt: &str) {
        if items.is_empty() {
            return;
        }
        ui.add_space(18.0);
        ui.label(RichText::new(title).font(bold(19.0)).color(self.pal.fg));
        ui.add_space(10.0);
        self.shelf_row(ui, items, salt);
    }

    fn shelf_row(&mut self, ui: &mut Ui, items: &[Item], salt: &str) {
        egui::ScrollArea::horizontal().id_salt(salt).auto_shrink([false, true]).scroll_bar_visibility(egui::scroll_area::ScrollBarVisibility::VisibleWhenNeeded).show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 16.0;
                for it in items {
                    self.card(ui, it, 164.0);
                }
            });
        });
    }

    fn grid(&mut self, ui: &mut Ui, items: &[Item]) {
        let w = ui.available_width();
        let cols = ((w + 16.0) / (170.0 + 16.0)).floor().max(1.0) as usize;
        let cw = (w - 16.0 * (cols as f32 - 1.0)) / cols as f32;
        for row in items.chunks(cols) {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 16.0;
                for it in row {
                    self.card(ui, it, cw);
                }
            });
            ui.add_space(12.0);
        }
    }

    fn heading(&self, ui: &mut Ui, text: &str, sub: &str) {
        ui.label(RichText::new(text).font(bold(28.0)).color(self.pal.fg));
        if !sub.is_empty() {
            ui.label(RichText::new(sub).font(body(13.5)).color(self.pal.dim));
        }
        ui.add_space(8.0);
    }

    fn pill(&self, ui: &mut Ui, text: &str, on: bool) -> Response {
        let p = self.pal;
        let g = one_line(ui, text, bold(13.0), if on { p.on_accent } else { p.fg }, 400.0);
        let (rect, resp) = ui.allocate_exact_size(vec2(g.size().x + 28.0, 34.0), Sense::click());
        ui.painter().rect_filled(rect, 17.0, if on { p.accent } else if resp.hovered() { p.hover } else { p.card });
        if !on {
            ui.painter().rect_stroke(rect, 17.0, Stroke::new(1.0_f32, p.line), StrokeKind::Inside);
        }
        ui.painter().galley(rect.center() - g.size() / 2.0, g, p.fg);
        resp.on_hover_cursor(egui::CursorIcon::PointingHand)
    }

    fn spinner_text(&self, ui: &mut Ui, text: &str) {
        ui.horizontal(|ui| {
            ui.add(egui::Spinner::new().color(self.pal.accent));
            ui.label(RichText::new(text).color(self.pal.dim));
        });
    }

    // ------------------------------------------------------------------ layout
    fn top_bar(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let full = ui.max_rect();
        let flow = self.flow();
        let mut left_end = full.left();
        ui.horizontal_centered(|ui| {
            if !flow {
                let small = self.s.bool("sidebar_small");
                if self.icon_btn(ui, ph::SIDEBAR_SIMPLE, 18.0, p.dim, 34.0, if small { "Show sidebar" } else { "Compact sidebar" }).clicked() {
                    self.s.set("sidebar_small", json!(!small));
                    self.s.save();
                }
                ui.add_space(8.0);
            }
            let (r, _) = ui.allocate_exact_size(vec2(30.0, 30.0), Sense::hover());
            ui.painter().rect_filled(r, 8.0, p.accent);
            ui.painter().text(r.center(), Align2::CENTER_CENTER, ph::WAVEFORM, icon_font(18.0, true), p.on_accent);
            // the wordmark goes first when space is short, so search always has room
            if !flow || full.width() >= 1240.0 {
                ui.add_space(4.0);
                ui.label(RichText::new("Audex").font(bold(17.0)).color(p.fg));
            }
            if flow {
                ui.add_space(14.0);
                self.flow_nav(ui);
            }
            left_end = ui.min_rect().right();
        });
        // central search (Flow: in the room between the tabs and the pills)
        let sr = if flow {
            let x0 = left_end + 14.0;
            let x1 = (if self.x.tb_right_x > 0.0 { self.x.tb_right_x } else { full.right() - 420.0 }) - 14.0;
            // not enough room: the open tab drops its name (it stays highlighted); back when there's space
            if !self.x.flow_compact && x1 - x0 < 170.0 {
                self.x.flow_compact = true;
                ui.ctx().request_repaint();
            } else if self.x.flow_compact && x1 - x0 > 320.0 {
                self.x.flow_compact = false;
                ui.ctx().request_repaint();
            }
            let w = (x1 - x0).clamp(120.0, 460.0);
            Rect::from_min_size(pos2(x0 + ((x1 - x0 - 460.0) / 2.0).max(0.0), full.center().y - 21.0), vec2(w, 42.0))
        } else {
            // centred, but never under the pills on the right (Together, Update, …: where they started last frame)
            let w = (full.width() * 0.42).clamp(260.0, 620.0);
            let cx = full.center().x;
            let x1 = if self.x.tb_right_x > 0.0 { self.x.tb_right_x - 14.0 } else { f32::INFINITY };
            let fit = 2.0 * (x1 - cx);
            if fit >= w {
                Rect::from_center_size(full.center(), vec2(w, 42.0))
            } else if fit >= 260.0 {
                Rect::from_center_size(full.center(), vec2(fit, 42.0))
            } else {
                let x0 = (x1 - w).max(left_end + 14.0);
                Rect::from_min_max(pos2(x0, full.center().y - 21.0), pos2(x1.max(x0 + 120.0), full.center().y + 21.0))
            }
        };
        let sw = sr.width();
        ui.painter().rect_filled(sr, 14.0, p.side);
        ui.painter().rect_stroke(sr, 14.0, Stroke::new(1.0_f32, p.line), StrokeKind::Inside);
        ui.painter().text(pos2(sr.left() + 22.0, sr.center().y), Align2::CENTER_CENTER, ph::MAGNIFYING_GLASS, icon_font(16.0, false), p.faint);
        let hint = Rect::from_center_size(pos2(sr.right() - 36.0, sr.center().y), vec2(48.0, 22.0));
        if sw > 300.0 {
            ui.painter().rect_filled(hint, 6.0, p.card2);
            ui.painter().text(hint.center(), Align2::CENTER_CENTER, "Ctrl K", FontId::monospace(11.0), p.dim);
        }
        let er = Rect::from_min_max(pos2(sr.left() + 40.0, sr.top() + 4.0), pos2(sr.right() - if sw > 300.0 { 70.0 } else { 12.0 }, sr.bottom() - 4.0));
        let mut child = ui.new_child(egui::UiBuilder::new().max_rect(er).layout(egui::Layout::left_to_right(Align::Center)));
        let te = egui::TextEdit::singleline(&mut self.query)
            .hint_text(RichText::new("Search songs, artists, playlists… or paste a link").color(p.faint))
            .frame(false)
            .font(body(14.0))
            .text_color(p.fg)
            .desired_width(er.width())
            .id(egui::Id::new("search"));
        let r = child.add(te);
        if self.focus_search {
            self.focus_search = false;
            r.request_focus();
        }
        if r.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
            self.do_search();
        }
        // right side
        let right = Rect::from_min_max(pos2(sr.right() + 12.0, full.top()), full.max);
        let mut child = ui.new_child(egui::UiBuilder::new().max_rect(right).layout(egui::Layout::right_to_left(Align::Center)));
        let on = self.s.bool("panel_on");
        if self.top_pill(&mut child, ph::SIDEBAR, "Now playing panel", false, if on { p.accent } else { p.dim }).clicked() {
            self.s.set("panel_on", json!(!on));
            self.s.save();
        }
        child.add_space(8.0);
        // labels on the pills only when there's room; otherwise just their icons
        let wide = full.width() >= if flow { 1480.0 } else { 1240.0 };
        let ov = self.x.ov.on;
        if self.top_pill(&mut child, ph::PICTURE_IN_PICTURE, "Overlay", wide, if ov { p.accent } else { p.dim }).clicked() {
            self.toggle_overlay();
        }
        child.add_space(8.0);
        if self.top_pill(&mut child, ph::COFFEE, "Chill", wide, if self.chill { p.accent } else { p.dim }).clicked() {
            self.toggle_chill();
        }
        child.add_space(8.0);
        let tg = self.together_label();
        let r = self.top_pill(&mut child, ph::USERS_THREE, &tg, true, if self.together_on() { p.accent } else { p.dim });
        egui::Popup::menu(&r).show(|ui| self.together_menu(ui));
        // a new version downloaded: one click restarts into it
        if self.x.update_ready.is_some() {
            child.add_space(8.0);
            if self.update_pill(&mut child, wide).clicked() {
                self.apply_update();
            }
        }
        self.x.tb_right_x = child.min_rect().left();
    }

    fn flow(&self) -> bool {
        self.s.str("layout") == "Flow"
    }

    /// Flow layout: the pages as a capsule in the top bar; the open page shows its name.
    fn flow_nav(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let compact = self.x.flow_compact;
        let on_page = |pg: Page, cur: Page| pg == cur || (pg == Page::Library && cur == Page::Collection);
        let tabs: Vec<(Page, &str, &str, Option<Arc<egui::Galley>>)> = NAV.iter().map(|(pg, label, icon)| {
            let lab = on_page(*pg, self.page) && !compact;
            (*pg, *label, *icon, lab.then(|| one_line(ui, label, bold(13.0), p.on_accent, 200.0)))
        }).collect();
        let ws: Vec<f32> = tabs.iter().map(|t| t.3.as_ref().map_or(38.0, |g| 18.0 + 6.0 + g.size().x + 26.0)).collect();
        let total = ws.iter().sum::<f32>() + 2.0 * (ws.len() as f32 - 1.0) + 10.0;
        let (cap, _) = ui.allocate_exact_size(vec2(total, 44.0), Sense::hover());
        ui.painter().rect(cap, 22.0, p.side, Stroke::new(1.0_f32, p.line), StrokeKind::Inside);
        let mut x = cap.left() + 5.0;
        let mut go = None;
        for ((pg, label, icon, g), w) in tabs.into_iter().zip(ws) {
            let r = Rect::from_min_size(pos2(x, cap.top() + 5.0), vec2(w, 34.0));
            x += w + 2.0;
            let resp = ui.interact(r, ui.id().with(("flow", label)), Sense::click());
            let on = on_page(pg, self.page);
            let fill = if on { if resp.hovered() { mix(p.accent, p.fg, 0.15) } else { p.accent } } else if resp.hovered() { p.hover } else { Color32::TRANSPARENT };
            ui.painter().rect_filled(r, if g.is_some() { 17.0 } else { 12.0 }, fill);
            let ic = if on { p.on_accent } else { p.dim };
            match g {
                Some(g) => {
                    ui.painter().text(pos2(r.left() + 13.0 + 9.0, r.center().y), Align2::CENTER_CENTER, icon, icon_font(18.0, false), ic);
                    ui.painter().galley(pos2(r.left() + 13.0 + 18.0 + 6.0, r.center().y - g.size().y / 2.0), g, p.on_accent);
                }
                None => {
                    ui.painter().text(r.center(), Align2::CENTER_CENTER, icon, icon_font(18.0, false), ic);
                }
            }
            let resp = if on && !compact { resp } else { resp.on_hover_text(label) };
            if resp.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                go = Some(pg);
            }
        }
        if let Some(pg) = go {
            self.go(pg);
        }
    }

    /// The accent pill in the top bar while an update waits to be installed.
    fn update_pill(&self, ui: &mut Ui, wide: bool) -> Response {
        let p = self.pal;
        let label = if wide { "Restart to update" } else { "Update" };
        let g = one_line(ui, label, bold(13.0), p.on_accent, 200.0);
        let (r, resp) = ui.allocate_exact_size(vec2(g.size().x + 48.0, 36.0), Sense::click());
        let t = ui.ctx().animate_bool(resp.id, resp.hovered());
        ui.painter().rect_filled(r, 12.0, mix(p.accent, p.fg, 0.12 * t));
        ui.painter().text(pos2(r.left() + 20.0, r.center().y), Align2::CENTER_CENTER, ph::ARROW_CIRCLE_UP, icon_font(16.0, true), p.on_accent);
        ui.painter().galley(pos2(r.left() + 34.0, r.center().y - g.size().y / 2.0), g, p.on_accent);
        resp.on_hover_cursor(egui::CursorIcon::PointingHand)
            .on_hover_text("A new version of Audex is downloaded. Click to restart into it (it also installs when you quit).")
    }

    fn top_pill(&self, ui: &mut Ui, glyph: &str, label: &str, show_label: bool, icon_col: Color32) -> Response {
        let p = self.pal;
        let g = show_label.then(|| one_line(ui, label, bold(13.0), p.fg, 200.0));
        let w = g.as_ref().map_or(36.0, |g| g.size().x + 16.0 + 12.0 + 6.0 + 14.0);
        let (r, resp) = ui.allocate_exact_size(vec2(w, 36.0), Sense::click());
        ui.painter().rect(r, 12.0, if resp.hovered() { p.hover } else { p.side }, Stroke::new(1.0_f32, p.line), StrokeKind::Inside);
        match g {
            Some(g) => {
                ui.painter().text(pos2(r.left() + 20.0, r.center().y), Align2::CENTER_CENTER, glyph, icon_font(16.0, false), icon_col);
                ui.painter().galley(pos2(r.left() + 34.0, r.center().y - g.size().y / 2.0), g, p.fg);
            }
            None => {
                ui.painter().text(r.center(), Align2::CENTER_CENTER, glyph, icon_font(16.0, false), icon_col);
            }
        }
        let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
        if show_label { resp } else { resp.on_hover_text(label) }
    }

    fn sidebar(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let small = self.s.bool("sidebar_small");
        ui.add_space(10.0);
        for (pg, label, ic) in NAV {
            let on = self.page == pg || (pg == Page::Library && self.page == Page::Collection);
            let w = ui.available_width();
            let (rect, resp) = ui.allocate_exact_size(vec2(w, 38.0), Sense::click());
            if on {
                ui.painter().rect_filled(rect, 11.0, mix(p.side, p.fg, 0.07));
                ui.painter().rect_stroke(rect, 11.0, Stroke::new(1.0_f32, p.line), StrokeKind::Inside);
            } else if resp.hovered() {
                ui.painter().rect_filled(rect, 11.0, p.hover);
            }
            let col = if on { p.fg } else { p.dim };
            if small {
                ui.painter().text(rect.center(), Align2::CENTER_CENTER, ic, icon_font(19.0, false), if on { p.accent } else { p.dim });
            } else {
                ui.painter().text(pos2(rect.left() + 22.0, rect.center().y), Align2::CENTER_CENTER, ic, icon_font(18.0, false), if on { p.accent } else { p.dim });
                ui.painter().text(pos2(rect.left() + 42.0, rect.center().y), Align2::LEFT_CENTER, label, bold(13.5), col);
                if pg == Page::Eq && self.s.bool("eq_enabled") {
                    ui.painter().circle_filled(pos2(rect.right() - 16.0, rect.center().y), 3.5, p.accent);
                }
            }
            let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
            let resp = if small { resp.on_hover_text(label) } else { resp };
            if resp.clicked() {
                self.go(pg);
            }
            ui.add_space(2.0);
        }
        if !small {
            ui.add_space(18.0);
            ui.label(RichText::new("   Pinned").font(bold(12.0)).color(p.faint));
            ui.add_space(4.0);
            let pins: Vec<Item> = self.saved().into_iter().filter(|x| x.kind == "playlist" || x.kind == "album").take(7).collect();
            if pins.is_empty() {
                ui.label(RichText::new("   Save a playlist or album\n   and it shows up here.").font(body(12.0)).color(p.faint));
            }
            let cols = [p.accent, p.accent2, Color32::from_rgb(0xff, 0x5d, 0x73), Color32::from_rgb(0xff, 0xb5, 0x47),
                        Color32::from_rgb(0x3d, 0xff, 0xb0), Color32::from_rgb(0x4d, 0xa3, 0xff), Color32::from_rgb(0xc0, 0x84, 0xfc)];
            for (i, it) in pins.iter().enumerate() {
                let w = ui.available_width();
                let (rect, resp) = ui.allocate_exact_size(vec2(w, 32.0), Sense::click());
                if resp.hovered() {
                    ui.painter().rect_filled(rect, 10.0, p.hover);
                }
                ui.painter().circle_filled(pos2(rect.left() + 16.0, rect.center().y), 4.0, cols[i % cols.len()]);
                paint_line(ui, pos2(rect.left() + 32.0, rect.center().y - 9.0), &it.title, body(13.0), p.dim, w - 40.0);
                if resp.clicked() {
                    self.open_collection(it);
                }
                resp.context_menu(|ui| self.item_menu(ui, it));
            }
        }
    }

    fn panel(&mut self, ui: &mut Ui) {
        let p = self.pal;
        ui.add_space(16.0);
        ui.label(RichText::new("Now playing").font(bold(11.5)).color(p.faint));
        ui.add_space(8.0);
        let t = self.current().cloned();
        let w = ui.available_width();
        let (r, resp) = ui.allocate_exact_size(vec2(w, w), Sense::click());
        self.cover(ui, r, t.as_ref().and_then(|t| t.thumb.as_deref()), 544, 16.0);
        if resp.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
            self.go(Page::Now);
        }
        ui.add_space(10.0);
        ui.add(egui::Label::new(RichText::new(t.as_ref().map_or("Nothing playing", |t| t.title.as_str())).font(bold(16.0)).color(p.fg)).wrap());
        if let Some(t) = &t {
            ui.label(RichText::new(core::short(&t.artist, 34)).font(body(13.0)).color(p.dim));
        }
        ui.add_space(14.0);
        ui.label(RichText::new("Up next").font(bold(11.5)).color(p.faint));
        ui.add_space(4.0);
        let nxt = self.up_next(7);
        if nxt.is_empty() {
            ui.label(RichText::new("Nothing queued").font(body(12.0)).color(p.faint));
        }
        for (j, it) in nxt {
            let (rect, resp) = ui.allocate_exact_size(vec2(w, 50.0), Sense::click());
            if resp.hovered() {
                ui.painter().rect_filled(rect, 10.0, p.hover);
            }
            self.cover(ui, Rect::from_min_size(rect.min + vec2(6.0, 6.0), vec2(38.0, 38.0)), it.thumb.as_deref(), 120, 7.0);
            paint_line(ui, rect.min + vec2(54.0, 8.0), &it.title, bold(13.0), p.fg, w - 60.0);
            paint_line(ui, rect.min + vec2(54.0, 27.0), &it.artist, body(12.0), p.dim, w - 60.0);
            if resp.clicked() {
                self.play_index(j);
            }
            resp.context_menu(|ui| self.item_menu(ui, &it));
        }
    }

    fn seek_bar(&mut self, ui: &mut Ui, rect: Rect) {
        let p = self.pal;
        let resp = ui.interact(rect.expand2(vec2(0.0, 6.0)), egui::Id::new("seek"), Sense::click_and_drag());
        let frac_at = |x: f32| ((x - rect.left()) / rect.width()).clamp(0.0, 1.0) as f64;
        if (resp.dragged() || resp.drag_started() || resp.is_pointer_button_down_on()) && self.dur > 0.0 {
            if let Some(pp) = resp.interact_pointer_pos() {
                self.seek_drag = Some(frac_at(pp.x) * self.dur);
            }
        }
        if (resp.drag_stopped() || resp.clicked()) && self.dur > 0.0 {
            if let Some(t) = self.seek_drag.take() {
                self.seek_to(t);
            }
        }
        let pos = self.seek_drag.unwrap_or(self.pos);
        let f = if self.dur > 0.0 { (pos / self.dur).clamp(0.0, 1.0) as f32 } else { 0.0 };
        let hot = resp.hovered() || self.seek_drag.is_some();
        let h = if hot { 6.0 } else { 4.0 };
        let bar = Rect::from_center_size(rect.center(), vec2(rect.width(), h));
        ui.painter().rect_filled(bar, h / 2.0, mix(p.side, p.fg, 0.14));
        let fill = Rect::from_min_max(bar.min, pos2(bar.left() + bar.width() * f, bar.bottom()));
        ui.painter().rect_filled(fill, h / 2.0, if hot { p.accent } else { p.fg });
        if hot {
            ui.painter().circle_filled(pos2(fill.right(), bar.center().y), 6.5, p.fg);
        }
    }

    fn vol_bar(&mut self, ui: &mut Ui, rect: Rect) {
        let p = self.pal;
        let resp = ui.interact(rect.expand2(vec2(0.0, 6.0)), egui::Id::new("vol"), Sense::click_and_drag());
        if resp.dragged() || resp.clicked() || resp.is_pointer_button_down_on() {
            if let Some(pp) = resp.interact_pointer_pos() {
                let v = (((pp.x - rect.left()) / rect.width()).clamp(0.0, 1.0) * 100.0) as f64;
                self.set_volume(v);
                self.vol_drag = true;
                if self.muted {
                    self.muted = false;
                    self.send(Cmd::Mute(false));
                }
            }
        } else if self.vol_drag {
            self.vol_drag = false;
            self.s.save();
        }
        if resp.hovered() {
            let d = ui.input(|i| i.smooth_scroll_delta.y);
            if d.abs() > 0.5 {
                let v = (self.s.f64("volume") + d as f64 / 12.0).clamp(0.0, 100.0);
                self.set_volume(v);
                self.s.save();
            }
        }
        let f = (self.s.f64("volume") / 100.0) as f32;
        let bar = Rect::from_center_size(rect.center(), vec2(rect.width(), 4.0));
        ui.painter().rect_filled(bar, 2.0, mix(p.side, p.fg, 0.14));
        let fill = Rect::from_min_max(bar.min, pos2(bar.left() + bar.width() * f, bar.bottom()));
        ui.painter().rect_filled(fill, 2.0, if self.muted { p.faint } else { p.fg });
        if resp.hovered() || self.vol_drag {
            ui.painter().circle_filled(pos2(fill.right(), bar.center().y), 6.0, p.fg);
        }
    }

    fn player(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let full = ui.max_rect();
        let t = self.current().cloned();
        // left: cover, title, like
        let cr = Rect::from_min_size(pos2(full.left() + 14.0, full.center().y - 28.0), vec2(56.0, 56.0));
        let resp = ui.interact(cr, egui::Id::new("pcover"), Sense::click());
        self.cover(ui, cr, t.as_ref().and_then(|t| t.thumb.as_deref()), 120, 10.0);
        if resp.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
            self.go(Page::Now);
        }
        let mid_w = (full.width() * 0.38).clamp(300.0, 640.0);
        let mid = Rect::from_center_size(full.center(), vec2(mid_w, full.height()));
        let text_w = (mid.left() - cr.right() - 100.0).max(60.0);
        let (title, artist) = t.as_ref().map_or(("Nothing playing".to_string(), "Pick a song to start".to_string()), |t| (t.title.clone(), t.artist.clone()));
        let tr = paint_line(ui, pos2(cr.right() + 12.0, cr.top() + 8.0), &title, bold(14.0), p.fg, text_w);
        let ar = paint_line(ui, pos2(cr.right() + 12.0, cr.top() + 30.0), &artist, body(12.5), p.dim, text_w);
        if ui.interact(tr, egui::Id::new("ptitle"), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
            self.go(Page::Now);
        }
        if let Some(t) = &t {
            if ui.interact(ar, egui::Id::new("partist"), Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                self.go_to_artist(&t.clone());
            }
            let lx = cr.right() + 12.0 + tr.width().max(ar.width()) + 8.0;
            let lr = Rect::from_center_size(pos2(lx + 17.0, full.center().y), vec2(34.0, 34.0));
            let saved = self.is_saved(t);
            let mut c = ui.new_child(egui::UiBuilder::new().max_rect(lr));
            let r = c.allocate_exact_size(lr.size(), Sense::click()).1;
            if r.hovered() {
                ui.painter().rect_filled(lr, 9.0, p.hover);
            }
            ui.painter().text(lr.center(), Align2::CENTER_CENTER, ph::HEART, icon_font(17.0, saved), if saved { p.accent } else { p.faint });
            if r.on_hover_text(if saved { "Remove from Liked songs" } else { "Like" }).clicked() {
                self.toggle_saved(t);
            }
        }
        // middle: controls + progress
        let ctl_y = mid.center().y - 12.0;
        let mut c = ui.new_child(egui::UiBuilder::new().max_rect(Rect::from_center_size(pos2(mid.center().x, ctl_y), vec2(260.0, 44.0)))
                                 .layout(egui::Layout::left_to_right(Align::Center)));
        c.spacing_mut().item_spacing.x = 8.0;
        let sh = self.s.bool("shuffle");
        if self.icon_btn(&mut c, ph::SHUFFLE, 18.0, if sh { p.accent } else { p.dim }, 34.0, if sh { "Shuffle on" } else { "Shuffle off" }).clicked() {
            self.s.set("shuffle", json!(!sh));
            self.shuffle_next = None;
            self.prefetch();
            self.s.save();
        }
        if self.icon_btn(&mut c, ph::SKIP_BACK, 19.0, p.fg, 34.0, "Previous").clicked() {
            self.prev();
        }
        let (pr, presp) = c.allocate_exact_size(vec2(44.0, 44.0), Sense::click());
        let playing = !self.paused && !self.idle;
        c.painter().circle_filled(pr.center(), if presp.hovered() { 22.0 } else { 21.0 }, p.fg);
        let glyph = if playing || (self.loading && !self.paused) { ph::PAUSE } else { ph::PLAY };
        c.painter().text(pr.center() + vec2(if glyph == ph::PLAY { 1.0 } else { 0.0 }, 0.0), Align2::CENTER_CENTER, glyph, icon_font(19.0, true), p.bg);
        if presp.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
            self.toggle();
        }
        if self.icon_btn(&mut c, ph::SKIP_FORWARD, 19.0, p.fg, 34.0, "Next").clicked() {
            self.next(false);
        }
        let rep = self.s.str("repeat");
        if self.icon_btn(&mut c, if rep == "one" { ph::REPEAT_ONCE } else { ph::REPEAT }, 18.0, if rep != "off" { p.accent } else { p.dim }, 34.0,
                         match rep.as_str() { "all" => "Repeat queue", "one" => "Repeat this song", _ => "Repeat off" }).clicked() {
            let n = match rep.as_str() { "off" => "all", "all" => "one", _ => "off" };
            self.s.set("repeat", json!(n));
            self.s.save();
        }
        let py = mid.center().y + 22.0;
        let pos = self.seek_drag.unwrap_or(self.pos);
        ui.painter().text(pos2(mid.left() + 40.0, py), Align2::RIGHT_CENTER, core::fmt_time(pos), FontId::monospace(11.5), p.dim);
        let dur_txt = if self.dur > 0.0 { core::fmt_time(self.dur) } else { t.as_ref().map_or("0:00".into(), |t| if t.dur.is_empty() { "0:00".into() } else { t.dur.clone() }) };
        ui.painter().text(pos2(mid.right() - 40.0, py), Align2::LEFT_CENTER, dur_txt, FontId::monospace(11.5), p.dim);
        self.seek_bar(ui, Rect::from_min_max(pos2(mid.left() + 50.0, py - 6.0), pos2(mid.right() - 50.0, py + 6.0)));
        // right: lyrics, eq, queue, sleep, volume
        let rr = Rect::from_min_max(pos2(mid.right() + 10.0, full.top()), pos2(full.right() - 16.0, full.bottom()));
        let mut c = ui.new_child(egui::UiBuilder::new().max_rect(rr).layout(egui::Layout::right_to_left(Align::Center)));
        c.spacing_mut().item_spacing.x = 4.0;
        let (vr, _) = c.allocate_exact_size(vec2(96.0, 20.0), Sense::hover());
        self.vol_bar(ui, vr);
        let vol_icon = if self.muted || self.s.f64("volume") < 1.0 { ph::SPEAKER_X } else { ph::SPEAKER_HIGH };
        if self.icon_btn(&mut c, vol_icon, 18.0, p.dim, 34.0, if self.muted { "Unmute" } else { "Mute" }).clicked() {
            self.muted = !self.muted;
            self.send(Cmd::Mute(self.muted));
        }
        c.add_space(8.0);
        let sleep_on = self.sleep_at.is_some() || self.sleep_eos;
        let sr = self.icon_btn(&mut c, ph::MOON, 17.0, if sleep_on { p.accent } else { p.dim }, 34.0, "");
        egui::Popup::menu(&sr).show(|ui| {
            if sleep_on && ui.button("Turn sleep timer off").clicked() {
                self.sleep_at = None;
                self.sleep_eos = false;
                self.toast("Sleep timer off", 2.0);
            }
            for m in [15, 30, 45, 60, 90] {
                if ui.button(format!("Stop in {m} minutes")).clicked() {
                    self.sleep_eos = false;
                    self.sleep_at = Some(core::now() + m as f64 * 60.0);
                    self.toast(&format!("Music stops in {m} minutes (fades out)"), 3.0);
                }
            }
            if ui.button("Stop at the end of this song").clicked() {
                self.sleep_at = None;
                self.sleep_eos = true;
                self.toast("Music stops after this song", 3.0);
            }
        });
        if self.icon_btn(&mut c, ph::QUEUE, 18.0, if self.page == Page::Queue { p.accent } else { p.dim }, 34.0, "Queue").clicked() {
            self.go(Page::Queue);
        }
        if self.icon_btn(&mut c, ph::SLIDERS, 18.0, if self.page == Page::Eq { p.accent } else { p.dim }, 34.0, "Studio EQ").clicked() {
            self.go(Page::Eq);
        }
        if self.icon_btn(&mut c, ph::MICROPHONE_STAGE, 18.0, if self.page == Page::Lyrics { p.accent } else { p.dim }, 34.0, "Lyrics").clicked() {
            let to = if self.page == Page::Lyrics { Page::Now } else { Page::Lyrics };
            self.go(to);
        }
    }

    // ------------------------------------------------------------------ pages
    fn page_search(&mut self, ui: &mut Ui) {
        let p = self.pal;
        self.heading(ui, if self.search_for.is_empty() { "Search" } else { "Results" },
                     &if self.search_for.is_empty() { "Type in the box at the top and press Enter.".into() } else { format!("for “{}”", self.search_for) });
        ui.horizontal(|ui| {
            for (k, label) in [("songs", "Songs"), ("videos", "Videos"), ("albums", "Albums"), ("artists", "Artists"), ("playlists", "Playlists")] {
                if self.pill(ui, label, self.search_kind == k).clicked() && self.search_kind != k {
                    self.search_kind = k;
                    if !self.search_for.is_empty() {
                        self.query = self.search_for.clone();
                        self.do_search();
                    }
                }
            }
        });
        ui.add_space(12.0);
        if self.searching {
            self.spinner_text(ui, "Searching…");
            return;
        }
        if self.results.is_empty() && !self.search_for.is_empty() {
            ui.label(RichText::new("Nothing found.").color(p.dim));
            return;
        }
        let res = self.results.clone();
        if matches!(self.search_kind, "songs" | "videos") {
            self.track_rows(ui, &res, false, false);
        } else {
            self.grid(ui, &res);
        }
    }

    fn page_collection(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let Some(c) = self.coll.clone() else { return };
        let w = ui.available_width();
        let (rect, _) = ui.allocate_exact_size(vec2(w, 200.0), Sense::hover());
        let cr = Rect::from_min_size(rect.min, vec2(200.0, 200.0));
        self.cover(ui, cr, c.thumb.as_deref(), 544, 16.0);
        let x = cr.right() + 24.0;
        ui.painter().text(pos2(x, rect.top() + 40.0), Align2::LEFT_CENTER, if c.kind == "album" { "Album" } else { "Playlist" }, bold(12.0), p.dim);
        paint_line(ui, pos2(x, rect.top() + 56.0), &c.title, bold(30.0), p.fg, w - 230.0);
        paint_line(ui, pos2(x, rect.top() + 100.0), &c.artist, bold(14.0), p.fg, w - 230.0);
        paint_line(ui, pos2(x, rect.top() + 122.0), &c.sub, body(13.0), p.dim, w - 230.0);
        let mut b = ui.new_child(egui::UiBuilder::new().max_rect(Rect::from_min_size(pos2(x, rect.top() + 150.0), vec2(w - 230.0, 40.0)))
                                 .layout(egui::Layout::left_to_right(Align::Center)));
        if !c.tracks.is_empty() {
            if self.pill(&mut b, &format!("{}  Play", ph::PLAY), true).clicked() {
                self.s.set("shuffle", json!(false));
                self.play_list(&c.tracks, 0);
            }
            if self.pill(&mut b, &format!("{}  Shuffle", ph::SHUFFLE), false).clicked() {
                self.s.set("shuffle", json!(true));
                self.shuffle_next = None;
                use rand::Rng;
                let i = rand::thread_rng().gen_range(0..c.tracks.len());
                self.play_list(&c.tracks, i);
            }
        }
        let it = Item { kind: c.kind.clone(), id: c.id.clone(), title: c.title.clone(), artist: c.artist.clone(), thumb: c.thumb.clone(), ..Default::default() };
        let saved = self.is_saved(&it);
        if self.pill(&mut b, &format!("{}  {}", ph::PUSH_PIN, if saved { "Saved" } else { "Save" }), false).clicked() {
            self.toggle_saved(&it);
        }
        ui.add_space(18.0);
        if self.coll_loading {
            self.spinner_text(ui, "Loading…");
        }
        self.track_rows(ui, &c.tracks, true, false);
    }

    fn page_library(&mut self, ui: &mut Ui) {
        let p = self.pal;
        self.heading(ui, "Library", "Your saved songs, playlists and albums.");
        ui.add_space(4.0);
        ui.horizontal(|ui| {
            let w = ui.available_width() - 130.0;
            let r = ui.add(egui::TextEdit::singleline(&mut self.x.link_text).hint_text("Paste a YouTube / YouTube Music link (song, playlist or album) to save it")
                .desired_width(w).margin(egui::Margin::symmetric(12, 9)));
            let enter = r.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
            if self.button(ui, ph::LINK, "Save link", true).clicked() || enter {
                self.add_link();
            }
        });
        ui.add_space(14.0);
        ui.horizontal(|ui| {
            if let Some(i) = self.segmented(ui, &["Saved", "From your account"], self.x.lib_tab) {
                self.x.lib_tab = i;
                if i == 1 && self.authed && self.my_playlists.is_none() {
                    self.refresh_account_library();
                }
            }
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                if self.button(ui, ph::PLUS, "New playlist", false).clicked() {
                    self.new_playlist(vec![]);
                }
                if self.button(ui, ph::LINK, "From Spotify", false).clicked() {
                    self.import_spotify_prompt();
                }
            });
        });
        ui.add_space(12.0);
        if self.x.lib_tab == 0 {
            let saved: Vec<Item> = self.saved().into_iter().map(|x| {
                let d = if x.dur.is_empty() || !x.is_song() { let mut k = x.kind.clone(); if let Some(f) = k.get_mut(0..1) { f.make_ascii_uppercase(); } k } else { x.dur.clone() };
                Item { dur: d, ..x }
            }).collect();
            if saved.is_empty() {
                ui.label(RichText::new("Nothing saved yet. Right-click anything → Save to library, or paste a link above.").color(p.dim));
            }
            self.track_rows(ui, &saved, false, false);
            return;
        }
        if !self.authed {
            ui.label(RichText::new("Connect your YouTube Music account in Settings to see your playlists here.").color(p.dim));
            return;
        }
        if self.x.lib_loading {
            self.spinner_text(ui, "Loading your playlists…");
            return;
        }
        match self.my_playlists.clone() {
            Some(l) if !l.is_empty() => self.track_rows(ui, &l, false, false),
            _ => {
                let m = if self.x.lib_msg.is_empty() { "Nothing here yet.".to_string() } else { self.x.lib_msg.clone() };
                ui.label(RichText::new(m).color(p.dim));
            }
        }
    }

    fn page_queue(&mut self, ui: &mut Ui) {
        let p = self.pal;
        ui.horizontal(|ui| {
            ui.label(RichText::new("Queue").font(bold(28.0)).color(p.fg));
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                if !self.queue.is_empty() && self.pill(ui, "Clear", false).clicked() {
                    let cur = self.current().cloned();
                    self.queue = cur.into_iter().collect();
                    self.index = if self.queue.is_empty() { -1 } else { 0 };
                    self.save();
                    self.lt_acted(None);
                }
                if !self.queue.is_empty() && self.pill(ui, &format!("{}  Save as playlist", ph::LIST_PLUS), false).clicked() {
                    let q = self.queue.clone();
                    self.new_playlist(q);
                }
                let auto = self.s.bool("autoplay");
                if self.pill(ui, if auto { "Autoplay on" } else { "Autoplay off" }, auto).clicked() {
                    self.s.set("autoplay", json!(!auto));
                    self.s.save();
                }
            });
        });
        ui.label(RichText::new(format!("{} songs", self.queue.len())).color(p.dim));
        ui.add_space(10.0);
        if self.queue.is_empty() {
            ui.label(RichText::new("Nothing queued. Right-click a song and pick “Add to queue”.").color(p.dim));
            return;
        }
        let q = self.queue.clone();
        self.track_rows(ui, &q, true, true);
        if self.radio_loading.is_some() {
            self.spinner_text(ui, "Finding more songs…");
        }
    }

    fn page_now(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let Some(t) = self.current().cloned() else {
            ui.add_space(80.0);
            ui.vertical_centered(|ui| {
                ui.label(RichText::new(ph::DISC).font(icon_font(64.0, false)).color(p.faint));
                ui.label(RichText::new("Nothing playing").font(bold(22.0)).color(p.fg));
                ui.label(RichText::new("Pick a song from Home or Search.").color(p.dim));
            });
            return;
        };
        let full = ui.max_rect();
        let col = t.thumb.as_deref().map(|u| key(u, 544)).and_then(|u| self.img.colour(&u)).unwrap_or(p.card);
        let _ = col;
        let side = (full.height() - 210.0).min(full.width() * 0.42).clamp(160.0, 460.0);
        ui.add_space(20.0);
        ui.vertical_centered(|ui| {
            let (r, _) = ui.allocate_exact_size(vec2(side, side), Sense::hover());
            ui.painter().rect_filled(r.translate(vec2(0.0, 10.0)).expand(6.0), 26.0, Color32::from_black_alpha(40));
            self.cover(ui, r, t.thumb.as_deref(), 720, 20.0);
            ui.add_space(18.0);
            ui.label(RichText::new(&t.title).font(bold(26.0)).color(p.fg));
            let ar = ui.add(egui::Label::new(RichText::new(&t.artist).font(body(15.0)).color(p.dim)).sense(Sense::click()));
            if ar.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                self.go_to_artist(&t.clone());
            }
            if !t.album.is_empty() {
                ui.label(RichText::new(&t.album).font(body(13.0)).color(p.faint));
            }
            ui.add_space(14.0);
            // visualiser: the 10 EQ bands, measured live
            let bw = 10.0 * 14.0 + 9.0 * 6.0;
            let (vr, _) = ui.allocate_exact_size(vec2(bw, 48.0), Sense::hover());
            for i in 0..10 {
                let h = 4.0 + self.viz[i] * 44.0;
                let x = vr.left() + i as f32 * 20.0;
                let br = Rect::from_min_max(pos2(x, vr.bottom() - h), pos2(x + 14.0, vr.bottom()));
                ui.painter().rect_filled(br, 4.0, mix(p.accent, p.fg, i as f32 / 20.0));
            }
        });
        if self.viz_on && !self.paused {
            for v in &mut self.viz {
                *v *= 0.96;
            }
            ui.ctx().request_repaint_after(std::time::Duration::from_millis(33));
        }
    }

    fn page_lyrics(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let Some(t) = self.current().cloned() else {
            self.heading(ui, "Lyrics", "Play something to see its lyrics.");
            return;
        };
        let synced = matches!(&self.lyr, Some((_, Some(l))) if l.synced);
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                ui.label(RichText::new(&t.title).font(bold(22.0)).color(p.fg));
                ui.label(RichText::new(&t.artist).color(p.dim));
            });
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                let k = self.s.bool("karaoke");
                if self.pill(ui, "♪ Karaoke", k).on_hover_text("Turns the vocals down").clicked() {
                    self.s.set("karaoke", json!(!k));
                    self.eq_dirty = Some(core::now());
                }
                if synced {
                    // "earlier" = show lines sooner (lyrics lag the song); "later" = hold them back
                    let off = self.lyr_offset();
                    if self.pill(ui, "Later ›", false).on_hover_text("Lines come too early  ( [ )").clicked() {
                        self.lyr_nudge(-0.5);
                    }
                    let mid = if off != 0.0 { format!("Sync {off:+.1}s") } else { "Sync".into() };
                    if self.pill(ui, &mid, false).on_hover_text("Back to the original timing").clicked() && off != 0.0 {
                        self.lyr_nudge(-off);
                    }
                    if self.pill(ui, "‹ Earlier", false).on_hover_text("Lines come too late  ( ] )").clicked() {
                        self.lyr_nudge(0.5);
                    }
                }
            });
        });
        ui.add_space(14.0);
        if self.lyr_loading.as_deref() == Some(&t.id) {
            self.spinner_text(ui, "Looking for lyrics…");
            return;
        }
        let Some((_, Some(l))) = self.lyr.clone() else {
            ui.label(RichText::new("No lyrics found for this song.").color(p.dim));
            return;
        };
        let off = self.lyr_offset();
        let pos = self.seek_drag.map(|d| d + 0.15 + off).unwrap_or(self.lyr_pos());
        let cur = lyrics::current_line(&l, pos);
        let mut seek = None;
        for (i, (time, line)) in l.lines.iter().enumerate() {
            let on = cur == Some(i);
            let past = cur.is_some_and(|c| i < c);
            let text = if line.is_empty() { "♪" } else { line.as_str() };
            let col = if !l.synced { p.fg } else if on { p.fg } else if past { p.faint } else { p.dim };
            let size = if l.synced { if on { 30.0 } else { 26.0 } } else { 18.0 };
            let r = if on && l.synced {
                // the current line fills in word by word as it's sung
                let w = ui.available_width();
                let g = ui.painter().layout(text.to_string(), bold(size), p.fg, w);
                let (rect, r) = ui.allocate_exact_size(vec2(w, g.size().y), Sense::click());
                let prog = lyrics::line_progress(&l.lines, i, pos);
                chill::word_line(ui.painter(), text, rect.min, bold(size), w, false, false, prog, p.fg, p.dim);
                r
            } else {
                ui.add(egui::Label::new(RichText::new(text).font(bold(size)).color(col)).wrap().sense(Sense::click()))
            };
            if on && self.lyr_follow {
                r.scroll_to_me(Some(Align::Center));
            }
            if let Some(tm) = time {
                if r.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                    seek = Some((*tm - off).max(0.0));
                }
            }
            ui.add_space(if l.synced { 10.0 } else { 4.0 });
        }
        ui.add_space(8.0);
        ui.label(RichText::new(&l.source).font(body(12.0)).color(p.faint));
        if let Some(s) = seek {
            self.seek_to(s);
        }
        if l.synced && !self.paused {
            ui.ctx().request_repaint_after(std::time::Duration::from_millis(100));
        }
    }

    fn page_eq(&mut self, ui: &mut Ui) {
        let p = self.pal;
        let mut changed = false;
        ui.horizontal(|ui| {
            ui.label(RichText::new("Studio EQ").font(bold(28.0)).color(p.fg));
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                let on = self.s.bool("eq_enabled");
                if self.pill(ui, if on { "On" } else { "Off" }, on).clicked() {
                    self.s.set("eq_enabled", json!(!on));
                    changed = true;
                }
                let k = self.s.bool("karaoke");
                if self.pill(ui, "Karaoke", k).on_hover_text("Turns the vocals down").clicked() {
                    self.s.set("karaoke", json!(!k));
                    changed = true;
                }
            });
        });
        ui.label(RichText::new("Shape the sound. Changes apply instantly.").color(p.dim));
        ui.add_space(12.0);
        if self.eq_presets(ui) {
            changed = true;
        }
        ui.add_space(14.0);
        self.eq_curve(ui);
        ui.add_space(14.0);
        let mut gains = self.eq_gains();
        let mut by_hand = false;
        egui::Frame::new().fill(p.card).corner_radius(16.0).stroke(Stroke::new(1.0_f32, p.line)).inner_margin(18).show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 18.0;
                ui.spacing_mut().slider_width = 170.0;
                for (i, g) in gains.iter_mut().enumerate() {
                    ui.vertical(|ui| {
                        ui.set_width(44.0);
                        ui.label(RichText::new(format!("{:+.0}", g)).font(FontId::monospace(11.0)).color(p.dim));
                        if ui.add(egui::Slider::new(g, -15.0..=15.0).vertical().show_value(false).step_by(0.5).trailing_fill(false)).changed() {
                            by_hand = true;
                        }
                        ui.label(RichText::new(mpv::EQ_LABELS[i]).font(body(11.5)).color(p.faint));
                    });
                }
            });
        });
        if by_hand {
            self.s.set("eq_gains", json!(gains));
            self.s.set("eq_preset", json!("Custom"));
            self.s.set("eq_enabled", json!(true));
            changed = true;
        }
        ui.add_space(16.0);
        egui::Grid::new("eqx").num_columns(2).spacing([24.0, 14.0]).show(ui, |ui| {
            for (k, label, lo, hi, unit) in [("eq_bass", "Bass boost", 0.0, 15.0, " dB"), ("eq_treble", "Treble", -12.0, 12.0, " dB"),
                                             ("eq_preamp", "Preamp", -12.0, 12.0, " dB"), ("eq_width", "Stereo width", 0.0, 2.5, "×")] {
                ui.label(RichText::new(label).color(p.fg));
                let mut v = self.s.f64(k);
                if ui.add(egui::Slider::new(&mut v, lo..=hi).suffix(unit).step_by(0.1)).changed() {
                    self.s.set(k, json!(v));
                    changed = true;
                    if k == "eq_bass" || k == "eq_treble" {
                        self.s.set("eq_preset", json!("Custom"));
                    }
                }
                ui.end_row();
            }
            for (k, label) in [("eq_leveler", "Volume leveler"), ("eq_crossfeed", "Headphone crossfeed")] {
                ui.label(RichText::new(label).color(p.fg));
                let mut v = self.s.bool(k);
                if ui.checkbox(&mut v, "").changed() {
                    self.s.set(k, json!(v));
                    changed = true;
                }
                ui.end_row();
            }
        });
        if changed {
            self.eq_dirty = Some(core::now() + 0.15);
        }
    }

    fn page_wrapped(&mut self, ui: &mut Ui) {
        let p = self.pal;
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                ui.label(RichText::new("Wrapped").font(bold(28.0)).color(p.fg));
                ui.label(RichText::new("Your listening, summed up. Save it and share it.").color(p.dim));
            });
            ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                if self.pill(ui, &format!("{}  Save image", ph::DOWNLOAD_SIMPLE), true).clicked() {
                    self.save_wrapped();
                }
            });
        });
        ui.add_space(12.0);
        ui.horizontal(|ui| {
            for (k, l) in [("month", "This month"), ("year", "This year"), ("all", "All time")] {
                if self.pill(ui, l, self.wrapped_period == k).clicked() {
                    self.wrapped_period = k;
                }
            }
        });
        ui.add_space(10.0);
        // (re)make the card when the period or the theme changed, or new plays were counted
        let stamp = std::fs::metadata(core::data("plays.jsonl")).and_then(|m| m.modified()).ok();
        let key = format!("{}|{:?}|{:?}|{:?}", self.wrapped_period, p.accent, p.accent2, stamp);
        if self.x.wr_key != key && !self.x.wr_busy {
            self.x.wr_busy = true;
            let (c1, c2) = ([p.accent.r(), p.accent.g(), p.accent.b()], [p.accent2.r(), p.accent2.g(), p.accent2.b()]);
            let period = self.wrapped_period;
            let cache = self.x.wr_covers.clone();
            let k2 = key.clone();
            self.task(move |_| {
                let st = crate::wrapped::stats(&crate::wrapped::load_plays(), period);
                let cv = crate::wrapped::covers(&st, &mut cache.lock());
                Ok((st.clone(), crate::wrapped::render(&st, &cv, c1, c2)))
            }, move |a, r: Result<(crate::wrapped::Stats, image::RgbaImage), String>| {
                a.x.wr_busy = false;
                a.x.wr_key = k2;
                if let Ok((st, im)) = r {
                    let ci = egui::ColorImage::from_rgba_unmultiplied([im.width() as usize, im.height() as usize], im.as_raw());
                    let tex = a.ctx.load_texture("wrapped", ci, egui::TextureOptions::LINEAR);
                    a.x.wr_card = Some((st.label.clone(), tex, im));
                }
            });
        }
        let Some((_, tex, _)) = &self.x.wr_card else {
            self.spinner_text(ui, "Making your Wrapped…");
            return;
        };
        let avail = ui.available_size();
        let h = (avail.y - 8.0).max(300.0);
        let mut size = vec2(h * 1080.0 / 1920.0, h);
        if size.x > avail.x {
            size = vec2(avail.x, avail.x * 1920.0 / 1080.0);
        }
        let tex = tex.clone();
        ui.add(egui::Image::new(&tex).fit_to_exact_size(size).corner_radius(14.0));
    }

    fn save_wrapped(&mut self) {
        let Some((label, _, im)) = &self.x.wr_card else { return };
        let folder = self.download_dir();
        let path = folder.join(format!("{}.png", downloads::safe_name(&format!("Audex Wrapped - {label}"))));
        let r = std::fs::create_dir_all(&folder).map_err(|e| e.to_string())
            .and_then(|_| image::DynamicImage::ImageRgba8(im.clone()).to_rgb8().save(&path).map_err(|e| e.to_string()));
        match r {
            Ok(()) => {
                let name = path.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
                self.toast_open(&format!("Saved {name}  ·  click to show"), 7.0, path);
            }
            Err(e) => self.toast(&format!("Couldn't save it: {e}"), 6.0),
        }
    }
}

impl App {
    fn show_dialog(&mut self, ctx: &egui::Context) {
        let Some(mut d) = self.x.dialog.take() else { return };
        let p = self.pal;
        let mut result: Option<bool> = None;
        egui::Modal::new(egui::Id::new("dialog")).frame(egui::Frame::new().fill(p.card).corner_radius(18.0).stroke(Stroke::new(1.0_f32, p.line)).inner_margin(24))
            .show(ctx, |ui| {
                ui.set_width(420.0);
                ui.label(RichText::new(&d.title).font(bold(18.0)).color(p.fg));
                ui.add_space(6.0);
                ui.add(egui::Label::new(RichText::new(&d.message).color(p.dim)).wrap());
                if let Some(e) = &mut d.entry {
                    ui.add_space(12.0);
                    let r = ui.add(egui::TextEdit::singleline(e).desired_width(f32::INFINITY).margin(egui::Margin::symmetric(12, 9)));
                    if d.focus {
                        d.focus = false;
                        r.request_focus();
                    }
                    if r.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                        result = Some(true);
                    }
                }
                ui.add_space(18.0);
                ui.with_layout(egui::Layout::right_to_left(Align::Center), |ui| {
                    let okr = self.pill(ui, &d.ok, true);
                    if okr.clicked() {
                        result = Some(true);
                    }
                    if self.pill(ui, "Cancel", false).clicked() {
                        result = Some(false);
                    }
                });
                if ui.input(|i| i.key_pressed(egui::Key::Escape)) {
                    result = Some(false);
                }
            });
        let _ = d.danger;
        match result {
            Some(true) => {
                let v = d.entry.clone().unwrap_or_default();
                if let Some(cb) = d.on_ok.take() {
                    cb(self, v);
                }
            }
            Some(false) => {}
            None => self.x.dialog = Some(d),
        }
    }
}

pub(crate) fn open_path(p: &std::path::Path) {
    let prog = if cfg!(windows) { "explorer" } else if cfg!(target_os = "macos") { "open" } else { "xdg-open" };
    let _ = core::command(prog).arg(p).spawn();
}

impl App {
    fn frame(&mut self, ctx: &egui::Context) {
        self.tick();
        self.img.pump(ctx);
        self.focused = ctx.input(|i| i.viewport().focused.unwrap_or(true));
        if ctx.input(|i| i.viewport().close_requested()) {
            self.on_close_requested(ctx);
        }
        if self.chill {
            self.chill_ui(ctx);
            self.show_dialog(ctx);
            self.overlay_windows(ctx);
            return;
        }
        let p = self.pal;
        // keys
        let typing = ctx.wants_keyboard_input();
        ctx.input_mut(|i| {
            if i.consume_key(egui::Modifiers::COMMAND, egui::Key::K) || i.consume_key(egui::Modifiers::COMMAND, egui::Key::F) {
                self.focus_search = true;
            }
        });
        if !typing {
            let (sp, nx, pv, back) = ctx.input(|i| (i.key_pressed(egui::Key::Space),
                                                   i.modifiers.command && i.key_pressed(egui::Key::ArrowRight),
                                                   i.modifiers.command && i.key_pressed(egui::Key::ArrowLeft),
                                                   i.pointer.button_pressed(egui::PointerButton::Extra1) || (i.modifiers.alt && i.key_pressed(egui::Key::ArrowLeft))));
            if sp {
                self.toggle();
            }
            if nx {
                self.next(false);
            }
            if pv {
                self.prev();
            }
            if back {
                if let Some(b) = self.back.pop() {
                    self.page = b;
                }
            }
            let (up, down, ovl, f11, lb, rb, dl) = ctx.input(|i| (i.modifiers.command && i.key_pressed(egui::Key::ArrowUp),
                                                    i.modifiers.command && i.key_pressed(egui::Key::ArrowDown),
                                                    i.modifiers.command && i.key_pressed(egui::Key::M),
                                                    i.key_pressed(egui::Key::F11),
                                                    i.key_pressed(egui::Key::OpenBracket),
                                                    i.key_pressed(egui::Key::CloseBracket),
                                                    i.modifiers.command && i.key_pressed(egui::Key::D)));
            if up {
                self.vol_step(5.0);
            }
            if down {
                self.vol_step(-5.0);
            }
            if ovl {
                self.toggle_overlay();
            }
            if f11 {
                self.toggle_chill();
            }
            if lb {
                self.lyr_nudge(-0.5);
            }
            if rb {
                self.lyr_nudge(0.5);
            }
            if dl {
                if let Some(t) = self.current().cloned() {
                    self.download(&[t]);
                }
            }
        }
        let title = self.current().map(|t| format!("{} · Audex", t.title)).unwrap_or("Audex".into());
        if title != self.title_set {
            ctx.send_viewport_cmd(egui::ViewportCommand::Title(title.clone()));
            self.title_set = title;
        }
        if (matches!(self.page, Page::Lyrics | Page::Now) || (self.x.ov.on && self.s.bool("overlay_lyrics"))) && self.current().is_some() {
            self.load_lyrics();
        }
        if self.home_state == 0 && self.page == Page::Home {
            self.load_home();
        }

        let flow = self.flow();
        // Flow: full-width pages on the page colour, no sidebar
        let shell = egui::Frame::new().fill(if flow { p.bg } else { p.shell });
        egui::TopBottomPanel::top("top").exact_height(62.0).frame(shell.inner_margin(egui::Margin { left: 14, right: 14, top: 10, bottom: 8 }))
            .show_separator_line(false).show(ctx, |ui| self.top_bar(ui));
        egui::TopBottomPanel::bottom("player").exact_height(104.0).frame(shell.inner_margin(egui::Margin { left: 12, right: 12, top: 6, bottom: 12 }))
            .show_separator_line(false).show(ctx, |ui| {
                egui::Frame::new().fill(p.side).corner_radius(22.0).stroke(Stroke::new(1.0_f32, p.line)).show(ui, |ui| {
                    ui.set_min_size(ui.available_size());
                    self.player(ui);
                });
            });
        let small = self.s.bool("sidebar_small");
        if !flow { egui::SidePanel::left("side").exact_width(if small { 84.0 } else { 236.0 }).resizable(false).show_separator_line(false)
            .frame(shell.inner_margin(egui::Margin { left: 12, right: 0, top: 0, bottom: 6 })).show(ctx, |ui| {
                egui::Frame::new().fill(p.side).corner_radius(20.0).stroke(Stroke::new(1.0_f32, p.line)).inner_margin(12).show(ui, |ui| {
                    ui.set_min_size(ui.available_size());
                    self.sidebar(ui);
                });
            }); }
        if self.s.bool("panel_on") {
            egui::SidePanel::right("panel").exact_width(296.0).resizable(false).show_separator_line(false)
                .frame(shell.inner_margin(egui::Margin { left: 0, right: 12, top: 0, bottom: 6 })).show(ctx, |ui| {
                    egui::Frame::new().fill(p.side).corner_radius(20.0).stroke(Stroke::new(1.0_f32, p.line))
                        .inner_margin(egui::Margin { left: 20, right: 20, top: 0, bottom: 12 }).show(ui, |ui| {
                            ui.set_min_size(ui.available_size());
                            egui::ScrollArea::vertical().id_salt("panel").show(ui, |ui| self.panel(ui));
                        });
                });
        }
        egui::CentralPanel::default().frame(shell.inner_margin(egui::Margin { left: if flow { 12 } else { 8 }, right: 8, top: 0, bottom: 6 })).show(ctx, |ui| {
            let main = if flow { egui::Frame::new().fill(p.bg) } else { egui::Frame::new().fill(p.bg).corner_radius(22.0).stroke(Stroke::new(1.0_f32, p.line)) };
            main.show(ui, |ui| {
                ui.set_min_size(ui.available_size());
                let page = self.page;
                if page == Page::Now {
                    // soft wash of the cover colour, fading down
                    let fr = ui.max_rect();
                    if let Some(col) = self.current().and_then(|t| t.thumb.clone()).map(|u| key(&u, 720)).and_then(|u| self.img.colour(&u)) {
                        for k in 0..12 {
                            let f = k as f32 / 12.0;
                            let r = Rect::from_min_max(fr.min, pos2(fr.right(), fr.top() + fr.height() * (0.75 - f * 0.6)));
                            ui.painter().rect_filled(r, 22.0, Color32::from_rgba_unmultiplied(col.r(), col.g(), col.b(), 9));
                        }
                    }
                    let r = ui.max_rect().shrink(24.0);
                    let mut c = ui.new_child(egui::UiBuilder::new().max_rect(r));
                    self.page_now(&mut c);
                    return;
                }
                egui::ScrollArea::vertical().id_salt(format!("{page:?}")).auto_shrink(false).show(ui, |ui| {
                    egui::Frame::new().inner_margin(egui::Margin { left: 28, right: 28, top: 24, bottom: 24 }).show(ui, |ui| {
                        if page == Page::Lyrics {
                            let wheel = ui.input(|i| i.smooth_scroll_delta.y.abs() > 0.0);
                            if wheel {
                                self.lyr_follow = false;
                            }
                        }
                        match page {
                            Page::Home => self.page_home(ui),
                            Page::Search => self.page_search(ui),
                            Page::Collection => self.page_collection(ui),
                            Page::Artist => self.page_artist(ui),
                            Page::Library => self.page_library(ui),
                            Page::Queue => self.page_queue(ui),
                            Page::Lyrics => self.page_lyrics(ui),
                            Page::Eq => self.page_eq(ui),
                            Page::Wrapped => self.page_wrapped(ui),
                            Page::Settings => self.page_settings(ui),
                            Page::Now => {}
                        }
                    });
                });
            });
        });
        self.show_dialog(ctx);
        self.spotify_picker(ctx);
        self.overlay_windows(ctx);
        // toast
        if let Some((text, until)) = self.toast.clone() {
            if core::now() > until {
                self.toast = None;
            } else {
                egui::Area::new(egui::Id::new("toast")).anchor(Align2::CENTER_BOTTOM, vec2(0.0, -120.0)).order(egui::Order::Foreground).show(ctx, |ui| {
                    egui::Frame::new().fill(p.card2).corner_radius(14.0).stroke(Stroke::new(1.0_f32, p.line)).inner_margin(egui::Margin::symmetric(18, 12)).show(ui, |ui| {
                        ui.set_max_width(520.0);
                        let r = ui.add(egui::Label::new(RichText::new(text).color(p.fg)).wrap().sense(Sense::click()));
                        if let Some(path) = self.x.toast_open.clone() {
                            if r.on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                                downloads::open_in_folder(&path);
                                self.toast = None;
                            }
                        }
                    });
                });
                ctx.request_repaint_after(std::time::Duration::from_millis(250));
            }
        }
        if !self.paused && !self.idle {
            ctx.request_repaint_after(std::time::Duration::from_millis(250));
        }
    }

}

/// Segoe UI on Windows; the icon font for both weights; a filled set for the play button.
fn egui_extras_fonts(ctx: &egui::Context) {
    let mut f = egui::FontDefinitions::default();
    let load = |paths: &[&str]| paths.iter().find_map(|p| std::fs::read(p).ok());
    let windir = std::env::var("WINDIR").unwrap_or("C:\\Windows".into());
    let reg = load(&[&format!("{windir}\\Fonts\\segoeui.ttf"), "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]);
    let bld = load(&[&format!("{windir}\\Fonts\\seguisb.ttf"), &format!("{windir}\\Fonts\\segoeuib.ttf"),
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]);
    if let Some(r) = reg {
        f.font_data.insert("ui".into(), egui::FontData::from_owned(r).into());
        f.families.get_mut(&FontFamily::Proportional).unwrap().insert(0, "ui".into());
    }
    let mut bold_fam = vec![];
    if let Some(b) = bld {
        f.font_data.insert("ui-bold".into(), egui::FontData::from_owned(b).into());
        bold_fam.push("ui-bold".to_string());
    }
    f.font_data.insert("phosphor".into(), egui_phosphor::Variant::Regular.font_data().into());
    f.font_data.insert("phosphor-fill".into(), egui_phosphor::Variant::Fill.font_data().into());
    let prop = f.families[&FontFamily::Proportional].clone();
    f.families.get_mut(&FontFamily::Proportional).unwrap().insert(1, "phosphor".into());
    bold_fam.push("phosphor".into());
    bold_fam.extend(prop.iter().cloned());
    f.families.insert(FontFamily::Name("bold".into()), bold_fam);
    let mut fill = vec!["phosphor-fill".to_string()];
    fill.extend(prop);
    f.families.insert(FontFamily::Name("fill".into()), fill);
    ctx.set_fonts(f);
}

pub fn apply_style(ctx: &egui::Context, p: &Pal) {
    let mut v = if p.light { egui::Visuals::light() } else { egui::Visuals::dark() };
    v.panel_fill = p.shell;
    v.window_fill = p.card;
    v.window_stroke = Stroke::new(1.0_f32, p.line);
    v.window_corner_radius = CornerRadius::same(14);
    v.menu_corner_radius = CornerRadius::same(12);
    v.extreme_bg_color = p.side;
    v.faint_bg_color = p.card;
    v.selection.bg_fill = p.accent;
    v.selection.stroke = Stroke::new(1.0_f32, p.on_accent);
    v.hyperlink_color = p.accent;
    v.override_text_color = None;
    v.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, p.fg);
    v.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, p.line);
    for (w, fill) in [(&mut v.widgets.inactive, p.card2), (&mut v.widgets.hovered, p.hover), (&mut v.widgets.active, p.accent), (&mut v.widgets.open, p.hover)] {
        w.bg_fill = fill;
        w.weak_bg_fill = fill;
        w.corner_radius = CornerRadius::same(10);
        w.fg_stroke = Stroke::new(1.0_f32, p.fg);
        w.bg_stroke = Stroke::NONE;
    }
    v.widgets.inactive.weak_bg_fill = Color32::TRANSPARENT;
    v.slider_trailing_fill = true;
    v.popup_shadow = egui::epaint::Shadow { offset: [0, 6], blur: 18, spread: 0, color: Color32::from_black_alpha(70) };
    ctx.set_visuals(v);
    ctx.style_mut(|s| {
        s.spacing.button_padding = vec2(12.0, 7.0);
        s.spacing.menu_margin = egui::Margin::same(8);
        s.spacing.item_spacing = vec2(8.0, 6.0);
        s.interaction.selectable_labels = false;
    });
}
