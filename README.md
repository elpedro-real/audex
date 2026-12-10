<div align="center">

<img src="docs/logo.png" width="96" alt="Audex logo">

# Audex

**A fast, good-looking desktop music player, powered by YouTube Music.**<br>
Native app, not a browser tab: lyrics with karaoke, crossfade, listen together with friends, your own Wrapped, and more.

<br>

<a href="https://github.com/elpedro-real/audex/releases/download/latest/Audex.exe"><img src="docs/download.png" width="380" alt="Download Audex for Windows"></a>

<sub>Windows 10 / 11 &nbsp;·&nbsp; free &nbsp;·&nbsp; <a href="../../releases/tag/latest">release page</a></sub>

<br><br>

<img src="docs/now-playing.png" width="860" alt="Now Playing">

</div>

## Features

- 🎵 **All of YouTube Music**: search songs, albums, artists and playlists, or paste any YouTube / YouTube Music link.
- 👤 **Artist pages**: top songs, albums, singles and similar artists.
- 🎤 **Synced lyrics** with word-by-word karaoke highlighting, and a per-song sync nudge if they're early or late.
- 🌙 **Chill mode**: a full-screen view with a clock, big cover art or sliding lyrics (F11).
- 🪟 **Overlay**: an always-on-top mini player for games and work. Four sizes, and you can drag it to any width or thinness.
- 🎛️ **Studio EQ**: 10 bands, bass and treble, presets and your own saved curves.
- 🎨 **28 themes**: the calm Graphite default, Slate, Charcoal and Daylight, plus Neon, OLED, Sakura, Paper and more.
- ❤️ **Your account** (optional): your playlists and Liked songs; **make playlists, add or remove songs** and save your queue as a playlist, and it all shows up on YouTube Music. The ♥ button syncs too.
- ⬇️ **Download as MP3**: one click saves a song (or a whole playlist / album) to your PC as an MP3 with title, artist and cover art, straight into Downloads\Audex.
- 🎚️ **Crossfade**: songs blend into each other like a DJ mix (3 to 15 seconds, or off).
- 🎤 **Karaoke mode**: takes the singer's voice out so you can sing along to the synced lyrics.
- 👥 **Listen together**: start a session, send friends the code, and everyone hears the same song at the same moment. Friends can play, skip and add songs too.
- ✨ **Wrapped**: your top songs, artists and minutes for the month, the year or all time, as a story-sized picture to share.
- 🟢 **Spotify sync**: paste a Spotify playlist link and it becomes a YouTube Music playlist; songs you add on Spotify later sync over automatically.
- 🔄 **Updates itself**: new versions download in the background and install when you restart.
- 🎧 **Discord status**: shows "Listening to Audex" on your profile with the album art, song, artist and a live progress bar, like Spotify (can be turned off in Settings).
- 🪶 **Light**: about 100 MB as one file, nothing to install, and it keeps playing in the tray when you close the window.

## Screenshots

<table>
  <tr>
    <td><img src="docs/home.png" alt="Home"><p align="center"><sub><b>Home</b>: your mixes and quick picks</sub></p></td>
    <td><img src="docs/artist.png" alt="Artist page"><p align="center"><sub><b>Artist pages</b></sub></p></td>
  </tr>
  <tr>
    <td><img src="docs/lyrics.png" alt="Lyrics"><p align="center"><sub><b>Synced lyrics</b> with karaoke highlight</sub></p></td>
    <td><img src="docs/chill.png" alt="Chill mode"><p align="center"><sub><b>Chill mode</b> (full screen)</sub></p></td>
  </tr>
  <tr>
    <td><img src="docs/equalizer.png" alt="Equalizer"><p align="center"><sub><b>Studio EQ</b></sub></p></td>
    <td><img src="docs/themes.png" alt="Themes"><p align="center"><sub><b>24 themes</b></sub></p></td>
  </tr>
  <tr>
    <td><img src="docs/wrapped.png" alt="Wrapped"><p align="center"><sub><b>Wrapped</b>: your listening, summed up</sub></p></td>
    <td><img src="docs/karaoke.png" alt="Karaoke mode"><p align="center"><sub><b>Karaoke mode</b> on the Lyrics page</sub></p></td>
  </tr>
  <tr>
    <td><img src="docs/flow.png" alt="Flow layout"><p align="center"><sub><b>Flow layout</b>: top navigation, floating player</sub></p></td>
    <td><img src="docs/flow-synthwave.png" alt="Flow layout in Synthwave"><p align="center"><sub><b>Flow</b> works with every theme</sub></p></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/sakura.png" alt="Sakura theme with the overlay"><p align="center"><sub><b>Sakura theme</b> with the overlay in the corner</sub></p></td>
  </tr>
</table>

## Getting started

1. **[Download Audex.exe](https://github.com/elpedro-real/audex/releases/download/latest/Audex.exe)** and run it. It's one file; keep it wherever you like.
2. If Windows says *"Windows protected your PC"*, click **More info → Run anyway**. This shows up because the app isn't code-signed (that costs money), not because something is wrong.
3. Search for anything, or connect your YouTube Music account in **Settings** to see your own playlists.

> If your antivirus blocks it, Audex tells you which folder to allow. Everything it stores lives in `%APPDATA%\Audex` and `%LOCALAPPDATA%\Audex`.

### Shortcuts

| Key | Action |
|---|---|
| Space | Play / pause |
| Ctrl + → / ← | Next / previous |
| Ctrl + ↑ / ↓ | Volume |
| Ctrl + K or Ctrl + F | Search |
| Ctrl + L | Paste a link into Library |
| Ctrl + M | Overlay on / off |
| Ctrl + D | Download the current song as MP3 |
| F11 | Chill mode |
| [ / ] | Lyrics earlier / later |
| Ctrl + Shift + O, Ctrl + Shift + Space | Overlay and play / pause from any app, even in games |

<details>
<summary><b>What's new</b> (newest first)</summary>

### 10 December 2026
- **Cleaner menus**: the tray menu and the taskbar player's right-click menu now follow Windows' dark or light mode, instead of always being light. The tray menu shows the song that's playing, ticks the overlay, taskbar player and Chill mode when they're on, and keeps *Open Audex* and *Quit Audex* together at the bottom. The taskbar player's menu opens upwards, clear of the player.
- **Update button**: when a new version has downloaded, a **Restart to update** button appears at the top of Audex. One click and Audex restarts into the new version. If you don't click it, the update still installs when you quit.
- **Clean taskbar player corners**: on Windows 11 the taskbar player and the overlay now get Windows' own smooth rounded corners with a thin matching border, so there's no black around them any more.
- **Fixed: overlay broke when resized small**: dragging the overlay's edge could make it smaller than its contents, which then overlapped and got cut off, with the app behind showing through. It now stops at its smallest size that fits everything, and while you resize it never shows what's behind it.
- **Uses less memory**: covers are kept at the size they're shown instead of full size, and only the ones you've seen recently stay in memory. While Audex sits in the tray or is minimized, it hands unused memory back to Windows, so it takes much less there.
- **Fixed: opening Audex from the tray froze it**: clicking the tray icon (or starting Audex again) while it was hidden could leave a blank white window. Quitting from the tray could hang the same way. Both open and close straight away now.
- **Fixed: Settings wouldn't scroll**: you can scroll all the way down Settings again.
- **Audex is now all Rust**: Audex.exe is now the Rust version, so it starts almost instantly, uses a fraction of the memory and never freezes while it loads. The old Python version is gone. Your copy updates to it by itself and keeps your settings, library, history and sign-in. The separate *Audex-Rust-preview.exe* download is gone too, since Audex.exe is the same thing now.
- **Smoother and snappier**: switching pages no longer leaves smeared bits of the last page behind. Closing Audex hides it at once and it's gone in a blink, and mpv now always closes with it instead of hanging around in the background.
- **Taskbar player fits properly**: it now finds where your taskbar icons and widgets are and sits in the free space beside them, so it no longer covers your apps on a centred Windows 11 taskbar. Its rounded corners no longer show black edges, and neither do the overlay's.
- **No more Audex.exe.old**: updating no longer leaves an *Audex.exe.old* file next to Audex. The old copy goes into Audex's own data folder and is deleted on the next start.
- **Audex in Rust has everything now**: the Rust preview can do everything Audex.exe does. That covers the tray icon and global hotkeys, the overlay and taskbar player, Chill mode, crossfade, MP3 downloads with cover art, the Google and Spotify sign-in windows, Spotify import and sync, Listen together, Discord's *Listening to* status and automatic updates. It also has the Flow layout, the new Home (mood chips, the Featured card, Quick picks, *Mixed for you* and *Discover*) and full artist pages with every album and single. The lyrics page highlights each word as it's sung, and you can nudge a song's lyrics earlier or later ( [ and ] ). Studio EQ has its live curve with draggable bands and saved presets, and Wrapped has its share card and *Save image*. Listen together works between the two versions, so friends on Audex.exe and on the Rust preview can share a session. It's still marked *preview* while people try it out, and Audex.exe stays the main download.
- **Audex in Rust (preview)**: a rewrite of Audex in Rust, as **Audex-Rust-preview.exe** on the release page next to Audex.exe. It starts almost instantly, uses a fraction of the memory and CPU, and never freezes while it loads. It shares your settings, library, history and YouTube Music sign-in with Audex.exe. So far it has Home, Search (and pasted links), albums, playlists, artists, Library, Queue with autoplay radio, Now Playing with a live visualiser, synced lyrics, Studio EQ with presets and karaoke, Wrapped, the sleep timer and all 28 themes.
- **Cleaner design**: a calmer, more professional look. The new default theme *Graphite* uses neutral greys and one accent colour, with no glows or gradients. *Slate*, *Charcoal* and *Daylight* are new too. Headings use the system font, and labels use normal capitalisation. Your old themes are still in Settings → Look.
- **Sign in with Google**: Google's own sign-in page opens in a window. Sign in as you would in a browser and Audex connects your YouTube Music account; you no longer need to copy anything from developer tools (the old way is still there as a fallback).
- **Sign in with Spotify**: the same for Spotify (Settings → Spotify sync). Pick any of your own playlists, private ones and *Liked Songs* included, and they come over as synced YouTube Music playlists.
- **Listen together, shared control**: everyone in a session can now pick songs, skip, pause, seek and change the queue. It happens on your own player straight away and everyone else follows within a moment; it no longer waits for the host. Syncing is tighter too (within about a second, and it allows for differences in your PCs' clocks).
- **Taskbar player**: a slim player on the Windows taskbar, next to the clock (Settings → Overlay & visuals, or the tray menu). It shows the cover and the song, with previous / play / next buttons. Click it to open Audex, scroll over it for volume, or right-click to move it to the left side. It hides itself while a game or video is fullscreen.
- **Resize the overlay from any side**: drag any edge or corner, not just the right and bottom.
- **Smoother**: looking up a song no longer freezes the window for up to a second (yt-dlp was testing every link against ~1,900 sites).
- **Fixes**: you can type in the *Together* name and code boxes straight away (before, the first box needed a click); Windows' volume mixer now shows *Audex* instead of a long internal name.

### 9 December 2026: Audex
- **YTM Lite is now Audex**, with a new logo. Your settings, sign-in, library and history move over by themselves the first time you start it.
- **Crossfade**: songs blend into each other like a DJ mix (Settings → Playback, 3 to 15 seconds). Audex finds where a song's sound really ends (skipping fade-outs and silence), so the next song comes in while the old one is still playing.
- **Karaoke mode**: lowers the lead vocal (and keeps the bass), from the Lyrics page or Settings → Playback.
- **Listen together**: the *Together* button in the top bar. Start a session and share the code; friends who join hear exactly what you play, in sync, and their play / pause / skip / add-to-queue buttons control the session.
- **Wrapped**: a new page with your top songs and artists, minutes listened, best streak and listening vibe for this month, this year or all time. *Save image* makes a story-sized picture to share.
- **Spotify sync**: *Import from Spotify* (Library, Settings, or just paste a Spotify link into search). Audex finds every song on YouTube Music; with your account connected it becomes a real YouTube Music playlist, and new songs on the Spotify playlist sync over each time Audex starts.
- **Automatic updates**: Audex checks for new versions, downloads them in the background and installs them when you restart (Settings → App).
- **New right-click menus**: rounded, themed menus with an icon on every item, a hover highlight, keyboard control (↑ ↓ Enter Esc) and red for things like *Delete*. They replace the plain Windows menus everywhere, and close on a click anywhere else, even outside Audex.
- **Cleaner pop-ups everywhere**: messages at the bottom are smooth rounded bubbles (no more dark corners), questions like *New playlist* or *Delete playlist?* open in Audex's own style instead of plain Windows boxes, and the dropdowns (EQ preset, chill-mode timer) open Audex menus with a ✓ on the current choice.
- **Tray menu in Audex style**: right-clicking the Audex icon in the Windows taskbar opens the same rounded, themed menu, with Play or Pause depending on what's playing.
- **Menus close properly**: a click anywhere else in Audex, scrolling, Esc or moving the window closes an open menu (they could get stuck open until you clicked another program).
- The top-bar buttons no longer cover the search box after you change the theme on a smaller window.
- **Smooth start**: a small Audex card shows while the app starts, and the window fades in once it's fully drawn (also when you reopen it from the tray) instead of popping up half-painted.
- **Version numbers**: Audex now shows versions like **v1.0** (Settings → App, update messages and GitHub releases) instead of build numbers. This release is v1.0.
- **New layout: Flow** (Settings → Look → Layout). Navigation moves into a glowing capsule in the top bar, where the open page shows its name and the others show their names when you point at them. Pages use the full width, and the player floats as a dock at the bottom. Every theme works with both Flow and Classic, and you can switch back any time.
- **Settings, reorganised**: every section is its own card with an icon, and every setting sits on its own line with a short explanation and its switch or button on the right. Settings stays a readable column in the middle on big or maximised windows. In order: YouTube Music account, Spotify sync, Playback, Downloads, Look (layout and theme), Overlay & visuals, Chill mode & sleep, App.
- **Fixes**: the selected option in switches like *Crossfade* is readable in every theme (it was invisible in light themes); the player bar no longer hides the repeat button on small windows; long messages wrap instead of running off the window; muting during a crossfade no longer leaves the next song silent after you unmute; crossfade stays out of the sleep timer's fade; karaoke turns itself off for mono songs (where it would remove nearly everything) and back on for the next one; Wrapped loads faster when you switch between periods.

### 8 December 2026
- **Download songs as MP3**: right-click any song → *Download MP3*, press the ⬇ button in the player bar or **Ctrl+D**. Playlists and albums have a *Download* button (or right-click → *Download all as MP3*). Files are 256 kbps MP3s with title, artist, album and cover art, saved to `Downloads\Audex` (change it in Settings → Downloads).
- **Expired sign-in is detected**: if YouTube stops accepting your account, Audex says so and asks you to connect again, instead of showing "HTTP 401".
- **Make YouTube Music playlists**: *Add to playlist* (song menu, player bar, queue), new playlists, save your queue as a playlist, remove songs, delete playlists. It all shows up on YouTube Music.
- **Discord status**: "Listening to Audex" on your profile with the album art, song, artist and a live progress bar, plus a *Listen on YouTube Music* button.
- **Artist pages**: top songs, albums, singles & EPs and similar artists, with Play / Shuffle / Radio. Open them from search, Home, a song's right-click menu ("Go to artist"), or by clicking the artist name in the player bar.
- **Overlay sizes**: Small, Medium, Large or Huge (right-click the overlay or Settings), and drag its edges to resize it, down to a slim bar with just the song, current lyric and controls.
- **Fixed**: the Now Playing visualizer could cover the upcoming lyric line in smaller windows.

### 7 December 2026
- **Fixed: songs not playing when signed in** (it kept switching to the next song). Songs are looked up without your account first; the account is only used when YouTube asks for it. A song that fails to start stops with a message after 3 tries instead of cycling through the queue.
- **Fewer antivirus false alarms**: the exe is built with its own compiled launcher and proper file details. If an antivirus still blocks the audio engine, the app says so and shows which folder to allow.
- **Playback that won't start explains itself**: clear messages for YouTube's bot check (VPNs / shared networks), region locks, unavailable songs and connection problems.
- **Chill mode lyrics slide** smoothly between lines, and **Settings no longer smears** while scrolling.
- **Liked songs** load again, and the ♥ button likes the song on your YouTube Music account too.
- **Karaoke lyrics**: the word being sung lights up as the line plays, and lines fade smoothly as they pass.
- **Lyrics timing**: no running ahead while loading, lyrics for a different version of a song aren't forced to follow along, and you can nudge the timing per song with **‹ Earlier / Later ›** or the **[** and **]** keys.
- **Songs start faster**: stream lookups run inside the app, the song you click jumps the queue, and songs are looked up as soon as you hover them.
- **New look**: rounded floating cards, a top bar with search everywhere (**Ctrl+K**), a sidebar you can shrink to icons, pinned playlists, and an optional right panel with what's up next.
- **New Home**: a *Featured for you* spotlight, a **Quick picks** grid, *Mixed for you* and *Discover* (built from what you play), *Jump back in*, and mood/genre chips.
- **Chill mode** (F11): a fullscreen screen with a big clock, the cover on a blurred backdrop, live lyrics and a soft visualizer. Keeps the screen on and can start by itself when you're away.
- **Sleep timer** (moon button), **Start radio** from any song, **keep the screen on while playing**, song-change notifications.
- **Synced lyrics like Spotify** that light up and scroll with the song (click a line to jump there), also on Now Playing and in the overlay.
- **24 themes**, cover art in every list, a ♥ button in the player bar, and a new round app logo.
- **Now Playing screen** with a big cover, blurred colour backdrop and a **real live spectrum visualizer**.
- **Pro equalizer**: drag the points on the curve, live spectrum behind it, bass/treble, preamp, stereo width, volume leveler, headphone crossfeed, your own presets.
- **Overlay**: a floating always-on-top mini player (Ctrl+M, or **Ctrl+Shift+O from anywhere**), and **global hotkeys** (Ctrl+Shift+Space play/pause, Ctrl+Shift+→/← next/previous, media keys).
- **One file**: the whole app is a single exe, nothing to install.
- **Fixed**: covers disappearing in long lists, a full or wrong-length song timeline, and smearing on Home while scrolling.

### 6 December 2026: first release
- Search songs, albums, artists and playlists, or paste any YouTube / YouTube Music link.
- Play playlists and albums, save them to your library, and connect your YouTube Music account to see your own playlists.
- Equalizer with presets, system tray, and keeps playing when the window is closed.

</details>

<details>
<summary><b>Run from source, build it yourself, troubleshooting</b></summary>

### Run from source (any OS)

You need Rust (https://rustup.rs), plus mpv and yt-dlp (`brew install mpv yt-dlp` / `sudo apt install mpv yt-dlp`). Then:

```
cd audex-rs
cargo run --release
```

### How the exe is built

Every push to `main` runs `.github/workflows/build.yml` on a Windows machine. It builds Audex (written in Rust) with mpv and yt-dlp packed into one `Audex.exe`, runs a self-test and publishes the exe as the `latest` release. To build it yourself on Windows, install Rust, then double-click `build_windows.bat`.

### Troubleshooting

- **Songs won't play:** Audex shows the reason (bot check, region lock, connection). The details are in `%APPDATA%\Audex\audex.log` and `mpv.log`.
- **Uninstall:** delete the exe and the two `Audex` folders mentioned above.

</details>

<br>

<p align="center"><sub>Made with ♥ by Pedro &nbsp;·&nbsp; Discord: <b>pedrosalt</b></sub></p>
