//! Windows integration: tray icon + menu + balloon notifications, system-wide hotkeys, keep-awake, idle time,
//! and hiding / showing the main window. One background thread owns a hidden window and its message loop.
//! On other systems these are no-ops.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cmd {
    Show,
    Toggle,
    Next,
    Prev,
    Overlay,
    Taskbar,
    Chill,
    Quit,
}

#[cfg(windows)]
mod imp {
    use super::Cmd;
    use once_cell::sync::{Lazy, OnceCell};
    use parking_lot::Mutex;
    use std::sync::atomic::{AtomicIsize, Ordering};
    use windows_sys::Win32::Foundation::*;
    use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
    use windows_sys::Win32::System::Power::*;
    use windows_sys::Win32::System::SystemInformation::GetTickCount;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::*;
    use windows_sys::Win32::UI::Shell::*;
    use windows_sys::Win32::UI::WindowsAndMessaging::*;

    const WM_TRAY: u32 = WM_APP + 1;
    const WM_BALLOON: u32 = WM_APP + 2;
    const WM_TIP: u32 = WM_APP + 3;
    const WM_AWAKE: u32 = WM_APP + 4;

    #[derive(Default)]
    struct Shared {
        tip: String,
        title: String,
        text: String,
        playing: bool,
        has_track: bool,
        awake: bool,
    }

    static CB: OnceCell<Box<dyn Fn(Cmd) + Send + Sync>> = OnceCell::new();
    static SHARED: Lazy<Mutex<Shared>> = Lazy::new(|| Mutex::new(Shared { tip: "Audex".into(), ..Default::default() }));
    static TRAY: AtomicIsize = AtomicIsize::new(0);
    static TASKBAR_CREATED: AtomicIsize = AtomicIsize::new(0);

    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    fn put(dst: &mut [u16], s: &str) {
        let w: Vec<u16> = s.encode_utf16().take(dst.len() - 1).collect();
        dst[..w.len()].copy_from_slice(&w);
        dst[w.len()] = 0;
    }

    fn fire(c: Cmd) {
        if let Some(cb) = CB.get() {
            cb(c);
        }
    }

    unsafe fn nid(h: HWND) -> NOTIFYICONDATAW {
        let mut n: NOTIFYICONDATAW = std::mem::zeroed();
        n.cbSize = std::mem::size_of::<NOTIFYICONDATAW>() as u32;
        n.hWnd = h;
        n.uID = 1;
        n
    }

    unsafe fn add_icon(h: HWND) {
        let mut n = nid(h);
        n.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
        n.uCallbackMessage = WM_TRAY;
        let inst = GetModuleHandleW(std::ptr::null());
        let sz = GetSystemMetrics(SM_CXSMICON);
        let mut icon = LoadImageW(inst, 1 as _, IMAGE_ICON, sz, sz, 0) as HICON;
        if icon.is_null() {
            icon = LoadIconW(std::ptr::null_mut(), IDI_APPLICATION);
        }
        n.hIcon = icon;
        put(&mut n.szTip, &SHARED.lock().tip);
        Shell_NotifyIconW(NIM_ADD, &n);
    }

    unsafe fn menu(h: HWND) {
        let (playing, has) = {
            let s = SHARED.lock();
            (s.playing, s.has_track)
        };
        let m = CreatePopupMenu();
        let add = |id: usize, text: &str| {
            let w = wide(text);
            AppendMenuW(m, MF_STRING, id, w.as_ptr());
        };
        add(1, "Show Audex");
        AppendMenuW(m, MF_SEPARATOR, 0, std::ptr::null());
        if has {
            add(2, if playing { "Pause" } else { "Play" });
            add(3, "Next");
            add(4, "Previous");
            AppendMenuW(m, MF_SEPARATOR, 0, std::ptr::null());
        }
        add(5, "Overlay");
        add(6, "Taskbar player");
        add(7, "Chill mode");
        AppendMenuW(m, MF_SEPARATOR, 0, std::ptr::null());
        add(8, "Quit");
        SetMenuDefaultItem(m, 1, 0);
        let mut pt = POINT { x: 0, y: 0 };
        GetCursorPos(&mut pt);
        SetForegroundWindow(h);
        let id = TrackPopupMenu(m, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN, pt.x, pt.y, 0, h, std::ptr::null());
        PostMessageW(h, WM_NULL, 0, 0);
        DestroyMenu(m);
        let c = match id {
            1 => Cmd::Show,
            2 => Cmd::Toggle,
            3 => Cmd::Next,
            4 => Cmd::Prev,
            5 => Cmd::Overlay,
            6 => Cmd::Taskbar,
            7 => Cmd::Chill,
            8 => Cmd::Quit,
            _ => return,
        };
        fire(c);
    }

    unsafe extern "system" fn wndproc(h: HWND, m: u32, w: WPARAM, l: LPARAM) -> LRESULT {
        match m {
            WM_TRAY => {
                match (l as u32) & 0xffff {
                    WM_LBUTTONUP | NIN_BALLOONUSERCLICK => fire(Cmd::Show),
                    WM_RBUTTONUP | WM_CONTEXTMENU => menu(h),
                    _ => {}
                }
                0
            }
            WM_BALLOON => {
                let (title, text) = {
                    let s = SHARED.lock();
                    (s.title.clone(), s.text.clone())
                };
                let mut n = nid(h);
                n.uFlags = NIF_INFO;
                put(&mut n.szInfoTitle, &title);
                put(&mut n.szInfo, &text);
                n.dwInfoFlags = NIIF_USER | NIIF_NOSOUND;
                Shell_NotifyIconW(NIM_MODIFY, &n);
                0
            }
            WM_TIP => {
                let mut n = nid(h);
                n.uFlags = NIF_TIP;
                put(&mut n.szTip, &SHARED.lock().tip);
                Shell_NotifyIconW(NIM_MODIFY, &n);
                0
            }
            WM_AWAKE => {
                let on = SHARED.lock().awake;
                SetThreadExecutionState(ES_CONTINUOUS | if on { ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED } else { 0 });
                0
            }
            WM_HOTKEY => {
                let c = match w {
                    1 => Some(Cmd::Overlay),
                    2 | 5 => Some(Cmd::Toggle),
                    3 | 6 => Some(Cmd::Next),
                    4 | 7 => Some(Cmd::Prev),
                    _ => None,
                };
                if let Some(c) = c {
                    fire(c);
                }
                0
            }
            _ if m as isize == TASKBAR_CREATED.load(Ordering::Relaxed) && m != 0 => {
                add_icon(h); // Explorer restarted: put the icon back
                0
            }
            _ => DefWindowProcW(h, m, w, l),
        }
    }

    pub fn start(cb: Box<dyn Fn(Cmd) + Send + Sync>, hotkeys: bool) {
        if CB.set(cb).is_err() {
            return;
        }
        std::thread::Builder::new().name("tray".into()).spawn(move || unsafe {
            let inst = GetModuleHandleW(std::ptr::null());
            let cls = wide("AudexTray");
            let mut wc: WNDCLASSW = std::mem::zeroed();
            wc.lpfnWndProc = Some(wndproc);
            wc.hInstance = inst;
            wc.lpszClassName = cls.as_ptr();
            RegisterClassW(&wc);
            let h = CreateWindowExW(0, cls.as_ptr(), cls.as_ptr(), 0, 0, 0, 0, 0, std::ptr::null_mut(), std::ptr::null_mut(), inst, std::ptr::null());
            if h.is_null() {
                crate::core::log("tray window failed");
                return;
            }
            TRAY.store(h as isize, Ordering::Relaxed);
            let tc = wide("TaskbarCreated");
            TASKBAR_CREATED.store(RegisterWindowMessageW(tc.as_ptr()) as isize, Ordering::Relaxed);
            add_icon(h);
            if hotkeys {
                let (ctrl_shift, norep) = (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, MOD_NOREPEAT);
                for (id, md, vk) in [(1, ctrl_shift, 0x4F), (2, ctrl_shift, 0x20), (3, ctrl_shift, 0x27), (4, ctrl_shift, 0x25),
                                     (5, norep, 0xB3), (6, norep, 0xB0), (7, norep, 0xB1)] {
                    if RegisterHotKey(h, id, md, vk) == 0 {
                        crate::core::log(format!("hotkey {id} is taken by another app"));
                    }
                }
            }
            let mut msg: MSG = std::mem::zeroed();
            while GetMessageW(&mut msg, std::ptr::null_mut(), 0, 0) > 0 {
                TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
            let n = nid(h);
            Shell_NotifyIconW(NIM_DELETE, &n);
        }).ok();
    }

    fn post(m: u32) {
        let h = TRAY.load(Ordering::Relaxed);
        if h != 0 {
            unsafe {
                PostMessageW(h as HWND, m, 0, 0);
            }
        }
    }

    pub fn running() -> bool {
        TRAY.load(Ordering::Relaxed) != 0
    }

    pub fn notify(title: &str, text: &str) {
        {
            let mut s = SHARED.lock();
            s.title = title.into();
            s.text = text.into();
        }
        post(WM_BALLOON);
    }

    pub fn tooltip(text: &str) {
        let t = crate::core::short(text, 120);
        let mut s = SHARED.lock();
        if s.tip != t {
            s.tip = t;
            drop(s);
            post(WM_TIP);
        }
    }

    pub fn set_state(playing: bool, has_track: bool) {
        let mut s = SHARED.lock();
        s.playing = playing;
        s.has_track = has_track;
    }

    pub fn keep_awake(on: bool) {
        SHARED.lock().awake = on;
        post(WM_AWAKE);
    }

    pub fn remove() {
        let h = TRAY.swap(0, Ordering::Relaxed);
        if h != 0 {
            unsafe {
                let n = nid(h as HWND);
                Shell_NotifyIconW(NIM_DELETE, &n);
            }
        }
    }

    pub fn idle_seconds() -> f64 {
        unsafe {
            let mut li = LASTINPUTINFO { cbSize: std::mem::size_of::<LASTINPUTINFO>() as u32, dwTime: 0 };
            if GetLastInputInfo(&mut li) != 0 {
                return GetTickCount().wrapping_sub(li.dwTime) as f64 / 1000.0;
            }
        }
        0.0
    }

    pub fn show_window(hwnd: isize) {
        if hwnd == 0 {
            return;
        }
        unsafe {
            let h = hwnd as HWND;
            ShowWindow(h, if IsIconic(h) != 0 { SW_RESTORE } else { SW_SHOW });
            // Windows only lets the foreground app take focus: borrow the foreground thread's input for a moment
            let fg = GetForegroundWindow();
            let me = windows_sys::Win32::System::Threading::GetCurrentThreadId();
            let other = GetWindowThreadProcessId(fg, std::ptr::null_mut());
            if other != me {
                windows_sys::Win32::System::Threading::AttachThreadInput(me, other, 1);
            }
            BringWindowToTop(h);
            SetForegroundWindow(h);
            if other != me {
                windows_sys::Win32::System::Threading::AttachThreadInput(me, other, 0);
            }
        }
    }

    pub fn hide_window(hwnd: isize) {
        if hwnd != 0 {
            unsafe {
                ShowWindow(hwnd as HWND, SW_HIDE);
            }
        }
    }

    pub fn is_visible(hwnd: isize) -> bool {
        hwnd == 0 || unsafe { IsWindowVisible(hwnd as HWND) != 0 && IsIconic(hwnd as HWND) == 0 }
    }
}

#[cfg(not(windows))]
mod imp {
    use super::Cmd;
    pub fn start(_cb: Box<dyn Fn(Cmd) + Send + Sync>, _hotkeys: bool) {}
    pub fn running() -> bool {
        false
    }
    pub fn notify(_t: &str, _x: &str) {}
    pub fn tooltip(_t: &str) {}
    pub fn set_state(_p: bool, _h: bool) {}
    pub fn keep_awake(_on: bool) {}
    pub fn remove() {}
    pub fn idle_seconds() -> f64 {
        0.0
    }
    pub fn show_window(_h: isize) {}
    pub fn hide_window(_h: isize) {}
    pub fn is_visible(_h: isize) -> bool {
        true
    }
}

pub use imp::*;

/// The main window's handle (Windows), for showing / hiding it while egui isn't drawing.
pub fn hwnd_of(cc: &eframe::CreationContext) -> isize {
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    match cc.window_handle().map(|h| h.as_raw()) {
        Ok(RawWindowHandle::Win32(h)) => h.hwnd.get(),
        _ => 0,
    }
}
