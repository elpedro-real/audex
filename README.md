# YTM Lite

A lightweight desktop player for **YouTube Music**. It's a native app, not a browser tab, so it uses a fraction of the RAM.


## What's new
- **Artist pages**: open any artist to see their top songs, albums, singles & EPs and similar artists, with Play / Shuffle / Radio. Get there from search, Home, a song's right-click menu ("Go to artist"), or by clicking the artist name in the player bar.
- **Overlay sizes**: Small, Medium, Large or Huge (right-click the overlay or Settings), and drag its edges to resize it: the right edge for width, the bottom edge for height (thin it down to a slim bar with just the song, current lyric and controls). Text now fits whatever the size.
- **Fixed: songs not playing when signed in** (it kept switching to the next song). Songs are now looked up without your account, which is what works; the account is only used when YouTube asks for it (age-restricted songs, bot checks). A song that fails to start is now counted as a failure, so it stops with a message after 3 instead of cycling through the queue. YouTube lyrics work again when signed in.
- **Fewer antivirus false alarms**: the exe is now built with its own freshly compiled launcher and proper file details (name, version, author). If an antivirus still blocks the audio engine, YTM Lite now says so and shows exactly which folder to allow, instead of silently not playing.
- **Playback that won't start now explains itself**: a clear message for YouTube's bot check (VPNs / shared networks), region locks, unavailable songs and connection problems, and it stops after 3 failures instead of skipping through the whole queue. When you're signed in, song lookups use your account, which gets past most bot checks.
- **Chill mode lyrics slide**: lines glide up smoothly and slowly with an eased start and stop (the next line starts moving just before it's sung, the old one fades away) instead of jumping.
- **Settings no longer smears while scrolling**: the theme grid is drawn as one surface instead of 24 separate tiles.
- **Liked songs** load again (with fallbacks if YouTube changes the page), and the ♥ button now likes the song on your YouTube Music account too when you're signed in.
- **Logo**: crisp round edges at every size (no dark rim), and the same colourful logo in the taskbar and tray whatever the theme.
- **Karaoke lyrics**: the word being sung lights up as the line plays, and lines fade smoothly as they pass (Lyrics page and Chill mode).
- **Fixed**: the song timeline could show as full (e.g. after switching themes) or use a wrong length reported early in a stream.
- **Fixed**: covers in long playlists (and on Home) could disappear after a while.
- **Lyrics timing**: lyrics no longer run ahead while a song is loading or buffering, lyrics timed for a different version of a song (remix, sped up, longer intro) are shown without following along, and you can nudge the timing per song with **‹ Earlier / Later ›** on the Lyrics page or the **[** and **]** keys.
- **No more smearing on Home**: the whole Home page is now drawn as one picture, so fast scrolling stays clean.
- **Songs start faster**: stream lookups run inside the app on warm workers (no yt-dlp start-up per song), the song you click jumps the queue, and songs are looked up in the background as soon as you hover them.
- **Cleaner visualizer everywhere**: smooth rounded bars mirrored from the centre, auto-gain so they use their full height, softer reflection; Chill mode's bars take their colour from the backdrop.
- **Smoother**: eased, merged scrolling (no more smearing on fast scrolls), lighter Home cards, and no heavy redraws when minimizing, restoring or reopening from the tray (a maximized window stays maximized).
- **New look**: rounded floating cards, a top bar with search everywhere (**Ctrl+K**), a sidebar you can shrink to icons, pinned playlists, and an optional right panel with the current song and what's up next.
- **New Home**: a big *Featured for you* spotlight (Play now / Start radio / Chill mode), a two-column **Quick picks** grid and an *All* chip next to the moods.
- **Lyrics show the next line** too: on Now Playing, in the overlay and in Chill mode.
- **Fixed**: the visualizer on Now Playing stayed frozen when the window was maximized or fullscreen.
- **Chill mode** (F11, the Chill mode button, or the tray menu): a clean fullscreen screen with a big clock, the cover on a blurred colour backdrop, live lyrics and a soft visualizer. Keeps the screen on, hides the mouse, drifts slowly so nothing burns into OLED screens. Press **L** for a big-lyrics view. It can also start by itself when you're away (Settings).
- **Sleep timer** (moon button): stop in 15–90 minutes with a gentle fade-out, or at the end of the song.
- **Start radio** from any song (right-click), **keep the screen on while playing**, optional song-change notifications.
- **Home** with recommendations: *Mixed for you* and *Discover* (built from what you play), *Jump back in*, YouTube Music's own home shelves, and mood/genre chips.
- **Lyrics like Spotify**: time-synced lyrics that light up and scroll with the song (click a line to jump there). The current line also shows on Now Playing and in the overlay. Lyrics come from YouTube Music, with LRCLIB as a backup.
- **Cover art in every list**, a like (♥) button in the player bar, a cleaner sidebar.
- **24 themes** (new: Cyberpunk, Vaporwave, Dracula, Nord, Rose Gold, Gold, Blood Moon, Ice, Midnight, Lime, Coral Reef, Sakura, Paper, Mint, Mono).
- **Now Playing screen** with a big cover, blurred colour backdrop and a **real live spectrum visualizer**.
- **Pro equalizer**: drag the points on the curve, live spectrum behind it, bass/treble shelves, preamp, stereo width, volume leveler, headphone crossfeed, save your own presets.
- **Overlay**: a floating always-on-top mini player (Overlay button, Ctrl+M, tray menu or **Ctrl+Shift+O from anywhere**). Drag it, scroll to change volume, right-click for opacity.
- **Global hotkeys**: Ctrl+Shift+Space play/pause, Ctrl+Shift+→/← next/previous, and keyboard media keys.

## Download (Windows)

Go to the **[latest release](../../releases/tag/latest)**, download **YTM-Lite.exe** and run it. It's a single file: mpv and yt-dlp are packed inside and unpacked once to `%LOCALAPPDATA%\YTM Lite\bin` on first start.
Nothing else needs installing. If Windows says "Windows protected your PC", click **More info → Run anyway**. This happens because the app isn't code-signed.

## Features

- **Search** songs, videos, **people's playlists** and **albums**, all from YouTube Music's own search.
- **Paste any YouTube or YouTube Music link** (song, playlist, album or mix) into the search box to open it, or on the Library page to save it.
- **Library**: save anything with right-click → *Save to library*, or the ♥ button on a playlist.
- **Your account**: connect it to see your own playlists and Liked songs. On music.youtube.com press F12 → Network, filter `prettyPrint`, play a song, right-click a `player?…` line → Copy → Copy as cURL, and paste it on the Account page.
- **10-band equalizer** with presets: Bass Boost, Rock, Pop, Vocal, Electronic, Hip-Hop, Jazz, Classical, Loudness, Late Night and more.
- **System tray**: closing the window keeps the music playing next to the clock. Click the tray icon to reopen; right-click it for Play/Pause, Next, Previous or Quit. You can turn this off on the Account page.
- **Mini player**: a small always-on-top bar (button at the bottom right, or Ctrl+M).
- **Autoplay** continues with similar songs when the queue runs out. Shuffle and repeat (all / one) are also available.
- Settings, saved items and the login are stored in `%APPDATA%\YTM Lite`.

### Shortcuts
| Key | Action |
|---|---|
| Space | Play / pause |
| Ctrl + → / ← | Next / previous |
| Ctrl + ↑ / ↓ | Volume |
| Ctrl + F | Search |
| Ctrl + L | Paste a link into Library |
| Ctrl + M | Mini player |

## Why it's light

- The UI is native (Tk); there's no web engine.
- Audio comes from **mpv** with video decoding turned off and a 6 MiB buffer instead of mpv's default 150 MiB.
- Only the audio stream is downloaded.

## How the exe is built

Every push to `main` runs `.github/workflows/build.yml` on a Windows machine. It:
1. downloads `mpv.exe` and `yt-dlp.exe` and packs them into a single `YTM Lite.exe` with PyInstaller,
2. (on first start the exe unpacks them once to `%LOCALAPPDATA%\YTM Lite\bin`),
3. runs a self-test and a screenshot tour of the real UI (the screenshots go to the `screenshots` branch),
4. publishes `YTM-Lite.exe` as the `latest` release.

You can also build it yourself on Windows: install Python, then double-click `build_windows.bat`.

## Run from source (any OS)

You need Python 3.9+ and mpv (`brew install mpv` / `sudo apt install mpv python3-tk`). Then:
```
pip install -r requirements.txt
python ytm_lite.py
```

## Troubleshooting

- **Songs won't play:** the exe updates yt-dlp automatically on start. If you run from source, use `pip install -U yt-dlp`.
- **Something broke:** check `%APPDATA%\YTM Lite\ytm_lite.log` and `mpv.log`.
