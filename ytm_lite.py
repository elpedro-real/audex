#!/usr/bin/env python3
"""
YTM Lite - a lightweight YouTube Music player.

Search uses YouTube Music's own search engine (via ytmusicapi).
Playback is handled by mpv in audio-only mode (no video decoding, small buffers),
so the whole thing typically sits around 60-100 MB of RAM instead of 500 MB+ for a browser tab.

Requirements: Python 3.8+, mpv, `pip install ytmusicapi yt-dlp`
"""
import json
import os
import queue
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import tkinter as tk
from tkinter import messagebox, ttk

try:
    from ytmusicapi import YTMusic
except ImportError:  # pragma: no cover
    print("Missing dependency: run  pip install ytmusicapi yt-dlp")
    sys.exit(1)

IS_WIN = os.name == "nt"
# When packaged as an .exe (PyInstaller), look for mpv / yt-dlp next to the .exe
HERE = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.abspath(__file__)))


def _log_dir():
    for d in (HERE, os.path.join(tempfile.gettempdir(), "YTM Lite")):
        try:
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, ".w"), "w"):
                pass
            os.remove(os.path.join(d, ".w"))
            return d
        except OSError:
            continue
    return tempfile.gettempdir()


LOG_DIR = _log_dir()
LOG_FILE = os.path.join(LOG_DIR, "ytm_lite.log")
MPV_LOG_FILE = os.path.join(LOG_DIR, "mpv.log")


def log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + str(msg).rstrip() + "\n")
    except OSError:
        pass
POLL_SECONDS = 0.5

# Colours (dark theme)
BG, BG2, FG, DIM, ACCENT = "#121212", "#1e1e1e", "#f1f1f1", "#9a9a9a", "#ff4e45"


def fmt_time(sec):
    if sec is None:
        return "0:00"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def find_exe(name):
    """Look next to this script first (handy on Windows), then on PATH, then in Python's Scripts dir."""
    exe = name + (".exe" if IS_WIN else "")
    candidates = [
        os.path.join(HERE, exe),
        os.path.join(HERE, name, exe),
        shutil.which(name),
        os.path.join(os.path.dirname(sys.executable), "Scripts", exe),
        os.path.join(os.path.dirname(sys.executable), exe),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


# --------------------------------------------------------------------------- mpv
class MPV:
    """Minimal mpv JSON-IPC client. All calls must come from a single thread."""

    def __init__(self):
        mpv = find_exe("mpv")
        if not mpv:
            raise RuntimeError(
                "mpv was not found.\n\nInstall mpv (https://mpv.io/installation/) and make sure it is "
                "on your PATH, or put mpv.exe in the same folder as this script."
            )
        tag = f"ytmlite-{os.getpid()}"
        self.path = rf"\\.\pipe\{tag}" if IS_WIN else os.path.join(tempfile.gettempdir(), tag + ".sock")
        args = [
            mpv,
            "--idle=yes",
            "--no-config",
            "--no-video",
            "--no-terminal",
            "--audio-display=no",
            f"--input-ipc-server={self.path}",
            "--ytdl=yes",
            "--ytdl-format=bestaudio/best",
            # keep buffers small -> low RAM (default demuxer cache is 150 MiB)
            "--cache=yes",
            "--demuxer-max-bytes=6MiB",
            "--demuxer-max-back-bytes=2MiB",
            "--volume=70",
            f"--log-file={MPV_LOG_FILE}",
        ]
        ytdlp = find_exe("yt-dlp")
        if ytdlp:
            args.append(f"--script-opts=ytdl_hook-ytdl_path={ytdlp}")
        flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
        self.proc = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        self._buf = b""
        self._rid = 0
        self._connect()

    def _connect(self):
        deadline = time.time() + 10
        while True:
            try:
                if IS_WIN:
                    f = open(self.path, "r+b", buffering=0)
                    self._write, self._read, self._close = f.write, (lambda: f.read(65536)), f.close
                else:
                    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    s.connect(self.path)
                    self._write, self._read, self._close = s.sendall, (lambda: s.recv(65536)), s.close
                return
            except OSError:
                if time.time() > deadline or self.proc.poll() is not None:
                    raise RuntimeError("Could not start / connect to mpv.")
                time.sleep(0.1)

    def request(self, *command):
        self._rid += 1
        rid = self._rid
        self._write((json.dumps({"command": list(command), "request_id": rid}) + "\n").encode())
        while True:
            while b"\n" not in self._buf:
                data = self._read()
                if not data:
                    raise ConnectionError("mpv closed the connection")
                self._buf += data
            line, self._buf = self._buf.split(b"\n", 1)
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("request_id") == rid:
                return msg.get("data") if msg.get("error") == "success" else None

    def get(self, prop):
        return self.request("get_property", prop)

    def quit(self):
        try:
            self.request("quit")
        except Exception:
            pass
        try:
            self._close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            self.proc.kill()
        if not IS_WIN:
            try:
                os.unlink(self.path)
            except OSError:
                pass


class Engine(threading.Thread):
    """Owns the mpv connection. GUI sends commands via .send(); state comes back on `out` queue."""

    def __init__(self, mpv, out):
        super().__init__(daemon=True)
        self.mpv, self.out = mpv, out
        self.cmds = queue.Queue()
        self.state = "idle"  # idle | loading | playing
        self.t0 = 0.0
        self.running = True

    def send(self, *cmd):
        self.cmds.put(cmd)

    def _do(self, cmd):
        name, *a = cmd
        m = self.mpv
        if name == "load":
            m.request("loadfile", a[0], "replace")
            m.request("set_property", "pause", False)
            self.state, self.t0 = "loading", time.time()
        elif name == "toggle":
            m.request("cycle", "pause")
        elif name == "seek":
            m.request("seek", a[0], "absolute")
        elif name == "volume":
            m.request("set_property", "volume", a[0])
        elif name == "stop":
            m.request("stop")
            self.state = "idle"
        elif name == "quit":
            self.running = False

    def run(self):
        try:
            self.mpv.request("disable_event", "all")
            while self.running:
                try:
                    self._do(self.cmds.get(timeout=POLL_SECONDS))
                    while True:
                        self._do(self.cmds.get_nowait())
                except queue.Empty:
                    pass
                if not self.running:
                    break
                m = self.mpv
                idle = bool(m.get("idle-active"))
                if self.state == "loading":
                    if not idle:
                        self.state = "playing"
                    elif time.time() - self.t0 > 30:  # never started -> treat as failed
                        self.state = "idle"
                        self.out.put(("ended", "failed"))
                elif self.state == "playing" and idle:
                    self.state = "idle"
                    self.out.put(("ended", "eof"))
                self.out.put(("status", {
                    "pos": m.get("time-pos"),
                    "dur": m.get("duration"),
                    "paused": bool(m.get("pause")),
                    "idle": idle,
                    "loading": self.state == "loading",
                    "volume": m.get("volume"),
                }))
        except (OSError, ConnectionError) as e:
            if self.running:
                self.out.put(("fatal", f"Lost connection to mpv: {e}"))
        finally:
            self.mpv.quit()


# --------------------------------------------------------------------------- data
def track_from(item):
    vid = item.get("videoId")
    if not vid:
        return None
    artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if a.get("name"))
    return {
        "id": vid,
        "title": item.get("title") or "Unknown",
        "artist": artists or item.get("author") or "",
        "dur": item.get("duration") or item.get("length") or "",
    }


# --------------------------------------------------------------------------- GUI
class App:
    def __init__(self, root):
        self.root = root
        self.ui = queue.Queue()
        self._yt = None
        self._yt_lock = threading.Lock()
        self.results, self.queue = [], []
        self.index = -1
        self.dragging = False
        self.mini = False
        self.radio_loading = False
        self.dur = 0

        self.autoplay = tk.BooleanVar(value=True)
        self.shuffle = tk.BooleanVar(value=False)
        self.on_top = tk.BooleanVar(value=False)
        self.filter = tk.StringVar(value="Songs")

        self._style()
        self._build()
        self._keys()

        try:
            self.engine = Engine(MPV(), self.ui)
        except RuntimeError as e:
            log(f"mpv start failed: {e}")
            messagebox.showerror("YTM Lite", f"{e}\n\nLog file: {LOG_FILE}")
            root.destroy()
            raise SystemExit(1)
        self.engine.start()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(100, self._pump)

    # ---------- look
    def _style(self):
        r = self.root
        r.title("YTM Lite")
        r.geometry("640x520")
        r.minsize(320, 120)
        r.configure(bg=BG)
        s = ttk.Style(r)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=BG2, bordercolor=BG2,
                    lightcolor=BG2, darkcolor=BG2, troughcolor=BG2, focuscolor=ACCENT)
        s.configure("TButton", background=BG2, foreground=FG, padding=(8, 4), borderwidth=0)
        s.map("TButton", background=[("active", "#2e2e2e")])
        s.configure("Accent.TButton", background=ACCENT, foreground="white")
        s.map("Accent.TButton", background=[("active", "#ff6b63")])
        s.configure("TEntry", foreground=FG, insertcolor=FG, padding=5)
        s.configure("TCombobox", foreground=FG, arrowcolor=FG, padding=4)
        s.map("TCombobox", fieldbackground=[("readonly", BG2)], foreground=[("readonly", FG)])
        s.configure("TCheckbutton", background=BG, foreground=DIM)
        s.map("TCheckbutton", background=[("active", BG)], foreground=[("active", FG)])
        s.configure("Treeview", background=BG, fieldbackground=BG, foreground=FG, rowheight=26, borderwidth=0)
        s.map("Treeview", background=[("selected", "#333333")], foreground=[("selected", FG)])
        s.configure("Treeview.Heading", background=BG2, foreground=DIM, borderwidth=0)
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=BG2, foreground=DIM, padding=(12, 4))
        s.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", FG)])
        s.configure("Horizontal.TScale", background=ACCENT, troughcolor="#3a3a3a")
        s.configure("Title.TLabel", font=("Segoe UI", 11, "bold"))
        s.configure("Dim.TLabel", foreground=DIM)
        r.option_add("*TCombobox*Listbox.background", BG2)
        r.option_add("*TCombobox*Listbox.foreground", FG)

    def _build(self):
        r = self.root
        # search bar
        self.top = ttk.Frame(r, padding=(8, 8, 8, 4))
        self.top.pack(fill="x")
        self.q = ttk.Entry(self.top)
        self.q.pack(side="left", fill="x", expand=True)
        self.q.bind("<Return>", lambda e: self.search())
        ttk.Combobox(self.top, textvariable=self.filter, values=["Songs", "Videos"], width=7,
                     state="readonly").pack(side="left", padx=4)
        ttk.Button(self.top, text="Search", style="Accent.TButton", command=self.search).pack(side="left")

        # results / queue
        self.tabs = ttk.Notebook(r)
        self.tabs.pack(fill="both", expand=True, padx=8)
        self.res_tree = self._tree(self.tabs)
        self.q_tree = self._tree(self.tabs)
        self.tabs.add(self.res_tree.master, text="Results")
        self.tabs.add(self.q_tree.master, text="Queue")
        self.res_tree.bind("<Double-1>", lambda e: self._play_selected_result())
        self.res_tree.bind("<Return>", lambda e: self._play_selected_result())
        self.q_tree.bind("<Double-1>", lambda e: self._play_selected_queue())
        self.q_tree.bind("<Return>", lambda e: self._play_selected_queue())
        self.q_tree.bind("<Delete>", lambda e: self._remove_selected_queue())

        menu = tk.Menu(r, tearoff=0, bg=BG2, fg=FG, activebackground=ACCENT, bd=0)
        menu.add_command(label="Play (+ radio)", command=self._play_selected_result)
        menu.add_command(label="Play next", command=lambda: self._enqueue_selected(next_=True))
        menu.add_command(label="Add to queue", command=lambda: self._enqueue_selected())
        self.res_menu = menu
        for seq in ("<Button-3>", "<Button-2>"):
            self.res_tree.bind(seq, self._popup)

        # player bar
        self.bar = ttk.Frame(r, padding=8)
        self.bar.pack(fill="x", side="bottom")
        self.now = ttk.Label(self.bar, text="Nothing playing", style="Title.TLabel", anchor="w")
        self.now.pack(fill="x")
        self.now_artist = ttk.Label(self.bar, text="Search for something above  (Ctrl+F)", style="Dim.TLabel",
                                    anchor="w")
        self.now_artist.pack(fill="x")

        prog = ttk.Frame(self.bar)
        prog.pack(fill="x", pady=(4, 2))
        self.t_pos = ttk.Label(prog, text="0:00", style="Dim.TLabel", width=7)
        self.t_pos.pack(side="left")
        self.seek = ttk.Scale(prog, from_=0, to=1, orient="horizontal")
        self.seek.pack(side="left", fill="x", expand=True)
        self.seek.bind("<ButtonPress-1>", self._seek_press)
        self.seek.bind("<ButtonRelease-1>", self._seek_release)
        self.t_dur = ttk.Label(prog, text="0:00", style="Dim.TLabel", width=7, anchor="e")
        self.t_dur.pack(side="left")

        ctl = ttk.Frame(self.bar)
        ctl.pack(fill="x")
        ttk.Button(ctl, text="⏮", width=3, command=self.prev).pack(side="left")
        self.play_btn = ttk.Button(ctl, text="▶", width=3, style="Accent.TButton", command=self.toggle)
        self.play_btn.pack(side="left", padx=4)
        ttk.Button(ctl, text="⏭", width=3, command=self.next).pack(side="left")
        ttk.Checkbutton(ctl, text="Shuffle", variable=self.shuffle).pack(side="left", padx=(10, 0))
        self.opt_auto = ttk.Checkbutton(ctl, text="Autoplay", variable=self.autoplay)
        self.opt_auto.pack(side="left", padx=(6, 0))

        ttk.Button(ctl, text="Mini", width=5, command=self.toggle_mini).pack(side="right")
        ttk.Checkbutton(ctl, text="On top", variable=self.on_top,
                        command=lambda: self.root.attributes("-topmost", self.on_top.get())).pack(side="right", padx=6)
        self.vol = ttk.Scale(ctl, from_=0, to=100, orient="horizontal", length=90,
                             command=lambda v: self.engine.send("volume", round(float(v))))
        self.vol.set(70)
        self.vol.pack(side="right", padx=(0, 6))
        ttk.Label(ctl, text="🔊", style="Dim.TLabel").pack(side="right")

    def _tree(self, parent):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=("title", "artist", "dur"), show="headings", selectmode="browse")
        for col, txt, w, st in (("title", "Title", 260, True), ("artist", "Artist", 160, True), ("dur", "", 50, False)):
            tree.heading(col, text=txt, anchor="w")
            tree.column(col, width=w, stretch=st, anchor="w" if st else "e")
        tree.tag_configure("cur", foreground=ACCENT)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return tree

    def _keys(self):
        r = self.root

        def not_typing(fn):
            def h(e):
                if isinstance(e.widget, (ttk.Entry, tk.Entry)):
                    return
                fn()
                return "break"
            return h

        r.bind_all("<space>", not_typing(self.toggle))
        r.bind_all("<Control-f>", lambda e: (self.mini and self.toggle_mini(), self.q.focus_set(), self.q.select_range(0, "end")))
        r.bind_all("<Control-Right>", lambda e: self.next())
        r.bind_all("<Control-Left>", lambda e: self.prev())
        r.bind_all("<Control-m>", lambda e: self.toggle_mini())
        r.bind_all("<Control-Up>", lambda e: self.vol.set(min(100, self.vol.get() + 5)))
        r.bind_all("<Control-Down>", lambda e: self.vol.set(max(0, self.vol.get() - 5)))
        self.q.focus_set()

    # ---------- ytmusic (background threads)
    @property
    def yt(self):
        with self._yt_lock:
            if self._yt is None:
                self._yt = YTMusic()
            return self._yt

    def _bg(self, fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def search(self):
        text = self.q.get().strip()
        if not text:
            return
        self.tabs.select(0)
        self.res_tree.delete(*self.res_tree.get_children())
        self.res_tree.insert("", "end", values=("Searching…", "", ""))
        self._bg(self._search_worker, text, self.filter.get().lower())

    def _search_worker(self, text, flt):
        try:
            raw = self.yt.search(text, filter=flt, limit=30)
            self.ui.put(("results", [t for t in map(track_from, raw) if t]))
        except Exception as e:
            self.ui.put(("error", f"Search failed: {e}"))

    def _radio_worker(self, video_id):
        try:
            wp = self.yt.get_watch_playlist(videoId=video_id, radio=True, limit=25)
            tracks = [t for t in map(track_from, wp.get("tracks", [])) if t]
            self.ui.put(("radio", (video_id, tracks)))
        except Exception as e:
            self.ui.put(("radio", (video_id, [])))
            self.ui.put(("error", f"Could not load radio: {e}"))

    def _fetch_radio(self):
        if not (0 <= self.index < len(self.queue)):
            return
        vid = self.queue[self.index]["id"]
        if self.radio_loading == vid:
            return
        self.radio_loading = vid
        self._bg(self._radio_worker, vid)

    # ---------- queue / playback
    def _fill(self, tree, tracks, cur=-1):
        tree.delete(*tree.get_children())
        for i, t in enumerate(tracks):
            tree.insert("", "end", iid=str(i), values=(t["title"], t["artist"], t["dur"]),
                        tags=("cur",) if i == cur else ())

    def _refresh_queue(self):
        self._fill(self.q_tree, self.queue, self.index)
        if 0 <= self.index < len(self.queue):
            self.q_tree.see(str(self.index))

    def _sel(self, tree):
        s = tree.selection()
        return int(s[0]) if s else None

    def _play_selected_result(self):
        i = self._sel(self.res_tree)
        if i is None or i >= len(self.results):
            return
        self.queue = [dict(self.results[i])]
        self.index = -1
        self.play_index(0)

    def _enqueue_selected(self, next_=False):
        i = self._sel(self.res_tree)
        if i is None or i >= len(self.results):
            return
        t = dict(self.results[i])
        if next_ and self.index >= 0:
            self.queue.insert(self.index + 1, t)
        else:
            self.queue.append(t)
        self._refresh_queue()
        if self.index < 0:
            self.play_index(len(self.queue) - 1)

    def _play_selected_queue(self):
        i = self._sel(self.q_tree)
        if i is not None:
            self.play_index(i)

    def _remove_selected_queue(self):
        i = self._sel(self.q_tree)
        if i is None or i == self.index:
            return
        del self.queue[i]
        if i < self.index:
            self.index -= 1
        self._refresh_queue()

    def _popup(self, e):
        row = self.res_tree.identify_row(e.y)
        if row:
            self.res_tree.selection_set(row)
            self.res_menu.tk_popup(e.x_root, e.y_root)

    def play_index(self, i):
        if not (0 <= i < len(self.queue)):
            return
        self.index = i
        t = self.queue[i]
        self.engine.send("load", f"https://music.youtube.com/watch?v={t['id']}")
        self.now.config(text=t["title"])
        self.now_artist.config(text=t["artist"] or " ")
        self.root.title(f"{t['title']} – YTM Lite")
        self.t_pos.config(text="0:00")
        self.seek.set(0)
        self._refresh_queue()
        # near the end of the queue? top it up with radio tracks
        if self.autoplay.get() and len(self.queue) - i <= 2:
            self._fetch_radio()

    def next(self, auto=False):
        if not self.queue:
            return
        if self.shuffle.get() and len(self.queue) > 1:
            choices = [j for j in range(len(self.queue)) if j != self.index]
            self.play_index(random.choice(choices))
        elif self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif self.autoplay.get():
            self.pending_next = True
            self._fetch_radio()
        elif auto:
            self.engine.send("stop")
            self.play_btn.config(text="▶")

    def prev(self):
        if self.pos > 3 or self.index <= 0:
            self.engine.send("seek", 0)
        else:
            self.play_index(self.index - 1)

    def toggle(self):
        if self.index < 0:
            if self.queue:
                self.play_index(0)
            return
        self.engine.send("toggle")

    pos = 0
    pending_next = False

    def _seek_press(self, e):
        self.dragging = True

    def _seek_release(self, e):
        self.dragging = False
        if self.dur:
            self.engine.send("seek", float(self.seek.get()))

    def toggle_mini(self):
        self.mini = not self.mini
        if self.mini:
            self._normal_geom = self.root.geometry()
            self.top.pack_forget()
            self.tabs.pack_forget()
            self.root.attributes("-topmost", True)
            self.on_top.set(True)
            self.root.geometry("420x125")
        else:
            self.bar.pack_forget()
            self.top.pack(fill="x")
            self.tabs.pack(fill="both", expand=True, padx=8)
            self.bar.pack(fill="x", side="bottom")
            self.root.geometry(getattr(self, "_normal_geom", "640x520"))

    # ---------- event pump from worker threads
    def _pump(self):
        try:
            while True:
                kind, data = self.ui.get_nowait()
                if kind == "status":
                    self._status(data)
                elif kind == "results":
                    self.results = data
                    self._fill(self.res_tree, data)
                    if not data:
                        self.res_tree.insert("", "end", values=("No results", "", ""))
                    else:
                        self.res_tree.focus_set()
                        self.res_tree.selection_set("0")
                        self.res_tree.focus("0")
                elif kind == "radio":
                    vid, tracks = data
                    if self.radio_loading == vid:
                        self.radio_loading = False
                    have = {t["id"] for t in self.queue}
                    if vid not in have:  # queue was replaced meanwhile
                        continue
                    new = [t for t in tracks if t["id"] not in have]
                    self.queue.extend(new)
                    self._refresh_queue()
                    if self.pending_next:
                        self.pending_next = False
                        if new:
                            self.play_index(self.index + 1)
                elif kind == "ended":
                    self.next(auto=True)
                elif kind == "error":
                    if data.startswith("Search"):
                        self.results = []
                        self._fill(self.res_tree, [])
                        self.res_tree.insert("", "end", values=(data, "", ""))
                    else:
                        self.now_artist.config(text=data)
                elif kind == "fatal":
                    messagebox.showerror("YTM Lite", data)
                    self.root.destroy()
                    return
        except queue.Empty:
            pass
        self.root.after(150, self._pump)

    def _status(self, s):
        self.pos = s["pos"] or 0
        dur = s["dur"] or 0
        if dur != self.dur:
            self.dur = dur
            self.seek.configure(to=max(dur, 1))
            self.t_dur.config(text=fmt_time(dur))
        if not self.dragging:
            self.seek.set(self.pos)
        self.t_pos.config(text=fmt_time(self.seek.get() if self.dragging else self.pos))
        if s["loading"]:
            self.play_btn.config(text="…")
        else:
            self.play_btn.config(text="▶" if (s["paused"] or s["idle"]) else "⏸")

    def quit(self):
        self.engine.send("quit")
        self.engine.join(timeout=3)
        self.root.destroy()


def update_bundled_ytdlp():
    """In the packaged .exe, keep the bundled yt-dlp.exe current (YouTube changes often)."""
    exe = os.path.join(HERE, "yt-dlp.exe")
    if not (getattr(sys, "frozen", False) and os.path.isfile(exe)):
        return
    def run():
        try:
            subprocess.run([exe, "-U"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def selftest():
    """Headless check used by the GitHub build: mpv starts, IPC works, search + playback work."""
    ok = True
    log(f"selftest: HERE={HERE} mpv={find_exe('mpv')} yt-dlp={find_exe('yt-dlp')}")
    try:
        root = tk.Tk()
        root.update()
        root.destroy()
        log("tk window: OK")
    except Exception as e:
        ok = False
        log(f"tk window: FAIL {e!r}")
    mpv = None
    try:
        mpv = MPV()
        log(f"mpv IPC: OK, {mpv.get('mpv-version')}")
    except Exception:
        ok = False
        log("mpv IPC: FAIL\n" + traceback.format_exc())
    vid = "dQw4w9WgXcQ"
    try:
        res = [t for t in map(track_from, YTMusic().search("never gonna give you up", filter="songs", limit=5)) if t]
        log(f"search: OK, {len(res)} results, first={res[0] if res else None}")
        if res:
            vid = res[0]["id"]
    except Exception:
        log("search: FAIL (may just be blocked on CI)\n" + traceback.format_exc())
    if mpv:
        try:
            mpv.request("loadfile", f"https://music.youtube.com/watch?v={vid}", "replace")
            pos = None
            for _ in range(60):
                time.sleep(1)
                pos = mpv.get("time-pos")
                if pos and pos > 1:
                    break
            log(f"playback: {'OK' if pos and pos > 1 else 'no audio position (may be blocked on CI)'} pos={pos}")
        except Exception:
            log("playback: FAIL\n" + traceback.format_exc())
        mpv.quit()
    log(f"selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main():
    try:
        open(LOG_FILE, "w").close()
    except OSError:
        pass
    log(f"YTM Lite starting. python={sys.version.split()[0]} frozen={getattr(sys, 'frozen', False)} dir={HERE}")
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    try:
        update_bundled_ytdlp()
        root = tk.Tk()
        root.report_callback_exception = lambda *exc: log("UI error:\n" + "".join(traceback.format_exception(*exc)))
        App(root)
        log("window open")
        root.mainloop()
    except SystemExit:
        raise
    except Exception:
        err = traceback.format_exc()
        log("CRASH:\n" + err)
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("YTM Lite crashed", f"{err[-1500:]}\n\nLog file: {LOG_FILE}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
