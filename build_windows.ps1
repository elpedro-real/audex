# Builds a ready-to-use "Audex" folder (and zip) containing:
#   Audex.exe   - one file: the app with mpv (audio engine) and yt-dlp (stream resolver) packed inside
# Run via build_windows.bat (double-click). Needs Python only for the build itself.
# GitHub Actions runs it with -CI (no desktop shortcut).
param([switch]$CI)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest much faster
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location $PSScriptRoot

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# --- 1. Python ----------------------------------------------------------------
Step "Checking Python"
$py = $null
foreach ($c in @("py", "python")) {
    if (Get-Command $c -ErrorAction SilentlyContinue) {
        & $c -c "import sys, tkinter; assert sys.version_info >= (3, 8)" 2>$null
        if ($LASTEXITCODE -eq 0) { $py = $c; break }
    }
}
if (-not $py) {
    Write-Host "Python 3.8+ was not found." -ForegroundColor Red
    Write-Host "Install it from https://www.python.org/downloads/ (tick 'Add Python to PATH'), then run this again."
    exit 1
}
& $py --version

# --- 2. Build environment -----------------------------------------------------
Step "Creating build environment (one time, ~1 min)"
if (-not (Test-Path ".build-venv")) { & $py -m venv .build-venv }
$vpy = ".\.build-venv\Scripts\python.exe"
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet --upgrade py7zr -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
# PyInstaller with its launcher compiled here rather than the prebuilt one everybody ships: antivirus
# scanners flag that shared prebuilt launcher a lot (false positives), a freshly built one far less.
# Needs a C compiler (Visual Studio Build Tools); falls back to the normal package without one.
$env:PYINSTALLER_COMPILE_BOOTLOADER = "1"
& $vpy -m pip install --quiet --force-reinstall --no-binary pyinstaller pyinstaller
if ($LASTEXITCODE -ne 0) {
    Write-Host "Could not compile PyInstaller's launcher (no C compiler?) - using the prebuilt one" -ForegroundColor Yellow
    & $vpy -m pip install --quiet --upgrade pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }
}
Remove-Item Env:PYINSTALLER_COMPILE_BOOTLOADER

$tools = Join-Path $PSScriptRoot ".tools"
if (Test-Path $tools) { Remove-Item $tools -Recurse -Force }
New-Item -ItemType Directory $tools -Force | Out-Null

# --- 3. yt-dlp.exe ------------------------------------------------------------
Step "Downloading yt-dlp.exe"
Invoke-WebRequest "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" `
    -OutFile (Join-Path $tools "yt-dlp.exe") -UseBasicParsing

# --- 4. mpv.exe ---------------------------------------------------------------
Step "Downloading mpv"
$headers = @{ "User-Agent" = "audex-build" }
if ($env:GITHUB_TOKEN) { $headers["Authorization"] = "Bearer $($env:GITHUB_TOKEN)" }  # avoids API rate limits in CI
$rel = Invoke-RestMethod "https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest" -Headers $headers
$names = $rel.assets | ForEach-Object { $_.name }
# Prefer the plain x86_64 build (runs on every 64-bit CPU); skip dev/ffmpeg packages
$asset = $rel.assets | Where-Object { $_.name -match '^mpv-x86_64-\d{8}-git-[0-9a-f]+\.7z$' } | Select-Object -First 1
if (-not $asset) {
    $asset = $rel.assets | Where-Object { $_.name -match '^mpv-x86_64.*\.7z$' -and $_.name -notmatch 'dev' } | Select-Object -First 1
}
if (-not $asset) { throw "Could not find an mpv build. Assets were: $($names -join ', ')" }
Write-Host "Using $($asset.name)"
$archive = Join-Path $env:TEMP $asset.name
Invoke-WebRequest $asset.browser_download_url -OutFile $archive -UseBasicParsing

$tmp = Join-Path $env:TEMP "audex-mpv"
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
New-Item -ItemType Directory $tmp | Out-Null
# mpv's .7z uses the BCJ2 filter, so try real 7-Zip first, then Windows' built-in tar (libarchive), then py7zr
$sevenZip = @((Get-Command 7z -ErrorAction SilentlyContinue).Source,
              "$env:ProgramFiles\7-Zip\7z.exe", "${env:ProgramFiles(x86)}\7-Zip\7z.exe") |
            Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
$ok = $false
if ($sevenZip) {
    & $sevenZip x $archive "-o$tmp" -y | Out-Null
    $ok = ($LASTEXITCODE -eq 0)
}
if (-not $ok -and (Get-Command tar -ErrorAction SilentlyContinue)) {
    & tar -xf $archive -C $tmp 2>$null
    $ok = ($LASTEXITCODE -eq 0)
}
if (-not $ok) {
    & $vpy -c "import py7zr, sys; py7zr.SevenZipFile(sys.argv[1]).extractall(sys.argv[2])" $archive $tmp
    $ok = ($LASTEXITCODE -eq 0)
}
if (-not $ok) { throw "Could not extract mpv. Install 7-Zip (https://7-zip.org) and run this again." }
$mpv = Get-ChildItem $tmp -Recurse -Filter "mpv.exe" | Select-Object -First 1
if (-not $mpv) { throw "mpv.exe not found in archive" }
Copy-Item $mpv.FullName $tools -Force
Remove-Item $tmp -Recurse -Force
Remove-Item $archive -Force

# --- 5. Build the single exe ---------------------------------------------------
Step "Packing mpv + yt-dlp into the exe"
New-Item -ItemType Directory ".pack" -Force | Out-Null
$toolsZip = Join-Path $PSScriptRoot ".pack\tools.zip"
& $vpy pack_tools.py $tools $toolsZip
if ($LASTEXITCODE -ne 0) { throw "packing tools failed" }

Step "Building Audex.exe (one file)"
# file details (Properties -> Details); exes without any are treated as more suspicious by antivirus
$n = 0
if (Get-Command git -ErrorAction SilentlyContinue) { $n = (& git rev-list --count HEAD) -as [int] }
$ver = "1.0.$n.0"
$v4 = $ver.Replace(".", ", ")
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($v4), prodvers=($v4), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Pedro'),
      StringStruct('FileDescription', 'Audex - music player'),
      StringStruct('FileVersion', '$ver'),
      StringStruct('InternalName', 'Audex'),
      StringStruct('LegalCopyright', 'Pedro - github.com/elpedro-real/audex'),
      StringStruct('OriginalFilename', 'Audex.exe'),
      StringStruct('ProductName', 'Audex'),
      StringStruct('ProductVersion', '$ver')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -Encoding UTF8 ".pack\version.txt"
# the build number the app compares against the release's version.txt for auto-update
Set-Content -NoNewline -Encoding ASCII ".pack\build.txt" "$n"
& $vpy -m PyInstaller audex.py `
    --name "Audex" --onefile --windowed --noconfirm --clean `
    --icon icon.ico --noupx --version-file ".pack\version.txt" --splash splash.png `
    --add-data "$toolsZip;." --add-data ".pack\build.txt;." `
    --collect-data ytmusicapi --collect-data customtkinter --collect-all webview `
    --hidden-import clr --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms `
    --hidden-import pystray._win32 --hidden-import PIL.ImageGrab --hidden-import yt_dlp `
    --exclude-module numpy --exclude-module pandas --exclude-module matplotlib `
    --exclude-module unittest --exclude-module pydoc
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$exe = Join-Path $PSScriptRoot "dist\Audex.exe"
if ($CI) { Copy-Item $toolsZip (Join-Path $PSScriptRoot "dist\tools.zip") -Force }   # the Rust preview packs the same tools
Remove-Item $tools, $toolsZip -Recurse -Force

# --- 6. Shortcut ----------------------------------------------------------------
if (-not $CI) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path $desktop "Audex.lnk"))
    $lnk.TargetPath = $exe
    $lnk.Save()
}

Write-Host "`nDone!" -ForegroundColor Green
Write-Host "  App : $exe   (one file - copy it anywhere and run it)"
