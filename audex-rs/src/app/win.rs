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
    const WM_POPUP: u32 = WM_APP + 5;

    type MenuCb = Box<dyn FnOnce(usize) + Send>;

    #[derive(Default)]
    struct Shared {
        popup: Option<(Vec<String>, Option<usize>, MenuCb)>,
        tip: String,
        title: String,
        text: String,
        playing: bool,
        has_track: bool,
        awake: bool,
        /// for the tray menu: the song, and which of overlay / taskbar player / Chill mode are on
        song: String,
        on: [bool; 3],
        /// the menus' theme last applied (follows Windows' light / dark setting)
        dark: Option<bool>,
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
        let (song, on) = {
            let s = SHARED.lock();
            (s.song.clone(), s.on)
        };
        menu_theme();
        let m = CreatePopupMenu();
        let add = |id: usize, text: &str, flags: u32| {
            let w = wide(text);
            AppendMenuW(m, MF_STRING | flags, id, w.as_ptr());
        };
        let sep = || {
            AppendMenuW(m, MF_SEPARATOR, 0, std::ptr::null());
        };
        if has && !song.is_empty() {
            // what's playing, as a heading (greyed: not something to click)
            let mut t: String = song.chars().take(44).collect();
            if song.chars().count() > 44 {
                t.push('…');
            }
            add(0, &t, MF_GRAYED);
            sep();
            add(2, if playing { "Pause" } else { "Play" }, 0);
            add(3, "Next", 0);
            add(4, "Previous", 0);
            sep();
        }
        let tick = |b: bool| if b { MF_CHECKED } else { 0 };
        add(5, "Overlay", tick(on[0]));
        add(6, "Taskbar player", tick(on[1]));
        add(7, "Chill mode", tick(on[2]));
        sep();
        add(1, "Open Audex", 0);
        add(8, "Quit Audex", 0);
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

    /// Menus in Windows' own light or dark look, whichever Windows is set to (the taskbar's setting).
    unsafe fn menu_theme() {
        use windows_sys::Win32::System::LibraryLoader::{GetProcAddress, LoadLibraryW};
        use windows_sys::Win32::System::Registry::{RegGetValueW, HKEY_CURRENT_USER, RRF_RT_REG_DWORD};
        let mut v: u32 = 0;
        let mut n: u32 = 4;
        let key = wide("Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize");
        let name = wide("SystemUsesLightTheme");
        let light = RegGetValueW(HKEY_CURRENT_USER, key.as_ptr(), name.as_ptr(), RRF_RT_REG_DWORD, std::ptr::null_mut(),
                                 &mut v as *mut u32 as _, &mut n) == 0 && v != 0;
        let dark = !light;
        if SHARED.lock().dark == Some(dark) {
            return;
        }
        SHARED.lock().dark = Some(dark);
        // uxtheme's SetPreferredAppMode (#135) and FlushMenuThemes (#136): how Explorer gets its dark menus
        let ux = LoadLibraryW(wide("uxtheme.dll").as_ptr());
        if ux.is_null() {
            return;
        }
        if let Some(f) = GetProcAddress(ux, 135 as *const u8) {
            let set: unsafe extern "system" fn(i32) -> i32 = std::mem::transmute(f);
            set(if dark { 2 } else { 3 }); // force dark / force light
        }
        if let Some(f) = GetProcAddress(ux, 136 as *const u8) {
            let flush: unsafe extern "system" fn() = std::mem::transmute(f);
            flush();
        }
    }

    unsafe fn popup_now(h: HWND) {
        let Some((items, checked, cb)) = SHARED.lock().popup.take() else {
            return;
        };
        menu_theme();
        let m = CreatePopupMenu();
        for (i, t) in items.iter().enumerate() {
            if t == "-" {
                AppendMenuW(m, MF_SEPARATOR, 0, std::ptr::null());
            } else {
                let w = wide(t);
                AppendMenuW(m, MF_STRING | if checked == Some(i) { MF_CHECKED } else { 0 }, i + 1, w.as_ptr());
            }
        }
        let mut pt = POINT { x: 0, y: 0 };
        GetCursorPos(&mut pt);
        SetForegroundWindow(h);
        // open upwards from the bottom of the screen (the taskbar player), downwards elsewhere
        let up = pt.y > GetSystemMetrics(SM_CYSCREEN) * 2 / 3;
        let id = TrackPopupMenu(m, TPM_RETURNCMD | TPM_RIGHTBUTTON | if up { TPM_BOTTOMALIGN } else { 0 }, pt.x, pt.y, 0, h, std::ptr::null());
        PostMessageW(h, WM_NULL, 0, 0);
        DestroyMenu(m);
        if id > 0 {
            cb(id as usize - 1);
        }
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
            WM_POPUP => {
                popup_now(h);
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

    /// What the tray menu shows: the song, and whether the overlay / taskbar player / Chill mode are on.
    pub fn set_menu(song: &str, on: [bool; 3]) {
        let mut s = SHARED.lock();
        if s.song != song {
            s.song = song.to_string();
        }
        s.on = on;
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

    /// Can be called from any thread, even one holding the app's lock: the window's own thread may be waiting
    /// on that lock, and a call that waits for it would freeze both. So the work happens on a thread of its own.
    pub fn show_window(hwnd: isize) {
        if hwnd == 0 {
            return;
        }
        std::thread::spawn(move || unsafe {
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
        });
    }

    /// Hand memory Audex isn't using back to Windows (while it's hidden). Pages come back by themselves if needed.
    pub fn trim_memory() {
        unsafe {
            let me = windows_sys::Win32::System::Threading::GetCurrentProcess();
            windows_sys::Win32::System::Threading::SetProcessWorkingSetSize(me, usize::MAX, usize::MAX);
        }
    }

    pub fn hide_window(hwnd: isize) {
        if hwnd != 0 {
            unsafe {
                ShowWindowAsync(hwnd as HWND, SW_HIDE); // never waits for the window's thread
            }
        }
    }

    pub fn is_visible(hwnd: isize) -> bool {
        hwnd == 0 || unsafe { IsWindowVisible(hwnd as HWND) != 0 && IsIconic(hwnd as HWND) == 0 }
    }

    /// A native right-click menu at the pointer ("-" = separator); `cb` gets the chosen index.
    /// Shown by the tray thread, so it works from any window. False when there's no tray thread.
    pub fn popup(items: Vec<String>, checked: Option<usize>, cb: Box<dyn FnOnce(usize) + Send>) -> bool {
        if !running() {
            return false;
        }
        SHARED.lock().popup = Some((items, checked, cb));
        post(WM_POPUP);
        true
    }

    /// One of our own top-level windows, by title.
    pub fn find(title: &str) -> isize {
        let t = wide(title);
        unsafe {
            let mut h = FindWindowW(std::ptr::null(), t.as_ptr());
            let me = windows_sys::Win32::System::Threading::GetCurrentProcessId();
            while !h.is_null() {
                let mut pid = 0u32;
                GetWindowThreadProcessId(h, &mut pid);
                if pid == me {
                    return h as isize;
                }
                h = FindWindowExW(std::ptr::null_mut(), h, std::ptr::null(), t.as_ptr());
            }
        }
        0
    }

    /// Show / hide without taking the focus, stay above everything (incl. the taskbar); move/size if given (pixels).
    pub fn place(hwnd: isize, rect: Option<(i32, i32, i32, i32)>, show: Option<bool>) {
        if hwnd == 0 {
            return;
        }
        unsafe {
            // async: called from the background tick too, which must never wait for the window's thread
            let mut f = SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_ASYNCWINDOWPOS;
            let (x, y, w, h) = rect.unwrap_or((0, 0, 0, 0));
            if rect.is_none() {
                f |= SWP_NOMOVE | SWP_NOSIZE;
            }
            match show {
                Some(true) => f |= SWP_SHOWWINDOW,
                Some(false) => f |= SWP_HIDEWINDOW,
                None => {}
            }
            SetWindowPos(hwnd as HWND, HWND_TOPMOST, x, y, w, h, f);
        }
    }

    /// Never take the focus from the app you're in, and stay out of Alt+Tab.
    pub fn no_activate(hwnd: isize) {
        if hwnd == 0 {
            return;
        }
        unsafe {
            let ex = GetWindowLongPtrW(hwnd as HWND, GWL_EXSTYLE);
            SetWindowLongPtrW(hwnd as HWND, GWL_EXSTYLE, ex | (WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) as isize);
        }
    }

    pub fn rect_of(hwnd: isize) -> Option<(i32, i32, i32, i32)> {
        let mut r = RECT { left: 0, top: 0, right: 0, bottom: 0 };
        (hwnd != 0 && unsafe { GetWindowRect(hwnd as HWND, &mut r) } != 0).then_some((r.left, r.top, r.right, r.bottom))
    }

    /// Where the taskbar is: (rect, left edge of the clock / tray area, light theme, widgets button shown).
    pub fn taskbar_info() -> Option<((i32, i32, i32, i32), Option<i32>, bool, bool)> {
        unsafe {
            let cls = wide("Shell_TrayWnd");
            let tb = FindWindowW(cls.as_ptr(), std::ptr::null());
            if tb.is_null() {
                return None;
            }
            let r = rect_of(tb as isize)?;
            let tn = wide("TrayNotifyWnd");
            let n = FindWindowExW(tb, std::ptr::null_mut(), tn.as_ptr(), std::ptr::null());
            let tray_left = rect_of(n as isize).filter(|r2| r.0 < r2.0 && r2.0 < r.2 && r2.2 - r2.0 > 40).map(|r2| r2.0);
            let hk = winreg::RegKey::predef(winreg::enums::HKEY_CURRENT_USER);
            let light = hk.open_subkey(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
                .and_then(|k| k.get_value::<u32, _>("SystemUsesLightTheme")).is_ok_and(|v| v == 1);
            let widgets = hk.open_subkey(r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced")
                .and_then(|k| k.get_value::<u32, _>("TaskbarDa")).map_or(true, |v| v != 0);
            Some((r, tray_left, light, widgets))
        }
    }

    /// Where the taskbar's own buttons are (Start, search, app icons…), as (left, right) of the middle
    /// group, and where the free space on the left starts (after the Widgets button). Read with UI
    /// Automation on a thread of its own, at most once a second, and only while someone asks.
    pub fn taskbar_buttons() -> Option<(i32, i32, i32)> {
        static ASKED: Lazy<Mutex<f64>> = Lazy::new(|| Mutex::new(0.0));
        static LAST: Lazy<Mutex<Option<(i32, i32, i32)>>> = Lazy::new(|| Mutex::new(None));
        static STARTED: OnceCell<()> = OnceCell::new();
        *ASKED.lock() = crate::core::now();
        STARTED.get_or_init(|| {
            std::thread::Builder::new().name("taskbar-scan".into()).spawn(|| {
                use windows::Win32::System::Com::*;
                use windows::Win32::UI::Accessibility::*;
                unsafe {
                    let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
                    let Ok(uia) = CoCreateInstance::<_, IUIAutomation>(&CUIAutomation, None, CLSCTX_INPROC_SERVER) else { return };
                    loop {
                        if crate::core::now() - *ASKED.lock() < 5.0 {
                            *LAST.lock() = scan(&uia);
                        }
                        std::thread::sleep(std::time::Duration::from_millis(1000));
                    }
                }
            }).ok();
        });
        *LAST.lock()
    }

    unsafe fn scan(uia: &windows::Win32::UI::Accessibility::IUIAutomation) -> Option<(i32, i32, i32)> {
        use windows::Win32::UI::Accessibility::*;
        let cls = wide("Shell_TrayWnd");
        let tb = FindWindowW(cls.as_ptr(), std::ptr::null());
        if tb.is_null() {
            return None;
        }
        let (l, _, r, _) = rect_of(tb as isize)?;
        let tn = wide("TrayNotifyWnd");
        let n = FindWindowExW(tb, std::ptr::null_mut(), tn.as_ptr(), std::ptr::null());
        let tray_left = rect_of(n as isize).map(|x| x.0).filter(|x| *x > l && *x < r).unwrap_or(r);
        let el = uia.ElementFromHandle(windows::Win32::Foundation::HWND(tb as *mut _)).ok()?;
        let all = el.FindAll(TreeScope_Descendants, &uia.CreateTrueCondition().ok()?).ok()?;
        let (mut lo, mut hi, mut widgets_right) = (i32::MAX, i32::MIN, l);
        for i in 0..all.Length().unwrap_or(0) {
            let Ok(e) = all.GetElement(i) else { continue };
            let ct = e.CurrentControlType().map(|c| c.0).unwrap_or(0);
            // buttons, menu items, list items, split buttons
            if ![50000, 50011, 50007, 50031].contains(&ct) || e.CurrentIsOffscreen().map(|b| b.as_bool()).unwrap_or(false) {
                continue;
            }
            let Ok(b) = e.CurrentBoundingRectangle() else { continue };
            let w = b.right - b.left;
            if w <= 0 || w > (r - l) / 3 || b.right > tray_left || b.left < l {
                continue;
            }
            let id = e.CurrentAutomationId().map(|s| s.to_string()).unwrap_or_default();
            if id == "WidgetsButton" && b.left < l + (r - l) / 4 {
                widgets_right = widgets_right.max(b.right);
                continue;
            }
            lo = lo.min(b.left);
            hi = hi.max(b.right);
        }
        (lo <= hi).then_some((lo, hi, widgets_right))
    }

    /// Round a borderless window's corners. On Windows 11 Windows draws them itself (smooth, with a thin border in
    /// `border` = 0xRRGGBB) and this returns true: paint the window as a plain rectangle. Older Windows gets the window
    /// clipped to a rounded shape (returns false).
    pub fn round_corners(hwnd: isize, radius: i32, border: u32) -> bool {
        use windows_sys::Win32::Graphics::Dwm::DwmSetWindowAttribute;
        use windows_sys::Win32::Graphics::Gdi::{CreateRoundRectRgn, SetWindowRgn};
        // hwnd → (native rounding works, last size / radius / border applied)
        static DONE: Lazy<Mutex<std::collections::HashMap<isize, (bool, (i32, i32, i32, u32))>>> = Lazy::new(Default::default);
        if hwnd == 0 {
            return false;
        }
        unsafe {
            let mut rc: RECT = std::mem::zeroed();
            if GetClientRect(hwnd as HWND, &mut rc) == 0 || rc.right <= 0 {
                return DONE.lock().get(&hwnd).is_some_and(|d| d.0);
            }
            let key = (rc.right, rc.bottom, radius, border);
            let prev = DONE.lock().get(&hwnd).copied();
            if let Some((native, k)) = prev {
                if native && k.3 == border {
                    return true;
                }
                if k == key {
                    return native;
                }
            }
            const CORNER_PREFERENCE: u32 = 33;
            const BORDER_COLOR: u32 = 34;
            let round: u32 = 2; // DWMWCP_ROUND
            let native = DwmSetWindowAttribute(hwnd as HWND, CORNER_PREFERENCE, &round as *const u32 as _, 4) == 0;
            if native {
                // COLORREF is 0x00BBGGRR
                let cref = ((border & 0xff) << 16) | (border & 0xff00) | ((border >> 16) & 0xff);
                DwmSetWindowAttribute(hwnd as HWND, BORDER_COLOR, &cref as *const u32 as _, 4);
            } else {
                let rgn = CreateRoundRectRgn(0, 0, rc.right + 1, rc.bottom + 1, radius * 2, radius * 2);
                SetWindowRgn(hwnd as HWND, rgn, 1); // the window owns the region from here on
            }
            DONE.lock().insert(hwnd, (native, key));
            native
        }
    }

    /// A game or video is fullscreen: the taskbar is hidden, so the taskbar player hides too.
    pub fn fullscreen_app_in_front() -> bool {
        use windows_sys::Win32::Graphics::Gdi::*;
        unsafe {
            let fg = GetForegroundWindow();
            if fg.is_null() {
                return false;
            }
            let mut buf = [0u16; 64];
            let n = GetClassNameW(fg, buf.as_mut_ptr(), 64);
            let cls = String::from_utf16_lossy(&buf[..n.max(0) as usize]);
            if ["Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"].contains(&cls.as_str()) {
                return false;
            }
            let Some(r) = rect_of(fg as isize) else { return false };
            let mon = MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST);
            let mut mi: MONITORINFO = std::mem::zeroed();
            mi.cbSize = std::mem::size_of::<MONITORINFO>() as u32;
            if GetMonitorInfoW(mon, &mut mi) == 0 {
                return false;
            }
            let m = mi.rcMonitor;
            r.0 <= m.left && r.1 <= m.top && r.2 >= m.right && r.3 >= m.bottom
        }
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
    pub fn set_menu(_s: &str, _o: [bool; 3]) {}
    pub fn keep_awake(_on: bool) {}
    pub fn remove() {}
    pub fn idle_seconds() -> f64 {
        0.0
    }
    pub fn show_window(_h: isize) {}
    pub fn hide_window(_h: isize) {}
    pub fn trim_memory() {}
    pub fn is_visible(_h: isize) -> bool {
        true
    }
    pub fn popup(_i: Vec<String>, _c: Option<usize>, _cb: Box<dyn FnOnce(usize) + Send>) -> bool {
        false
    }
    pub fn find(_t: &str) -> isize {
        0
    }
    pub fn place(_h: isize, _r: Option<(i32, i32, i32, i32)>, _s: Option<bool>) {}
    pub fn no_activate(_h: isize) {}
    pub fn rect_of(_h: isize) -> Option<(i32, i32, i32, i32)> {
        None
    }
    pub fn taskbar_info() -> Option<((i32, i32, i32, i32), Option<i32>, bool, bool)> {
        None
    }
    pub fn taskbar_buttons() -> Option<(i32, i32, i32)> {
        None
    }
    pub fn round_corners(_h: isize, _r: i32, _b: u32) -> bool {
        false
    }
    pub fn fullscreen_app_in_front() -> bool {
        false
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
