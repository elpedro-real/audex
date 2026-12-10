#!/usr/bin/env python3
"""
Audex - a lightweight, good-looking YouTube Music player.

* Search, playlists, albums and links come from YouTube Music itself (ytmusicapi).
* Audio is played by mpv (audio only, small buffers) -> low RAM, no browser.
* Real spectrum visualizer + parametric equalizer done with ffmpeg filters inside mpv.
* UI: CustomTkinter + Canvas, 9 themes, floating always-on-top overlay, tray, global hotkeys.

Run from source: Python 3.9+, mpv, then  pip install -r requirements.txt
"""
import cmath
import ctypes
import io
import json
import math
import os
import queue
import random
import re
import shutil
import socket
import struct
import uuid
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import webbrowser
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import customtkinter as ctk
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk
from ytmusicapi import YTMusic
import ytmusicapi

APP = "Audex"
OLD_APP = "YTM Lite"   # the old name: settings are moved over from its folder once
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
POLL_SECONDS = 0.5
INSTANCE_PORT = 47813

FONT = "Segoe UI" if IS_WIN else ("Helvetica Neue" if IS_MAC else "DejaVu Sans")
HEAD = FONT   # headings in the system font too: calmer and more legible than a display face

# ---------------------------------------------------------------- themes
THEMES = {
    # the default looks: neutral surfaces and one calm accent
    "Graphite": dict(bg="#111214", side="#151618", card="#1a1b1e", card2="#222327", hover="#2b2c31", fg="#ececee",
                     dim="#9b9da4", faint="#5e6068", accent="#4f8cff", accent2="#4683f5", on_accent="#ffffff"),
    "Slate": dict(bg="#0f141a", side="#121820", card="#161d26", card2="#1d2530", hover="#26303d", fg="#e8edf3",
                  dim="#94a1b1", faint="#566273", accent="#62a8e8", accent2="#579ddd", on_accent="#06121d"),
    "Charcoal": dict(bg="#0e0e0f", side="#131314", card="#18181a", card2="#202022", hover="#29292c", fg="#f2f2f2",
                     dim="#a1a1a6", faint="#5d5d62", accent="#e8e8ea", accent2="#d6d6d9", on_accent="#111111"),
    "Daylight": dict(bg="#f5f5f7", side="#ececef", card="#ffffff", card2="#f0f0f3", hover="#e4e4e9", fg="#1d1d1f",
                     dim="#6e6e73", faint="#a1a1a6", accent="#0a66d9", accent2="#095dc6", on_accent="#ffffff",
                     light=True),
    "Neon": dict(bg="#07080d", side="#0a0c13", card="#0f121b", card2="#171b28", hover="#20263a", fg="#eef1ff",
                 dim="#8a92b2", faint="#4d5472", accent="#00e5ff", accent2="#a855ff", on_accent="#03141b"),
    "Synthwave": dict(bg="#0c0614", side="#100819", card="#160c22", card2="#21132f", hover="#2d1a42",
                      fg="#fbefff", dim="#ab93c4", faint="#5f4b78", accent="#ff3ea5", accent2="#ffb13b",
                      on_accent="#1a0010"),
    "Crimson": dict(bg="#0b0b0d", side="#101013", card="#151519", card2="#1d1d23", hover="#28282f", fg="#f4f4f5",
                    dim="#9b9ba6", faint="#5c5c66", accent="#ff2e55", accent2="#ff8a3d", on_accent="#ffffff"),
    "Aurora": dict(bg="#050d0f", side="#071315", card="#0b1a1d", card2="#102427", hover="#173337", fg="#e8fffb",
                   dim="#86b3ad", faint="#45645f", accent="#3dffb0", accent2="#2f8bff", on_accent="#002a1c"),
    "Matrix": dict(bg="#020703", side="#040b05", card="#071109", card2="#0c1a0f", hover="#122617", fg="#d9ffe0",
                   dim="#6fae7c", faint="#3a5e42", accent="#39ff6a", accent2="#00b894", on_accent="#00170a"),
    "Sunset": dict(bg="#0e0808", side="#140b0b", card="#1b0f0f", card2="#261616", hover="#341d1d", fg="#fff1e8",
                   dim="#c49a8a", faint="#6e4d45", accent="#ffb547", accent2="#ff4f6d", on_accent="#2a1400"),
    "Ocean": dict(bg="#050a14", side="#08101d", card="#0c1627", card2="#122036", hover="#1a2c48", fg="#e9f2ff",
                  dim="#87a0c4", faint="#445a7a", accent="#4da3ff", accent2="#00e0c6", on_accent="#03162d"),
    "OLED": dict(bg="#000000", side="#000000", card="#0a0a0a", card2="#151515", hover="#202020", fg="#ffffff",
                 dim="#9a9a9a", faint="#555555", accent="#ffffff", accent2="#8c8c8c", on_accent="#000000"),
    "Cyberpunk": dict(bg="#08080b", side="#0c0c10", card="#121217", card2="#1a1a21", hover="#25252e",
                      fg="#f7f7ef", dim="#a3a39a", faint="#5b5b55", accent="#fcee0a", accent2="#00f0ff",
                      on_accent="#111100"),
    "Vaporwave": dict(bg="#110a1d", side="#150d24", card="#1c122f", card2="#26183d", hover="#33214f",
                      fg="#fdf0ff", dim="#b49bd1", faint="#634c80", accent="#ff71ce", accent2="#01cdfe",
                      on_accent="#25001a"),
    "Dracula": dict(bg="#1b1c25", side="#20212c", card="#262835", card2="#2e3141", hover="#3a3d52", fg="#f8f8f2",
                    dim="#a3a8c3", faint="#62677f", accent="#bd93f9", accent2="#ff79c6", on_accent="#1a1033"),
    "Nord": dict(bg="#20242c", side="#242933", card="#2b303b", card2="#333a47", hover="#3d4555", fg="#eceff4",
                 dim="#a7b1c2", faint="#667085", accent="#88c0d0", accent2="#b48ead", on_accent="#10222a"),
    "Rose Gold": dict(bg="#120d0e", side="#171112", card="#1e1617", card2="#281d1f", hover="#35272a",
                      fg="#fff3f0", dim="#c4a39f", faint="#6e5753", accent="#f6a5b4", accent2="#e8c39e",
                      on_accent="#2a0d14"),
    "Gold": dict(bg="#0a0907", side="#0e0d0a", card="#15130e", card2="#1d1a13", hover="#29251b", fg="#fbf6ea",
                 dim="#b3a98f", faint="#625b49", accent="#e9c46a", accent2="#c08a3e", on_accent="#1d1400"),
    "Blood Moon": dict(bg="#0b0505", side="#100707", card="#170a0a", card2="#210e0e", hover="#2e1414",
                       fg="#fff0f0", dim="#c08f8f", faint="#6b4545", accent="#ff3b3b", accent2="#ff9b3b",
                       on_accent="#ffffff"),
    "Ice": dict(bg="#060b10", side="#081017", card="#0c1720", card2="#12202c", hover="#1a2c3c", fg="#effaff",
                dim="#8fb3c7", faint="#4a6677", accent="#9be7ff", accent2="#c8b6ff", on_accent="#04202b"),
    "Sakura": dict(bg="#fff6f8", side="#fdecf1", card="#ffffff", card2="#fceef2", hover="#f8e0e8", fg="#2a1520",
                   dim="#8a6474", faint="#c3a3b0", accent="#e64980", accent2="#ff8fab", on_accent="#ffffff",
                   light=True),
    "Paper": dict(bg="#f6f4ef", side="#efece5", card="#fffdf9", card2="#f1eee7", hover="#e8e4da", fg="#1c1b18",
                  dim="#6b675e", faint="#a8a397", accent="#1c1b18", accent2="#8a6a3c", on_accent="#ffffff",
                  light=True),
    "Midnight": dict(bg="#070914", side="#0a0d1c", card="#0f1326", card2="#161b33", hover="#1f2644",
                     fg="#eef0ff", dim="#8f97c4", faint="#4a5180", accent="#7c8cff", accent2="#38bdf8",
                     on_accent="#070a2a"),
    "Lime": dict(bg="#080a05", side="#0b0e07", card="#11150b", card2="#181e10", hover="#222a17", fg="#f3ffe6",
                 dim="#9cad86", faint="#566147", accent="#c6ff3d", accent2="#3dffd2", on_accent="#142000"),
    "Coral Reef": dict(bg="#061012", side="#081518", card="#0c1d21", card2="#11272c", hover="#18343a",
                       fg="#eefcfb", dim="#88aeb0", faint="#466265", accent="#ff7a59", accent2="#ffc15e",
                       on_accent="#2a0c00"),
    "Mint": dict(bg="#f1faf6", side="#e6f4ee", card="#ffffff", card2="#ebf6f1", hover="#dcefe6", fg="#0f1f19",
                 dim="#557067", faint="#9db5ac", accent="#0fa37f", accent2="#3a86ff", on_accent="#ffffff",
                 light=True),
    "Mono": dict(bg="#f4f4f5", side="#ebebed", card="#ffffff", card2="#efeff1", hover="#e2e2e6", fg="#09090b",
                 dim="#5f5f68", faint="#a1a1aa", accent="#09090b", accent2="#52525b", on_accent="#ffffff",
                 light=True),
    "Frost": dict(bg="#eef2f8", side="#e3e8f1", card="#ffffff", card2="#eef1f7", hover="#e1e7f1", fg="#11151f",
                  dim="#5d6680", faint="#9aa3b8", accent="#3a6bff", accent2="#00b8ff", on_accent="#ffffff",
                  light=True),
}
T = dict(THEMES["Graphite"])

# ---------------------------------------------------------------- equalizer data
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
BASS_F, BASS_Q, TREBLE_F, TREBLE_Q = 105, 0.7, 5500, 0.7


# ---------------------------------------------------------------- paths / logging
def _data_dir():
    def where(name, unix):
        if IS_WIN:
            return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), name)
        if IS_MAC:
            return os.path.expanduser("~/Library/Application Support/" + name)
        return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), unix)
    d, old = where(APP, "audex"), where(OLD_APP, "ytm-lite")
    if not os.path.isdir(d) and os.path.isdir(old):
        # renamed from YTM Lite: bring the settings, sign-in, library and history along
        try:
            shutil.copytree(old, d, ignore=shutil.ignore_patterns("*.log", "*.ico", "ytdlp-cache"))
        except Exception:
            pass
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
LOG_FILE = os.path.join(DATA_DIR, "audex.log")
# the single-file exe carries mpv + yt-dlp inside and unpacks them here once
TOOLS_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or DATA_DIR, APP, "bin") if IS_WIN else os.path.join(DATA_DIR, "bin")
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


def av_blocked_text(how):
    what = {"deleted": "removed", "blocked": "blocked", "killed": "stopped"}.get(how, "blocked")
    return (f"Your antivirus {what} Audex's audio engine (mpv.exe), so songs can't play.\n\n"
            "mpv is a well-known open-source media player; this is a false alarm that happens with small "
            "apps that aren't from a big company.\n\n"
            "To fix it, open your antivirus (Windows Security \u2192 Virus & threat protection \u2192 "
            "Protection history), restore / allow mpv.exe, or add this folder as an exclusion:\n\n"
            f"{TOOLS_DIR}\n\nThen start Audex again.")


def find_exe(name):
    exe = name + (".exe" if IS_WIN else "")
    for c in (os.path.join(HERE, exe), os.path.join(TOOLS_DIR, exe), os.path.join(HERE, name, exe), shutil.which(name),
              os.path.join(os.path.dirname(sys.executable), "Scripts", exe),
              os.path.join(os.path.dirname(sys.executable), exe)):
        if c and os.path.isfile(c):
            return c
    return None


# ---------------------------------------------------------------- colour + image helpers
def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    """Blend colour a towards b by t (0..1)."""
    ra, rb = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def gradient(w, h, c1, c2, vertical=False):
    line = Image.new("RGB", (256, 1))
    a, b = rgb(c1), rgb(c2)
    for x in range(256):
        line.putpixel((x, 0), tuple(round(a[i] + (b[i] - a[i]) * x / 255) for i in range(3)))
    if vertical:
        return line.resize((256, 1)).rotate(-90, expand=True).resize((w, h), Image.BILINEAR)
    return line.resize((w, h), Image.BILINEAR)


def rounded(im, radius):
    im = im.convert("RGBA")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1], radius=radius, fill=255)
    im.putalpha(mask)
    return im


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
        d.polygon([P(.34, .2), P(.34, .8), P(.82, .5)], fill=c)
    elif name == "pause":
        d.rounded_rectangle(box(.27, .2, .42, .8), radius=S * .04, fill=c)
        d.rounded_rectangle(box(.58, .2, .73, .8), radius=S * .04, fill=c)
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
    elif name == "settings":
        d.ellipse(box(.3, .3, .7, .7), outline=c, width=w)
        for k in range(8):
            a = k * math.pi / 4
            d.line([P(.5 + .28 * math.cos(a), .5 + .28 * math.sin(a)), P(.5 + .42 * math.cos(a), .5 + .42 * math.sin(a))],
                   fill=c, width=int(w * 1.4))
    elif name == "overlay":
        d.rounded_rectangle(box(.08, .2, .92, .8), radius=S * .08, outline=c, width=w)
        d.rounded_rectangle(box(.44, .46, .84, .72), radius=S * .05, fill=c)
    elif name == "now":
        for x, h in ((.2, .45), (.36, .75), (.52, .55), (.68, .85), (.84, .4)):
            d.rounded_rectangle(box(x - .06, .5 - h / 2, x + .06, .5 + h / 2), radius=S * .05, fill=c)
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
    elif name == "power":
        d.arc(box(.2, .22, .8, .82), -50, 230, fill=c, width=w)
        d.line([P(.5, .14), P(.5, .48)], fill=c, width=w)
    elif name == "check":
        d.line([P(.2, .52), P(.42, .74), P(.82, .28)], fill=c, width=w, joint="curve")
    elif name == "down":
        d.line([P(.26, .4), P(.5, .64), P(.74, .4)], fill=c, width=w, joint="curve")
    elif name == "close":
        d.line([P(.25, .25), P(.75, .75)], fill=c, width=w)
        d.line([P(.25, .75), P(.75, .25)], fill=c, width=w)
    elif name == "expand":
        d.line([P(.2, .45), P(.2, .2), P(.45, .2)], fill=c, width=w, joint="curve")
        d.line([P(.55, .8), P(.8, .8), P(.8, .55)], fill=c, width=w, joint="curve")
        d.line([P(.22, .22), P(.45, .45)], fill=c, width=w)
        d.line([P(.78, .78), P(.55, .55)], fill=c, width=w)
    elif name == "save":
        d.rounded_rectangle(box(.16, .14, .84, .86), radius=S * .08, outline=c, width=w)
        d.rectangle(box(.32, .14, .68, .38), fill=c)
    elif name == "home":
        d.polygon([P(.5, .12), P(.12, .46), P(.22, .46), P(.22, .86), P(.78, .86), P(.78, .46), P(.88, .46)],
                  outline=c, width=w)
        d.rounded_rectangle(box(.42, .58, .58, .86), radius=S * .03, fill=c)
    elif name == "lyrics":
        d.rounded_rectangle(box(.1, .14, .9, .7), radius=S * .14, outline=c, width=w)
        d.polygon([P(.24, .66), P(.24, .9), P(.46, .68)], fill=c)
        for y, x1 in ((.33, .74), (.5, .58)):
            d.line([P(.26, y), P(x1, y)], fill=c, width=max(2, int(w * .8)))
    elif name == "moon":
        d.ellipse(box(.14, .14, .86, .86), fill=c)
        d.ellipse(box(.36, .02, 1.02, .66), fill=(0, 0, 0, 0))
    elif name == "chill":
        d.rounded_rectangle(box(.06, .16, .94, .72), radius=S * .06, outline=c, width=w)
        d.line([P(.36, .86), P(.64, .86)], fill=c, width=w)
        d.line([P(.5, .72), P(.5, .86)], fill=c, width=w)
        d.polygon([P(.42, .32), P(.42, .56), P(.62, .44)], fill=c)
    elif name == "radio":
        d.ellipse(box(.4, .4, .6, .6), fill=c)
        d.arc(box(.24, .24, .76, .76), -50, 50, fill=c, width=w)
        d.arc(box(.24, .24, .76, .76), 130, 230, fill=c, width=w)
        d.arc(box(.06, .06, .94, .94), -50, 50, fill=c, width=w)
        d.arc(box(.06, .06, .94, .94), 130, 230, fill=c, width=w)
    elif name == "sidebar":
        d.rounded_rectangle(box(.1, .16, .9, .84), radius=S * .1, outline=c, width=w)
        d.line([P(.4, .18), P(.4, .82)], fill=c, width=w)
    elif name == "panel":
        d.rounded_rectangle(box(.1, .16, .9, .84), radius=S * .1, outline=c, width=w)
        d.rounded_rectangle(box(.58, .16, .9, .84), radius=S * .1, fill=c)
    elif name == "refresh":
        d.arc(box(.16, .16, .84, .84), 30, 320, fill=c, width=w)
        d.polygon([P(.86, .14), P(.88, .44), P(.6, .36)], fill=c)
    elif name == "addlist":
        for k, x1 in ((.22, .62), (.42, .62), (.62, .42)):
            d.line([P(.14, k), P(x1, k)], fill=c, width=w)
        d.line([P(.74, .54), P(.74, .88)], fill=c, width=w)
        d.line([P(.57, .71), P(.91, .71)], fill=c, width=w)
    elif name == "wrapped":
        d.polygon([P(.5, .06), P(.6, .4), P(.94, .5), P(.6, .6), P(.5, .94), P(.4, .6), P(.06, .5), P(.4, .4)], fill=c)
    elif name == "together":
        d.ellipse(box(.2, .2, .44, .44), outline=c, width=w)
        d.arc(box(.08, .5, .56, .98), 180, 360, fill=c, width=w)
        d.ellipse(box(.56, .2, .8, .44), outline=c, width=w)
        d.arc(box(.44, .5, .92, .98), 180, 360, fill=c, width=w)
    elif name == "download":
        d.line([P(.5, .12), P(.5, .62)], fill=c, width=w)
        d.line([P(.29, .43), P(.5, .64), P(.71, .43)], fill=c, width=w, joint="curve")
        d.line([P(.16, .68), P(.16, .86), P(.84, .86), P(.84, .68)], fill=c, width=w, joint="curve")
    elif name == "trash":
        d.line([P(.18, .26), P(.82, .26)], fill=c, width=w)
        d.line([P(.4, .16), P(.6, .16)], fill=c, width=w)
        d.rounded_rectangle(box(.26, .3, .74, .86), radius=S * .06, outline=c, width=w)
    return im.resize((size * scale, size * scale), Image.LANCZOS)


def glow_button(name, size, c1, c2, icon_color, glow=True, scale=2):
    """Gradient circle with a soft glow and an icon. Returns (image, total_size)."""
    pad = int(size * 0.32) if glow else 0
    total = size + 2 * pad
    S = 4
    im = Image.new("RGBA", (total * S, total * S), (0, 0, 0, 0))
    if glow:
        g = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(g).ellipse([pad * S * .7, pad * S * .7, (total - pad * .7) * S, (total - pad * .7) * S],
                                  fill=rgb(c1) + (120,))
        im = Image.alpha_composite(im, g.filter(ImageFilter.GaussianBlur(pad * S * 0.45)))
    circ = gradient(size * S, size * S, c1, c2).rotate(-35, resample=Image.BICUBIC, expand=False)
    mask = Image.new("L", (size * S, size * S), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size * S - 1, size * S - 1], fill=255)
    im.paste(circ, (pad * S, pad * S), mask)
    ic = draw_icon(name, icon_color, size=int(size * 0.46), scale=S)
    im.alpha_composite(ic, ((total * S - ic.width) // 2, (total * S - ic.height) // 2))
    return im.resize((total * scale, total * scale), Image.LANCZOS), total


# the Audex mark: centre-lines traced from the logo design (grid units; strokes are 45 units wide)
MARK_A = [(588, 474), (416, 374), (416, 652), (716, 464), (742, 438), (732, 408), (557, 100), (527, 80),
          (473, 80), (443, 100), (76, 792), (90, 797), (225, 797), (248, 785), (398, 482)]
MARK_LEG = [(800, 546), (936, 788), (925, 797), (782, 797), (760, 785), (657, 598)]
MARK_BOX = (52, 56, 960, 820)


def draw_mark(d, cx, cy, width, color="white", weight=1.0):
    """Draw the Audex mark centred at (cx, cy), `width` pixels wide, on an ImageDraw."""
    k = width / (MARK_BOX[2] - MARK_BOX[0])
    ox, oy = cx - (MARK_BOX[0] + MARK_BOX[2]) / 2 * k, cy - (MARK_BOX[1] + MARK_BOX[3]) / 2 * k
    w = 46 * k * weight
    for path in (MARK_A, MARK_LEG):
        pts = [(ox + x * k, oy + y * k) for x, y in path]
        d.line(pts, fill=color, width=max(1, round(w)), joint="curve")
        for px, py in pts:   # round every corner and both ends
            d.ellipse([px - w / 2, py - w / 2, px + w / 2, py + w / 2], fill=color)


def mark_image(width, color="white", weight=1.0):
    """The mark alone on transparency (for the wordmark in the top bar / README)."""
    S = 4
    h = int(width * (MARK_BOX[3] - MARK_BOX[1]) / (MARK_BOX[2] - MARK_BOX[0])) + 2
    im = Image.new("RGBA", ((width + 8) * S, (h + 8) * S), (0, 0, 0, 0))
    draw_mark(ImageDraw.Draw(im), im.width / 2, im.height / 2, width * S, color, weight)
    return im.resize((width + 8, h + 8), Image.LANCZOS)


def app_icon(size=256, c1="#00e5ff", c2="#a855ff"):
    """Round app logo: a glossy gradient disc with a white waveform. Small sizes get fewer, thicker bars.
    The colour is filled under the transparent corners too, so shrinking never pulls a dark rim into the edge."""
    S = max(size, 64) * 4
    disc = gradient(S, S, c1, c2).rotate(-45, resample=Image.BICUBIC, expand=False, fillcolor=mix(c1, c2, .5))
    shade = Image.new("L", (S, S), 0)
    ImageDraw.Draw(shade).ellipse([-S * .25, -S * .35, S * .85, S * .6], fill=70)
    shade = shade.filter(ImageFilter.GaussianBlur(S // 10))
    disc = Image.composite(Image.new("RGB", (S, S), "#ffffff"), disc.convert("RGB"),
                           shade.point(lambda v: int(v * .55)))
    d = ImageDraw.Draw(disc)
    # the Audex mark (an "A" with a play button in it), white on the gradient disc
    big = size > 48
    draw_mark(d, S * .5, S * .52, S * (.64 if big else .76), weight=1.3 if big else 1.75)
    inset = S * .015
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([inset, inset, S - 1 - inset, S - 1 - inset], fill=255)
    rgb = disc.resize((size, size), Image.LANCZOS)
    alpha = mask.resize((size, size), Image.BOX)  # box filter: a clean round edge, no ringing
    rgb.putalpha(alpha)
    return rgb


def write_ico(path, c1="#00e5ff", c2="#a855ff"):
    sizes = [256, 128, 64, 48, 32, 24, 16]
    imgs = [app_icon(n, c1, c2) for n in sizes]
    imgs[0].save(path, format="ICO", sizes=[(n, n) for n in sizes], append_images=imgs[1:])


GITHUB_REPO = "elpedro-real/audex"


def _build_number():
    """The exe's build number (commits in the repo when it was built), packed in by build_windows.ps1."""
    try:
        with open(os.path.join(getattr(sys, "_MEIPASS", HERE), "build.txt")) as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError):
        return 0


BUILD = _build_number()
VERSION_START = 59   # the build that became v1.0; later builds count up from it (v1.1, v1.2…)


def version_name(build):
    """What people see: v1.0, v1.1… (the release's version.txt stays the plain build number, so older copies
    still find their updates)."""
    if not build:
        return "dev"
    return f"v1.{build - VERSION_START}" if build >= VERSION_START else f"v0.{build}"


VERSION = version_name(BUILD)
GITHUB_URL = "https://github.com/" + GITHUB_REPO
DISCORD = "pedrosalt"
# Discord Rich Presence ("Listening to Audex"): the Application ID from discord.com/developers/applications.
# It is public (every Rich Presence app ships one); empty = the feature is off.
DISCORD_APP_ID = "1579830737090248706"


def placeholder_cover(px):
    im = gradient(px, px, mix(T["card2"], T["accent"], .18), mix(T["card2"], T["accent2"], .18)).convert("RGBA")
    note = draw_icon("note", mix(T["card2"], T["fg"], .35), size=px // 4, scale=2)
    im.alpha_composite(note, ((px - note.width) // 2, (px - note.height) // 2))
    return rounded(im, px // 8)


def cover_colour(im):
    """The most vivid average colour of a cover (for the lyrics background)."""
    import colorsys
    px = list(im.convert("RGB").resize((24, 24)).getdata())
    vivid = [p for p in px if max(p) - min(p) > 40 and max(p) > 60]
    src = vivid if len(vivid) > 30 else px
    r, g, b = (sum(p[i] for p in src) / len(src) / 255 for i in range(3))
    h, l, s_ = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb(h, max(0.32, min(0.55, l)), min(1.0, s_ * 1.25 + 0.08))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def square(im):
    """Centre square crop; drops the black letterbox bars of 4:3 YouTube video thumbnails."""
    w, h = im.size
    if abs(w / h - 4 / 3) < 0.02:
        band = int(w * 9 / 16)
        im = im.crop((0, (h - band) // 2, w, (h + band) // 2))
        w, h = im.size
    m = min(w, h)
    return im.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2))


def card_frame(img, radius, outer, line=None):
    """Give a rendered image rounded corners on the colour behind it (for canvases inside rounded cards)."""
    w, h = img.size
    S = 3
    mask = Image.new("L", (w * S, h * S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=radius * S, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    out = Image.new("RGB", (w, h), outer)
    out.paste(img.convert("RGB"), (0, 0), mask)
    if line:
        ol = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(ol).rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=radius * S, outline=255, width=S)
        out.paste(Image.new("RGB", (w, h), line), (0, 0), ol.resize((w, h), Image.LANCZOS))
    return out


def pill_image(w, h, fill, outline=None, scale=1.0):
    S = 3
    im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=h * S // 2, fill=fill,
                                         outline=outline, width=S if outline else 0)
    return im.resize((w, h), Image.LANCZOS)


def greeting():
    h = time.localtime().tm_hour
    return "Good morning" if 5 <= h < 12 else ("Good afternoon" if 12 <= h < 18 else "Good evening")


def hires(url, px=544):
    """Bigger version of a YouTube Music thumbnail URL."""
    if not url:
        return url
    if "googleusercontent.com" in url or "ggpht.com" in url:
        return re.sub(r"=w\d+-h\d+.*$", f"=w{px}-h{px}-l90-rj", url)
    if "i.ytimg.com" in url:
        return re.sub(r"/(default|mqdefault|sddefault|hq\d*default)\.jpg.*$", "/hqdefault.jpg", url)
    return url


# ---------------------------------------------------------------- filter maths (for the EQ curve)
def _peaking(f0, g, fs, bw=1.0):
    A = 10 ** (g / 40)
    w0 = 2 * math.pi * f0 / fs
    al = math.sin(w0) * math.sinh(math.log(2) / 2 * bw * w0 / math.sin(w0))
    c = math.cos(w0)
    return (1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A)


def _shelf(f0, g, q, fs, high):
    A = 10 ** (g / 40)
    w0 = 2 * math.pi * f0 / fs
    al = math.sin(w0) / (2 * q)
    c = math.cos(w0)
    sa = 2 * math.sqrt(A) * al
    if not high:
        return (A * ((A + 1) - (A - 1) * c + sa), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sa),
                (A + 1) + (A - 1) * c + sa, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sa)
    return (A * ((A + 1) + (A - 1) * c + sa), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sa),
            (A + 1) - (A - 1) * c + sa, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sa)


def eq_response(freqs, gains, bass=0.0, treble=0.0, fs=48000):
    """dB response of the whole EQ at the given frequencies (same filters ffmpeg runs)."""
    filt = [_peaking(f, g, fs) for f, g in zip(EQ_FREQS, gains) if abs(g) >= 0.05]
    if abs(bass) >= 0.05:
        filt.append(_shelf(BASS_F, bass, BASS_Q, fs, False))
    if abs(treble) >= 0.05:
        filt.append(_shelf(TREBLE_F, treble, TREBLE_Q, fs, True))
    out = []
    for f in freqs:
        z1 = cmath.exp(-1j * 2 * math.pi * f / fs)
        z2 = z1 * z1
        db = 0.0
        for b0, b1, b2, a0, a1, a2 in filt:
            db += 20 * math.log10(max(1e-9, abs((b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2))))
        out.append(db)
    return out


# ---------------------------------------------------------------- discord
_TITLE_NOISE = re.compile(
    r"\s*[\(\[](?:official\s*)?(?:music\s*)?(?:video|audio|lyric(?:s)?(?:\s*video)?|visuali[sz]er|mv|m/v|hd|hq|4k|"
    r"official|clip(?:\s*officiel)?|premiere|explicit|audio\s*only)[^\)\]]*[\)\]]", re.I)


def clean_track_text(title, artist):
    """YouTube *videos* are often titled "Artist - Song (Official Video)" with the channel as the artist.
    Returns a clean (song, artist) for places like the Discord card."""
    title = _TITLE_NOISE.sub("", title or "").strip()
    artist = (artist or "").strip()
    m = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", title)
    if m:
        left, right = m.group(1).strip(), m.group(2).strip()
        a = artist.lower()
        first = re.split(r",| & | x | feat\.? | ft\.? ", a)[0].strip() if a else ""
        # "Artist - Song": the artist is on the left, or the uploader isn't mentioned at all (a channel)
        if a and a == right.lower():          # artist field holds the song name: "Artists - Song" / "Song"
            return _TITLE_NOISE.sub("", right).strip() or right, left
        if not a or (first and first in left.lower()) or (a not in right.lower() and a not in left.lower()) \
                or a.endswith(" - topic") or a.endswith("vevo"):
            title = right
            if not (first and first in left.lower() and len(artist) >= len(left)):
                artist = left
    title = _TITLE_NOISE.sub("", title).strip(" -–—")
    return title or "Unknown", re.sub(r"\s*-\s*Topic$|VEVO$", "", artist).strip()


class DiscordRPC:
    """Discord Rich Presence over Discord's local IPC pipe, like Spotify's "Listening to" card.
    Runs on its own thread; set() just stores the wanted activity (None clears it). If Discord isn't running
    it quietly retries every 20 s."""

    def __init__(self, client_id):
        self.cid = str(client_id)
        self.want = None
        self.sent = "nothing yet"
        self.stop = False
        self.io = None
        self.no_sdt = False      # older Discord: doesn't know status_display_type
        self.last_try = 0.0
        self.ev = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def set(self, activity):
        self.want = activity
        self.ev.set()

    def close(self):
        self.want = None
        self.stop = True
        self.ev.set()

    # -- protocol: little-endian opcode + length, then JSON
    def _write(self, op, obj):
        data = json.dumps(obj).encode("utf-8")
        self.io[0](struct.pack("<II", op, len(data)) + data)

    def _read(self):
        def exact(n):
            buf = b""
            while len(buf) < n:
                chunk = self.io[1](n - len(buf))
                if not chunk:
                    raise ConnectionError("Discord closed the connection")
                buf += chunk
            return buf
        op, n = struct.unpack("<II", exact(8))
        return op, json.loads(exact(n).decode("utf-8", "replace") or "{}")

    def _paths(self):
        if IS_WIN:
            return [rf"\\?\pipe\discord-ipc-{i}" for i in range(10)]
        dirs = [os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")] + ["/tmp"]
        out = []
        for d in filter(None, dirs):
            for sub in ("", "app/com.discordapp.Discord", "snap.discord", ".flatpak/com.discordapp.Discord/xdg-run"):
                out += [os.path.join(d, sub, f"discord-ipc-{i}") for i in range(10)]
        return out

    def _connect(self):
        for p in self._paths():
            try:
                if IS_WIN:
                    f = open(p, "r+b", buffering=0)
                    self.io = (f.write, f.read, f.close)
                else:
                    if not os.path.exists(p):
                        continue
                    sk = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    sk.settimeout(10)
                    sk.connect(p)
                    self.io = (sk.sendall, sk.recv, sk.close)
            except OSError:
                continue
            try:
                self._write(0, {"v": 1, "client_id": self.cid})
                op, msg = self._read()
                if op == 1 and msg.get("evt") == "READY":
                    log("discord: connected")
                    self.sent = "nothing yet"
                    return True
                log(f"discord: handshake refused: {str(msg)[:200]}")
            except Exception as e:
                log(f"discord: handshake failed: {e!r}")
            self._disconnect()
        return False

    def _disconnect(self):
        if self.io:
            try:
                self.io[2]()
            except Exception:
                pass
        self.io = None

    def _send(self, activity):
        if activity and self.no_sdt:
            activity = {k: v for k, v in activity.items() if k != "status_display_type"}
        self._write(1, {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": activity},
                        "nonce": str(uuid.uuid4())})
        while True:
            op, msg = self._read()
            if op == 2:
                raise ConnectionError(f"Discord closed: {msg}")
            if msg.get("cmd") == "SET_ACTIVITY" or msg.get("evt") == "ERROR":
                break
        if msg.get("evt") == "ERROR":
            err = str(msg.get("data"))[:300]
            if activity and "status_display_type" in activity and not self.no_sdt:
                self.no_sdt = True
                log("discord: retrying without status_display_type")
                return self._send(activity)
            log(f"discord: activity rejected: {err}")

    def _run(self):
        while True:
            self.ev.wait(20)
            self.ev.clear()
            if self.stop:
                if self.io:
                    try:
                        self._send(None)
                    except Exception:
                        pass
                self._disconnect()
                return
            want = self.want
            if want == self.sent:
                continue
            if not self.io:
                if time.time() - self.last_try < 15:
                    continue   # Discord isn't running: try again on the next 20 s wake-up
                self.last_try = time.time()
                if not self._connect():
                    continue
            try:
                self._send(want)
                self.sent = want
            except Exception as e:
                log(f"discord: lost connection ({e!r})")
                self._disconnect()


# ---------------------------------------------------------------- mpv
class MPV:
    """Minimal mpv JSON-IPC client. All calls must come from a single thread."""

    def __init__(self, name="", volume=70):
        mpv = find_exe("mpv")
        if not mpv and FROZEN:
            # the single exe always unpacks mpv.exe; if it's gone, an antivirus quarantined it
            raise RuntimeError(av_blocked_text("deleted"))
        if not mpv:
            raise RuntimeError(
                "mpv was not found.\n\nInstall mpv (https://mpv.io/installation/) and make sure it is "
                "on your PATH, or put mpv.exe in the same folder as this program.")
        tag = f"audex-{os.getpid()}{name}"
        self.path = rf"\\.\pipe\{tag}" if IS_WIN else os.path.join(tempfile.gettempdir(), tag + ".sock")
        base = [mpv, "--idle=yes", "--no-config", "--no-video", "--no-terminal", "--audio-display=no",
                f"--input-ipc-server={self.path}", "--ytdl=yes", "--ytdl-format=bestaudio/best",
                "--cache=yes", "--demuxer-max-bytes=6MiB", "--demuxer-max-back-bytes=2MiB",
                f"--volume={volume}", "--audio-client-name=Audex", "--title=Audex"] + ([] if name else [f"--log-file={MPV_LOG_FILE}"])
        ytdlp = find_exe("yt-dlp")
        if ytdlp:
            base.append(f"--script-opts=ytdl_hook-ytdl_path={ytdlp}")
        self._buf = b""
        self._rid = 0
        self.last_error = None
        # media keys are handled by Audex itself (so Next/Previous work); older mpv lacks the option
        for extra in (["--media-controls=no"], []):
            try:
                self.proc = subprocess.Popen(base + extra, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL,
                                             creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
            except OSError as e:
                log(f"mpv could not be started: {e!r}")
                # 225 = "contains a virus", 5 = access denied, 1260 = blocked by policy, 2 = removed meanwhile
                if IS_WIN and getattr(e, "winerror", None) in (2, 5, 225, 1260, 4551):
                    raise RuntimeError(av_blocked_text("blocked"))
                raise RuntimeError(f"Could not start mpv: {e}")
            try:
                self._connect()
                return
            except RuntimeError:
                if self.proc.poll() is None:
                    raise
                log(f"mpv exited with {extra}, retrying without")
        raise RuntimeError(av_blocked_text("killed") if FROZEN else "Could not start mpv.")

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
        try:
            if self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass
        if not IS_WIN:
            try:
                os.unlink(self.path)
            except OSError:
                pass


def parse_viz(md):
    """mpv af-metadata of the visualizer filter -> 10 band levels in dB (or None)."""
    if not isinstance(md, dict):
        return None
    out = []
    for ch in range(3, 13):
        v = md.get(f"lavfi.astats.{ch}.RMS_level")
        if v is None:
            return None
        try:
            out.append(max(-100.0, float(v)))
        except ValueError:
            out.append(-100.0)
    return out


class Engine(threading.Thread):
    """Owns the mpv connection. GUI sends commands via .send(); state comes back on `out`."""

    def __init__(self, mpv, out):
        super().__init__(daemon=True)
        self.mpv, self.out = mpv, out
        self.cmds = queue.Queue()
        self.state = "idle"
        self.t0 = 0.0
        self.direct = False
        self.heard = False   # has this file actually played any audio yet
        self.running = True
        self.viz = False  # set by the UI while a visualizer is on screen

    def send(self, *cmd):
        self.cmds.put(cmd)

    def _do(self, cmd):
        name, *a = cmd
        m = self.mpv
        if name == "load":
            url, ua, direct = a[0], a[1], a[2]
            if direct:
                opts = "ytdl=no" + (f",user-agent=%{len(ua.encode())}%{ua}" if ua else "")
                m.request("loadfile", url, "replace", -1, opts)
                if m.last_error != "success":
                    m.request("loadfile", url, "replace")
            else:
                m.request("loadfile", url, "replace")
            m.request("set_property", "pause", False)
            self.state, self.t0, self.direct = "loading", time.time(), direct
            self.heard = False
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
            if m.last_error != "success":
                log(f"audio filter rejected: {m.last_error}")
        elif name == "stop":
            m.request("stop")
            self.state = "idle"
        elif name == "quit":
            self.running = False

    def run(self):
        last_status = 0.0
        try:
            self.mpv.request("disable_event", "all")
            while self.running:
                try:
                    self._do(self.cmds.get(timeout=0.033 if self.viz else POLL_SECONDS))
                    while True:
                        self._do(self.cmds.get_nowait())
                except queue.Empty:
                    pass
                if not self.running:
                    break
                m = self.mpv
                if self.viz:
                    lv = parse_viz(m.get("af-metadata/viz"))
                    if lv:
                        self.out.put(("viz", lv))
                now = time.time()
                if now - last_status < 0.4:
                    continue
                last_status = now
                idle = bool(m.get("idle-active"))
                if self.state == "loading":
                    if not idle:
                        self.state = "playing"
                    elif self.direct and now - self.t0 > 2.5:
                        self.state = "idle"
                        self.out.put(("ended", "failed-direct"))
                    elif now - self.t0 > 30:
                        self.state = "idle"
                        self.out.put(("ended", "failed"))
                pos = m.get("time-pos")
                if pos and pos > 0.3 and not idle:
                    self.heard = True
                if self.state == "playing" and idle:
                    self.state = "idle"
                    # mpv leaves idle while it tries a file, so a lookup that fails right away looked like
                    # a song that played to the end: the app then skipped on without counting a failure
                    if self.heard:
                        self.out.put(("ended", "eof"))
                    else:
                        self.out.put(("ended", "failed-direct" if self.direct else "failed"))
                self.out.put(("status", {"pos": pos, "dur": m.get("duration"),
                                         "paused": bool(m.get("pause")), "idle": idle,
                                         "buffering": bool(m.get("paused-for-cache")),
                                         "channels": m.get("audio-params/channel-count") if not idle else None,
                                         "loading": self.state == "loading" or (not idle and pos is None)}))
        except (OSError, ConnectionError) as e:
            if self.running:
                self.out.put(("fatal", f"Lost connection to mpv: {e}"))
        finally:
            self.mpv.quit()


def cookie_file():
    """When signed in, turn the saved YouTube Music cookies into a cookies.txt for yt-dlp: signed-in lookups
    get past YouTube's "confirm you're not a bot" check that blocks many VPNs / shared networks."""
    if not os.path.exists(AUTH_FILE):
        return None
    out = os.path.join(DATA_DIR, "yt-cookies.txt")
    try:
        if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(AUTH_FILE):
            return out
        with open(AUTH_FILE, encoding="utf-8") as f:
            hdr = {k.lower(): v for k, v in json.load(f).items()}
        raw = hdr.get("cookie") or ""
        if not raw:
            return None
        exp = int(time.time()) + 365 * 86400
        rows = ["# Netscape HTTP Cookie File"]
        for part in raw.split(";"):
            if "=" not in part:
                continue
            name, val = part.strip().split("=", 1)
            rows.append("\t".join([".youtube.com", "TRUE", "/", "TRUE", str(exp), name, val]))
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
        return out
    except Exception:
        log("cookie file failed\n" + traceback.format_exc())
        return None


def mpv_log_tail(n=4000):
    try:
        with open(MPV_LOG_FILE, encoding="utf-8", errors="replace") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - n))
            # only the lookup / error lines: normal network chatter must not look like a failure reason
            return "\n".join(x for x in f.read().splitlines() if "ytdl_hook" in x or "rror" in x)
    except Exception:
        return ""


def explain_play_error(err):
    """yt-dlp / mpv error text -> a plain sentence (or None if we don't recognise it)."""
    e = (err or "").lower()
    if "not a bot" in e or "confirm you" in e or "sign in to confirm" in e:
        return ("YouTube wants to confirm you're not a bot (common on VPNs and shared networks). "
                "Turn off any VPN/proxy, or connect your account in Settings.")
    if "not available in your country" in e or "blocked it in your country" in e:
        return "This song isn't available in your country."
    if "private video" in e or "video unavailable" in e or "removed" in e:
        return "This song is unavailable on YouTube."
    if "age" in e and ("confirm your age" in e or "age-restricted" in e):
        return "This song is age-restricted: connect your account in Settings to play it."
    if any(x in e for x in ("getaddrinfo", "name resolution", "timed out", "connection", "network is unreachable",
                            "ssl", "certificate")):
        return "Can't reach YouTube: check your internet connection, firewall or antivirus."
    if "403" in e:
        return "YouTube refused the stream (403). Try again in a moment; if it keeps happening, turn off any VPN."
    return None


class _QuietLog:
    def debug(self, msg):
        pass

    info = warning = debug

    def error(self, msg):
        log("yt-dlp: " + str(msg)[-300:])


def sound_end(url, ua, dur):
    """Where a song's sound really ends: the start of its fade-out tail / closing silence (None = at the end).
    Scans the last 30 s with ffmpeg's silencedetect inside mpv, as fast as it can (about a second)."""
    mpv = find_exe("mpv")
    if not mpv or not dur:
        return None
    logf = os.path.join(tempfile.gettempdir(), f"audex-tail-{os.getpid()}-{threading.get_ident()}.log")
    try:
        r = subprocess.run([mpv, "--no-config", "--ao=null", "--ao-null-untimed", "--no-video", "--ytdl=no",
                            "--audio-display=no", f"--start={max(0.0, dur - 30):.1f}", f"--log-file={logf}",
                            "--af=lavfi=[silencedetect=n=-32dB:d=0.6]", "--msg-level=all=no,ffmpeg=v",
                            "--terminal=yes"] + ([f"--user-agent={ua}"] if ua else []) + [url],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        text = r.stdout + r.stderr
        try:
            with open(logf, encoding="utf-8", errors="replace") as f:
                text += f.read()
        except OSError:
            pass
    except Exception as e:
        log(f"crossfade: couldn't scan the song's ending: {e!r}")
        return None
    finally:
        try:
            os.remove(logf)
        except OSError:
            pass
    end = None
    for m in re.finditer(r"silence_(start|end): (-?[\d.]+)", text):
        t = float(m.group(2))
        if m.group(1) == "start":
            end = t
        elif t < dur - 0.8:   # the quiet part ended: the music came back, so that wasn't the ending
            end = None
    if end is not None and dur - 25 <= end < dur - 0.3:
        return end
    return None


def _menu_icon(label):
    """An icon for a menu entry, picked from its wording."""
    t = label.lower().strip("\u2605\u2022 \uff0b+")
    for keys, ic in ((("hide taskbar",), "close"), (("taskbar", "next to the clock", "left side"), "overlay"),
                     (("add to playlist", "new playlist", "save as playlist", "playlist"), "addlist"),
                     (("play next", "next"), "next"), (("previous",), "prev"), (("show audex",), "home"),
                     (("quit",), "power"), (("chill",), "chill"),
                     (("shuffle",), "shuffle"), (("start radio", "radio"), "radio"),
                     (("play", "resume"), "play"), (("pause",), "pause"),
                     (("add to queue", "queue"), "queue"),
                     (("add to playlist", "new playlist", "save as playlist"), "addlist"),
                     (("go to artist", "artist"), "account"), (("remove from library", "save to library", "like"), "heart"),
                     (("download",), "download"), (("copy", "code:", "invite"), "link"),
                     (("delete", "remove", "clear", "stop syncing"), "trash"),
                     (("start a session", "join"), "together"), (("leave", "end the session", "close", "hide"), "close"),
                     (("min", "end of song", "sleep", "off", "cancel timer"), "moon"),
                     (("small", "medium", "large", "huge", "size"), "expand"), (("opacity", "overlay"), "overlay"),
                     (("lyrics",), "lyrics"), (("open",), "now"), (("refresh", "sync", "reset"), "refresh"),
                     (("settings",), "settings")):
        if any(t.startswith(k) or k in t for k in keys):
            return ic
    return None


def popup_key():
    """A colour one step off the page background: made see-through on Windows so rounded pop-ups have clean
    corners (and on other systems it blends in with the window behind)."""
    br, bg_, bb = rgb(T["bg"])
    return "#%02x%02x%02x" % (br, bg_, bb + 1 if bb < 255 else bb - 1)


def round_card(W, H, r, fill, line, key):
    """Anti-aliased rounded rectangle image (drawn 3x and scaled down)."""
    S = 3
    im = Image.new("RGBA", (W * S, H * S), key if key else (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, W * S - 1, H * S - 1], radius=r * S, fill=fill,
                                         outline=line, width=S if line else 0)
    return im.resize((W, H), Image.LANCZOS)


def popup_window(root, topmost=True):
    """A borderless window for menus, toasts and dialogs, with see-through corners."""
    key = popup_key()
    w = tk.Toplevel(root)
    w.withdraw()
    w.overrideredirect(True)
    w.configure(bg=key)
    try:
        if topmost:
            w.attributes("-topmost", True)
        else:
            w.transient(root)
        if IS_WIN:
            w.attributes("-transparentcolor", key)
            w.attributes("-alpha", 0.0)
    except tk.TclError:
        pass
    return w, key


def take_focus(w, target=None):
    """Give a borderless window the keyboard. Windows doesn't hand focus to a window without a frame on its own
    (typing went nowhere until it was clicked), so bring it to the front explicitly, then focus the field."""
    def go(left):
        try:
            if not w.winfo_exists():
                return
            if IS_WIN:
                u = ctypes.windll.user32
                hwnd = u.GetParent(w.winfo_id()) or w.winfo_id()
                fg = u.GetForegroundWindow()
                if fg != hwnd:
                    me = ctypes.windll.kernel32.GetCurrentThreadId()
                    other = u.GetWindowThreadProcessId(fg, None)
                    if other and other != me:
                        u.AttachThreadInput(other, me, True)
                    u.BringWindowToTop(hwnd)
                    u.SetForegroundWindow(hwnd)
                    if other and other != me:
                        u.AttachThreadInput(other, me, False)
            w.focus_force()
            if target is not None:
                inner = getattr(target, "_entry", None) or target
                inner.focus_set()
                if hasattr(inner, "icursor"):
                    inner.icursor("end")
        except (tk.TclError, OSError, AttributeError):
            pass
        if left:
            w.after(90, lambda: go(left - 1))
    go(3)


def fade_in(w, k=0):
    if not IS_WIN:
        return
    try:
        w.attributes("-alpha", min(1.0, 0.25 + k * 0.25))
        if k < 3:
            w.after(16, lambda: fade_in(w, k + 1))
    except tk.TclError:
        pass


class PopMenu:
    """Right-click menu in Audex's own style: a rounded card with icons and a soft hover highlight
    (replaces the plain system menu). Esc, a click elsewhere or switching windows closes it."""
    current = None

    def __init__(self, app, entries, x, y, checked=None, icons=True, min_width=190):
        if PopMenu.current:
            PopMenu.current.close()
        PopMenu.current = self
        self.checked, self.use_icons = checked, icons
        PopMenu._install(app.root)
        self.app, root, sc = app, app.root, app.sc
        self.entries = [(lb, fn) for lb, fn in entries]
        while self.entries and self.entries[-1][0] == "-":
            self.entries.pop()
        f = tkfont.Font(family=FONT, size=-int(13 * sc))
        self.font = f
        rh, sh, pad, ic = int(34 * sc), int(11 * sc), int(6 * sc), int(16 * sc)
        tx = pad + int(14 * sc) + ((ic + int(12 * sc)) if icons else 0)
        W = max([f.measure(lb) for lb, _ in self.entries if lb != "-"] + [80]) + tx + int(26 * sc) + \
            (ic + int(10 * sc) if checked is not None else 0)
        W = max(W, int(min_width * sc))
        self.rows, yy = [], pad
        for lb, fn in self.entries:
            if lb == "-":
                self.rows.append(("-", None, yy, yy + sh))
                yy += sh
            else:
                self.rows.append((lb, fn, yy, yy + rh))
                yy += rh
        H = yy + pad
        self.W, self.H, self.rh, self.pad = W, H, rh, pad
        w, key = popup_window(root)
        self.win = w
        bgc = key
        c = self.c = tk.Canvas(w, width=W, height=H, bg=bgc, highlightthickness=0, bd=0, cursor="hand2")
        c.pack()
        r = int(12 * sc)
        self._bg = ImageTk.PhotoImage(self._card(W, H, r, T["card2"], mix(T["card2"], T["fg"], .13), key))
        self.bg_item = c.create_image(0, 0, image=self._bg, anchor="nw")
        self._hl = ImageTk.PhotoImage(self._card(W - pad * 2, rh - int(4 * sc), int(8 * sc), mix(T["card2"], T["fg"], .1),
                                                 None, mix(T["card2"], T["fg"], .1)))
        self.hl = c.create_image(-999, 0, image=self._hl, anchor="nw")
        self._icons = []
        self.items = []
        for i, (lb, fn, y0, y1) in enumerate(self.rows):
            if lb == "-":
                c.create_line(pad + int(12 * sc), (y0 + y1) // 2, W - pad - int(12 * sc), (y0 + y1) // 2,
                              fill=mix(T["card2"], T["fg"], .12), width=max(1, int(sc)))
                continue
            danger = lb.lower().startswith(("delete", "end the session"))
            col = "#ff5c6c" if danger else T["fg"]
            name = _menu_icon(lb) if self.use_icons else None
            if self.checked is not None and lb == self.checked:
                col = T["accent"]
                im = ImageTk.PhotoImage(draw_icon("check", T["accent"], ic, scale=1))
                self._icons.append(im)
                c.create_image(W - pad - int(12 * sc), (y0 + y1) // 2, image=im, anchor="e")
            if name:
                im = ImageTk.PhotoImage(draw_icon(name, "#ff5c6c" if danger else T["dim"], ic, scale=1))
                self._icons.append(im)
                c.create_image(pad + int(14 * sc), (y0 + y1) // 2, image=im, anchor="w")
            self.items.append(c.create_text(tx, (y0 + y1) // 2, text=lb.strip(), anchor="w", fill=col, font=f))
        self.sel = None
        sw, shh = root.winfo_screenwidth(), root.winfo_screenheight()
        x = min(max(0, x), sw - W - 4)
        y = y if y + H < shh - 40 else max(0, y - H)
        w.geometry(f"{W}x{H}+{int(x)}+{int(y)}")
        c.bind("<Motion>", self._motion)
        c.bind("<Leave>", lambda e: self._hover(None))
        c.bind("<ButtonRelease-1>", self._click)
        w.bind("<Escape>", lambda e: self.close())
        w.bind("<Up>", lambda e: self._step(-1))
        w.bind("<Down>", lambda e: self._step(1))
        w.bind("<Return>", lambda e: self._fire(self.sel))
        w.deiconify()
        w.lift()
        try:
            w.focus_force()
        except tk.TclError:
            pass
        self.t0 = time.time()
        fade_in(w)
        if IS_WIN:
            self._was_down = True   # ignore the press that opened it
            w.after(60, self._poll_outside)

    def _poll_outside(self):
        """Windows: close on a mouse press anywhere outside the menu, also in other programs (the in-app
        hooks only see clicks on Audex's own windows)."""
        if PopMenu.current is not self:
            return
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            down = bool((u.GetAsyncKeyState(0x01) | u.GetAsyncKeyState(0x02) | u.GetAsyncKeyState(0x04)) & 0x8000)
            if down and not self._was_down:
                pt = wintypes.POINT()
                u.GetCursorPos(ctypes.byref(pt))
                x0, y0 = self.win.winfo_rootx(), self.win.winfo_rooty()
                if not (x0 <= pt.x < x0 + self.W and y0 <= pt.y < y0 + self.H):
                    self.close()
                    return
            self._was_down = down
            self.win.after(40, self._poll_outside)
        except (tk.TclError, AttributeError, OSError):
            pass

    @classmethod
    def _install(cls, root):
        """App-wide hooks (once): a click anywhere outside the menu, scrolling, Esc, moving or hiding the main
        window all close it. (A borderless window often never gets keyboard focus on Windows, so waiting for
        it to lose focus left menus stuck open.)"""
        if getattr(cls, "_hooked", None) is root:
            return
        cls._hooked = root

        def outside(e):
            m = cls.current
            if not m or time.time() - m.t0 < 0.05:   # the click that opened it
                return
            wp, mp = str(e.widget), str(m.win)
            if wp != mp and not wp.startswith(mp + "."):
                m.close()

        def any_close(e=None):
            m = cls.current
            if m and time.time() - m.t0 > 0.05:
                m.close()
        # one per button: CustomTkinter already has an app-wide <Button-1> hook, and Tk only runs the most
        # specific match, so a generic <ButtonPress> never saw left clicks
        for seq in ("<Button-1>", "<Button-2>", "<Button-3>"):
            root.bind_all(seq, outside, add="+")
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<KeyPress-Escape>"):
            root.bind_all(seq, any_close, add="+")
        root.bind("<Configure>", lambda e: any_close() if e.widget is root else None, add="+")
        root.bind("<Unmap>", lambda e: any_close() if e.widget is root else None, add="+")
        root.bind("<FocusOut>", lambda e: root.after(120, cls._app_lost_focus), add="+")

    @classmethod
    def _app_lost_focus(cls):
        m = cls.current
        if not m:
            return
        try:
            if m.win.focus_displayof() is None and time.time() - m.t0 > 0.3:   # another program is in front
                m.close()
        except (tk.TclError, KeyError):
            pass

    _card = staticmethod(round_card)

    def _row_at(self, y):
        for i, (lb, fn, y0, y1) in enumerate(self.rows):
            if lb != "-" and y0 <= y < y1:
                return i
        return None

    def _hover(self, i):
        self.sel = i
        if i is None:
            self.c.coords(self.hl, -999, 0)
            return
        y0 = self.rows[i][2]
        self.c.coords(self.hl, self.pad, y0 + int(2 * self.app.sc))
        self.c.tag_raise(self.hl, self.bg_item)

    def _motion(self, e):
        i = self._row_at(e.y)
        if i != self.sel:
            self._hover(i)

    def _step(self, d):
        idx = [i for i, r in enumerate(self.rows) if r[0] != "-"]
        if not idx:
            return
        cur = idx.index(self.sel) if self.sel in idx else (-1 if d > 0 else len(idx))
        self._hover(idx[(cur + d) % len(idx)])

    def _click(self, e):
        if 0 <= e.x < self.W and 0 <= e.y < self.H:
            self._fire(self._row_at(e.y))

    def _fire(self, i):
        if i is None:
            return
        fn = self.rows[i][1]
        self.close()
        if fn:
            self.app.root.after(1, fn)

    def close(self):
        if PopMenu.current is self:
            PopMenu.current = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass


class Toast:
    """Message bubble at the bottom of the main area: a rounded card in its own see-through-cornered window
    (a rounded label drawn on the page left dark corners over lighter content)."""

    def __init__(self, app):
        self.app, self.win, self.action, self._job = app, None, None, None
        r = app.root
        r.bind("<Configure>", lambda e: self._place() if e.widget is r else None, add="+")
        r.bind("<Unmap>", lambda e: self.hide() if e.widget is r else None, add="+")

    def show(self, text, ms=3200, action=None):
        app, sc = self.app, self.app.sc
        self.hide()
        try:
            if app.root.state() in ("iconic", "withdrawn"):
                return
        except tk.TclError:
            return
        self.action = action
        w, key = popup_window(app.root, topmost=False)
        self.win = w
        f = (FONT, -int(14 * sc))
        maxw = max(int(240 * sc), min(int(680 * sc), app.main.winfo_width() - int(120 * sc)))
        c = tk.Canvas(w, bg=key, highlightthickness=0, bd=0, cursor="hand2" if action else "")
        c.pack()
        t = c.create_text(0, 0, text=text, fill=T["fg"], font=f, width=maxw, justify="center", anchor="nw")
        x0, y0, x1, y1 = c.bbox(t)
        px, py = int(22 * sc), int(12 * sc)
        W, H = (x1 - x0) + px * 2, max(int(42 * sc), (y1 - y0) + py * 2)
        c.configure(width=W, height=H)
        self._img = ImageTk.PhotoImage(round_card(W, H, min(int(16 * sc), H // 2), T["card2"],
                                                  mix(T["card2"], T["fg"], .12), key))
        bg = c.create_image(0, 0, image=self._img, anchor="nw")
        c.tag_lower(bg)
        c.coords(t, (W - (x1 - x0)) // 2, (H - (y1 - y0)) // 2)
        if action:
            c.bind("<Button-1>", lambda e: (self.hide(), action()))
        else:
            c.bind("<Button-1>", lambda e: self.hide())
        self.W, self.H = W, H
        self._place()
        w.deiconify()
        fade_in(w)
        self._job = app.root.after(ms, self.hide)

    def _place(self):
        if not self.win:
            return
        try:
            m = self.app.main
            x = m.winfo_rootx() + (m.winfo_width() - self.W) // 2
            y = m.winfo_rooty() + m.winfo_height() - self.H - int(16 * self.app.sc)
            self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
            self.win.lift()
        except tk.TclError:
            pass

    def hide(self):
        if self._job:
            try:
                self.app.root.after_cancel(self._job)
            except (tk.TclError, ValueError):
                pass
            self._job = None
        if self.win:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None


class Dialog:
    """Small question box in Audex's style (replaces the plain system / CustomTkinter dialogs): a title,
    a message, an optional text field and buttons. Enter = OK, Esc = cancel. Blocks like a normal dialog."""

    def __init__(self, app, title, message="", entry=False, ok="OK", cancel="Cancel", danger=False,
                 initial="", placeholder=""):
        self.app, self.result = app, None
        root, sc = app.root, app.sc
        w, key = popup_window(root, topmost=False)
        self.win = w
        W = int(420 * sc)
        card = ctk.CTkFrame(w, fg_color=T["card"], bg_color=key, corner_radius=int(18 * sc), border_width=1,
                            border_color=mix(T["card"], T["fg"], .14), width=W)
        card.pack(fill="both", expand=True)
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=int(22 * sc), pady=(int(20 * sc), int(18 * sc)))
        ctk.CTkLabel(inner, text=title, font=ctk.CTkFont(family=HEAD, size=17, weight="bold"),
                     text_color=T["fg"], anchor="w", justify="left").pack(anchor="w", fill="x")
        if message:
            ctk.CTkLabel(inner, text=message, font=app.f_body, text_color=T["dim"], anchor="w", justify="left",
                         wraplength=W - int(50 * sc)).pack(anchor="w", fill="x", pady=(6, 0))
        self.ent = None
        if entry:
            self.ent = ctk.CTkEntry(inner, height=40, corner_radius=12, border_width=1,
                                    border_color=mix(T["card2"], T["accent"], .35), fg_color=T["card2"],
                                    text_color=T["fg"], placeholder_text=placeholder or None,
                                    placeholder_text_color=T["faint"], font=app.f_body, width=W - int(46 * sc))
            self.ent.pack(fill="x", pady=(14, 0))
            if initial:
                self.ent.insert(0, initial)
        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x", pady=(18, 0))
        red = "#e5484d"
        okb = ctk.CTkButton(row, text=ok, command=self._ok, height=38, corner_radius=19, width=96,
                            font=app.f_bold, fg_color=red if danger else T["accent"],
                            hover_color=mix(red if danger else T["accent"], T["fg"], .18),
                            text_color="#ffffff" if danger else T["on_accent"])
        okb.pack(side="right")
        if cancel:
            app.pill(row, cancel, self._cancel).pack(side="right", padx=(0, 8))
        w.bind("<Return>", lambda e: self._ok())
        w.bind("<KP_Enter>", lambda e: self._ok())
        w.bind("<Escape>", lambda e: self._cancel())
        w.update_idletasks()
        Wd, Hd = w.winfo_reqwidth(), w.winfo_reqheight()
        try:
            x = root.winfo_rootx() + (root.winfo_width() - Wd) // 2
            y = root.winfo_rooty() + max(40, (root.winfo_height() - Hd) // 2 - int(40 * sc))
        except tk.TclError:
            x = y = 200
        w.geometry(f"+{x}+{y}")
        w.deiconify()
        fade_in(w)
        w.lift()
        try:
            w.grab_set()
        except tk.TclError:
            pass
        take_focus(w, self.ent or okb)

    def _ok(self):
        self.result = (self.ent.get() if self.ent else True)
        self._close()

    def _cancel(self):
        self.result = None
        self._close()

    def _close(self):
        try:
            self.win.grab_release()
            self.win.destroy()
        except tk.TclError:
            pass

    def wait(self):
        try:
            self.app.root.wait_window(self.win)
        except tk.TclError:
            pass
        return self.result


class Dropdown(ctk.CTkButton):
    """A pill showing the chosen value; clicking it opens an Audex menu (CTkOptionMenu opened the plain system
    menu). Same get / set / configure(values=) as the option menu it replaces."""

    def __init__(self, master, app, values, command=None, width=160, height=36, font=None):
        self._app, self._values, self._cmd, self._value = app, list(values), command, (values[0] if values else "")
        super().__init__(master, text="", command=self._open, width=width, height=height, corner_radius=height // 2,
                         font=font or app.f_body, fg_color=T["card2"], hover_color=T["hover"], text_color=T["fg"],
                         border_width=1, border_color=mix(T["card2"], T["fg"], .08), anchor="w",
                         image=app.icon("down", T["dim"], 14), compound="right")
        self._show()

    def _show(self):
        super().configure(text=short(self._value, 22) + "  ")

    def _open(self):
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 4
        PopMenu(self._app, [(v, (lambda v=v: self._pick(v))) for v in self._values], x, y, checked=self._value,
                icons=False, min_width=max(150, int(self.winfo_width() / self._app.sc)))

    def _pick(self, v):
        self.set(v)
        if self._cmd:
            self._cmd(v)

    def get(self):
        return self._value

    def set(self, v):
        self._value = v
        self._show()

    def configure(self, require_redraw=False, **kw):
        if "values" in kw:
            self._values = list(kw.pop("values"))
        if kw:
            super().configure(require_redraw=require_redraw, **kw)


class Segmented(ctk.CTkSegmentedButton):
    """Segmented control whose selected segment uses the theme's on-accent text colour (plain fg text was
    unreadable on the accent in light / mono themes)."""

    def _select_button_by_value(self, value):
        super()._select_button_by_value(value)
        b = self._buttons_dict.get(value)
        if b is not None:
            b.configure(text_color=T["on_accent"])

    def _unselect_button_by_value(self, value):
        super()._unselect_button_by_value(value)
        b = self._buttons_dict.get(value)
        if b is not None:
            b.configure(text_color=T["fg"])


class Ghost(threading.Thread):
    """Crossfade helper: a second mpv that takes over the *end* of the song that's finishing and fades it out,
    while the main player starts the next song. It loads the stream paused exactly at the hand-over point,
    so the switch is seamless; then `go()` unpauses it and the fade runs here, on its own thread."""

    def __init__(self, url, ua, at, volume, seconds, af):
        super().__init__(daemon=True)
        self.url, self.ua, self.at, self.vol, self.secs, self.af = url, ua, at, volume, seconds, af
        self.ready = threading.Event()
        self.started = threading.Event()
        self.dead = False
        self.mpv = None

    def run(self):
        try:
            m = self.mpv = MPV(name="-xf", volume=self.vol)
            m.request("set_property", "pause", True)
            if self.af:
                m.request("set_property", "af", self.af)
            opts = f"start={self.at:.2f}" + (f",user-agent=%{len(self.ua.encode())}%{self.ua}" if self.ua else "")
            m.request("loadfile", self.url, "replace", -1, opts)
            if m.last_error != "success":
                m.request("set_property", "start", f"{self.at:.2f}")
                m.request("loadfile", self.url, "replace")
            t0 = time.time()
            while not self.dead and time.time() - t0 < 15:
                p = m.get("time-pos")
                if p is not None and abs(p - self.at) < 1.0 and not m.get("seeking"):
                    self.ready.set()
                    break
                time.sleep(0.05)
            if not self.ready.is_set():
                return
            while not self.dead and not self.started.wait(0.05):
                pass
            if self.dead:
                return
            m.request("set_property", "pause", False)
            t0 = time.time()
            while not self.dead:
                k = (time.time() - t0) / max(0.5, self.secs)
                if k >= 1:
                    break
                m.request("set_property", "volume", round(self.vol * math.cos(k * math.pi / 2), 1))
                time.sleep(0.05)
        except Exception as e:
            log(f"crossfade helper failed: {e!r}")
        finally:
            self.dead = True
            try:
                if self.mpv:
                    self.mpv.quit()
            except Exception:
                pass

    def go(self):
        self.started.set()

    def stop(self):
        self.dead = True


class Resolver:
    """Finds direct audio-stream URLs ahead of time. Uses yt-dlp *inside* the app (3 warm workers, no process
    start-up per song, player code cached in memory), falling back to yt-dlp.exe if that ever fails.
    Priorities: 0 = the song you just clicked, 1 = next in queue, 2 = songs under the mouse."""

    def __init__(self):
        self.exe = find_exe("yt-dlp")
        self.cache = {}
        self.waiting = {}
        self.lock = threading.Lock()
        self.q = queue.PriorityQueue()
        self.seq = 0
        self.running = set()
        self.lib = True
        self.lib_fails = 0
        self.hover_pending = 0
        self.errors = {}
        for _ in range(3):
            threading.Thread(target=self._worker, daemon=True).start()

    def available(self):
        return bool(self.lib or self.exe)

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

    def resolve(self, vid, cb=None, prio=1):
        if not vid:
            return
        hit = self.get(vid)
        if hit:
            if cb:
                cb(hit)
            return
        with self.lock:
            if prio >= 2:
                if vid in self.waiting or self.hover_pending >= 3:
                    return
                self.hover_pending += 1
            new = vid not in self.waiting
            self.waiting.setdefault(vid, [])
            if cb:
                self.waiting[vid].append(cb)
            self.seq += 1
            if new or prio == 0:
                self.q.put((prio, self.seq, vid))

    @staticmethod
    def needs_account(err):
        """Errors that signing in can fix. Anything else is not retried with the account: with cookies
        attached YouTube wants an extra token yt-dlp can't make, and returns no audio at all."""
        e = (err or "").lower()
        return any(x in e for x in ("sign in", "not a bot", "confirm you", "age-restricted", "age restricted",
                                    "inappropriate", "members", "private video", "premium", "login", "log in"))

    def _lib(self, ydls, vid, ck):
        import yt_dlp
        ydl = ydls.get(ck)
        if ydl is None:
            opts = {
                "quiet": True, "no_warnings": True, "noprogress": True, "logger": _QuietLog(),
                "format": "bestaudio/best", "noplaylist": True, "skip_download": True,
                "socket_timeout": 12, "cachedir": os.path.join(DATA_DIR, "ytdlp-cache"),
                "extractor_args": {"youtube": {"skip": ["hls", "dash", "translated_subs"]}}}
            if ck:
                opts["cookiefile"] = ck
            ydl = ydls[ck] = yt_dlp.YoutubeDL(opts)
        try:
            d = ydl.extract_info(f"https://music.youtube.com/watch?v={vid}", download=False,
                                 ie_key="Youtube")   # skip testing the link against ~1900 other sites (that froze the UI)
            return self._pack(d), None
        except Exception as e:
            log(f"resolve {vid} (built-in{', account' if ck else ''}) failed: {str(e)[-300:]}")
            return None, str(e)

    def _worker(self):
        ydls = {}   # one YoutubeDL per cookie file (None = anonymous)
        while True:
            prio, _, vid = self.q.get()
            with self.lock:
                if prio >= 2:
                    self.hover_pending = max(0, self.hover_pending - 1)
                if vid in self.running or vid not in self.waiting:
                    continue
                self.running.add(vid)
            t0 = time.time()
            res, how = None, ""
            ck = cookie_file()
            if self.lib:
                try:
                    res, err = self._lib(ydls, vid, None)
                    if not res and ck and self.needs_account(err):
                        res, err = self._lib(ydls, vid, ck)
                    if res:
                        how = "lib"
                        self.lib_fails = 0
                    else:
                        self.errors[vid] = err or "no stream"
                except Exception as e:
                    self.errors[vid] = str(e)
                    log(f"resolve {vid} (built-in) error: {e!r}")
            if not res and self.exe:
                res, how = self._run_exe(vid, None), "exe"
                if not res and ck and self.needs_account(self.errors.get(vid)):
                    res = self._run_exe(vid, ck)
                if res and self.lib:
                    # yt-dlp.exe (kept up to date) worked where the built-in copy failed: it's probably outdated
                    self.lib_fails += 1
                    if self.lib_fails >= 2:
                        self.lib = False
                        log("built-in yt-dlp looks outdated, using yt-dlp.exe from now on")
            if res:
                self.errors.pop(vid, None)
                log(f"resolved {vid} in {time.time() - t0:.1f}s ({how}, p{prio})")
            with self.lock:
                self.running.discard(vid)
                if res:
                    self.cache[vid] = res
                    while len(self.cache) > 120:
                        self.cache.pop(next(iter(self.cache)))
                cbs = self.waiting.pop(vid, [])
            for cb in cbs:
                try:
                    cb(res)
                except Exception:
                    log("resolver callback failed\n" + traceback.format_exc())

    @staticmethod
    def _pack(d):
        url = d.get("url") if d else None
        if not url:
            return None
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        try:
            exp = int((q.get("expire") or ["0"])[0]) or time.time() + 3600
        except ValueError:
            exp = time.time() + 3600
        return url, (d.get("http_headers") or {}).get("User-Agent", ""), exp

    def _run_exe(self, vid, ck=None):
        try:
            r = subprocess.run([self.exe, "-J", "--no-playlist", "--no-warnings", "-f", "bestaudio/best",
                                "--extractor-args", "youtube:skip=hls,dash,translated_subs"]
                               + (["--cookies", ck] if ck else [])
                               + ["--", f"https://music.youtube.com/watch?v={vid}"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
                               creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
            if r.returncode == 0:
                return self._pack(json.loads(r.stdout))
            self.errors[vid] = r.stderr.strip()[-600:]
            log(f"resolve {vid} failed: {r.stderr.strip()[-300:]}")
        except Exception as e:
            self.errors[vid] = repr(e)
            log(f"resolve {vid} error: {e!r}")
        return None


# ---------------------------------------------------------------- Wrapped (listening stats)
PLAYS_FILE = os.path.join(DATA_DIR, "plays.jsonl")
_plays_lock = threading.Lock()


def log_play(t, started, secs):
    """One listen (30 s or more) of a song, appended to plays.jsonl."""
    row = {"t": int(started), "s": int(secs), "id": t.get("id"), "title": t.get("title"), "artist": t.get("artist"),
           "thumb": t.get("thumb")}
    with _plays_lock:
        try:
            with open(PLAYS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError as e:
            log(f"couldn't save a play: {e!r}")


def load_plays():
    out = []
    with _plays_lock:
        try:
            with open(PLAYS_FILE, encoding="utf-8") as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
    return out


def wrapped_stats(plays, period, now=None):
    """Top songs / artists / minutes for 'month', 'year' or 'all'."""
    now = time.localtime(now or time.time())
    if period == "month":
        keep = [p for p in plays if time.localtime(p["t"])[:2] == now[:2]]
        label = time.strftime("%B %Y", now)
    elif period == "year":
        keep = [p for p in plays if time.localtime(p["t"])[0] == now[0]]
        label = str(now[0])
    else:
        keep, label = list(plays), "All time"
    songs, artists, days, hours = {}, {}, {}, [0] * 24
    for p in keep:
        sec = p.get("s") or 0
        e = songs.setdefault(p["id"], {"id": p["id"], "title": p.get("title"), "artist": p.get("artist"),
                                       "thumb": p.get("thumb"), "n": 0, "s": 0})
        e["n"] += 1
        e["s"] += sec
        a = (p.get("artist") or "").split(",")[0].strip()
        if a:
            artists[a] = artists.get(a, 0) + sec
        lt = time.localtime(p["t"])
        day = time.strftime("%Y-%m-%d", lt)
        days[day] = days.get(day, 0) + sec
        hours[lt.tm_hour] += sec
    streak = best = 0
    prev = None
    for d in sorted(days):
        cur = time.mktime(time.strptime(d, "%Y-%m-%d"))
        streak = streak + 1 if prev and round((cur - prev) / 86400) == 1 else 1
        best, prev = max(best, streak), cur
    peak = max(range(24), key=lambda h: hours[h]) if keep else 12
    vibe = ("Night owl" if peak >= 22 or peak < 5 else "Early bird" if peak < 10 else
            "Daytime listener" if peak < 17 else "Evening viber")
    top_day = max(days, key=days.get) if days else None
    return {"label": label, "period": period, "minutes": int(sum(p.get("s") or 0 for p in keep) / 60),
            "plays": len(keep), "songs": sorted(songs.values(), key=lambda e: (-e["n"], -e["s"]))[:5],
            "n_songs": len(songs), "artists": sorted(artists.items(), key=lambda kv: -kv[1])[:5],
            "n_artists": len(artists), "streak": best, "vibe": vibe, "peak": peak,
            "top_day": time.strftime("%a %d %b", time.strptime(top_day, "%Y-%m-%d")) if top_day else None}


def pil_font(size, bold=False):
    names = (["bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]) + \
        (["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf"])
    dirs = [os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"), "/usr/share/fonts/truetype/dejavu",
            "/Library/Fonts", "/System/Library/Fonts/Supplemental"]
    for n in names:
        for d in dirs:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                try:
                    f = ImageFont.truetype(p, size)
                    if n == "bahnschrift.ttf":
                        try:
                            f.set_variation_by_name("Bold")
                        except Exception:
                            pass
                    return f
                except OSError:
                    pass
    return ImageFont.load_default()


def render_wrapped(st, covers, c1, c2, W=1080, H=1920):
    """The shareable Wrapped card, story-sized (9:16) for Instagram / Discord / TikTok."""
    big = gradient(W * 2, H * 2, mix("#05060b", c1, .6), mix("#05060b", c2, .62)).rotate(
        -35, resample=Image.BICUBIC)
    im = big.crop((W // 2, H // 2, W // 2 + W, H // 2 + H)).convert("RGBA")
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse([W * .4, -H * .12, W * 1.35, H * .32], fill=150)
    im = Image.composite(Image.new("RGBA", (W, H), mix(c1, "#ffffff", .25)), im,
                         glow.filter(ImageFilter.GaussianBlur(170)))
    fade = Image.new("L", (1, 256))
    fade.putdata([int(min(1, max(0, (i / 255 - .22) / .5)) * 150) for i in range(256)])
    im = Image.composite(Image.new("RGBA", (W, H), (5, 6, 11, 255)), im, fade.resize((W, H)))
    d = ImageDraw.Draw(im)
    white, soft = (255, 255, 255, 255), (255, 255, 255, 185)
    M = 84
    im.alpha_composite(mark_image(100, weight=1.2), (M - 6, 92))
    d.text((M + 122, 100), "AUDEX WRAPPED", font=pil_font(46, True), fill=white)
    d.text((M + 122, 156), st["label"], font=pil_font(34), fill=soft)

    def fit(text, font, width):
        text = text or ""
        while text and d.textlength(text, font=font) > width:
            text = text[:-2] + "\u2026" if len(text) > 2 else ""
        return text
    if not st["plays"]:
        d.text((M, 420), "Nothing here yet", font=pil_font(96, True), fill=white)
        d.text((M, 560), "Listen to some music and come back:\nyour top songs and artists show up here.",
               font=pil_font(40), fill=soft, spacing=14)
        return im.convert("RGB")
    d.text((M - 6, 300), f"{st['minutes']:,}", font=pil_font(200, True), fill=white)
    d.text((M, 530), "minutes of music", font=pil_font(46, True), fill=soft)
    y = 660
    d.text((M, y), "TOP SONGS", font=pil_font(32, True), fill=soft)
    y += 62
    tf, af = pil_font(40, True), pil_font(31)
    for i, e in enumerate(st["songs"]):
        cv = covers.get(e["id"])
        if cv is not None:
            im.alpha_composite(rounded(cv.convert("RGB").resize((104, 104), Image.LANCZOS), 16), (M, y))
        else:
            d.rounded_rectangle([M, y, M + 104, y + 104], radius=16, fill=(255, 255, 255, 40))
        d.text((M + 132, y + 10), fit(f"{i + 1}. {e['title']}", tf, W - M * 2 - 250), font=tf, fill=white)
        d.text((M + 132, y + 60), fit(e.get("artist") or "", af, W - M * 2 - 250), font=af, fill=soft)
        d.text((W - M, y + 34), f"{e['n']}\u00d7", font=pil_font(36, True), fill=soft, anchor="ra")
        y += 128
    y += 46
    col2 = W // 2 + 30
    d.text((M, y), "TOP ARTISTS", font=pil_font(32, True), fill=soft)
    d.text((col2, y), "YOUR STATS", font=pil_font(32, True), fill=soft)
    y0 = y + 62
    for i, (a, sec) in enumerate(st["artists"]):
        d.text((M, y0 + i * 58), fit(f"{i + 1}. {a}", pil_font(36, True), col2 - M - 40), font=pil_font(36, True),
               fill=white)
    rows = [("Songs", f"{st['n_songs']:,}"), ("Artists", f"{st['n_artists']:,}"),
            ("Best streak", f"{st['streak']} day{'s' if st['streak'] != 1 else ''}"), ("Vibe", st["vibe"])]
    if st.get("top_day"):
        rows.append(("Top day", st["top_day"]))
    for i, (k, v) in enumerate(rows):
        d.text((col2, y0 + i * 58 + 3), k, font=pil_font(31), fill=soft)
        d.text((W - M, y0 + i * 58), v, font=pil_font(34, True), fill=white, anchor="ra")
    d.text((W // 2, H - 84), "made with Audex  \u00b7  github.com/" + GITHUB_REPO, font=pil_font(28), fill=soft,
           anchor="ma")
    return im.convert("RGB")


# ---------------------------------------------------------------- listen together
RELAY = "https://ntfy.sh"   # free, open-source pub/sub relay over plain HTTPS (no account, works behind any router)
ROOM_CHARS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def new_room_code():
    c = "".join(random.SystemRandom().choice(ROOM_CHARS) for _ in range(8))
    return c[:4] + "-" + c[4:]


def clean_room_code(text):
    c = re.sub(r"[^A-Za-z0-9]", "", (text or "").upper().split("AUDEX")[-1])
    return (c[:4] + "-" + c[4:8]) if len(c) >= 8 else None


class Room:
    """A listen-together room: everyone in it gets everyone else's messages (small JSON dicts).
    Messages go through the relay under a topic made from the room code; `on_msg` runs on a worker thread."""

    def __init__(self, code, on_msg, on_state=None):
        self.code = code
        self.topic = "audex-lt-" + code.replace("-", "").lower()
        self.me = uuid.uuid4().hex[:10]
        self.on_msg, self.on_state = on_msg, on_state
        self.open = True
        self.sendq = queue.Queue()
        self.http = requests.Session()   # one kept-open connection: each message goes out without a new handshake
        self.connected = threading.Event()   # nothing is sent before we're listening, or replies would be missed
        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._sender, daemon=True).start()

    def send(self, **msg):
        if self.open:
            msg["from"] = self.me
            self.sendq.put(msg)

    def close(self):
        self.open = False
        self.sendq.put(None)

    def _sender(self):
        self.connected.wait(30)
        while True:
            msg = self.sendq.get()
            if msg is None:
                return
            if msg.get("t") == "state":   # several updates queued up: only the newest one matters
                try:
                    while True:
                        nxt = self.sendq.get_nowait()
                        if nxt is None:
                            self.sendq.put(None)
                            break
                        if nxt.get("t") != "state":
                            self.sendq.put(nxt)
                            break
                        msg = nxt
                except queue.Empty:
                    pass
            for attempt in range(3):
                try:
                    r = self.http.post(f"{RELAY}/{self.topic}", data=json.dumps(msg, separators=(",", ":")).encode(),
                                       timeout=10, headers={"User-Agent": f"{APP}/{BUILD}"})
                    if r.status_code < 400:
                        break
                    log(f"together: relay answered {r.status_code}")
                except Exception as e:
                    log(f"together: send failed: {e!r}")
                time.sleep(1 + attempt * 2)

    def _listen(self):
        last, fails = None, 0
        while self.open:
            try:
                url = f"{RELAY}/{self.topic}/json" + (f"?since={last}" if last else "")
                with requests.get(url, stream=True, timeout=(10, 100), headers={"User-Agent": f"{APP}/{BUILD}"}) as r:
                    r.raise_for_status()
                    if self.connected.is_set() and self.on_state:
                        self.on_state(True)
                    self.connected.set()
                    fails = 0
                    for line in r.iter_lines(chunk_size=1):   # hand each message over the moment it arrives
                        if not self.open:
                            return
                        if not line:
                            continue
                        ev = json.loads(line)
                        if ev.get("event") != "message":
                            continue
                        last = ev.get("id") or last
                        try:
                            msg = json.loads(ev.get("message") or "{}")
                        except ValueError:
                            continue
                        if isinstance(msg, dict) and msg.get("from") != self.me:
                            msg["_rx"] = time.time()
                            self.on_msg(msg)
            except Exception as e:
                if not self.open:
                    return
                fails += 1
                log(f"together: connection lost ({e!r}), reconnecting")
                if self.on_state and fails == 2:
                    self.on_state(False)
                time.sleep(min(15, 2 * fails))


# ---------------------------------------------------------------- Spotify import / sync
SPOTIFY_RE = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?|spotify:)(playlist|album|track)[/:]([A-Za-z0-9]{10,32})")
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")


def spotify_link(text):
    m = SPOTIFY_RE.search(text or "")
    return (m.group(1), m.group(2)) if m else None


def _find_key(o, key):
    if isinstance(o, dict):
        if key in o:
            return o
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def spotify_tracks(kind, sid):
    """Name + songs of a public Spotify playlist / album / track, read from Spotify's embed player page (no
    Spotify account or API key needed). Returns (name, [{"key", "title", "artist", "ms"}])."""
    r = requests.get(f"https://open.spotify.com/embed/{kind}/{sid}", timeout=20,
                     headers={"User-Agent": BROWSER_UA, "Accept-Language": "en"})
    r.raise_for_status()
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', r.text, re.S)
    if not m:
        raise RuntimeError("Spotify's page changed (no data found)")
    data = json.loads(m.group(1))
    ent = _find_key(data, "trackList") or (_find_key(data, "entity") or {}).get("entity") or {}
    name = ent.get("name") or ent.get("title") or "Spotify " + kind
    rows = ent.get("trackList") or ([ent] if kind == "track" else [])
    out = []
    for t in rows:
        title = t.get("title") or t.get("name") or ""
        artist = t.get("subtitle") or ", ".join(a.get("name", "") for a in t.get("artists") or [] if isinstance(a, dict))
        if title:
            out.append({"key": t.get("uri") or f"{title}|{artist}", "title": title,
                        "artist": re.sub(r"\s+", " ", artist).strip(), "ms": t.get("duration") or 0})
    if not out:
        raise RuntimeError("no songs found (is the playlist public?)")
    return name, out


def _norm(t):
    t = re.sub(r"\(.*?\)|\[.*?\]|- .*remaster.*|feat\..*", "", (t or "").lower())
    return re.sub(r"[^a-z0-9\u00c0-\uffff]+", " ", t).strip()


def match_on_youtube(yt, st):
    """Best YouTube Music song for a Spotify track: same title and artist, length within a few seconds."""
    q = f"{st['title']} {st['artist'].split(',')[0]}"
    try:
        res = yt.search(q, filter="songs", limit=5) or []
    except Exception:
        return None
    cands = [t for t in (track_from(r) for r in res[:5]) if t]
    if not cands:
        return None
    want_t, want_a, want_s = _norm(st["title"]), _norm(st["artist"].split(",")[0]), (st.get("ms") or 0) / 1000

    def score(t):
        sc = 0.0
        nt = _norm(t["title"])
        if nt == want_t:
            sc += 3
        elif want_t and (want_t in nt or nt in want_t):
            sc += 1.5
        if want_a and want_a in _norm(t["artist"]):
            sc += 2
        d = _secs(t.get("dur"))
        if want_s and d:
            sc += max(0.0, 2 - abs(d - want_s) / 4)
        return sc
    best = max(cands, key=score)
    return best if score(best) >= 2 else None


# ---------------------------------------------------------------- sign-in windows (Google / Spotify)
WEB_PROFILE = os.path.join(DATA_DIR, "web-profile")   # the sign-in windows remember you, like a browser does
SPOTIFY_FILE = os.path.join(DATA_DIR, "spotify.json")
GOOGLE_SIGNIN = ("https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true&hl=en"
                 "&continue=https%3A%2F%2Fmusic.youtube.com%2F")
SPOTIFY_SIGNIN = "https://accounts.spotify.com/en/login?continue=https%3A%2F%2Fopen.spotify.com%2F"

# Spotify's web player sends its access token with every request it makes: note it when it does.
SPOTIFY_HOOK = r"""
(function () {
  if (window.__audexHook) return;
  window.__audexHook = true;
  function seen(v) {
    try {
      if (v && /^Bearer\s+\S{40,}/.test(v) && window.pywebview && window.pywebview.api)
        window.pywebview.api.token(v.replace(/^Bearer\s+/, ''));
    } catch (e) {}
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
    try {
      if (init && init.headers) fromHeaders(init.headers);
      if (input && input.headers) fromHeaders(input.headers);
    } catch (e) {}
    var p = f.apply(this, arguments);
    try {
      var url = (input && input.url) || String(input);
      if (/\/api\/token/.test(url)) p.then(function (r) { return r.clone().json(); })
        .then(function (j) { if (j && j.accessToken) seen('Bearer ' + j.accessToken); }).catch(function () {});
    } catch (e) {}
    return p;
  };
  var sh = XMLHttpRequest.prototype.setRequestHeader;
  XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
    if (/^authorization$/i.test(k)) seen(v);
    return sh.apply(this, arguments);
  };
})();
"""
SPOTIFY_POKE = r"""
(function () {
  var paths = ['/collection/tracks', '/search', '/collection/playlists', '/'];
  var p = paths[(window.__audexPoke = ((window.__audexPoke || 0) + 1)) % paths.length];
  try { history.pushState({}, '', p); window.dispatchEvent(new PopStateEvent('popstate', {state: {}})); } catch (e) {}
})();
"""


def signin_main(argv):
    """Runs in its own Audex process (the browser window needs the main thread): opens Google's or Spotify's
    own sign-in page, waits until you're signed in, writes what Audex needs to `out` and closes."""
    kind, out = argv[0], argv[1]
    hidden = "--hidden" in argv
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass
    result = {}
    try:
        import webview
    except Exception as e:
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"error": f"no browser component ({e})"}, f)
        return 2
    done = threading.Event()

    class Api:
        def token(self, tok):
            if tok and not result.get("token"):
                result["token"] = str(tok)
                result["expires"] = time.time() + 50 * 60   # web player tokens last an hour
                done.set()
            return True

    if kind == "google":
        title, url = "Sign in with Google · Audex", GOOGLE_SIGNIN
    else:
        title, url = "Sign in to Spotify · Audex", ("https://open.spotify.com/" if hidden else SPOTIFY_SIGNIN)
    win = webview.create_window(title, url, width=520, height=760, js_api=Api(), hidden=hidden,
                                background_color="#101010", text_select=True)

    def watch():
        deadline = time.time() + (45 if hidden else 1800)
        pokes = 0
        hooked = None
        while time.time() < deadline and not done.is_set():
            time.sleep(0.8)
            try:
                cur = win.get_current_url() or ""
            except Exception:
                break   # the window was closed
            try:
                if kind == "google":
                    if cur.startswith("https://music.youtube.com"):
                        jar = {}
                        for c in win.get_cookies() or []:
                            for k, m in c.items():
                                dom = (m["domain"] or "").lstrip(".")
                                if dom.endswith("youtube.com") and k not in jar:
                                    jar[k] = m.value
                        if "SAPISID" in jar or "__Secure-3PAPISID" in jar:
                            result["cookie"] = "; ".join(f"{k}={v}" for k, v in jar.items())
                            done.set()
                elif cur.startswith("https://open.spotify.com"):
                    if hooked != cur:
                        hooked = cur
                        win.evaluate_js(SPOTIFY_HOOK)
                    pokes += 1
                    if pokes % 3 == 0:
                        win.evaluate_js(SPOTIFY_HOOK + SPOTIFY_POKE)
            except Exception as e:
                log(f"sign-in window: {e!r}")
        if not done.is_set() and hidden:
            result["error"] = "not signed in"
        try:
            with open(out, "w", encoding="utf-8") as f:
                json.dump(result, f)
        except OSError:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    os.makedirs(WEB_PROFILE, exist_ok=True)
    webview.start(watch, private_mode=False, storage_path=WEB_PROFILE)
    if not os.path.exists(out):
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f)
    return 0


def run_signin(kind, hidden=False):
    """Open a sign-in window (in a helper process) and wait for it. Returns its result dict; {} if it was
    closed before signing in. Call from a worker thread."""
    fd, out = tempfile.mkstemp(prefix="audex-signin-", suffix=".json")
    os.close(fd)
    os.remove(out)
    cmd = ([sys.executable] if FROZEN else [sys.executable, os.path.abspath(__file__)]) + ["--signin", kind, out]
    if hidden:
        cmd.append("--hidden")
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.wait(timeout=60 if hidden else 1900)
    except subprocess.TimeoutExpired:
        p.kill()
    except OSError as e:
        raise RuntimeError(f"couldn't open the sign-in window ({e})")
    try:
        with open(out, encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        r = {}
    finally:
        try:
            os.remove(out)
        except OSError:
            pass
    if r.get("error") and not hidden:
        raise RuntimeError(r["error"])
    return r


class SpotifyAccount:
    """The signed-in Spotify account: a web player token, renewed quietly in the background when it runs out."""

    def __init__(self):
        self.lock = threading.Lock()
        try:
            with open(SPOTIFY_FILE, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    @property
    def signed_in(self):
        return bool(self.data.get("signed_in"))

    @property
    def name(self):
        return self.data.get("name") or "Spotify"

    def _save(self):
        try:
            with open(SPOTIFY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
        except OSError:
            pass

    def set_token(self, tok, expires):
        self.data.update(token=tok, expires=expires, signed_in=True)
        try:
            me = self._get("https://api.spotify.com/v1/me", renew=False)
            self.data["name"] = me.get("display_name") or me.get("id")
        except Exception as e:
            log(f"spotify: /me failed: {e!r}")
        self._save()

    def sign_out(self):
        self.data = {}
        try:
            os.remove(SPOTIFY_FILE)
        except OSError:
            pass

    def token(self, fresh=False):
        with self.lock:
            if not fresh and self.data.get("token") and time.time() < float(self.data.get("expires") or 0):
                return self.data["token"]
            r = run_signin("spotify", hidden=True)   # the saved browser session gets a new token
            if not r.get("token"):
                raise RuntimeError("Spotify sign-in expired: sign in again in Settings")
            self.data.update(token=r["token"], expires=r.get("expires") or time.time() + 2400)
            self._save()
            return self.data["token"]

    def _get(self, url, renew=True, params=None):
        tok = self.data.get("token") if not renew else self.token()
        for attempt in range(3):
            r = requests.get(url, params=params, timeout=20, headers={"Authorization": f"Bearer {tok}",
                                                                      "User-Agent": BROWSER_UA})
            if r.status_code == 401 and renew and attempt == 0:
                tok = self.token(fresh=True)
                continue
            if r.status_code == 429:
                time.sleep(min(10, int(r.headers.get("Retry-After") or 2)))
                continue
            r.raise_for_status()
            return r.json()
        r.raise_for_status()
        return r.json()

    def playlists(self):
        out = [{"kind": "liked", "id": "liked", "name": "Liked Songs", "count": None}]
        url = "https://api.spotify.com/v1/me/playlists"
        params = {"limit": 50}
        while url and len(out) < 500:
            j = self._get(url, params=params)
            params = None
            for p in j.get("items") or []:
                if p and p.get("id"):
                    out.append({"kind": "playlist", "id": p["id"], "name": p.get("name") or "Playlist",
                                "count": (p.get("tracks") or {}).get("total")})
            url = j.get("next")
        return out

    def tracks(self, kind, sid):
        if kind == "liked":
            name, url, params = "Liked Songs", "https://api.spotify.com/v1/me/tracks", {"limit": 50}
        else:
            meta = self._get(f"https://api.spotify.com/v1/playlists/{sid}", params={"fields": "name"})
            name = meta.get("name") or "Playlist"
            url, params = f"https://api.spotify.com/v1/playlists/{sid}/tracks", {"limit": 100}
        out = []
        while url and len(out) < 10000:
            j = self._get(url, params=params)
            params = None
            for it in j.get("items") or []:
                t = (it or {}).get("track") or {}
                if not t.get("name") or t.get("type", "track") != "track":
                    continue
                out.append({"key": t.get("uri") or f"{t['name']}|", "title": t["name"],
                            "artist": ", ".join(a.get("name", "") for a in t.get("artists") or []),
                            "ms": t.get("duration_ms") or 0})
            url = j.get("next")
        return name, out


# ---------------------------------------------------------------- MP3 downloads
def safe_name(text):
    """A file name Windows accepts."""
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", text or "")
    t = re.sub(r"\s+", " ", t).strip().rstrip(". ")
    if t.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | \
            {f"LPT{i}" for i in range(1, 10)}:
        t = "_" + t
    return t[:140] or "song"


def default_download_dir():
    home = os.path.expanduser("~")
    base = os.path.join(home, "Downloads")
    return os.path.join(base if os.path.isdir(base) else home, "Audex")


def open_in_folder(path):
    """Show a file (selected) or a folder in Explorer / the file manager."""
    try:
        if IS_WIN:
            if os.path.isfile(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open",
                              path if os.path.isdir(path) else os.path.dirname(path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log(f"open folder failed: {e!r}")


def id3_tag(title="", artist="", album="", cover=None):
    """An ID3v2.3 tag (title, artist, album, front cover) to put in front of an MP3."""
    def frame(fid, data):
        return fid.encode() + struct.pack(">I", len(data)) + b"\x00\x00" + data
    body = b""
    for fid, val in (("TIT2", title), ("TPE1", artist), ("TALB", album), ("TSSE", "Audex")):
        if val:
            body += frame(fid, b"\x01" + str(val).encode("utf-16"))
    if cover:
        body += frame("APIC", b"\x00image/jpeg\x00\x03\x00" + cover)
    body += b"\x00" * 512   # padding, so tag editors can change it in place
    n = len(body)
    return b"ID3\x03\x00\x00" + bytes(((n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127)) + body


def encode_mp3(src, out, kbps=256):
    """Re-encode any audio file to MP3 with the ffmpeg that's built into mpv (no separate ffmpeg needed)."""
    mpv = find_exe("mpv")
    if not mpv:
        return "mpv was not found"
    try:
        r = subprocess.run([mpv, "--no-config", "--no-terminal", "--no-video", "--audio-display=no", "--ytdl=no",
                            f"--o={out}", "--of=mp3", "--oac=libmp3lame", f"--oacopts=b={kbps * 1000}",
                            "--ocopy-metadata=no", "--ofopts=id3v2_version=0", "--msg-level=all=error", src],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
    except Exception as e:
        return repr(e)
    if r.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 4096:
        return (r.stdout + r.stderr).strip()[-300:] or f"mpv exit code {r.returncode}"
    return None


def cover_jpeg(url):
    """Square 600px JPEG of a thumbnail, for the MP3's cover art."""
    if not url:
        return None
    try:
        r = requests.get(hires(url, 600), timeout=12)
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        w, h = im.size
        if abs(w - h) > 4:   # video thumbnails are 16:9 with bars: keep the middle square
            k = min(w, h)
            im = im.crop(((w - k) // 2, (h - k) // 2, (w - k) // 2 + k, (h - k) // 2 + k))
        im = im.resize((600, 600), Image.LANCZOS) if im.size[0] > 600 else im
        b = io.BytesIO()
        im.save(b, "JPEG", quality=90)
        return b.getvalue()
    except Exception as e:
        log(f"cover art for download failed: {e!r}")
        return None


class Downloader:
    """Saves songs as tagged MP3s, one after another, in the background. `report(event, track, info)` is
    called from the worker thread with: start / progress (0..1) / done (path) / exists (path) / failed (msg)."""

    def __init__(self, report):
        self.report = report
        self.q = queue.Queue()
        self.pending = set()
        self.lock = threading.Lock()
        self.folder = default_download_dir()
        self.total = self.finished = 0
        threading.Thread(target=self._run, daemon=True).start()

    def add(self, tracks):
        n = 0
        with self.lock:
            if not self.pending:
                self.total = self.finished = 0
            for t in tracks:
                if t and t.get("id") and t["id"] not in self.pending:
                    self.pending.add(t["id"])
                    self.q.put(dict(t))
                    n += 1
            self.total += n
        return n

    def target(self, t):
        name = f"{t.get('artist')} - {t.get('title')}" if t.get("artist") else t.get("title")
        return os.path.join(self.folder, safe_name(name) + ".mp3")

    def _run(self):
        while True:
            t = self.q.get()
            try:
                ev, info = self._one(t)
            except Exception as e:
                log("download failed\n" + traceback.format_exc())
                ev, info = "failed", str(e).splitlines()[0][:200] if str(e) else e.__class__.__name__
            with self.lock:
                self.pending.discard(t["id"])
                self.finished += 1
            self.report(ev, t, info)

    def _one(self, t):
        dest = self.target(t)
        if os.path.isfile(dest):
            return "exists", dest
        os.makedirs(self.folder, exist_ok=True)
        self.report("start", t, None)
        tmp = tempfile.mkdtemp(prefix="audex-dl-")
        try:
            src, err = self._fetch(t["id"], tmp)
            if not src:
                return "failed", err or "YouTube didn't send the audio"
            self.report("progress", t, 1.0)
            out = os.path.join(tmp, "out.mp3")
            err = encode_mp3(src, out)
            if err:   # no MP3 encoder: keep the original audio instead of nothing
                log(f"mp3 encode failed ({err}); keeping the original audio")
                dest = os.path.splitext(dest)[0] + os.path.splitext(src)[1]
                shutil.move(src, dest)
                return "done", dest
            tag = id3_tag(t.get("title"), t.get("artist"), t.get("album"), cover_jpeg(t.get("thumb")))
            part = dest + ".part"
            with open(part, "wb") as f, open(out, "rb") as g:
                f.write(tag)
                shutil.copyfileobj(g, f)
            os.replace(part, dest)
            log(f"downloaded {t['id']} -> {dest}")
            return "done", dest
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _fetch(self, vid, tmp):
        """Download the best audio stream (anonymous first, the account only if YouTube asks for it)."""
        url = f"https://music.youtube.com/watch?v={vid}"
        last = [0.0]

        def hook(d):
            if d.get("status") == "downloading":
                tot = d.get("total_bytes") or d.get("total_bytes_estimate")
                if tot and time.time() - last[0] > 0.4:
                    last[0] = time.time()
                    self.report("progress", {"id": vid}, min(0.99, d.get("downloaded_bytes", 0) / tot))

        def found():
            fs = [os.path.join(tmp, f) for f in os.listdir(tmp) if f.startswith("src.") and not f.endswith(".part")]
            return max(fs, key=os.path.getsize) if fs else None

        err = None
        ck = cookie_file()
        try:
            import yt_dlp
            for c in (None, ck):
                if c is not None and not (ck and Resolver.needs_account(err)):
                    break
                opts = {"quiet": True, "no_warnings": True, "noprogress": True, "logger": _QuietLog(),
                        "format": "bestaudio[ext=m4a]/bestaudio/best", "noplaylist": True, "fixup": "never",
                        "outtmpl": os.path.join(tmp, "src.%(ext)s"), "progress_hooks": [hook],
                        "socket_timeout": 15, "retries": 3, "http_chunk_size": 10 * 1024 * 1024,
                        "cachedir": os.path.join(DATA_DIR, "ytdlp-cache"),
                        "extractor_args": {"youtube": {"skip": ["hls", "dash", "translated_subs"]}}}
                if c:
                    opts["cookiefile"] = c
                try:
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        ydl.extract_info(url, download=True, ie_key="Youtube")
                    if found():
                        return found(), None
                except Exception as e:
                    err = str(e)
                    log(f"download {vid} (built-in{', account' if c else ''}) failed: {err[-300:]}")
        except ImportError:
            pass
        exe = find_exe("yt-dlp")
        if exe:
            for c in (None, ck):
                if c is not None and not (ck and Resolver.needs_account(err)):
                    break
                try:
                    r = subprocess.run([exe, "--no-playlist", "--no-warnings", "--no-progress", "-f",
                                        "bestaudio[ext=m4a]/bestaudio/best", "--fixup", "never",
                                        "-o", os.path.join(tmp, "src.%(ext)s")] + (["--cookies", c] if c else [])
                                       + ["--", url], capture_output=True, text=True, encoding="utf-8",
                                       errors="replace", timeout=600,
                                       creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
                    if r.returncode == 0 and found():
                        return found(), None
                    err = r.stderr.strip()[-300:]
                except Exception as e:
                    err = repr(e)
        return None, (err or "").splitlines()[-1][:200] if err else None


def eq_filter(cfg):
    """Sound chain: preamp -> bass shelf -> 10 bands -> treble shelf -> stereo width -> crossfeed
    -> volume leveler -> limiter (catches peaks so boosts never distort)."""
    if not cfg.get("eq_enabled"):
        return ""
    gains = [float(g) for g in cfg.get("eq_gains", [0] * 10)]
    bass, treble = float(cfg.get("eq_bass", 0)), float(cfg.get("eq_treble", 0))
    preamp, width = float(cfg.get("eq_preamp", 0)), float(cfg.get("eq_width", 1.0))
    leveler, crossfeed = bool(cfg.get("eq_leveler")), bool(cfg.get("eq_crossfeed"))
    boost = max(0.0, max(gains), bass + max(0.0, max(gains[:3])) * 0.5, treble)
    parts = []
    pre = preamp - boost * 0.3
    if abs(pre) >= 0.05:
        parts.append(f"volume={pre:.1f}dB")
    if abs(bass) >= 0.05:
        parts.append(f"bass=g={bass:.1f}:f={BASS_F}:width_type=q:w={BASS_Q}")
    parts += [f"equalizer=f={f}:width_type=o:width=1:g={g:.1f}" for f, g in zip(EQ_FREQS, gains) if abs(g) >= 0.05]
    if abs(treble) >= 0.05:
        parts.append(f"treble=g={treble:.1f}:f={TREBLE_F}:width_type=q:w={TREBLE_Q}")
    if abs(width - 1.0) >= 0.02:
        parts.append(f"extrastereo=m={width:.2f}:c=0")
    if crossfeed:
        parts.append("crossfeed=strength=0.35:range=0.5")
    if leveler:
        parts.append("dynaudnorm=f=200:g=11:p=0.9:m=8")
    if parts and (boost > 0 or preamp > 0 or width > 1.0 or leveler):
        parts.append("alimiter=limit=0.97:attack=4:release=60:level=0")
    return ("@eq:lavfi=[" + ",".join(parts) + "]") if parts else ""


def viz_filter():
    """Real spectrum analyser: splits a mono copy into the 10 EQ bands, measures each with astats
    (as metadata mpv exposes in af-metadata/viz) and passes the original stereo through untouched."""
    outs = "".join(f"[b{i}]" for i in range(10))
    g = ("aformat=channel_layouts=stereo,asplit=2[m][a];[a]pan=mono|c0=0.5*c0+0.5*c1,asplit=10" + outs + ";"
         + ";".join(f"[b{i}]bandpass=f={f}:width_type=o:w=1[o{i}]" for i, f in enumerate(EQ_FREQS))
         + ";[m]" + "".join(f"[o{i}]" for i in range(10)) + "amerge=inputs=11,"
         "astats=metadata=1:reset=1:measure_overall=none:measure_perchannel=RMS_level,pan=stereo|c0=c0|c1=c1")
    return "@viz:lavfi=[" + g + "]"


def karaoke_filter():
    """Karaoke: removes what's in the middle of the stereo image (the lead vocal) above 160 Hz, and keeps the
    bass and kick (also in the middle) so the song doesn't go thin. Vocals drop by ~25 dB."""
    return ("@karaoke:lavfi=[aformat=channel_layouts=stereo,asplit=2[k0][k1];"
            "[k0]lowpass=f=160,lowpass=f=160[lo];[k1]highpass=f=160,highpass=f=160,stereotools=mlev=0.02[hi];"
            "[lo][hi]amerge=inputs=2,pan=stereo|c0=c0+c2|c1=c1+c3]")


def af_chain(cfg, viz=True):
    parts = [karaoke_filter() if cfg.get("karaoke") else "", eq_filter(cfg)]
    if viz and cfg.get("visualizer", True):
        parts.append(viz_filter())
    return ",".join(p for p in parts if p)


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
    aid = next((a.get("id") for a in (item.get("artists") or []) if a.get("id")), None)
    album = item.get("album")
    return {
        "kind": "song",
        "aid": aid or "",
        "svid": item.get("setVideoId") or "",
        "id": item["videoId"],
        "title": item.get("title") or "Unknown",
        "artist": artists or item.get("author") or "",
        "album": album.get("name", "") if isinstance(album, dict) else "",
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
    'Copy request headers' (any browser/layout), 'Copy as cURL' (bash or cmd), 'Copy as fetch',
    or just the cookie value. Returns (cookie, authuser) or raises ValueError."""
    txt = (raw or "").replace("\r", "").strip()
    if '^"' in txt:
        txt = re.sub(r"\^(.)", r"\1", txt)
    txt = re.sub(r"\\\n", " ", txt)
    found = {}

    def put(name, val):
        name, val = name.strip().lower(), val.strip()
        if name in ("cookie", "x-goog-authuser") and val and name not in found:
            found[name] = val

    for m in re.finditer(r"(?:-H|--header)\s+(['\"])(.*?)\1", txt, re.S):
        k, _, v = m.group(2).partition(":")
        put(k, v)
    for m in re.finditer(r"(?:-b|--cookie)\s+(['\"])(.*?)\1", txt, re.S):
        put("cookie", m.group(2))
    for m in re.finditer(r'"(cookie|x-goog-authuser)"\s*:\s*"((?:[^"\\]|\\.)*)"', txt, re.I):
        put(m.group(1), m.group(2).replace('\\"', '"'))
    lines = [ln.strip() for ln in txt.split("\n")]
    for i, ln in enumerate(lines):
        low = ln.lower()
        for key in ("cookie", "x-goog-authuser"):
            if low.startswith(key + ":"):
                val = ln[len(key) + 1:].strip()
                if not val and i + 1 < len(lines):
                    val = lines[i + 1]
                put(key, val)
            elif low == key and i + 1 < len(lines):
                put(key, lines[i + 1])
    if "cookie" not in found and "SAPISID=" in txt and "\n" not in txt:
        put("cookie", txt.removeprefix("Cookie:").removeprefix("cookie:"))
    cookie = found.get("cookie", "")
    if not cookie:
        raise ValueError("No cookie found in what you pasted. Right-click a 'player?prettyPrint=false' (or next / "
                         "browse) line from music.youtube.com → Copy → Copy as cURL. Not 'videoplayback' lines.")
    if "__Secure-3PAPISID=" not in cookie:
        raise ValueError("That cookie isn't from a signed-in session. Make sure you're signed in on "
                         "music.youtube.com, then copy the request again.")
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


def _secs(text):
    try:
        parts = [int(x) for x in str(text).split(":")]
    except ValueError:
        return 0
    n = 0
    for x in parts:
        n = n * 60 + x
    return n


def parse_lrc(text):
    out = []
    for ln in (text or "").splitlines():
        tags = re.findall(r"\[(\d+):(\d+(?:[.:]\d+)?)\]", ln)
        words = re.sub(r"\[[^\]]*\]", "", ln).strip()
        for m, sec in tags:
            out.append((int(m) * 60 + float(sec.replace(":", ".")), words))
    out.sort(key=lambda x: x[0])
    return out


def clean_title(title):
    t = re.sub(r"\s*[\(\[][^)\]]*(official|video|audio|lyric|visuali[sz]er|\bmv\b|\bhd\b|4k|remaster)[^)\]]*[\)\]]",
               "", title or "", flags=re.I)
    return re.sub(r"\s+", " ", t).strip() or (title or "")


def lrclib_lyrics(track):
    """Free lyrics database with time-synced lyrics (lrclib.net)."""
    hdr = {"User-Agent": f"Audex ({GITHUB_URL})"}
    title = clean_title(track.get("title"))
    artist = re.split(r",| & | x | feat\.? | ft\.? ", track.get("artist") or "", flags=re.I)[0].strip()
    if " - " in title and not artist:
        artist, title = [x.strip() for x in title.split(" - ", 1)]
    data = None
    dur = _secs(track.get("dur"))
    if dur and artist:
        r = requests.get("https://lrclib.net/api/get", headers=hdr, timeout=10,
                         params={"track_name": title, "artist_name": artist, "duration": dur})
        if r.status_code == 200:
            data = r.json()
    if not data:
        r = requests.get("https://lrclib.net/api/search", headers=hdr, timeout=10,
                         params={"track_name": title, "artist_name": artist} if artist else {"q": title})
        if r.status_code == 200:
            hits = [h for h in r.json() if not h.get("instrumental")]
            if dur:
                hits.sort(key=lambda h: abs((h.get("duration") or 0) - dur))
            hits.sort(key=lambda h: not h.get("syncedLyrics"))
            data = hits[0] if hits else None
    if not data:
        return None
    same_version = not dur or not data.get("duration") or abs(float(data["duration"]) - dur) <= 3
    if data.get("syncedLyrics") and same_version:
        lines = parse_lrc(data["syncedLyrics"])
        if lines:
            return {"synced": True, "lines": lines, "source": "Lyrics from LRCLIB"}
    if data.get("syncedLyrics") and not data.get("plainLyrics"):
        lines = parse_lrc(data["syncedLyrics"])
        if lines:  # timed for another version (remix / sped up / longer intro): show it, but don't follow it
            return {"synced": False, "lines": [(None, x) for _, x in lines], "source": "Lyrics from LRCLIB"}
    if data.get("plainLyrics"):
        return {"synced": False, "lines": [(None, x) for x in data["plainLyrics"].splitlines()],
                "source": "Lyrics from LRCLIB"}
    return None


def fetch_lyrics(yt, track):
    """Time-synced lyrics when possible: YouTube Music first, then LRCLIB."""
    res = None
    try:
        wp = yt.get_watch_playlist(videoId=track["id"], limit=1)
        bid = wp.get("lyrics")
        if bid:
            ly = yt.get_lyrics(bid, timestamps=True)
            if ly and ly.get("lyrics"):
                src = (ly.get("source") or "").replace("Source:", "Lyrics from").strip()
                if ly.get("hasTimestamps"):
                    lines = [(x.start_time / 1000.0, x.text) for x in ly["lyrics"]]
                    dur = _secs(track.get("dur"))
                    ok = not dur or not lines or lines[-1][0] <= dur + 2
                    res = {"synced": ok, "lines": lines if ok else [(None, t) for _, t in lines], "source": src}
                else:
                    res = {"synced": False, "lines": [(None, x) for x in ly["lyrics"].splitlines()], "source": src}
    except Exception:
        log("youtube lyrics failed\n" + traceback.format_exc())
    if not res or not res["synced"]:
        try:
            lr = lrclib_lyrics(track)
            if lr and (lr["synced"] or not res):
                res = lr
        except Exception:
            log("lrclib failed\n" + traceback.format_exc())
    return res


def item_from_home(r):
    """A YouTube Music home-shelf entry -> our item dict."""
    if r.get("videoId"):
        return track_from(r)
    thumb = pick_thumb(r.get("thumbnails"), 226)
    if r.get("playlistId"):
        desc = r.get("description") or ""
        return {"kind": "playlist", "id": r["playlistId"], "title": r.get("title") or "Playlist",
                "artist": short(desc, 60), "dur": "", "thumb": thumb}
    bid = r.get("browseId") or ""
    if bid.startswith("MPREb"):
        artists = ", ".join(a.get("name", "") for a in (r.get("artists") or []) if isinstance(a, dict))
        return {"kind": "album", "id": bid, "title": r.get("title") or "Album",
                "artist": artists or str(r.get("year") or "Album"), "dur": "", "thumb": thumb}
    if bid.startswith("UC"):
        subs = r.get("subscribers")
        return {"kind": "artist", "id": bid, "title": r.get("title") or "Artist",
                "artist": f"{subs} subscribers" if subs else "Artist", "dur": "", "thumb": thumb}
    if bid.startswith("VL"):
        return {"kind": "playlist", "id": bid[2:], "title": r.get("title") or "Playlist", "artist": "", "dur": "",
                "thumb": thumb}
    return None


def link_for(item):
    if item["kind"] == "song":
        return f"https://music.youtube.com/watch?v={item['id']}"
    if item["kind"] in ("album", "artist"):
        return f"https://music.youtube.com/{'channel' if item['kind'] == 'artist' else 'browse'}/{item['id']}"
    return f"https://music.youtube.com/playlist?list={item['id']}"


# ---------------------------------------------------------------- list widget
def on_resize(widget, fn):
    """Bind fn to real size changes only. Minimising/restoring, hiding to the tray and showing again fire
    <Configure> with the same size; redrawing big blurred backgrounds for those is what made restores lag."""
    st = {}

    def h(e):
        sz = (e.width, e.height)
        if e.width < 20 or e.height < 20 or st.get("sz") == sz:
            return
        st["sz"] = sz
        fn()
    widget.bind("<Configure>", h)


class SmoothWheel:
    """Eased, merged mouse-wheel scrolling for a plain canvas (yscrollincrement must be 1)."""

    def __init__(self, canvas):
        self.c = canvas
        self.acc = 0.0
        self.job = None
        if sys.platform.startswith("linux"):
            canvas.bind_all("<Button-4>", self.wheel, add="+")
            canvas.bind_all("<Button-5>", self.wheel, add="+")
        else:
            canvas.bind_all("<MouseWheel>", self.wheel, add="+")

    def wheel(self, e):
        if e.widget is not self.c:
            return
        num = getattr(e, "num", None)
        if num in (4, 5):
            d = -120.0 if num == 4 else 120.0
        elif sys.platform == "darwin":
            d = -e.delta * 10.0
        else:
            d = -e.delta / 120.0 * 120.0
        self.push(d)

    def push(self, d):
        if d and (d > 0) != (self.acc > 0):
            self.acc = 0.0
        self.acc = max(-2400.0, min(2400.0, self.acc + d))
        if not self.job:
            self._step()

    def _step(self):
        self.job = None
        n = int(round(self.acc * 0.28)) or (1 if self.acc > 0 else -1 if self.acc < 0 else 0)
        if abs(self.acc) < 1 or not n:
            self.acc = 0.0
            return
        try:
            top, bot = self.c.yview()
            if (n < 0 and top <= 0) or (n > 0 and bot >= 1):
                self.acc = 0.0
                return
            self.c.yview_scroll(n, "units")
        except tk.TclError:
            return
        self.acc -= n
        self.job = self.c.after(15, self._step)


class SmoothScroll(ctk.CTkScrollableFrame):
    """Scrollable frame that merges wheel ticks and eases them over a few frames. The stock one repaints
    every child for every wheel event, which smears and stutters on fast scrolls."""

    def __init__(self, *a, **k):
        self._acc = 0.0
        self._sjob = None
        super().__init__(*a, **k)

    def _set_scroll_increments(self):
        self._parent_canvas.configure(xscrollincrement=1, yscrollincrement=1)

    def _mouse_wheel_all(self, event):
        if self._shift_pressed or not self._check_if_valid_scroll(event.widget):
            return
        try:
            if self._parent_canvas.yview() == (0.0, 1.0):
                return
        except tk.TclError:
            return
        num = getattr(event, "num", None)
        if num in (4, 5):
            d = -120.0 if num == 4 else 120.0
        elif sys.platform == "darwin":
            d = -event.delta * 10.0
        else:
            d = -event.delta / 120.0 * 120.0
        if d and (d > 0) != (self._acc > 0):
            self._acc = 0.0
        self._acc = max(-2400.0, min(2400.0, self._acc + d))
        if not self._sjob:
            self._step()

    def _step(self):
        self._sjob = None
        n = int(round(self._acc * 0.28)) or (1 if self._acc > 0 else -1 if self._acc < 0 else 0)
        if abs(self._acc) < 1 or not n:
            self._acc = 0.0
            return
        try:
            top, bot = self._parent_canvas.yview()
            if (n < 0 and top <= 0) or (n > 0 and bot >= 1):
                self._acc = 0.0
                return
            self._parent_canvas.yview_scroll(n, "units")
            self._parent_canvas.update_idletasks()
        except tk.TclError:
            return
        self._acc -= n
        self._sjob = self.after(15, self._step)


def spectrum_shape(levels, n, mirror=True, taper=.5):
    """10 band levels -> n smooth bar heights (Catmull-Rom). mirror: bass in the middle, highs at both ends."""
    out = []
    L = levels
    for i in range(n):
        t = i / max(1, n - 1)
        k = abs(t - .5) * 2 if mirror else t
        pos = k * 9
        a = min(8, int(pos))
        f = pos - a
        p0, p1, p2, p3 = L[max(0, a - 1)], L[a], L[a + 1], L[min(9, a + 2)]
        v = .5 * (2 * p1 + (-p0 + p2) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f + (-p0 + 3 * p1 - 3 * p2 + p3) * f ** 3)
        env = 1 - taper * (k ** 2 if mirror else (2 * t - 1) ** 2)
        out.append(max(0.0, min(1.0, v * env)))
    return out


_FONTS = {}


def font_obj(font):
    f = _FONTS.get(font)
    if f is None:
        f = _FONTS[font] = tkfont.Font(font=font)
    return f


class WordLine:
    """A lyric line laid out word by word so the word being sung can light up (karaoke sweep)."""

    def __init__(self, c, text, x, y, font, width, center=False, middle=False, tags=(), fill="#ffffff"):
        f = font_obj(font)
        words = text.split() or ["♪"]
        space = f.measure(" ")
        lh = f.metrics("linespace")
        rows, rw = [[]], [0]
        for w_ in words:
            ww = f.measure(w_)
            if rows[-1] and rw[-1] + space + ww > width:
                rows.append([])
                rw.append(0)
            if rows[-1]:
                rw[-1] += space
            rows[-1].append((w_, rw[-1]))
            rw[-1] += ww
        if middle:
            y -= len(rows) * lh / 2
        total = max(1, sum(len(w_) for w_ in words))
        self.c, self.items, self.last = c, [], {}
        pos = 0
        for r, row in enumerate(rows):
            ox = x - rw[r] / 2 if center else x
            for w_, off in row:
                it = c.create_text(ox + off, y + r * lh, text=w_, anchor="nw", font=font, fill=fill, tags=tags)
                self.items.append((it, pos / total, (pos + len(w_)) / total))
                self.last[it] = fill
                pos += len(w_)
        self.top, self.bottom = y, y + len(rows) * lh
        self.left = min((x - rw[r] / 2 if center else x) for r in range(len(rows)))

    def paint(self, p, sung, todo):
        for it, a, b in self.items:
            if p >= b:
                col = sung
            elif p <= a:
                col = todo
            else:
                col = mix(todo, sung, min(1.0, (p - a) / max(1e-6, b - a) * 1.4))
            if self.last.get(it) != col:
                self.last[it] = col
                self.c.itemconfigure(it, fill=col)

    def fill(self, col):
        for it, _, _ in self.items:
            if self.last.get(it) != col:
                self.last[it] = col
                self.c.itemconfigure(it, fill=col)


def line_progress(lines, i, pos):
    """0..1: how far through line i's words the singer is (lines only carry start times, so estimate)."""
    if i < 0 or i >= len(lines) or lines[i][0] is None:
        return 0.0
    st = lines[i][0]
    nxt = next((lines[k][0] for k in range(i + 1, len(lines)) if lines[k][0] is not None), None)
    n = max(1, len(lines[i][1].strip()))
    gap = (nxt - st) if nxt else n * 0.12 + 1.0
    sing = gap * 0.86 if gap <= n * 0.2 + 1.6 else n * 0.11 + 0.8  # long gap = instrumental after the line
    return max(0.0, min(1.0, (pos - st) / max(0.5, sing)))


class Bars:
    """Rounded-cap bars mirrored around a centre line (with a softer reflection below)."""

    def __init__(self, c, box, n, colours, below=.45, below_colours=None, width=.46, mirror=True, taper=.5,
                 tag="viz"):
        x0, y0, x1, y1 = box
        self.c, self.n, self.mirror, self.taper = c, n, mirror, taper
        bw = (x1 - x0) / n
        self.lw = max(2.0, bw * width)
        self.up = (y1 - y0) / (1 + below)
        self.yc = y0 + self.up
        self.below = below
        self.xs = [x0 + bw * (i + .5) for i in range(n)]
        self.top = [c.create_line(x, self.yc, x, self.yc, fill=colours[i], width=self.lw, capstyle="round", tags=(tag,))
                    for i, x in enumerate(self.xs)]
        self.bot = []
        if below > 0:
            bc = below_colours or colours
            self.bot = [c.create_line(x, self.yc + self.lw, x, self.yc + self.lw, fill=bc[i], width=self.lw,
                                      capstyle="round", tags=(tag,)) for i, x in enumerate(self.xs)]
        self._last = None

    def set(self, levels):
        vals = spectrum_shape(levels, self.n, self.mirror, self.taper)
        key = tuple(round(v, 3) for v in vals)
        if key == self._last:
            return
        self._last = key
        r = self.lw / 2
        room = max(0.0, self.up - r * 2)
        gap = self.lw * .9
        c = self.c
        for i, v in enumerate(vals):
            x = self.xs[i]
            hu = v * room
            c.coords(self.top[i], x, self.yc - r - hu, x, self.yc - r)
            if self.bot:
                hb = hu * self.below
                c.coords(self.bot[i], x, self.yc + gap + r, x, self.yc + gap + r + hb)


class Thumbs:
    """Small cover images for lists: downloaded by 4 background workers, cached, turned into Tk images."""

    def __init__(self, post):
        self.post = post
        self.cache = {}
        self.waiting = {}
        self.q = queue.Queue()
        self.lock = threading.Lock()
        for _ in range(4):
            threading.Thread(target=self._work, daemon=True).start()

    def get(self, url, px, cb):
        key = (url, px)
        if key in self.cache:
            return self.cache[key]
        with self.lock:
            if key in self.waiting:
                self.waiting[key].append(cb)
                return None
            self.waiting[key] = [cb]
        self.q.put(key)
        return None

    def _work(self):
        while True:
            url, px = key = self.q.get()
            im = None
            try:
                r = requests.get(url, timeout=10)
                r.raise_for_status()
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                im = square(im).resize((px, px), Image.LANCZOS)
                im = rounded(im, max(4, px // 7))
            except Exception:
                pass
            self.post(("call", lambda k=key, i=im: self._done(k, i)))

    def _done(self, key, im):
        with self.lock:
            cbs = self.waiting.pop(key, [])
        if im is None:
            return
        try:
            ph = ImageTk.PhotoImage(im)
        except tk.TclError:
            return
        if len(self.cache) > 900:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = ph
        for cb in cbs:
            try:
                cb(ph)
            except tk.TclError:
                pass


class ItemList(ctk.CTkFrame):
    """A fast, styled list with cover art (ttk.Treeview inside a rounded card)."""

    def __init__(self, master, app, on_activate, menu=None, on_delete=None, extra_heading=""):
        super().__init__(master, fg_color=T["card"], corner_radius=16, border_width=1,
                         border_color=mix(T["card"], T["accent"], .12))
        self.app, self.on_activate, self.menu, self.on_delete = app, on_activate, menu, on_delete
        self.items = []
        self.gen = 0
        self.px = int(40 * app.sc)
        t = self.tree = ttk.Treeview(self, columns=("title", "artist", "extra"), show="tree headings",
                                     selectmode="browse", style="YT.Treeview")
        t.heading("#0", text="")
        t.column("#0", width=int(self.px + 26 * app.sc), minwidth=int(self.px + 26 * app.sc), stretch=False)
        for col, txt, w, stretch, anchor in (("title", "TITLE", 280, True, "w"),
                                             ("artist", "ARTIST", 170, True, "w"),
                                             ("extra", extra_heading, 84, False, "e")):
            t.heading(col, text=txt, anchor=anchor)
            t.column(col, width=w, minwidth=40, stretch=stretch, anchor=anchor)
        t.tag_configure("cur", foreground=T["accent"])
        t.tag_configure("msg", foreground=T["dim"])
        sb = ctk.CTkScrollbar(self, command=t.yview, fg_color="transparent", button_color=T["card2"],
                              button_hover_color=T["hover"], width=12)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=10)
        sb.pack(side="right", fill="y", padx=4, pady=10)
        t.bind("<Double-1>", self._activate)
        t.bind("<Return>", self._activate)
        t.bind("<Delete>", self._delete)
        for seq in (("<Button-2>", "<Button-3>") if IS_MAC else ("<Button-3>",)):
            t.bind(seq, self._popup)

    def set(self, items, cur=-1):
        self.items = list(items)
        self.gen += 1
        gen = self.gen
        t = self.tree
        t.delete(*t.get_children())
        ph0 = self.app.list_placeholder(self.px)
        refs = self._refs = [ph0]

        def got(im, iid):
            if gen == self.gen:
                refs.append(im)
                try:
                    t.item(iid, image=im)
                except tk.TclError:
                    pass
        for i, it in enumerate(self.items):
            ph = None
            url = it.get("thumb")
            if url:
                ph = self.app.thumbs.get(url, self.px, lambda im, iid=str(i): got(im, iid))
                if ph:
                    refs.append(ph)
            title = ("▶  " if i == cur else "") + (it.get("title") or "")
            extra = it.get("dur", "") if it.get("kind", "song") == "song" else (it.get("dur") or it["kind"].title())
            t.insert("", "end", iid=str(i), image=ph or ph0, tags=("cur",) if i == cur else (),
                     values=(title, it.get("artist", ""), extra))
        if 0 <= cur < len(self.items):
            t.see(str(cur))

    def message(self, text):
        self.items = []
        self.gen += 1
        self.tree.delete(*self.tree.get_children())
        self.tree.insert("", "end", values=(text, "", ""), tags=("msg",))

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
        self.app.popup_menu(self.menu(i, self.items[i]), e.x_root, e.y_root)


# ---------------------------------------------------------------- EQ curve widget
class EqCurve:
    """Pro-style EQ: live spectrum, frequency-response curve and 10 draggable band nodes."""
    FMIN, FMAX = 20.0, 20000.0
    SPAN = 21  # dB shown above/below 0 (bands + shelves can stack past +15)

    def __init__(self, master, app):
        self.app = app
        self.sc = app.sc
        self.c = tk.Canvas(master, bg=T["card"], highlightthickness=0, height=int(250 * self.sc), cursor="hand2")
        self.drag = None
        self.hot = None
        self.spec_items = []
        on_resize(self.c, self.redraw)
        self.c.bind("<ButtonPress-1>", self._press)
        self.c.bind("<B1-Motion>", self._motion)
        self.c.bind("<ButtonRelease-1>", self._release)
        self.c.bind("<Double-Button-1>", self._reset_node)
        self.c.bind("<Motion>", self._hover)
        self.c.bind("<MouseWheel>", self._wheel)
        self.c.bind("<Button-4>", lambda e: self._wheel(e, 1))
        self.c.bind("<Button-5>", lambda e: self._wheel(e, -1))

    # geometry
    def _box(self):
        w, h = max(200, self.c.winfo_width()), max(120, self.c.winfo_height())
        return int(44 * self.sc), int(16 * self.sc), w - int(18 * self.sc), h - int(30 * self.sc)

    def x_of(self, f):
        x0, _, x1, _ = self._box()
        return x0 + (math.log10(f) - math.log10(self.FMIN)) / (math.log10(self.FMAX) - math.log10(self.FMIN)) * (x1 - x0)

    def y_of(self, db):
        _, y0, _, y1 = self._box()
        return y0 + (self.SPAN - db) / (2 * self.SPAN) * (y1 - y0)

    def db_of(self, y):
        _, y0, _, y1 = self._box()
        return max(-EQ_RANGE, min(EQ_RANGE, self.SPAN - (y - y0) / (y1 - y0) * 2 * self.SPAN))

    def redraw(self):
        c = self.c
        c.delete("all")
        x0, y0, x1, y1 = self._box()
        sc = self.sc
        grid = mix(T["card"], T["fg"], .07)
        lab = mix(T["card"], T["fg"], .35)
        f_small = (HEAD, -int(11 * sc))
        for db in (-20, -15, -10, -5, 0, 5, 10, 15, 20):
            y = self.y_of(db)
            c.create_line(x0, y, x1, y, fill=mix(T["card"], T["fg"], .16) if db == 0 else grid,
                          dash=() if db == 0 else (2, 4))
            c.create_text(x0 - 8 * sc, y, text=f"{db:+d}" if db else "0", fill=lab, font=f_small, anchor="e")
        for f in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            c.create_line(self.x_of(f), y0, self.x_of(f), y1, fill=grid, dash=(2, 4))
        # live spectrum bars (updated by set_spectrum)
        self.spec_items = []
        bw = (x1 - x0) / 10 * 0.36
        for i, f in enumerate(EQ_FREQS):
            x = self.x_of(f)
            col = mix(T["card"], mix(T["accent"], T["accent2"], i / 9), .22)
            self.spec_items.append(c.create_rectangle(x - bw, y1, x + bw, y1, fill=col, outline=""))
        for f, lbl in zip(EQ_FREQS, EQ_LABELS):
            c.create_text(self.x_of(f), y1 + 15 * sc, text=lbl, fill=lab, font=f_small)
        self._draw_curve()

    def _draw_curve(self):
        c = self.c
        c.delete("curve")
        x0, y0, x1, y1 = self._box()
        s = self.app.s
        n = max(60, int((x1 - x0) / 5))
        freqs = [10 ** (math.log10(self.FMIN) + i / (n - 1) * (math.log10(self.FMAX) - math.log10(self.FMIN)))
                 for i in range(n)]
        enabled = s["eq_enabled"]
        resp = eq_response(freqs, s["eq_gains"], s["eq_bass"], s["eq_treble"]) if enabled else [0.0] * n
        pts = [(self.x_of(f), self.y_of(max(-self.SPAN, min(self.SPAN, d)))) for f, d in zip(freqs, resp)]
        zero = self.y_of(0)
        a1, a2 = (T["accent"], T["accent2"]) if enabled else (T["faint"], T["faint"])
        poly = [(pts[0][0], zero)] + pts + [(pts[-1][0], zero)]
        c.create_polygon(*[v for p in poly for v in p], fill=mix(T["card"], a1, .13), outline="", tags="curve")
        flat = [v for p in pts for v in p]
        c.create_line(*flat, fill=mix(T["card"], a1, .25), width=9 * self.sc, smooth=True, tags="curve",
                      capstyle="round")
        c.create_line(*flat, fill=mix(T["card"], a1, .5), width=4.5 * self.sc, smooth=True, tags="curve",
                      capstyle="round")
        seg = max(1, len(pts) // 40)
        for i in range(0, len(pts) - 1, seg):
            j = min(len(pts) - 1, i + seg)
            c.create_line(*pts[i], *pts[j], fill=mix(a1, a2, i / len(pts)), width=2.2 * self.sc,
                          capstyle="round", tags="curve")
        r = 7 * self.sc
        for i, (f, g) in enumerate(zip(EQ_FREQS, s["eq_gains"])):
            x, y = self.x_of(f), self.y_of(g)
            col = mix(a1, a2, i / 9)
            big = r * (1.35 if i in (self.hot, self.drag) else 1)
            c.create_oval(x - big * 1.9, y - big * 1.9, x + big * 1.9, y + big * 1.9, fill=mix(T["card"], col, .14),
                          outline="", tags="curve")
            c.create_oval(x - big, y - big, x + big, y + big, fill=col, outline=T["card"], width=2, tags="curve")
            if abs(g) >= 0.05 or i in (self.hot, self.drag):
                c.create_text(x, y - big - 10 * self.sc, text=f"{g:+.1f}", fill=T["fg"],
                              font=(HEAD, -int(11 * self.sc), "bold"), tags="curve")

    def set_spectrum(self, levels):
        if not self.spec_items:
            return
        x0, y0, x1, y1 = self._box()
        bw = (x1 - x0) / 10 * 0.36
        for item, f, lv in zip(self.spec_items, EQ_FREQS, levels):
            x = self.x_of(f)
            self.c.coords(item, x - bw, y1 - (y1 - y0) * lv, x + bw, y1)

    # interaction
    def _nearest(self, x, y, tol=26):
        best, bd = None, 1e9
        for i, (f, g) in enumerate(zip(EQ_FREQS, self.app.s["eq_gains"])):
            d = math.hypot(self.x_of(f) - x, (self.y_of(g) - y) * 0.35)
            if d < bd:
                best, bd = i, d
        return best if bd <= tol * self.sc else None

    def _press(self, e):
        self.drag = self._nearest(e.x, e.y, tol=40)
        if self.drag is not None:
            self._motion(e)

    def _motion(self, e):
        if self.drag is None:
            return
        g = round(self.db_of(e.y) * 2) / 2
        self.app.eq_set_band(self.drag, g)

    def _release(self, e):
        self.drag = None
        self._draw_curve()

    def _hover(self, e):
        h = self._nearest(e.x, e.y)
        if h != self.hot:
            self.hot = h
            self._draw_curve()

    def _reset_node(self, e):
        i = self._nearest(e.x, e.y, tol=40)
        if i is not None:
            self.app.eq_set_band(i, 0.0)

    def _wheel(self, e, direction=None):
        i = self._nearest(e.x, e.y, tol=60)
        if i is None:
            return
        d = direction if direction is not None else (1 if e.delta > 0 else -1)
        self.app.eq_set_band(i, max(-EQ_RANGE, min(EQ_RANGE, self.app.s["eq_gains"][i] + 0.5 * d)))


# ---------------------------------------------------------------- Now Playing (canvas)
class NowPlaying:
    """Big cover over a blurred colour backdrop, real spectrum visualizer and 'up next'."""
    BARS = 56

    def __init__(self, master, app):
        self.app = app
        self.sc = app.sc
        self.c = tk.Canvas(master, bg=T["shell"], highlightthickness=0)
        self.cover_src = None
        self._bg_job = None
        self._imgs = {}
        self.bars = []
        on_resize(self.c, self._schedule_layout)
        self.c.tag_bind("upnext", "<Button-1>", self._click_next)
        self.c.tag_bind("lyrbtn", "<Button-1>", lambda e: app.show("lyrics"))
        self.c.tag_bind("lyrbtn", "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.c.tag_bind("lyrbtn", "<Leave>", lambda e: self.c.configure(cursor=""))
        self.line_id = None
        self._line = None

    def _schedule_layout(self):
        if self._bg_job:
            self.c.after_cancel(self._bg_job)
        self._bg_job = self.c.after(120, self.layout)

    def set_cover(self, pil):
        self.cover_src = pil
        self.layout()

    def layout(self):
        self._bg_job = None
        c, sc = self.c, self.sc
        w, h = max(300, c.winfo_width()), max(300, c.winfo_height())
        c.delete("all")
        self._line = None
        # backdrop
        if self.cover_src is not None:
            bg = self.cover_src.convert("RGB").resize((max(8, w // 10), max(8, h // 10)), Image.BILINEAR)
            bg = bg.filter(ImageFilter.GaussianBlur(3)).resize((w, h), Image.BILINEAR)
            bg = Image.blend(bg, Image.new("RGB", (w, h), T["bg"]), 0.8 if T.get("light") else 0.68)
        else:
            bg = Image.new("RGB", (w, h), T["bg"])
            glow = Image.new("RGB", (w, h), T["bg"])
            d = ImageDraw.Draw(glow)
            d.ellipse([w * .05, -h * .3, w * .6, h * .6], fill=mix(T["bg"], T["accent"], .35))
            d.ellipse([w * .5, h * .1, w * 1.1, h * .9], fill=mix(T["bg"], T["accent2"], .3))
            bg = Image.blend(bg, glow.filter(ImageFilter.GaussianBlur(min(w, h) // 5)), 0.9)
        fade = gradient(w, h, T["bg"], T["bg"], vertical=True).convert("RGBA")
        fade.putalpha(gradient(w, h, "#000000", "#ffffff", vertical=True).convert("L").point(lambda v: int(v * .85)))
        bg = Image.alpha_composite(bg.convert("RGBA"), fade)
        bg = card_frame(bg, int(22 * sc), T["shell"], T["line"])
        c.configure(bg=T["shell"])
        self._imgs["bg"] = ImageTk.PhotoImage(bg)
        c.create_image(0, 0, image=self._imgs["bg"], anchor="nw")

        pad = int(36 * sc)
        size = int(min(h * 0.46, w * 0.32, 320 * sc))
        cov = self.cover_src or placeholder_cover(512)
        cov = rounded(cov.convert("RGB").resize((size, size), Image.LANCZOS), int(size * .08))
        shadow_pad = int(size * .18)
        sh = Image.new("RGBA", (size + 2 * shadow_pad, size + 2 * shadow_pad), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([shadow_pad, shadow_pad * 1.3, shadow_pad + size, shadow_pad * 1.3 + size],
                                             radius=int(size * .1), fill=rgb(T["accent"]) + (90,))
        sh = sh.filter(ImageFilter.GaussianBlur(shadow_pad * .5))
        sh.alpha_composite(cov, (shadow_pad, shadow_pad))
        self._imgs["cover"] = ImageTk.PhotoImage(sh)
        c.create_image(pad - shadow_pad, pad - shadow_pad, image=self._imgs["cover"], anchor="nw")

        t = self.app.current()
        tx = pad + size + int(34 * sc)
        tw = max(100, w - tx - pad)
        ty = pad + size * 0.18
        c.create_text(tx, ty, text="Now playing" if t else "Ready", anchor="nw", fill=T["accent"],
                      font=(HEAD, -int(13 * sc), "bold"))
        title = t["title"] if t else "Nothing playing yet"
        sub = (t.get("artist") or "") if t else "Search for a song, open a playlist, or paste a link."
        tid = c.create_text(tx, ty + 24 * sc, text=title, anchor="nw", fill=T["fg"], width=tw,
                            font=(HEAD, -int(36 * sc if len(title) < 30 else 28 * sc), "bold"))
        bb = c.bbox(tid)
        y = (bb[3] if bb else ty + 60 * sc) + 6 * sc
        c.create_text(tx, y, text=sub, anchor="nw", fill=T["dim"], width=tw, font=(FONT, -int(17 * sc)))
        if t and t.get("album"):
            c.create_text(tx, y + 28 * sc, text=t["album"], anchor="nw", fill=T["faint"], width=tw,
                          font=(FONT, -int(14 * sc)))
        if t:
            by = y + 62 * sc
            bw, bh = int(118 * sc), int(34 * sc)
            pill = Image.new("RGBA", (bw * 2, bh * 2), (0, 0, 0, 0))
            ImageDraw.Draw(pill).rounded_rectangle([1, 1, bw * 2 - 2, bh * 2 - 2], radius=bh, outline=T["accent"],
                                                   width=max(2, int(3 * sc)), fill=rgb(T["bg"]) + (150,))
            self._imgs["lyr"] = ImageTk.PhotoImage(pill.resize((bw, bh), Image.LANCZOS))
            c.create_image(tx, by, image=self._imgs["lyr"], anchor="nw", tags=("lyrbtn",))
            c.create_text(tx + bw / 2, by + bh / 2, text="Lyrics", fill=T["accent"],
                          font=(HEAD, -int(13 * sc), "bold"), tags=("lyrbtn",))
            self.line_id = c.create_text(tx, by + bh + 20 * sc, text="", anchor="nw", fill=T["fg"], width=tw,
                                         font=(HEAD, -int(20 * sc), "bold"))
            self.next_id = c.create_text(tx, by + bh + 52 * sc, text="", anchor="nw", fill=T["faint"], width=tw,
                                         font=(HEAD, -int(16 * sc), "bold"))
        else:
            self.line_id = self.next_id = None
        # visualizer: below the cover AND below the lyric lines (in shorter windows they reach lower than the cover)
        vy1 = h - int(64 * sc)
        vy0 = pad + size + int(36 * sc)
        if t:
            text_bottom = by + bh + 52 * sc + 26 * sc
            if vy1 - max(vy0, text_bottom + 12 * sc) < 70 * sc:   # no room for both: keep the bars, drop "next"
                c.delete(self.next_id)
                self.next_id = None
                text_bottom = by + bh + 20 * sc + 30 * sc
            vy0 = int(max(vy0, text_bottom + 12 * sc))
        self.vbox = (pad, vy0, w - pad, max(vy0 + 30 * sc, vy1))
        n = self.BARS
        cols = [mix(T["accent"], T["accent2"], abs(i / (n - 1) - .5) * 2) for i in range(n)]
        self.bars = Bars(c, self.vbox, n, cols, below=.32, below_colours=[mix(T["bg"], x, .2) for x in cols])
        # up next
        nxt = self.app.up_next(3)
        if nxt:
            c.create_text(pad, h - int(34 * sc), text="Up next", anchor="w", fill=T["faint"],
                          font=(HEAD, -int(12 * sc), "bold"))
            x = pad + int(80 * sc)
            for j, it in nxt:
                tid = c.create_text(x, h - int(34 * sc), anchor="w", fill=T["dim"], font=(FONT, -int(13 * sc)),
                                    text=short(f"{it['title']} · {it.get('artist', '')}", 42),
                                    tags=("upnext", f"q{j}"))
                bb = c.bbox(tid)
                if bb and bb[2] > w - pad // 2:
                    c.delete(tid)
                    break
                x = (bb[2] if bb else x + 200) + int(26 * sc)

    def set_lines(self, around):
        if self.line_id and around != self._line:
            self._line = around
            cur, nxt = (around[1], around[2]) if around else ("", "")
            self.c.itemconfigure(self.line_id, text=cur)
            if self.next_id:
                self.c.itemconfigure(self.next_id, text=nxt)
                bb = self.c.bbox(self.line_id)
                if bb:
                    self.c.coords(self.next_id, bb[0], bb[3] + 8 * self.sc)
                    nb = self.c.bbox(self.next_id)
                    # a long current line wraps and pushes "next" down: never let it run into the bars
                    self.c.itemconfigure(self.next_id, state="hidden" if nb and nb[3] > self.vbox[1] - 4 * self.sc
                                         else "normal")

    def _click_next(self, e):
        for tag in self.c.gettags("current"):
            if tag.startswith("q") and tag[1:].isdigit():
                self.app.play_index(int(tag[1:]))

    def set_levels(self, levels):
        if self.bars:
            self.bars.set(levels)


# ---------------------------------------------------------------- lyrics
class LyricsView:
    """Spotify-style lyrics: big lines on the song's colour, the current line lights up and scrolls into place."""

    def __init__(self, master, app):
        self.app = app
        self.sc = app.sc
        self.c = tk.Canvas(master, bg=T["bg"], highlightthickness=0)
        self.data = None
        self.state = "empty"  # empty / loading / none / ok
        self.cur = -2
        self.offset = 0.0
        self.ys = []
        self.manual_until = 0.0
        self.colour = None
        self.words, self.fades = [], {}
        self._img = None
        self._job = None
        on_resize(self.c, self._schedule)
        self.c.bind("<MouseWheel>", lambda e: self._wheel(1 if e.delta > 0 else -1))
        self.c.bind("<Button-4>", lambda e: self._wheel(1))
        self.c.bind("<Button-5>", lambda e: self._wheel(-1))
        self.c.tag_bind("line", "<Button-1>", self._click)
        # "earlier" = show lines sooner (lyrics lag the song); "later" = hold them back
        self.c.tag_bind("sync_early", "<Button-1>", lambda e: app.lyr_nudge(0.5))
        self.c.tag_bind("sync_late", "<Button-1>", lambda e: app.lyr_nudge(-0.5))
        self.c.tag_bind("sync_mid", "<Button-1>", lambda e: app.lyr_nudge(-app.s["lyr_offsets"].get(
            (app.current() or {}).get("id"), 0.0)))
        self.c.tag_bind("kar", "<Button-1>", lambda e: app.set_karaoke(not app.s.get("karaoke")))
        for tg in ("sync_early", "sync_late", "sync_mid", "kar"):
            self.c.tag_bind(tg, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
            self.c.tag_bind(tg, "<Leave>", lambda e: self.c.configure(cursor=""))
        self.c.tag_bind("line", "<Enter>", lambda e: self.c.configure(cursor="hand2") if self._synced() else None)
        self.c.tag_bind("line", "<Leave>", lambda e: self.c.configure(cursor=""))

    def _synced(self):
        return bool(self.data and self.data.get("synced"))

    def _schedule(self):
        if self._job:
            self.c.after_cancel(self._job)
        self._job = self.c.after(80, self.layout)

    def set(self, state, data=None, colour=None):
        self.state, self.data = state, data
        if colour:
            self.colour = colour
        self.cur = -2
        self.manual_until = 0
        self.layout()

    def set_colour(self, colour):
        self.colour = colour
        self.layout()

    def _palette(self):
        base = self.colour or T["accent"]
        if T.get("light"):
            bg = mix(base, "#ffffff", .78)
            return bg, mix(bg, "#000000", .88), mix(bg, "#000000", .45), mix(bg, "#000000", .28)
        bg = mix(mix(base, "#000000", .55), T["bg"], .25)
        return bg, "#ffffff", mix(bg, "#ffffff", .5), mix(bg, "#ffffff", .3)

    def layout(self):
        self._job = None
        c, sc = self.c, self.sc
        w, h = max(300, c.winfo_width()), max(200, c.winfo_height())
        c.delete("all")
        bg, cur_c, past_c, fut_c = self._palette()
        self.cols = (cur_c, past_c, fut_c)
        grad = gradient(w, h, bg, mix(bg, T["bg"], .75), vertical=True)
        framed = card_frame(grad, int(22 * sc), T["shell"], T["line"]).convert("RGB")
        self._img = ImageTk.PhotoImage(framed)
        c.create_image(0, 0, image=self._img, anchor="nw")
        c.configure(bg=T["shell"])
        t = self.app.current()
        pad = int(56 * sc)
        band = int(96 * sc)
        fade = framed.crop((0, 0, w, band)).convert("RGBA")
        alpha = Image.new("L", (1, band))
        for yy in range(band):
            alpha.putpixel((0, yy), 255 if yy < band * .55 else int(255 * (1 - (yy - band * .55) / (band * .45))))
        fade.putalpha(alpha.resize((w, band)))
        self._hdr = ImageTk.PhotoImage(fade)
        c.create_image(0, 0, image=self._hdr, anchor="nw", tags=("hdr",))
        c.create_text(pad, int(28 * sc), anchor="nw", fill=past_c, font=(HEAD, -int(13 * sc), "bold"), tags=("hdr", "hdrt"),
                      text=("LYRICS  ·  " + short(f"{t['title']} — {t.get('artist', '')}", 70).upper()) if t else "LYRICS")
        self.ys = []
        self.offset = 0.0
        self._hdr_w, self._hdr_pad = w, pad
        self._hdr_full = None
        self.draw_sync()
        if self.state != "ok" or not self.data or not self.data.get("lines"):
            msg = {"empty": "Lyrics show up here when a song is playing.",
                   "loading": "Loading lyrics…",
                   "none": "No lyrics found for this song."}.get(self.state, "")
            c.create_text(w / 2, h / 2, text=msg, fill=cur_c, font=(HEAD, -int(28 * sc), "bold"), width=w - 2 * pad)
            return
        font = (HEAD, -int(30 * sc), "bold")
        y = h * 0.36 if self._synced() else int(90 * sc)
        gap = int(22 * sc)
        self.words = []
        self.fades = {}
        for i, (ts, text) in enumerate(self.data["lines"]):
            wl = WordLine(c, text.strip() or "♪", pad, y, font, min(w - 2 * pad, int(980 * sc)),
                          tags=("line", "l", f"i{i}"), fill=fut_c if self._synced() else cur_c)
            self.words.append(wl)
            self.ys.append((y, wl.bottom))
            y = wl.bottom + gap
        src = self.data.get("source") or ""
        if src:
            c.create_text(pad, y + gap, text=src, anchor="nw", fill=past_c, font=(FONT, -int(12 * sc)), tags=("l",))
            y += 3 * gap
        self.bottom = y + h * 0.4
        c.tag_raise("hdr")
        self.cur = -2
        self.tick(force=True)

    def draw_sync(self):
        """'Lyrics early / late' nudge buttons, only for synced lyrics."""
        c, sc = self.c, self.sc
        c.delete("sync")
        if self.state != "ok" or not self.data:
            return
        t = self.app.current()
        off = self.app.s["lyr_offsets"].get(t["id"], 0.0) if t else 0.0
        _, cur_c, past_c, _ = self._palette()
        x = self._hdr_w - self._hdr_pad
        y = int(34 * sc)
        f = (HEAD, -int(12 * sc), "bold")
        on = bool(self.app.s.get("karaoke"))
        tid = c.create_text(x, y, text="\u266a KARAOKE: ON" if on else "\u266a KARAOKE", anchor="e",
                            fill=T["accent"] if on else cur_c, font=f, tags=("sync", "hdr", "kar"))
        x = c.bbox(tid)[0] - int(28 * sc)
        for tag, text in ((("sync_late", "LATER ›"), ("sync_mid", f"SYNC {off:+.1f}s" if off else "SYNC"),
                           ("sync_early", "‹ EARLIER")) if self._synced() else ()):
            tid = c.create_text(x, y, text=text, anchor="e", fill=cur_c if tag != "sync_mid" else past_c, font=f,
                                tags=("sync", "hdr", tag))
            bb = c.bbox(tid)
            x = bb[0] - int(16 * sc)
        # keep the song title in the header clear of the buttons
        for it in c.find_withtag("hdrt"):
            full = getattr(self, "_hdr_full", None) or c.itemcget(it, "text")
            self._hdr_full = full
            font = (HEAD, -int(13 * sc), "bold")
            room = x - self._hdr_pad - 10 * sc
            f = font_obj(font)
            txt = full
            while txt and f.measure(txt) > room:
                txt = txt[:-2]
            c.itemconfigure(it, text=txt if txt == full else txt.rstrip() + "…")
        c.tag_raise("sync")

    def _line_at(self, pos):
        lines = self.data["lines"]
        i = -1
        for k, (ts, _) in enumerate(lines):
            if ts is not None and ts <= pos:
                i = k
            elif ts is not None and ts > pos:
                break
        return i

    def tick(self, force=False):
        if self.state != "ok" or not self.ys:
            return
        h = max(200, self.c.winfo_height())
        if not self._synced():
            return
        pos = self.app.lyr_pos()
        i = self._line_at(pos)
        cur_c, past_c, fut_c = self.cols
        todo = mix(fut_c, cur_c, .42)
        now = time.time()
        if i != self.cur or force:
            for k, wl in enumerate(self.words):
                if k == i:
                    continue
                target = past_c if k < i else fut_c
                if not force and k == self.cur:
                    self.fades[k] = (cur_c, target, now)  # the line that just ended fades out
                else:
                    self.fades.pop(k, None)
                    wl.fill(target)
            self.fades.pop(i, None)
            self.cur = i
        for k, (a, b, t0) in list(self.fades.items()):
            f = min(1.0, (now - t0) / 0.45)
            self.words[k].fill(mix(a, b, f * f * (3 - 2 * f)))
            if f >= 1:
                del self.fades[k]
        if 0 <= i < len(self.words):
            self.words[i].paint(line_progress(self.data["lines"], i, pos), cur_c, todo)
        if time.time() < self.manual_until:
            return
        k = max(0, i)
        y0, y1 = self.ys[k]
        target = (y0 + y1) / 2 - h * 0.4
        target = max(0.0, target)
        d = target - self.offset
        if abs(d) > 0.5:
            step = d * (1 if force else 0.2)
            self.c.move("l", 0, -step)
            self.offset += step

    def _wheel(self, direction):
        if self.state != "ok" or not self.ys:
            return
        step = 70 * self.sc * direction
        h = self.c.winfo_height()
        new = max(0.0, min(max(0.0, self.bottom - h), self.offset - step))
        self.c.move("l", 0, -(new - self.offset))
        self.offset = new
        self.manual_until = time.time() + 4

    def _click(self, e):
        if not self._synced():
            return
        for tag in self.c.gettags("current"):
            if tag.startswith("i") and tag[1:].isdigit():
                ts = self.data["lines"][int(tag[1:])][0]
                if ts is not None:
                    self.app.seek_to(max(0.0, ts - 0.05))
                    self.manual_until = 0

    def progress(self, lead=0.0):
        if self.state != "ok" or not self._synced():
            return -1, 0.0
        pos = self.app.lyr_pos()
        i = self._line_at(pos + lead)
        return i, line_progress(self.data["lines"], i, pos)

    def lines_around(self, lead=0.0):
        if self.state != "ok" or not self._synced():
            return None
        lines = self.data["lines"]
        i = self._line_at(self.app.lyr_pos() + lead)

        def txt(k):
            return (lines[k][1].strip() or "♪") if 0 <= k < len(lines) else ""
        return txt(i - 1), (txt(i) if i >= 0 else "♪"), txt(i + 1)

    def current_line(self):
        if self.state != "ok" or not self._synced():
            return None
        i = self._line_at(self.app.lyr_pos())
        if i < 0:
            return None
        return self.data["lines"][i][1].strip() or "♪"


# ---------------------------------------------------------------- chill (fullscreen idle) mode
class ChillMode:
    """Clean fullscreen 'just vibing' screen: big clock, cover, title, live lyrics and a soft visualizer.
    Keeps the screen awake, hides the mouse, and drifts slowly so nothing burns into OLED screens."""
    BARS = 72

    def __init__(self, app):
        self.app = app
        r = app.root
        w = self.win = tk.Toplevel(r)
        w.configure(bg="#000000")
        w.title("Audex – Chill")
        # open on the monitor the main window is on
        try:
            w.geometry(f"+{max(0, r.winfo_rootx() + 40)}+{max(0, r.winfo_rooty() + 40)}")
        except tk.TclError:
            pass
        w.update_idletasks()
        w.attributes("-fullscreen", True)
        w.attributes("-topmost", True)
        w.update_idletasks()
        if w.winfo_width() < 600:  # no window manager support for fullscreen: cover the screen by hand
            w.geometry(f"{r.winfo_screenwidth()}x{r.winfo_screenheight()}+0+0")
        self.c = tk.Canvas(w, bg="#000000", highlightthickness=0, cursor="none")
        self.c.pack(fill="both", expand=True)
        self.mode = app.s.get("chill_view", "cover")
        self.cover = None
        self.colour = None
        self._imgs = {}
        self.bars = []
        self.drift = (0, 0)
        self._line = None
        self._ctl_job = None
        self._jobs = []
        self.ids = {}
        self.prog = None
        on_resize(self.c, self._later_layout)
        for seq in ("<Escape>", "<F11>", "<Double-Button-1>"):
            w.bind(seq, lambda e: app.toggle_chill())
        w.bind("<space>", lambda e: app.toggle())
        w.bind("<Right>", lambda e: app.next())
        w.bind("<Left>", lambda e: app.prev())
        w.bind("<Up>", lambda e: app._vol_step(5))
        w.bind("<Down>", lambda e: app._vol_step(-5))
        w.bind("<l>", lambda e: self.toggle_view())
        w.bind("<L>", lambda e: self.toggle_view())
        w.bind("<Motion>", self._wake)
        w.bind("<MouseWheel>", lambda e: app._vol_step(4 if e.delta > 0 else -4))
        w.protocol("WM_DELETE_WINDOW", app.toggle_chill)
        self.c.tag_bind("b_prev", "<Button-1>", lambda e: app.prev())
        self.c.tag_bind("b_play", "<Button-1>", lambda e: app.toggle())
        self.c.tag_bind("b_next", "<Button-1>", lambda e: app.next())
        self.c.tag_bind("b_view", "<Button-1>", lambda e: self.toggle_view())
        self.c.tag_bind("b_exit", "<Button-1>", lambda e: app.toggle_chill())
        w.focus_force()
        self._tick_clock()
        self._drift_loop()

    # ---------------------------------------------------------------- drawing
    def _later_layout(self):
        if getattr(self, "_lj", None):
            self.c.after_cancel(self._lj)
        self._lj = self.c.after(80, self.layout)

    def set_cover(self, im, colour=None):
        self.cover, self.colour = im, colour
        self.layout()

    def toggle_view(self):
        self.mode = "lyrics" if self.mode == "cover" else "cover"
        self.app.s["chill_view"] = self.mode
        self.app.save_settings()
        self.layout()

    def layout(self):
        self._lj = None
        c, sc = self.c, self.app.sc
        w, h = max(400, c.winfo_width()), max(300, c.winfo_height())
        self._stop_slide()
        c.delete("all")
        self.ids = {}
        self._line = None
        self._shown = None
        self._wl = None
        base = self.colour or T["accent"]
        # backdrop: the cover blown up and blurred into a soft colour field
        if self.cover is not None:
            bg = self.cover.convert("RGB").resize((12, 12), Image.BILINEAR).resize((w // 4, h // 4), Image.BICUBIC)
            bg = bg.filter(ImageFilter.GaussianBlur(6)).resize((w, h), Image.BICUBIC)
            bg = Image.blend(bg, Image.new("RGB", (w, h), "#000000"), 0.58)
        else:
            bg = Image.new("RGB", (w, h), mix(T["bg"], "#000000", .4))
            glow = Image.new("RGB", (w // 4, h // 4), "#000000")
            d = ImageDraw.Draw(glow)
            d.ellipse([-w * .05, -h * .1, w * .17, h * .17], fill=mix("#000000", T["accent"], .5))
            d.ellipse([w * .1, h * .08, w * .3, h * .3], fill=mix("#000000", T["accent2"], .45))
            bg = Image.blend(bg, glow.filter(ImageFilter.GaussianBlur(min(w, h) // 14)).resize((w, h)), .8)
        vign = Image.new("L", (w // 8, h // 8), 0)
        ImageDraw.Draw(vign).ellipse([-w // 16, -h // 16, w // 8 + w // 16, h // 8 + h // 16], fill=255)
        vign = vign.filter(ImageFilter.GaussianBlur(min(w, h) // 50)).resize((w, h), Image.BICUBIC)
        bg = Image.composite(bg, Image.new("RGB", (w, h), "#000000"), vign)
        self._imgs["bg"] = ImageTk.PhotoImage(bg)
        self._bg_item = c.create_image(0, 0, image=self._imgs["bg"], anchor="nw")

        t = self.app.current()
        pad = int(min(w, h) * 0.07)
        dx, dy = self.drift
        # clock
        self.ids["clock"] = c.create_text(pad + dx, pad + dy, anchor="nw", fill="#ffffff", text="",
                                          font=(HEAD, -int(h * 0.085), "bold"), tags=("drift",))
        self.ids["date"] = c.create_text(pad + dx, pad + h * 0.1 + dy, anchor="nw", fill="#d8d8e0", text="",
                                         font=(HEAD, -int(h * 0.026)), tags=("drift",))
        self.ids["sleep"] = c.create_text(w - pad + dx, pad + dy, anchor="ne", fill=mix(base, "#ffffff", .55),
                                          text="", font=(HEAD, -int(h * 0.022), "bold"), tags=("drift",))
        cy = h * 0.52
        if self.mode == "cover":
            size = int(min(h * 0.4, w * 0.28))
            x0 = int(w * 0.12)
            cov = self.cover or placeholder_cover(512)
            cov = rounded(cov.convert("RGB").resize((size, size), Image.LANCZOS), int(size * .06))
            sp = int(size * .14)
            sh = Image.new("RGBA", (size + 2 * sp, size + 2 * sp), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([sp, sp * 1.3, sp + size, sp * 1.3 + size], radius=int(size * .08),
                                                 fill=(0, 0, 0, 170))
            sh = sh.filter(ImageFilter.GaussianBlur(sp * .5))
            sh.alpha_composite(cov, (sp, sp))
            self._imgs["cover"] = ImageTk.PhotoImage(sh)
            c.create_image(x0 - sp + dx, cy - size / 2 - sp + dy, image=self._imgs["cover"], anchor="nw",
                           tags=("drift",))
            tx = x0 + size + int(w * 0.04)
            tw = w - tx - pad
            tid = c.create_text(tx + dx, cy - size * 0.34 + dy, anchor="nw", fill="#ffffff", width=tw,
                                text=t["title"] if t else "Nothing playing",
                                font=(HEAD, -int(h * (0.06 if t and len(t["title"]) < 28 else 0.045)), "bold"),
                                tags=("drift",))
            bb = c.bbox(tid)
            y = (bb[3] if bb else cy) + h * 0.012
            c.create_text(tx + dx, y + dy, anchor="nw", fill="#e6e6ee", width=tw,
                          text=(t.get("artist") or "") if t else "Pick something to play", font=(FONT, -int(h * 0.03)),
                          tags=("drift",))
            py = cy + size * 0.36
            self.prog = (tx, tx + min(tw, w * 0.45), py)
            c.create_line(tx + dx, py + dy, self.prog[1] + dx, py + dy, fill="#6b6b78",
                          width=max(2, int(3 * sc)), capstyle="round", tags=("drift",))
            self.ids["prog"] = c.create_line(tx + dx, py + dy, tx + dx, py + dy, fill="#ffffff",
                                             width=max(2, int(3 * sc)), capstyle="round", tags=("drift",))
            self.ids["tpos"] = c.create_text(tx + dx, py + 14 * sc + dy, anchor="nw", fill="#cfcfd8", text="",
                                             font=(HEAD, -int(h * 0.018)), tags=("drift",))
            self.ids["tdur"] = c.create_text(self.prog[1] + dx, py + 14 * sc + dy, anchor="ne", fill="#cfcfd8",
                                             text="", font=(HEAD, -int(h * 0.018)), tags=("drift",))
            self.ids["line"] = c.create_text(tx + dx, py + h * 0.07 + dy, anchor="nw", fill=mix(base, "#ffffff", .7),
                                             width=tw, text="", font=(HEAD, -int(h * 0.032), "bold"), tags=("drift",))
            self._wspec = ("line", (HEAD, -int(h * 0.032), "bold"), tw, False)
            self._wcols = ("#ffffff", mix(base, "#ffffff", .42))
            self.ids["next"] = c.create_text(tx + dx, py + h * 0.13 + dy, anchor="nw", fill="#9a9aa6",
                                             width=tw, text="", font=(HEAD, -int(h * 0.024), "bold"), tags=("drift",))
        else:
            self.prog = None
            fw = int(w * 0.8)
            self.ids["l0"] = c.create_text(w / 2 + dx, cy - h * 0.14 + dy, fill="#9a9aa6", width=fw, justify="center",
                                           text="", font=(HEAD, -int(h * 0.04), "bold"), tags=("drift",))
            self.ids["l1"] = c.create_text(w / 2 + dx, cy + dy, fill="#ffffff", width=fw, justify="center",
                                           text="", font=(HEAD, -int(h * 0.07), "bold"), tags=("drift",))
            self._wspec = ("l1", (HEAD, -int(h * 0.07), "bold"), fw, True)
            self._wcols = ("#ffffff", "#6e6e7a")
            self.ids["l2"] = c.create_text(w / 2 + dx, cy + h * 0.15 + dy, fill="#9a9aa6", width=fw,
                                           justify="center", text="", font=(HEAD, -int(h * 0.04), "bold"),
                                           tags=("drift",))
            r_, g_, b_ = bg.crop((int(w * .2), int(h * .3), int(w * .8), int(h * .75))).resize(
                (1, 1), Image.BILINEAR).getpixel((0, 0))[:3]
            fade_to = f"#{r_:02x}{g_:02x}{b_:02x}"
            # slots: above (hidden) / previous / current / next / below (hidden): (y offset, font px, colour)
            self._slots = [(-h * 0.22, h * 0.034, fade_to), (-h * 0.14, h * 0.04, "#9a9aa6"), (0, h * 0.07, "#ffffff"),
                           (h * 0.15, h * 0.04, "#9a9aa6"), (h * 0.22, h * 0.036, fade_to)]
            self._slot_x, self._slot_cy, self._slot_w = w / 2, cy, fw
            c.create_text(w / 2 + dx, h - pad * 2.6 + dy, fill="#cfcfd8",
                          text=short(f"{t['title']}  ·  {t.get('artist', '')}", 90) if t else "",
                          font=(HEAD, -int(h * 0.022)), tags=("drift",))
        # soft visualizer along the bottom edge, tinted from the backdrop so it never looks like a grey wall
        n = self.BARS
        r_, g_, b_ = bg.crop((0, int(h * .8), w, h)).resize((1, 1), Image.BILINEAR).getpixel((0, 0))[:3]
        under = f"#{r_:02x}{g_:02x}{b_:02x}"
        cols = [mix(under, mix("#ffffff", base, .35), .42 - .2 * abs(i / (n - 1) - .5) * 2) for i in range(n)]
        vh = h * 0.075
        self.bars = Bars(c, (w * .03, h - vh - h * .012, w * .97, h - h * .012), n, cols, below=0, taper=.7,
                         tag="vizc")
        c.tag_lower("vizc")
        c.tag_raise("vizc", self._bg_item)
        # controls (shown when the mouse moves)
        bsz = int(h * 0.055)
        cx, by = w / 2, h - pad * 0.9 - bsz
        for tag, name, off, big in (("b_prev", "prev", -1.6, False), ("b_play", "pause" if self.app.playing else "play",
                                                                        0, True), ("b_next", "next", 1.6, False)):
            if big:
                im, tot = glow_button(name, bsz, T["accent"], T["accent2"], T["on_accent"], glow=False, scale=1)
            else:
                im = draw_icon(name, "#ffffff", int(bsz * .5), scale=1)
            self._imgs[tag] = ImageTk.PhotoImage(im)
            c.create_image(cx + off * bsz, by, image=self._imgs[tag], tags=("ctl", tag), state="hidden")
        for tag, label, x in (("b_view", "LYRICS VIEW" if self.mode == "cover" else "COVER VIEW", w - pad * 2.6),
                              ("b_exit", "EXIT  ✕", w - pad)):
            c.create_text(x, h - pad * 0.9 - bsz, text=label, anchor="e", fill="#ffffff", state="hidden",
                          font=(HEAD, -int(h * 0.02), "bold"), tags=("ctl", tag))
        c.create_text(pad, h - pad * 0.9 - bsz, anchor="w", fill="#bdbdc8", state="hidden", tags=("ctl",),
                      font=(FONT, -int(h * 0.016)),
                      text="Space play/pause  ·  ← → skip  ·  ↑ ↓ volume  ·  L lyrics view  ·  Esc exit")
        self._clock()
        self.update_progress()

    # ---------------------------------------------------------------- live updates
    def _clock(self):
        if "clock" in self.ids:
            fmt = "%H:%M" if self.app.s.get("clock_24h", True) else "%I:%M %p"
            txt = time.strftime(fmt).lstrip("0") if not self.app.s.get("clock_24h", True) else time.strftime(fmt)
            self.c.itemconfigure(self.ids["clock"], text=txt)
            self.c.itemconfigure(self.ids["date"], text=time.strftime("%A, %d %B"))
            self.c.itemconfigure(self.ids["sleep"], text=self.app.sleep_label())

    def _tick_clock(self):
        try:
            self._clock()
            self.update_progress()
        except tk.TclError:
            return
        self._jobs = self._jobs[-3:] + [self.c.after(1000, self._tick_clock)]

    def _drift_loop(self):
        # move everything a few pixels every 40 s so static text never burns in
        try:
            k = int(time.time() // 40)
            nd = (int(10 * math.sin(k * 1.7)), int(8 * math.cos(k * 1.3)))
            if nd != self.drift:
                self.c.move("drift", nd[0] - self.drift[0], nd[1] - self.drift[1])
                self.drift = nd
        except tk.TclError:
            return
        self._jobs = self._jobs[-3:] + [self.c.after(5000, self._drift_loop)]

    def update_progress(self):
        if not self.prog or "prog" not in self.ids:
            return
        x0, x1, y = self.prog
        dx, dy = self.drift
        dur = self.app.dur or _secs((self.app.current() or {}).get("dur"))
        pos = min(self.app.est_pos(), dur) if dur else 0
        frac = pos / dur if dur else 0
        self.c.coords(self.ids["prog"], x0 + dx, y + dy, x0 + (x1 - x0) * frac + dx, y + dy)
        self.c.itemconfigure(self.ids["tpos"], text=fmt_time(pos))
        self.c.itemconfigure(self.ids["tdur"], text=fmt_time(dur))

    def set_levels(self, levels):
        if self.bars:
            self.bars.set(levels)

    def set_lyrics(self, around):
        if around == self._line:
            return
        self._line = around
        c = self.c
        prev = getattr(self, "_shown", None)
        self._shown = around
        if (self.mode != "cover" and around and prev and "l1" in self.ids and getattr(self, "_slots", None)
                and prev[2] and prev[2] == around[1]):
            self._slide(prev, around)  # the song moved on one line: glide everything up
            return
        self._stop_slide()
        c.delete("cw")
        self._wl = None
        spec = getattr(self, "_wspec", None)
        if self.mode == "cover":
            if "line" in self.ids and spec:
                c.itemconfigure(self.ids["next"], text=around[2] if around else "")
                if around and around[1]:
                    x, y = c.coords(self.ids["line"])
                    self._wl = WordLine(c, around[1], x, y, spec[1], spec[2], tags=("drift", "cw"),
                                        fill=self._wcols[1])
                    c.coords(self.ids["next"], x, self._wl.bottom + 6)
        elif "l1" in self.ids and spec:
            if around:
                c.itemconfigure(self.ids["l0"], text=around[0])
                c.itemconfigure(self.ids["l2"], text=around[2])
                x, y = c.coords(self.ids["l1"])
                self._wl = WordLine(c, around[1] or "♪", x, y, spec[1], spec[2], center=True, middle=True,
                                    tags=("drift", "cw"), fill=self._wcols[1])
                c.itemconfigure(self.ids["l1"], text="")
            else:
                c.itemconfigure(self.ids["l1"], text="♪" if self.app.lyr.state != "none" else "No synced lyrics")
                c.itemconfigure(self.ids["l0"], text="")
                c.itemconfigure(self.ids["l2"], text="")

    def paint_words(self, p):
        wl = getattr(self, "_wl", None)
        if wl:
            wl.paint(p, *self._wcols)

    def _stop_slide(self):
        job = getattr(self, "_slide_job", None)
        if job:
            try:
                self.c.after_cancel(job)
            except Exception:
                pass
        self._slide_job = None
        self.c.delete("slide")

    def _slide(self, old, new, ms=760):
        """Lines glide up one slot: previous fades out above, current shrinks into 'previous',
        next grows into the centre, and the new next line fades in from below."""
        c = self.c
        self._stop_slide()
        c.delete("cw")
        self._wl = None
        for k in ("l0", "l1", "l2"):
            c.itemconfigure(self.ids[k], text="")
        # (text, from slot, to slot)
        moves = [(old[0], 1, 0), (old[1], 2, 1), (old[2], 3, 2), (new[2], 4, 3)]
        items = []
        for text, a, b in moves:
            if not text:
                continue
            it = c.create_text(0, 0, text=text, width=self._slot_w, justify="center", fill=self._slots[a][2],
                               font=font_obj((HEAD, -int(self._slots[a][1]), "bold")), tags=("slide",))
            items.append((it, a, b))
        t0 = time.time()

        def frame():
            self._slide_job = None
            f = min(1.0, (time.time() - t0) * 1000 / ms)
            e = 4 * f ** 3 if f < .5 else 1 - (-2 * f + 2) ** 3 / 2  # ease in-out
            dx, dy = self.drift
            for it, a, b in items:
                ya, sa, ca = self._slots[a]
                yb, sb, cb = self._slots[b]
                if b == 2:
                    cb = self._wcols[1]  # lands as the not-yet-sung colour, so the word sweep takes over smoothly
                c.coords(it, self._slot_x + dx, self._slot_cy + ya + (yb - ya) * e + dy)
                c.itemconfigure(it, font=font_obj((HEAD, -max(6, int(round(sa + (sb - sa) * e))), "bold")),
                                fill=mix(ca, cb, min(1.0, e * 1.15)))
            if f < 1:
                self._slide_job = c.after(16, frame)
                return
            c.delete("slide")
            c.itemconfigure(self.ids["l0"], text=new[0])
            c.itemconfigure(self.ids["l2"], text=new[2])
            spec = self._wspec
            x, y = c.coords(self.ids["l1"])
            self._wl = WordLine(c, new[1] or "♪", x, y, spec[1], spec[2], center=True, middle=True,
                                tags=("drift", "cw"), fill=self._wcols[1])
        frame()

    def set_playing(self, playing):
        if "b_play" in self._imgs:
            h = max(300, self.c.winfo_height())
            bsz = int(h * 0.055)
            im, tot = glow_button("pause" if playing else "play", bsz, T["accent"], T["accent2"], T["on_accent"],
                                  glow=False, scale=1)
            self._imgs["b_play"] = ImageTk.PhotoImage(im)
            for it in self.c.find_withtag("b_play"):
                if self.c.type(it) == "image":
                    self.c.itemconfigure(it, image=self._imgs["b_play"])

    def _wake(self, e=None):
        self.c.configure(cursor="")
        self.c.itemconfigure("ctl", state="normal")
        if self._ctl_job:
            self.c.after_cancel(self._ctl_job)
        self._ctl_job = self.c.after(3000, self._sleep_ui)

    def _sleep_ui(self):
        self._ctl_job = None
        try:
            self.c.configure(cursor="none")
            self.c.itemconfigure("ctl", state="hidden")
        except tk.TclError:
            pass

    def destroy(self):
        for j in self._jobs[-5:]:
            try:
                self.c.after_cancel(j)
            except tk.TclError:
                pass
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------- floating overlay
OVERLAY_SIZES = {"Small": 0.82, "Medium": 1.0, "Large": 1.25, "Huge": 1.55}
OVERLAY_BASE_W = 420


class Overlay:
    """Always-on-top, borderless, rounded, semi-transparent mini player you can drag anywhere.
    Four size presets (right-click or Settings); drag any edge or corner to resize it."""

    def __init__(self, app):
        self.app = app
        sc = app.sc
        s = app.s
        r = app.root
        z = self.z = OVERLAY_SIZES.get(s.get("overlay_size"), 1.0)
        self.bw = self._clamp_w(s.get("overlay_w") or OVERLAY_BASE_W * z)
        self.bh = self._clamp_h(s["overlay_h"]) if s.get("overlay_h") else None   # None = fit the content
        self._resizing = None
        self._lyr_on = False

        def Z(v):
            return max(1, int(round(v * z)))
        self.Z = Z
        self.key = mix(T["card"], "#000000", .5)
        if self.key in (T["card"], T["bg"], T["card2"]):
            self.key = "#010203"
        w = self.win = tk.Toplevel(r)
        w.withdraw()
        w.overrideredirect(True)
        w.configure(bg=self.key)
        w.attributes("-topmost", True)
        try:
            w.attributes("-alpha", float(s["overlay_alpha"]))
            if IS_WIN:
                w.attributes("-transparentcolor", self.key)
        except tk.TclError:
            pass
        card = self.card = ctk.CTkFrame(w, fg_color=T["card"], bg_color=self.key, corner_radius=Z(20), border_width=1,
                                        border_color=mix(T["card"], T["fg"], .14), width=int(self.bw),
                                        height=Z(104))
        card.pack(fill="both", expand=True)
        card.pack_propagate(False)
        inner = self.inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=Z(12), pady=(Z(10), Z(6)))
        self.cover = ctk.CTkLabel(inner, text="", width=Z(64), height=Z(64))
        self.cover.pack(side="left")
        ctl = ctk.CTkFrame(inner, fg_color="transparent")
        ctl.pack(side="right")
        mid = ctk.CTkFrame(inner, fg_color="transparent")
        mid.pack(side="left", fill="both", expand=True, padx=(Z(12), Z(6)))
        self.title = ctk.CTkLabel(mid, text="", font=ctk.CTkFont(family=HEAD, size=Z(14), weight="bold"),
                                  text_color=T["fg"], anchor="w", height=Z(20))
        self.title.pack(fill="x")
        self.artist = ctk.CTkLabel(mid, text="", font=ctk.CTkFont(family=FONT, size=Z(11)), text_color=T["dim"],
                                   anchor="w", height=Z(16))
        self.artist.pack(fill="x")
        self.nextl = ctk.CTkLabel(mid, text="", font=ctk.CTkFont(family=FONT, size=Z(11)), text_color=T["faint"],
                                  anchor="w", height=Z(15))
        _mw = {}

        def _mid_cfg(e):
            if e.width > 60 and _mw.get("w") != e.width:
                _mw["w"] = e.width
                app.later("ov-refit", 30, self._refit)
        mid.bind("<Configure>", _mid_cfg, add="+")
        self.viz = tk.Canvas(mid, bg=T["card"], highlightthickness=0, height=int(22 * sc * z))
        self.viz.pack(fill="x", pady=(4, 0))
        self.vbars = None
        _vz = {}

        def _viz_cfg(e):   # not on_resize: it skips anything under 20 px tall, and Small is 18
            if e.width > 20 and e.height > 4 and _vz.get("s") != (e.width, e.height):
                _vz["s"] = (e.width, e.height)
                self._make_bars()
        self.viz.bind("<Configure>", _viz_cfg)
        top = self.top_row = ctk.CTkFrame(ctl, fg_color="transparent")
        top.pack(anchor="e")
        app.icon_btn(top, "expand", self._open_app, size=Z(12), box=Z(22)).pack(side="left")
        app.icon_btn(top, "close", app.toggle_overlay, size=Z(12), box=Z(22)).pack(side="left")
        row = self.ctl_row = ctk.CTkFrame(ctl, fg_color="transparent")
        row.pack(pady=(Z(2), 0))
        app.icon_btn(row, "prev", app.prev, size=Z(16), color=T["fg"], box=Z(30)).pack(side="left")
        self.play = ctk.CTkLabel(row, text="", cursor="hand2")
        self.play.pack(side="left", padx=Z(2))
        self.play.bind("<Button-1>", lambda e: app.toggle())
        app.icon_btn(row, "next", app.next, size=Z(16), color=T["fg"], box=Z(30)).pack(side="left")
        self.prog = tk.Canvas(card, bg=T["card"], highlightthickness=0, height=max(3, int(3 * sc * z)))
        self.prog.pack(fill="x", padx=Z(18), pady=(0, Z(9)))
        self.prog_bg = self.prog.create_line(0, 1, 1, 1, fill=T["card2"], width=3 * sc * z, capstyle="round")
        self.prog_fg = self.prog.create_line(0, 1, 1, 1, fill=T["accent"], width=3 * sc * z, capstyle="round")
        self._play_state = None
        self.set_playing(False)
        for wd in (card, inner, mid, self.title, self.artist, self.cover, self.viz, self.prog):
            wd.bind("<ButtonPress-1>", self._start, add="+")
            wd.bind("<B1-Motion>", self._move, add="+")
            wd.bind("<ButtonRelease-1>", self._stop, add="+")
            wd.bind("<Button-3>", self._menu, add="+")
            wd.bind("<MouseWheel>", lambda e: app._vol_step(4 if e.delta > 0 else -4), add="+")
            wd.bind("<Motion>", self._hover_edge, add="+")
            wd.bind("<Leave>", lambda e: self._resizing or self.win.configure(cursor=""), add="+")
        pos = s.get("overlay_pos")
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        W, H = int(self.bw * sc), int(120 * z * sc)
        if pos and 0 <= pos[0] < sw - 40 and 0 <= pos[1] < sh - 40:
            x, y = min(pos[0], sw - W), min(pos[1], sh - H)   # a bigger size must still fit on screen
        else:
            x, y = sw - W - int(24 * sc), sh - H - int(72 * sc)
        w.geometry(f"+{int(x)}+{int(y)}")
        self._cov_px = Z(64)
        self.refresh()
        self._layout()
        w.deiconify()
        w.lift()

    def _make_bars(self):
        self.viz.delete("all")
        wdt, hgt = self.viz.winfo_width(), self.viz.winfo_height()
        if wdt < 20:
            self.vbars = None
            return
        n = max(18, min(64, int(wdt / (7.5 * self.app.sc))))   # bar spacing stays the same at any width
        cols = [mix(T["accent"], T["accent2"], abs(i / (n - 1) - .5) * 2) for i in range(n)]
        self.vbars = Bars(self.viz, (0, 1, wdt, hgt - 1), n, cols, below=.6,
                          below_colours=[mix(T["card"], x, .35) for x in cols], width=.5)

    def set_levels(self, levels):
        if self.vbars:
            self.vbars.set(levels)

    def set_playing(self, playing):
        if self._play_state == playing:
            return
        self._play_state = playing
        self.play.configure(image=self.app.round_play_img("pause" if playing else "play", 34, glow=False))

    def set_progress(self, pos, dur):
        w = self.prog.winfo_width()
        y = self.prog.winfo_height() / 2
        self.prog.coords(self.prog_bg, 2, y, w - 2, y)
        frac = (pos / dur) if dur else 0
        self.prog.coords(self.prog_fg, 2, y, 2 + max(0, min(1, frac)) * (w - 4), y)

    def set_lines(self, around):
        if around == getattr(self, "_line", None):
            return
        self._line = around
        if around and around[1]:
            self._put(self.artist, "♪ " + around[1], 11, text_color=T["accent"])
            self._put(self.nextl, around[2] or "", 11)
            if not self._lyr_on:
                self._lyr_on = True
                self._layout()
        else:
            t = self.app.current()
            self._put(self.artist, t.get("artist", "") if t else "Nothing playing", 11, text_color=T["dim"])
            if self._lyr_on:
                self._lyr_on = False
                self._layout()

    def _clamp_h(self, h):
        return max(64 * self.z, min(124 * self.z, float(h)))   # taller than the full layout is just empty space

    def _layout(self, final=True):
        """Show what fits. Without a custom height the overlay grows to fit its content; with one (bottom
        edge dragged) it hides the visualizer first, then the second lyric line, then the small top buttons."""
        Z = self.Z
        if self.bh is None:
            want_next, want_viz, want_top, cov = self._lyr_on, True, True, Z(64)
        else:
            inner_h = self.bh - Z(25) - 3 * self.z
            lines = Z(20) + Z(16)
            want_next = self._lyr_on and inner_h >= lines + Z(15)
            want_viz = inner_h >= lines + (Z(15) if want_next else 0) + Z(26)
            want_top = inner_h >= Z(56)
            cov = int(max(Z(28), min(Z(64), inner_h)))
        try:
            if want_next != bool(self.nextl.winfo_ismapped()):
                self.nextl.pack(fill="x", after=self.artist) if want_next else self.nextl.pack_forget()
            if want_viz != bool(self.viz.winfo_ismapped()):
                self.viz.pack(fill="x", pady=(4, 0), after=self.nextl if want_next else self.artist) if want_viz \
                    else self.viz.pack_forget()
            if want_top != bool(self.top_row.winfo_ismapped()):
                self.top_row.pack(anchor="e", before=self.ctl_row) if want_top else self.top_row.pack_forget()
            if final and cov != self._cov_px:
                self._cov_px = cov
                self.cover.configure(width=cov, height=cov)
                t = self.app.current()
                self.app._set_cover(self.cover, t.get("thumb") if t else None, cov)
            if self.bh is None:
                self._fit_height(120 if want_next else 104)
            else:
                self.card.configure(height=int(self.bh))
        except tk.TclError:
            pass

    def refresh(self):
        t = self.app.current()
        self._line = None
        self._put(self.title, t["title"] if t else "Audex", 14, True)
        self._put(self.artist, t.get("artist", "") if t else "Nothing playing", 11)
        self.app._set_cover(self.cover, t.get("thumb") if t else None, self._cov_px or self.Z(64))

    def _fit_height(self, base):
        """Small sizes: text lines don't shrink quite as much as the rest, so grow to fit the content."""
        try:
            self.inner.update_idletasks()
            need = (self.inner.winfo_reqheight() + self.prog.winfo_reqheight()) / self.app.sc + self.Z(25) + 2
        except tk.TclError:
            need = 0
        self.card.configure(height=int(max(self.Z(base), need)))

    def _put(self, label, text, size, bold=False, **kw):
        """Set a label's text cut to the room it really has (re-fitted whenever the overlay changes width)."""
        self.__dict__.setdefault("_texts", {})[label] = (text, size, bold)
        label.configure(text=self._fit(text, size, bold), **kw)
        self._trim(label)

    def _trim(self, label):
        """Font measuring can be off by a few pixels (symbols like ♪ come from a fallback font):
        check what the label really asks for and shorten until it fits."""
        try:
            room = self.title.master.winfo_width()
            inner = label._label
        except (tk.TclError, AttributeError):
            return
        if room < 60:
            return
        txt = label.cget("text")
        for _ in range(40):
            if inner.winfo_reqwidth() <= room or len(txt) < 4:
                break
            txt = txt.rstrip("…")[:-1].rstrip() + "…"
            label.configure(text=txt)

    def _fit(self, text, size, bold=False):
        a, z = self.app, self.z
        try:
            room = self.title.master.winfo_width() - 6 * a.sc
        except (tk.TclError, AttributeError):
            room = 0
        if room < 60:   # not laid out yet: estimate (card minus cover, padding and the buttons)
            room = (self.bw - 64 * z - 42 * z - 160 * z) * a.sc
        font = (HEAD if bold else FONT, -max(8, int(round(self.Z(size) * a.sc))), "bold" if bold else "normal")
        return a._fit(text or "", font, max(40, room))

    def _refit(self):
        for label, (text, size, bold) in list(self.__dict__.get("_texts", {}).items()):
            try:
                label.configure(text=self._fit(text, size, bold))
                self._trim(label)
            except tk.TclError:
                pass

    def _clamp_w(self, w):
        return max(320 * self.z, min(1100 * self.z, float(w)))

    def _edge(self, e):
        """Which edges the pointer is on: any of 'l' 'r' (width) and 't' 'b' (height), or '' (drag to move)."""
        try:
            x0, y0 = self.card.winfo_rootx(), self.card.winfo_rooty()
            x1, y1 = x0 + self.card.winfo_width(), y0 + self.card.winfo_height()
        except tk.TclError:
            return ""
        m = 10 * self.app.sc
        h = "l" if 0 <= e.x_root - x0 <= m else ("r" if 0 <= x1 - e.x_root <= m else "")
        v = "t" if 0 <= e.y_root - y0 <= m else ("b" if 0 <= y1 - e.y_root <= m else "")
        return h + v

    def _cursor(self, edge):
        if IS_WIN:
            names = {"l": "size_we", "r": "size_we", "t": "size_ns", "b": "size_ns", "lt": "size_nw_se",
                     "rb": "size_nw_se", "rt": "size_ne_sw", "lb": "size_ne_sw", "": ""}
        else:
            names = {"l": "left_side", "r": "right_side", "t": "top_side", "b": "bottom_side",
                     "lt": "top_left_corner", "rb": "bottom_right_corner", "rt": "top_right_corner",
                     "lb": "bottom_left_corner", "": ""}
        for n in (names.get(edge, ""), "sb_h_double_arrow" if edge in ("l", "r") else "fleur" if edge else ""):
            try:
                self.win.configure(cursor=n)
                return
            except tk.TclError:
                continue

    def _hover_edge(self, e):
        if not self._resizing:
            self._cursor(self._edge(e))

    def _start(self, e):
        self._dx, self._dy = e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y()
        edge = self._edge(e)
        if edge:
            h0 = self.bh or self.card.winfo_height() / self.app.sc
            cw, ch = self.card.winfo_width(), self.card.winfo_height()
            # real pixels per size unit, measured (window scaling and the size preset both play in)
            kx, ky = cw / max(1.0, self.bw), ch / max(1.0, h0)
            self._resizing = (edge, e.x_root, e.y_root, self.bw, h0, self.win.winfo_x() + cw,
                              self.win.winfo_y() + ch, kx, ky)
        else:
            self._resizing = None

    def _move(self, e):
        if self._resizing:
            edge, x0, y0, w0, h0, right0, bottom0, kx, ky = self._resizing
            gx, gy = self.win.winfo_x(), self.win.winfo_y()
            if "r" in edge or "l" in edge:
                d = (e.x_root - x0) / kx
                w = self._clamp_w(w0 + d if "r" in edge else w0 - d)
                if abs(w - self.bw) >= 2:
                    self.bw = w
                    self.card.configure(width=int(w))
                    if "l" in edge:   # the right edge stays where it was
                        gx = int(right0 - round(w * kx))
                    sw = self.win.winfo_screenwidth()
                    gx = int(max(0, min(gx, sw - w * kx)))   # keep it on screen while it grows
            if "b" in edge or "t" in edge:
                d = (e.y_root - y0) / ky
                h = self._clamp_h(h0 + d if "b" in edge else h0 - d)
                if self.bh is None or abs(h - self.bh) >= 2:
                    self.bh = h
                    self._layout(final=False)
                    if "t" in edge:   # the bottom edge stays where it was
                        try:
                            self.win.update_idletasks()
                            real = self.card.winfo_reqheight()
                        except tk.TclError:
                            real = round(h * ky)
                        gy = int(max(0, bottom0 - real))
            if (gx, gy) != (self.win.winfo_x(), self.win.winfo_y()):
                self.win.geometry(f"+{gx}+{gy}")
            return
        self.win.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _stop(self, e):
        if self._resizing:
            edge = self._resizing[0]
            self._resizing = None
            self._cursor("")
            if "r" in edge or "l" in edge:
                self.app.s["overlay_w"] = round(self.bw)
            if "b" in edge or "t" in edge:
                self.app.s["overlay_h"] = round(self.bh)
            self.app.s["overlay_pos"] = [self.win.winfo_x(), self.win.winfo_y()]
            self._layout()
            self.refresh()   # re-fits the text; the lyric line is redrawn on the next tick
            self.app._update_lyr()
        else:
            self.app.s["overlay_pos"] = [self.win.winfo_x(), self.win.winfo_y()]
        self.app.save_settings()

    def _open_app(self):
        self.app.show_window()

    def _menu(self, e):
        a = self.app
        items = [("Open Audex", a.show_window), ("Play / Pause", a.toggle), ("Next", a.next), ("-", None)]
        cur = a.s.get("overlay_size", "Medium")
        for name in OVERLAY_SIZES:
            items.append((("✓  " if name == cur else "     ") + f"Size: {name}",
                          lambda n=name: a.set_overlay_size(n)))
        if a.s.get("overlay_w") or a.s.get("overlay_h"):
            items.append(("     Reset size", lambda: a.set_overlay_size(cur)))
        items.append(("-", None))
        for pct in (100, 90, 80, 65):
            items.append((f"Opacity {pct}%", lambda p=pct: a.set_overlay_alpha(p / 100)))
        items += [("-", None), ("Close overlay", a.toggle_overlay)]
        a.popup_menu(items, e.x_root, e.y_root)

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


def taskbar_info():
    """Where the Windows taskbar is: (taskbar rect, left edge of the clock / tray area, light theme?, widgets
    button shown?), or None."""
    if not IS_WIN:
        return None
    try:
        from ctypes import wintypes
        u = ctypes.windll.user32
        tb = u.FindWindowW("Shell_TrayWnd", None)
        if not tb:
            return None
        r = wintypes.RECT()
        u.GetWindowRect(tb, ctypes.byref(r))
        rect = (r.left, r.top, r.right, r.bottom)
        tray_left = None
        tn = u.FindWindowExW(tb, 0, "TrayNotifyWnd", None)
        if tn:
            r2 = wintypes.RECT()
            u.GetWindowRect(tn, ctypes.byref(r2))
            if r.left < r2.left < r.right and r2.right - r2.left > 40:
                tray_left = r2.left
        light, widgets = False, True
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                light = winreg.QueryValueEx(k, "SystemUsesLightTheme")[0] == 1
        except OSError:
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced") as k:
                widgets = winreg.QueryValueEx(k, "TaskbarDa")[0] != 0
        except OSError:
            pass
        return rect, tray_left, light, widgets
    except Exception:
        return None


def fullscreen_app_in_front():
    """A game or video is fullscreen: the taskbar is hidden, so the taskbar player hides too."""
    if not IS_WIN:
        return False
    try:
        from ctypes import wintypes
        u = ctypes.windll.user32
        fg = u.GetForegroundWindow()
        if not fg:
            return False
        buf = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(fg, buf, 64)
        if buf.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        r = wintypes.RECT()
        u.GetWindowRect(fg, ctypes.byref(r))
        mon = u.MonitorFromWindow(fg, 2)

        class MI(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", ctypes.c_ulong)]
        mi = MI()
        mi.cbSize = ctypes.sizeof(MI)
        u.GetMonitorInfoW(mon, ctypes.byref(mi))
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


class TaskbarPlayer:
    """A slim player that sits on the Windows taskbar, next to the clock (or at its left end): cover, song,
    and previous / play / next. Click the song to open Audex, scroll for volume, right-click for options."""

    def __init__(self, app):
        self.app = app
        r = app.root
        info = taskbar_info()
        self.light = bool(info and info[2])
        dark = not self.light
        self.bgc = "#2b2b2b" if dark else "#fbfbfb"
        self.line = "#3b3b3b" if dark else "#dcdcdc"
        self.fgc = "#ffffff" if dark else "#1a1a1a"
        self.dimc = "#a8a8a8" if dark else "#616161"
        self.hov = "#3d3d3d" if dark else "#e9e9e9"
        self.key = "#010101" if dark else "#fefefe"
        w = self.win = tk.Toplevel(r)
        w.withdraw()
        w.overrideredirect(True)
        w.configure(bg=self.key)
        w.attributes("-topmost", True)
        if IS_WIN:
            try:
                w.attributes("-transparentcolor", self.key)
            except tk.TclError:
                pass
        self.c = tk.Canvas(w, bg=self.key, highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)
        self._imgs = {}
        self._card = None
        self._cover = None
        self._cover_url = None
        self._hover = None
        self._geo = None
        self._prog = None
        self._shown = False
        self._styled = False
        self._hwnd = None
        self.c.bind("<Motion>", self._motion)
        self.c.bind("<Leave>", lambda e: self._set_hover(None))
        self.c.bind("<Button-1>", self._click)
        self.c.bind("<Button-3>", self._menu)
        self.c.bind("<MouseWheel>", lambda e: app._vol_step(4 if e.delta > 0 else -4))
        self.c.bind("<Button-4>", lambda e: app._vol_step(4))
        self.c.bind("<Button-5>", lambda e: app._vol_step(-4))
        self._place()
        self.refresh()
        self._tick()

    # ---- geometry
    def _place(self):
        sc = self.app.sc
        info = taskbar_info()
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        if info:
            (L, Tp, R, B), tray_left, _, widgets = info
            if R - L < B - Tp:   # taskbar on the left / right edge of the screen: no room for it
                return None
        else:   # not Windows (or no taskbar found): sit at the bottom of the screen
            L, Tp, R, B, tray_left, widgets = 0, sh - int(48 * sc), sw, sh, None, False
        tbh = B - Tp
        if tbh < 24 or Tp >= sh - 4:   # an auto-hiding taskbar that's tucked away
            return None
        H = max(30, tbh - 2 * max(4, int(tbh * .12)))
        W = int(H * 7.4)
        y = Tp + (tbh - H) // 2
        if self.app.s.get("taskbar_side") == "left":
            x = L + int(12 * sc) + (int(150 * sc) if widgets else 0)
        else:
            right = tray_left if tray_left else R - int(250 * sc)
            x = right - W - int(10 * sc)
        geo = (W, H, x, y)
        if geo != self._geo:
            self._geo = geo
            self._card = None
            self.win.geometry(f"{W}x{H}+{x}+{y}")
            self.c.configure(width=W, height=H)
            self.draw()
        return geo

    def _style_window(self):
        """Never take the focus from the app you're in, and stay out of Alt+Tab."""
        if self._styled or not IS_WIN:
            return
        try:
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            ex = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x00000080)   # NOACTIVATE | TOOLWINDOW
            self._hwnd = hwnd
            self._styled = True
        except Exception:
            pass

    def _tick(self):
        """Stay above the taskbar (it comes to the front whenever it's clicked) and follow it around."""
        try:
            if not self.win.winfo_exists():
                return
            hide = fullscreen_app_in_front() or self.app.chill is not None
            geo = None if hide else self._place()
            if geo is None:
                if self._shown:
                    self.win.withdraw()
                    self._shown = False
            else:
                if not self._shown:
                    self.win.deiconify()
                    self._shown = True
                    self._style_window()
                if self._hwnd:
                    ctypes.windll.user32.SetWindowPos(self._hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            self.win.after(500, self._tick)
        except tk.TclError:
            pass

    # ---- drawing
    def _icon(self, name, color, px):
        k = (name, color, px)
        if k not in self._imgs:
            im = draw_icon(name, color, px).resize((px, px), Image.LANCZOS)
            self._imgs[k] = ImageTk.PhotoImage(im)
        return self._imgs[k]

    def _buttons(self):
        W, H = self._geo[0], self._geo[1]
        b = int(H * .74)
        gap = int(H * .06)
        x = W - int(H * .14) - b
        out = []
        for name in ("next", "play_pause", "prev"):
            out.append((name, x, (H - b) // 2, b))
            x -= b + gap
        return out[::-1]

    def draw(self):
        if not self._geo:
            return
        W, H, _, _ = self._geo
        c = self.c
        try:
            c.delete("all")
        except tk.TclError:
            return
        if self._card is None:
            im = round_card(W, H, max(6, int(H * .24)), self.bgc, self.line, self.key)
            self._card = ImageTk.PhotoImage(im)
        c.create_image(0, 0, image=self._card, anchor="nw")
        pad = int(H * .16)
        cs = H - 2 * pad
        if self._cover is not None:
            c.create_image(pad, pad, image=self._cover, anchor="nw")
        else:
            c.create_image(pad + cs // 2, pad + cs // 2, image=self._icon("note", self.dimc, int(cs * .6)))
        btns = self._buttons()
        tx = pad + cs + int(H * .24)
        room = btns[0][1] - tx - int(H * .14)
        t = self.app.current()
        title = t["title"] if t else "Audex"
        artist = (t.get("artist") or "") if t else "Nothing playing"
        f1 = (FONT, -max(10, int(H * .3)), "bold")
        f2 = (FONT, -max(9, int(H * .26)))
        c.create_text(tx, H * .33, text=self.app._fit(title, f1, max(20, room)), font=f1, fill=self.fgc, anchor="w")
        c.create_text(tx, H * .68, text=self.app._fit(artist, f2, max(20, room)), font=f2, fill=self.dimc,
                      anchor="w")
        playing = self.app._play_icon == "pause"
        for name, bx, by, bs in btns:
            if self._hover == name:
                c.create_oval(bx, by, bx + bs, by + bs, fill=self.hov, outline="")
            ic = ("pause" if playing else "play") if name == "play_pause" else name
            px = int(bs * (.56 if name == "play_pause" else .46))
            c.create_image(bx + bs / 2, by + bs / 2, image=self._icon(ic, self.fgc, px))
        self._prog = None
        self.set_progress(self.app.pos, self.app.dur)

    def set_progress(self, pos, dur):
        if not self._geo:
            return
        W, H = self._geo[0], self._geo[1]
        r = max(6, int(H * .24))
        x0, x1 = r, W - r
        frac = max(0.0, min(1.0, (pos / dur) if dur else 0.0))
        try:
            if self._prog is None:
                self._prog = self.c.create_line(x0, H - 2, x0, H - 2, fill=T["accent"], width=2)
            self.c.coords(self._prog, x0, H - 2, x0 + (x1 - x0) * frac, H - 2)
        except tk.TclError:
            pass

    def set_playing(self, playing):
        self.draw()

    def refresh(self):
        t = self.app.current()
        url = t.get("thumb") if t else None
        if url != self._cover_url:
            self._cover_url = url
            self._cover = None
            if url and self._geo:
                H = self._geo[1]
                cs = H - 2 * int(H * .16)

                def work():
                    rq = requests.get(url, timeout=10)
                    rq.raise_for_status()
                    im = square(Image.open(io.BytesIO(rq.content)).convert("RGB"))
                    return rounded(im.resize((cs * 3, cs * 3), Image.LANCZOS), cs // 2).resize((cs, cs), Image.LANCZOS)

                def done(im):
                    if self._cover_url == url:
                        self._cover = ImageTk.PhotoImage(im)
                        self.draw()
                self.app.task(work, done, fail=lambda m: None)
        self.draw()

    # ---- input
    def _hit(self, e):
        if not self._geo:
            return None
        for name, bx, by, bs in self._buttons():
            if bx <= e.x <= bx + bs and by <= e.y <= by + bs:
                return name
        return None

    def _set_hover(self, name):
        if name != self._hover:
            self._hover = name
            self.draw()

    def _motion(self, e):
        try:
            self.c.configure(cursor="hand2")
        except tk.TclError:
            pass
        self._set_hover(self._hit(e))

    def _click(self, e):
        a = self.app
        b = self._hit(e)
        if b == "prev":
            a.prev()
        elif b == "next":
            a.next()
        elif b == "play_pause":
            a.toggle()
        else:
            a.show_window()

    def _menu(self, e):
        a = self.app
        right = a.s.get("taskbar_side", "right") != "left"
        PopMenu(a, [("Open Audex", a.show_window), ("-", None),
                    ("Next to the clock", lambda: self._side("right")),
                    ("Left side of the taskbar", lambda: self._side("left")), ("-", None),
                    ("Hide taskbar player", a.toggle_taskbar)],
                e.x_root, e.y_root - 4, checked="Next to the clock" if right else "Left side of the taskbar")

    def _side(self, side):
        self.app._set("taskbar_side", side)
        self._geo = None
        self._place()

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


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
        self.playing = False
        self.seek_hold = 0.0
        self._jobs = {}
        self.radio_loading = False
        self.pending_next = False
        self.muted = False
        self.page = None
        self.prev_page = "search"
        self.coll = None
        self.search_results = None
        self._search_token = None
        self._img_cache = {}
        self.tray = None
        self.overlay = None
        self.taskbar = None
        self.spotify = SpotifyAccount()
        self.engine = None
        self.resolver = Resolver()
        self._load_token = None
        self._shuffle_next = None
        self.levels = [0.0] * 10
        self.target = [0.0] * 10
        self._last_viz = 0.0
        self._vpk = [-40.0] * 10
        self.demo_viz = False
        self._anim_on = False
        self._np_cover = None
        self.ic = {}
        self.thumbs = Thumbs(self.ui.put)
        self._list_ph = {}
        self.lyrics_cache = {}
        self.lyrics_vid = None
        self.cover_col = None
        self._pos_at = (0.0, time.time())
        self.demo_pos = None
        self._lyr_on = False
        self.home_data = None
        self.chill = None
        self.chill_auto = False
        self.sleep_at = None
        self.sleep_eos = False
        self._fading = False
        self._awake = False
        self.idle = True
        self.home_mood = None
        self.home_artist = None      # artist page, drawn on the Home canvas (no smearing)
        self.artist_stack = []       # artists opened from an artist page, for Back
        self._artist_back = "home"
        self._home_frac = 0.0
        self.home_loading = False
        self._home_n = 0

        apply_theme_globals(self.s["theme"])
        self.sc = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self._setup_window()
        self._styles()
        self._build()
        self._keys()
        try:
            self.engine = Engine(MPV(), self.ui)
        except RuntimeError as e:
            log(f"mpv start failed: {e}")
            from tkinter import messagebox
            if "antivirus" in str(e):
                if messagebox.askyesno(APP, f"{e}\n\nOpen that folder now? (its path is also copied, so you "
                                            "can paste it into the exclusion box)", icon="warning"):
                    try:
                        os.makedirs(TOOLS_DIR, exist_ok=True)
                        root.clipboard_clear()
                        root.clipboard_append(TOOLS_DIR)
                        root.update()
                        os.startfile(TOOLS_DIR)
                        root.after(1500, root.destroy)
                        root.mainloop()
                    except Exception:
                        pass
            else:
                messagebox.showerror(APP, f"{e}\n\nLog file: {LOG_FILE}")
            try:
                root.destroy()
            except tk.TclError:
                pass
            raise SystemExit(1)
        self.engine.start()
        self.engine.send("volume", self.s["volume"])
        self.apply_eq(save=False)
        self._start_tray()
        start_hotkeys(self.ui.put, self)
        self.show("now" if self.s.get("start_page") == "now" else "home")
        if self.s.get("overlay_on"):
            self.root.after(400, self.toggle_overlay)
        if self.s.get("taskbar_on"):
            self.root.after(700, self.toggle_taskbar)
        self.root.after(80, self._pump)
        self.rpc = None
        self._rpc_last = None
        self._rpc_quiet = 0.0
        self._rpc_setup()
        self.auth_expired = False
        self.root.after(3000, self.check_sign_in)
        self.root.after(20000, self.sync_spotify)
        self.update_ready = None
        self.latest_build = None
        self.root.after(8000, self._update_loop)
        self.root.after(10000, self._idle_check)

    # ------------------------------------------------ settings / ytmusic / tasks
    def save_settings(self, now=False):
        j = self._jobs.pop("save", None)
        if j:
            self.root.after_cancel(j)
        if not now:
            self._jobs["save"] = self.root.after(800, lambda: self.save_settings(True))
            return
        try:
            if self.root.state() == "normal":
                self.s["geometry"] = self.root.geometry()
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=1)
            os.replace(tmp, SETTINGS_FILE)
        except Exception:
            log("save settings failed\n" + traceback.format_exc())

    def later(self, name, ms, fn):
        j = self._jobs.pop(name, None)
        if j:
            try:
                self.root.after_cancel(j)
            except Exception:
                pass

        def run():
            self._jobs.pop(name, None)
            fn()
        self._jobs[name] = self.root.after(ms, run)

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

    def yt_anon(self):
        """Signed-out client for things the account breaks (YouTube's lyrics answer HTTP 400 when signed in)."""
        with self._yt_lock:
            if getattr(self, "_yt_a", None) is None:
                self._yt_a = YTMusic()
            return self._yt_a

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

    def current(self):
        return self.queue[self.index] if 0 <= self.index < len(self.queue) else None

    # ------------------------------------------------ window, styles, building blocks
    def _setup_window(self):
        r = self.root
        r.title(APP)
        r.geometry(self.s.get("geometry") or "1180x740")
        r.minsize(900, 580)
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        self._set_window_icon()

    def _set_window_icon(self):
        try:
            ico = app_icon(256)
            if IS_WIN:
                path = os.path.join(DATA_DIR, "audex-logo.ico")
                if not os.path.exists(path):
                    write_ico(path)
                self.root.iconbitmap(path)
            else:
                self._icon_photo = ImageTk.PhotoImage(ico.resize((64, 64)))
                self.root.iconphoto(True, self._icon_photo)
        except Exception:
            log("icon failed\n" + traceback.format_exc())

    def _styles(self):
        self.root.configure(fg_color=T["bg"])
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.layout("YT.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("YT.Treeview", background=T["card"], fieldbackground=T["card"], foreground=T["fg"],
                     borderwidth=0, rowheight=int(54 * self.sc), font=(FONT, 10), relief="flat", indent=0)
        st.layout("YT.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.image", {"side": "left", "sticky": ""}), ("Treeitem.text", {"side": "left", "sticky": "nswe"})]})])
        st.configure("YT.Treeview.Item", padding=(int(12 * self.sc), 0))
        st.map("YT.Treeview", background=[("selected", mix(T["card"], T["accent"], .16))],
               foreground=[("selected", T["fg"])])
        st.configure("YT.Treeview.Heading", background=T["card"], foreground=T["faint"], borderwidth=0,
                     relief="flat", font=(HEAD, 9, "bold"), padding=(4, 8))
        st.map("YT.Treeview.Heading", background=[("active", T["card"])], foreground=[("active", T["dim"])])
        self.f_title = ctk.CTkFont(family=HEAD, size=30, weight="bold")
        self.f_h2 = ctk.CTkFont(family=HEAD, size=16, weight="bold")
        self.f_body = ctk.CTkFont(family=FONT, size=13)
        self.f_small = ctk.CTkFont(family=FONT, size=11)
        self.f_bold = ctk.CTkFont(family=FONT, size=13, weight="bold")
        self.f_num = ctk.CTkFont(family=HEAD, size=12)

    def list_placeholder(self, px):
        key = (px, T["accent"], T["card"])
        if key not in self._list_ph:
            self._list_ph[key] = ImageTk.PhotoImage(placeholder_cover(px))
        return self._list_ph[key]

    def icon(self, name, color=None, size=20):
        color = color or T["dim"]
        key = (name, color, size)
        if key not in self.ic:
            im = draw_icon(name, color, size)
            self.ic[key] = ctk.CTkImage(light_image=im, dark_image=im, size=(size, size))
        return self.ic[key]

    def round_play_img(self, name, size, glow=False):
        key = ("round", name, size, glow, T["accent"])
        if key not in self.ic:
            im, total = glow_button(name, size, T["accent"], T["accent2"], T["on_accent"], glow=glow)
            self.ic[key] = ctk.CTkImage(light_image=im, dark_image=im, size=(total, total))
        return self.ic[key]

    def icon_btn(self, master, name, cmd, size=20, color=None, box=36, radius=None):
        return ctk.CTkButton(master, text="", image=self.icon(name, color or T["dim"], size), width=box, height=box,
                             corner_radius=box // 2 if radius is None else radius, fg_color="transparent", hover_color=T["hover"], command=cmd)

    def pill(self, master, text, cmd, primary=False, icon=None):
        return ctk.CTkButton(master, text=text, command=cmd, height=38, corner_radius=19, font=self.f_bold,
                             width=0, image=self.icon(icon, T["on_accent"] if primary else T["fg"], 16) if icon else None,
                             fg_color=T["accent"] if primary else T["card2"],
                             hover_color=mix(T["accent"], T["fg"], .2) if primary else T["hover"],
                             text_color=T["on_accent"] if primary else T["fg"],
                             border_width=0 if primary else 1, border_color=mix(T["card2"], T["fg"], .08))

    def heading(self, master, text, sub=None):
        f = ctk.CTkFrame(master, fg_color="transparent")
        ctk.CTkLabel(f, text=text, font=self.f_title, text_color=T["fg"], anchor="w", height=42).pack(anchor="w")
        if sub:
            ctk.CTkLabel(f, text=sub, font=self.f_body, text_color=T["dim"], anchor="w", justify="left").pack(anchor="w")
        return f

    def segmented(self, master, values, command):
        return Segmented(
            master, values=values, command=command, height=36, corner_radius=18, font=self.f_bold,
            fg_color=T["card"], unselected_color=T["card"], unselected_hover_color=T["hover"],
            selected_color=T["accent"], selected_hover_color=mix(T["accent"], T["fg"], .2),
            text_color=T["fg"])

    def entry(self, master, placeholder):
        return ctk.CTkEntry(master, placeholder_text=placeholder, height=46, corner_radius=23, border_width=1,
                            border_color=mix(T["card2"], T["accent"], .25), fg_color=T["card2"],
                            text_color=T["fg"], placeholder_text_color=T["faint"], font=self.f_body)

    def card(self, master, **kw):
        return ctk.CTkFrame(master, fg_color=T["card"], corner_radius=18, border_width=1,
                            border_color=mix(T["card"], T["accent"], .12), **kw)

    def slider(self, master, lo, hi, cmd, **kw):
        return ctk.CTkSlider(master, from_=lo, to=hi, command=cmd, progress_color=T["accent"], fg_color=T["card2"],
                             button_color=T["fg"], button_hover_color=T["accent"], **kw)

    def switch(self, master, text, cmd):
        return ctk.CTkSwitch(master, text=text, command=cmd, font=self.f_body, text_color=T["fg"],
                             progress_color=T["accent"], button_color=T["fg"], fg_color=T["card2"],
                             button_hover_color=T["accent"])

    def set_section(self, master, title, icon, sub=None):
        """A settings group: its own card with an icon badge, a title and a one-line summary."""
        card = self.card(master)
        card.pack(fill="x", pady=(18, 0))
        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=22, pady=(18, 6))
        badge = ctk.CTkLabel(head, text="", width=38, height=38, corner_radius=12,
                             fg_color=mix(T["card"], T["accent"], .16),
                             image=self.icon(icon, T["accent"], 19))
        badge.pack(side="left")
        tx = ctk.CTkFrame(head, fg_color="transparent")
        tx.pack(side="left", padx=(14, 0))
        ctk.CTkLabel(tx, text=title, font=self.f_h2, text_color=T["fg"], anchor="w", height=22).pack(anchor="w")
        if sub:
            ctk.CTkLabel(tx, text=sub, font=self.f_small, text_color=T["dim"], anchor="w", height=16).pack(anchor="w")
        return card

    def set_divider(self, card):
        tk.Frame(card, bg=mix(T["card"], T["fg"], .1), height=1, bd=0, highlightthickness=0).pack(fill="x", padx=22)

    def set_row(self, card, title, desc, make, first=False, last=False, desc_ref=False):
        """One setting on its own line: name and explanation on the left, its control on the right, a thin line
        between settings."""
        if first:
            ctk.CTkFrame(card, fg_color="transparent", height=6, corner_radius=0).pack(fill="x", padx=22)
        else:
            self.set_divider(card)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=22, pady=(12, 18 if last else 12))
        ctl = make(row)
        ctl.pack(side="right", padx=(18, 0))
        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(left, text=title, font=self.f_bold, text_color=T["fg"], anchor="w", height=20).pack(anchor="w")
        d = ctk.CTkLabel(left, text=desc, font=self.f_small, text_color=T["dim"], anchor="w", justify="left",
                         wraplength=520)
        if desc or desc_ref or not title:
            d.pack(anchor="w", pady=(2, 0))
        else:
            d.pack(anchor="w")
        self._last_desc = d

        def fit(e=None):   # wrap the explanation in whatever room the control leaves
            try:
                room = row.winfo_width() - ctl.winfo_reqwidth() - 40
                if room > 120:
                    d.configure(wraplength=min(560, room))
            except tk.TclError:
                pass
        row.bind("<Configure>", lambda e=None: fit(), add="+")   # CustomTkinter may call it without an event
        return d if desc_ref else ctl

    def set_note(self, card, text):
        lb = ctk.CTkLabel(card, text=text, font=self.f_small, text_color=T["faint"], anchor="w", justify="left",
                          wraplength=820)
        lb.pack(fill="x", padx=22, pady=(0, 16))
        self.wrap_to(lb, card)

    def wrap_to(self, label, box, pad=50):
        """Keep a label's text wrapped to the width of the box it sits in."""
        def fit(e=None):   # (CustomTkinter frames report resizes from their inner canvas)
            try:
                w = box.winfo_width()
                if w > pad + 100 and label.cget("wraplength") != w - pad:
                    label.configure(wraplength=w - pad)
            except tk.TclError:
                pass
        box.bind("<Configure>", fit, add="+")

    def onoff(self, cmd, on):
        """Factory for a bare switch (no text) for set_row."""
        def make(master):
            sw = ctk.CTkSwitch(master, text="", command=cmd, width=46, switch_width=40, switch_height=22,
                               progress_color=T["accent"], button_color=T["fg"],
                               fg_color=mix(T["card"], T["fg"], .2),
                               button_hover_color=T["accent"])
            if on:
                sw.select()
            return sw
        return make

    def popup_menu(self, entries, x, y):
        try:
            PopMenu(self, entries, x, y)
        except Exception:
            log("menu failed\n" + traceback.format_exc())

    # ------------------------------------------------ layout
    def _build(self):
        r = self.root
        # "Flow" layout: navigation in a capsule in the top bar, full-width pages and a floating player dock
        self.flow = self.s.get("layout") == "Flow"
        r.configure(fg_color=T["bg"] if self.flow else T["shell"])
        r.grid_columnconfigure(0, weight=0)
        r.grid_columnconfigure(1, weight=1)
        r.grid_columnconfigure(2, weight=0)
        r.grid_rowconfigure(1, weight=1)
        self.sidebar = self.rpanel = None
        self._build_topbar()
        if self.flow:
            self.main = ctk.CTkFrame(r, fg_color=T["bg"], corner_radius=0, border_width=0)
            self.main.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 2))
        else:
            self._build_sidebar()
            self.main = ctk.CTkFrame(r, fg_color=T["bg"], corner_radius=22, border_width=1, border_color=T["line"])
            self.main.grid(row=1, column=1, sticky="nsew", pady=(0, 6))
        self.pages = {}
        for name, builder in (("home", self._page_home), ("lyrics", self._page_lyrics),
                              ("now", self._page_now), ("search", self._page_search),
                              ("library", self._page_library), ("queue", self._page_queue),
                              ("eq", self._page_eq), ("wrapped", self._page_wrapped), ("settings", self._page_settings),
                              ("collection", self._page_collection)):
            f = ctk.CTkFrame(self.main, fg_color="transparent")
            builder(f)
            self.pages[name] = f
        if getattr(self, "_toast", None):   # rebuilt after a theme change: keep the one toast window
            self._toast.hide()
        else:
            self._toast = Toast(self)
        self._build_panel()
        self._build_player()
        self.refresh_account_badge()

    # ------------------------------------------------ top bar
    def _build_topbar(self):
        r = self.root
        tb = self.topbar = ctk.CTkFrame(r, fg_color="transparent", height=50)
        tb.grid(row=0, column=0, columnspan=3, sticky="ew", padx=12, pady=(10, 8))
        left = self.tb_left = ctk.CTkFrame(tb, fg_color="transparent")
        left.place(x=0, rely=0.5, anchor="w")
        if not self.flow:
            self.icon_btn(left, "sidebar", self.toggle_sidebar, size=18, box=34).pack(side="left", padx=(2, 10))
        else:
            ctk.CTkFrame(left, fg_color="transparent", width=6, height=1).pack(side="left")
        li = app_icon(96)
        ctk.CTkLabel(left, text="", image=ctk.CTkImage(li, li, size=(30, 30))).pack(side="left")
        self.tb_word = ctk.CTkLabel(left, text="Audex", font=ctk.CTkFont(family=HEAD, size=17, weight="bold"),
                                    text_color=T["fg"])
        self.tb_word.pack(side="left", padx=(10, 8))
        if self.flow:
            self._build_flow_nav(left)
        # central search
        box = self.tb_search = ctk.CTkFrame(tb, fg_color=T["side"], corner_radius=21 if self.flow else 14,
                                            border_width=1, border_color=T["line"], height=42, width=520)
        if not self.flow:
            box.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.42)
        else:
            box.pack_propagate(False)
        ctk.CTkLabel(box, text="", image=self.icon("search", T["faint"], 16), width=20).pack(side="left", padx=(14, 6))
        self.tb_hint = ctk.CTkLabel(box, text="Ctrl K", font=ctk.CTkFont(family="Consolas" if IS_WIN else "Courier",
                                                                         size=11),
                                    text_color=T["dim"], fg_color=T["card2"], corner_radius=6, height=22, width=48)
        self.tb_hint.pack(side="right", padx=10)
        self.search_entry = ctk.CTkEntry(box, placeholder_text="Search songs, artists, playlists… or paste a link",
                                         height=36, border_width=0, fg_color=T["side"], text_color=T["fg"],
                                         placeholder_text_color=T["faint"], font=self.f_body)
        self.search_entry.pack(side="left", fill="x", expand=True, pady=3)
        self.search_entry.bind("<Return>", lambda e: (self.show("search"), self.do_search()))
        right = self.tb_right = ctk.CTkFrame(tb, fg_color="transparent")
        right.place(relx=1.0, rely=0.5, anchor="e")
        if self.flow:   # the sidebar's account status, as a dot
            self.acct_badge = ctk.CTkLabel(right, text="", font=self.f_bold, text_color=T["faint"], width=20,
                                           cursor="hand2")
            self.acct_badge.pack(side="left", padx=(0, 8))
            self.acct_badge.bind("<Button-1>", lambda e: self.go_page("settings"))

        def top_pill(text, icon, cmd):
            return ctk.CTkButton(right, text=text, command=cmd, height=36, width=0,
                                 corner_radius=18 if self.flow else 12, border_width=1,
                                 border_color=T["line"], fg_color=T["side"], hover_color=T["hover"],
                                 text_color=T["fg"], font=self.f_bold, image=self.icon(icon, T["dim"], 16))
        self.btn_lt = top_pill("Together", "together", lambda: self.together_menu())
        self.btn_lt.pack(side="left", padx=(0, 8))
        self.btn_chill = top_pill("Chill", "chill", self.toggle_chill)
        self.btn_chill.pack(side="left", padx=(0, 8))
        self.btn_ov = top_pill("Overlay", "overlay", self.toggle_overlay)
        self._tb_wide = None   # new buttons after a theme change: fit them again
        tb.bind("<Configure>", lambda e=None: self.root.after_idle(self._fit_topbar), add="+")
        self.btn_ov.pack(side="left", padx=(0, 8))
        self.btn_panel = self.icon_btn(right, "panel", self.toggle_panel, size=18, box=36,
                                       color=T["accent"] if self.s["panel_on"] else T["dim"])
        self.btn_panel.configure(border_width=1, border_color=T["line"], fg_color=T["side"],
                                 corner_radius=18 if self.flow else 12)
        self.btn_panel.pack(side="left")

    FLOW_NAV = (("home", "Home", "home"), ("now", "Now Playing", "now"), ("lyrics", "Lyrics", "lyrics"),
                ("search", "Search", "search"), ("library", "Library", "library"), ("queue", "Queue", "queue"),
                ("eq", "Studio EQ", "eq"), ("wrapped", "Wrapped", "wrapped"), ("settings", "Settings", "settings"))

    def _build_flow_nav(self, master):
        """Flow layout: the pages as a glowing capsule in the top bar; the open page shows its name."""
        cap = self.flow_nav = ctk.CTkFrame(master, fg_color=T["side"], corner_radius=22,
                                           border_width=1, border_color=T["line"], height=44)
        cap.pack(side="left", padx=(14, 0))
        self.nav, self.nav_labels = {}, {}
        for key, label, ic in self.FLOW_NAV:
            b = ctk.CTkButton(cap, text="", width=38, height=34, corner_radius=12, font=self.f_bold,
                              fg_color="transparent", hover_color=T["hover"], text_color=T["dim"],
                              image=self.icon(ic, T["dim"], 18), command=lambda k=key: self.go_page(k))
            b.pack(side="left", padx=(5 if key == "home" else 1, 5 if key == "settings" else 1), pady=4)
            self.nav[key] = (b, ic, None)
            self.nav_labels[key] = label
            b.bind("<Enter>", lambda e, k=key, w=b: self._nav_tip(w, k), add="+")
            b.bind("<Leave>", lambda e: self._nav_tip(None, None), add="+")
        self.pins = None

    def _nav_tip(self, w, key):
        """Small rounded label under an icon-only tab."""
        old = getattr(self, "_tip", None)
        if old:
            try:
                old.destroy()
            except tk.TclError:
                pass
            self._tip = None
        if w is None or (key == self.page and not getattr(self, "_flow_compact", False)):
            return
        try:
            win, k = popup_window(self.root)
            f = (FONT, -int(12 * self.sc), "bold")
            c = tk.Canvas(win, bg=k, highlightthickness=0, bd=0)
            c.pack()
            t = c.create_text(0, 0, text=self.nav_labels[key], fill=T["fg"], font=f, anchor="nw")
            x0, y0, x1, y1 = c.bbox(t)
            W, H = x1 - x0 + int(20 * self.sc), y1 - y0 + int(12 * self.sc)
            c.configure(width=W, height=H)
            c._img = ImageTk.PhotoImage(round_card(W, H, H // 2, T["card2"], mix(T["card2"], T["fg"], .14), k))
            c.tag_lower(c.create_image(0, 0, image=c._img, anchor="nw"))
            c.coords(t, (W - (x1 - x0)) // 2, (H - (y1 - y0)) // 2)
            x = w.winfo_rootx() + w.winfo_width() // 2 - W // 2
            y = w.winfo_rooty() + w.winfo_height() + 8
            win.geometry(f"{W}x{H}+{x}+{y}")
            win.deiconify()
            fade_in(win)
            self._tip = win
            self.root.after(2500, lambda: self._tip is win and self._nav_tip(None, None))
        except tk.TclError:
            pass

    def _fit_flow_search(self):
        tb = self.topbar
        tb.update_idletasks()
        W = tb.winfo_width()
        if W < 50:
            return
        # the wordmark goes first when space is short, so search always has room
        word = W >= 1240
        if bool(self.tb_word.winfo_manager()) != word:
            if word:
                self.tb_word.pack(side="left", padx=(10, 8), after=self.tb_word.master.winfo_children()[1])
            else:
                self.tb_word.pack_forget()
            tb.update_idletasks()
        x0 = self.tb_left.winfo_reqwidth() + 14
        x1 = W - self.tb_right.winfo_reqwidth() - 14
        # not enough room for search: the open tab drops its name (it stays highlighted); back when there's space
        compact = getattr(self, "_flow_compact", False)
        if not compact and x1 - x0 < 170:
            self._flow_compact = True
            self._sync_nav()
            return
        if compact and x1 - x0 > 170 + 150:
            self._flow_compact = False
            self._sync_nav()
            return
        if x1 - x0 < 120:
            self.tb_search.place_forget()
            return
        w = min(460, x1 - x0)
        if abs(self.tb_search.cget("width") - w) > 1:
            self.tb_search.configure(width=w)
            if w < 230:
                self.tb_hint.pack_forget()
            elif not self.tb_hint.winfo_manager():
                self.tb_hint.pack(side="right", padx=10, before=self.search_entry)
        self.tb_search.place(x=x0 + max(0, (x1 - x0 - 460) // 2), rely=0.5, anchor="w")

    def _fit_topbar(self):
        """Labels on the top-right pills only when there's room; otherwise just their icons."""
        try:
            if self.flow:
                self._fit_flow_search()
            wide = self.topbar.winfo_width() >= (1480 if self.flow else 1240)
            if getattr(self, "_tb_wide", None) == wide:
                return
            self._tb_wide = wide
            for b, label in ((self.btn_chill, "Chill"), (self.btn_ov, "Overlay")):
                b.configure(text=label if wide else "", width=0 if wide else 36,
                            corner_radius=(18 if wide else 12) if self.flow else 12)
            if self.flow:
                self.btn_lt.configure(corner_radius=18 if wide else 12)
                self.btn_panel.configure(corner_radius=12)
            self._lt_ui()
        except (AttributeError, tk.TclError):
            pass

    # ------------------------------------------------ sidebar
    def _build_sidebar(self):
        if self.sidebar:
            self.sidebar.destroy()
        small = self.s["sidebar_small"]
        sb = self.sidebar = ctk.CTkFrame(self.root, fg_color=T["side"], corner_radius=20, border_width=1,
                                         border_color=T["line"], width=72 if small else 224)
        sb.grid(row=1, column=0, sticky="nsw", padx=(12, 6), pady=(0, 6))
        sb.pack_propagate(False)
        sec = ctk.CTkFont(family=HEAD, size=12, weight="bold")
        if not small:
            ctk.CTkFrame(sb, fg_color="transparent", height=12).pack()
        else:
            ctk.CTkFrame(sb, fg_color="transparent", height=10).pack()
        self.nav = {}
        for key, label, ic in (("home", "Home", "home"), ("now", "Now Playing", "now"),
                               ("lyrics", "Lyrics", "lyrics"), ("search", "Search", "search"),
                               ("library", "Library", "library"), ("queue", "Queue", "queue"),
                               ("eq", "Studio EQ", "eq"), ("wrapped", "Wrapped", "wrapped"),
                               ("settings", "Settings", "settings")):
            b = ctk.CTkButton(sb, text="" if small else "  " + label, anchor="center" if small else "w", height=38,
                              width=44 if small else 0, corner_radius=11, font=self.f_bold, border_width=1,
                              border_color=T["side"], fg_color="transparent", hover_color=T["hover"],
                              text_color=T["dim"], image=self.icon(ic, T["dim"], 18),
                              command=lambda k=key: self.go_page(k))
            b.pack(fill=None if small else "x", padx=12, pady=1)
            dot = None
            if key == "eq" and not small:
                dot = ctk.CTkFrame(b, width=7, height=7, corner_radius=4,
                                   fg_color=T["accent"] if self.s["eq_enabled"] else T["side"])
                dot.place(relx=1.0, x=-14, rely=0.5, anchor="e")
            self.nav[key] = (b, ic, dot)
        self.pins = None
        if not small:
            ctk.CTkLabel(sb, text="Pinned", font=sec, text_color=T["faint"], anchor="w").pack(fill="x", padx=22,
                                                                                             pady=(18, 4))
            self.pins = ctk.CTkFrame(sb, fg_color="transparent")
            self.pins.pack(fill="x", padx=12)
            self._refresh_pins()
        self.acct_badge = ctk.CTkLabel(sb, text="", font=self.f_small, text_color=T["faint"], anchor="w")
        self.acct_badge.pack(side="bottom", fill="x", padx=22, pady=(4, 14))
        if self.page:
            self._sync_nav()
        try:
            self.refresh_account_badge()
        except AttributeError:
            pass

    def _refresh_pins(self):
        if not self.pins:
            return
        for w in self.pins.winfo_children():
            w.destroy()
        cols = [T["accent"], T["accent2"], "#ff5d73", "#ffb547", "#3dffb0", "#4da3ff", "#c084fc"]
        items = [x for x in self.s["saved"] if x["kind"] in ("playlist", "album")][:7]
        if not items:
            ctk.CTkLabel(self.pins, text="Save a playlist or album\nand it shows up here.", font=self.f_small,
                         text_color=T["faint"], justify="left", anchor="w").pack(fill="x", padx=10, pady=4)
            return
        for i, it in enumerate(items):
            b = ctk.CTkButton(self.pins, text="   " + short(it.get("title"), 22), anchor="w", height=32, width=0,
                              corner_radius=10, fg_color="transparent", hover_color=T["hover"], text_color=T["dim"],
                              font=self.f_body, command=lambda x=it: self.open_collection(x))
            b.pack(fill="x", pady=0)
            ctk.CTkFrame(b, width=8, height=8, corner_radius=4, fg_color=cols[i % len(cols)]).place(x=12, rely=0.5,
                                                                                                    anchor="w")
            b.bind("<Button-3>", lambda e, x=it: self.popup_menu(self._item_menu(0, x), e.x_root, e.y_root))

    def toggle_sidebar(self):
        self.s["sidebar_small"] = not self.s["sidebar_small"]
        self.save_settings()
        self._build_sidebar()
        self.later("home-draw", 120, self.render_home)

    def _sync_nav(self):
        if getattr(self, "flow", False):
            self._nav_tip(None, None)
            for key, (b, ic, dot) in self.nav.items():
                on = key == self.page or (key == "library" and self.page == "collection")
                lab = on and not getattr(self, "_flow_compact", False)
                b.configure(text=(" " + self.nav_labels[key]) if lab else "", width=0 if lab else 38,
                            corner_radius=17 if lab else 12,
                            fg_color=T["accent"] if on else "transparent",
                            hover_color=mix(T["accent"], T["fg"], .15) if on else T["hover"],
                            text_color=T["on_accent"] if on else T["dim"],
                            image=self.icon(ic, T["on_accent"] if on else T["dim"], 18))
            self.root.after_idle(self._fit_flow_search)
            return
        for key, (b, ic, dot) in self.nav.items():
            on = key == self.page or (key == "library" and self.page == "collection")
            b.configure(fg_color=mix(T["side"], T["fg"], .07) if on else "transparent",
                        border_color=T["line"] if on else T["side"],
                        text_color=T["fg"] if on else T["dim"], image=self.icon(ic, T["accent"] if on else T["dim"], 18))
            if dot:
                dot.configure(fg_color=T["accent"] if self.s["eq_enabled"] else
                              (mix(T["side"], T["fg"], .07) if on else T["side"]))

    # ------------------------------------------------ right panel (now playing + up next)
    def _build_panel(self):
        if self.rpanel:
            self.rpanel.destroy()
            self.rpanel = None
        lp = 10 if self.flow else 0
        if not self.s["panel_on"]:
            self.main.grid_configure(padx=(lp, 12))
            return
        self.main.grid_configure(padx=(lp, 6))
        p = self.rpanel = ctk.CTkFrame(self.root, fg_color=T["side"], corner_radius=26 if self.flow else 20,
                                       border_width=1,
                                       border_color=T["line"],
                                       width=284)
        p.grid(row=1, column=2, sticky="nse", padx=(0, 12), pady=(0, 6))
        p.pack_propagate(False)
        sec = ctk.CTkFont(family=HEAD, size=11, weight="bold")
        ctk.CTkLabel(p, text="Now playing", font=sec, text_color=T["faint"], anchor="w").pack(fill="x", padx=20,
                                                                                             pady=(16, 8))
        self.panel_cover = ctk.CTkLabel(p, text="", width=244, height=244, cursor="hand2")
        self.panel_cover.pack(padx=20)
        self.panel_cover.bind("<Button-1>", lambda e: self.show("now"))
        self.panel_title = ctk.CTkLabel(p, text="", font=ctk.CTkFont(family=HEAD, size=16, weight="bold"),
                                        text_color=T["fg"], anchor="w", justify="left", wraplength=240)
        self.panel_title.pack(fill="x", padx=20, pady=(10, 0))
        self.panel_artist = ctk.CTkLabel(p, text="", font=self.f_body, text_color=T["dim"], anchor="w")
        self.panel_artist.pack(fill="x", padx=20)
        ctk.CTkLabel(p, text="Up next", font=sec, text_color=T["faint"], anchor="w").pack(fill="x", padx=20,
                                                                                         pady=(14, 4))
        self.panel_list = ctk.CTkFrame(p, fg_color="transparent")
        self.panel_list.pack(fill="both", expand=True, padx=10)
        self.refresh_panel()

    def toggle_panel(self):
        self.s["panel_on"] = not self.s["panel_on"]
        self.save_settings()
        self._build_panel()
        self.btn_panel.configure(image=self.icon("panel", T["accent"] if self.s["panel_on"] else T["dim"], 18))
        self.later("home-draw", 120, self.render_home)

    def refresh_panel(self):
        if not self.rpanel:
            return
        t = self.current()
        try:
            self.panel_title.configure(text=short(t["title"], 60) if t else "Nothing playing")
            self.panel_artist.configure(text=short(t.get("artist", ""), 34) if t else "")
            self._set_cover(self.panel_cover, t.get("thumb") if t else None, 244)
            for w in self.panel_list.winfo_children():
                w.destroy()
            nxt = self.up_next(7)
            if not nxt:
                ctk.CTkLabel(self.panel_list, text="Nothing queued", font=self.f_small, text_color=T["faint"],
                             anchor="w").pack(fill="x", padx=10)
            for j, it in nxt:
                row = ctk.CTkFrame(self.panel_list, fg_color="transparent", corner_radius=10, height=50)
                row.pack(fill="x", pady=1)
                cov = ctk.CTkLabel(row, text="", width=38, height=38)
                cov.pack(side="left", padx=(8, 10), pady=6)
                self._set_cover(cov, it.get("thumb"), 38)
                tx = ctk.CTkFrame(row, fg_color="transparent")
                tx.pack(side="left", fill="x", expand=True)
                a = ctk.CTkLabel(tx, text=short(it["title"], 22), font=self.f_bold, text_color=T["fg"], anchor="w",
                                 height=17)
                a.pack(fill="x")
                b = ctk.CTkLabel(tx, text=short(it.get("artist", ""), 30), font=self.f_small, text_color=T["dim"],
                                 anchor="w", height=15)
                b.pack(fill="x")
                hov = T["hover"]
                for w in (row, cov, tx, a, b):
                    w.bind("<Enter>", lambda e=None, r_=row: r_.winfo_exists() and r_.configure(fg_color=hov))
                    w.bind("<Leave>", lambda e=None, r_=row: r_.winfo_exists() and r_.configure(fg_color="transparent"))
                    w.bind("<Button-1>", lambda e=None, k=j: self.play_index(k))
        except tk.TclError:
            pass

    def go_page(self, name):
        if name == "home" and self.home_artist:
            self.home_artist, self.artist_stack = None, []
            self.render_home()
            self.hc.yview_moveto(self._home_frac)
        self.show(name)

    def show(self, name):
        if self.page and self.page != "collection":
            self.prev_page = self.page
        for p in self.pages.values():
            p.pack_forget()
        if name in ("now", "lyrics"):
            self.pages[name].pack(fill="both", expand=True)
        elif name == "home":
            self.pages[name].pack(fill="both", expand=True, padx=(18, 6), pady=(16, 8))
        else:
            self.pages[name].pack(fill="both", expand=True, padx=30, pady=(22, 14))
        self.page = name
        self._sync_nav()
        if name == "queue":
            self.refresh_queue()
        elif name == "library":
            self.refresh_library()
        elif name == "settings":
            self.refresh_account()
        elif name == "now":
            self.np.layout()
        elif name == "eq":
            self.eqc.redraw()
        elif name == "wrapped":
            self.refresh_wrapped()
        elif name == "lyrics":
            self.lyr.layout()
        elif name == "home":
            if self.home_data is None:
                self.load_home()
            elif not self.hc.find_all():
                self.render_home()
        self._update_anim()
        self._update_lyr()

    def toast(self, text, ms=3200, action=None):
        try:
            self._toast.show(text, ms, action)
        except (tk.TclError, AttributeError):
            log("toast failed\n" + traceback.format_exc())

    # ------------------------------------------------ pages
    def _page_lyrics(self, f):
        self.lyr = LyricsView(f, self)
        self.lyr.colour = self.cover_col
        self.lyr.c.pack(fill="both", expand=True)

    def _page_home(self, outer):
        wrap = tk.Frame(outer, bg=T["bg"], bd=0, highlightthickness=0)
        wrap.pack(fill="both", expand=True)
        c = self.hc = tk.Canvas(wrap, bg=T["bg"], highlightthickness=0, bd=0, yscrollincrement=1)
        sb = ctk.CTkScrollbar(wrap, command=c.yview, button_color=T["card2"], button_hover_color=T["hover"],
                              fg_color=T["bg"], width=12)
        sb.pack(side="right", fill="y", pady=8)
        c.pack(side="left", fill="both", expand=True)
        c.configure(yscrollcommand=sb.set)
        self.home_wheel = SmoothWheel(c)
        self._H = {"cb": {}, "items": {}, "hover": {}}
        self._hc_gen = 0
        self._home_msg = None
        self.hero_item = self.hero_img = self.hero_col = None
        self._hero_group, self._hero_label = [], ""
        self._fonts = {}
        on_resize(c, lambda: self.later("home-draw", 90, self.render_home))
        c.tag_bind("btn", "<Button-1>", lambda e: self._hc_fire())
        c.tag_bind("it", "<Button-1>", lambda e: self._hc_item(e, "click"))
        c.tag_bind("it", "<Button-3>", lambda e: self._hc_item(e, "menu"))
        c.tag_bind("it", "<Enter>", lambda e: self._hc_item(e, "enter"))
        c.tag_bind("it", "<Leave>", lambda e: self._hc_item(e, "leave"))
        for tg in ("btn", "it"):
            c.tag_bind(tg, "<Enter>", lambda e: c.configure(cursor="hand2"), add="+")
            c.tag_bind(tg, "<Leave>", lambda e: c.configure(cursor=""), add="+")

    # ---- canvas helpers
    def _font(self, size, bold=False, head=False):
        return (HEAD if head else FONT, -max(8, int(size * self.sc)), "bold" if bold else "normal")

    def _fit(self, text, font, maxw):
        text = text or ""
        f = self._fonts.get(font)
        if f is None:
            f = self._fonts[font] = tkfont.Font(font=font)
        if f.measure(text) <= maxw:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid] + "…") <= maxw:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…"

    def _rr(self, w, h, r, fill, outline=None):
        """Cached rounded-rectangle PhotoImage (anti-aliased) on the page background."""
        cache = self.__dict__.setdefault("_rr_cache", {})
        key = (int(w), int(h), int(r), fill, outline, T["bg"])
        if key not in cache:
            S = 3
            w, h = int(w), int(h)
            im = Image.new("RGB", (w * S, h * S), T["bg"])
            ImageDraw.Draw(im).rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=r * S, fill=fill,
                                                 outline=outline, width=S if outline else 0)
            if len(cache) > 300:
                cache.clear()
            cache[key] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))
        self._H.setdefault("refs", []).append(cache[key])
        return cache[key]

    def _hc_button(self, x, y, text, cb, primary=False, anchor="nw", icon=None, h=None, size=13):
        c, sc = self.hc, self.sc
        h = int(h or 36 * sc)
        font = self._font(size, True)
        f = self._fonts.get(font) or self._fonts.setdefault(font, tkfont.Font(font=font))
        iw = int(15 * sc) + int(8 * sc) if icon else 0
        w = int(f.measure(text) + iw + 34 * sc)
        if anchor == "ne":
            x -= w
        tag = f"b{len(self._H['cb'])}"
        self._H["cb"][tag] = cb
        fill = T["fg"] if primary else T["side"]
        img = self._rr(w, h, h // 2 if primary else int(12 * sc), fill, None if primary else T["line"])
        c.create_image(x, y, image=img, anchor="nw", tags=("btn", tag))
        tx = x + 17 * sc
        if icon:
            ic = self.__dict__.setdefault("_hc_icons", {})
            k = (icon, T["fg"], int(15 * sc))
            if k not in ic:
                ic[k] = ImageTk.PhotoImage(draw_icon(icon, T["fg"], size=int(15 * sc), scale=1))
            c.create_image(tx, y + h / 2, image=ic[k], anchor="w", tags=("btn", tag))
            tx += iw
        c.create_text(tx, y + h / 2, text=text, anchor="w", fill=T["bg"] if primary else T["fg"], font=font,
                      tags=("btn", tag))
        return w

    def _hc_fire(self):
        for tg in self.hc.gettags("current"):
            if tg in self._H["cb"]:
                self._H["cb"][tg]()
                return

    def _hc_item(self, e, what):
        c = self.hc
        n = next((int(t[1:]) for t in c.gettags("current") if t[0] == "i" and t[1:].isdigit()), None)
        if n is None or n not in self._H["items"]:
            return
        it, group = self._H["items"][n]
        hv = self._H["hover"].get(n)
        if what == "click":
            self.home_activate(it, group)
        elif what == "menu":
            self.popup_menu(self._item_menu(0, it), e.x_root, e.y_root)
        elif what == "enter":
            if hv and hv[0] == "card":
                c.itemconfigure("hl", image=hv[3])
                c.coords("hl", hv[1], hv[2])
            elif hv and hv[0] == "row":
                c.itemconfigure(hv[1], image=hv[3])
            if it.get("kind") == "song":
                self.later("hover-pf", 180, lambda: self.resolver.resolve(it["id"], prio=2))
        elif what == "leave":
            if hv and hv[0] == "card":
                c.coords("hl", -2000, -2000)
            elif hv and hv[0] == "row":
                c.itemconfigure(hv[1], image=hv[2])

    def _hc_cover(self, item, url, px, circle=False):
        """Cover art into a canvas image item; PhotoImages are cached so redraws are instant."""
        cache = self.__dict__.setdefault("_tk_imgs", {})
        c = self.hc
        rad = px // 2 if circle else max(6, px // 9)
        key = (url, px, circle)
        refs = self._H.setdefault("refs", [])
        if url and key in cache:
            refs.append(cache[key])
            c.itemconfigure(item, image=cache[key])
            return
        pkey = ("ph", px, circle, T.get("name"))
        if pkey not in cache:
            cache[pkey] = ImageTk.PhotoImage(rounded(placeholder_cover(px).convert("RGB"), rad))
        refs.append(cache[pkey])
        c.itemconfigure(item, image=cache[pkey])
        if not url:
            return
        gen = self._hc_gen
        pool = self.__dict__.get("_cov_pool")
        if pool is None:
            import concurrent.futures
            pool = self._cov_pool = concurrent.futures.ThreadPoolExecutor(8)

        def work():
            try:
                r = requests.get(url, timeout=10)
                r.raise_for_status()
                im = square(Image.open(io.BytesIO(r.content)).convert("RGB")).resize((px, px), Image.LANCZOS)
                im = rounded(im, rad)
            except Exception:
                return
            self.ui.put(("call", lambda: done(im)))

        def done(im):
            if key not in cache:
                if len(cache) > 700:
                    for k in list(cache)[:100]:
                        if k[0] != "ph":
                            cache.pop(k, None)
                cache[key] = ImageTk.PhotoImage(im)
            if self._hc_gen == gen:
                try:
                    self._H.setdefault("refs", []).append(cache[key])
                    c.itemconfigure(item, image=cache[key])
                except tk.TclError:
                    pass

        pool.submit(work)

    # ---- hero spotlight
    def _set_hero(self, it, group, label):
        self._hero_group, self._hero_label = group, label
        if self.hero_item and it and self.hero_item.get("id") == it.get("id"):
            return
        self.hero_item, self.hero_img, self.hero_col = it, None, None
        url = hires(it.get("thumb"), 400) if it else None
        if not url:
            return

        def work():
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            return square(Image.open(io.BytesIO(r.content)).convert("RGB")).resize((400, 400), Image.LANCZOS)

        def done(im):
            if self.hero_item is it:
                self.hero_img, self.hero_col = im, cover_colour(im)
                box = self._H.get("hero_box")
                if box:
                    self.hc.delete("hero")
                    self._draw_hero(*box)

        self.task(work, done, fail=lambda m: None)

    def _draw_hero(self, ox, oy, w, h):
        c, sc = self.hc, self.sc
        it = self.hero_item
        if not it:
            return
        self._H["hero_box"] = (ox, oy, w, h)
        imgs = self.__dict__.setdefault("_hero_imgs", {})
        col = self.hero_col or T["accent"]
        light = T.get("light")
        if light:
            a, b = mix("#ffffff", col, .28), mix("#ffffff", T["accent2"], .18)
        else:
            a, b = mix(T["card"], col, .42), mix(T["card"], T["accent2"], .2)
        base = gradient(w, h, a, b)
        glow = Image.new("RGB", (w // 4, h // 4), a)
        ImageDraw.Draw(glow).ellipse([-w * .05, -h * .2, w * .12, h * .2], fill=mix(a, col, .5))
        base = Image.blend(base, glow.filter(ImageFilter.GaussianBlur(h // 10)).resize((w, h)), .5)
        imgs["bg"] = ImageTk.PhotoImage(card_frame(base, int(20 * sc), T["bg"], mix(a, T["fg"], .12)))
        c.create_image(ox, oy, image=imgs["bg"], anchor="nw", tags=("hero",))
        cs = h - int(52 * sc)
        x = ox + int(26 * sc)
        cov = self.hero_img or placeholder_cover(400)
        cov = rounded(cov.convert("RGB").resize((cs, cs), Image.LANCZOS), int(cs * .08))
        imgs["cov"] = ImageTk.PhotoImage(cov)
        tag_play = f"b{len(self._H['cb'])}"
        self._H["cb"][tag_play] = lambda: self.hero_item and self.home_activate(self.hero_item, self._hero_group)
        c.create_image(x, oy + (h - cs) // 2, image=imgs["cov"], anchor="nw", tags=("hero", "btn", tag_play))
        tx = x + cs + int(24 * sc)
        tw = ox + w - tx - 30 * sc
        top = oy + (h - cs) // 2
        label = "Featured" + ("  ·  " + self._hero_label if self._hero_label else "")
        f_chip = self._font(11, True, True)
        label = self._fit(label, f_chip, tw - 30 * sc)
        tid = c.create_text(tx + 12 * sc, top + 14 * sc, text=label, anchor="w", fill=T["fg"], font=f_chip,
                            tags=("hero",))
        bb = c.bbox(tid)
        dark = "#ffffff" if light else "#000000"
        imgs["chip"] = ImageTk.PhotoImage(pill_image(int(bb[2] - bb[0] + 24 * sc), int(24 * sc), mix(a, dark, .35),
                                                     outline=mix(a, T["fg"], .2)))
        c.create_image(tx, top + 2 * sc, image=imgs["chip"], anchor="nw", tags=("hero",))
        c.tag_raise(tid)
        title = it.get("title", "")
        f_t = self._font(26 if len(title) < 34 else 21, True, True)
        t1 = c.create_text(tx, top + 38 * sc, text=self._fit(title, f_t, tw), anchor="nw", fill=T["fg"], font=f_t,
                           tags=("hero",))
        bb = c.bbox(t1)
        sub = " • ".join(x_ for x_ in (it.get("artist"), it.get("kind", "").title() if it.get("kind") != "song"
                                         else it.get("album")) if x_)
        c.create_text(tx, bb[3] + 4 * sc, text=self._fit(sub, self._font(14), tw), anchor="nw",
                      fill=mix(a, T["fg"], .75), font=self._font(14), tags=("hero",))
        by = oy + (h + cs) // 2 - int(36 * sc)
        bx = tx
        for text, primary, fn in (("▶  Play now", True, lambda: self.hero_item and self.home_activate(
                                       self.hero_item, self._hero_group)),
                                  ("◉  Start radio", False, lambda: self.hero_item and self.start_radio(self.hero_item)),
                                  ("Chill mode", False, lambda: (
                                      self.hero_item and self.home_activate(self.hero_item, self._hero_group),
                                      self.root.after(600, lambda: None if self.chill else self.toggle_chill())))):
            if "radio" in text and it.get("kind") != "song":
                continue
            tag = f"b{len(self._H['cb'])}"
            self._H["cb"][tag] = fn
            font = self._font(13, True, True)
            f = self._fonts.get(font) or self._fonts.setdefault(font, tkfont.Font(font=font))
            bw, bh = int(f.measure(text) + 34 * sc), int(36 * sc)
            if primary:
                im, fg = pill_image(bw, bh, T["fg"]), T["bg"]
            else:
                im, fg = pill_image(bw, bh, mix(a, dark, .3), outline=mix(a, T["fg"], .25)), T["fg"]
            imgs[tag] = ImageTk.PhotoImage(im)
            c.create_image(bx, by, image=imgs[tag], anchor="nw", tags=("hero", "btn", tag))
            c.create_text(bx + bw / 2, by + bh / 2, text=text, fill=fg, font=font, tags=("hero", "btn", tag))
            bx += bw + int(10 * sc)

    def _hero_prefetch(self, songs):
        for x in songs[:2]:
            if x.get("kind") == "song":
                self.resolver.resolve(x["id"], prio=2)

    def load_home(self, force=False):
        if self.home_loading:
            return
        self.home_loading = True
        if force or self.home_data is None:
            self._home_msg = "Loading your recommendations…"
            self.render_home()
        hist = list(self.s["history"])

        def radio(seed, n=24):
            wp = self.yt().get_watch_playlist(videoId=seed["id"], radio=True, limit=n)
            return [t for t in (track_from(x) for x in wp.get("tracks", [])) if t and t["id"] != seed["id"]]

        def work():
            shelves = []
            if hist:
                try:
                    tr = radio(hist[0])
                    if tr:
                        shelves.append({"title": "Mixed for you", "sub": f"Because you played {hist[0]['title']}",
                                        "items": tr})
                    if len(hist) > 3:
                        seed = random.choice(hist[2:20])
                        tr = radio(seed)
                        if tr:
                            shelves.append({"title": "Discover", "sub": f"Inspired by {seed.get('artist') or seed['title']}",
                                            "items": tr})
                except Exception:
                    log("mix failed\n" + traceback.format_exc())
            try:
                for sh in self.yt().get_home(limit=10):
                    items = [x for x in (item_from_home(r) for r in sh.get("contents") or []) if x]
                    if items:
                        shelves.append({"title": sh.get("title") or "", "items": items})
            except Exception:
                log("home failed\n" + traceback.format_exc())
            moods = []
            try:
                for sec, cats in self.yt().get_mood_categories().items():
                    moods += [(c["title"], c["params"]) for c in cats if c.get("params")]
            except Exception:
                log("moods failed\n" + traceback.format_exc())
            return {"shelves": shelves, "moods": moods[:12]}

        def done(data):
            self.home_loading = False
            self.home_data = data
            self._home_msg = None
            self.render_home()

        def fail(m):
            self.home_loading = False
            self.home_data = {"shelves": [], "moods": [], "error": m}
            self._home_msg = None
            self.render_home()

        self.task(work, done, fail)

    def render_home(self):
        c, sc = self.hc, self.sc
        try:
            W = c.winfo_width()
        except tk.TclError:
            return
        if W < 200:
            return
        frac = c.yview()[0]
        c.delete("all")
        self._hc_gen += 1
        H = self._H = {"cb": {}, "items": {}, "hover": {}}
        if self.home_artist:
            self._render_artist(W, frac)
            return
        pad = int(24 * sc)
        x0, x1 = pad, W - pad
        y = int(20 * sc)
        c.create_image(-2000, -2000, image=self._rr(10, 10, 4, T["bg"]), anchor="nw", tags=("hl",))
        c.create_text(x0, y, text=greeting(), anchor="nw", fill=T["fg"], font=self._font(30, True, True))
        self._hc_button(x1, y + 4 * sc, "Refresh mix", lambda: self.load_home(force=True), anchor="ne",
                        icon="refresh", h=38 * sc)
        y += int(46 * sc)
        c.create_text(x0, y, text="Fresh picks from YouTube Music, tuned to what you've been playing.", anchor="nw",
                      fill=T["dim"], font=self._font(13))
        y += int(36 * sc)
        n_items = 0

        def add_item(it, group):
            nonlocal n_items
            n_items += 1
            H["items"][n_items] = (it, group)
            return f"i{n_items}"

        if self._home_msg or self.home_data is None:
            c.create_text(x0, y + 10 * sc, text=self._home_msg or "Loading your recommendations…", anchor="nw",
                          fill=T["dim"], font=self._font(14))
            c.configure(scrollregion=(0, 0, W, y + 60 * sc))
            return
        data = self.home_data
        # mood chips
        cx = x0
        chip_h = int(32 * sc)
        chips = [("All", None)] + list(data.get("moods", []))
        for title, params in chips:
            on = (title == "All" and not self.home_mood) or bool(self.home_mood and self.home_mood.get("title") == title)
            font = self._font(13, True)
            f = self._fonts.get(font) or self._fonts.setdefault(font, tkfont.Font(font=font))
            cw = int(f.measure(title) + 34 * sc)
            if cx + cw > x1:
                break
            tag = f"b{len(H['cb'])}"
            H["cb"][tag] = (lambda: self.open_mood(None, None)) if params is None else \
                (lambda t=title, pr=params: self.open_mood(t, pr))
            img = self._rr(cw, chip_h, chip_h // 2, T["fg"] if on else T["side"], None if on else T["line"])
            c.create_image(cx, y, image=img, anchor="nw", tags=("btn", tag))
            c.create_text(cx + cw / 2, y + chip_h / 2, text=title, fill=T["bg"] if on else T["fg"], font=font,
                          tags=("btn", tag))
            cx += cw + int(8 * sc)
        y += chip_h + int(18 * sc)
        # choose the spotlight + quick picks
        data_shelves = list(data["shelves"])
        song_shelf = next((sh for sh in data_shelves if "quick" in sh["title"].lower()
                           and sum(1 for x in sh["items"] if x["kind"] == "song") >= 4), None)
        if not song_shelf:
            song_shelf = next((sh for sh in data_shelves if sum(1 for x in sh["items"] if x["kind"] == "song") >= 4),
                              None)
        card_w = int(164 * sc)
        n = max(3, int((x1 - x0 + 6 * sc) // (card_w + 6 * sc)))
        recent = [dict(x) for x in self.s["history"][:n * 2]]
        if not song_shelf and recent:
            song_shelf = {"title": "Jump back in", "items": recent}
            recent = []
        if self.home_mood and self.home_mood["items"]:
            self._set_hero(self.home_mood["items"][0], self.home_mood["items"], self.home_mood["title"])
        elif song_shelf:
            songs = [x for x in song_shelf["items"] if x["kind"] == "song"]
            self._set_hero(songs[0], songs, song_shelf["title"])
            self._hero_prefetch(songs)
        else:
            self.hero_item = None
        if self.hero_item:
            hh = int(196 * sc)
            self._draw_hero(x0, y, x1 - x0, hh)
            y += hh + int(26 * sc)
        shelves = [self.home_mood] if self.home_mood else []
        if song_shelf and not self.home_mood:
            songs = [x for x in song_shelf["items"] if x["kind"] == "song"][:12]
            name = song_shelf["title"] if song_shelf["title"] != "Mixed for you" else "Quick picks"
            tid = c.create_text(x0, y, text=name, anchor="nw", fill=T["fg"], font=self._font(20, True, True))
            bb = c.bbox(tid)
            c.create_text(bb[2] + 12 * sc, bb[3] - 4 * sc, text=self._fit(song_shelf.get("sub") or "Instant stream",
                                                                          self._font(11), x1 - bb[2] - 140 * sc),
                          anchor="sw", fill=T["faint"], font=self._font(11))
            tag = f"b{len(H['cb'])}"
            H["cb"][tag] = lambda: self.home_activate(songs[0], songs)
            c.create_text(x1 - 4 * sc, (bb[1] + bb[3]) / 2, text="Play all  →", anchor="e", fill=T["dim"],
                          font=self._font(13, True), tags=("btn", tag))
            y = bb[3] + int(12 * sc)
            cols = 2 if (x1 - x0) / sc < 1150 else 3
            gap = int(10 * sc)
            rw = (x1 - x0 - gap * (cols - 1)) / cols
            rh = int(64 * sc)
            base_img = self._rr(rw, rh, int(14 * sc), mix(T["bg"], T["fg"], .03), T["line"])
            hov_img = self._rr(rw, rh, int(14 * sc), mix(T["bg"], T["fg"], .08), mix(T["line"], T["fg"], .2))
            cov = int(46 * sc)
            for j, it in enumerate(songs[:cols * (4 if cols == 2 else 3)]):
                rx = x0 + (j % cols) * (rw + gap)
                ry = y + (j // cols) * (rh + gap)
                tg = add_item(it, songs)
                bg_id = c.create_image(rx, ry, image=base_img, anchor="nw", tags=("it", tg))
                H["hover"][int(tg[1:])] = ("row", bg_id, base_img, hov_img)
                ci = c.create_image(rx + 9 * sc, ry + (rh - cov) / 2, anchor="nw", tags=("it", tg))
                self._hc_cover(ci, it.get("thumb"), cov)
                tx = rx + 9 * sc + cov + 12 * sc
                dur = it.get("dur") or ""
                c.create_text(rx + rw - 16 * sc, ry + rh / 2, text=dur, anchor="e", fill=T["faint"],
                              font=self._font(12), tags=("it", tg))
                tw = rw - (tx - rx) - 70 * sc
                c.create_text(tx, ry + rh / 2 - 2 * sc, text=self._fit(it.get("title"), self._font(13, True), tw),
                              anchor="sw", fill=T["fg"], font=self._font(13, True), tags=("it", tg))
                c.create_text(tx, ry + rh / 2 + 1 * sc, text=self._fit(it.get("artist") or "", self._font(11), tw),
                              anchor="nw", fill=T["dim"], font=self._font(11), tags=("it", tg))
            rows = (min(len(songs), cols * (4 if cols == 2 else 3)) + cols - 1) // cols
            y += rows * (rh + gap) + int(16 * sc)
            data_shelves = [sh for sh in data_shelves if sh is not song_shelf]
        if recent:
            shelves.append({"title": "Jump back in", "sub": "Recently played", "items": recent})
        shelves += data_shelves
        if not shelves and not song_shelf:
            msg = ("Couldn't reach YouTube Music: " + data["error"]) if data.get("error") else \
                "Play a few songs and your mixes will show up here."
            c.create_text(x0, y, text=msg, anchor="nw", fill=T["dim"], font=self._font(14), width=x1 - x0)
            y += int(60 * sc)
        px = int(144 * sc)
        ch = int(px + 66 * sc)
        hl_img = self._rr(card_w, ch, int(16 * sc), mix(T["bg"], T["fg"], .06))
        step = card_w + int(6 * sc)
        for sh in shelves:
            y += int(8 * sc)
            tid = c.create_text(x0, y, text=sh["title"], anchor="nw", fill=T["fg"], font=self._font(20, True, True))
            if sh.get("sub"):
                bb = c.bbox(tid)
                c.create_text(bb[2] + 12 * sc, bb[3] - 4 * sc, text=self._fit(sh["sub"], self._font(11),
                                                                              x1 - bb[2] - 20 * sc),
                              anchor="sw", fill=T["faint"], font=self._font(11))
            y += int(36 * sc)
            for j, it in enumerate(sh["items"][:n]):
                cx = x0 - 10 * sc + j * step
                tg = add_item(it, sh["items"])
                H["hover"][int(tg[1:])] = ("card", cx, y, hl_img)
                ci = c.create_image(cx + 10 * sc, y + 10 * sc, anchor="nw", tags=("it", tg))
                self._hc_cover(ci, it.get("thumb"), px, circle=it.get("kind") == "artist")
                sub = it.get("artist") or it.get("kind", "").title()
                if it.get("kind") in ("playlist", "album") and sub and it["kind"].title() not in sub:
                    sub = f"{it['kind'].title()} · {sub}"
                c.create_text(cx + 10 * sc, y + 10 * sc + px + 8 * sc, anchor="nw", fill=T["fg"],
                              text=self._fit(it.get("title"), self._font(13, True), px), font=self._font(13, True),
                              tags=("it", tg))
                c.create_text(cx + 10 * sc, y + 10 * sc + px + 28 * sc, anchor="nw", fill=T["dim"],
                              text=self._fit(sub, self._font(11), px), font=self._font(11), tags=("it", tg))
            y += ch + int(10 * sc)
        c.tag_lower("hl")
        c.configure(scrollregion=(0, 0, W, y + 30 * sc))
        c.yview_moveto(frac)

    def home_activate(self, it, group):
        if it["kind"] == "song":
            songs = [dict(x) for x in group if x.get("kind") == "song"]
            self.queue = songs
            self.play_index(next((i for i, x in enumerate(songs) if x["id"] == it["id"]), 0))
        elif it["kind"] == "artist":
            self.open_artist(it)
        else:
            self.open_collection(it)

    # ---- artist page
    def open_artist(self, it):
        if not it or not it.get("id"):
            return
        if self.home_artist:
            if self.home_artist["item"].get("id") == it["id"]:
                self.show("home")
                return
            self.home_artist["frac"] = self.hc.yview()[0]
            self.artist_stack.append(self.home_artist)
        else:
            self._artist_back = self.page if self.page not in (None, "collection") else "home"
            if self.page == "collection":
                self._artist_back = "collection"
            self._home_frac = self.hc.yview()[0] if self.hc.find_all() else 0.0
        st = self.home_artist = {"item": dict(it), "data": None, "img": None, "col": None, "frac": 0.0}
        self.show("home")
        self.hc.yview_moveto(0)
        self.render_home()
        aid = it["id"]

        def album_items(sec, kind):
            if not sec:
                return []
            rows = sec.get("results") or []
            if sec.get("browseId") and sec.get("params"):
                try:
                    rows = self.yt().get_artist_albums(sec["browseId"], sec["params"], limit=60) or rows
                except Exception:
                    log("artist albums failed\n" + traceback.format_exc())
            out = []
            for r in rows:
                bid = r.get("browseId")
                if not bid:
                    continue
                kind_txt = r.get("type") or kind
                sub = " · ".join(str(x) for x in (r.get("year"), kind_txt) if x)
                out.append({"kind": "album", "id": bid, "title": r.get("title") or "Album", "artist": sub,
                            "dur": str(r.get("year") or ""), "thumb": pick_thumb(r.get("thumbnails"), 300)})
            return out

        def fallback(err):
            """Not a regular artist page (small artists and plain YouTube channels use other page layouts the
            library can't read): show the channel's uploads, or failing that, search by name."""
            yt = self.yt()
            name = it.get("title") or "Artist"
            songs, albums, lists, facts = [], [], [], "YouTube channel"
            try:
                u = yt.get_user(aid)
                name = u.get("name") or name
                vids = u.get("videos") or {}
                rows = vids.get("results") or []
                if vids.get("params"):
                    try:
                        rows = yt.get_user_videos(aid, vids["params"]) or rows
                    except Exception:
                        log("user videos failed\n" + traceback.format_exc())
                songs = [dict(t, artist=t.get("artist") or name, aid=aid)
                         for t in (track_from(x) for x in rows) if t]
                for x in (u.get("playlists") or {}).get("results") or []:
                    if x.get("playlistId"):
                        lists.append({"kind": "playlist", "id": x["playlistId"], "title": x.get("title") or "Playlist",
                                      "artist": "Playlist", "thumb": pick_thumb(x.get("thumbnails"), 300)})
            except Exception:
                log("artist page fallback (channel) failed\n" + traceback.format_exc())
            if not songs:
                key = name.lower()
                try:
                    found = [t for t in (track_from(x) for x in yt.search(name, filter="songs", limit=40)) if t]
                    mine = [t for t in found if key in (t.get("artist") or "").lower()]
                    songs = mine or found[:20]
                    facts = "Songs found for this artist" if mine else "Search results"
                except Exception:
                    log("artist search fallback failed\n" + traceback.format_exc())
                try:
                    for r in yt.search(name, filter="albums", limit=20):
                        x = item_from_search(r, "albums")
                        if x and key in (x.get("artist") or "").lower():
                            albums.append(x)
                except Exception:
                    log("artist album search failed\n" + traceback.format_exc())
            if not (songs or albums or lists):
                raise RuntimeError(err)
            return {"name": name, "facts": facts, "desc": "", "thumb": it.get("thumb"), "songs": songs,
                    "songs_pid": "", "albums": albums, "singles": [], "related": [], "playlists": lists}

        def work():
            try:
                return full()
            except Exception as e:
                log(f"artist page for {aid} failed ({e!r}), trying fallbacks\n" + traceback.format_exc())
                return fallback(str(e))

        def full():
            a = self.yt().get_artist(aid)
            name = a.get("name") or it.get("title") or "Artist"
            songs_sec = a.get("songs") or {}
            songs = [t for t in (track_from(x) for x in songs_sec.get("results") or []) if t]
            pid = songs_sec.get("browseId") or ""
            pid = pid[2:] if pid.startswith("VL") else pid
            if pid:
                try:   # the full "top songs" playlist: the artist page itself only lists 5
                    more = [t for t in (track_from(x) for x in self.yt().get_playlist(pid, limit=40)
                                        .get("tracks") or []) if t]
                    if len(more) > len(songs):
                        songs = more
                except Exception:
                    log("artist songs failed\n" + traceback.format_exc())
            for t in songs:
                t["aid"] = t.get("aid") or aid
            related = []
            for r in (a.get("related") or {}).get("results") or []:
                if r.get("browseId"):
                    subs = r.get("subscribers")
                    related.append({"kind": "artist", "id": r["browseId"], "title": r.get("title") or "Artist",
                                    "artist": f"{subs} subscribers" if subs else "Artist",
                                    "thumb": pick_thumb(r.get("thumbnails"), 300)})
            facts = []
            if a.get("monthlyListeners"):
                facts.append(f"{a['monthlyListeners']} monthly listeners")
            if a.get("subscribers"):
                facts.append(f"{a['subscribers']} subscribers")
            if not facts and a.get("views"):
                facts.append(a["views"])
            return {"name": name, "facts": " · ".join(facts), "desc": (a.get("description") or "").strip(),
                    "thumb": pick_thumb(a.get("thumbnails"), 600) or it.get("thumb"),
                    "songs": songs, "songs_pid": pid, "albums": album_items(a.get("albums"), "Album"),
                    "singles": album_items(a.get("singles"), "Single"), "related": related}

        def done(data):
            if self.home_artist is not st:
                return
            st["data"] = data
            st["item"].update({"title": data["name"], "thumb": data["thumb"] or st["item"].get("thumb")})
            self.render_home()
            url = hires(data["thumb"], 500) if data["thumb"] else None
            if url:
                def img():
                    r = requests.get(url, timeout=10)
                    r.raise_for_status()
                    return square(Image.open(io.BytesIO(r.content)).convert("RGB")).resize((500, 500), Image.LANCZOS)

                def got(im):
                    if self.home_artist is st:
                        st["img"], st["col"] = im, cover_colour(im)
                        self.render_home()
                self.task(img, got, fail=lambda m: None)
            for t in data["songs"][:2]:
                self.resolver.resolve(t["id"], prio=2)

        def fail(m):
            if self.home_artist is st:
                st["data"] = {"error": m}
                self.render_home()

        self.task(work, done, fail)

    def artist_back(self):
        if self.artist_stack:
            self.home_artist = self.artist_stack.pop()
            self.render_home()
            self.hc.yview_moveto(self.home_artist.get("frac", 0.0))
            return
        self.home_artist = None
        back = self._artist_back
        self.render_home()
        self.hc.yview_moveto(self._home_frac)
        if back and back != "home":
            self.show(back)

    def go_to_artist(self, t):
        """Open the artist of a song: by id when we have it, otherwise look the name up."""
        if not t:
            return
        name = re.split(r",| & | x | feat\.? | ft\.? ", t.get("artist") or "", flags=re.I)[0].strip()
        if t.get("aid"):
            self.open_artist({"kind": "artist", "id": t["aid"], "title": name or "Artist"})
            return
        if not name:
            return
        self.toast(f"Looking up {short(name, 40)}…", 1500)

        def work():
            for r in self.yt().search(name, filter="artists", limit=5):
                if r.get("browseId"):
                    return {"kind": "artist", "id": r["browseId"], "title": r.get("artist") or name,
                            "thumb": pick_thumb(r.get("thumbnails"), 300)}
            return None

        self.task(work, lambda it: self.open_artist(it) if it else self.toast(f"Couldn't find {name}"))

    def _hc_add(self, it, group):
        n = len(self._H["items"]) + 1
        self._H["items"][n] = (it, group)
        return f"i{n}"

    def _hc_rows(self, songs, x0, x1, y, max_rows=4, numbered=False):
        """Song rows in a 2-3 column grid (Quick picks style). Returns the new y."""
        c, sc, H = self.hc, self.sc, self._H
        cols = 2 if (x1 - x0) / sc < 1150 else 3
        gap = int(10 * sc)
        rw = (x1 - x0 - gap * (cols - 1)) / cols
        rh = int(64 * sc)
        base_img = self._rr(rw, rh, int(14 * sc), mix(T["bg"], T["fg"], .03), T["line"])
        hov_img = self._rr(rw, rh, int(14 * sc), mix(T["bg"], T["fg"], .08), mix(T["line"], T["fg"], .2))
        cov = int(46 * sc)
        shown = songs[:cols * max_rows]
        for j, it in enumerate(shown):
            # numbered lists read top-to-bottom per column, like a chart
            if numbered:
                per = (len(shown) + cols - 1) // cols
                col, row = j // per, j % per
            else:
                col, row = j % cols, j // cols
            rx = x0 + col * (rw + gap)
            ry = y + row * (rh + gap)
            tg = self._hc_add(it, songs)
            bg_id = c.create_image(rx, ry, image=base_img, anchor="nw", tags=("it", tg))
            H["hover"][int(tg[1:])] = ("row", bg_id, base_img, hov_img)
            lx = rx + 9 * sc
            if numbered:
                c.create_text(lx + 11 * sc, ry + rh / 2, text=str(j + 1), fill=T["faint"], font=self._font(13, True),
                              tags=("it", tg))
                lx += 26 * sc
            ci = c.create_image(lx, ry + (rh - cov) / 2, anchor="nw", tags=("it", tg))
            self._hc_cover(ci, it.get("thumb"), cov)
            tx = lx + cov + 12 * sc
            c.create_text(rx + rw - 16 * sc, ry + rh / 2, text=it.get("dur") or "", anchor="e", fill=T["faint"],
                          font=self._font(12), tags=("it", tg))
            tw = rw - (tx - rx) - 70 * sc
            c.create_text(tx, ry + rh / 2 - 2 * sc, text=self._fit(it.get("title"), self._font(13, True), tw),
                          anchor="sw", fill=T["fg"], font=self._font(13, True), tags=("it", tg))
            sub = it.get("album") if numbered and it.get("album") else (it.get("artist") or "")
            c.create_text(tx, ry + rh / 2 + 1 * sc, text=self._fit(sub, self._font(11), tw),
                          anchor="nw", fill=T["dim"], font=self._font(11), tags=("it", tg))
        rows = (len(shown) + cols - 1) // cols
        return y + rows * (rh + gap) + int(16 * sc)

    def _hc_cards(self, items, x0, x1, y, max_rows=1):
        """Cover cards, wrapping onto up to max_rows rows. Returns the new y."""
        c, sc, H = self.hc, self.sc, self._H
        card_w = int(164 * sc)
        px = int(144 * sc)
        ch = int(px + 66 * sc)
        step = card_w + int(6 * sc)
        n = max(3, int((x1 - x0 + 6 * sc) // step))
        hl_img = self._rr(card_w, ch, int(16 * sc), mix(T["bg"], T["fg"], .06))
        shown = items[:n * max_rows]
        for j, it in enumerate(shown):
            cx = x0 - 10 * sc + (j % n) * step
            cy = y + (j // n) * (ch + int(4 * sc))
            tg = self._hc_add(it, items)
            H["hover"][int(tg[1:])] = ("card", cx, cy, hl_img)
            ci = c.create_image(cx + 10 * sc, cy + 10 * sc, anchor="nw", tags=("it", tg))
            self._hc_cover(ci, it.get("thumb"), px, circle=it.get("kind") == "artist")
            sub = it.get("artist") or it.get("kind", "").title()
            c.create_text(cx + 10 * sc, cy + 10 * sc + px + 8 * sc, anchor="nw", fill=T["fg"],
                          text=self._fit(it.get("title"), self._font(13, True), px), font=self._font(13, True),
                          tags=("it", tg))
            c.create_text(cx + 10 * sc, cy + 10 * sc + px + 28 * sc, anchor="nw", fill=T["dim"],
                          text=self._fit(sub, self._font(11), px), font=self._font(11), tags=("it", tg))
        rows = (len(shown) + n - 1) // n
        return y + rows * (ch + int(4 * sc)) + int(10 * sc), len(items) > len(shown)

    def _hc_heading(self, x0, x1, y, title, sub=None, action=None, action_text=None):
        c, sc = self.hc, self.sc
        tid = c.create_text(x0, y, text=title, anchor="nw", fill=T["fg"], font=self._font(20, True, True))
        bb = c.bbox(tid)
        if sub:
            c.create_text(bb[2] + 12 * sc, bb[3] - 4 * sc, text=self._fit(sub, self._font(11), x1 - bb[2] - 160 * sc),
                          anchor="sw", fill=T["faint"], font=self._font(11))
        if action:
            tag = f"b{len(self._H['cb'])}"
            self._H["cb"][tag] = action
            c.create_text(x1 - 4 * sc, (bb[1] + bb[3]) / 2, text=action_text, anchor="e", fill=T["dim"],
                          font=self._font(13, True), tags=("btn", tag))
        return bb[3] + int(12 * sc)

    def _render_artist(self, W, frac):
        c, sc = self.hc, self.sc
        st = self.home_artist
        it, data = st["item"], st["data"]
        pad = int(24 * sc)
        x0, x1 = pad, W - pad
        y = int(16 * sc)
        c.create_image(-2000, -2000, image=self._rr(10, 10, 4, T["bg"]), anchor="nw", tags=("hl",))
        self._hc_button(x0, y, "Back", self.artist_back, icon="back", h=34 * sc)
        y += int(50 * sc)
        # ---- header banner
        hh = int(220 * sc)
        w = x1 - x0
        col = st.get("col") or T["accent"]
        light = T.get("light")
        a = mix("#ffffff", col, .3) if light else mix(T["card"], col, .5)
        b = mix("#ffffff", T["accent2"], .15) if light else mix(T["card"], T["accent2"], .18)
        imgs = st.setdefault("imgs", {})
        key = (w, hh, a, b, T["bg"])
        if imgs.get("bg_key") != key:
            base = gradient(w, hh, a, b)
            imgs["bg"] = ImageTk.PhotoImage(card_frame(base, int(22 * sc), T["bg"], mix(a, T["fg"], .12)))
            imgs["bg_key"] = key
        c.create_image(x0, y, image=imgs["bg"], anchor="nw")
        cs = hh - int(48 * sc)
        px_ = x0 + int(28 * sc)
        ck = (cs, id(st.get("img")))
        if imgs.get("cov_key") != ck:
            src = st.get("img") or placeholder_cover(400)
            im = src.convert("RGB").resize((cs, cs), Image.LANCZOS)
            imgs["cov"] = ImageTk.PhotoImage(rounded(im, cs // 2))
            imgs["cov_key"] = ck
        c.create_image(px_, y + (hh - cs) // 2, image=imgs["cov"], anchor="nw")
        tx = px_ + cs + int(28 * sc)
        tw = x1 - tx - 28 * sc
        top = y + (hh - cs) // 2
        c.create_text(tx, top, text="ARTIST", anchor="nw", fill=mix(a, T["fg"], .7), font=self._font(11, True, True))
        name = (data or {}).get("name") or it.get("title") or "Artist"
        f_name = self._font(34 if len(name) < 22 else 26, True, True)
        t1 = c.create_text(tx, top + 18 * sc, text=self._fit(name, f_name, tw), anchor="nw", fill=T["fg"], font=f_name)
        ty = c.bbox(t1)[3] + 4 * sc
        facts = (data or {}).get("facts") or ""
        if facts:
            c.create_text(tx, ty, text=self._fit(facts, self._font(13), tw), anchor="nw", fill=mix(a, T["fg"], .8),
                          font=self._font(13))
            ty += 22 * sc
        desc = (data or {}).get("desc") or ""
        if desc:
            first = re.split(r"(?<=[.!?])\s", desc.replace("\n", " "), maxsplit=2)
            snippet = " ".join(first[:2])
            if len(snippet) > 220:
                snippet = snippet[:217].rsplit(" ", 1)[0] + "…"
            limit = y + hh - int(24 * sc) - int(36 * sc) - int(10 * sc)   # top of the buttons, minus a gap
            if limit - ty > 18 * sc:
                did = c.create_text(tx, ty + 4 * sc, text=snippet, anchor="nw", fill=mix(a, T["fg"], .62),
                                    font=self._font(12), width=tw)
                for _ in range(30):   # shorten a long bio until it stays clear of the buttons
                    bb = c.bbox(did)
                    if not bb or bb[3] <= limit or len(snippet) < 20:
                        break
                    snippet = snippet[:int(len(snippet) * .8)].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
                    c.itemconfigure(did, text=snippet)
                bb = c.bbox(did)
                if bb and bb[3] > limit:
                    c.delete(did)
        songs = (data or {}).get("songs") or []
        by = y + hh - int(24 * sc) - int(36 * sc)
        bx = tx
        dark = "#ffffff" if light else "#000000"
        btns = []
        if songs:
            btns = [("▶  Play", True, lambda: self._artist_play(False)),
                    ("Shuffle", False, lambda: self._artist_play(True)),
                    ("◉  Radio", False, lambda: self.start_radio(songs[0]))]
        for text, primary, fn in btns:
            tag = f"b{len(self._H['cb'])}"
            self._H["cb"][tag] = fn
            font = self._font(13, True, True)
            f = self._fonts.get(font) or self._fonts.setdefault(font, tkfont.Font(font=font))
            bw, bh = int(f.measure(text) + 34 * sc), int(36 * sc)
            k = ("btn", text, bw, bh, a, primary)
            if k not in imgs:
                im = pill_image(bw, bh, T["fg"]) if primary else \
                    pill_image(bw, bh, mix(a, dark, .3), outline=mix(a, T["fg"], .25))
                imgs[k] = ImageTk.PhotoImage(im)
            c.create_image(bx, by, image=imgs[k], anchor="nw", tags=("btn", tag))
            c.create_text(bx + bw / 2, by + bh / 2, text=text, fill=T["bg"] if primary else T["fg"], font=font,
                          tags=("btn", tag))
            bx += bw + int(10 * sc)
        y += hh + int(28 * sc)
        if data is None:
            c.create_text(x0, y, text="Loading songs and albums…", anchor="nw", fill=T["dim"], font=self._font(14))
            c.configure(scrollregion=(0, 0, W, y + 60 * sc))
            return
        if data.get("error"):
            c.create_text(x0, y, text="YouTube Music didn't return a page for this artist, and searching for their songs found "
                          "nothing either. (" + short(str(data["error"]), 80) + ")", anchor="nw", fill=T["dim"],
                          font=self._font(14), width=x1 - x0)
            c.configure(scrollregion=(0, 0, W, y + 80 * sc))
            return
        if songs:
            pid = data.get("songs_pid")
            more = (lambda: self.open_collection({"kind": "playlist", "id": pid, "title": f"{name}: top songs",
                                                  "artist": name, "thumb": it.get("thumb")})) if pid else None
            y = self._hc_heading(x0, x1, y, "Top songs" if pid else "Songs",
                                 f"{len(songs)} songs" if len(songs) > 5 else None,
                                 more, "See all  →")
            y = self._hc_rows(songs, x0, x1, y, max_rows=5, numbered=True)
        for title, key, rows in (("Albums", "albums", 2), ("Singles & EPs", "singles", 1),
                                 ("Playlists", "playlists", 1), ("Fans also like", "related", 1)):
            items = data.get(key) or []
            if not items:
                continue
            open_ = st.setdefault("open", set())
            expanded = key in open_

            def toggle(k=key):
                (open_.discard if k in open_ else open_.add)(k)
                self.render_home()
            y += int(6 * sc)
            hy = y
            y = self._hc_heading(x0, x1, y, title, f"{len(items)}" if len(items) > 1 else None)
            y, cut = self._hc_cards(items, x0, x1, y, max_rows=99 if expanded else rows)
            if cut or expanded:
                tag = f"b{len(self._H['cb'])}"
                self._H["cb"][tag] = toggle
                c.create_text(x1 - 4 * sc, hy + 14 * sc, text="Show less" if expanded else "Show all  →",
                              anchor="e", fill=T["dim"], font=self._font(13, True), tags=("btn", tag))
        if not songs and not any(data.get(k) for k in ("albums", "singles", "playlists", "related")):
            c.create_text(x0, y, text="Nothing to show for this artist yet.", anchor="nw", fill=T["dim"],
                          font=self._font(14))
            y += int(40 * sc)
        c.tag_lower("hl")
        c.configure(scrollregion=(0, 0, W, y + 30 * sc))
        c.yview_moveto(frac)

    def _artist_play(self, shuffle):
        st = self.home_artist
        songs = [dict(x) for x in ((st or {}).get("data") or {}).get("songs") or []]
        if not songs:
            return
        if shuffle:
            random.shuffle(songs)
        self.queue = songs
        self.play_index(0)

    def open_mood(self, title, params):
        if title is None or (self.home_mood and self.home_mood.get("title") == title):
            self.home_mood = None
            self.render_home()
            return
        self.toast(f"Loading {title}…", 1500)

        def work():
            return [x for x in (item_from_home(r) for r in self.yt().get_mood_playlists(params)) if x]

        def done(items):
            self.home_mood = {"title": title, "sub": "Playlists for this mood", "items": items}
            self.render_home()

        self.task(work, done)

    def _page_now(self, f):
        self.np = NowPlaying(f, self)
        self.np.c.pack(fill="both", expand=True)

    def _page_search(self, f):
        self.heading(f, "Search", "Type in the search bar at the top (Ctrl+K). Paste a YouTube link to open it.").pack(
            fill="x")
        self.search_kind = self.segmented(f, ["Songs", "Videos", "Playlists", "Albums"], lambda v: self.do_search())
        self.search_kind.set("Songs")
        self.search_kind.pack(anchor="w", pady=(14, 12))
        self.search_list = ItemList(f, self, self._activate_item, menu=self._item_menu, extra_heading="TIME")
        self.search_list.pack(fill="both", expand=True)
        self.search_list.message("Search for something to get started.")

    def _page_collection(self, f):
        head = ctk.CTkFrame(f, fg_color="transparent")
        head.pack(fill="x", pady=(0, 14))
        self.icon_btn(head, "back", lambda: self.show(self.prev_page), size=18).pack(side="left", anchor="n")
        self.coll_cover = ctk.CTkLabel(head, text="", width=160, height=160)
        self.coll_cover.pack(side="left", padx=(6, 22))
        info = ctk.CTkFrame(head, fg_color="transparent")
        info.pack(side="left", fill="both", expand=True)
        self.coll_kind = ctk.CTkLabel(info, text="PLAYLIST", font=ctk.CTkFont(family=HEAD, size=12, weight="bold"),
                                      text_color=T["accent"], anchor="w")
        self.coll_kind.pack(anchor="w", pady=(16, 0))
        self.coll_title = ctk.CTkLabel(info, text="", font=self.f_title, text_color=T["fg"], anchor="w", justify="left")
        self.coll_title.pack(anchor="w")
        self.coll_sub = ctk.CTkLabel(info, text="", font=self.f_body, text_color=T["dim"], anchor="w")
        self.coll_sub.pack(anchor="w")
        btns = ctk.CTkFrame(info, fg_color="transparent")
        btns.pack(anchor="w", pady=(12, 0))
        self.pill(btns, "Play", lambda: self.play_collection(), primary=True, icon="play").pack(side="left")
        self.pill(btns, "Shuffle", lambda: self.play_collection(shuffle=True), icon="shuffle").pack(side="left", padx=8)
        self.coll_save = self.pill(btns, "Save", self.toggle_save_collection, icon="heart")
        self.coll_save.pack(side="left")
        self.pill(btns, "Copy link", lambda: self.coll and self.copy_link(self.coll["item"]),
                  icon="link").pack(side="left", padx=8)
        self.pill(btns, "Download", lambda: self.download_collection(), icon="download").pack(side="left")
        self.coll_list = ItemList(f, self, lambda i, it: self.play_collection(start=i), menu=self._item_menu,
                                  extra_heading="TIME")
        self.coll_list.pack(fill="both", expand=True)

    def _page_library(self, f):
        self.heading(f, "Library", "Your saved songs, playlists and albums.").pack(fill="x")
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))
        self.link_entry = self.entry(row, "Paste a YouTube / YouTube Music link (song, playlist or album) to save it")
        self.link_entry.pack(side="left", fill="x", expand=True)
        self.link_entry.bind("<Return>", lambda e: self.add_link())
        self.pill(row, "Save link", self.add_link, primary=True, icon="link").pack(side="left", padx=(10, 0))
        tabs = ctk.CTkFrame(f, fg_color="transparent")
        tabs.pack(fill="x", pady=(14, 12))
        self.lib_tab = self.segmented(tabs, ["Saved", "From your account"], lambda v: self.refresh_library())
        self.lib_tab.set("Saved")
        self.lib_tab.pack(side="left")
        self.pill(tabs, "New playlist", lambda: self.new_playlist(), icon="addlist").pack(side="right")
        self.pill(tabs, "From Spotify", lambda: self.import_spotify(), icon="link").pack(side="right", padx=(0, 8))
        self.lib_list = ItemList(f, self, self._activate_item, menu=self._item_menu, on_delete=self._lib_delete)
        self.lib_list.pack(fill="both", expand=True)

    def _page_queue(self, f):
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.heading(top, "Queue", "Double-click to jump, Delete to remove.").pack(side="left")
        self.pill(top, "Clear", self.clear_queue, icon="trash").pack(side="right", anchor="s")
        self.pill(top, "Save as playlist", lambda: self.queue and self.new_playlist(list(self.queue)),
                  icon="addlist").pack(side="right", anchor="s", padx=(0, 8))
        self.q_list = ItemList(f, self, lambda i, it: self.play_index(i), extra_heading="TIME",
                               menu=lambda i, it: [("Play", lambda: self.play_index(i)),
                                                   ("Remove from queue", lambda: self._queue_remove(i)),
                                                   ("-", None),
                                                   ("Add to playlist…", lambda: self.add_to_playlist_menu(it)),
                                                   ("Save to library", lambda: self.save_item(it)),
                                                   ("Download MP3", lambda: self.download(it)),
                                                   ("Copy link", lambda: self.copy_link(it))],
                               on_delete=self._queue_remove)
        self.q_list.pack(fill="both", expand=True, pady=(12, 0))

    def _page_eq(self, outer):
        f = SmoothScroll(outer, fg_color="transparent", scrollbar_button_color=T["card2"],
                                   scrollbar_button_hover_color=T["hover"])
        f.pack(fill="both", expand=True)
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.heading(top, "Equalizer", "Drag the points. Double-click resets a point. Scroll to fine-tune.").pack(
            side="left")
        self.eq_switch = self.switch(top, "Sound effects on", self._eq_toggle)
        if self.s["eq_enabled"]:
            self.eq_switch.select()
        self.eq_switch.pack(side="right", anchor="n", pady=(10, 0))

        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x", pady=(6, 10))
        ctk.CTkLabel(bar, text="PRESET", font=ctk.CTkFont(family=HEAD, size=12, weight="bold"),
                     text_color=T["faint"]).pack(side="left", padx=(2, 10))
        self.eq_preset = Dropdown(bar, self, self.preset_names(), command=self.apply_preset, width=190,
                                  font=self.f_bold)
        self.eq_preset.pack(side="left")
        self.pill(bar, "Save preset", self.save_preset, icon="save").pack(side="left", padx=(10, 0))
        self.eq_del = self.pill(bar, "Delete", self.delete_preset, icon="trash")
        self.pill(bar, "Reset", lambda: self.apply_preset("Flat")).pack(side="right")

        cv = self.card(f)
        cv.pack(fill="x")
        self.eqc = EqCurve(cv, self)
        self.eqc.c.pack(fill="x", padx=10, pady=10)

        knobs = self.card(f)
        knobs.pack(fill="x", pady=(12, 0))
        self.eq_knobs = {}
        spec = (("eq_bass", "Bass boost", 0, 15, "deep low-shelf", " dB"),
                ("eq_treble", "Treble", -12, 12, "air & clarity", " dB"),
                ("eq_preamp", "Preamp", -12, 12, "overall level", " dB"),
                ("eq_width", "Stereo width", 0, 2.5, "narrow ↔ wide", "x"))
        for k, (key, label, lo, hi, hint, unit) in enumerate(spec):
            knobs.grid_columnconfigure(k % 2, weight=1, uniform="k")
            box = ctk.CTkFrame(knobs, fg_color="transparent")
            box.grid(row=k // 2, column=k % 2, sticky="ew", padx=22, pady=(14 if k < 2 else 4, 14 if k >= 2 else 4))
            top = ctk.CTkFrame(box, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=label, font=self.f_bold, text_color=T["fg"]).pack(side="left")
            ctk.CTkLabel(top, text="  " + hint, font=self.f_small, text_color=T["faint"]).pack(side="left")
            val = ctk.CTkLabel(top, text="", font=ctk.CTkFont(family=HEAD, size=14, weight="bold"),
                               text_color=T["accent"])
            val.pack(side="right")
            steps = int((hi - lo) * (2 if unit == " dB" else 20))
            sl = self.slider(box, lo, hi, lambda v, kk=key: self._eq_knob(kk, v), number_of_steps=steps, height=18)
            sl.pack(fill="x", pady=(6, 0))
            self.eq_knobs[key] = (sl, val, unit)

        fx = self.card(f)
        fx.pack(fill="x", pady=(12, 0))
        row = ctk.CTkFrame(fx, fg_color="transparent")
        row.pack(fill="x", padx=22, pady=14)
        self.sw_level = self.switch(row, "Volume leveler  (every song equally loud)",
                                    lambda: self._eq_fx("eq_leveler", self.sw_level))
        self.sw_level.pack(side="left")
        self.sw_cross = self.switch(row, "Headphone crossfeed  (less fatiguing)",
                                    lambda: self._eq_fx("eq_crossfeed", self.sw_cross))
        self.sw_cross.pack(side="left", padx=(30, 0))
        for sw, key in ((self.sw_level, "eq_leveler"), (self.sw_cross, "eq_crossfeed")):
            if self.s[key]:
                sw.select()
        ctk.CTkLabel(f, text="The curve shows exactly what the filters do. The bars behind it are the live spectrum of "
                     "the music. A built-in limiter prevents distortion from big boosts.",
                     font=self.f_small, text_color=T["faint"], wraplength=820, justify="left").pack(anchor="w", pady=(10, 0))
        self._eq_sync_ui()

    def _page_settings(self, outer):
        sc_ = SmoothScroll(outer, fg_color="transparent", scrollbar_button_color=T["card2"],
                           scrollbar_button_hover_color=T["hover"])
        sc_.pack(fill="both", expand=True)
        # one centred column: on a big / maximised window the settings don't stretch edge to edge
        f = ctk.CTkFrame(sc_, fg_color="transparent")
        f.pack(fill="x")
        MAXW = int(920 * self.sc)

        def centre(e=None):
            try:
                w = sc_.winfo_width()
                pad = max(0, (w - MAXW) // 2)
                if f.pack_info().get("padx") != pad:
                    f.pack_configure(padx=pad)
            except tk.TclError:
                pass
        sc_.bind("<Configure>", lambda e=None: centre(), add="+")
        self.heading(f, "Settings").pack(fill="x")

        # appearance
        ap = self.set_section(f, "Look", "wrapped", "Layout and colours for the whole app, the overlay and chill mode")
        ap.pack_configure(pady=(8, 0))
        self.layout_seg = self.set_row(
            ap, "Layout", "Classic: sidebar on the left.  Flow: navigation in the top bar, full-width pages and a "
                          "floating player. Every theme works with both.",
            lambda m: self.segmented(m, ["Classic", "Flow"], self.set_layout), first=True)
        self.layout_seg.set(self.s.get("layout", "Classic"))
        self.set_divider(ap)
        ctk.CTkLabel(ap, text="Theme", font=self.f_bold, text_color=T["fg"], anchor="w").pack(fill="x", padx=22,
                                                                                            pady=(12, 4))
        # drawn on one canvas: 24 tiles as separate widgets smeared badly while scrolling on Windows
        tc = self.theme_canvas = tk.Canvas(ap, bg=T["card"], highlightthickness=0, bd=0, height=10)
        tc.pack(fill="x", padx=16, pady=(0, 16))
        self._theme_imgs = []
        # only width matters here: the grid sets its own height, and the canvas starts too small for on_resize
        _tw = {}

        def _tc_cfg(e):
            if e.width > 100 and _tw.get("w") != e.width:
                _tw["w"] = e.width
                self.later("theme-grid", 60, self._draw_theme_grid)
        tc.bind("<Configure>", _tc_cfg)
        tc.tag_bind("tile", "<Button-1>", lambda e: self._theme_click())
        tc.tag_bind("tile", "<Enter>", lambda e: tc.configure(cursor="hand2"))
        tc.tag_bind("tile", "<Leave>", lambda e: tc.configure(cursor=""))

        # account
        self.acct_card = self.card(f)
        self.acct_card.pack(fill="x", pady=(18, 0))
        head = ctk.CTkFrame(self.acct_card, fg_color="transparent")
        head.pack(fill="x", padx=22, pady=(18, 10))
        ctk.CTkLabel(head, text="", width=38, height=38, corner_radius=12, fg_color=mix(T["card"], T["accent"], .16),
                     image=self.icon("account", T["accent"], 19)).pack(side="left")
        self.acct_status = ctk.CTkLabel(head, text="", font=self.f_h2, text_color=T["fg"], anchor="w")
        self.acct_status.pack(side="left", padx=(14, 0))
        self.acct_connected = ctk.CTkFrame(self.acct_card, fg_color="transparent")
        ctk.CTkLabel(self.acct_connected, text="Your playlists and Liked songs are in Library → From your account.",
                     font=self.f_body, text_color=T["dim"], anchor="w").pack(anchor="w")
        b = ctk.CTkFrame(self.acct_connected, fg_color="transparent")
        b.pack(anchor="w", pady=(12, 0))
        self.pill(b, "Open my library", self._open_account_library, primary=True, icon="library").pack(side="left")
        self.pill(b, "Disconnect", self.disconnect_account).pack(side="left", padx=8)
        self.acct_form = ctk.CTkFrame(self.acct_card, fg_color="transparent")
        ctk.CTkLabel(self.acct_form, text="See your own playlists, Liked songs and mixes. Google's sign-in page "
                     "opens in a window; your login stays on this PC.", font=self.f_body, text_color=T["dim"],
                     anchor="w", justify="left", wraplength=560).pack(anchor="w")
        grow = ctk.CTkFrame(self.acct_form, fg_color="transparent")
        grow.pack(fill="x", pady=(12, 0))
        self.acct_google = self.pill(grow, "Sign in with Google", self.google_signin, primary=True, icon="account")
        self.acct_google.pack(side="left")
        self.acct_more = ctk.CTkButton(self.acct_form, text="▸  Paste a login instead (advanced)", width=0, height=26,
                                       fg_color="transparent", hover_color=T["card2"], text_color=T["dim"],
                                       font=self.f_small, anchor="w", command=lambda: self._acct_manual())
        self.acct_more.pack(anchor="w", pady=(10, 0))
        self.acct_manual = ctk.CTkFrame(self.acct_form, fg_color="transparent")
        steps = ("If the sign-in window doesn't work on this PC, copy your login from a browser:\n"
                 "  1.  Open  music.youtube.com  in your browser (Chrome, Edge, Firefox…) and sign in.\n"
                 "  2.  Press  F12  to open developer tools and click the  Network  tab.\n"
                 "  3.  Type  prettyPrint  in the Network filter box, then play any song or click Library / Explore.\n"
                 "  4.  Right-click a line that appears (player?…, next?…, browse?… all work) → Copy → Copy as cURL\n"
                 "        (bash or cmd, either works; Copy request headers works too).\n"
                 "  5.  Click in the box below, press Ctrl+V, then Connect.\n"
                 "Your login stays on this PC (in your user folder) and is only ever sent to YouTube.")
        steps_lbl = ctk.CTkLabel(self.acct_manual, text=steps, font=self.f_body, text_color=T["dim"], anchor="w",
                                 justify="left")
        steps_lbl.pack(anchor="w")
        self.wrap_to(steps_lbl, self.acct_card, 60)
        self.acct_text = ctk.CTkTextbox(self.acct_manual, height=90, fg_color=T["card2"], text_color=T["fg"],
                                        corner_radius=12, border_width=0,
                                        font=ctk.CTkFont(family="Consolas" if IS_WIN else "Courier", size=11))
        self.acct_text.pack(fill="x", pady=(12, 10))
        row = ctk.CTkFrame(self.acct_manual, fg_color="transparent")
        row.pack(fill="x")
        self.acct_btn = self.pill(row, "Connect", lambda: self.connect_account())
        self.acct_btn.pack(side="left")
        self.acct_err = ctk.CTkLabel(grow, text="", font=self.f_body, text_color=T["accent"], anchor="w",
                                     justify="left", wraplength=460)
        self.acct_err.pack(side="left", padx=14, fill="x", expand=True)

        S = self.set_section
        R = self.set_row

        # playback
        pb = S(f, "Playback", "now", "How songs flow into each other")
        cf_names = {"Off": 0, "3 s": 3, "6 s": 6, "10 s": 10, "15 s": 15}
        self.cf_seg = R(pb, "Crossfade", "The end of a song blends smoothly into the next one, like a DJ mix.",
                        lambda m: self.segmented(m, list(cf_names), lambda v: self._set("crossfade", cf_names[v])),
                        first=True)
        self.cf_seg.set(next((k for k, v in cf_names.items() if v == self.s.get("crossfade")), "6 s"))
        self.sw_karaoke = R(pb, "Karaoke mode", "Takes the singer's voice out so you can sing along. Also on the "
                                                "Lyrics page.", self.onoff(lambda: self.set_karaoke(bool(self.sw_karaoke.get())),
                                                                         self.s.get("karaoke")))
        self.sw_auto = R(pb, "Autoplay", "Keep playing similar songs when the queue ends.",
                         self.onoff(lambda: self._set("autoplay", bool(self.sw_auto.get())), self.s["autoplay"]))
        self.sw_np = R(pb, "Open on Now Playing", "Start Audex on the Now Playing screen instead of Home.",
                       self.onoff(lambda: self._set("start_page", "now" if self.sw_np.get() else "home"),
                                   self.s.get("start_page") == "now"), last=True)

        # overlay & visuals
        ov = S(f, "Overlay & visuals", "overlay", "A mini player that floats over games and other apps")
        R(ov, "Overlay", "Ctrl+Shift+O shows or hides it from anywhere, even in games.",
          lambda m: self.pill(m, "Show / hide", self.toggle_overlay, primary=True, icon="overlay"), first=True)
        self.ov_size = R(ov, "Size", "Or drag the overlay's edges to resize it.",
                         lambda m: self.segmented(m, list(OVERLAY_SIZES), self.set_overlay_size))
        self.ov_size.set(self.s.get("overlay_size", "Medium"))
        self.ov_alpha = R(ov, "Opacity", "How see-through the overlay is.",
                          lambda m: self.slider(m, 0.4, 1.0, lambda v: self.set_overlay_alpha(float(v)),
                                                number_of_steps=12, width=200))
        self.ov_alpha.set(self.s["overlay_alpha"])
        self.sw_taskbar = R(ov, "Taskbar player", "A slim player on the Windows taskbar, next to the clock. "
                            "Right-click it to move it to the left side.",
                            self.onoff(lambda: self.toggle_taskbar() if bool(self.sw_taskbar.get()) != bool(self.taskbar)
                                       else None, bool(self.s.get("taskbar_on"))))
        self.sw_ovstart = R(ov, "Open with Audex", "Show the overlay when Audex starts.",
                            self.onoff(lambda: self._set("overlay_on", bool(self.sw_ovstart.get())),
                                        self.s["overlay_on"]))
        self.sw_ovlyr = R(ov, "Lyrics in the overlay", "Show the current lyric line under the song.",
                          self.onoff(lambda: (self._set("overlay_lyrics", bool(self.sw_ovlyr.get())), self._update_lyr()),
                                      self.s["overlay_lyrics"]))
        self.sw_viz = R(ov, "Spectrum visualizer", "Live bars that move with the music (uses about 1% CPU).",
                        self.onoff(self._toggle_viz, self.s["visualizer"]), last=True)
        self.set_note(ov, "Global hotkeys:  Ctrl+Shift+O overlay  ·  Ctrl+Shift+Space play / pause  ·  "
                          "Ctrl+Shift+→ / ← next / previous  ·  media keys")

        # chill & sleep
        ch = S(f, "Chill mode & sleep", "chill", "A calm fullscreen clock, cover and live lyrics")
        R(ch, "Chill mode", "Big clock, cover, live lyrics and a soft visualizer. F11 opens it; Esc or a double-click "
                            "closes it, L switches cover / lyrics.",
          lambda m: self.pill(m, "Open", self.toggle_chill, primary=True, icon="chill"), first=True)
        idle_opts = {"Never": 0, "2 minutes": 2, "5 minutes": 5, "10 minutes": 10, "15 minutes": 15, "30 minutes": 30}
        om = R(ch, "Start by itself", "Open chill mode when you've been away from the PC for a while.",
               lambda m: Dropdown(m, self, list(idle_opts), width=150, height=34,
                                  command=lambda v: self._set("chill_idle", idle_opts[v])))
        om.set(next((k for k, v in idle_opts.items() if v == self.s["chill_idle"]), "Never"))
        self.sw_awake = R(ch, "Keep the screen on", "While music is playing, the screen won't sleep.",
                          self.onoff(lambda: (self._set("awake_playing", bool(self.sw_awake.get())),
                                               self._update_awake()), self.s["awake_playing"]))
        self.sw_24h = R(ch, "24-hour clock", "13:45 instead of 1:45 PM.",
                        self.onoff(lambda: self._set("clock_24h", bool(self.sw_24h.get())), self.s["clock_24h"]))
        self.sw_notify = R(ch, "Song change notifications", "A small Windows notification for each new song while "
                                                            "Audex is hidden.",
                           self.onoff(lambda: self._set("notify_track", bool(self.sw_notify.get())),
                                       self.s["notify_track"]), last=True)
        self.set_note(ch, "Sleep timer: click the moon in the player bar.")

        # downloads
        dl = S(f, "Downloads", "download", "MP3, 256 kbps, with title, artist and cover art")
        self.dl_dir_lbl = R(dl, "Save songs to", self.download_dir(),
                            lambda m: self.pill(m, "Change…", self.choose_download_dir, icon="download"),
                            first=True, desc_ref=True)
        R(dl, "Downloaded songs", "Right-click a song → Download MP3, the ⬇ button in the player bar, or Ctrl+D.",
          lambda m: self.pill(m, "Open folder", lambda: (os.makedirs(self.download_dir(), exist_ok=True),
                                                         open_in_folder(self.download_dir()))), last=True)

        # spotify
        sp = S(f, "Spotify sync", "link", "Bring your Spotify playlists over")
        self.sp_acct = None

        def acct_box(m):
            self.sp_acct = ctk.CTkFrame(m, fg_color="transparent")
            return self.sp_acct
        self._sp_acct_desc = R(sp, "Spotify account", " ", acct_box, first=True, desc_ref=True)
        R(sp, "Import a playlist link", "Paste a Spotify link: Audex finds every song on YouTube Music. With your "
                                        "YouTube Music account connected it becomes a real playlist.",
          lambda m: self.pill(m, "Import…", lambda: self.import_spotify(), icon="link"))
        R(sp, "Keep in sync", "Songs you add on Spotify later are copied over every time Audex starts.",
          lambda m: self.pill(m, "Sync now", lambda: self.sync_spotify(manual=True), icon="refresh"))
        self.set_divider(sp)
        self.sp_box = ctk.CTkFrame(sp, fg_color="transparent")
        self.sp_box.pack(fill="x", padx=22, pady=(10, 18))
        self._refresh_spotify_ui()
        self._refresh_spotify_acct()

        # app
        ap2 = S(f, "App", "settings", None)
        self.sw_tray = R(ap2, "Keep playing in the tray", "Closing the window keeps the music going in the system tray.",
                         self.onoff(lambda: self._set("close_to_tray", bool(self.sw_tray.get())), self.s["close_to_tray"]),
                         first=True)
        self.sw_rpc = R(ap2, "Discord status", "Show what you're listening to on your Discord profile (cover, song, "
                                               "progress).",
                        self.onoff(lambda: (self._set("discord_rpc", bool(self.sw_rpc.get())), self._rpc_setup()),
                                    self.s["discord_rpc"]))
        if not self._rpc_id():
            self.sw_rpc.configure(state="disabled")
        self.sw_autoupd = R(ap2, "Automatic updates", "Downloads new versions in the background and installs them "
                                                      "when you restart.",
                            self.onoff(lambda: self._set("auto_update", bool(self.sw_autoupd.get())),
                                        self.s.get("auto_update", True)))
        self.upd_btn = R(ap2, "Version", "", lambda m: self.pill(m, "Check for updates",
                                                                  lambda: self.check_update(manual=True), icon="refresh"))
        self.upd_lbl = self._last_desc
        self.upd_lbl.configure(text=self._update_text())
        R(ap2, "Data folder", str(DATA_DIR), lambda m: self.pill(m, "Open", lambda: open_in_folder(str(DATA_DIR))),
          last=True)

        # in a sensible order: accounts and syncing first, then how it sounds, then how it looks
        order = [self.acct_card, sp, pb, dl, ap, ov, ch, ap2]
        for card in order:
            card.pack_forget()
        for i, card in enumerate(order):
            card.pack(fill="x", pady=(8 if i == 0 else 18, 0))

        # credits
        foot = ctk.CTkFrame(f, fg_color="transparent")
        foot.pack(fill="x", pady=(26, 22))
        ctk.CTkFrame(foot, fg_color=T["line"], height=1).pack(fill="x", padx=4, pady=(0, 18))
        row = ctk.CTkFrame(foot, fg_color="transparent")
        row.pack()
        ctk.CTkLabel(row, text="", image=ctk.CTkImage(app_icon(64), size=(26, 26))).pack(
            side="left", padx=(0, 10))
        ctk.CTkLabel(row, text=APP, font=ctk.CTkFont(family=HEAD, size=16, weight="bold"),
                     text_color=T["fg"]).pack(side="left")
        ctk.CTkLabel(foot, text="Made with ♥ by Pedro", font=self.f_body, text_color=T["dim"]).pack(pady=(8, 10))
        links = ctk.CTkFrame(foot, fg_color="transparent")
        links.pack()

        def copy_discord():
            self.root.clipboard_clear()
            self.root.clipboard_append(DISCORD)
            self.toast("Discord name copied: " + DISCORD)
        for text, cmd in (("Discord  ·  " + DISCORD, copy_discord),
                          ("GitHub  ·  " + GITHUB_REPO, lambda: webbrowser.open(GITHUB_URL))):
            ctk.CTkButton(links, text=text, command=cmd, height=34, width=0, corner_radius=17, border_width=1,
                          border_color=T["line"], fg_color=T["side"], hover_color=T["hover"], text_color=T["fg"],
                          font=self.f_bold).pack(side="left", padx=5)
        gl = ctk.CTkLabel(foot, text=GITHUB_URL.replace("https://", ""), font=self.f_small, text_color=T["faint"],
                          cursor="hand2")
        gl.pack(pady=(10, 0))
        gl.bind("<Button-1>", lambda e: webbrowser.open(GITHUB_URL))

    def _draw_theme_grid(self):
        tc, sc = self.theme_canvas, self.sc
        try:
            W = tc.winfo_width()
        except tk.TclError:
            return
        if W < 100:
            return
        tc.delete("all")
        imgs = self._theme_imgs = []
        cols, gap = 6, int(10 * sc)
        tw = (W - gap * (cols - 1)) / cols
        sw_w = int(tw - 16 * sc)
        sw_h = int(sw_w * 50 / 116)
        th_h = int(sw_h + 46 * sc)
        for i, (name, th) in enumerate(THEMES.items()):
            x, y = (i % cols) * (tw + gap), (i // cols) * (th_h + gap)
            cur = name == self.s["theme"]
            S = 3
            box = Image.new("RGB", (int(tw) * S, th_h * S), T["card"])
            ImageDraw.Draw(box).rounded_rectangle([0, 0, int(tw) * S - 1, th_h * S - 1], radius=int(14 * sc) * S,
                                                  fill=th["card"], width=2 * S if cur else S,
                                                  outline=T["accent"] if cur else mix(T["card"], T["fg"], .08))
            box = box.resize((int(tw), th_h), Image.LANCZOS)
            sw = self._theme_swatch(th).resize((sw_w, sw_h), Image.LANCZOS)
            box.paste(sw, (int(8 * sc), int(8 * sc)), sw)
            ph = ImageTk.PhotoImage(box)
            imgs.append(ph)
            tag = f"t:{name}"
            tc.create_image(x, y, image=ph, anchor="nw", tags=("tile", tag))
            tc.create_text(x + tw / 2, y + 8 * sc + sw_h + 19 * sc, text=("✓ " if cur else "") + name,
                           fill=th["fg"], font=(FONT, -int(13 * sc), "bold"), tags=("tile", tag))
        rows = (len(THEMES) + cols - 1) // cols
        tc.configure(height=rows * th_h + (rows - 1) * gap)

    def _theme_click(self):
        for tg in self.theme_canvas.gettags("current"):
            if tg.startswith("t:"):
                self.after_idle_theme(tg[2:])
                return

    def _theme_swatch(self, th):
        w, h = 300, 128
        im = Image.new("RGB", (w, h), th["bg"])
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 70, h], fill=th["side"])
        for i in range(3):
            d.rounded_rectangle([12, 22 + i * 26, 58, 34 + i * 26], radius=6,
                                fill=th["accent"] if i == 0 else th["card2"])
        d.rounded_rectangle([84, 16, w - 14, 70], radius=10, fill=th["card"])
        g = gradient(w - 120, 10, th["accent"], th["accent2"])
        im.paste(g, (100, 38))
        for i in range(14):
            hh = 10 + (i * 37 % 40)
            col = mix(th["accent"], th["accent2"], i / 13)
            d.rounded_rectangle([90 + i * 14, h - 12 - hh, 98 + i * 14, h - 12], radius=3, fill=col)
        return rounded(im, 16)

    def _set(self, key, val):
        self.s[key] = val
        self.save_settings()

    # ------------------------------------------------ player bar
    def _build_player(self):
        if self.flow:   # a floating dock with a soft accent edge
            p = self.player = ctk.CTkFrame(self.root, fg_color=T["side"], corner_radius=28,
                                           border_width=1, border_color=T["line"], height=86)
            p.grid(row=2, column=0, columnspan=3, sticky="ew", padx=26, pady=(8, 16))
        else:
            p = self.player = ctk.CTkFrame(self.root, fg_color=T["side"], corner_radius=22, border_width=1,
                                           border_color=T["line"], height=86)
            p.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 12))
        p.grid_propagate(False)
        p.pack_propagate(False)

        left = ctk.CTkFrame(p, fg_color="transparent")
        left.place(x=18 if self.flow else 14, rely=0.5, anchor="w")
        self.cover = ctk.CTkLabel(left, text="", width=56, height=56, cursor="hand2")
        self.cover.pack(side="left")
        self.cover.bind("<Button-1>", lambda e: self.show("now"))
        tx = ctk.CTkFrame(left, fg_color="transparent")
        tx.pack(side="left", padx=(12, 6))
        self.now_title = ctk.CTkLabel(tx, text="Nothing playing", font=ctk.CTkFont(family=HEAD, size=14, weight="bold"),
                                      text_color=T["fg"], anchor="w", height=20, cursor="hand2")
        self.now_title.pack(anchor="w")
        self.now_title.bind("<Button-1>", lambda e: self.show("now"))
        self.now_artist = ctk.CTkLabel(tx, text="Pick a song to start", font=self.f_small, text_color=T["dim"],
                                       anchor="w", height=18, cursor="hand2")
        self.now_artist.pack(anchor="w")
        self.now_artist.bind("<Button-1>", lambda e: self.go_to_artist(self.current()))
        self.btn_like = self.icon_btn(left, "heart", self.toggle_like, size=17, box=34, radius=9)
        self.btn_like.pack(side="left")
        self.icon_btn(left, "addlist", lambda: self.add_to_playlist_menu(self.current()),
                      size=17, box=34, radius=9).pack(side="left")
        self.btn_dl = self.icon_btn(left, "download", lambda: self.download(self.current()), size=17, box=34,
                                    radius=9)
        self.btn_dl.pack(side="left")
        self.pl_left = left

        mid = ctk.CTkFrame(p, fg_color="transparent")
        mid.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.38)
        self.pl_mid = mid
        self._mid_spot = None
        p.bind("<Configure>", lambda e=None: self.root.after_idle(self._fit_player_left), add="+")
        ctl = self.pl_ctl = ctk.CTkFrame(mid, fg_color="transparent")
        ctl.pack()
        self.btn_shuffle = self.icon_btn(ctl, "shuffle", self.toggle_shuffle, size=17, box=34)
        self.btn_shuffle.pack(side="left", padx=6)
        self.icon_btn(ctl, "prev", self.prev, size=18, color=T["fg"], box=34).pack(side="left", padx=4)
        self.btn_play = ctk.CTkLabel(ctl, text="", cursor="hand2")
        self.btn_play.pack(side="left", padx=6)
        self.btn_play.bind("<Button-1>", lambda e: self.toggle())
        self.icon_btn(ctl, "next", self.next, size=18, color=T["fg"], box=34).pack(side="left", padx=4)
        self.btn_repeat = self.icon_btn(ctl, "repeat", self.cycle_repeat, size=17, box=34)
        self.btn_repeat.pack(side="left", padx=6)
        prog = ctk.CTkFrame(mid, fg_color="transparent")
        prog.pack(fill="x", pady=(2, 0))
        self.t_pos = ctk.CTkLabel(prog, text="0:00", font=self.f_num, text_color=T["dim"], width=42, anchor="e")
        self.t_pos.pack(side="left")
        self.seek = ctk.CTkSlider(prog, from_=0, to=1, command=self._seek_changed, height=12, progress_color=T["fg"],
                                  fg_color=mix(T["side"], T["fg"], .14), button_color=T["fg"],
                                  button_hover_color=T["accent"], button_length=0)
        self.seek.set(0)
        self.seek.pack(side="left", fill="x", expand=True, padx=8)
        self.t_dur = ctk.CTkLabel(prog, text="0:00", font=self.f_num, text_color=T["dim"], width=42, anchor="w")
        self.t_dur.pack(side="left")

        right = ctk.CTkFrame(p, fg_color="transparent")
        right.place(relx=1.0, x=-16, rely=0.5, anchor="e")
        self.pl_right = right
        self.btn_lyr = self.icon_btn(right, "lyrics", lambda: self.show("lyrics" if self.page != "lyrics" else "now"),
                                     size=17, box=34, radius=9)
        self.btn_lyr.pack(side="left", padx=3)
        self.icon_btn(right, "eq", lambda: self.show("eq"), size=17, box=34, radius=9).pack(side="left", padx=3)
        self.icon_btn(right, "queue", lambda: self.show("queue"), size=17, box=34, radius=9).pack(side="left", padx=3)
        self.btn_sleep = self.icon_btn(right, "moon", self.sleep_menu, size=16, box=34, radius=9)
        self.btn_sleep.pack(side="left", padx=3)
        self.btn_mute = self.icon_btn(right, "volume", self.toggle_mute, size=17, box=34, radius=9)
        self.btn_mute.pack(side="left", padx=(12, 0))
        self.vol = ctk.CTkSlider(right, from_=0, to=100, command=self._vol_changed, width=96, height=14,
                                 progress_color=T["fg"], fg_color=mix(T["side"], T["fg"], .14), button_color=T["fg"],
                                 button_hover_color=T["accent"])
        self.vol.set(self.s["volume"])
        self.vol.pack(side="left", padx=(0, 4))
        self._sync_sleep_btn()
        self._play_icon = None
        self._set_play_icon("play")
        self._sync_mode_buttons()
        self._refresh_now()

    def _set_play_icon(self, name):
        if self._play_icon != name:
            self._play_icon = name
            key = ("barplay", name, T["fg"])
            if key not in self.ic:
                im, tot = glow_button(name, 42, T["fg"], T["fg"], T["bg"], glow=False)
                self.ic[key] = ctk.CTkImage(light_image=im, dark_image=im, size=(tot, tot))
            self.btn_play.configure(image=self.ic[key])
        if self.overlay:
            self.overlay.set_playing(name == "pause")
        if self.taskbar:
            self.taskbar.set_playing(name == "pause")
        if self.chill and getattr(self, "_chill_play", None) != name:
            self._chill_play = name
            self.chill.set_playing(name == "pause")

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
        r.bind_all("<Control-k>", lambda e: self._focus_search())
        r.bind_all("<Control-l>", lambda e: (self.show("library"), self.link_entry.focus_set()))
        r.bind_all("<Control-Right>", lambda e: None if typing(e) else self.next())
        r.bind_all("<Control-Left>", lambda e: None if typing(e) else self.prev())
        r.bind_all("<Control-Up>", lambda e: self._vol_step(5))
        r.bind_all("<Control-Down>", lambda e: self._vol_step(-5))
        r.bind_all("<Control-m>", lambda e: self.toggle_overlay())
        r.bind_all("<Control-d>", lambda e: None if typing(e) else self.download(self.current()))
        r.bind_all("<F11>", lambda e: self.toggle_chill())
        r.bind_all("<bracketleft>", lambda e: None if typing(e) else self.lyr_nudge(-0.5))
        r.bind_all("<bracketright>", lambda e: None if typing(e) else self.lyr_nudge(0.5))

    def _focus_search(self):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    # ------------------------------------------------ themes
    def after_idle_theme(self, name):
        # rebuild outside the click handler (the clicked tile gets destroyed by the rebuild)
        self.root.after(10, lambda: self.apply_theme(name))

    def set_layout(self, name):
        if name == self.s.get("layout", "Classic"):
            return
        self.s["layout"] = name
        self.save_settings()
        self.apply_theme(self.s["theme"])
        self.toast(f"Layout: {name}")

    def apply_theme(self, name):
        if name not in THEMES:
            return
        log(f"theme -> {name}")
        self.s["theme"] = name
        apply_theme_globals(name)
        if self.chill:
            self.toggle_chill()
        ov = self.overlay is not None
        if self.overlay:
            self.overlay.destroy()
            self.overlay = None
        tbp = self.taskbar is not None
        if self.taskbar:
            self.taskbar.destroy()
            self.taskbar = None
        for j in list(self._jobs.values()):
            try:
                self.root.after_cancel(j)
            except Exception:
                pass
        self._jobs.clear()
        state = {"page": self.page if self.page != "collection" else self.prev_page,
                 "coll": self.page == "collection", "q": self.search_entry.get(), "kind": self.search_kind.get(),
                 "lib": self.lib_tab.get()}
        for w in list(self.root.winfo_children()):
            try:
                w.destroy()
            except tk.TclError:
                pass
        self.ic.clear()
        self._list_ph.clear()
        self._lyr_on = False
        self.page = None
        self._styles()
        self._set_window_icon()
        self._build()
        if state["q"]:
            self.search_entry.insert(0, state["q"])
        self.search_kind.set(state["kind"])
        self.lib_tab.set(state["lib"])
        if self.search_results:
            self.search_list.set(self.search_results)
        if state["coll"] and self.coll:
            self._render_collection()
            self.show(state["page"])
            self.show("collection")
        else:
            self.show(state["page"] or "settings")
        if ov:
            self.toggle_overlay()
        if tbp:
            self.toggle_taskbar()
        self.save_settings()

    # ------------------------------------------------ search / items
    def do_search(self):
        q = self.search_entry.get().strip()
        if not q:
            return
        if spotify_link(q):
            self.import_spotify(q)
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
            self.search_results = items
            if items:
                self.search_list.set(items)
            else:
                self.search_list.message("No results.")

        self.task(work, done, fail=lambda m: self.search_list.message(f"Search failed: {m}"))

    def _activate_item(self, i, item):
        if item["kind"] == "artist":
            self.open_artist(item)
        elif item["kind"] == "song":
            self.play_now(item)
        else:
            self.open_collection(item)

    def _item_menu(self, i, item):
        save = (("Remove from library", lambda: self.unsave_item(item)) if self.is_saved(item)
                else ("Save to library", lambda: self.save_item(item)))
        if item["kind"] == "song":
            return [("Play", lambda: self.play_now(item)), ("Start radio", lambda: self.start_radio(item)),
                    ("Play next", lambda: self.enqueue(item, nxt=True)),
                    ("Add to queue", lambda: self.enqueue(item)), ("-", None),
                    ("Add to playlist…", lambda: self.add_to_playlist_menu(item))] + (
                    [("Remove from this playlist", lambda: self.remove_from_playlist(item))]
                    if self.page == "collection" and self.coll and self.coll.get("owned") and item.get("svid")
                    and any(t is item or t.get("svid") == item.get("svid") for t in self.coll["tracks"]) else []) + [
                    ("Go to artist", lambda: self.go_to_artist(item)), save,
                    ("Download MP3", lambda: self.download(item)),
                    ("Copy link", lambda: self.copy_link(item))]
        if item["kind"] == "artist":
            return [("Open", lambda: self.open_artist(item)), ("Copy link", lambda: self.copy_link(item))]
        own = item.get("own") and item["kind"] == "playlist"
        return [("Open", lambda: self.open_collection(item)),
                ("Play", lambda: self.play_item_collection(item)),
                ("Shuffle play", lambda: self.play_item_collection(item, shuffle=True)), ("-", None), save,
                ("Download all as MP3", lambda: self.download_collection(item)),
                ("Copy link", lambda: self.copy_link(item))] + (
                [("-", None), ("Delete playlist…", lambda: self.delete_playlist(item))] if own else [])

    def copy_link(self, item):
        if not item:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(link_for(item))
        self.toast("Link copied")

    def _fit_player_left(self):
        """Keep the song info + buttons left of the play controls: shorten the title / artist to fit, and only
        drop the download button on very narrow windows."""
        try:
            # the play controls stay centred but shrink so they never run under the volume / queue buttons
            W = self.pl_mid.master.winfo_width()
            if W > 1:
                rw = self.pl_right.winfo_reqwidth() + 16
                w = int(min(W * 0.38, W - 2 * (rw + 24)))
                least = max(300, self.pl_ctl.winfo_reqwidth() + 8)
                if w >= least:   # centred
                    spot = dict(relx=0.5, x=0, anchor="center", width=w)
                else:            # too narrow to centre: sit just left of the right-hand buttons
                    w = least
                    spot = dict(relx=1.0, x=-(rw + 14), anchor="e", width=w)
                if getattr(self, "_mid_spot", None) != spot:
                    self._mid_spot = spot
                    self.pl_mid.place_configure(relwidth=0, **spot)
                    self.pl_mid.master.update_idletasks()
            room = self.pl_mid.winfo_x() - 22
            if room <= 1:
                return
            title, artist = getattr(self, "_now_text", ("Nothing playing", "Pick a song to start"))
            lens = {self.now_title: [title, 24], self.now_artist: [artist, 32]}

            def fits():
                for lbl, (full, n) in lens.items():
                    lbl.configure(text=short(full, n))
                self.pl_left.update_idletasks()
                return self.pl_left.winfo_reqwidth() <= room

            def squeeze(floor):
                while not fits():
                    lbl = max(lens, key=lambda k: lens[k][1])   # trim the longer line first
                    if lens[lbl][1] <= floor:
                        return False
                    lens[lbl][1] -= 2
                return True

            if not self.btn_dl.winfo_manager():
                self.btn_dl.pack(side="left")
            if not squeeze(14):   # rather drop the download button than cut the title to a stub
                self.btn_dl.pack_forget()
                for v in lens.values():
                    v[1] = 24 if v[0] is title else 32
                squeeze(8)
        except (tk.TclError, AttributeError):
            pass

    # ------------------------------------------------ MP3 downloads
    def download_dir(self):
        return self.s.get("download_dir") or default_download_dir()

    def download(self, items, what=None):
        """Save songs as MP3 files in the downloads folder (Settings → Downloads)."""
        tracks = [t for t in (items if isinstance(items, list) else [items]) if t and t.get("kind", "song") == "song"
                  and t.get("id")]
        if not tracks:
            self.toast("Nothing to download")
            return
        if not hasattr(self, "dl"):
            self.dl = Downloader(lambda ev, t, info: self.ui.put(("call", lambda: self._dl_event(ev, t, info))))
        self.dl.folder = self.download_dir()
        if len(tracks) == 1 and os.path.isfile(self.dl.target(tracks[0])):
            p = self.dl.target(tracks[0])
            self.toast(f"Already downloaded: {os.path.basename(p)}  ·  click to show", 5000,
                       action=lambda: open_in_folder(p))
            return
        n = self.dl.add(tracks)
        if not n:
            self.toast("Already downloading")
        elif len(tracks) == 1:
            self.toast(f"Downloading “{short(tracks[0]['title'], 40)}”…")
        else:
            self.toast(f"Downloading {n} songs{(' from ' + short(what, 30)) if what else ''}…")

    def download_collection(self, item=None):
        if item is None:
            if self.coll and self.coll["tracks"]:
                self.download([dict(t) for t in self.coll["tracks"]], self.coll["item"].get("title"))
            return
        self.toast("Loading " + short(item.get("title"), 40) + "…")
        self.task(lambda: self.fetch_collection(item["kind"], item["id"]),
                  lambda data: self.download(data["tracks"], item.get("title")))

    def _dl_event(self, ev, t, info):
        dl = self.dl
        many = dl.total > 1
        pos = f"{min(dl.finished + 1, dl.total)}/{dl.total}  " if many else ""
        if ev == "progress":
            cur = getattr(self, "_dl_cur", None)
            if cur and cur.get("id") == t.get("id"):
                self.toast(f"⬇  {pos}{short(cur['title'], 40)}  {int(info * 100)}%", 8000)
        elif ev == "start":
            self._dl_cur = t
            self.toast(f"⬇  {pos}{short(t['title'], 40)}…", 8000)
        elif ev in ("done", "exists"):
            p = info
            if dl.pending:
                return
            if many:
                self.toast(f"Downloaded {dl.total} songs to {dl.folder}  ·  click to open", 7000,
                           action=lambda: open_in_folder(dl.folder))
            else:
                self.toast(("Already downloaded: " if ev == "exists" else "Saved ") + os.path.basename(p)
                           + "  ·  click to show", 7000, action=lambda: open_in_folder(p))
        elif ev == "failed":
            if "antivirus" in str(info).lower():
                info = "your antivirus blocked it"
            self.toast(f"Couldn't download “{short(t.get('title'), 30)}”: {info}", 7000)

    def choose_download_dir(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=self.root, initialdir=self.download_dir(),
                                    title="Where should downloaded songs go?")
        if d:
            self._set("download_dir", os.path.normpath(d))
            self.dl_dir_lbl.configure(text=self.download_dir())

    # ------------------------------------------------ collections
    def fetch_collection(self, kind, cid):
        yt = self.yt()
        if kind == "album":
            a = yt.get_album(cid)
            thumb = pick_thumb(a.get("thumbnails"), 300)
            tracks = [t for t in (track_from(x, thumb) for x in a.get("tracks", [])) if t]
            for t in tracks:
                t["album"] = t.get("album") or a.get("title", "")
            artists = ", ".join(x.get("name", "") for x in (a.get("artists") or []))
            sub = " · ".join(x for x in (artists, str(a.get("year") or ""), f"{len(tracks)} songs") if x)
            return {"kind": "album", "id": cid, "title": a.get("title") or "Album", "artist": artists,
                    "dur": str(a.get("year") or "Album"), "thumb": thumb, "sub": sub, "tracks": tracks}
        if cid.startswith("RD"):
            wp = yt.get_watch_playlist(playlistId=cid, limit=100)
            tracks = [t for t in (track_from(x) for x in wp.get("tracks", [])) if t]
            thumb = tracks[0]["thumb"] if tracks else None
            return {"kind": "playlist", "id": cid, "title": "Mix", "artist": "YouTube Music",
                    "dur": f"{len(tracks)} songs", "thumb": thumb, "sub": f"Mix · {len(tracks)} songs",
                    "tracks": tracks}
        if cid == "LM":
            p = None
            for how in ("liked", "library", "watch"):
                try:
                    if how == "liked":
                        p = yt.get_liked_songs(limit=2000)
                    elif how == "library":
                        # the "Songs" tab of the library is the liked-music list
                        p = {"tracks": yt.get_library_songs(limit=2000), "title": "Liked songs"}
                    else:
                        wp = yt.get_watch_playlist(playlistId="LM", limit=500)
                        p = {"tracks": wp.get("tracks") or [], "title": "Liked songs"}
                    if p and p.get("tracks"):
                        if how != "liked":
                            log(f"liked songs loaded via {how}")
                        break
                except Exception:
                    log(f"liked songs ({how}) failed\n" + traceback.format_exc()[-1500:])
                p = None
            if not p:
                local = [dict(x) for x in self.s["saved"] if x.get("kind") == "song"]
                why = "Couldn't load Liked songs from YouTube Music" if os.path.exists(AUTH_FILE) else \
                    "Connect your account in Settings to see your YouTube Music likes"
                if not local:
                    raise RuntimeError(why)
                self.ui.put(("call", lambda: self.toast(why + " - showing songs liked in Audex", 6000)))
                return {"kind": "playlist", "id": cid, "title": "Liked songs", "artist": "Liked in Audex",
                        "dur": f"{len(local)} songs", "thumb": local[0].get("thumb"),
                        "sub": f"{len(local)} songs you liked in Audex", "tracks": local}
        else:
            p = yt.get_playlist(cid, limit=1000)
        thumb = pick_thumb(p.get("thumbnails"), 300)
        tracks = [t for t in (track_from(x, thumb) for x in p.get("tracks", [])) if t]
        author = p.get("author")
        author = author.get("name") if isinstance(author, dict) else (author or "")
        title = "Liked songs" if cid == "LM" else (p.get("title") or "Playlist")
        sub = " · ".join(x for x in (author, f"{p.get('trackCount') or len(tracks)} songs",
                                     p.get("duration") or "") if x)
        return {"kind": "playlist", "id": cid, "title": title, "artist": author, "owned": bool(p.get("owned")),
                "dur": f"{len(tracks)} songs", "thumb": thumb, "sub": sub, "tracks": tracks}

    def open_collection(self, item):
        self.coll = {"item": dict(item), "tracks": [], "sub": item.get("artist") or "", "loading": True}
        self._render_collection()
        self.show("collection")
        target = self.coll

        def done(data):
            if self.coll is not target:
                return
            target.update(tracks=data["tracks"], sub=data.get("sub", ""), loading=False,
                          owned=bool(data.get("owned")) and item["id"] != "LM")
            target["item"].update({k: data[k] for k in ("title", "artist", "dur", "thumb") if data.get(k)})
            self.update_saved(target["item"])
            self._render_collection()

        def fail(m):
            if self.coll is target:
                target["loading"] = False
                self.coll_list.message(f"Couldn't load: {m}")

        self.task(lambda: self.fetch_collection(item["kind"], item["id"]), done, fail)

    def _render_collection(self):
        c = self.coll
        it = c["item"]
        self.coll_kind.configure(text=it["kind"].upper())
        self.coll_title.configure(text=short(it.get("title"), 44))
        self.coll_sub.configure(text=c.get("sub", ""))
        self._set_cover(self.coll_cover, it.get("thumb"), 160)
        self._sync_save_btn()
        if c.get("loading"):
            self.coll_list.message("Loading…")
        elif c["tracks"]:
            self.coll_list.set(c["tracks"])
        else:
            self.coll_list.message("This is empty or unavailable.")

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
        self._refresh_pins()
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
        self._refresh_pins()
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
                                 image=self.icon("heart", T["accent"] if saved else T["fg"], 16))

    def refresh_library(self):
        lst = self.lib_list
        if self.lib_tab.get() == "Saved":
            if self.s["saved"]:
                lst.set([dict(x, dur=x.get("dur") or x["kind"].title()) for x in self.s["saved"]])
            else:
                lst.message("Nothing saved yet. Right-click anything → Save to library, or paste a link above.")
            return
        if not self.authed:
            lst.message("Connect your YouTube Music account in Settings to see your playlists here.")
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
            me = ""
            try:
                me = (self.yt().get_account_info() or {}).get("accountName") or ""
            except Exception:
                pass
            for p in self.yt().get_library_playlists(limit=200):
                pid = p.get("playlistId")
                if not pid or pid == "LM":
                    continue
                cnt = p.get("count")
                a = author_of(p)
                items.append({"kind": "playlist", "id": pid, "title": p.get("title") or "Playlist",
                              "artist": a, "dur": f"{cnt} songs" if cnt else "Playlist",
                              "own": bool(me) and a == me,
                              "thumb": pick_thumb(p.get("thumbnails"), 200)})
            return items

        def done(items):
            if self.lib_tab.get() != "Saved":
                lst.set(items)

        def fail(m):
            if self.is_auth_error(m):
                self.auth_failed(m, "load your library")
                lst.message("Your YouTube Music sign-in expired. Connect again in Settings.")
            else:
                lst.message(f"Couldn't load your library: {m}")
        self.task(work, done, fail)

    def add_link(self):
        if spotify_link(self.link_entry.get()):
            self.import_spotify(self.link_entry.get())
            return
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
        small = self.s["sidebar_small"] or getattr(self, "flow", False)
        expired = self.authed and getattr(self, "auth_expired", False)
        self.acct_badge.configure(text=("!" if expired else "●" if self.authed else "○") if small else
                                  ("!  Sign-in expired" if expired else
                                   "●  Account connected" if self.authed else "○  Not signed in"),
                                  text_color=T["accent"] if self.authed else T["faint"])

    def refresh_account(self):
        self.acct_connected.pack_forget()
        self.acct_form.pack_forget()
        if self.authed and getattr(self, "auth_expired", False):
            self.acct_status.configure(text="!  Your sign-in expired: connect again below")
            self.acct_form.pack(fill="x", padx=22, pady=(0, 18))
        elif self.authed:
            self.acct_status.configure(text="✓  Connected to YouTube Music")
            self.acct_connected.pack(fill="x", padx=22, pady=(0, 18))
        else:
            self.acct_status.configure(text="Connect your YouTube Music account")
            self.acct_form.pack(fill="x", padx=22, pady=(0, 18))
        self.refresh_account_badge()

    @staticmethod
    def is_auth_error(m):
        m = str(m).lower()
        return "401" in m or "unauthorized" in m or "unauthenticated" in m or "login_required" in m

    def auth_failed(self, m, what="do that"):
        """YouTube rejected the saved sign-in (it was signed out in the browser, cookies cleared, or it expired)."""
        log(f"sign-in rejected while trying to {what}: {str(m)[:200]}")
        self.auth_expired = True
        self.toast("YouTube Music didn't accept your sign-in (it expired or was signed out in the browser). "
                   "Connect again in Settings.", 9000)
        try:
            self.refresh_account()
        except (tk.TclError, AttributeError):
            pass

    def check_sign_in(self):
        """Quietly test the saved sign-in at start-up, so an expired one shows in Settings right away."""
        if not self.authed:
            return

        def work():
            self.yt().get_library_playlists(limit=1)

        def done(_):
            if getattr(self, "auth_expired", False):
                self.auth_expired = False
                self.refresh_account()

        def fail(m):
            if self.is_auth_error(m):
                self.auth_expired = True
                log(f"saved sign-in rejected at start-up: {m[:200]}")
                self.refresh_account()
        self.task(work, done, fail)

    def google_signin(self):
        """Google's own sign-in page in a window: sign in like in a browser, Audex takes it from there."""
        self.acct_err.configure(text="")
        self.acct_google.configure(state="disabled", text="Waiting for you to sign in…")

        def work():
            r = run_signin("google")
            if not r.get("cookie"):
                raise RuntimeError("closed")
            return r["cookie"]

        def back():
            self.acct_google.configure(state="normal", text="Sign in with Google")

        def done(cookie):
            back()
            self.connect_account(cookie=cookie, authuser="0")

        def fail(m):
            back()
            if m != "closed":
                log(f"google sign-in window failed: {m}")
                self.acct_err.configure(text=f"The sign-in window didn't work here ({short(m, 80)}). "
                                             "Use “Paste a login instead” below.")
                self._acct_manual(True)
        self.task(work, done, fail)

    def _acct_manual(self, show=None):
        show = (not self.acct_manual.winfo_ismapped()) if show is None else show
        if show:
            self.acct_manual.pack(fill="x", pady=(14, 0))
        else:
            self.acct_manual.pack_forget()
        self.acct_more.configure(text=("▾  " if show else "▸  ") + "Paste a login instead (advanced)")

    def connect_account(self, cookie=None, authuser="0"):
        if cookie is None:
            raw = self.acct_text.get("1.0", "end")
            try:
                cookie, authuser = parse_login(raw)
            except ValueError as e:
                self.acct_err.configure(text=str(e))
                return
        self.acct_err.configure(text="")
        self.acct_btn.configure(state="disabled", text="Connecting…")
        tmp = AUTH_FILE + ".new"

        def work():
            ytmusicapi.setup(filepath=tmp, headers_raw=f"cookie: {cookie}\nx-goog-authuser: {authuser}\n"
                                                       f"authorization: SAPISIDHASH 0_0")
            try:
                YTMusic(tmp).get_library_playlists(limit=1)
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
            self.auth_expired = False
            self._my_pl = None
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
            self.acct_err.configure(text=m)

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
    def preset_names(self):
        return list(EQ_PRESETS) + list(self.s["eq_custom"]) + ["Custom"]

    def _eq_sync_ui(self):
        for key, (sl, val, unit) in self.eq_knobs.items():
            v = self.s[key]
            sl.set(v)
            val.configure(text=(f"{v:.2f}x" if unit == "x" else (f"{v:+.1f} dB" if abs(v) >= 0.05 else "0 dB")))
        self.eq_preset.configure(values=self.preset_names())
        self.eq_preset.set(self.s.get("eq_preset", "Flat"))
        if self.s.get("eq_preset") in self.s["eq_custom"]:
            self.eq_del.pack(side="left", padx=(8, 0))
        else:
            self.eq_del.pack_forget()
        self.eqc.redraw()

    def _eq_changed(self, custom=True):
        if custom:
            self.s["eq_preset"] = "Custom"
            self.eq_preset.set("Custom")
            self.eq_del.pack_forget()
        if not self.s["eq_enabled"]:
            self.s["eq_enabled"] = True
            self.eq_switch.select()
        self.later("eq", 140, self.apply_eq)

    def eq_set_band(self, i, g):
        if abs(self.s["eq_gains"][i] - g) < 0.01:
            return
        self.s["eq_gains"][i] = float(g)
        self.eqc._draw_curve()
        self._eq_changed()

    def _eq_knob(self, key, val):
        v = self.s[key] = round(float(val), 2)
        sl, lbl, unit = self.eq_knobs[key]
        lbl.configure(text=(f"{v:.2f}x" if unit == "x" else (f"{v:+.1f} dB" if abs(v) >= 0.05 else "0 dB")))
        if key in ("eq_bass", "eq_treble"):
            self.eqc._draw_curve()
        self._eq_changed(custom=key in ("eq_bass", "eq_treble"))

    def _eq_fx(self, key, sw):
        self.s[key] = bool(sw.get())
        self._eq_changed(custom=False)

    def _eq_toggle(self):
        self.s["eq_enabled"] = bool(self.eq_switch.get())
        self._sync_nav()
        self.eqc._draw_curve()
        self.apply_eq()

    def apply_preset(self, name):
        if name == "Custom":
            return
        if name in self.s["eq_custom"]:
            p = self.s["eq_custom"][name]
            bands, bass, treble = p["bands"], p["bass"], p["treble"]
        else:
            bands, bass, treble = EQ_PRESETS[name]
        self.s["eq_gains"] = [float(x) for x in bands]
        self.s["eq_bass"], self.s["eq_treble"] = float(bass), float(treble)
        self.s["eq_preset"] = name
        if name != "Flat" and not self.s["eq_enabled"]:
            self.s["eq_enabled"] = True
            self.eq_switch.select()
        self._eq_sync_ui()
        self.apply_eq()

    def save_preset(self):
        name = self._ask_text("Name for this sound preset", "Save preset", ok="Save")[:30]
        if not name or name in EQ_PRESETS or name == "Custom":
            if name:
                self.toast("Pick a different name")
            return
        self.s["eq_custom"][name] = {"bands": list(self.s["eq_gains"]), "bass": self.s["eq_bass"],
                                     "treble": self.s["eq_treble"]}
        self.s["eq_preset"] = name
        self._eq_sync_ui()
        self.save_settings()
        self.toast(f"Saved preset “{name}”")

    def delete_preset(self):
        name = self.s.get("eq_preset")
        if name in self.s["eq_custom"]:
            del self.s["eq_custom"][name]
            self.s["eq_preset"] = "Custom"
            self._eq_sync_ui()
            self.save_settings()
            self.toast(f"Deleted preset “{name}”")

    def set_karaoke(self, on):
        self.s["karaoke"] = bool(on)
        self._kar_off = None
        self.apply_eq()
        for w, fn in ((getattr(self, "sw_karaoke", None), "select" if on else "deselect"),):
            if w:
                getattr(w, fn)()
        try:
            self.lyr.draw_sync()
        except (AttributeError, tk.TclError):
            pass
        self.toast("Karaoke on: the singer is turned down (works best on studio songs)" if on else "Karaoke off")

    def _karaoke_check(self, s):
        """Karaoke cancels the centre channel, which on a mono recording is everything: switch it off for those
        songs (and back on for the next stereo one)."""
        ch, cur = s.get("channels"), self.current()
        if not self.s.get("karaoke") or not ch or not cur or s.get("loading"):
            return
        off = getattr(self, "_kar_off", None)
        if ch == 1 and off != cur["id"]:
            self._kar_off = cur["id"]
            self.apply_eq(save=False)
            self.toast("Karaoke paused: this song is mono, so the voice can't be separated")
        elif ch >= 2 and off and off != cur["id"]:
            self._kar_off = None
            self.apply_eq(save=False)

    def apply_eq(self, save=True):
        if self.engine:
            cur = self.current()
            mono = bool(cur and getattr(self, "_kar_off", None) == cur.get("id"))
            self.engine.send("af", af_chain(dict(self.s, karaoke=False) if mono else self.s))
        if save:
            self.save_settings()

    def _toggle_viz(self):
        self.s["visualizer"] = bool(self.sw_viz.get())
        self.apply_eq()
        self._update_anim()

    # ------------------------------------------------ visualizer animation
    def _viz_visible(self):
        if not self.s["visualizer"]:
            return False
        win_ok = self.root.state() not in ("withdrawn", "iconic")
        return (win_ok and self.page in ("now", "eq")) or self.overlay is not None or self.chill is not None

    def _update_anim(self):
        vis = self._viz_visible() or self.demo_viz
        if self.engine:
            self.engine.viz = vis and not self.demo_viz
        if vis and not self._anim_on:
            self._anim_on = True
            self._anim()

    def _anim(self):
        if not (self._viz_visible() or self.demo_viz):
            self._anim_on = False
            self.levels = [0.0] * 10
            return
        if self.demo_viz:
            t = time.time()
            self.target = [max(0, min(1, .55 + .35 * math.sin(t * 2.1 + i * .8) * math.cos(t * .7 + i * .3)
                                      - i * .03)) for i in range(10)]
        elif time.time() - self._last_viz > 0.6 or not self.playing:
            self.target = [0.0] * 10
        for i in range(10):
            d = self.target[i] - self.levels[i]
            self.levels[i] += d * (0.6 if d > 0 else 0.16)
        try:
            if self.page == "now" and self.root.state() not in ("withdrawn", "iconic"):
                self.np.set_levels(self.levels)
            if self.page == "eq":
                self.eqc.set_spectrum(self.levels)
            if self.overlay:
                self.overlay.set_levels(self.levels)
            if self.chill:
                self.chill.set_levels(self.levels)
        except tk.TclError:
            pass
        self.root.after(33, self._anim)

    def _on_viz(self, db):
        # dB -> 0..1 with a gentle tilt so highs (naturally quieter) still move
        pk = self._vpk
        out = []
        top = max(pk)
        for i, v in enumerate(db):
            v = v + i * 2.0  # highs are naturally quieter
            pk[i] = max(v, pk[i] - 0.22)
            ref = .55 * pk[i] + .45 * top
            x = max(0.0, min(1.0, (v - (ref - 34)) / 34))
            out.append(x ** 1.6)
        self.target = out
        self._last_viz = time.time()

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
        self._lt_acted()

    def clear_queue(self):
        if 0 <= self.index < len(self.queue):
            self.queue = [self.queue[self.index]]
            self.index = 0
        else:
            self.queue, self.index = [], -1
        self.refresh_queue()
        self._lt_acted()

    def play_now(self, item):
        self.queue = [dict(item)]
        self.play_index(0)

    def enqueue(self, item, nxt=False):
        if nxt and self.index >= 0:
            self.queue.insert(self.index + 1, dict(item))
        else:
            self.queue.append(dict(item))
        self.toast("Playing next" if nxt else "Added to queue")
        self.refresh_panel()
        self._prefetch()
        if self.index < 0:
            self.play_index(len(self.queue) - 1)
        else:
            if self.page == "queue":
                self.refresh_queue()
            self._lt_acted()

    def up_next(self, n=3):
        out = []
        for j in range(self.index + 1, min(len(self.queue), self.index + 1 + n)):
            out.append((j, self.queue[j]))
        return out

    def _play_index_local(self, i):
        g, self._lt_applying = getattr(self, "_lt_applying", False), True
        try:
            self.play_index(i)
        finally:
            self._lt_applying = g

    def play_index(self, i):
        if not (0 <= i < len(self.queue)):
            return
        self._flush_play()
        self.index = i
        t = self.queue[i]
        self._play_rec = (dict(t), time.time())
        self._start_track(t["id"])
        self.pos, self.dur = 0, 0
        self._pos_at = (0.0, time.time())
        self._clock_runs = False
        if self.s["notify_track"] and self.tray and self.root.focus_displayof() is None:
            try:
                self.tray.notify(t.get("artist") or " ", short(t["title"], 60))
            except Exception:
                pass
        h = [x for x in self.s["history"] if x.get("id") != t["id"]]
        h.insert(0, {k: t.get(k) for k in ("kind", "id", "title", "artist", "album", "dur", "thumb")})
        h[0]["kind"] = "song"
        self.s["history"] = h[:60]
        self.save_settings()
        meta = _secs(t.get("dur"))
        if meta:
            self.dur = meta
            self.seek.configure(to=meta)
        self.seek.set(0)
        self._refresh_now()
        if self.page == "queue":
            self.refresh_queue()
        if self.s["autoplay"] and len(self.queue) - i <= 2 and not self._lt_follower():
            self._fetch_radio()
        self._prefetch()
        self._lt_acted(paused=False)

    def _refresh_now(self):
        t = self.current()
        self._now_text = ((t["title"], t.get("artist") or " ") if t else ("Nothing playing", "Pick a song to start"))
        self.now_title.configure(text=short(self._now_text[0], 24))
        self.now_artist.configure(text=short(self._now_text[1], 32))
        self.root.after_idle(self._fit_player_left)
        self.t_pos.configure(text="0:00" if t else "0:00")
        self.t_dur.configure(text=(t.get("dur") or "0:00") if t else "0:00")
        self.root.title(f"{t['title']} · {APP}" if t else APP)
        if self.tray and t:
            try:
                self.tray.title = short(f"{t['title']} – {t.get('artist', '')}", 120)
            except Exception:
                pass
        self._set_cover(self.cover, t.get("thumb") if t else None, 60)
        self._sync_like()
        if self.overlay:
            self.overlay.refresh()
        if self.taskbar:
            self.taskbar.refresh()
        self._load_np_cover(t)
        self._load_lyrics(t)
        self.refresh_panel()
        if self.chill:
            self.chill.layout()

    def _sync_like(self):
        t = self.current()
        on = bool(t and self.is_saved(dict(t, kind="song")))
        try:
            self.btn_like.configure(image=self.icon("heart", T["accent"] if on else T["faint"], 16))
        except tk.TclError:
            pass

    # ------------------------------------------------ your YouTube Music playlists
    def _need_account(self):
        if self.authed:
            return False
        self.toast("Connect your YouTube Music account in Settings to make playlists", 5000)
        return True

    def _ask_text(self, prompt, title, ok="OK", initial=""):
        r = Dialog(self, title, prompt, entry=True, ok=ok, initial=initial).wait()
        return (r or "").strip()

    def confirm(self, title, message, ok="OK", danger=False):
        return bool(Dialog(self, title, message, ok=ok, danger=danger).wait())

    def my_playlists(self, cb, fresh=False):
        """Your own (editable) playlists as [(id, title)], cached for a minute."""
        c = self.__dict__.get("_my_pl")
        if c and not fresh and time.time() - c[0] < 60:
            cb(c[1])
            return

        def work():
            yt = self.yt()
            me = ""
            try:
                me = (yt.get_account_info() or {}).get("accountName") or ""
            except Exception:
                log("account info failed\n" + traceback.format_exc())
            mine, others, seen = [], [], set()
            try:
                rows = yt.get_library_playlists(limit=200) or []
            except Exception as e:
                if self.is_auth_error(e):
                    raise
                log("library playlists failed\n" + traceback.format_exc())
                rows = []
            for p in rows:
                pid = p.get("playlistId")
                if not pid or pid in ("LM", "SE") or pid.startswith("RD") or pid in seen:
                    continue
                seen.add(pid)
                a = p.get("author")
                a = ", ".join(x.get("name", "") for x in a if isinstance(x, dict)) if isinstance(a, list) else (a or "")
                # we can't always tell which are yours (the owner name isn't always your account name), so list
                # them all: yours first, and YouTube's answer tells us if one can't be changed
                (mine if not a or not me or a == me else others).append((pid, p.get("title") or "Playlist"))
            # playlists pinned / saved in Audex too (e.g. one opened from a link that isn't in the library)
            for x in self.s.get("saved") or []:
                pid = x.get("id")
                if x.get("kind") == "playlist" and pid and pid not in seen and pid != "LM" and not pid.startswith("RD"):
                    seen.add(pid)
                    others.append((pid, x.get("title") or "Playlist"))
            log(f"add-to-playlist: {len(mine)} of yours, {len(others)} other playlists (account: {me or '?'})")
            return mine + others

        def done(lst):
            self._my_pl = (time.time(), lst)
            cb(lst)

        self.task(work, done, fail=lambda m: self.auth_failed(m, "load your playlists") if self.is_auth_error(m)
                  else self.toast(f"Couldn't load your playlists: {m}", 5000))

    def add_to_playlist_menu(self, items, x=None, y=None):
        """Popup: "New playlist…" plus your playlists. items = one or more songs."""
        items = [i for i in (items if isinstance(items, list) else [items]) if i and i.get("id")]
        if not items or self._need_account():
            return
        if x is None:
            x, y = self.root.winfo_pointerx(), self.root.winfo_pointery()

        def show(lst):
            entries = [("＋  New playlist…", lambda: self.new_playlist(items))]
            if not lst:
                entries.append(("     (no playlists found in your account)", lambda: None))
            if lst:
                entries.append(("-", None))
                entries += [(short(title, 40), lambda p=pid, t=title: self.add_to_playlist(p, t, items))
                            for pid, title in lst[:30]]
            self.popup_menu(entries, x, y)
        self.my_playlists(show)

    def add_to_playlist(self, pid, title, items):
        vids = list(dict.fromkeys(i["id"] for i in items))

        def work():
            r = self.yt().add_playlist_items(pid, vids, duplicates=True)   # True = skip songs already in it
            ok = isinstance(r, dict) and "SUCCEEDED" in str(r.get("status", ""))
            added = len([x for x in (r.get("playlistEditResults") or []) if x]) if ok else 0
            return ok, added, r

        def done(res):
            ok, added, r = res
            if not ok:
                log(f"add_playlist_items failed: {str(r)[:400]}")
                self.toast(f"YouTube Music won't let you change “{short(title, 30)}”. Only playlists you made "
                           "can be edited (use Queue → Save as playlist to make your own copy).", 8000)
                return
            what = short(items[0].get("title"), 34) if len(vids) == 1 else f"{len(vids)} songs"
            if added == 0:
                self.toast(f"Already in {short(title, 34)}", 3500)
            else:
                self.toast(f"Added {what} to {short(title, 34)}", 3500)
            if self.coll and self.coll["item"].get("id") == pid and self.page == "collection":
                self.open_collection(self.coll["item"])   # we're looking at it: show the new song

        def fail(m):
            if self.is_auth_error(m):
                self.auth_failed(m, "add to a playlist")
            elif any(k in m.lower() for k in ("403", "forbidden", "permission", "not allowed")):
                done((False, 0, m))
            else:
                self.toast(f"Couldn't add to playlist: {m}", 6000)

        self.task(work, done, fail)

    def new_playlist(self, items=None):
        if self._need_account():
            return
        name = self._ask_text("Name for the new playlist\n(it's private: change that on YouTube Music any time)",
                              "New playlist")[:150]
        if not name:
            return
        vids = list(dict.fromkeys(i["id"] for i in (items or []) if i and i.get("id")))

        def work():
            r = self.yt().create_playlist(name, "Made with Audex", privacy_status="PRIVATE",
                                          video_ids=vids or None)
            if not isinstance(r, str):
                raise RuntimeError(str(r)[:200])
            return r

        def done(pid):
            self._my_pl = None
            self.toast(f"Created “{short(name, 34)}”" + (f" with {len(vids)} song{'s' if len(vids) > 1 else ''}"
                                                       if vids else "") + " on YouTube Music", 4500)
            if self.page == "library":
                self.refresh_library()

        self.task(work, done, fail=lambda m: self.auth_failed(m, "create a playlist") if self.is_auth_error(m)
                  else self.toast(f"Couldn't create the playlist: {m}", 6000))

    # ------------------------------------------------ Wrapped
    def _page_wrapped(self, f):
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.heading(top, "Wrapped", "Your listening, summed up. Save it and share it.").pack(side="left")
        self.pill(top, "Save image", self.save_wrapped, primary=True, icon="download").pack(side="right", anchor="s")
        names = {"This month": "month", "This year": "year", "All time": "all"}
        self.wr_seg = self.segmented(f, list(names), lambda v: self.refresh_wrapped(names[v]))
        self.wr_seg.set("This month")
        self.wr_seg.pack(anchor="w", pady=(12, 10))
        self.wr_img = ctk.CTkLabel(f, text="", font=self.f_body, text_color=T["dim"])
        self.wr_img.pack(fill="both", expand=True)
        self.wr_img.bind("<Configure>", lambda e=None: self.later("wr-fit", 120, self._fit_wrapped))
        self._wr_period = "month"
        self._wr_card = None

    def refresh_wrapped(self, period=None):
        self._wr_period = period = period or self._wr_period
        c1, c2 = T["accent"], T["accent2"]

        def work():
            st = wrapped_stats(load_plays(), period)
            cache = self.__dict__.setdefault("_wr_cover_cache", {})
            covers = {}
            for e in st["songs"]:
                if e["id"] in cache:
                    covers[e["id"]] = cache[e["id"]]
                elif e.get("thumb"):
                    try:
                        r = requests.get(hires(e["thumb"], 226), timeout=8)
                        covers[e["id"]] = Image.open(io.BytesIO(r.content))
                        covers[e["id"]].load()
                        cache[e["id"]] = covers[e["id"]]
                    except Exception:
                        pass
            return st, render_wrapped(st, covers, c1, c2)

        def done(r):
            if period != self._wr_period:
                return
            self._wr_stats, self._wr_card = r
            self._fit_wrapped()
        self.task(work, done, fail=lambda m: self.wr_img.configure(text=f"Couldn't make your Wrapped: {m}"))

    def _fit_wrapped(self):
        card = getattr(self, "_wr_card", None)
        if card is None:
            return
        try:
            h = max(200, self.wr_img.winfo_height() - 4)
            w = int(h * card.width / card.height)
            if w > self.wr_img.winfo_width() - 4:
                w = max(160, self.wr_img.winfo_width() - 4)
                h = int(w * card.height / card.width)
            self.wr_img.configure(image=ctk.CTkImage(card, card, size=(w, h)), text="")
        except tk.TclError:
            pass

    def save_wrapped(self):
        card = getattr(self, "_wr_card", None)
        if card is None:
            return
        folder = self.download_dir()
        try:
            os.makedirs(folder, exist_ok=True)
            name = safe_name(f"Audex Wrapped - {self._wr_stats['label']}") + ".png"
            path = os.path.join(folder, name)
            card.save(path)
        except OSError as e:
            self.toast(f"Couldn't save it: {e}", 6000)
            return
        self.toast(f"Saved {name}  ·  click to show", 7000, action=lambda: open_in_folder(path))

    def _flush_play(self):
        """Count the song that just stopped if it was listened to for 30 s or more."""
        rec = getattr(self, "_play_rec", None)
        acc = getattr(self, "_listen_acc", 0.0)
        self._play_rec, self._listen_acc = None, 0.0
        if rec and acc >= 30:
            log_play(rec[0], rec[1], acc)

    # ------------------------------------------------ listen together
    @staticmethod
    def _lt_track(t):
        return {k: t.get(k) for k in ("kind", "id", "title", "artist", "album", "dur", "thumb", "aid") if t.get(k)}

    def _lt_name(self):
        n = self.s.get("display_name")
        if not n:
            n = self._ask_text("Your name (friends in the session see it)", "Listen together")[:24] or "Friend"
            self._set("display_name", n)
        return n

    def together_menu(self):
        b = self.btn_lt
        x, y = b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + 4
        lt = getattr(self, "lt", None)
        if not lt:
            self.popup_menu([("Start a session", self.lt_host_start),
                             ("Join a friend's session…", self.lt_join)], x, y)
            return
        entries = [(f"Code: {lt.code}   (click to copy the invite)", self.lt_copy_invite), ("-", None)]
        entries += [(("★ " if k == self._lt_host_id else "• ") + n, lambda: None)
                    for k, n in self._lt_names.items()] or [("Waiting for friends to join…", lambda: None)]
        entries += [("-", None), ("Leave the session" if not self.lt_host else "End the session", self.lt_leave)]
        self.popup_menu(entries, x, y)

    def lt_copy_invite(self):
        lt = getattr(self, "lt", None)
        if not lt:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(f"Listen with me on Audex! Open Audex → Together → Join, and enter the code "
                                   f"{lt.code}\nGet Audex (free): {GITHUB_URL}")
        self.toast(f"Invite copied: send it to your friends (code {lt.code})", 6000)

    def _lt_open(self, code, host):
        name = self._lt_name()
        self.lt_host, self.lt_guest = host, not host
        self._lt_names = {}
        self._lt_host_id = None
        self._lt_target = None
        self._lt_last_sent = None
        self._lt_applying = False
        self._lt_ver = (0, "")
        self.lt = Room(code, lambda m: self.ui.put(("call", lambda: self._lt_msg(m))),
                       lambda ok: self.ui.put(("call", lambda: self._lt_conn(ok))))
        # everyone in the room can steer; whoever changed something last is the "leader" whose player the
        # others follow (the host leads until someone else touches the controls)
        self._lt_leader = self.lt.me if host else None
        if host:
            self._lt_host_id = self.lt.me
        self._lt_names[self.lt.me] = name + " (you)"
        self.lt.send(t="hello", name=name, host=host)
        self._lt_ui()

    def lt_host_start(self):
        self._lt_open(new_room_code(), True)
        self.lt_copy_invite()
        self.toast(f"Session started: code {self.lt.code} (invite copied). Anyone who joins can pick songs too.",
                   9000)
        self._lt_broadcast(force=True)

    def lt_join(self, code=None):
        if not self.s.get("display_name"):
            self._lt_name()
        code = clean_room_code(code or self._ask_text("Enter the code your friend sent you (like K7P2-9QXM)",
                                                      "Join a session"))
        if not code:
            return
        self._lt_open(code, False)
        self.toast(f"Joining {code}…", 6000)

    def lt_leave(self):
        lt = getattr(self, "lt", None)
        if not lt:
            return
        lt.send(t="end" if self.lt_host else "bye")
        threading.Timer(2.0, lt.close).start()   # let the goodbye go out
        self.lt = None
        self.lt_host = self.lt_guest = False
        self._lt_ui()
        self.toast("Left the listening session")

    def _lt_conn(self, ok):
        if getattr(self, "lt", None):
            self.toast("Listen together: reconnected" if ok else "Listen together: connection lost, retrying…", 4000)
            if ok and self._lt_leader == self.lt.me:
                self._lt_broadcast(force=True)

    def _lt_ui(self):
        try:
            lt = getattr(self, "lt", None)
            n = len(getattr(self, "_lt_names", {}) or {})
            wide = getattr(self, "_tb_wide", True)
            self.btn_lt.configure(text=(f"Together · {n}" if lt else "Together") if wide else (str(n) if lt else ""),
                                  width=0 if wide else 36,
                                  fg_color=T["accent"] if lt else T["side"],
                                  text_color=T["on_accent"] if lt else T["fg"],
                                  image=self.icon("together", T["on_accent"] if lt else T["dim"], 16))
        except (AttributeError, tk.TclError):
            pass

    def _lt_follower(self):
        """In a room and someone else's player is the one to follow: don't move on or fetch radio by yourself."""
        lt = getattr(self, "lt", None)
        return bool(lt) and getattr(self, "_lt_leader", None) != lt.me

    def _lt_acted(self, paused=None):
        """This user changed something (song, pause, seek, queue): it happened here straight away; now tell
        everyone, and become the one the others follow."""
        lt = getattr(self, "lt", None)
        if not lt or getattr(self, "_lt_applying", False):
            return
        self._lt_leader = lt.me
        self._lt_target = None
        self._lt_ver = (self._lt_ver[0] + 1, lt.me)
        self.root.after(30, lambda: self._lt_broadcast(force=True, paused=paused))

    def _lt_state(self, paused=None):
        t = self.current()
        p0, t0 = self._pos_at
        if paused is None:
            paused = self._play_icon == "play"
        pos = p0 + (time.time() - t0) if (self._clock_runs and not paused) else p0
        return {"track": self._lt_track(t) if t else None, "pos": round(pos, 2), "at": time.time(),
                "paused": bool(paused), "next": [self._lt_track(x) for _, x in self.up_next(40)]}

    def _lt_broadcast(self, force=False, paused=None):
        """Leader: send the playback state when it changed (song, pause, a seek or the queue)."""
        lt = getattr(self, "lt", None)
        if not lt or self._lt_leader != lt.me:
            return
        st = self._lt_state(paused)
        key = ((st["track"] or {}).get("id"), st["paused"], tuple(x.get("id") for x in st["next"][:8]))
        last = self._lt_last_sent
        if not force and last and last[0] == key:
            exp = last[1] + (0 if st["paused"] else time.time() - last[2])
            if abs(exp - st["pos"]) < 2.0 and time.time() - last[2] < 20:
                return
        self._lt_last_sent = (key, st["pos"], time.time())
        lt.send(t="state", v=self._lt_ver[0], name=self.s.get("display_name"), **st)

    def _lt_roster(self):
        self.lt.send(t="roster", names={k: v.replace(" (you)", "") for k, v in self._lt_names.items()},
                     host=self.lt.me)

    def _lt_msg(self, m):
        lt = getattr(self, "lt", None)
        if not lt:
            return
        t, who = m.get("t"), m.get("from")
        name = str(m.get("name") or self._lt_names.get(who) or "Someone")[:24]
        if t == "hello":
            new = who not in self._lt_names
            self._lt_names[who] = name
            if m.get("host"):
                self._lt_host_id = who
                if self._lt_leader is None:
                    self._lt_leader = who
            if self.lt_host:
                self._lt_roster()
            if self._lt_leader == lt.me:
                self._lt_broadcast(force=True)
            if new:
                self.toast(f"{name} joined", 4000)
        elif t == "roster" and self.lt_guest:
            me = lt.me
            self._lt_names = {k: (v + " (you)" if k == me else v) for k, v in (m.get("names") or {}).items()}
            self._lt_names.setdefault(me, self.s.get("display_name", "You") + " (you)")
            self._lt_host_id = m.get("host")
        elif t == "bye":
            if self._lt_names.pop(who, None):
                self.toast(f"{name} left", 3500)
                if self.lt_host:
                    self._lt_roster()
                    if self._lt_leader == who:   # whoever led left: the host carries on from where it is
                        self._lt_acted()
        elif t == "end" and self.lt_guest:
            lt.close()
            self.lt = None
            self.lt_guest = False
            self.toast("The host ended the listening session", 6000)
        elif t == "state":
            ver = (int(m.get("v") or 0), str(who or ""))
            if ver < self._lt_ver:
                return   # older than what we already have (two people pressed at once: the later one wins)
            changed = ver != self._lt_ver and self._lt_ver[0] > 0   # someone pressed something (not a resync)
            self._lt_ver, self._lt_leader = ver, who
            if who not in self._lt_names:
                self._lt_names[who] = name
            self._lt_apply(m, name if changed else None)
        elif self.lt_host and t in ("ctl", "play", "add"):
            # older Audex versions send their buttons to the host instead of playing them themselves
            tr = m.get("track")
            if t == "play" and tr:
                self.play_now(tr)
            elif t == "add" and tr:
                self.enqueue(tr, nxt=bool(m.get("next")))
            elif t == "ctl":
                {"toggle": self.toggle, "next": self.next, "prev": self.prev}.get(m.get("do"), lambda: None)()
        self._lt_ui()

    def _lt_apply(self, m, by=None):
        """Follow the leader's song, position and pause state (as fast as the message got here)."""
        tr = m.get("track")
        if not tr:
            return
        now = time.time()
        at = float(m.get("at") or 0)
        rx = float(m.get("_rx") or now)
        # the sender's clock may be off: trust its timestamp only if it's close to when the message arrived
        t0 = at if 0 <= rx - at < 3 else rx - 0.25
        paused = bool(m.get("paused"))
        self._lt_target = {"pos": float(m.get("pos") or 0) + (0 if paused else now - t0), "at": now,
                           "paused": paused, "id": tr["id"]}
        cur = self.current()
        nxt = [x for x in (m.get("next") or []) if isinstance(x, dict) and x.get("id")]
        self._lt_applying = True
        try:
            if not cur or cur.get("id") != tr["id"]:
                if 0 <= self.index + 1 < len(self.queue) and self.queue[self.index + 1].get("id") == tr["id"]:
                    keep = self.queue[:self.index + 2]
                else:
                    keep = self.queue[:self.index + 1] + [tr]
                keep = keep[-100:]
                self.queue = keep + nxt
                self._play_index_local(len(keep) - 1)
                if by:
                    self.toast(f"{by} played “{short(tr.get('title'), 34)}”", 3500)
            else:
                self.queue[self.index + 1:] = nxt
                self.refresh_panel()
                if self.page == "queue":
                    self.refresh_queue()
        finally:
            self._lt_applying = False
        self._lt_follow()

    def _lt_follow(self, s=None):
        """Once the song is actually playing, line it up with the leader (seek / pause)."""
        tg = getattr(self, "_lt_target", None)
        cur = self.current()
        if not (tg and self._lt_follower() and cur and cur.get("id") == tg["id"]):
            return
        if s is None or s["pos"] is None or s.get("loading") or s["idle"]:
            return
        now = time.time()
        want = tg["pos"] + (0 if tg["paused"] else now - tg["at"])
        if abs(s["pos"] - want) > 0.8 and (not self.dur or want < self.dur - 1):
            self.engine.send("seek", max(0.0, want + 0.15))   # a seek takes a moment to land
            self._pos_at = (want, now)
        if bool(s["paused"]) != tg["paused"]:
            self.engine.send("toggle")
        self._lt_target = dict(tg, pos=want, at=now)
        if abs(s["pos"] - want) <= 0.8 and bool(s["paused"]) == tg["paused"]:
            self._lt_target = None   # in sync: stop correcting until something new arrives

    # ------------------------------------------------ Spotify import / sync
    def import_spotify(self, link=None):
        link = link or self._ask_text("Paste a Spotify playlist, album or song link\n(open.spotify.com/… → Share → "
                                      "Copy link). The playlist must be public.", "Import from Spotify")
        if not link:
            return
        sp = spotify_link(link)
        if not sp:
            self.toast("That doesn't look like a Spotify link (open.spotify.com/playlist/…)", 6000)
            return
        kind, sid = sp
        self.toast("Reading the Spotify " + kind + "…", 8000)

        def progress(n, total):
            self.ui.put(("call", lambda: self.toast(f"Finding the songs on YouTube Music… {n}/{total}", 8000)))

        def work():
            name, songs = spotify_tracks(kind, sid)
            found = self._match_all(songs, progress)
            return name, songs, found

        def done(r):
            name, songs, found = r
            tracks = [t for t in found if t]
            if not tracks:
                self.toast("Couldn't find those songs on YouTube Music", 6000)
                return
            missed = len(songs) - len(tracks)
            note = f" ({missed} not found)" if missed else ""
            if kind != "track" and self.authed and not getattr(self, "auth_expired", False):
                self._spotify_to_playlist(kind, sid, name, songs, found, note)
            else:
                self.queue = tracks
                self.play_index(0)
                self.toast(f"Playing “{short(name, 30)}” from Spotify: {len(tracks)} songs{note}"
                           + ("" if kind == "track" or self.authed else
                              ". Connect your account (Settings) to save it as a synced playlist"), 9000)
        self.task(work, done, fail=lambda m: self.toast(f"Couldn't import from Spotify: {m}", 8000))

    def _match_all(self, songs, progress=None):
        from concurrent.futures import ThreadPoolExecutor
        yt = self.yt_anon()
        found = [None] * len(songs)
        n = [0]
        lock = threading.Lock()

        def one(i):
            found[i] = match_on_youtube(yt, songs[i])
            with lock:
                n[0] += 1
                if progress and (n[0] % 5 == 0 or n[0] == len(songs)):
                    progress(n[0], len(songs))
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(one, range(len(songs))))
        return found

    def _spotify_to_playlist(self, kind, sid, name, songs, found, note):
        vids = list(dict.fromkeys(t["id"] for t in found if t))

        def work():
            pid = self.yt().create_playlist(name[:150], f"Imported from Spotify with Audex (open.spotify.com/{kind}/{sid})",
                                            privacy_status="PRIVATE", video_ids=vids)
            if not isinstance(pid, str):
                raise RuntimeError(str(pid)[:200])
            return pid

        def done(pid):
            self._my_pl = None
            links = self.s.setdefault("spotify_links", {})
            links[pid] = {"kind": kind, "id": sid, "name": name, "known": [s_["key"] for s_ in songs],
                          "synced": time.time()}
            self.save_settings()
            self._refresh_spotify_ui()
            self.toast(f"“{short(name, 30)}” is now a YouTube Music playlist with {len(vids)} songs{note}. "
                       "New songs added on Spotify sync over automatically.", 9000)
            if self.page == "library":
                self.refresh_library()
        self.task(work, done, fail=lambda m: self.auth_failed(m, "save the Spotify playlist") if self.is_auth_error(m)
                  else self.toast(f"Couldn't save the playlist: {m}", 7000))

    def sync_spotify(self, manual=False):
        """Add songs that were added on Spotify since the last sync to the linked YouTube Music playlists."""
        links = dict(self.s.get("spotify_links") or {})
        if not links or not self.authed:
            if manual:
                self.toast("Nothing to sync: import a Spotify playlist first" if not links else
                           "Connect your YouTube Music account first (Settings)")
            return

        def work():
            added = {}
            for pid, ln in links.items():
                try:
                    if ln["kind"] == "liked" or (self.spotify.signed_in and ln["kind"] == "playlist"):
                        try:
                            _, songs = self.spotify.tracks(ln["kind"], ln["id"])
                        except Exception:
                            if ln["kind"] == "liked":
                                raise
                            _, songs = spotify_tracks(ln["kind"], ln["id"])
                    else:
                        _, songs = spotify_tracks(ln["kind"], ln["id"])
                except Exception as e:
                    log(f"spotify sync: {ln.get('name')}: {e}")
                    continue
                known = set(ln.get("known") or [])
                new = [x for x in songs if x["key"] not in known]
                if new:
                    vids = [t["id"] for t in self._match_all(new) if t]
                    if vids:
                        self.yt().add_playlist_items(pid, vids, duplicates=False)
                    added[pid] = len(vids)
                ln["known"] = list(dict.fromkeys(list(known) + [x["key"] for x in songs]))
                ln["synced"] = time.time()
            return added

        def done(added):
            cur = self.s.setdefault("spotify_links", {})
            for pid, ln in links.items():
                if pid in cur:
                    cur[pid] = ln
            self.save_settings()
            self._refresh_spotify_ui()
            n = sum(added.values())
            if n:
                self._my_pl = None
                self.toast(f"Spotify sync: added {n} new song{'s' if n > 1 else ''}", 6000)
            elif manual:
                self.toast("Spotify sync: everything is up to date")
        self.task(work, done, fail=lambda m: self.auth_failed(m, "sync Spotify playlists") if self.is_auth_error(m)
                  else (self.toast(f"Spotify sync failed: {m}", 6000) if manual else log(f"spotify sync failed: {m}")))

    def spotify_signin(self):
        self.toast("Sign in to Spotify in the window that opened…", 6000)

        def work():
            r = run_signin("spotify")
            if not r.get("token"):
                raise RuntimeError("closed")
            self.spotify.set_token(r["token"], r.get("expires") or time.time() + 2400)
            return True

        def done(_):
            self._refresh_spotify_acct()
            self.toast(f"Spotify connected ({self.spotify.name}). Pick playlists to bring over.", 6000)
            self.import_my_spotify()

        def fail(m):
            if m != "closed":
                self.toast(f"Spotify sign-in didn't work: {m}", 8000)
        self.task(work, done, fail)

    def spotify_signout(self):
        self.spotify.sign_out()
        self._refresh_spotify_acct()
        self.toast("Signed out of Spotify")

    def import_my_spotify(self, x=None, y=None):
        """Pick one of your own Spotify playlists (private ones and Liked Songs too) to bring over."""
        if not self.spotify.signed_in:
            self.spotify_signin()
            return
        self.toast("Loading your Spotify playlists…", 4000)
        if x is None:
            try:
                x, y = self.root.winfo_pointerx(), self.root.winfo_pointery()
            except tk.TclError:
                x, y = 300, 300

        def done(pls):
            linked = {(ln.get("kind"), ln.get("id")) for ln in (self.s.get("spotify_links") or {}).values()}
            entries = []
            for p in pls[:40]:
                n = f"   ({p['count']})" if p.get("count") else ""
                mark = "✓ " if (p["kind"], p["id"]) in linked else ""
                entries.append((mark + short(p["name"], 40) + n, lambda p=p: self._import_my(p)))
            self.toast("", 1)
            self.popup_menu(entries or [("No playlists found", lambda: None)], x, y)
        self.task(self.spotify.playlists, done,
                  fail=lambda m: self.toast(f"Couldn't load your Spotify playlists: {m}", 8000))

    def _import_my(self, p):
        kind, sid = p["kind"], p["id"]
        self.toast(f"Reading “{short(p['name'], 30)}” from Spotify…", 8000)

        def progress(n, total):
            self.ui.put(("call", lambda: self.toast(f"Finding the songs on YouTube Music… {n}/{total}", 8000)))

        def work():
            name, songs = self.spotify.tracks(kind, sid)
            if not songs:
                raise RuntimeError("that playlist is empty")
            return name, songs, self._match_all(songs, progress)

        def done(r):
            name, songs, found = r
            tracks = [t for t in found if t]
            if not tracks:
                self.toast("Couldn't find those songs on YouTube Music", 6000)
                return
            missed = len(songs) - len(tracks)
            note = f" ({missed} not found)" if missed else ""
            if self.authed and not getattr(self, "auth_expired", False):
                self._spotify_to_playlist(kind, sid, name, songs, found, note)
            else:
                self.queue = tracks
                self.play_index(0)
                self.toast(f"Playing “{short(name, 30)}” from Spotify: {len(tracks)} songs{note}. Sign in to "
                           "YouTube Music (Settings) to keep it as a synced playlist", 9000)
        self.task(work, done, fail=lambda m: self.toast(f"Couldn't import from Spotify: {m}", 8000))

    def _refresh_spotify_acct(self):
        box = getattr(self, "sp_acct", None)
        if not box:
            return
        try:
            for w in box.winfo_children():
                w.destroy()
            if self.spotify.signed_in:
                self.pill(box, "Sign out", self.spotify_signout).pack(side="right")
                self.pill(box, "Import my playlists…", lambda: self.import_my_spotify(), primary=True,
                          icon="link").pack(side="right", padx=(0, 8))
                text = f"Signed in as {self.spotify.name}. Private playlists and Liked Songs can come over too."
            else:
                self.pill(box, "Sign in with Spotify", self.spotify_signin, primary=True, icon="account").pack(
                    side="right")
                text = "Sign in to bring over your own playlists, private ones and Liked Songs included."
            self._sp_acct_desc.configure(text=text)
        except tk.TclError:
            pass

    def unlink_spotify(self, pid):
        (self.s.get("spotify_links") or {}).pop(pid, None)
        self.save_settings()
        self._refresh_spotify_ui()
        self.toast("Stopped syncing that playlist (it stays on YouTube Music)")

    def _refresh_spotify_ui(self):
        box = getattr(self, "sp_box", None)
        if not box:
            return
        try:
            for w in box.winfo_children():
                w.destroy()
            links = self.s.get("spotify_links") or {}
            if not links:
                ctk.CTkLabel(box, text="No synced playlists yet.", font=self.f_small, text_color=T["faint"],
                             anchor="w").pack(fill="x")
            for pid, ln in links.items():
                row = ctk.CTkFrame(box, fg_color="transparent")
                row.pack(fill="x", pady=2)
                when = time.strftime("%d %b %H:%M", time.localtime(ln.get("synced") or 0))
                ctk.CTkLabel(row, text=short(ln.get('name'), 40), font=self.f_bold, text_color=T["fg"],
                             anchor="w").pack(side="left")
                ctk.CTkLabel(row, text=f"   {len(ln.get('known') or [])} songs · synced {when}", font=self.f_small,
                             text_color=T["dim"], anchor="w").pack(side="left")
                ctk.CTkButton(row, text="Stop syncing", width=0, height=26, corner_radius=13, font=self.f_small,
                              fg_color=T["card2"], hover_color=T["hover"], text_color=T["dim"],
                              command=lambda p=pid: self.unlink_spotify(p)).pack(side="right")
        except tk.TclError:
            pass

    def remove_from_playlist(self, item):
        c = self.coll
        if not (c and c.get("owned") and item.get("svid")):
            return
        pid, title = c["item"]["id"], c["item"].get("title") or "playlist"

        def work():
            r = self.yt().remove_playlist_items(pid, [{"videoId": item["id"], "setVideoId": item["svid"]}])
            if "SUCCEEDED" not in str(r):
                raise RuntimeError(str(r)[:200])

        def done(_):
            if self.coll is c:
                c["tracks"] = [t for t in c["tracks"] if t.get("svid") != item["svid"]]
                self._render_collection()
            self.toast(f"Removed from {short(title, 34)}")

        self.task(work, done, fail=lambda m: self.auth_failed(m, "remove a song") if self.is_auth_error(m)
                  else self.toast(f"Couldn't remove it: {m}", 6000))

    def delete_playlist(self, item):
        if not self.confirm(f"Delete “{short(item.get('title') or 'playlist', 40)}”?",
                            "It's removed from your YouTube Music account. This can't be undone.",
                            ok="Delete", danger=True):
            return

        def done(_):
            self._my_pl = None
            self.unsave_item(item) if self.is_saved(item) else None
            self.toast("Playlist deleted")
            if self.page == "library":
                self.refresh_library()
            elif self.page == "collection" and self.coll and self.coll["item"].get("id") == item["id"]:
                self.show("library")

        self.task(lambda: self.yt().delete_playlist(item["id"]), done,
                  fail=lambda m: self.auth_failed(m, "delete a playlist") if self.is_auth_error(m)
                  else self.toast(f"Couldn't delete it: {m}", 6000))

    def toggle_like(self):
        t = self.current()
        if not t:
            return
        it = dict(t, kind="song")
        liked = not self.is_saved(it)
        if liked:
            self.save_item(it)
        else:
            self.unsave_item(it)
        self._sync_like()
        if os.path.exists(AUTH_FILE):  # keep your YouTube Music likes in step
            vid = t["id"]
            self.task(lambda: self.yt().rate_song(vid, "LIKE" if liked else "INDIFFERENT"),
                      fail=lambda m: self.auth_failed(m, "like a song") if self.is_auth_error(m)
                      else log("rate_song failed: " + m))

    # ------------------------------------------------ lyrics
    def _load_lyrics(self, t):
        vid = t["id"] if t else None
        self.lyrics_vid = vid
        if not t:
            self.lyr.set("empty")
            return
        if vid in self.lyrics_cache:
            d = self.lyrics_cache[vid]
            self.lyr.set("ok" if d else "none", d)
            self._update_lyr()
            return
        self.lyr.set("loading")

        def done(d):
            self.lyrics_cache[vid] = d
            while len(self.lyrics_cache) > 40:
                self.lyrics_cache.pop(next(iter(self.lyrics_cache)))
            if self.lyrics_vid == vid:
                self.lyr.set("ok" if d else "none", d)
                self._update_lyr()

        def fail(m):
            if self.lyrics_vid == vid:
                self.lyr.set("none")

        self.task(lambda: fetch_lyrics(self.yt_anon(), t), done, fail)

    def est_pos(self):
        if self.demo_pos is not None:
            return self.demo_pos[0] + time.time() - self.demo_pos[1]
        p, t0 = self._pos_at
        if not (self.playing and getattr(self, "_clock_runs", False)):
            return p
        return p + min(1.0, time.time() - t0)  # mpv reports every 0.4 s; never run ahead of it

    def lyr_pos(self):
        """Song position for lyrics, with this song's manual sync offset."""
        t = self.current()
        off = self.s["lyr_offsets"].get(t["id"], 0.0) if t else 0.0
        return self.est_pos() + 0.15 + off

    def lyr_nudge(self, d):
        t = self.current()
        if not t:
            return
        offs = self.s["lyr_offsets"]
        v = round(offs.get(t["id"], 0.0) + d, 2)
        if abs(v) < 0.01:
            offs.pop(t["id"], None)
        else:
            offs[t["id"]] = v
        while len(offs) > 300:
            offs.pop(next(iter(offs)))
        self.save_settings()
        self.toast(f"Lyrics timing {v:+.1f}s" + ("  (later)" if v < 0 else "  (earlier)" if v > 0 else ""), 1500)
        self.lyr.tick(force=True)
        try:
            self.lyr.draw_sync()
        except tk.TclError:
            pass

    def seek_to(self, sec):
        self.engine.send("seek", float(sec))
        self._pos_at = (float(sec), time.time())
        self.seek_hold = time.time() + 0.6
        if self.demo_pos is not None:
            self.demo_pos = (float(sec), time.time())
        self._lt_acted()

    def _lyr_visible(self):
        win_ok = self.root.state() not in ("withdrawn", "iconic")
        synced = self.lyr._synced()
        return self.chill is not None or (win_ok and (self.page == "lyrics" or (self.page == "now" and synced))) or \
            (self.overlay is not None and self.s["overlay_lyrics"] and synced)

    def _update_lyr(self):
        if not self._lyr_on and self._lyr_visible():
            self._lyr_on = True
            self._lyr_tick()

    def _lyr_tick(self):
        try:
            if not self._lyr_visible():
                self._lyr_on = False
                if self.overlay:
                    self.overlay.set_lines(None)
                return
            if self.page == "lyrics":
                self.lyr.tick()
            around = self.lyr.lines_around()
            if self.page == "now":
                self.np.set_lines(around)
            if self.overlay:
                self.overlay.set_lines(around if self.s["overlay_lyrics"] else None)
            if self.chill:
                # the slide starts a moment before the line so it has settled when the singing starts
                self.chill.set_lyrics(self.lyr.lines_around(lead=0.35) if self.chill.mode != "cover" else around)
                self.chill.paint_words(self.lyr.progress(0.35 if self.chill.mode != "cover" else 0.0)[1])
        except tk.TclError:
            pass
        self.root.after(40, self._lyr_tick)

    def _load_np_cover(self, t):
        url = hires(t.get("thumb")) if t else None
        self._np_cover = url
        if not url:
            self.np.set_cover(None)
            return

        def work():
            r = requests.get(url, timeout=12)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            return square(im).resize((512, 512), Image.LANCZOS)

        def done(im):
            if self._np_cover == url:
                self.np.set_cover(im)
                self.cover_col = cover_colour(im)
                self.lyr.set_colour(self.cover_col)
                if self.chill:
                    self.chill.set_cover(im, self.cover_col)

        self.task(work, done, fail=lambda m: self.np.layout() if self._np_cover == url else None)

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
                why = explain_play_error(self.resolver.errors.get(vid))
                if why:
                    self.toast(why, 7000)
                self.engine.send("load", watch, None, False)

        hit = self.resolver.get(vid)
        if hit:
            load(hit)
        elif self.resolver.available():
            self.resolver.resolve(vid, lambda res: self.ui.put(("call", lambda: load(res))), prio=0)
            self.root.after(12000, lambda: load(None))  # still nothing: let mpv look it up itself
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
            self.refresh_panel()
            self._prefetch()
            if self.page == "queue":
                self.refresh_queue()
            if self.page == "now":
                self.np.layout()
            if self.pending_next:
                self.pending_next = False
                if new:
                    self.play_index(self.index + 1)

        def fail(m):
            self.radio_loading = False
            log(f"radio failed: {m}")

        self.task(work, done, fail)

    def next(self, auto=False):
        if auto and self._lt_follower():
            return   # in a room, only the player everyone follows moves on by itself
        if not self.queue:
            return
        if auto and self.sleep_eos:
            self.sleep_eos = False
            self._sync_sleep_btn()
            self.toast("Sleep timer: stopped after the song. Good night", 6000)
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
            self.seek_to(0)
        else:
            self.play_index(self.index - 1)

    def toggle(self):
        if self.index < 0:
            if self.queue:
                self.play_index(0)
            return
        if self.idle and self._play_icon == "play":  # stopped (e.g. by the sleep timer) -> start again
            self.play_index(self.index)
            return
        was = self._play_icon == "pause"
        self.engine.send("toggle")
        self._lt_acted(paused=was)

    def start_radio(self, item):
        self.toast("Starting radio from " + short(item.get("title"), 40) + "…")

        def work():
            wp = self.yt().get_watch_playlist(videoId=item["id"], radio=True, limit=50)
            return [t for t in (track_from(x) for x in wp.get("tracks", [])) if t and t["id"] != item["id"]]

        def done(tracks):
            self.queue = [dict(item, kind="song")] + tracks
            self.play_index(0)

        self.task(work, done)

    # ------------------------------------------------ sleep timer
    def sleep_menu(self):
        b = self.btn_sleep
        items = [(f"Stop in {m} minutes", lambda m=m: self.set_sleep(m)) for m in (15, 30, 45, 60, 90)]
        items += [("Stop at the end of this song", lambda: self.set_sleep("eos"))]
        if self.sleep_at or self.sleep_eos:
            items = [("Turn sleep timer off", lambda: self.set_sleep(None)), ("-", None)] + items
        self.popup_menu(items, b.winfo_rootx(), b.winfo_rooty() - 10 - 26 * len(items))

    def set_sleep(self, m):
        self.sleep_at, self.sleep_eos = None, False
        if m == "eos":
            self.sleep_eos = True
            self.toast("Music stops after this song")
        elif m:
            self.sleep_at = time.time() + m * 60
            self.toast(f"Music stops in {m} minutes (fades out)")
        else:
            self.toast("Sleep timer off")
        self._sync_sleep_btn()

    def sleep_label(self):
        if self.sleep_eos:
            return "☾  SLEEP AFTER THIS SONG"
        if self.sleep_at:
            return f"☾  SLEEP IN {max(1, int((self.sleep_at - time.time()) // 60 + 1))} MIN"
        return ""

    def _sync_sleep_btn(self):
        try:
            self.btn_sleep.configure(image=self.icon("moon", T["accent"] if (self.sleep_at or self.sleep_eos)
                                                     else T["dim"], 17))
        except (tk.TclError, AttributeError):
            pass

    def _sleep_fade(self, step=0):
        steps = 24
        if step < steps:
            self.engine.send("volume", self.s["volume"] * (1 - (step + 1) / steps))
            self.root.after(500, lambda: self._sleep_fade(step + 1))
            return
        if self.playing:
            self.engine.send("toggle")
        self.root.after(800, lambda: self.engine.send("volume", self.s["volume"]))
        self._fading = False
        self.toast("Sleep timer: music paused. Good night", 6000)

    # ------------------------------------------------ chill mode
    def toggle_chill(self, auto=False):
        if self.chill:
            self.chill.destroy()
            self.chill = None
            self.chill_auto = False
            if self.overlay:
                self.overlay.win.deiconify()
        else:
            try:
                self.chill = ChillMode(self)
                self.chill_auto = auto
                self._chill_play = None
                self.chill.cover, self.chill.colour = self.np.cover_src, self.cover_col
                self.chill.layout()
                self._set_play_icon(self._play_icon or "play")
                if self.overlay:
                    self.overlay.win.withdraw()
            except Exception:
                log("chill mode failed\n" + traceback.format_exc())
                if self.chill:
                    self.chill.destroy()
                self.chill = None
        self._update_awake()
        self._update_anim()
        self._update_lyr()

    def _update_awake(self):
        want = bool(self.chill) or (self.playing and (self.s["awake_playing"] or self.s["chill_idle"] > 0))
        if want != self._awake:
            self._awake = want
            keep_awake(want)

    # ------------------------------------------------ Discord "Listening to Audex"
    def _rpc_id(self):
        return str(self.s.get("discord_app_id") or DISCORD_APP_ID or "").strip()

    def _rpc_setup(self):
        on = bool(self.s.get("discord_rpc")) and bool(self._rpc_id())
        if on and not self.rpc:
            self.rpc = DiscordRPC(self._rpc_id())
            self._rpc_last = None
            self.root.after(1500, self._rpc_tick)
        elif not on and self.rpc:
            self.rpc.close()
            self.rpc = None

    def _rpc_activity(self):
        t = self.current()
        if not t:
            return None
        if not self.playing:
            # paused clears it (like Spotify); short gaps while the next song loads don't
            if time.time() - self._rpc_quiet > 4 or (self._rpc_last or {}).get("_id") != t["id"]:
                return None
            return self._rpc_last
        self._rpc_quiet = time.time()
        dur = self.dur or _secs(t.get("dur")) or 0
        start = time.time() - max(0.0, self.est_pos())

        def clip(x, n):
            x = (x or "").strip()
            x = x if len(x) <= n else x[:n - 1] + "…"
            return x if len(x) >= 2 else (x + "  ")[:2]
        song, artist = clean_track_text(t.get("title"), t.get("artist"))
        album = (t.get("album") or "").strip()
        thumb = hires(t.get("thumb"), 512) if t.get("thumb") else ""
        if not thumb.startswith("https://") or len(thumb) > 250:
            thumb = f"https://i.ytimg.com/vi/{t['id']}/hqdefault.jpg"
        act = {"type": 2, "status_display_type": 2,       # "Listening to <song title>" in the member list
               "details": clip(song, 128),
               "state": clip(artist or "YouTube Music", 128),
               "assets": {"large_image": thumb},
               "buttons": [{"label": "Listen on YouTube Music",
                            "url": f"https://music.youtube.com/watch?v={t['id']}"},
                           {"label": "Get Audex (free)", "url": GITHUB_URL}],   # max 2 buttons, 32 chars each
               "_id": t["id"], "_start": start}
        if album and album.lower() not in (song.lower(), (t.get("title") or "").lower()):
            act["assets"]["large_text"] = clip(album, 128)   # third line: only when it adds something
        if dur:
            act["timestamps"] = {"start": int(start * 1000), "end": int((start + dur) * 1000)}
        return act

    def _rpc_tick(self):
        if not self.rpc:
            return
        try:
            act = self._rpc_activity()
            last = self._rpc_last
            changed = (act is None) != (last is None) or (
                act is not None and (act["_id"] != last["_id"]
                                     or abs(act["_start"] - last["_start"]) > 2.5        # seeked
                                     or ("timestamps" in act) != ("timestamps" in last)))  # length now known
            if changed:
                self._rpc_last = act
                self.rpc.set({k: v for k, v in act.items() if not k.startswith("_")} if act else None)
        except Exception:
            log("discord tick failed\n" + traceback.format_exc())
        self.root.after(1000, self._rpc_tick)

    def _idle_check(self):
        if IS_WIN:  # diagnostics: Windows stops drawing images/text when a process runs out of GDI handles
            try:
                import ctypes
                k = ctypes.windll.kernel32.GetCurrentProcess()
                gdi, user = (ctypes.windll.user32.GetGuiResources(k, 0), ctypes.windll.user32.GetGuiResources(k, 1))
                if gdi > 2500 or user > 2500:
                    log(f"handles: gdi={gdi} user={user}")
            except Exception:
                pass
        try:
            mins = self.s["chill_idle"]
            if mins and self.playing and not self.chill and idle_seconds() >= mins * 60:
                log("idle -> chill mode")
                self.toggle_chill(auto=True)
        except Exception:
            log("idle check failed\n" + traceback.format_exc())
        self.root.after(10000, self._idle_check)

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
        self.btn_shuffle.configure(image=self.icon("shuffle", T["accent"] if self.s["shuffle"] else T["dim"], 18))
        rep = self.s["repeat"]
        self.btn_repeat.configure(image=self.icon("repeat1" if rep == "one" else "repeat",
                                                  T["accent"] if rep != "off" else T["dim"], 18))

    def _seek_changed(self, v):
        self.seek_hold = time.time() + 0.8
        self.t_pos.configure(text=fmt_time(v))
        self.later("seek", 220, lambda: self.dur and self.engine.send("seek", float(v)))

    def _vol_changed(self, v):
        self._cf_in = None
        self.s["volume"] = int(v)
        self.engine.send("volume", int(v))
        if self.muted:
            self.toggle_mute()
        self.save_settings()

    def _vol_step(self, d):
        v = max(0, min(100, self.s["volume"] + d))
        try:
            self.vol.set(v)
        except tk.TclError:
            pass
        self._vol_changed(v)
        if self.overlay:
            self.toast(f"Volume {v}%", 900)

    def toggle_mute(self):
        self.muted = not self.muted
        self.engine.send("mute", self.muted)
        self.btn_mute.configure(image=self.icon("mute" if self.muted else "volume",
                                                T["accent"] if self.muted else T["dim"], 18))

    def _set_cover(self, label, url, size, circle=False):
        label._want = url
        ph = placeholder_cover(size * 2)
        try:
            label.configure(image=ctk.CTkImage(ph, ph, size=(size, size)))
        except tk.TclError:
            return
        if not url:
            return
        key = (url, size, circle)
        if key in self._img_cache:
            im = self._img_cache[key]
            label.configure(image=ctk.CTkImage(im, im, size=(size, size)))
            return

        def work():
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            im = square(im)
            return rounded(im.resize((size * 2, size * 2), Image.LANCZOS), size if circle else size // 4)

        def done(im):
            if len(self._img_cache) > 80:
                self._img_cache.pop(next(iter(self._img_cache)))
            self._img_cache[key] = im
            if getattr(label, "_want", None) == url:
                try:
                    label.configure(image=ctk.CTkImage(im, im, size=(size, size)))
                except tk.TclError:
                    pass

        self.task(work, done, fail=lambda m: None)

    # ------------------------------------------------ overlay / tray / window
    def toggle_overlay(self):
        if self.overlay:
            self.overlay.destroy()
            self.overlay = None
            self.s["overlay_on"] = False
        else:
            try:
                self.overlay = Overlay(self)
                self.overlay.set_playing(self._play_icon == "pause")
                self.overlay.set_progress(self.pos, self.dur)
                self.s["overlay_on"] = True
            except Exception:
                log("overlay failed\n" + traceback.format_exc())
                self.overlay = None
        try:
            self.btn_ov.configure(image=self.icon("overlay", T["accent"] if self.overlay else T["dim"], 18))
        except tk.TclError:
            pass
        self.save_settings()
        self._update_anim()
        self._update_lyr()

    def toggle_taskbar(self):
        if self.taskbar:
            self.taskbar.destroy()
            self.taskbar = None
            self.s["taskbar_on"] = False
        else:
            try:
                self.taskbar = TaskbarPlayer(self)
                self.s["taskbar_on"] = True
            except Exception:
                log("taskbar player failed\n" + traceback.format_exc())
                self.taskbar = None
        try:
            self.sw_taskbar.select() if self.taskbar else self.sw_taskbar.deselect()
        except (AttributeError, tk.TclError):
            pass
        self.save_settings()

    def set_overlay_size(self, name):
        if name not in OVERLAY_SIZES:
            return
        self.s["overlay_size"], self.s["overlay_w"], self.s["overlay_h"] = name, None, None
        try:
            self.ov_size.set(name)
        except (AttributeError, tk.TclError):
            pass
        if self.overlay:   # rebuild at the new size, same place
            self.toggle_overlay()
            self.toggle_overlay()
        self.save_settings()

    def set_overlay_alpha(self, a):
        self.s["overlay_alpha"] = max(0.4, min(1.0, a))
        if self.overlay:
            try:
                self.overlay.win.attributes("-alpha", self.s["overlay_alpha"])
            except tk.TclError:
                pass
        self.save_settings()

    def _start_tray(self):
        try:
            import pystray
        except Exception:
            log("tray unavailable\n" + traceback.format_exc())
            return
        post = self.ui.put
        menu = pystray.Menu(
            pystray.MenuItem("Show Audex", lambda i, it: post(("show", None)), default=True),
            pystray.MenuItem("Overlay", lambda i, it: post(("call", self.toggle_overlay))),
            pystray.MenuItem("Chill mode", lambda i, it: post(("call", self.toggle_chill))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Play / Pause", lambda i, it: post(("call", self.toggle))),
            pystray.MenuItem("Next", lambda i, it: post(("call", self.next))),
            pystray.MenuItem("Previous", lambda i, it: post(("call", self.prev))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda i, it: post(("call", self.quit))))
        if not IS_WIN:
            TrayIcon = pystray.Icon
        else:
            app = self

            class TrayIcon(pystray.Icon):
                """Right-click opens Audex's own menu (the plain Windows one is kept for anything else)."""

                def _on_notify(self, wparam, lparam):
                    if lparam == 0x0205:   # WM_RBUTTONUP
                        try:
                            import ctypes
                            from ctypes import wintypes
                            pt = wintypes.POINT()
                            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                            post(("call", lambda x=pt.x, y=pt.y: app.tray_menu(x, y)))
                            return
                        except Exception:
                            log("tray menu failed\n" + traceback.format_exc())
                    return super()._on_notify(wparam, lparam)
        try:
            self.tray = TrayIcon("audex", app_icon(64), APP, menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception:
            log("tray failed\n" + traceback.format_exc())
            self.tray = None

    def tray_menu(self, x, y):
        cur = self.current()
        entries = [("Show Audex", self.show_window), ("-", None)]
        if cur:
            entries += [(("Pause" if self.playing else "Play"), self.toggle), ("Next", self.next),
                        ("Previous", self.prev), ("-", None)]
        entries += [("Overlay", self.toggle_overlay), ("Taskbar player", self.toggle_taskbar),
                    ("Chill mode", self.toggle_chill), ("-", None),
                    ("Quit", self.quit)]
        PopMenu(self, entries, x, y - 4)
        m = PopMenu.current
        if m and IS_WIN:   # the taskbar has focus; give it to the menu so Esc and clicks work right away
            try:
                import ctypes
                u = ctypes.windll.user32
                u.SetForegroundWindow(u.GetParent(m.win.winfo_id()) or m.win.winfo_id())
                m.win.focus_force()
            except Exception:
                pass

    def reveal(self, first=False, delay=140):
        """Fade the window in once it has been drawn (no half-painted white boxes while pages render)."""
        r = self.root

        def step(k=0):
            try:
                r.attributes("-alpha", min(1.0, k / 6))
            except tk.TclError:
                return
            if k < 6:
                r.after(16, lambda: step(k + 1))
            elif first:
                try:   # the "Starting…" card Windows shows while the exe unpacks
                    import pyi_splash
                    pyi_splash.close()
                except Exception:
                    pass
        try:
            r.update_idletasks()
        except tk.TclError:
            return
        r.after(delay, step)

    def show_window(self):
        try:
            hidden = self.root.state() in ("withdrawn", "iconic")
            if hidden:
                self.root.attributes("-alpha", 0.0)
        except tk.TclError:
            hidden = False
        self.root.deiconify()
        self.root.state("zoomed" if getattr(self, "_was_zoomed", False) and sys.platform.startswith("win")
                        else "normal")
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(150, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()
        self._update_anim()
        self._update_lyr()
        if hidden:
            self.reveal()

    def on_close(self):
        if self.tray and self.s["close_to_tray"]:
            self.save_settings(True)
            try:
                self._was_zoomed = self.root.state() == "zoomed"
            except tk.TclError:
                self._was_zoomed = False
            self.root.withdraw()
            if not self.s.get("tray_notified"):
                self.s["tray_notified"] = True
                self.save_settings()
                try:
                    self.tray.notify("Still playing here. Click the icon to open it, right-click to quit. "
                                     "Ctrl+Shift+O shows the overlay.", APP)
                except Exception:
                    pass
        else:
            self.quit()

    # ------------------------------------------------ auto-update
    def _update_loop(self):
        if FROZEN and self.s.get("auto_update", True):
            self.check_update()
        self.root.after(6 * 3600 * 1000, self._update_loop)

    def _update_text(self):
        self.update_ready = getattr(self, "update_ready", None)
        self.latest_build = getattr(self, "latest_build", None)
        if self.update_ready:
            return f"Audex {VERSION}  ·  {version_name(self.latest_build)} is ready: restart to use it"
        if self.latest_build and self.latest_build > BUILD and FROZEN:
            return f"Audex {VERSION}  ·  {version_name(self.latest_build)} is out"
        if not FROZEN:
            return "Running from source"
        return f"Audex {VERSION}" + ("  ·  up to date" if self.latest_build else "")

    def _refresh_update_ui(self):
        try:
            self.upd_lbl.configure(text=self._update_text())
            self.upd_btn.configure(text="Restart to update" if self.update_ready else "Check for updates")
        except (AttributeError, tk.TclError):
            pass

    def check_update(self, manual=False):
        if self.update_ready:
            if manual:
                self.apply_update(restart=True)
            return

        def work():
            r = requests.get(f"{GITHUB_URL}/releases/download/latest/version.txt", timeout=15,
                             headers={"User-Agent": f"{APP}/{BUILD}"})
            r.raise_for_status()
            return int(r.text.strip())

        def done(n):
            self.latest_build = n
            self._refresh_update_ui()
            log(f"update check: this is build {BUILD}, latest is {n}")
            if n <= BUILD:
                if manual:
                    self.toast(f"You have the latest version: Audex {VERSION}")
                return
            if not FROZEN:
                if manual:
                    self.toast("A newer version is on GitHub (you're running from source: git pull)", 6000,
                               action=lambda: webbrowser.open(GITHUB_URL))
                return
            self.download_update(n, manual)

        def fail(m):
            log(f"update check failed: {m}")
            if manual:
                self.toast(f"Couldn't check for updates: {m}", 6000)
        self.task(work, done, fail)

    def download_update(self, n, manual=False):
        if getattr(self, "_upd_busy", False):
            return
        self._upd_busy = True
        if manual:
            self.toast(f"Downloading Audex {version_name(n)}…", 5000)
        new = sys.executable + ".new"

        def work():
            r = requests.get(f"{GITHUB_URL}/releases/download/latest/Audex.exe", timeout=30, stream=True,
                             headers={"User-Agent": f"{APP}/{BUILD}"})
            r.raise_for_status()
            with open(new, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            with open(new, "rb") as f:
                ok = f.read(2) == b"MZ"
            if not ok or os.path.getsize(new) < 10 * 1024 * 1024:
                os.remove(new)
                raise RuntimeError("the download was incomplete")
            return new

        def done(path):
            self._upd_busy = False
            self.update_ready = path
            self._refresh_update_ui()
            log(f"update {n} downloaded")
            self.toast(f"Audex {version_name(n)} is ready  ·  click to restart now, or it installs when you quit",
                       15000, action=lambda: self.apply_update(restart=True))

        def fail(m):
            self._upd_busy = False
            log(f"update download failed: {m}")
            if manual or "denied" in m.lower() or "permission" in m.lower():
                self.toast(f"Couldn't download the update ({m}). Click to get it from GitHub", 8000,
                           action=lambda: webbrowser.open(f"{GITHUB_URL}/releases/latest"))
        self.task(work, done, fail)

    def apply_update(self, restart=False):
        """Swap in the downloaded exe. A running exe can't be overwritten on Windows, but it can be renamed."""
        new, self.update_ready = self.update_ready, None
        if not new or not os.path.isfile(new):
            return False
        cur, old = sys.executable, sys.executable + ".old"
        try:
            if os.path.exists(old):
                os.remove(old)
            os.replace(cur, old)
            try:
                os.replace(new, cur)
            except OSError:
                os.replace(old, cur)
                raise
        except OSError as e:
            log(f"update install failed: {e!r}")
            self.toast(f"Couldn't install the update: {e}", 7000)
            return False
        log("update installed")
        if restart:
            env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
            env.pop("_MEIPASS2", None)
            try:
                subprocess.Popen([cur, "--after-update"], env=env, close_fds=True,
                                 creationflags=(0x00000008 | 0x00000200) if IS_WIN else 0)   # detached
            except OSError as e:
                log(f"restart after update failed: {e!r}")
            self.quit()
        return True

    def quit(self):
        try:
            self._flush_play()
        except Exception:
            pass
        if getattr(self, "lt", None):
            try:
                self.lt.send(t="end" if self.lt_host else "bye")
                time.sleep(0.6)
            except Exception:
                pass
        if getattr(self, "update_ready", None):
            self.apply_update(restart=False)   # a downloaded update installs on the way out
        self.save_settings(True)
        keep_awake(False)
        if self.rpc:
            self.rpc.close()   # clears "Listening to" right away instead of when Discord notices we're gone
        if self.chill:
            self.chill.destroy()
        if self.overlay:
            self.overlay.destroy()
        if self.taskbar:
            self.taskbar.destroy()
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
        viz = None
        try:
            for _ in range(300):
                kind, data = self.ui.get_nowait()
                if kind == "viz":
                    viz = data
                elif kind == "status":
                    self._status(data)
                elif kind == "call":
                    data()
                elif kind == "ended" and data == "failed-direct":
                    t = self.current()
                    if t:
                        log(f"prefetched stream failed for {t['id']}, falling back")
                        self.resolver.drop(t["id"])
                        self.engine.send("load", f"https://music.youtube.com/watch?v={t['id']}", None, False)
                elif kind == "ended":
                    if data == "failed":
                        t = self.current()
                        why = explain_play_error(self.resolver.errors.get(t["id"]) if t else None) or \
                            explain_play_error(mpv_log_tail())
                        self._fails = getattr(self, "_fails", 0) + 1
                        log(f"playback failed ({self._fails} in a row): {why or 'unknown'}")
                        if self._fails >= 3:
                            self._fails = 0
                            self.toast("Playback keeps failing. " + (why or "Details are in audex.log and "
                                       "mpv.log in the data folder (Settings → App)."), 12000)
                            continue
                        self.toast((why + "  Skipping…") if why else "Couldn't play that one, skipping", 6000)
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
        if viz:
            self._on_viz(viz)
        try:
            self.root.after(40, self._pump)
        except tk.TclError:
            pass

    # ------------------------------------------------ crossfade
    def _cf_next_index(self):
        """Which song plays after this one, or None if that isn't known yet / shouldn't crossfade."""
        if not self.queue or self.s["repeat"] == "one" or self.sleep_eos or self._lt_follower():
            return None
        if self.s["shuffle"] and len(self.queue) > 1:
            return self._upcoming()[0]
        if self.index + 1 < len(self.queue):
            return self.index + 1
        if self.s["repeat"] == "all":
            return 0
        if self.s["autoplay"]:
            self._fetch_radio()   # the radio arrives before the fade starts, most of the time
        return None

    def _cf_tick(self, s):
        """Called with every status update: get the crossfade ready ~7 s before it starts, then start it."""
        cf = float(self.s.get("crossfade") or 0)
        g = getattr(self, "_ghost", None)
        if g and g.dead and not g.started.is_set():
            self._ghost = g = None
        if cf <= 0 or getattr(self, "_fading", False) or s["paused"] or s["idle"] or s.get("buffering") or s["pos"] is None or not self.dur:
            if g and not g.started.is_set():
                g.stop()
                self._ghost = None
            return
        cur = self.current()
        if not cur or self.dur < max(30, cf * 3):
            return
        pos = s["pos"]
        ends = self.__dict__.setdefault("_cf_ends", {})
        if cur["id"] not in ends and pos >= self.dur - 60:
            ends[cur["id"]] = None   # scanning
            res = self.resolver.get(cur["id"])
            if res:
                vid, dur = cur["id"], self.dur

                def scan():
                    e = sound_end(res[0], res[1], dur)
                    ends[vid] = e
                    log(f"crossfade: {vid} sound ends at {e:.1f}s of {dur:.1f}s" if e else
                        f"crossfade: {vid} plays to the end ({dur:.1f}s)")
                threading.Thread(target=scan, daemon=True).start()
        end = ends.get(cur["id"]) or self.dur
        at = max(pos + 2.5, end - cf) if g is None and end < self.dur else end - cf
        if g and not g.started.is_set():
            if g.vid != cur["id"] or pos > g.at + 0.5 or pos < g.at - 12:   # skipped / seeked away
                g.stop()
                self._ghost = None
            return
        if g or not (at - 7 <= pos < at - 2) or getattr(self, "_cf_done", None) == (cur["id"], self.index):
            return
        nxt = self._cf_next_index()
        res = self.resolver.get(cur["id"])
        if nxt is None or not res:
            return
        if not self.resolver.get(self.queue[nxt]["id"]):
            self.resolver.resolve(self.queue[nxt]["id"], prio=1)
            return
        self._cf_done = (cur["id"], self.index)
        vol = 0 if self.muted else self.s["volume"]
        g = self._ghost = Ghost(res[0], res[1], at, vol, cf, af_chain(self.s, viz=False))
        g.vid = cur["id"]
        g.start()
        log(f"crossfade: ready for {cur['id']} at {at:.1f}s ({cf:.0f}s fade)")
        self._cf_wait(g, cur["id"], at)

    def _cf_wait(self, g, vid, at):
        """Hand over at the exact moment the main player reaches `at` (its position is extrapolated between
        status updates)."""
        if g is not getattr(self, "_ghost", None) or g.dead:
            return
        cur = self.current()
        if not cur or cur["id"] != vid:
            g.stop()
            return
        p0, t0 = self._pos_at
        pos = p0 + (time.time() - t0) if self._clock_runs else p0
        left = at - pos
        if left > 0.06:
            self.root.after(max(10, min(250, int((left - 0.03) * 1000))), lambda: self._cf_wait(g, vid, at))
            return
        if not g.ready.is_set() or not self._clock_runs:
            log("crossfade: helper not ready in time, the song ends normally")
            g.stop()
            self._ghost = None
            return
        g.go()
        self._ghost = None
        self._cf_in = time.time()
        self._cf_t0 = None
        self.engine.send("volume", 0)
        self.next(auto=True)
        self._cf_ramp()

    def _cf_ramp(self):
        """Fade the next song in on the main player, timed by its own position (so a slow start is fine)."""
        if not getattr(self, "_cf_in", None):
            return
        cf = (float(self.s.get("crossfade") or 0) or 1) * 0.6   # the next song comes up quicker than the old one goes
        target = self.s["volume"]
        if getattr(self, "_fading", False):   # the sleep timer owns the volume now
            self._cf_in = None
            return
        # timed from when the next song really started (set in _status), not from stale updates of the old one
        pos = (time.time() - self._cf_t0) if getattr(self, "_cf_t0", None) else 0
        if time.time() - self._cf_in > cf + 20 or pos >= cf:
            self._cf_in = None
            self.engine.send("volume", target)
            return
        self.engine.send("volume", round(target * math.sin(min(1.0, max(0.0, pos / cf)) * math.pi / 2), 1))
        self.root.after(60, self._cf_ramp)

    def _status(self, s):
        now = time.time()
        last, self._lst_t = getattr(self, "_lst_t", None), now
        if last and s["pos"] is not None and not (s["paused"] or s["idle"] or s.get("buffering")):
            self._listen_acc = getattr(self, "_listen_acc", 0.0) + min(2.0, now - last)
        if getattr(self, "_cf_in", None) and not getattr(self, "_cf_t0", None) and s["pos"] is not None \
                and s["pos"] < 3 and not s["idle"] and not s.get("loading") and time.time() - self._cf_in > 0.15:
            self._cf_t0 = time.time() - s["pos"]
        try:
            self._cf_tick(s)
        except Exception:
            log("crossfade error\n" + traceback.format_exc())
        self._karaoke_check(s)
        if getattr(self, "lt", None):
            try:
                if self._lt_follower():
                    self._lt_follow(s)
                else:
                    self.root.after(50, self._lt_broadcast)
            except Exception:
                log("together error\n" + traceback.format_exc())
        self.pos = s["pos"] or 0
        if s["pos"] is not None and not s["idle"]:
            self._fails = 0
        if s["pos"] is not None and time.time() > self.seek_hold:
            self._pos_at = (self.pos, time.time())
        self._clock_runs = s["pos"] is not None and not (s["paused"] or s["idle"] or s.get("buffering"))
        dur = s["dur"] or 0
        meta = _secs((self.current() or {}).get("dur"))
        if meta and (not dur or abs(dur - meta) > max(6.0, meta * 0.06)):
            dur = meta  # mpv can report a wrong length for a stream before it has read enough of it
        if dur and dur != self.dur:
            self.dur = dur
            self.t_dur.configure(text=fmt_time(dur))
        if time.time() > self.seek_hold:
            if self.dur:
                self.seek.configure(to=max(self.dur, 1))
                self.seek.set(min(self.pos, self.dur))
            else:
                self.seek.set(0)
            self.t_pos.configure(text=fmt_time(self.pos))
        self.playing = not (s["paused"] or s["idle"])
        self.idle = s["idle"]
        self._update_awake()
        if self.sleep_at and time.time() >= self.sleep_at and not self._fading:
            self.sleep_at = None
            self._fading = True
            self._sync_sleep_btn()
            self._sleep_fade()
        self._set_play_icon("pause" if self.playing or s["loading"] else "play")
        if self.overlay:
            self.overlay.set_progress(self.pos, self.dur)
        if self.taskbar:
            self.taskbar.set_progress(self.pos, self.dur)


# ---------------------------------------------------------------- startup helpers
DEFAULTS = {"volume": 70, "eq_enabled": False, "eq_gains": [0.0] * 10, "eq_preset": "Flat", "saved": [],
            "eq_bass": 0.0, "eq_treble": 0.0, "eq_preamp": 0.0, "eq_width": 1.0, "eq_leveler": False,
            "eq_crossfeed": False, "eq_custom": {}, "theme": "Graphite", "visualizer": True,
            "overlay_on": False, "overlay_alpha": 0.94, "overlay_pos": None, "start_page": "home",
            "overlay_lyrics": True, "history": [], "chill_view": "cover", "chill_idle": 0,
            "awake_playing": False, "clock_24h": True, "notify_track": False, "sidebar_small": False, "layout": "Classic",
            "panel_on": False, "lyr_offsets": {}, "overlay_size": "Medium", "overlay_w": None,
            "overlay_h": None, "taskbar_on": False, "taskbar_side": "right",
            "discord_rpc": True, "discord_app_id": "", "download_dir": None, "crossfade": 6, "karaoke": False, "auto_update": True,
            "shuffle": False, "repeat": "off", "autoplay": True, "close_to_tray": True, "tray_notified": False,
            "geometry": None}


def apply_theme_globals(name):
    T.clear()
    T.update(THEMES.get(name, THEMES["Graphite"]))
    T["name"] = name if name in THEMES else "Graphite"
    if T.get("light"):
        T["shell"] = mix(T["bg"], "#c3c9d4", .45)
    else:
        T["shell"] = mix(T["bg"], "#000000", .55)
    T["line"] = mix(T["bg"], T["fg"], .09)
    ctk.set_appearance_mode("light" if T.get("light") else "dark")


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
    for key, lo, hi, dflt in (("eq_bass", 0, 15, 0.0), ("eq_treble", -12, 12, 0.0), ("eq_preamp", -12, 12, 0.0),
                              ("eq_width", 0, 2.5, 1.0), ("overlay_alpha", 0.4, 1.0, 0.94)):
        try:
            s[key] = max(lo, min(hi, float(s.get(key, dflt))))
        except (TypeError, ValueError):
            s[key] = dflt
    if not isinstance(s.get("eq_custom"), dict):
        s["eq_custom"] = {}
    if not isinstance(s.get("lyr_offsets"), dict):
        s["lyr_offsets"] = {}
    if s.get("overlay_size") not in OVERLAY_SIZES:
        s["overlay_size"] = "Medium"
    for k in ("overlay_w", "overlay_h"):
        if not isinstance(s.get(k), (int, float)) or isinstance(s.get(k), bool):
            s[k] = None
    s["saved"] = [x for x in s.get("saved") or [] if isinstance(x, dict) and x.get("kind") and x.get("id")]
    s["history"] = [x for x in s.get("history") or [] if isinstance(x, dict) and x.get("id")][:60]
    if s.get("chill_idle") not in (0, 2, 5, 10, 15, 30):
        s["chill_idle"] = 0
    if s.get("chill_view") not in ("cover", "lyrics"):
        s["chill_view"] = "cover"
    if s.get("start_page") not in ("home", "now"):
        s["start_page"] = "home"
    if s.get("repeat") not in ("off", "all", "one"):
        s["repeat"] = "off"
    if not s.get("design_v2"):   # the cleaner design: everyone starts on it once (the old themes stay)
        s["design_v2"] = True
        s["theme"] = "Graphite"
    if s.get("theme") not in THEMES:
        s["theme"] = "Graphite"
    if s.get("eq_preset") not in list(EQ_PRESETS) + list(s["eq_custom"]) + ["Custom"]:
        s["eq_preset"] = "Custom"
    try:
        s["volume"] = max(0, min(100, int(s.get("volume", 70))))
    except (TypeError, ValueError):
        s["volume"] = 70
    return s


def start_hotkeys(post, app):
    """System-wide hotkeys on Windows (work while gaming / in other apps)."""
    if not IS_WIN:
        return

    def run():
        try:
            import ctypes
            import ctypes.wintypes as wt
            user32 = ctypes.windll.user32
            CTRL, SHIFT, NOREP = 0x2, 0x4, 0x4000
            keys = {1: (CTRL | SHIFT | NOREP, 0x4F, app.toggle_overlay),  # Ctrl+Shift+O
                    2: (CTRL | SHIFT | NOREP, 0x20, app.toggle),          # Ctrl+Shift+Space
                    3: (CTRL | SHIFT | NOREP, 0x27, app.next),            # Ctrl+Shift+Right
                    4: (CTRL | SHIFT | NOREP, 0x25, app.prev),            # Ctrl+Shift+Left
                    5: (NOREP, 0xB3, app.toggle),                         # media Play/Pause
                    6: (NOREP, 0xB0, app.next),                           # media Next
                    7: (NOREP, 0xB1, app.prev)}                           # media Previous
            for hid, (mod, vk, _) in keys.items():
                if not user32.RegisterHotKey(None, hid, mod, vk):
                    log(f"hotkey {hid} is taken by another app")
            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam in keys:
                    post(("call", keys[msg.wParam][2]))
        except Exception:
            log("hotkeys failed\n" + traceback.format_exc())

    threading.Thread(target=run, daemon=True).start()


def keep_awake(on):
    """Stop Windows from turning the screen off / sleeping (main thread only)."""
    if not IS_WIN:
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM, ES_DISPLAY = 0x80000000, 0x1, 0x2
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ((ES_SYSTEM | ES_DISPLAY) if on else 0))
    except Exception:
        pass


def idle_seconds():
    """Seconds since the last keyboard/mouse input anywhere on the PC (Windows)."""
    if not IS_WIN:
        return 0.0
    try:
        import ctypes

        class LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        li = LII()
        li.cbSize = ctypes.sizeof(LII)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        pass
    return 0.0


def single_instance():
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


def unpack_tools():
    """Single-file build: copy the bundled mpv.exe / yt-dlp.exe out of the exe (only when they changed)."""
    src = os.path.join(getattr(sys, "_MEIPASS", ""), "tools.zip")
    if not (FROZEN and os.path.isfile(src)):
        return
    import zipfile
    try:
        with zipfile.ZipFile(src) as z:
            stamp = z.read("stamp.txt").decode()
            stamp_file = os.path.join(TOOLS_DIR, "stamp.txt")
            try:
                with open(stamp_file, encoding="utf-8") as f:
                    have = f.read()
            except OSError:
                have = ""
            names = [n for n in z.namelist() if n != "stamp.txt"]
            if have == stamp and all(os.path.isfile(os.path.join(TOOLS_DIR, n)) for n in names):
                return
            log(f"unpacking tools to {TOOLS_DIR}")
            os.makedirs(TOOLS_DIR, exist_ok=True)
            if IS_WIN:  # an old mpv may still be closing
                subprocess.run(["taskkill", "/f", "/im", "mpv.exe"], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            for n in names:
                tmp = os.path.join(TOOLS_DIR, n + ".new")
                with z.open(n) as fi, open(tmp, "wb") as fo:
                    shutil.copyfileobj(fi, fo, 1 << 20)
                for _ in range(20):
                    try:
                        os.replace(tmp, os.path.join(TOOLS_DIR, n))
                        break
                    except OSError:
                        time.sleep(0.25)
            with open(stamp_file, "w", encoding="utf-8") as f:
                f.write(stamp)
    except Exception:
        log("unpacking tools failed\n" + traceback.format_exc())


def gui_handles():
    if not IS_WIN:
        return "n/a"
    try:
        import ctypes
        k = ctypes.windll.kernel32.GetCurrentProcess()
        return f"gdi={ctypes.windll.user32.GetGuiResources(k, 0)} user={ctypes.windll.user32.GetGuiResources(k, 1)}"
    except Exception as e:
        return repr(e)


def update_bundled_ytdlp():
    exe = find_exe("yt-dlp")
    if exe and os.path.dirname(exe) not in (HERE, TOOLS_DIR):
        return
    if not (FROZEN and exe and os.path.isfile(exe)):
        return

    def run():
        try:
            subprocess.run([exe, "-U"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def make_root(theme, hidden=False):
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("audex.player")
        except Exception:
            pass
    apply_theme_globals(theme)
    root = ctk.CTk()
    if hidden:   # see-through until the first frame is drawn (App.reveal), so it never opens half-painted
        try:
            root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
    global HEAD
    try:
        import tkinter.font as tkfont
        fams = set(tkfont.families(root))
        for f in ("Segoe UI", "Inter", "SF Pro Display", "Helvetica Neue"):
            if f in fams:
                HEAD = f
                break
    except Exception:
        pass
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
        cfg = dict(DEFAULTS, eq_enabled=True, eq_gains=list(EQ_PRESETS["Bass Boost+"][0]), eq_bass=8,
                   eq_treble=1, eq_preamp=3, eq_width=1.6, eq_leveler=True, eq_crossfeed=True)
        chain = af_chain(cfg)
        mpv.request("set_property", "ao", "null")
        mpv.request("set_property", "af", chain)
        log(f"full sound chain set via IPC: {mpv.last_error}")
        ok = ok and mpv.last_error == "success"
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        mpv.request("loadfile", "av://lavfi:sine=frequency=1000:duration=6", "replace", -1,
                    f"ytdl=no,user-agent=%{len(ua)}%{ua}")
        accepted = mpv.last_error == "success"
        if not accepted:  # old mpv (< 0.38) has no index argument; still check the visualizer
            mpv.request("loadfile", "av://lavfi:sine=frequency=1000:duration=6", "replace")
        started, lv = False, None
        for _ in range(40):
            time.sleep(0.1)
            if not mpv.get("idle-active") and mpv.get("time-pos") is not None:
                started = True
            lv = parse_viz(mpv.get("af-metadata/viz"))
            if started and lv:
                break
        log(f"direct load with options: accepted={accepted} started={started}")
        log(f"spectrum visualizer: {'OK' if lv else 'FAIL'} levels={[round(x) for x in lv] if lv else None}")
        ok = ok and accepted and started and bool(lv) and max(range(10), key=lambda i: lv[i]) == 5
        log(f"filter chain after playback: {'OK' if mpv.get('af') else 'FAIL (disabled by mpv)'}")
        mpv.request("stop")
        r = subprocess.run([find_exe("mpv"), "--no-config", "--ao=null", "--no-video", "--msg-level=all=warn",
                            f"--af={chain}", "av://lavfi:sine=frequency=60:duration=1"],
                           capture_output=True, text=True, timeout=60,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        out = (r.stdout + r.stderr)
        bad = r.returncode != 0 or "rror" in out or "Disabling filter" in out
        log(f"sound chain render: {'FAIL' if bad else 'OK'} rc={r.returncode} {out.strip()[:400]}")
        ok = ok and not bad
        r = subprocess.run([find_exe("mpv"), "--no-config", "--ao=null", "--no-video", "--msg-level=all=warn",
                            f"--af={af_chain(dict(cfg, karaoke=True))}", "av://lavfi:sine=frequency=440:duration=1"],
                           capture_output=True, text=True, timeout=60,
                           creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
        out = (r.stdout + r.stderr)
        bad = r.returncode != 0 or "Disabling filter" in out or "rror" in out
        log(f"karaoke chain render: {'FAIL' if bad else 'OK'} {out.strip()[:300]}")
        ok = ok and not bad
        tmpd = tempfile.mkdtemp()
        out = os.path.join(tmpd, "t.mp3")
        err = encode_mp3("av://lavfi:sine=frequency=440:duration=3", out)
        log(f"mp3 encoder: {'OK ' + str(os.path.getsize(out)) + ' bytes' if not err else 'FAIL ' + err}")
        ok = ok and not err
        shutil.rmtree(tmpd, ignore_errors=True)
    except Exception:
        ok = False
        log("mpv: FAIL\n" + traceback.format_exc())
    try:
        res = [x for x in (item_from_search(r, "community_playlists")
                           for r in YTMusic().search("lofi beats", filter="community_playlists", limit=5)) if x]
        log(f"playlist search: OK, {len(res)} results")
    except Exception:
        log("playlist search: FAIL\n" + traceback.format_exc())
    if mpv:
        mpv.quit()
    try:
        yt = YTMusic()
        home = yt.get_home(limit=6)
        log(f"home: {len(home)} shelves, {sum(len([x for x in (item_from_home(r) for r in sh.get('contents') or []) if x]) for sh in home)} items")
        moods = yt.get_mood_categories()
        log(f"moods: {sum(len(v) for v in moods.values())}")
        t = track_from(yt.search("daft punk instant crush", filter="songs", limit=3)[0])
        ly = fetch_lyrics(yt, t)
        log(f"lyrics for {t['title']} / {t['artist']} / {t['dur']}: "
            f"{('synced' if ly['synced'] else 'plain') if ly else 'NONE'}, {len(ly['lines']) if ly else 0} lines, "
            f"{ly['source'] if ly else ''}; first: {ly['lines'][:3] if ly else None}")
        lr = lrclib_lyrics({"title": "Get Lucky (feat. Pharrell Williams)", "artist": "Daft Punk", "dur": "6:10"})
        log(f"lrclib: {('synced' if lr['synced'] else 'plain') if lr else 'NONE'}, {len(lr['lines']) if lr else 0} lines")
        rs = Resolver()
        for k in range(2):
            ev = threading.Event()
            t0 = time.time()
            rs.resolve(t["id"] if k == 0 else "dQw4w9WgXcQ", lambda r_: ev.set(), prio=0)
            ev.wait(60)
            log(f"stream lookup {k + 1}: {time.time() - t0:.2f}s (built-in={'yes' if rs.lib else 'no'})")
    except Exception:
        log("home/lyrics: FAIL\n" + traceback.format_exc())
    try:
        name, songs = spotify_tracks("album", "4m2880jivSbbyEGAKfITCa")
        log(f"spotify: OK {name!r}, {len(songs)} songs, first {songs[0]}")
        found = [match_on_youtube(YTMusic(), x) for x in songs[:4]]
        log("spotify -> youtube: " + "; ".join(f"{a['title']} => {b['title'] + ' / ' + b['artist'] if b else 'NONE'}"
                                               for a, b in zip(songs, found)))
        name, songs = spotify_tracks("playlist", "37i9dQZF1DXcBWIGoYBM5M")
        log(f"spotify playlist: OK {name!r}, {len(songs)} songs")
    except Exception:
        log("spotify: FAIL\n" + traceback.format_exc())
    try:
        got = threading.Event()
        code = new_room_code()
        a = Room(code, lambda m: None)
        b = Room(code, lambda m: m.get("t") == "ping" and got.set())
        a.connected.wait(15)
        b.connected.wait(15)
        t0 = time.time()
        a.send(t="ping")
        got.wait(15)
        log(f"listen together relay: {'OK %.2fs' % (time.time() - t0) if got.is_set() else 'FAIL (no message)'}")
        a.close()
        b.close()
    except Exception:
        log("listen together relay: FAIL\n" + traceback.format_exc())
    try:
        r = requests.get(f"{GITHUB_URL}/releases/download/latest/version.txt", timeout=15)
        log(f"update check: HTTP {r.status_code} {r.text.strip()[:20]!r} (this build {BUILD})")
    except Exception as e:
        log(f"update check: FAIL {e!r}")
    if IS_WIN:
        try:   # the Google / Spotify sign-in windows need the bundled browser component
            import importlib
            import webview
            importlib.import_module("clr")
            importlib.import_module("webview.platforms.edgechromium")
            log(f"sign-in windows: OK (pywebview {getattr(webview, '__version__', '?')})")
        except Exception:
            ok = False
            log("sign-in windows: FAIL\n" + traceback.format_exc())
    log(f"selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def screenshot_tour(outdir):
    """Drives the real UI and saves screenshots so the build can be checked visually.
    (GitHub's machines can't play YouTube, so the visualizer is fed demo levels here.)"""
    from PIL import ImageGrab
    os.makedirs(outdir, exist_ok=True)
    s = load_settings()
    s["geometry"] = "1012x704+4+4"   # the build machine's screen is 1024x768 with a taskbar at the bottom
    s["theme"] = "Graphite"
    root = make_root(s["theme"])
    app = App(root, s)
    app.demo_viz = True
    n = [0]

    def shot(name, win=None):
        root.update_idletasks()
        root.update()
        w = win or root
        x, y = w.winfo_rootx(), w.winfo_rooty()
        ww, hh = w.winfo_width(), w.winfo_height()
        n[0] += 1
        ImageGrab.grab(bbox=(x, y, x + ww, y + hh), all_screens=True).save(
            os.path.join(outdir, f"{n[0]:02d}-{name}.png"))
        log(f"screenshot {name}")

    def first_playlist():
        items = app.search_list.items
        if items:
            app.save_item(items[0])
            app.open_collection(items[0])

    def fake_playing():
        if app.coll and app.coll["tracks"]:
            app.queue = [dict(t) for t in app.coll["tracks"]]
            app.index = 0
            app.s["history"] = [dict(t, kind="song") for t in app.queue[:12]]
            app._refresh_now()
            app.playing = True
            app._set_play_icon("pause")
            app.demo_pos = (62.0, time.time())

    def ov_shot(name):
        if app.overlay:
            shot(name, app.overlay.win)

    def demo_plays():
        """A month of made-up listening to the songs in the queue, so the Wrapped page has something to show."""
        rnd = random.Random(7)
        songs = [t for t in app.queue if t.get("id")][:12]
        if not songs:
            return
        weights = [12, 9, 8, 6, 5, 4, 3, 3, 2, 2, 1, 1][:len(songs)]
        now = time.time()
        with open(PLAYS_FILE, "w", encoding="utf-8") as f:
            for _ in range(260):
                t = rnd.choices(songs, weights)[0]
                f.write(json.dumps({"t": int(now - rnd.random() * 86400 * min(25, time.localtime().tm_mday - 1 or 1)),
                                    "s": rnd.randint(120, 260), "id": t["id"], "title": t.get("title"),
                                    "artist": t.get("artist"), "thumb": t.get("thumb")}) + "\n")

    steps = [
        (9000, lambda: shot("home")),
        (100, lambda: (app.show("search"), app.search_entry.insert(0, "daft punk"), app.do_search())),
        (8000, lambda: shot("search")),
        (100, lambda: app.go_to_artist({"artist": "Daft Punk"})),
        (10000, lambda: shot("artist")),
        (100, lambda: app.hc.yview_moveto(0.45)),
        (2500, lambda: shot("artist-albums")),
        (100, lambda: (log(f"artist page: {len((app.home_artist or {}).get('data') or {})} sections, songs="
                           f"{len(((app.home_artist or {}).get('data') or {}).get('songs') or [])}, albums="
                           f"{len(((app.home_artist or {}).get('data') or {}).get('albums') or [])}"),
                       app.artist_back())),
        (100, lambda: (app.search_kind.set("Playlists"), app.do_search())),
        (6000, first_playlist),
        (7000, lambda: shot("playlist")),
        (100, fake_playing),
        (100, lambda: app._update_anim()),
        (100, lambda: app.show("now")),
        (6000, lambda: shot("now-playing")),
        (100, lambda: app.show("lyrics")),
        (2500, lambda: shot("lyrics")),
        (3000, lambda: shot("lyrics-later")),
        (100, app.toggle_chill),
        (3500, lambda: app.chill and (app.chill._wake(), shot("chill", app.chill.win))),
        (3500, lambda: app.chill and shot("chill-idle", app.chill.win)),
        (100, lambda: app.chill and app.chill.toggle_view()),
        (2500, lambda: app.chill and shot("chill-lyrics", app.chill.win)),
        (100, lambda: app.chill and app.chill.toggle_view()),
        (100, app.toggle_chill),
        (100, lambda: (app.show("eq"), app.apply_preset("Bass Boost+"))),
        (2000, lambda: shot("equalizer")),
        (100, demo_plays),
        (100, lambda: app.show("wrapped")),
        (7000, lambda: (shot("wrapped"), app._wr_card and app._wr_card.save(os.path.join(outdir, "wrapped-card.png")))),
        (100, lambda: (app.set_karaoke(True), app.show("lyrics"))),
        (2500, lambda: shot("karaoke")),
        (100, lambda: app.set_karaoke(False)),
        (100, lambda: app.show("settings")),
        (1500, lambda: shot("settings")),
        (100, app.toggle_overlay),
        (2500, lambda: ov_shot("overlay")),
        (100, lambda: app.set_overlay_size("Large")),
        (2500, lambda: ov_shot("overlay-large")),
        (100, lambda: app.set_overlay_size("Medium")),
        (100, lambda: app.apply_theme("Synthwave")),
        (100, lambda: app.show("now")),
        (4000, lambda: shot("theme-synthwave")),
        (100, lambda: ov_shot("overlay-synthwave")),
        (100, lambda: (app.apply_theme("Cyberpunk"), app.load_home(force=True))),
        (100, lambda: app.show("home")),
        (12000, lambda: shot("theme-cyberpunk-home")),
        (100, lambda: app.apply_theme("Sakura")),
        (100, lambda: app.show("lyrics")),
        (3000, lambda: shot("theme-sakura-lyrics")),
        (100, lambda: app.apply_theme("Frost")),
        (100, lambda: app.show("eq")),
        (2500, lambda: shot("theme-frost")),
        (100, lambda: app.apply_theme("Matrix")),
        (100, lambda: app.show("search")),
        (2000, lambda: shot("theme-matrix")),
        (100, lambda: app.apply_theme("Aurora")),
        (100, lambda: app.show("library")),
        (2000, lambda: shot("theme-aurora")),
        (100, lambda: app.set_layout("Flow")),
        (100, lambda: app.load_home(force=True)),
        (100, lambda: app.show("home")),
        (10000, lambda: shot("flow-home")),
        (100, lambda: app.show("now")),
        (4000, lambda: shot("flow-now")),
        (100, lambda: app.apply_theme("Synthwave")),
        (100, lambda: app.show("library")),
        (2500, lambda: shot("flow-synthwave")),
        (100, lambda: app.set_layout("Classic")),
        (100, lambda: (app.apply_preset("Flat"), app.apply_theme("Graphite"))),
        (100, app.toggle_overlay),
        (100, lambda: log("handles after tour: " + gui_handles())),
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
    if "--signin" in sys.argv:   # a sign-in window, started by the running Audex
        i = sys.argv.index("--signin")
        sys.exit(signin_main(sys.argv[i + 1:]))
    try:
        open(LOG_FILE, "w").close()
    except OSError:
        pass
    log(f"{APP} starting. python={sys.version.split()[0]} frozen={FROZEN} dir={HERE} data={DATA_DIR}")
    if "--selftest" in sys.argv:
        unpack_tools()
        sys.exit(selftest())
    if "--screenshots" in sys.argv:
        unpack_tools()
        sys.exit(screenshot_tour(sys.argv[sys.argv.index("--screenshots") + 1]))
    lock = single_instance()
    if "--after-update" in sys.argv:
        # the old copy is still closing: wait for it to let go of the single-instance port
        for _ in range(50):
            if hasattr(lock, "accept"):
                break
            time.sleep(0.2)
            lock = single_instance()
        log(f"started after an update (build {BUILD})")
    if FROZEN:
        try:
            os.remove(sys.executable + ".old")
        except OSError:
            pass
    if lock is None:
        log("already running; asked the other window to show itself")
        return
    try:
        unpack_tools()
        update_bundled_ytdlp()
        settings = load_settings()
        root = make_root(settings["theme"], hidden=True)
        app = App(root, settings)
        root.after(200, lambda: app.reveal(first=True))
        root.after(4000, lambda: root.attributes("-alpha", 1.0))   # never stay invisible, whatever happens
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
            import pyi_splash   # don't leave the "Starting…" card up behind the error
            pyi_splash.close()
        except Exception:
            pass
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
