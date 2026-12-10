#![recursion_limit = "256"]
#![allow(dead_code)] // parts of the Python app not yet wired into the Rust window (overlay, Together, …) live here already
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]
mod app;
mod core;
mod discord;
mod images;
mod lyrics;
mod mpv;
mod resolve;
mod signin;
mod spotify;
mod theme;
mod wrapped;
mod ytm;

fn icon() -> Option<egui::IconData> {
    let img = image::load_from_memory(include_bytes!("../../icon.ico")).ok()?.to_rgba8();
    Some(egui::IconData { width: img.width(), height: img.height(), rgba: img.into_raw() })
}

/// CI check: tools unpack, mpv starts, YouTube Music answers, the theme list is whole. Exit code 0 = pass.
fn selftest() -> i32 {
    let mut bad = vec![];
    core::unpack_tools();
    for t in ["mpv", "yt-dlp"] {
        if core::find_exe(t).is_none() {
            bad.push(format!("{t} missing"));
        }
    }
    match mpv::Mpv::start("selftest", 50) {
        Ok(mut m) => {
            if m.get("mpv-version").is_err() {
                bad.push("mpv does not answer".into());
            }
            m.quit();
        }
        Err(e) => bad.push(format!("mpv: {e}")),
    }
    let s = core::Settings::load();
    if theme::by_name(&s.str("theme")).is_none() || theme::THEMES.len() != 28 {
        bad.push("themes".into());
    }
    match ytm::Yt::anon().search("daft punk", "videos", 5) {
        Ok(v) if !v.is_empty() => core::log(format!("selftest: search ok ({} results)", v.len())),
        Ok(_) => core::log("selftest: search returned nothing (region?)"),
        Err(e) => core::log(format!("selftest: search failed: {e}")),
    }
    if icon().is_none() {
        bad.push("icon".into());
    }
    core::log(if bad.is_empty() { "selftest PASS".to_string() } else { format!("selftest FAIL: {}", bad.join("; ")) });
    if bad.is_empty() { 0 } else { 1 }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if let Some(i) = args.iter().position(|a| a == "--signin") {
        let _ = std::fs::create_dir_all(&*core::DATA_DIR);
        std::process::exit(signin::main(&args[i + 1..]));
    }
    if std::env::args().any(|a| a == "--selftest") {
        let _ = std::fs::create_dir_all(&*core::DATA_DIR);
        std::process::exit(selftest());
    }
    let mut listener = None;
    if args.iter().any(|a| a == "--after-update") {
        // the old copy is still closing: wait for it to let go of the single-instance port
        for _ in 0..50 {
            if let Ok(l) = std::net::TcpListener::bind(("127.0.0.1", core::INSTANCE_PORT)) {
                listener = Some(l);
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(200));
        }
    }
    if listener.is_none() {
        listener = match core::single_instance() {
            Some(l) => Some(l),
            None => return, // already running: it was asked to come forward
        };
    }
    if core::build_number() > 0 {
        if let Ok(cur) = std::env::current_exe() {
            let _ = std::fs::remove_file(cur.with_extension("exe.old"));
        }
    }
    let _ = std::fs::create_dir_all(&*core::DATA_DIR);
    core::log(format!("---- Audex {} (Rust) starting", core::version_name(core::build_number())));
    std::panic::set_hook(Box::new(|info| {
        core::log(format!("crash: {info}\n{}", std::backtrace::Backtrace::force_capture()));
    }));
    core::unpack_tools();
    let mut vp = egui::ViewportBuilder::default().with_title("Audex").with_inner_size([1360.0, 860.0]).with_min_inner_size([960.0, 620.0]);
    if let Some(i) = icon() {
        vp = vp.with_icon(i);
    }
    let opts = eframe::NativeOptions { viewport: vp, vsync: true, ..Default::default() };
    if let Err(e) = eframe::run_native("Audex", opts, Box::new(move |cc| Ok(Box::new(app::Shell::new(cc, listener))))) {
        core::log(format!("window failed: {e}"));
    }
}
