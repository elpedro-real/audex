"""Records raw YouTube Music (InnerTube) responses next to what ytmusicapi makes of them, as test data for
the Rust port of Audex."""
import json, os, traceback
from ytmusicapi import YTMusic

out = "fixtures"
os.makedirs(out, exist_ok=True)
yt = YTMusic()
raw = []
orig = yt._send_request


def spy(endpoint, body, *a, **k):
    r = orig(endpoint, body, *a, **k)
    raw.append({"endpoint": endpoint, "body": body, "resp": r})
    return r


yt._send_request = spy
orig_get = yt._send_get_request


def spy_get(url, params=None, *a, **k):
    r = orig_get(url, params, *a, **k)
    raw.append({"get": url, "params": params, "text": r.text[:3_000_000]})
    return r


yt._send_get_request = spy_get


def rec(name, fn):
    del raw[:]
    try:
        parsed = fn()
        err = None
    except Exception:
        parsed, err = None, traceback.format_exc()
    with open(f"{out}/{name}.json", "w", encoding="utf-8") as f:
        json.dump({"name": name, "parsed": parsed, "error": err, "raw": raw}, f, default=str, ensure_ascii=False)
    print(name, "ERR" if err else "ok", len(raw))
    return parsed


songs = rec("search_songs", lambda: yt.search("daft punk get lucky", filter="songs", limit=20)) or []
rec("search_all", lambda: yt.search("daft punk"))
rec("search_all2", lambda: yt.search("blinding lights"))
albums = rec("search_albums", lambda: yt.search("random access memories", filter="albums", limit=10)) or []
artists = rec("search_artists", lambda: yt.search("daft punk", filter="artists", limit=10)) or []
pls = rec("search_playlists", lambda: yt.search("chill hits", filter="playlists", limit=10)) or []
rec("search_videos", lambda: yt.search("daft punk", filter="videos", limit=10))
rec("search_suggestions", lambda: yt.get_search_suggestions("daft pu"))
vid = songs[0]["videoId"] if songs else "5NV6Rdv1a3I"
w = rec("watch", lambda: yt.get_watch_playlist(videoId=vid, limit=30)) or {}
rec("watch_radio", lambda: yt.get_watch_playlist(videoId=vid, radio=True, limit=40))
if w.get("lyrics"):
    rec("lyrics", lambda: yt.get_lyrics(w["lyrics"]))
    rec("lyrics_ts", lambda: yt.get_lyrics(w["lyrics"], timestamps=True))
rec("song", lambda: yt.get_song(vid))
aid = artists[0]["browseId"] if artists else "UC_kRDKYrUlrbtrSiyu5Tflg"
a = rec("artist", lambda: yt.get_artist(aid)) or {}
for key in ("albums", "singles"):
    sec = a.get(key) or {}
    if sec.get("params") and sec.get("browseId"):
        rec(f"artist_{key}", lambda: yt.get_artist_albums(sec["browseId"], sec["params"]))
rec("artist2", lambda: yt.get_artist("UCiMhD4jzUqG-IgPzUmmytRQ"))   # Queen
alb = albums[0]["browseId"] if albums else None
if alb:
    rec("album", lambda: yt.get_album(alb))
if pls:
    rec("playlist", lambda: yt.get_playlist(pls[0]["browseId"], limit=60))
rec("playlist_big", lambda: yt.get_playlist("RDCLAK5uy_kmPRjHDECIcuVwnKsx2Ng7fyNgFKWNJFs", limit=200))
rec("home", lambda: yt.get_home(limit=8))
moods = rec("moods", lambda: yt.get_mood_categories()) or {}
for sect in list(moods.values())[:1]:
    if sect:
        rec("mood_playlists", lambda: yt.get_mood_playlists(sect[0]["params"]))
rec("user", lambda: yt.get_user("UC_kRDKYrUlrbtrSiyu5Tflg"))
rec("charts", lambda: yt.get_charts("US"))
print("done")
