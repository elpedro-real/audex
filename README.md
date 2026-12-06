# YTM Lite

A small desktop player for YouTube Music. It uses YouTube Music's own search and plays audio through **mpv**, with no browser involved.

| | RAM (typical) |
|---|---|
| music.youtube.com in a Chrome/Edge tab | 400 – 900 MB |
| YTM Lite (Python UI + mpv, audio only) | ~60 – 100 MB |

It saves memory by:
- Using a plain Tkinter window: no web engine, no JavaScript, no video, no ads.
- Running mpv with `--no-video` and a small buffer (6 MiB instead of mpv's default 150 MiB).
- Streaming the best audio-only format.

## Easiest: build a ready-to-use .exe (Windows)

1. Install **Python** from https://www.python.org/downloads/ and tick **"Add Python to PATH"**. You only need it for the build.
2. Double-click **`build_windows.bat`** and wait about 2–3 minutes.
3. You get:
   - `dist\YTM Lite\YTM Lite.exe` (mpv and yt-dlp are already inside that folder)
   - a **"YTM Lite" shortcut on your Desktop**
   - `YTM-Lite-Windows.zip`, which you can copy to any Windows PC, unzip and run. That PC doesn't need Python.

The exe updates its bundled yt-dlp in the background each time it starts, so it keeps working when YouTube changes things.
If Windows SmartScreen warns about an unknown app, click **More info → Run anyway**. This happens because the exe isn't code-signed.
The Desktop shortcut points into this folder, so keep the folder (or move `dist\YTM Lite` somewhere permanent and make a new shortcut).

## Manual setup (run from source, any OS)

1. **Python 3.8+**: https://www.python.org/downloads/ (on Windows, tick "Add Python to PATH").
2. **mpv**:
   - Windows: download a build from https://mpv.io/installation/ and either add it to PATH or just **copy `mpv.exe` into this folder**. You can also use `winget install mpv` or `scoop install mpv`.
   - macOS: `brew install mpv python-tk`
   - Linux: `sudo apt install mpv python3-tk` (or your distro's equivalent)
3. **Python packages**:
   ```
   pip install -r requirements.txt
   ```

## Run

- Windows: double-click `run_windows.bat` (no console window)
- macOS / Linux: `./run.sh` or `python3 ytm_lite.py`

## Using it

- Type a search and press **Enter**. The dropdown switches between *Songs* and *Videos*.
- **Double-click** a result to play it. With *Autoplay* on, the YouTube Music "radio" for that song fills the queue, so music keeps going.
- **Right-click** a result for *Play next* and *Add to queue*.
- The **Queue** tab: double-click to jump to a song, press **Delete** to remove one.
- **Mini**: shrinks to a small always-on-top player bar (the overlay).

### Shortcuts
| Key | Action |
|---|---|
| Space | Play / pause |
| Ctrl + → / ← | Next / previous |
| Ctrl + ↑ / ↓ | Volume |
| Ctrl + F | Jump to search |
| Ctrl + M | Toggle mini mode |

## Troubleshooting

- **"mpv was not found"**: put `mpv.exe` next to `ytm_lite.py`, or add mpv to PATH.
- **Songs never start or are skipped right away**: YouTube changes things often, so update yt-dlp with `pip install -U yt-dlp`.
- **Search stops working**: update the search library with `pip install -U ytmusicapi`.
