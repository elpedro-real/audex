//! Google's / Spotify's own sign-in page in a window, run as a helper process (`audex --signin kind out [--hidden]`):
//! sign in like in a browser; the window writes what Audex needs to `out` and closes.
//! The browser profile is the same folder the Python build used, so you stay signed in between them.

use crate::core;
use serde_json::{json, Map, Value};

pub const GOOGLE_SIGNIN: &str = "https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true&hl=en&continue=https%3A%2F%2Fmusic.youtube.com%2F";
pub const SPOTIFY_SIGNIN: &str = "https://accounts.spotify.com/en/login?continue=https%3A%2F%2Fopen.spotify.com%2F";

/// Spotify's web player sends its access token with every request it makes: note it when it does.
pub const SPOTIFY_HOOK: &str = r#"
(function () {
  if (window.__audexHook) return;
  window.__audexHook = true;
  function seen(v) {
    try { if (v && /^Bearer\s+\S{40,}/.test(v) && window.ipc) window.ipc.postMessage(v.replace(/^Bearer\s+/, '')); } catch (e) {}
  }
  function fromHeaders(h) {
    try {
      if (!h) return;
      if (h instanceof Headers) { seen(h.get('authorization')); return; }
      if (Array.isArray(h)) { h.forEach(function (p) { if (/^authorization$/i.test(p[0])) seen(p[1]); }); return; }
      for (var k in h) if (/^authorization$/i.test(k)) seen(h[k]);
    } catch (e) {}
  }
  var f = window.fetch;
  window.fetch = function (input, init) {
    try { if (init && init.headers) fromHeaders(init.headers); if (input && input.headers) fromHeaders(input.headers); } catch (e) {}
    var p = f.apply(this, arguments);
    try {
      var url = (input && input.url) || String(input);
      if (/\/api\/token/.test(url)) p.then(function (r) { return r.clone().json(); })
        .then(function (j) { if (j && j.accessToken) seen('Bearer ' + j.accessToken); }).catch(function () {});
    } catch (e) {}
    return p;
  };
  var sh = XMLHttpRequest.prototype.setRequestHeader;
  XMLHttpRequest.prototype.setRequestHeader = function (k, v) { if (/^authorization$/i.test(k)) seen(v); return sh.apply(this, arguments); };
})();
"#;

pub const SPOTIFY_POKE: &str = r#"
(function () {
  var paths = ['/collection/tracks', '/search', '/collection/playlists', '/'];
  var p = paths[(window.__audexPoke = ((window.__audexPoke || 0) + 1)) % paths.length];
  try { history.pushState({}, '', p); window.dispatchEvent(new PopStateEvent('popstate', {state: {}})); } catch (e) {}
})();
"#;

fn write(out: &str, v: &Map<String, Value>) {
    let _ = std::fs::write(out, Value::Object(v.clone()).to_string());
}

#[cfg(windows)]
pub fn main(args: &[String]) -> i32 {
    use std::cell::RefCell;
    use std::rc::Rc;
    use std::time::{Duration, Instant};
    use tao::event::{Event, StartCause, WindowEvent};
    use tao::event_loop::{ControlFlow, EventLoop};
    use tao::window::WindowBuilder;
    use wry::{WebContext, WebViewBuilder};

    let (kind, out) = (args[0].clone(), args[1].clone());
    let hidden = args.iter().any(|a| a == "--hidden");
    let google = kind == "google";
    let (title, url) = if google {
        ("Sign in with Google · Audex", GOOGLE_SIGNIN)
    } else {
        ("Sign in to Spotify · Audex", if hidden { "https://open.spotify.com/" } else { SPOTIFY_SIGNIN })
    };
    let result: Rc<RefCell<Map<String, Value>>> = Rc::new(RefCell::new(Map::new()));
    let el = EventLoop::new();
    let mut wb = WindowBuilder::new().with_title(title).with_inner_size(tao::dpi::LogicalSize::new(520.0, 760.0)).with_visible(!hidden);
    if let Ok(img) = image::load_from_memory(include_bytes!("../../icon.ico")) {
        let img = img.to_rgba8();
        if let Ok(i) = tao::window::Icon::from_rgba(img.as_raw().clone(), img.width(), img.height()) {
            wb = wb.with_window_icon(Some(i));
        }
    }
    let window = match wb.build(&el) {
        Ok(w) => w,
        Err(e) => {
            write(&out, json!({"error": format!("no window ({e})")}).as_object().unwrap());
            return 2;
        }
    };
    let profile = core::data("web-profile");
    let _ = std::fs::create_dir_all(&profile);
    let mut ctx = WebContext::new(Some(profile));
    let r2 = result.clone();
    let mut b = WebViewBuilder::new_with_web_context(&mut ctx).with_url(url).with_background_color((16, 16, 16, 255))
        .with_ipc_handler(move |req| {
            let tok = req.body().to_string();
            let mut r = r2.borrow_mut();
            if !tok.is_empty() && !r.contains_key("token") {
                r.insert("token".into(), json!(tok));
                r.insert("expires".into(), json!(core::now() + 50.0 * 60.0));
            }
        });
    if !google {
        b = b.with_initialization_script(SPOTIFY_HOOK);
    }
    let wv = match b.build(&window) {
        Ok(w) => w,
        Err(e) => {
            write(&out, json!({"error": format!("no browser component ({e})")}).as_object().unwrap());
            return 2;
        }
    };
    let deadline = Instant::now() + Duration::from_secs(if hidden { 45 } else { 1800 });
    let mut pokes = 0u32;
    el.run(move |event, _, cf| {
        *cf = ControlFlow::WaitUntil(Instant::now() + Duration::from_millis(800));
        let finish = |res: &Map<String, Value>| {
            write(&out, res);
            std::process::exit(0);
        };
        match event {
            Event::WindowEvent { event: WindowEvent::CloseRequested, .. } => finish(&result.borrow()),
            Event::NewEvents(StartCause::ResumeTimeReached { .. }) => {
                if Instant::now() > deadline {
                    let mut r = result.borrow().clone();
                    if hidden {
                        r.insert("error".into(), json!("not signed in"));
                    }
                    finish(&r);
                }
                if result.borrow().contains_key("token") {
                    let r = result.borrow().clone();
                    finish(&r);
                }
                let cur = wv.url().unwrap_or_default();
                if google {
                    if cur.starts_with("https://music.youtube.com") {
                        let mut jar: Vec<(String, String)> = vec![];
                        for c in wv.cookies().unwrap_or_default() {
                            let dom = c.domain().unwrap_or("").trim_start_matches('.').to_string();
                            if dom.ends_with("youtube.com") && !jar.iter().any(|(k, _)| k == c.name()) {
                                jar.push((c.name().to_string(), c.value().to_string()));
                            }
                        }
                        if jar.iter().any(|(k, _)| k == "SAPISID" || k == "__Secure-3PAPISID") {
                            let cookie = jar.iter().map(|(k, v)| format!("{k}={v}")).collect::<Vec<_>>().join("; ");
                            let mut r = result.borrow().clone();
                            r.insert("cookie".into(), json!(cookie));
                            finish(&r);
                        }
                    }
                } else if cur.starts_with("https://open.spotify.com") {
                    pokes += 1;
                    if pokes % 3 == 0 {
                        let _ = wv.evaluate_script(SPOTIFY_POKE);
                    }
                }
            }
            _ => {}
        }
    });
}

#[cfg(not(windows))]
pub fn main(args: &[String]) -> i32 {
    if let Some(out) = args.get(1) {
        write(out, json!({"error": "the sign-in window is only available on Windows"}).as_object().unwrap());
    }
    2
}

/// Open a sign-in window (in a helper process) and wait for it. {} if it was closed before signing in.
/// Call from a worker thread.
pub fn run(kind: &str, hidden: bool) -> Result<Map<String, Value>, String> {
    let out = std::env::temp_dir().join(format!("audex-signin-{}-{}.json", std::process::id(), (core::now() * 1000.0) as u64));
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let mut c = core::command(exe);
    c.arg("--signin").arg(kind).arg(&out);
    if hidden {
        c.arg("--hidden");
    }
    let mut child = c.spawn().map_err(|e| format!("couldn't open the sign-in window ({e})"))?;
    let limit = std::time::Instant::now() + std::time::Duration::from_secs(if hidden { 60 } else { 1900 });
    loop {
        if let Ok(Some(_)) = child.try_wait() {
            break;
        }
        if std::time::Instant::now() > limit {
            let _ = child.kill();
            break;
        }
        std::thread::sleep(std::time::Duration::from_millis(200));
    }
    let r: Map<String, Value> = std::fs::read_to_string(&out).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default();
    let _ = std::fs::remove_file(&out);
    if let Some(e) = r.get("error").and_then(Value::as_str) {
        if !hidden {
            return Err(e.to_string());
        }
    }
    Ok(r)
}
