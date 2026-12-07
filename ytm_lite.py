#!/usr/bin/env python3
"""
YTM Lite - a lightweight YouTube Music player.

* Search, playlists, albums and links come from YouTube Music itself (ytmusicapi).
* Audio is played by mpv (audio only, small buffers) -> low RAM, no browser.
* UI: CustomTkinter. Closing the window keeps it running in the system tray.

Requirements (when running from source): Python 3.9+, mpv,
    pip install -r requirements.txt
"""
import io
import json
import os
import queue
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk
import requests
from PIL import Image, ImageDraw, ImageTk
from ytmusicapi import YTMusic
import ytmusicapi

APP = "YTM Lite"
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)
# When packaged as an .exe, mpv / yt-dlp sit next to the .exe
HERE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
POLL_SECONDS = 0.5
INSTANCE_PORT = 47813

# ---------------------------------------------------------------- theme
BG = "#0e0e10"
SIDEBAR = "#131316"
CARD = "#18181c"
CARD2 = "#202026"
HOVER = "#2a2a31"
FG = "#f4f4f5"
DIM = "#9b9ba6"
FAINT = "#5c5c66"
ACCENT = "#ff2e55"
ACCENT_H = "#ff5574"
FONT = "Segoe UI" if IS_WIN else ("Helvetica Neue" if IS_MAC else "DejaVu Sans")

EQ_FREQS = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
EQ_LABELS = ["32", "64", "125", "250", "500", "1K", "2K", "4K", "8K", "16K"]
EQ_RANGE = 15
# name: (10 band gains in dB, bass shelf dB, treble shelf dB)
EQ_PRESETS = {
    "Flat":          ([0, 0, 0, 0, 0, 0, 0, 0, 0, 0], 0, 0),
    "Bass Boost":    ([6, 7, 6, 3, 0.5, 0, 0, 0, 0, 0], 5, 0),
    "Bass Boost+":   ([9, 10, 8, 4, 0, -1, 0, 0, 1, 1], 8, 1),
    "Sub Bass":      ([12, 10, 5, 1, 0, 0, 0, 0, 0, 0], 4, 0),
    "Bass Reducer":  ([-8, -7, -5, -2, -0.5, 0, 0, 0, 0, 0], 0, 0),
    "Treble Boost":  ([0, 0, 0, 0, 0, 1, 3, 5, 7, 8], 0, 2),
    "Vocal":         ([-3, -3, -2, 1, 4, 5, 4, 2, 0, -1], 0, 0),
    "Rock":          ([6, 5, 3, 1, -1, -1, 1, 3, 5, 6], 2, 1),
    "Pop":           ([-1, 2, 4, 5, 3, 0, -1, -1, 0, 1], 1, 1),
    "Electronic":    ([7, 6, 2, 0, -2, 1, 0, 2, 5, 6], 3, 1),
    "Hip-Hop":       ([7, 6, 3, 3, -1, -1, 1, -1, 2, 3], 4, 0),
    "Jazz":          ([3, 2, 1, 2, -1, -1, 0, 1, 2, 3], 0, 1),
    "Classical":     ([4, 3, 2, 1, -1, -1, 0, 2, 3, 4], 0, 0),
    "Acoustic":      ([4, 4, 3, 1, 2, 2, 3, 3, 3, 2], 0, 0),
    "Loudness":      ([7, 5, 1, 0, -2, -1, 0, 2, 5, 6], 3, 2),
    "Car":           ([6, 5, 3, 0, -1, 0, 1, 2, 3, 3], 4, 1),
    "Headphones":    ([4, 3, 1, 0, -1, 0, 1, 2, 3, 2], 2, 0),
    "Late Night":    ([2, 2, 1, 0, 0, 0, 0, 0, 0, -1], 1, -2),
}


# ---------------------------------------------------------------- paths / logging
def _data_dir():
    if IS_WIN:
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP)
    elif IS_MAC:
        d = os.path.expanduser("~/Library/Application Support/" + APP)
    else:
        d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "ytm-lite")
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except OSError:
        d = os.path.join(tempfile.gettempdir(), APP)
        os.makedirs(d, exist_ok=True)
        return d


DATA_DIR = _data_dir()
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
AUTH_FILE = os.path.join(DATA_DIR, "browser.json")
LOG_FILE = os.path.join(DATA_DIR, "ytm_lite.log")
MPV_LOG_FILE = os.path.join(DATA_DIR, "mpv.log")


def log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + str(msg).rstrip() + "\n")
    except OSError:
        pass


def fmt_time(sec):
    if not sec:
        return "0:00"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def short(text, n):
    text = text or ""
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def find_exe(name):
    exe = name + (".exe" if IS_WIN else "")
    for c in (os.path.join(HERE, exe), os.path.join(HERE, name, exe), shutil.which(name),
              os.path.join(os.path.dirname(sys.executable), "Scripts", exe),
              os.path.join(os.path.dirname(sys.executable), exe)):
        if c and os.path.isfile(c):
            return c
    return None


# ---------------------------------------------------------------- icons (drawn, no image files needed)
def draw_icon(name, color, size=24, scale=2):
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = color
    w = max(2, int(S * 0.085))

    def P(x, y):
        return (x * S, y * S)

    def box(x0, y0, x1, y1):
        return [P(x0, y0), P(x1, y1)]

    if name == "play":
        d.polygon([P(.32, .2), P(.32, .8), P(.8, .5)], fill=c)
    elif name == "pause":
        d.rounded_rectangle(box(.26, .2, .42, .8), radius=S * .04, fill=c)
        d.rounded_rectangle(box(.58, .2, .74, .8), radius=S * .04, fill=c)
    elif name == "next":
        d.polygon([P(.2, .22), P(.2, .78), P(.62, .5)], fill=c)
        d.rounded_rectangle(box(.66, .22, .78, .78), radius=S * .03, fill=c)
    elif name == "prev":
        d.polygon([P(.8, .22), P(.8, .78), P(.38, .5)], fill=c)
        d.rounded_rectangle(box(.22, .22, .34, .78), radius=S * .03, fill=c)
    elif name == "shuffle":
        d.line([P(.12, .3), P(.32, .3), P(.62, .7), P(.78, .7)], fill=c, width=w, joint="curve")
        d.line([P(.12, .7), P(.32, .7), P(.62, .3), P(.78, .3)], fill=c, width=w, joint="curve")
        d.polygon([P(.74, .18), P(.74, .42), P(.92, .3)], fill=c)
        d.polygon([P(.74, .58), P(.74, .82), P(.92, .7)], fill=c)
    elif name in ("repeat", "repeat1"):
        d.rounded_rectangle(box(.14, .28, .86, .76), radius=S * .14, outline=c, width=w)
        d.rectangle(box(.42, .2, .6, .36), fill=(0, 0, 0, 0))
        d.polygon([P(.5, .16), P(.5, .4), P(.66, .28)], fill=c)
        if name == "repeat1":
            d.line([P(.5, .44), P(.5, .64)], fill=c, width=w)
    elif name in ("volume", "mute"):
        d.polygon([P(.1, .38), P(.27, .38), P(.48, .18), P(.48, .82), P(.27, .62), P(.1, .62)], fill=c)
        if name == "volume":
            d.arc(box(.36, .3, .7, .7), -55, 55, fill=c, width=w)
            d.arc(box(.32, .14, .9, .86), -55, 55, fill=c, width=w)
        else:
            d.line([P(.62, .36), P(.88, .64)], fill=c, width=w)
            d.line([P(.62, .64), P(.88, .36)], fill=c, width=w)
    elif name == "search":
        d.ellipse(box(.14, .14, .62, .62), outline=c, width=w)
        d.line([P(.56, .56), P(.86, .86)], fill=c, width=int(w * 1.3))
    elif name == "library":
        d.rounded_rectangle(box(.16, .16, .27, .84), radius=S * .03, fill=c)
        d.rounded_rectangle(box(.37, .16, .48, .84), radius=S * .03, fill=c)
        d.polygon([P(.57, .22), P(.67, .17), P(.88, .78), P(.78, .83)], fill=c)
    elif name == "queue":
        for y, x1 in ((.26, .86), (.46, .86), (.66, .48)):
            d.line([P(.14, y), P(x1, y)], fill=c, width=w)
        d.polygon([P(.6, .56), P(.6, .86), P(.88, .71)], fill=c)
    elif name == "eq":
        for x, k in ((.25, .62), (.5, .34), (.75, .56)):
            d.line([P(x, .14), P(x, .86)], fill=c, width=max(2, w // 2))
            d.ellipse(box(x - .09, k - .09, x + .09, k + .09), fill=c)
    elif name == "account":
        d.ellipse(box(.34, .12, .66, .44), outline=c, width=w)
        d.arc(box(.16, .52, .84, 1.16), 180, 360, fill=c, width=w)
    elif name == "mini":
        d.rounded_rectangle(box(.1, .2, .9, .8), radius=S * .08, outline=c, width=w)
        d.rounded_rectangle(box(.48, .48, .8, .72), radius=S * .04, fill=c)
    elif name == "note":
        d.ellipse(box(.22, .58, .5, .82), fill=c)
        d.line([P(.47, .7), P(.47, .18)], fill=c, width=w)
        d.polygon([P(.47, .16), P(.78, .26), P(.78, .4), P(.47, .3)], fill=c)
    elif name == "back":
        d.line([P(.62, .18), P(.3, .5), P(.62, .82)], fill=c, width=int(w * 1.2), joint="curve")
    elif name == "link":
        d.rounded_rectangle(box(.08, .34, .56, .66), radius=S * .16, outline=c, width=w)
        d.rounded_rectangle(box(.44, .34, .92, .66), radius=S * .16, outline=c, width=w)
    elif name == "heart":
        d.ellipse(box(.12, .18, .52, .56), fill=c)
        d.ellipse(box(.48, .18, .88, .56), fill=c)
        d.polygon([P(.14, .44), P(.86, .44), P(.5, .86)], fill=c)
    return im.resize((size * scale, size * scale), Image.LANCZOS)


def round_button(name, size=44, bg=FG, fg="#111111", scale=2):
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([0, 0, S - 1, S - 1], fill=bg)
    ic = draw_icon(name, fg, size=int(size * 0.5), scale=4)
    im.paste(ic, ((S - ic.width) // 2, (S - ic.height) // 2), ic)
    return im.resize((size * scale, size * scale), Image.LANCZOS)


def app_icon(size=256):
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S * .24, fill=ACCENT)
    d.ellipse([S * .2, S * .2, S * .8, S * .8], outline="white", width=int(S * .06))
    d.polygon([(S * .43, S * .36), (S * .43, S * .64), (S * .65, S * .5)], fill="white")
    return im.resize((size, size), Image.LANCZOS)


def rounded(im, radius):
    im = im.convert("RGBA")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1], radius=radius, fill=255)
    im.putalpha(mask)
    return im


def placeholder_cover(px):
    im = Image.new("RGBA", (px, px), CARD2)
    note = draw_icon("note", FAINT, size=px // 4, scale=2)
    im.paste(note, ((px - note.width) // 2, (px - note.height) // 2), note)
    return rounded(im, px // 8)


# ---------------------------------------------------------------- mpv
class MPV:
    """Minimal mpv JSON-IPC client. All calls must come from a single thread."""

    def __init__(self):
        mpv = find_exe("mpv")
        if not mpv:
            raise RuntimeError(
                "mpv was not found.\n\nInstall mpv (https://mpv.io/installation/) and make sure it is "
                "on your PATH, or put mpv.exe in the same folder as this program.")
        tag = f"ytmlite-{os.getpid()}"
        self.path = rf"\\.\pipe\{tag}" if IS_WIN else os.path.join(tempfile.gettempdir(), tag + ".sock")
        args = [mpv, "--idle=yes", "--no-config", "--no-video", "--no-terminal", "--audio-display=no",
                f"--input-ipc-server={self.path}", "--ytdl=yes", "--ytdl-format=bestaudio/best",
                "--cache=yes", "--demuxer-max-bytes=6MiB", "--demuxer-max-back-bytes=2MiB",
                "--volume=70", "--audio-client-name=YTM Lite", f"--log-file={MPV_LOG_FILE}"]
        ytdlp = find_exe("yt-dlp")
        if ytdlp:
            args.append(f"--script-opts=ytdl_hook-ytdl_path={ytdlp}")
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL,
                                     creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        self._buf = b""
        self._rid = 0
        self.last_error = None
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
                self.last_error = msg.get("error")
                return msg.get("data") if msg.get("error") == "success" else None

    def get(self, prop):
        return self.request("get_property", prop)

    def quit(self):
        for fn in (lambda: self.request("quit"), self._close, lambda: self.proc.wait(timeout=2)):
            try:
                fn()
            except Exception:
                pass
        if self.proc.poll() is None:
            self.proc.kill()
        if not IS_WIN:
            try:
                os.unlink(self.path)
            except OSError:
                pass


class Engine(threading.Thread):
    """Owns the mpv connection. GUI sends commands via .send(); state comes back on `out`."""

    def __init__(self, mpv, out):
        super().__init__(daemon=True)
        self.mpv, self.out = mpv, out
        self.cmds = queue.Queue()
        self.state = "idle"
        self.t0 = 0.0
        self.direct = False
        self.running = True

    def send(self, *cmd):
        self.cmds.put(cmd)

    def _do(self, cmd):
        name, *a = cmd
        m = self.mpv
        if name == "load":
            url, ua, direct = a[0], a[1], a[2]
            if direct:
                # already-resolved stream URL: skip mpv's own yt-dlp lookup entirely
                opts = "ytdl=no" + (f",user-agent=%{len(ua.encode())}%{ua}" if ua else "")
                m.request("loadfile", url, "replace", -1, opts)
                if m.last_error != "success":  # older mpv without per-file options
                    m.request("loadfile", url, "replace")
            else:
                m.request("loadfile", url, "replace")
            m.request("set_property", "pause", False)
            self.state, self.t0, self.direct = "loading", time.time(), direct
        elif name == "toggle":
            m.request("cycle", "pause")
        elif name == "seek":
            m.request("seek", a[0], "absolute")
        elif name == "volume":
            m.request("set_property", "volume", a[0])
        elif name == "mute":
            m.request("set_property", "mute", a[0])
        elif name == "af":
            m.request("set_property", "af", a[0])
            log(f"audio filter: {m.get('af')}")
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
                    elif self.direct and time.time() - self.t0 > 2.5:  # stale / blocked stream URL
                        self.state = "idle"
                        self.out.put(("ended", "failed-direct"))
                    elif time.time() - self.t0 > 30:
                        self.state = "idle"
                        self.out.put(("ended", "failed"))
                elif self.state == "playing" and idle:
                    self.state = "idle"
                    self.out.put(("ended", "eof"))
                pos = m.get("time-pos")
                self.out.put(("status", {"pos": pos, "dur": m.get("duration"),
                                         "paused": bool(m.get("pause")), "idle": idle,
                                         "loading": self.state == "loading" or (not idle and pos is None)}))
        except (OSError, ConnectionError) as e:
            if self.running:
                self.out.put(("fatal", f"Lost connection to mpv: {e}"))
        finally:
            self.mpv.quit()


class Resolver:
    """Looks up direct audio-stream URLs with yt-dlp *ahead of time* (next songs in the queue),
    so pressing Next starts playing immediately instead of waiting for a lookup."""

    def __init__(self):
        self.exe = find_exe("yt-dlp")
        self.cache = {}    # video id -> (url, user_agent, expires_at)
        self.waiting = {}  # video id -> callbacks waiting for an in-flight lookup
        self.lock = threading.Lock()
        self.slots = threading.Semaphore(2)

    def get(self, vid):
        with self.lock:
            e = self.cache.get(vid)
        return e if e and e[2] - time.time() > 600 else None

    def busy(self, vid):
        with self.lock:
            return vid in self.waiting

    def drop(self, vid):
        with self.lock:
            self.cache.pop(vid, None)

    def resolve(self, vid, cb=None):
        if not self.exe:
            if cb:
                cb(None)
            return
        hit = self.get(vid)
        if hit:
            if cb:
                cb(hit)
            return
        with self.lock:
            if vid in self.waiting:
                if cb:
                    self.waiting[vid].append(cb)
                return
            self.waiting[vid] = [cb] if cb else []
        threading.Thread(target=self._run, args=(vid,), daemon=True).start()

    def _run(self, vid):
        res = None
        t0 = time.time()
        with self.slots:
            try:
                r = subprocess.run([self.exe, "-J", "--no-playlist", "--no-warnings", "-f", "bestaudio/best",
                                    "--", f"https://music.youtube.com/watch?v={vid}"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
                                   creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
                if r.returncode == 0:
                    d = json.loads(r.stdout)
                    url = d.get("url")
                    if url:
                        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                        try:
                            exp = int((q.get("expire") or ["0"])[0]) or time.time() + 3600
                        except ValueError:
                            exp = time.time() + 3600
                        res = (url, (d.get("http_headers") or {}).get("User-Agent", ""), exp)
                else:
                    log(f"prefetch {vid} failed: {r.stderr.strip()[-300:]}")
            except Exception as e:
                log(f"prefetch {vid} error: {e!r}")
        if res:
            log(f"prefetched {vid} in {time.time() - t0:.1f}s")
        with self.lock:
            if res:
                self.cache[vid] = res
                while len(self.cache) > 60:
                    self.cache.pop(next(iter(self.cache)))
            cbs = self.waiting.pop(vid, [])
        for cb in cbs:
            if cb:
                try:
                    cb(res)
                except Exception:
                    log("resolver callback failed\n" + traceback.format_exc())


def eq_filter(gains, enabled=True, bass=0.0, treble=0.0, preamp=0.0):
    """Builds the mpv/ffmpeg audio filter chain:
    preamp -> bass shelf -> 10 peaking bands -> treble shelf -> limiter (catches peaks, no distortion)."""
    if not enabled:
        return ""
    gains = [float(g) for g in gains]
    if all(abs(g) < 0.05 for g in gains) and abs(bass) < 0.05 and abs(treble) < 0.05 and abs(preamp) < 0.05:
        return ""
    # some head-room for the biggest boost; the limiter handles whatever is left
    boost = max(0.0, max(gains), bass + max(0.0, max(gains[:3])) * 0.5, treble)
    pre = preamp - boost * 0.3
    parts = []
    if abs(pre) >= 0.05:
        parts.append(f"volume={pre:.1f}dB")
    if abs(bass) >= 0.05:
        parts.append(f"bass=g={bass:.1f}:f=105:width_type=q:w=0.7")
    parts += [f"equalizer=f={f}:width_type=o:width=1:g={g:.1f}" for f, g in zip(EQ_FREQS, gains) if abs(g) >= 0.05]
    if abs(treble) >= 0.05:
        parts.append(f"treble=g={treble:.1f}:f=5500:width_type=q:w=0.7")
    if boost > 0 or preamp > 0:
        parts.append("alimiter=limit=0.97:attack=4:release=60:level=0")
    return "@eq:lavfi=[" + ",".join(parts) + "]"


# ---------------------------------------------------------------- data helpers
def pick_thumb(thumbs, want=120):
    if isinstance(thumbs, dict):
        thumbs = thumbs.get("thumbnails") or []
    if not thumbs:
        return None
    for t in thumbs:
        if (t.get("width") or 0) >= want:
            return t.get("url")
    return thumbs[-1].get("url")


def track_from(item, thumb=None):
    if not item or not item.get("videoId"):
        return None
    artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if a.get("name"))
    return {
        "kind": "song",
        "id": item["videoId"],
        "title": item.get("title") or "Unknown",
        "artist": artists or item.get("author") or "",
        "dur": item.get("duration") or item.get("length") or "",
        "thumb": pick_thumb(item.get("thumbnails") or item.get("thumbnail")) or thumb,
    }


def item_from_search(r, flt):
    if flt in ("songs", "videos"):
        return track_from(r)
    if flt.endswith("playlists"):
        pid = r.get("browseId") or r.get("playlistId")
        if not pid:
            return None
        if pid.startswith("VL"):
            pid = pid[2:]
        author = r.get("author")
        if isinstance(author, list):
            author = ", ".join(a.get("name", "") for a in author if isinstance(a, dict))
        count = r.get("itemCount")
        return {"kind": "playlist", "id": pid, "title": r.get("title") or "Playlist",
                "artist": author or "", "dur": f"{count} songs" if count else "",
                "thumb": pick_thumb(r.get("thumbnails"), 200)}
    if flt == "albums":
        if not r.get("browseId"):
            return None
        artists = ", ".join(a.get("name", "") for a in (r.get("artists") or []) if a.get("name"))
        return {"kind": "album", "id": r["browseId"], "title": r.get("title") or "Album",
                "artist": artists, "dur": str(r.get("year") or r.get("type") or "Album"),
                "thumb": pick_thumb(r.get("thumbnails"), 200)}
    return None


def parse_link(text):
    """Returns (kind, id) for YouTube / YouTube Music links, else None."""
    text = (text or "").strip()
    if not text or " " in text:
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        u = urllib.parse.urlparse(text)
    except ValueError:
        return None
    host = u.netloc.lower().split(":")[0]
    q = urllib.parse.parse_qs(u.query)
    path = u.path
    if host.endswith("youtu.be"):
        vid = path.strip("/").split("/")[0]
        return ("song", vid) if vid else None
    if not host.endswith("youtube.com"):
        return None
    parts = path.split("/")
    if path.startswith("/browse/") and len(parts) > 2:
        bid = parts[2]
        if bid.startswith("MPREb"):
            return ("album", bid)
        if bid.startswith("VL"):
            return ("playlist", bid[2:])
        return None
    if path.startswith("/shorts/") and len(parts) > 2:
        return ("song", parts[2])
    lst = (q.get("list") or [None])[0]
    vid = (q.get("v") or [None])[0]
    if lst and (path.startswith("/playlist") or not lst.startswith("RD") or not vid):
        return ("playlist", lst)
    if vid:
        return ("song", vid)
    return None


def parse_login(raw):
    """Pull the cookie + x-goog-authuser out of whatever the user pasted:
    'Copy request headers' (Chrome/Edge/Firefox, any layout), 'Copy as cURL' (bash or cmd),
    'Copy as fetch', or just the cookie value. Returns (cookie, authuser) or raises ValueError."""
    txt = (raw or "").replace("\r", "").strip()
    if '^"' in txt:  # cURL (cmd) escapes quotes and specials with ^
        txt = re.sub(r"\^(.)", r"\1", txt)
    txt = re.sub(r"\\\n", " ", txt)  # cURL line continuations
    found = {}

    def put(name, val):
        name, val = name.strip().lower(), val.strip()
        if name in ("cookie", "x-goog-authuser") and val and name not in found:
            found[name] = val

    for m in re.finditer(r"(?:-H|--header)\s+(['\"])(.*?)\1", txt, re.S):       # cURL headers
        k, _, v = m.group(2).partition(":")
        put(k, v)
    for m in re.finditer(r"(?:-b|--cookie)\s+(['\"])(.*?)\1", txt, re.S):       # cURL -b
        put("cookie", m.group(2))
    for m in re.finditer(r'"(cookie|x-goog-authuser)"\s*:\s*"((?:[^"\\]|\\.)*)"', txt, re.I):  # fetch
        put(m.group(1), m.group(2).replace('\\"', '"'))
    lines = [ln.strip() for ln in txt.split("\n")]
    for i, ln in enumerate(lines):                                              # header lines
        low = ln.lower()
        for key in ("cookie", "x-goog-authuser"):
            if low.startswith(key + ":"):
                val = ln[len(key) + 1:].strip()
                if not val and i + 1 < len(lines):  # Chrome "name:" / "value" on separate lines
                    val = lines[i + 1]
                put(key, val)
            elif low == key and i + 1 < len(lines):
                put(key, lines[i + 1])
    if "cookie" not in found and "SAPISID=" in txt and "\n" not in txt:        # just the cookie
        put("cookie", txt.removeprefix("Cookie:").removeprefix("cookie:"))
    cookie = found.get("cookie", "")
    if not cookie:
        raise ValueError("No cookie found in what you pasted. Right-click a 'player?prettyPrint=false' (or next / "
                         "browse) line from music.youtube.com → Copy → Copy as cURL. Not 'videoplayback' lines.")
    if "__Secure-3PAPISID=" not in cookie:
        raise ValueError("That cookie isn't from a signed-in session. Make sure you're signed in on "
                         "music.youtube.com, then copy the request again.")
    # ytmusicapi reads the cookie with SimpleCookie, which rejects the WHOLE cookie if any one value is odd.
    # Keep only the pairs it accepts (YouTube's login cookies are always plain values).
    from http.cookies import SimpleCookie, CookieError
    keep = []
    for pair in (p.strip() for p in cookie.replace('"', "").split(";")):
        if "=" not in pair:
            continue
        try:
            c = SimpleCookie()
            c.load(pair)
            if c:
                keep.append(pair)
        except CookieError:
            pass
    cookie = "; ".join(keep)
    if "__Secure-3PAPISID=" not in cookie:
        raise ValueError("Couldn't read the login cookie. Try copying the request again.")
    authuser = found.get("x-goog-authuser", "0")
    if not authuser.isdigit():
        authuser = "0"
    return cookie, authuser


def link_for(item):
    if item["kind"] == "song":
        return f"https://music.youtube.com/watch?v={item['id']}"
    if item["kind"] == "album":
        return f"https://music.youtube.com/browse/{item['id']}"
    return f"https://music.youtube.com/playlist?list={item['id']}"


# ---------------------------------------------------------------- list widget
class ItemList(ctk.CTkFrame):
    """A fast, styled track/playlist list (ttk.Treeview inside a rounded card)."""

    def __init__(self, master, app, on_activate, menu=None, on_delete=None, extra_heading=""):
        super().__init__(master, fg_color=CARD, corner_radius=14)
        self.app, self.on_activate, self.menu, self.on_delete = app, on_activate, menu, on_delete
        self.items = []
        t = self.tree = ttk.Treeview(self, columns=("n", "title", "artist", "extra"), show="headings",
                                     selectmode="browse", style="YT.Treeview")
        for col, txt, w, stretch, anchor in (("n", "#", 46, False, "center"), ("title", "TITLE", 330, True, "w"),
                                             ("artist", "ARTIST", 220, True, "w"),
                                             ("extra", extra_heading, 96, False, "e")):
            t.heading(col, text=txt, anchor=anchor)
            t.column(col, width=w, minwidth=40, stretch=stretch, anchor=anchor)
        t.tag_configure("cur", foreground=ACCENT)
        t.tag_configure("msg", foreground=DIM)
        sb = ctk.CTkScrollbar(self, command=t.yview, fg_color="transparent", button_color=CARD2,
                              button_hover_color=HOVER, width=12)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        sb.pack(side="right", fill="y", padx=4, pady=10)
        t.bind("<Double-1>", self._activate)
        t.bind("<Return>", self._activate)
        t.bind("<Delete>", self._delete)
        for seq in (("<Button-2>", "<Button-3>") if IS_MAC else ("<Button-3>",)):
            t.bind(seq, self._popup)

    def set(self, items, cur=-1):
        self.items = list(items)
        t = self.tree
        t.delete(*t.get_children())
        for i, it in enumerate(self.items):
            t.insert("", "end", iid=str(i), tags=("cur",) if i == cur else (),
                     values=("▶" if i == cur else i + 1, it.get("title", ""), it.get("artist", ""), it.get("dur", "")))
        if 0 <= cur < len(self.items):
            t.see(str(cur))

    def message(self, text):
        self.items = []
        self.tree.delete(*self.tree.get_children())
        self.tree.insert("", "end", values=("", text, "", ""), tags=("msg",))

    def selected(self):
        s = self.tree.selection()
        if not s or not s[0].isdigit():
            return None
        i = int(s[0])
        return i if i < len(self.items) else None

    def _activate(self, e=None):
        i = self.selected()
        if i is not None:
            self.on_activate(i, self.items[i])
        return "break"

    def _delete(self, e=None):
        i = self.selected()
        if i is not None and self.on_delete:
            self.on_delete(i)

    def _popup(self, e):
        row = self.tree.identify_row(e.y)
        if not row or not row.isdigit() or not self.menu:
            return
        self.tree.selection_set(row)
        i = int(row)
        m = tk.Menu(self, tearoff=0, bg=CARD2, fg=FG, activebackground=ACCENT, activeforeground="white",
                    bd=0, relief="flat", font=(FONT, 10))
        for label, fn in self.menu(i, self.items[i]):
            if label == "-":
                m.add_separator()
            else:
                m.add_command(label="  " + label + "  ", command=fn)
        m.tk_popup(e.x_root, e.y_root)


# ---------------------------------------------------------------- the app
class App:
    def __init__(self, root, settings):
        self.root = root
        self.s = settings
        self.ui = queue.Queue()
        self._yt = None
        self._yt_lock = threading.Lock()
        self.queue, self.index = [], -1
        self.pos = self.dur = 0
        self.seek_hold = 0.0
        self._seek_job = self._save_job = self._eq_job = None
        self.radio_loading = False
        self.pending_next = False
        self.mini = False
        self.muted = False
        self.page = None
        self.prev_page = "search"
        self.coll = None
        self._search_token = None
        self._img_cache = {}
        self.tray = None
        self.ic = {}
        self.engine = None

        self._setup_window()
        self._build()
        self._keys()
        try:
            self.engine = Engine(MPV(), self.ui)
        except RuntimeError as e:
            log(f"mpv start failed: {e}")
            from tkinter import messagebox
            messagebox.showerror(APP, f"{e}\n\nLog file: {LOG_FILE}")
            root.destroy()
            raise SystemExit(1)
        self.engine.start()
        self.resolver = Resolver()
        self._load_token = None
        self._shuffle_next = None
        self.engine.send("volume", self.s["volume"])
        self.apply_eq()
        self._start_tray()
        self.show("search")
        self.root.after(100, self._pump)

    # ------------------------------------------------ settings / ytmusic
    def save_settings(self, now=False):
        if self._save_job:
            self.root.after_cancel(self._save_job)
            self._save_job = None
        if not now:
            self._save_job = self.root.after(800, lambda: self.save_settings(True))
            return
        try:
            if not self.mini and self.root.state() == "normal":
                self.s["geometry"] = self.root.geometry()
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=1)
            os.replace(tmp, SETTINGS_FILE)
        except Exception:
            log("save settings failed\n" + traceback.format_exc())

    def yt(self):
        with self._yt_lock:
            if self._yt is None:
                if os.path.exists(AUTH_FILE):
                    try:
                        self._yt = YTMusic(AUTH_FILE)
                    except Exception:
                        log("auth load failed\n" + traceback.format_exc())
                        self._yt = YTMusic()
                else:
                    self._yt = YTMusic()
            return self._yt

    @property
    def authed(self):
        return os.path.exists(AUTH_FILE)

    def task(self, work, done=None, fail=None):
        def run():
            try:
                r = work()
            except Exception as e:
                log("task failed\n" + traceback.format_exc())
                msg = str(e).splitlines()[0][:160] if str(e) else e.__class__.__name__
                self.ui.put(("call", lambda: (fail or self.toast)(msg)))
                return
            if done:
                self.ui.put(("call", lambda: done(r)))
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------ window & styles
    def _setup_window(self):
        r = self.root
        r.title(APP)
        r.configure(fg_color=BG)
        r.geometry(self.s.get("geometry") or "1080x680")
        r.minsize(820, 520)
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            if IS_WIN:
                ico = os.path.join(DATA_DIR, "app.ico")
                if not os.path.exists(ico):
                    app_icon(256).save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
                r.iconbitmap(ico)
            else:
                self._icon_photo = ImageTk.PhotoImage(app_icon(64))
                r.iconphoto(True, self._icon_photo)
        except Exception:
            log("icon failed\n" + traceback.format_exc())

        self.scale = max(1.0, r.winfo_fpixels("1i") / 96.0)
        st = ttk.Style(r)
        st.theme_use("clam")
        st.layout("YT.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("YT.Treeview", background=CARD, fieldbackground=CARD, foreground=FG, borderwidth=0,
                     rowheight=int(34 * self.scale), font=(FONT, 10), relief="flat")
        st.map("YT.Treeview", background=[("selected", HOVER)], foreground=[("selected", FG)])
        st.configure("YT.Treeview.Heading", background=CARD, foreground=FAINT, borderwidth=0, relief="flat",
                     font=(FONT, 8, "bold"), padding=(4, 6))
        st.map("YT.Treeview.Heading", background=[("active", CARD)], foreground=[("active", DIM)])

        self.f_title = ctk.CTkFont(family=FONT, size=26, weight="bold")
        self.f_h2 = ctk.CTkFont(family=FONT, size=15, weight="bold")
        self.f_body = ctk.CTkFont(family=FONT, size=13)
        self.f_small = ctk.CTkFont(family=FONT, size=11)
        self.f_bold = ctk.CTkFont(family=FONT, size=13, weight="bold")

    def icon(self, name, color=DIM, size=20):
        key = (name, color, size)
        if key not in self.ic:
            im = draw_icon(name, color, size)
            self.ic[key] = ctk.CTkImage(light_image=im, dark_image=im, size=(size, size))
        return self.ic[key]

    def icon_btn(self, master, name, cmd, size=20, color=DIM, box=36):
        return ctk.CTkButton(master, text="", image=self.icon(name, color, size), width=box, height=box,
                             corner_radius=box // 2, fg_color="transparent", hover_color=HOVER, command=cmd)

    def pill(self, master, text, cmd, primary=False, icon=None):
        return ctk.CTkButton(master, text=text, command=cmd, height=36, corner_radius=18, font=self.f_bold,
                             width=0, image=self.icon(icon, "white" if primary else FG, 16) if icon else None,
                             fg_color=ACCENT if primary else CARD2, hover_color=ACCENT_H if primary else HOVER,
                             text_color="white" if primary else FG)

    def heading(self, master, text, sub=None):
        f = ctk.CTkFrame(master, fg_color="transparent")
        ctk.CTkLabel(f, text=text, font=self.f_title, text_color=FG, anchor="w").pack(anchor="w")
        if sub:
            ctk.CTkLabel(f, text=sub, font=self.f_body, text_color=DIM, anchor="w", justify="left").pack(anchor="w")
        return f

    def segmented(self, master, values, command):
        return ctk.CTkSegmentedButton(
            master, values=values, command=command, height=34, corner_radius=17, font=self.f_bold,
            fg_color=CARD, unselected_color=CARD, unselected_hover_color=HOVER, selected_color=ACCENT,
            selected_hover_color=ACCENT_H, text_color=FG)

    # ------------------------------------------------ layout
    def _build(self):
        r = self.root
        r.grid_columnconfigure(1, weight=1)
        r.grid_rowconfigure(0, weight=1)

        # sidebar
        sb = self.sidebar = ctk.CTkFrame(r, fg_color=SIDEBAR, corner_radius=0, width=210)
        sb.grid(row=0, column=0, sticky="nsw")
        sb.pack_propagate(False)
        logo = ctk.CTkFrame(sb, fg_color="transparent")
        logo.pack(fill="x", padx=18, pady=(20, 22))
        li = app_icon(64)
        ctk.CTkLabel(logo, text="", image=ctk.CTkImage(li, li, size=(30, 30))).pack(side="left")
        ctk.CTkLabel(logo, text="  YTM Lite", font=ctk.CTkFont(family=FONT, size=18, weight="bold"),
                     text_color=FG).pack(side="left")
        self.nav = {}
        for key, label, ic in (("search", "Search", "search"), ("library", "Library", "library"),
                               ("queue", "Queue", "queue"), ("eq", "Equalizer", "eq"),
                               ("account", "Account", "account")):
            b = ctk.CTkButton(sb, text="  " + label, anchor="w", height=40, corner_radius=10, font=self.f_bold,
                              fg_color="transparent", hover_color=HOVER, text_color=DIM,
                              image=self.icon(ic, DIM, 20), command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=10, pady=2)
            self.nav[key] = (b, ic)
        self.acct_badge = ctk.CTkLabel(sb, text="", font=self.f_small, text_color=FAINT, anchor="w")
        self.acct_badge.pack(side="bottom", fill="x", padx=20, pady=16)

        # main area
        self.main = ctk.CTkFrame(r, fg_color=BG, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.pages = {}
        for name, builder in (("search", self._page_search), ("library", self._page_library),
                              ("queue", self._page_queue), ("eq", self._page_eq),
                              ("account", self._page_account), ("collection", self._page_collection)):
            f = ctk.CTkFrame(self.main, fg_color="transparent")
            builder(f)
            self.pages[name] = f

        self.toast_lbl = ctk.CTkLabel(self.main, text="", fg_color=CARD2, corner_radius=12, text_color=FG,
                                      font=self.f_body, height=36)
        self._toast_job = None

        self._build_player()
        self.refresh_account_badge()

    def show(self, name):
        if self.mini:
            self.toggle_mini()
        if self.page and self.page != "collection":
            self.prev_page = self.page
        for p in self.pages.values():
            p.pack_forget()
        self.pages[name].pack(fill="both", expand=True, padx=28, pady=(24, 12))
        self.page = name
        for key, (b, ic) in self.nav.items():
            on = key == name
            b.configure(fg_color=CARD2 if on else "transparent", text_color=FG if on else DIM,
                        image=self.icon(ic, ACCENT if on else DIM, 20))
        if name == "queue":
            self.refresh_queue()
        elif name == "library":
            self.refresh_library()
        elif name == "account":
            self.refresh_account()

    def toast(self, text, ms=3200):
        self.toast_lbl.configure(text="   " + text + "   ")
        self.toast_lbl.place(relx=0.5, rely=1.0, anchor="s", y=-14)
        self.toast_lbl.lift()
        if self._toast_job:
            self.root.after_cancel(self._toast_job)
        self._toast_job = self.root.after(ms, self.toast_lbl.place_forget)

    # ------------------------------------------------ pages
    def _page_search(self, f):
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.search_entry = ctk.CTkEntry(top, placeholder_text="Search songs, artists, playlists…  or paste a link",
                                         height=44, corner_radius=22, border_width=0, fg_color=CARD2,
                                         text_color=FG, placeholder_text_color=FAINT, font=self.f_body)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<Return>", lambda e: self.do_search())
        self.pill(top, "Search", self.do_search, primary=True, icon="search").pack(side="left", padx=(10, 0))
        self.search_kind = self.segmented(f, ["Songs", "Videos", "Playlists", "Albums"], lambda v: self.do_search())
        self.search_kind.set("Songs")
        self.search_kind.pack(anchor="w", pady=(14, 12))
        self.search_list = ItemList(f, self, self._activate_item, menu=self._item_menu, extra_heading="TIME")
        self.search_list.pack(fill="both", expand=True)
        self.search_list.message("Search for something to get started.  Tip: Ctrl+F jumps here.")

    def _page_collection(self, f):
        head = ctk.CTkFrame(f, fg_color="transparent")
        head.pack(fill="x", pady=(0, 14))
        self.icon_btn(head, "back", lambda: self.show(self.prev_page), size=18).pack(side="left", anchor="n")
        self.coll_cover = ctk.CTkLabel(head, text="", width=150, height=150)
        self.coll_cover.pack(side="left", padx=(6, 20))
        info = ctk.CTkFrame(head, fg_color="transparent")
        info.pack(side="left", fill="both", expand=True)
        self.coll_kind = ctk.CTkLabel(info, text="PLAYLIST", font=self.f_small, text_color=ACCENT, anchor="w")
        self.coll_kind.pack(anchor="w", pady=(14, 0))
        self.coll_title = ctk.CTkLabel(info, text="", font=self.f_title, text_color=FG, anchor="w", justify="left")
        self.coll_title.pack(anchor="w")
        self.coll_sub = ctk.CTkLabel(info, text="", font=self.f_body, text_color=DIM, anchor="w")
        self.coll_sub.pack(anchor="w")
        btns = ctk.CTkFrame(info, fg_color="transparent")
        btns.pack(anchor="w", pady=(12, 0))
        self.pill(btns, "Play", lambda: self.play_collection(), primary=True, icon="play").pack(side="left")
        self.pill(btns, "Shuffle", lambda: self.play_collection(shuffle=True), icon="shuffle").pack(side="left", padx=8)
        self.coll_save = self.pill(btns, "Save", self.toggle_save_collection, icon="heart")
        self.coll_save.pack(side="left")
        self.pill(btns, "Copy link", lambda: self.coll and self.copy_link(self.coll["item"]),
                  icon="link").pack(side="left", padx=8)
        self.coll_list = ItemList(f, self, lambda i, it: self.play_collection(start=i), menu=self._item_menu,
                                  extra_heading="TIME")
        self.coll_list.pack(fill="both", expand=True)

    def _page_library(self, f):
        self.heading(f, "Library", "Your saved songs, playlists and albums.").pack(fill="x")
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", pady=(14, 0))
        self.link_entry = ctk.CTkEntry(row, placeholder_text="Paste a YouTube / YouTube Music link (song, playlist or album) to save it",
                                       height=42, corner_radius=21, border_width=0, fg_color=CARD2,
                                       text_color=FG, placeholder_text_color=FAINT, font=self.f_body)
        self.link_entry.pack(side="left", fill="x", expand=True)
        self.link_entry.bind("<Return>", lambda e: self.add_link())
        self.pill(row, "Save link", self.add_link, primary=True, icon="link").pack(side="left", padx=(10, 0))
        self.lib_tab = self.segmented(f, ["Saved", "From your account"], lambda v: self.refresh_library())
        self.lib_tab.set("Saved")
        self.lib_tab.pack(anchor="w", pady=(14, 12))
        self.lib_list = ItemList(f, self, self._activate_item, menu=self._item_menu, on_delete=self._lib_delete)
        self.lib_list.pack(fill="both", expand=True)

    def _page_queue(self, f):
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.heading(top, "Queue", "Double-click to jump, Delete to remove.").pack(side="left")
        self.pill(top, "Clear", self.clear_queue).pack(side="right", anchor="s")
        self.q_list = ItemList(f, self, lambda i, it: self.play_index(i), extra_heading="TIME",
                               menu=lambda i, it: [("Play", lambda: self.play_index(i)),
                                                   ("Remove from queue", lambda: self._queue_remove(i)),
                                                   ("-", None),
                                                   ("Save to library", lambda: self.save_item(it)),
                                                   ("Copy link", lambda: self.copy_link(it))],
                               on_delete=self._queue_remove)
        self.q_list.pack(fill="both", expand=True, pady=(14, 0))

    def _page_eq(self, f):
        self.heading(f, "Equalizer", "Shape the sound. Changes apply instantly.").pack(fill="x")
        card = ctk.CTkFrame(f, fg_color=CARD, corner_radius=16)
        card.pack(fill="x", pady=(18, 0))
        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.pack(fill="x", padx=22, pady=(18, 6))
        self.eq_switch = ctk.CTkSwitch(bar, text="Enabled", font=self.f_bold, text_color=FG, progress_color=ACCENT,
                                       command=self._eq_toggle)
        if self.s["eq_enabled"]:
            self.eq_switch.select()
        self.eq_switch.pack(side="left")
        ctk.CTkLabel(bar, text="Preset", font=self.f_body, text_color=DIM).pack(side="left", padx=(28, 8))
        self.eq_preset = ctk.CTkOptionMenu(bar, values=list(EQ_PRESETS) + ["Custom"], command=self.apply_preset,
                                           fg_color=CARD2, button_color=CARD2, button_hover_color=HOVER,
                                           dropdown_fg_color=CARD2, dropdown_hover_color=HOVER,
                                           text_color=FG, dropdown_text_color=FG, font=self.f_body,
                                           dropdown_font=self.f_body, corner_radius=10, width=160)
        self.eq_preset.pack(side="left")
        self.pill(bar, "Reset", lambda: self.apply_preset("Flat")).pack(side="right")

        bands = ctk.CTkFrame(card, fg_color="transparent")
        bands.pack(fill="x", padx=16, pady=(6, 18))
        self.eq_sliders, self.eq_vals = [], []
        for i, lab in enumerate(EQ_LABELS):
            bands.grid_columnconfigure(i, weight=1)
            v = ctk.CTkLabel(bands, text="", font=self.f_small, text_color=DIM)
            v.grid(row=0, column=i, pady=(0, 4))
            s = ctk.CTkSlider(bands, from_=-EQ_RANGE, to=EQ_RANGE, number_of_steps=EQ_RANGE * 4,
                              orientation="vertical", height=200,
                              width=18, progress_color=ACCENT, button_color=FG, button_hover_color="white",
                              fg_color=CARD2, command=lambda val, i=i: self._eq_slider(i, val))
            s.grid(row=1, column=i)
            ctk.CTkLabel(bands, text=lab, font=self.f_small, text_color=FAINT).grid(row=2, column=i, pady=(6, 0))
            self.eq_sliders.append(s)
            self.eq_vals.append(v)
        knobs = ctk.CTkFrame(f, fg_color=CARD, corner_radius=16)
        knobs.pack(fill="x", pady=(14, 0))
        self.eq_knobs = {}
        for col, (key, label, lo, hi, hint) in enumerate((
                ("eq_bass", "Bass boost", 0, 15, "deep low-shelf"),
                ("eq_treble", "Treble", -12, 12, "air & clarity"),
                ("eq_preamp", "Preamp", -12, 12, "overall level"))):
            knobs.grid_columnconfigure(col, weight=1, uniform="k")
            box = ctk.CTkFrame(knobs, fg_color="transparent")
            box.grid(row=0, column=col, sticky="ew", padx=20, pady=14)
            top = ctk.CTkFrame(box, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=label, font=self.f_bold, text_color=FG).pack(side="left")
            ctk.CTkLabel(top, text="  " + hint, font=self.f_small, text_color=FAINT).pack(side="left")
            val = ctk.CTkLabel(top, text="", font=self.f_bold, text_color=ACCENT)
            val.pack(side="right")
            sl = ctk.CTkSlider(box, from_=lo, to=hi, number_of_steps=(hi - lo) * 2, height=16, progress_color=ACCENT,
                               button_color=FG, button_hover_color="white", fg_color=CARD2,
                               command=lambda v, k=key: self._eq_knob(k, v))
            sl.pack(fill="x", pady=(6, 0))
            self.eq_knobs[key] = (sl, val)
        ctk.CTkLabel(f, text="Bands in Hz, values in dB. A built-in limiter stops loud boosts from distorting.",
                     font=self.f_small, text_color=FAINT).pack(anchor="w", pady=(10, 0))
        self._eq_sync_ui()

    def _page_account(self, outer):
        f = ctk.CTkScrollableFrame(outer, fg_color="transparent", scrollbar_button_color=CARD2,
                                   scrollbar_button_hover_color=HOVER)
        f.pack(fill="both", expand=True)
        self.heading(f, "Account").pack(fill="x")
        self.acct_card = ctk.CTkFrame(f, fg_color=CARD, corner_radius=16)
        self.acct_card.pack(fill="x", pady=(16, 0))
        self.acct_status = ctk.CTkLabel(self.acct_card, text="", font=self.f_h2, text_color=FG, anchor="w")
        self.acct_status.pack(fill="x", padx=22, pady=(18, 4))
        self.acct_connected = ctk.CTkFrame(self.acct_card, fg_color="transparent")
        ctk.CTkLabel(self.acct_connected, text="Your playlists and Liked songs are in Library → From your account.",
                     font=self.f_body, text_color=DIM, anchor="w").pack(anchor="w")
        b = ctk.CTkFrame(self.acct_connected, fg_color="transparent")
        b.pack(anchor="w", pady=(12, 0))
        self.pill(b, "Open my library", self._open_account_library, primary=True, icon="library").pack(side="left")
        self.pill(b, "Disconnect", self.disconnect_account).pack(side="left", padx=8)

        self.acct_form = ctk.CTkFrame(self.acct_card, fg_color="transparent")
        steps = ("See your own playlists and Liked songs. Takes about a minute:\n"
                 "  1.  Open  music.youtube.com  in your browser (Chrome, Edge, Firefox…) and sign in.\n"
                 "  2.  Press  F12  to open developer tools and click the  Network  tab.\n"
                 "  3.  Type  prettyPrint  in the Network filter box, then play any song or click Library / Explore.\n"
                 "  4.  Right-click a line that appears (player?…, next?…, browse?… all work) → Copy → Copy as cURL\n"
                 "        (bash or cmd, either works; Copy request headers works too).\n"
                 "  5.  Click in the box below, press Ctrl+V, then Connect.\n"
                 "Your login stays on this PC (in your user folder) and is only ever sent to YouTube.")
        ctk.CTkLabel(self.acct_form, text=steps, font=self.f_body, text_color=DIM, anchor="w",
                     justify="left").pack(anchor="w")
        self.acct_text = ctk.CTkTextbox(self.acct_form, height=90, fg_color=CARD2, text_color=FG, corner_radius=10,
                                        font=ctk.CTkFont(family="Consolas" if IS_WIN else "Courier", size=11),
                                        border_width=0)
        self.acct_text.pack(fill="x", pady=(12, 10))
        row = ctk.CTkFrame(self.acct_form, fg_color="transparent")
        row.pack(fill="x")
        self.acct_btn = self.pill(row, "Connect", self.connect_account, primary=True, icon="account")
        self.acct_btn.pack(side="left")
        self.acct_err = ctk.CTkLabel(row, text="", font=self.f_body, text_color=ACCENT_H, anchor="w",
                                     justify="left", wraplength=560)
        self.acct_err.pack(side="left", padx=14, fill="x", expand=True)

        card = ctk.CTkFrame(f, fg_color=CARD, corner_radius=16)
        card.pack(fill="x", pady=(16, 0))
        ctk.CTkLabel(card, text="App", font=self.f_h2, text_color=FG, anchor="w").pack(fill="x", padx=22, pady=(16, 8))
        self.sw_tray = ctk.CTkSwitch(card, text="Closing the window keeps it playing in the system tray",
                                     font=self.f_body, text_color=FG, progress_color=ACCENT,
                                     command=lambda: self._set("close_to_tray", bool(self.sw_tray.get())))
        self.sw_auto = ctk.CTkSwitch(card, text="Autoplay similar songs when the queue ends",
                                     font=self.f_body, text_color=FG, progress_color=ACCENT,
                                     command=lambda: self._set("autoplay", bool(self.sw_auto.get())))
        for sw, key in ((self.sw_tray, "close_to_tray"), (self.sw_auto, "autoplay")):
            if self.s[key]:
                sw.select()
            sw.pack(anchor="w", padx=22, pady=4)
        ctk.CTkLabel(card, text=f"Data folder: {DATA_DIR}", font=self.f_small, text_color=FAINT,
                     anchor="w").pack(fill="x", padx=22, pady=(6, 16))

    def _set(self, key, val):
        self.s[key] = val
        self.save_settings()

    # ------------------------------------------------ player bar
    def _build_player(self):
        p = self.player = ctk.CTkFrame(self.root, fg_color=SIDEBAR, corner_radius=0, height=92)
        p.grid(row=1, column=0, columnspan=2, sticky="ew")
        p.grid_propagate(False)
        p.grid_columnconfigure(0, weight=3, uniform="p")
        p.grid_columnconfigure(1, weight=4, uniform="p")
        p.grid_columnconfigure(2, weight=3, uniform="p")
        p.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(p, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=16)
        self._ph = placeholder_cover(112)
        self.cover = ctk.CTkLabel(left, text="", image=ctk.CTkImage(self._ph, self._ph, size=(56, 56)))
        self.cover.pack(side="left")
        tx = ctk.CTkFrame(left, fg_color="transparent")
        tx.pack(side="left", padx=12)
        self.now_title = ctk.CTkLabel(tx, text="Nothing playing", font=self.f_bold, text_color=FG, anchor="w", height=20)
        self.now_title.pack(anchor="w")
        self.now_artist = ctk.CTkLabel(tx, text="Pick a song to start", font=self.f_small, text_color=DIM,
                                       anchor="w", height=18)
        self.now_artist.pack(anchor="w")

        mid = ctk.CTkFrame(p, fg_color="transparent")
        mid.grid(row=0, column=1, sticky="ew")
        ctl = ctk.CTkFrame(mid, fg_color="transparent")
        ctl.pack()
        self.btn_shuffle = self.icon_btn(ctl, "shuffle", self.toggle_shuffle, size=18)
        self.btn_shuffle.pack(side="left", padx=4)
        self.icon_btn(ctl, "prev", self.prev, size=20, color=FG).pack(side="left", padx=4)
        self.play_imgs = {}
        for n in ("play", "pause"):
            for hov, bg in ((False, FG), (True, "#ffffff")):
                im = round_button(n, 44, bg=bg)
                self.play_imgs[(n, hov)] = ctk.CTkImage(im, im, size=(44, 44))
        self.btn_play = ctk.CTkLabel(ctl, text="", image=self.play_imgs[("play", False)], cursor="hand2")
        self.btn_play.bind("<Button-1>", lambda e: self.toggle())
        self.btn_play.bind("<Enter>", lambda e: self._play_hover(True))
        self.btn_play.bind("<Leave>", lambda e: self._play_hover(False))
        self._play_icon, self._play_hot = "play", False
        self.btn_play.pack(side="left", padx=8)
        self.icon_btn(ctl, "next", self.next, size=20, color=FG).pack(side="left", padx=4)
        self.btn_repeat = self.icon_btn(ctl, "repeat", self.cycle_repeat, size=18)
        self.btn_repeat.pack(side="left", padx=4)
        prog = ctk.CTkFrame(mid, fg_color="transparent")
        prog.pack(fill="x", pady=(4, 0))
        self.t_pos = ctk.CTkLabel(prog, text="0:00", font=self.f_small, text_color=DIM, width=44, anchor="e")
        self.t_pos.pack(side="left")
        self.seek = ctk.CTkSlider(prog, from_=0, to=1, height=14, progress_color=FG, fg_color=CARD2,
                                  button_color=FG, button_hover_color="white", command=self._seek_changed)
        self.seek.set(0)
        self.seek.pack(side="left", fill="x", expand=True, padx=8)
        self.t_dur = ctk.CTkLabel(prog, text="0:00", font=self.f_small, text_color=DIM, width=44, anchor="w")
        self.t_dur.pack(side="left")

        right = self.right = ctk.CTkFrame(p, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e", padx=16)
        self.icon_btn(right, "eq", lambda: self.show("eq"), size=18).pack(side="left")
        self.icon_btn(right, "queue", lambda: self.show("queue"), size=18).pack(side="left")
        self.btn_mute = self.icon_btn(right, "volume", self.toggle_mute, size=18)
        self.btn_mute.pack(side="left", padx=(6, 0))
        self.vol = ctk.CTkSlider(right, from_=0, to=100, width=110, height=14, progress_color=FG, fg_color=CARD2,
                                 button_color=FG, button_hover_color="white", command=self._vol_changed)
        self.vol.set(self.s["volume"])
        self.vol.pack(side="left", padx=(0, 6))
        self.icon_btn(right, "mini", self.toggle_mini, size=18).pack(side="left")
        self._sync_mode_buttons()

    # ------------------------------------------------ keys
    def _keys(self):
        r = self.root

        def typing(e):
            return isinstance(e.widget, (tk.Entry, tk.Text))

        def space(e):
            if typing(e):
                return None
            self.toggle()
            return "break"

        r.bind_all("<space>", space)
        r.bind_all("<Control-f>", lambda e: self._focus_search())
        r.bind_all("<Control-l>", lambda e: (self.show("library"), self.link_entry.focus_set()))
        r.bind_all("<Control-Right>", lambda e: None if typing(e) else self.next())
        r.bind_all("<Control-Left>", lambda e: None if typing(e) else self.prev())
        r.bind_all("<Control-Up>", lambda e: self._vol_step(5))
        r.bind_all("<Control-Down>", lambda e: self._vol_step(-5))
        r.bind_all("<Control-m>", lambda e: self.toggle_mini())

    def _focus_search(self):
        self.show("search")
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    # ------------------------------------------------ search / items
    def do_search(self):
        q = self.search_entry.get().strip()
        if not q:
            return
        link = parse_link(q)
        if link:
            self.open_link(*link)
            return
        flt = {"Songs": "songs", "Videos": "videos", "Playlists": "community_playlists",
               "Albums": "albums"}[self.search_kind.get()]
        self.search_list.tree.heading("extra", text="TIME" if flt in ("songs", "videos") else "")
        self.search_list.message("Searching…")
        token = self._search_token = object()

        def work():
            return [x for x in (item_from_search(r, flt) for r in self.yt().search(q, filter=flt, limit=40)) if x]

        def done(items):
            if self._search_token is not token:
                return
            if items:
                self.search_list.set(items)
            else:
                self.search_list.message("No results.")

        self.task(work, done, fail=lambda m: self.search_list.message(f"Search failed: {m}"))

    def _activate_item(self, i, item):
        if item["kind"] == "song":
            self.play_now(item)
        else:
            self.open_collection(item)

    def _item_menu(self, i, item):
        save = (("Remove from library", lambda: self.unsave_item(item)) if self.is_saved(item)
                else ("Save to library", lambda: self.save_item(item)))
        if item["kind"] == "song":
            return [("Play", lambda: self.play_now(item)), ("Play next", lambda: self.enqueue(item, nxt=True)),
                    ("Add to queue", lambda: self.enqueue(item)), ("-", None), save,
                    ("Copy link", lambda: self.copy_link(item))]
        return [("Open", lambda: self.open_collection(item)),
                ("Play", lambda: self.play_item_collection(item)),
                ("Shuffle play", lambda: self.play_item_collection(item, shuffle=True)), ("-", None), save,
                ("Copy link", lambda: self.copy_link(item))]

    def copy_link(self, item):
        if not item:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(link_for(item))
        self.toast("Link copied")

    # ------------------------------------------------ collections (playlists / albums)
    def fetch_collection(self, kind, cid):
        yt = self.yt()
        if kind == "album":
            a = yt.get_album(cid)
            thumb = pick_thumb(a.get("thumbnails"), 300)
            tracks = [t for t in (track_from(x, thumb) for x in a.get("tracks", [])) if t]
            artists = ", ".join(x.get("name", "") for x in (a.get("artists") or []))
            sub = " · ".join(x for x in (artists, str(a.get("year") or ""), f"{len(tracks)} songs") if x)
            return {"kind": "album", "id": cid, "title": a.get("title") or "Album", "artist": artists,
                    "dur": str(a.get("year") or "Album"), "thumb": thumb, "sub": sub, "tracks": tracks}
        if cid.startswith("RD"):  # auto-generated mixes are not real playlists
            wp = yt.get_watch_playlist(playlistId=cid, limit=100)
            tracks = [t for t in (track_from(x) for x in wp.get("tracks", [])) if t]
            thumb = tracks[0]["thumb"] if tracks else None
            return {"kind": "playlist", "id": cid, "title": "Mix", "artist": "YouTube Music",
                    "dur": f"{len(tracks)} songs", "thumb": thumb, "sub": f"Mix · {len(tracks)} songs",
                    "tracks": tracks}
        p = yt.get_playlist(cid, limit=1000)
        thumb = pick_thumb(p.get("thumbnails"), 300)
        tracks = [t for t in (track_from(x, thumb) for x in p.get("tracks", [])) if t]
        author = p.get("author")
        author = author.get("name") if isinstance(author, dict) else (author or "")
        title = "Liked songs" if cid == "LM" else (p.get("title") or "Playlist")
        sub = " · ".join(x for x in (author, f"{p.get('trackCount') or len(tracks)} songs",
                                     p.get("duration") or "") if x)
        return {"kind": "playlist", "id": cid, "title": title, "artist": author,
                "dur": f"{len(tracks)} songs", "thumb": thumb, "sub": sub, "tracks": tracks}

    def open_collection(self, item):
        self.coll = {"item": dict(item), "tracks": []}
        self.coll_kind.configure(text=item["kind"].upper())
        self.coll_title.configure(text=short(item.get("title"), 48))
        self.coll_sub.configure(text=item.get("artist") or "")
        self._set_cover(self.coll_cover, item.get("thumb"), 150)
        self._sync_save_btn()
        self.coll_list.message("Loading…")
        self.show("collection")
        target = self.coll

        def done(data):
            if self.coll is not target:
                return
            target["tracks"] = data["tracks"]
            target["item"].update({k: data[k] for k in ("title", "artist", "dur", "thumb") if data.get(k)})
            self.coll_title.configure(text=short(data["title"], 48))
            self.coll_sub.configure(text=data.get("sub", ""))
            if data.get("thumb") and data["thumb"] != item.get("thumb"):
                self._set_cover(self.coll_cover, data["thumb"], 150)
            self.update_saved(target["item"])
            if data["tracks"]:
                self.coll_list.set(data["tracks"])
            else:
                self.coll_list.message("This is empty or unavailable.")

        self.task(lambda: self.fetch_collection(item["kind"], item["id"]), done,
                  fail=lambda m: self.coll_list.message(f"Couldn't load: {m}"))

    def play_collection(self, start=0, shuffle=False):
        if not self.coll or not self.coll["tracks"]:
            return
        tracks = [dict(t) for t in self.coll["tracks"]]
        if shuffle:
            random.shuffle(tracks)
            start = 0
        self.queue = tracks
        self.play_index(start)

    def play_item_collection(self, item, shuffle=False):
        self.toast("Loading " + short(item.get("title"), 40) + "…")

        def done(data):
            tracks = data["tracks"]
            if not tracks:
                self.toast("Nothing playable in there")
                return
            if shuffle:
                random.shuffle(tracks)
            self.queue = tracks
            self.play_index(0)

        self.task(lambda: self.fetch_collection(item["kind"], item["id"]), done)

    # ------------------------------------------------ library
    def is_saved(self, item):
        return any(x["kind"] == item["kind"] and x["id"] == item["id"] for x in self.s["saved"])

    def save_item(self, item):
        if self.is_saved(item):
            self.toast("Already in your library")
            return
        self.s["saved"].insert(0, {k: item.get(k) for k in ("kind", "id", "title", "artist", "dur", "thumb")})
        self.save_settings()
        self.toast(f"Saved “{short(item.get('title'), 40)}” to Library")
        self._sync_save_btn()
        if self.page == "library":
            self.refresh_library()

    def update_saved(self, item):
        for x in self.s["saved"]:
            if x["kind"] == item["kind"] and x["id"] == item["id"]:
                for k in ("title", "artist", "dur", "thumb"):
                    if item.get(k):
                        x[k] = item[k]
                self.save_settings()

    def unsave_item(self, item):
        self.s["saved"] = [x for x in self.s["saved"] if not (x["kind"] == item["kind"] and x["id"] == item["id"])]
        self.save_settings()
        self.toast("Removed from library")
        self._sync_save_btn()
        if self.page == "library":
            self.refresh_library()

    def _lib_delete(self, i):
        if self.lib_tab.get() == "Saved" and i < len(self.lib_list.items):
            self.unsave_item(self.lib_list.items[i])

    def toggle_save_collection(self):
        if not self.coll:
            return
        it = self.coll["item"]
        if self.is_saved(it):
            self.unsave_item(it)
        else:
            self.save_item(it)

    def _sync_save_btn(self):
        if not self.coll:
            return
        saved = self.is_saved(self.coll["item"])
        self.coll_save.configure(text="Saved" if saved else "Save",
                                 image=self.icon("heart", ACCENT if saved else FG, 16))

    def refresh_library(self):
        lst = self.lib_list
        if self.lib_tab.get() == "Saved":
            if self.s["saved"]:
                lst.set([dict(x, dur=x.get("dur") or x["kind"].title()) for x in self.s["saved"]])
            else:
                lst.message("Nothing saved yet. Right-click anything → Save to library, or paste a link above.")
            return
        if not self.authed:
            lst.message("Connect your YouTube Music account on the Account page to see your playlists here.")
            return
        lst.message("Loading your playlists…")

        def author_of(p):
            a = p.get("author")
            if isinstance(a, list):
                return ", ".join(x.get("name", "") for x in a if isinstance(x, dict))
            return a or ""

        def work():
            items = [{"kind": "playlist", "id": "LM", "title": "Liked songs", "artist": "Auto playlist",
                      "dur": "Playlist", "thumb": None}]
            for p in self.yt().get_library_playlists(limit=200):
                pid = p.get("playlistId")
                if not pid or pid == "LM":
                    continue
                cnt = p.get("count")
                items.append({"kind": "playlist", "id": pid, "title": p.get("title") or "Playlist",
                              "artist": author_of(p), "dur": f"{cnt} songs" if cnt else "Playlist",
                              "thumb": pick_thumb(p.get("thumbnails"), 200)})
            return items

        def done(items):
            if self.lib_tab.get() != "Saved":
                lst.set(items)

        self.task(work, done, fail=lambda m: lst.message(f"Couldn't load your library: {m}"))

    def add_link(self):
        link = parse_link(self.link_entry.get())
        if not link:
            self.toast("That doesn't look like a YouTube or YouTube Music link")
            return
        kind, lid = link
        self.toast("Adding…")

        def work():
            if kind == "song":
                return self.fetch_song(lid)
            data = self.fetch_collection(kind, lid)
            return {k: data[k] for k in ("kind", "id", "title", "artist", "dur", "thumb")}

        def done(item):
            self.link_entry.delete(0, "end")
            self.lib_tab.set("Saved")
            self.save_item(item)
            self.refresh_library()

        self.task(work, done, fail=lambda m: self.toast(f"Couldn't add that link: {m}"))

    def fetch_song(self, vid):
        d = self.yt().get_song(vid).get("videoDetails") or {}
        secs = int(d.get("lengthSeconds") or 0)
        return {"kind": "song", "id": vid, "title": d.get("title") or vid, "artist": d.get("author") or "",
                "dur": fmt_time(secs) if secs else "", "thumb": pick_thumb(d.get("thumbnail"), 120)}

    def open_link(self, kind, lid):
        if kind == "song":
            self.toast("Loading song…")
            self.task(lambda: self.fetch_song(lid), self.play_now)
        else:
            self.open_collection({"kind": kind, "id": lid, "title": "Loading…", "artist": "", "thumb": None})

    # ------------------------------------------------ account
    def refresh_account_badge(self):
        self.acct_badge.configure(text="●  Account connected" if self.authed else "○  Not signed in",
                                  text_color=DIM if self.authed else FAINT)

    def refresh_account(self):
        self.acct_connected.pack_forget()
        self.acct_form.pack_forget()
        if self.authed:
            self.acct_status.configure(text="✓  Connected to YouTube Music")
            self.acct_connected.pack(fill="x", padx=22, pady=(0, 18))
        else:
            self.acct_status.configure(text="Connect your YouTube Music account")
            self.acct_form.pack(fill="x", padx=22, pady=(0, 18))
        self.refresh_account_badge()

    def connect_account(self):
        raw = self.acct_text.get("1.0", "end")
        try:
            cookie, authuser = parse_login(raw)
        except ValueError as e:
            self.acct_err.configure(text=str(e))
            return
        self.acct_err.configure(text="", text_color=DIM)
        self.acct_btn.configure(state="disabled", text="Connecting…")
        tmp = AUTH_FILE + ".new"

        def work():
            # 'authorization' marks this as a browser login; ytmusicapi recomputes the real value per request
            ytmusicapi.setup(filepath=tmp, headers_raw=f"cookie: {cookie}\nx-goog-authuser: {authuser}\n"
                                                       f"authorization: SAPISIDHASH 0_0")
            try:
                YTMusic(tmp).get_library_playlists(limit=1)  # proves the login works
            except Exception as e:
                log("login check failed\n" + traceback.format_exc())
                raise RuntimeError("YouTube didn't accept that login. Make sure you're signed in on "
                                   "music.youtube.com, reload the page and copy a fresh 'player' or 'browse' request. "
                                   f"({str(e).splitlines()[0][:120] if str(e) else type(e).__name__})")
            os.replace(tmp, AUTH_FILE)
            return True

        def done(_):
            with self._yt_lock:
                self._yt = None
            self.acct_text.delete("1.0", "end")
            self.acct_btn.configure(state="normal", text="Connect")
            self.refresh_account()
            self.toast("Connected! Your playlists are in Library → From your account.", 4500)

        def fail(m):
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.acct_btn.configure(state="normal", text="Connect")
            self.acct_err.configure(text=m, text_color=ACCENT_H)

        self.task(work, done, fail)

    def disconnect_account(self):
        try:
            os.remove(AUTH_FILE)
        except OSError:
            pass
        with self._yt_lock:
            self._yt = None
        self.refresh_account()
        self.toast("Disconnected")

    def _open_account_library(self):
        self.lib_tab.set("From your account")
        self.show("library")

    # ------------------------------------------------ equalizer
    def _eq_sync_ui(self):
        for s, v, g in zip(self.eq_sliders, self.eq_vals, self.s["eq_gains"]):
            s.set(g)
            v.configure(text=f"{g:+.1f}" if abs(g) >= 0.05 else "0")
        for key, (sl, val) in self.eq_knobs.items():
            sl.set(self.s[key])
            val.configure(text=f"{self.s[key]:+.1f} dB" if abs(self.s[key]) >= 0.05 else "0 dB")
        self.eq_preset.set(self.s.get("eq_preset", "Flat"))

    def _eq_changed(self, custom=True):
        if custom:
            self.s["eq_preset"] = "Custom"
            self.eq_preset.set("Custom")
        if not self.s["eq_enabled"]:
            self.s["eq_enabled"] = True
            self.eq_switch.select()
        if self._eq_job:
            self.root.after_cancel(self._eq_job)
        self._eq_job = self.root.after(150, self.apply_eq)

    def _eq_slider(self, i, val):
        g = self.s["eq_gains"][i] = round(float(val), 1)
        self.eq_vals[i].configure(text=f"{g:+.1f}" if abs(g) >= 0.05 else "0")
        self._eq_changed()

    def _eq_knob(self, key, val):
        v = self.s[key] = round(float(val), 1)
        self.eq_knobs[key][1].configure(text=f"{v:+.1f} dB" if abs(v) >= 0.05 else "0 dB")
        self._eq_changed(custom=key != "eq_preamp")

    def _eq_toggle(self):
        self.s["eq_enabled"] = bool(self.eq_switch.get())
        self.apply_eq()

    def apply_preset(self, name):
        if name == "Custom":
            return
        bands, bass, treble = EQ_PRESETS[name]
        self.s["eq_gains"] = [float(x) for x in bands]
        self.s["eq_bass"], self.s["eq_treble"] = float(bass), float(treble)
        self.s["eq_preset"] = name
        if name != "Flat" and not self.s["eq_enabled"]:
            self.s["eq_enabled"] = True
            self.eq_switch.select()
        self._eq_sync_ui()
        self.apply_eq()

    def apply_eq(self):
        self._eq_job = None
        if self.engine:
            self.engine.send("af", eq_filter(self.s["eq_gains"], self.s["eq_enabled"], self.s["eq_bass"],
                                             self.s["eq_treble"], self.s["eq_preamp"]))
        self.save_settings()

    # ------------------------------------------------ queue & playback
    def refresh_queue(self):
        if self.queue:
            self.q_list.set(self.queue, self.index)
        else:
            self.q_list.message("The queue is empty.")

    def _queue_remove(self, i):
        if not (0 <= i < len(self.queue)) or i == self.index:
            return
        del self.queue[i]
        if i < self.index:
            self.index -= 1
        self.refresh_queue()

    def clear_queue(self):
        if 0 <= self.index < len(self.queue):
            self.queue = [self.queue[self.index]]
            self.index = 0
        else:
            self.queue, self.index = [], -1
        self.refresh_queue()

    def play_now(self, item):
        self.queue = [dict(item)]
        self.play_index(0)

    def enqueue(self, item, nxt=False):
        if nxt and self.index >= 0:
            self.queue.insert(self.index + 1, dict(item))
        else:
            self.queue.append(dict(item))
        self.toast("Playing next" if nxt else "Added to queue")
        self._prefetch()
        if self.index < 0:
            self.play_index(len(self.queue) - 1)
        elif self.page == "queue":
            self.refresh_queue()

    def play_index(self, i):
        if not (0 <= i < len(self.queue)):
            return
        self.index = i
        t = self.queue[i]
        self._start_track(t["id"])
        self.now_title.configure(text=short(t["title"], 38))
        self.now_artist.configure(text=short(t.get("artist") or " ", 44))
        self.root.title(f"{t['title']} · {APP}")
        if self.tray:
            try:
                self.tray.title = short(f"{t['title']} – {t.get('artist', '')}", 120)
            except Exception:
                pass
        self.pos, self.dur = 0, 0
        self.t_pos.configure(text="0:00")
        self.t_dur.configure(text=t.get("dur") or "0:00")
        self.seek.set(0)
        self._set_cover(self.cover, t.get("thumb"), 56)
        if self.page == "queue":
            self.refresh_queue()
        if self.s["autoplay"] and len(self.queue) - i <= 2:
            self._fetch_radio()
        self._prefetch()

    def _start_track(self, vid):
        """Start playback: instant if the stream was prefetched, otherwise let mpv look it up."""
        token = self._load_token = {"done": False}
        watch = f"https://music.youtube.com/watch?v={vid}"

        def load(res):
            if self._load_token is not token or token["done"]:
                return
            token["done"] = True
            if res:
                self.engine.send("load", res[0], res[1], True)
            else:
                self.engine.send("load", watch, None, False)

        hit = self.resolver.get(vid)
        if hit:
            load(hit)
        elif self.resolver.busy(vid):  # lookup already running: use it, but don't wait forever
            self.resolver.resolve(vid, lambda res: self.ui.put(("call", lambda: load(res))))
            self.root.after(5000, lambda: load(None))
        else:
            load(None)

    def _upcoming(self):
        if not self.queue:
            return []
        if self.s["shuffle"] and len(self.queue) > 1:
            if self._shuffle_next is None or self._shuffle_next == self.index or self._shuffle_next >= len(self.queue):
                self._shuffle_next = random.choice([j for j in range(len(self.queue)) if j != self.index])
            return [self._shuffle_next]
        return [j for j in (self.index + 1, self.index + 2) if 0 <= j < len(self.queue)]

    def _prefetch(self):
        for j in self._upcoming():
            self.resolver.resolve(self.queue[j]["id"])

    def _fetch_radio(self):
        if not (0 <= self.index < len(self.queue)):
            return
        vid = self.queue[self.index]["id"]
        if self.radio_loading == vid:
            return
        self.radio_loading = vid

        def work():
            wp = self.yt().get_watch_playlist(videoId=vid, radio=True, limit=25)
            return [t for t in (track_from(x) for x in wp.get("tracks", [])) if t]

        def done(tracks):
            if self.radio_loading == vid:
                self.radio_loading = False
            have = {t["id"] for t in self.queue}
            if vid not in have:
                return
            new = [t for t in tracks if t["id"] not in have]
            self.queue.extend(new)
            self._prefetch()
            if self.page == "queue":
                self.refresh_queue()
            if self.pending_next:
                self.pending_next = False
                if new:
                    self.play_index(self.index + 1)

        def fail(m):
            self.radio_loading = False
            log(f"radio failed: {m}")

        self.task(work, done, fail)

    def next(self, auto=False):
        if not self.queue:
            return
        rep = self.s["repeat"]
        if auto and rep == "one":
            self.play_index(self.index)
        elif self.s["shuffle"] and len(self.queue) > 1:
            nxt = self._upcoming()[0]
            self._shuffle_next = None
            self.play_index(nxt)
        elif self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif rep == "all":
            self.play_index(0)
        elif self.s["autoplay"]:
            self.pending_next = True
            self._fetch_radio()
        elif auto:
            self.engine.send("stop")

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

    def toggle_shuffle(self):
        self.s["shuffle"] = not self.s["shuffle"]
        self._shuffle_next = None
        self._sync_mode_buttons()
        self._prefetch()
        self.save_settings()
        self.toast("Shuffle on" if self.s["shuffle"] else "Shuffle off", 1500)

    def cycle_repeat(self):
        self.s["repeat"] = {"off": "all", "all": "one", "one": "off"}[self.s["repeat"]]
        self._sync_mode_buttons()
        self.save_settings()
        self.toast({"off": "Repeat off", "all": "Repeat queue", "one": "Repeat this song"}[self.s["repeat"]], 1500)

    def _sync_mode_buttons(self):
        self.btn_shuffle.configure(image=self.icon("shuffle", ACCENT if self.s["shuffle"] else DIM, 18))
        rep = self.s["repeat"]
        self.btn_repeat.configure(image=self.icon("repeat1" if rep == "one" else "repeat",
                                                  ACCENT if rep != "off" else DIM, 18))

    def _seek_changed(self, v):
        self.seek_hold = time.time() + 0.8
        self.t_pos.configure(text=fmt_time(v))
        if self._seek_job:
            self.root.after_cancel(self._seek_job)

        def go():
            self._seek_job = None
            if self.dur:
                self.engine.send("seek", float(v))
        self._seek_job = self.root.after(220, go)

    def _vol_changed(self, v):
        self.s["volume"] = int(v)
        self.engine.send("volume", int(v))
        if self.muted:
            self.toggle_mute()
        self.save_settings()

    def _vol_step(self, d):
        v = max(0, min(100, self.s["volume"] + d))
        self.vol.set(v)
        self._vol_changed(v)

    def toggle_mute(self):
        self.muted = not self.muted
        self.engine.send("mute", self.muted)
        self.btn_mute.configure(image=self.icon("mute" if self.muted else "volume", ACCENT if self.muted else DIM, 18))

    def _set_cover(self, label, url, size):
        label._want = url
        ph = self._ph if size <= 64 else placeholder_cover(size * 2)
        label.configure(image=ctk.CTkImage(ph, ph, size=(size, size)))
        if not url:
            return
        key = (url, size)
        if key in self._img_cache:
            im = self._img_cache[key]
            label.configure(image=ctk.CTkImage(im, im, size=(size, size)))
            return

        def work():
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            w, h = im.size
            s = min(w, h)
            im = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2))
            return rounded(im.resize((size * 2, size * 2), Image.LANCZOS), size // 5)

        def done(im):
            if len(self._img_cache) > 60:
                self._img_cache.pop(next(iter(self._img_cache)))
            self._img_cache[key] = im
            if getattr(label, "_want", None) == url:
                label.configure(image=ctk.CTkImage(im, im, size=(size, size)))

        self.task(work, done, fail=lambda m: None)

    # ------------------------------------------------ mini player / tray / window
    def toggle_mini(self):
        self.mini = not self.mini
        if self.mini:
            self._normal_geom = self.root.geometry()
            self.sidebar.grid_remove()
            self.main.grid_remove()
            self.right.grid_remove()
            self.player.grid_configure(row=0, rowspan=2)
            self.player.grid_columnconfigure(2, weight=0, uniform="")
            self.root.grid_rowconfigure(0, weight=0)
            self.root.minsize(560, 92)
            self.root.geometry("620x92")
            self.root.attributes("-topmost", True)
        else:
            self.player.grid_configure(row=1, rowspan=1)
            self.player.grid_columnconfigure(2, weight=3, uniform="p")
            self.root.grid_rowconfigure(0, weight=1)
            self.right.grid()
            self.sidebar.grid()
            self.main.grid()
            self.root.attributes("-topmost", False)
            self.root.minsize(820, 520)
            self.root.geometry(getattr(self, "_normal_geom", "1080x680"))

    def _start_tray(self):
        try:
            import pystray
        except Exception:
            log("tray unavailable\n" + traceback.format_exc())
            return
        post = self.ui.put
        menu = pystray.Menu(
            pystray.MenuItem("Show YTM Lite", lambda i, it: post(("show", None)), default=True),
            pystray.MenuItem("Play / Pause", lambda i, it: post(("call", self.toggle))),
            pystray.MenuItem("Next", lambda i, it: post(("call", self.next))),
            pystray.MenuItem("Previous", lambda i, it: post(("call", self.prev))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda i, it: post(("call", self.quit))))
        try:
            self.tray = pystray.Icon("ytmlite", app_icon(64), APP, menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception:
            log("tray failed\n" + traceback.format_exc())
            self.tray = None

    def show_window(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.attributes("-topmost", True)
        if not self.mini:
            self.root.after(150, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def on_close(self):
        if self.tray and self.s["close_to_tray"]:
            self.save_settings(True)
            self.root.withdraw()
            if not self.s.get("tray_notified"):
                self.s["tray_notified"] = True
                self.save_settings()
                try:
                    self.tray.notify("Still playing here. Click the icon to open it, right-click to quit.", APP)
                except Exception:
                    pass
        else:
            self.quit()

    def quit(self):
        if self.mini:
            self.toggle_mini()
        self.save_settings(True)
        try:
            self.engine.send("quit")
            self.engine.join(timeout=3)
        except Exception:
            pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()

    # ------------------------------------------------ events from worker threads
    def _pump(self):
        try:
            for _ in range(200):
                kind, data = self.ui.get_nowait()
                if kind == "status":
                    self._status(data)
                elif kind == "call":
                    data()
                elif kind == "ended" and data == "failed-direct":
                    if 0 <= self.index < len(self.queue):  # prefetched link went stale: normal lookup
                        vid = self.queue[self.index]["id"]
                        log(f"prefetched stream failed for {vid}, falling back")
                        self.resolver.drop(vid)
                        self.engine.send("load", f"https://music.youtube.com/watch?v={vid}", None, False)
                elif kind == "ended":
                    if data == "failed":
                        self.toast("Couldn't play that one, skipping")
                    self.next(auto=True)
                elif kind == "show":
                    self.show_window()
                elif kind == "fatal":
                    from tkinter import messagebox
                    messagebox.showerror(APP, data)
                    self.quit()
                    return
        except queue.Empty:
            pass
        except Exception:
            log("UI error\n" + traceback.format_exc())
        try:
            self.root.after(100, self._pump)
        except tk.TclError:
            pass

    def _status(self, s):
        self.pos = s["pos"] or 0
        dur = s["dur"] or 0
        if dur and dur != self.dur:
            self.dur = dur
            self.seek.configure(to=max(dur, 1))
            self.t_dur.configure(text=fmt_time(dur))
        if time.time() > self.seek_hold:
            if self.dur:
                self.seek.set(min(self.pos, self.dur))
            self.t_pos.configure(text=fmt_time(self.pos))
        playing = not (s["paused"] or s["idle"])
        want = "pause" if playing or s["loading"] else "play"
        if self._play_icon != want:
            self._play_icon = want
            self.btn_play.configure(image=self.play_imgs[(want, self._play_hot)])

    def _play_hover(self, hot):
        self._play_hot = hot
        self.btn_play.configure(image=self.play_imgs[(self._play_icon, hot)])


# ---------------------------------------------------------------- startup helpers
DEFAULTS = {"volume": 70, "eq_enabled": False, "eq_gains": [0.0] * 10, "eq_preset": "Flat", "saved": [],
            "eq_bass": 0.0, "eq_treble": 0.0, "eq_preamp": 0.0,
            "shuffle": False, "repeat": "off", "autoplay": True, "close_to_tray": True, "tray_notified": False,
            "geometry": None}


def load_settings():
    s = json.loads(json.dumps(DEFAULTS))
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s.update(json.load(f))
    except (OSError, ValueError):
        pass
    try:
        s["eq_gains"] = [max(-EQ_RANGE, min(EQ_RANGE, float(g))) for g in s["eq_gains"]][:10]
        assert len(s["eq_gains"]) == 10
    except Exception:
        s["eq_gains"] = [0.0] * 10
    for key, lo, hi in (("eq_bass", 0, 15), ("eq_treble", -12, 12), ("eq_preamp", -12, 12)):
        try:
            s[key] = max(lo, min(hi, float(s.get(key) or 0)))
        except (TypeError, ValueError):
            s[key] = 0.0
    s["saved"] = [x for x in s.get("saved") or [] if isinstance(x, dict) and x.get("kind") and x.get("id")]
    if s.get("repeat") not in ("off", "all", "one"):
        s["repeat"] = "off"
    if s.get("eq_preset") not in list(EQ_PRESETS) + ["Custom"]:
        s["eq_preset"] = "Custom"
    try:
        s["volume"] = max(0, min(100, int(s.get("volume", 70))))
    except (TypeError, ValueError):
        s["volume"] = 70
    return s


def single_instance():
    """Returns a listening socket; None if another copy is running (it's asked to show itself);
    'unknown' if the port is taken by something else (then we just start)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if IS_WIN and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        s.bind(("127.0.0.1", INSTANCE_PORT))
        s.listen(2)
        return s
    except OSError:
        s.close()
        try:
            c = socket.create_connection(("127.0.0.1", INSTANCE_PORT), timeout=1)
            c.sendall(b"show")
            c.close()
        except OSError:
            return "unknown"
        return None


def listen_for_show(sock, app):
    def run():
        while True:
            try:
                c, _ = sock.accept()
                c.close()
                app.ui.put(("show", None))
            except OSError:
                return
    threading.Thread(target=run, daemon=True).start()


def update_bundled_ytdlp():
    exe = os.path.join(HERE, "yt-dlp.exe")
    if not (FROZEN and os.path.isfile(exe)):
        return

    def run():
        try:
            subprocess.run([exe, "-U"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def make_root():
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ytmlite.player")
        except Exception:
            pass
    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    root.report_callback_exception = lambda *exc: log("UI error:\n" + "".join(traceback.format_exception(*exc)))
    return root


# ---------------------------------------------------------------- self tests (used by the GitHub build)
def selftest():
    ok = True
    log(f"selftest: HERE={HERE} mpv={find_exe('mpv')} yt-dlp={find_exe('yt-dlp')}")
    mpv = None
    try:
        mpv = MPV()
        log(f"mpv IPC: OK, {mpv.get('mpv-version')}")
        bands, bass, treble = EQ_PRESETS["Bass Boost+"]
        f = eq_filter(bands, True, bass, treble, 3)
        mpv.request("set_property", "af", f)
        got = mpv.get("af")
        log(f"equalizer set via IPC: {'OK' if got else 'FAIL'}")
        # direct (prefetched) loading path: per-file options must be accepted and playback must start
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        mpv.request("set_property", "ao", "null")  # CI machines have no sound card
        mpv.request("loadfile", "av://lavfi:sine=frequency=440:duration=5", "replace", -1,
                    f"ytdl=no,user-agent=%{len(ua)}%{ua}")
        accepted = mpv.last_error == "success"
        started = False
        for _ in range(30):
            time.sleep(0.1)
            if not mpv.get("idle-active") and mpv.get("time-pos") is not None:
                started = True
                break
        log(f"direct load with options: accepted={accepted} started={started}")
        ok = ok and accepted and started
        mpv.request("stop")
        ok = ok and bool(got)
        # render a test tone through the full filter chain to prove ffmpeg accepts every filter
        r = subprocess.run([find_exe("mpv"), "--no-config", "--ao=null", "--no-video", "--msg-level=all=warn",
                            f"--af={f}", "av://lavfi:sine=frequency=60:duration=1"],
                           capture_output=True, text=True, timeout=60,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        bad = r.returncode != 0 or "rror" in (r.stdout + r.stderr) or "Disabling filter" in (r.stdout + r.stderr)
        log(f"equalizer render: {'FAIL' if bad else 'OK'} rc={r.returncode} {(r.stdout + r.stderr).strip()[:400]}")
        ok = ok and not bad
    except Exception:
        ok = False
        log("mpv IPC: FAIL\n" + traceback.format_exc())
    try:
        res = [x for x in (item_from_search(r, "community_playlists")
                           for r in YTMusic().search("lofi beats", filter="community_playlists", limit=5)) if x]
        log(f"playlist search: OK, {len(res)} results, first={res[0] if res else None}")
    except Exception:
        log("playlist search: FAIL\n" + traceback.format_exc())
    if mpv:
        mpv.quit()
    for link in ("https://music.youtube.com/watch?v=abc123&list=RDAMVMabc123", "https://youtu.be/xyz",
                 "https://music.youtube.com/playlist?list=PL123", "https://music.youtube.com/browse/MPREb_1"):
        log(f"parse_link {link} -> {parse_link(link)}")
    log(f"selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def screenshot_tour(outdir):
    """Drives the real UI and saves screenshots so the build can be checked visually."""
    from PIL import ImageGrab
    os.makedirs(outdir, exist_ok=True)
    root = make_root()
    s = load_settings()
    s["geometry"] = "1080x680+10+10"
    app = App(root, s)
    n = [0]

    def shot(name):
        root.update_idletasks()
        root.update()
        x, y = root.winfo_rootx(), root.winfo_rooty()
        w, h = root.winfo_width(), root.winfo_height()
        n[0] += 1
        ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(
            os.path.join(outdir, f"{n[0]:02d}-{name}.png"))
        log(f"screenshot {name}")

    def first_playlist():
        items = app.search_list.items
        if items:
            app.save_item(items[0])
            app.open_collection(items[0])

    steps = [
        (1500, lambda: shot("start")),
        (100, lambda: (app.search_entry.insert(0, "daft punk"), app.do_search())),
        (6000, lambda: shot("search-songs")),
        (100, lambda: (app.search_kind.set("Playlists"), app.do_search())),
        (6000, lambda: shot("search-playlists")),
        (100, first_playlist),
        (7000, lambda: shot("playlist")),
        (100, lambda: app.play_collection(0)),
        (4000, lambda: shot("playing")),
        (100, lambda: app.show("library")),
        (1500, lambda: shot("library")),
        (100, lambda: (app.show("eq"), app.apply_preset("Bass Boost+"))),
        (1500, lambda: shot("equalizer")),
        (100, lambda: app.show("account")),
        (1000, lambda: shot("account")),
        (100, lambda: app.show("queue")),
        (1500, lambda: shot("queue")),
        (100, app.toggle_mini),
        (1500, lambda: shot("mini")),
        (100, app.toggle_mini),
        (100, lambda: app.apply_preset("Flat")),
        (500, app.quit),
    ]

    def run(i=0):
        if i >= len(steps):
            return
        delay, fn = steps[i]

        def go():
            try:
                fn()
            except Exception:
                log(f"tour step {i} failed\n" + traceback.format_exc())
            run(i + 1)
        root.after(delay, go)

    run()
    root.mainloop()
    return 0


# ---------------------------------------------------------------- main
def main():
    try:
        open(LOG_FILE, "w").close()
    except OSError:
        pass
    log(f"{APP} starting. python={sys.version.split()[0]} frozen={FROZEN} dir={HERE} data={DATA_DIR}")
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--screenshots" in sys.argv:
        sys.exit(screenshot_tour(sys.argv[sys.argv.index("--screenshots") + 1]))
    lock = single_instance()
    if lock is None:
        log("already running; asked the other window to show itself")
        return
    try:
        update_bundled_ytdlp()
        root = make_root()
        app = App(root, load_settings())
        if hasattr(lock, "accept"):
            listen_for_show(lock, app)
        log("window open")
        root.mainloop()
    except SystemExit:
        raise
    except Exception:
        err = traceback.format_exc()
        log("CRASH:\n" + err)
        try:
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(f"{APP} crashed", f"{err[-1500:]}\n\nLog file: {LOG_FILE}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
