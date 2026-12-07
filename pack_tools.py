"""Build helper: zips mpv.exe + yt-dlp.exe so they can be packed inside the single YTM Lite.exe."""
import os
import sys
import time
import zipfile

tools, out = sys.argv[1], sys.argv[2]
stamp = []
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for n in sorted(os.listdir(tools)):
        p = os.path.join(tools, n)
        z.write(p, n)
        stamp.append(f"{n}:{os.path.getsize(p)}")
    z.writestr("stamp.txt", ";".join(stamp) + ";" + time.strftime("%Y%m%d%H%M%S"))
print(f"tools.zip: {os.path.getsize(out) // 1048576} MB")
