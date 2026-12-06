# Builds a ready-to-use "YTM Lite" folder (and zip) containing:
#   YTM Lite.exe   - the app
#   mpv.exe        - audio engine
#   yt-dlp.exe     - stream resolver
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
& $vpy -m pip install --quiet --upgrade pyinstaller py7zr -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# --- 3. Build the exe ---------------------------------------------------------
Step "Building YTM Lite.exe"
# --onedir starts faster and uses less RAM than --onefile (no unpacking on every launch)
& $vpy -m PyInstaller ytm_lite.py `
    --name "YTM Lite" --onedir --windowed --noconfirm --clean `
    --icon icon.ico `
    --collect-data ytmusicapi --collect-data customtkinter `
    --hidden-import pystray._win32 --hidden-import PIL.ImageGrab `
    --exclude-module numpy --exclude-module pandas --exclude-module matplotlib `
    --exclude-module unittest --exclude-module pydoc
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$out = Join-Path $PSScriptRoot "dist\YTM Lite"

# --- 4. yt-dlp.exe ------------------------------------------------------------
Step "Downloading yt-dlp.exe"
Invoke-WebRequest "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" `
    -OutFile (Join-Path $out "yt-dlp.exe") -UseBasicParsing

# --- 5. mpv.exe ---------------------------------------------------------------
Step "Downloading mpv"
$headers = @{ "User-Agent" = "ytm-lite-build" }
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

$tmp = Join-Path $env:TEMP "ytmlite-mpv"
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
Copy-Item $mpv.FullName $out -Force
Remove-Item $tmp -Recurse -Force
Remove-Item $archive -Force

# --- 6. Zip + shortcut --------------------------------------------------------
Step "Packaging"
$zip = Join-Path $PSScriptRoot "YTM-Lite-Windows.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $out -DestinationPath $zip

if (-not $CI) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path $desktop "YTM Lite.lnk"))
    $lnk.TargetPath = Join-Path $out "YTM Lite.exe"
    $lnk.WorkingDirectory = $out
    $lnk.Save()
}

Write-Host "`nDone!" -ForegroundColor Green
Write-Host "  App folder : $out"
Write-Host "  Zip        : $zip   (copy this to any Windows PC, unzip, run 'YTM Lite.exe')"
Write-Host "  A 'YTM Lite' shortcut was added to your Desktop."
