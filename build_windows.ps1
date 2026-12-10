# Builds Audex.exe: one file, with mpv (audio engine) and yt-dlp (stream resolver) packed inside.
# Run via build_windows.bat (double-click). Needs Rust (https://rustup.rs) and 7-Zip or Windows' tar.
# GitHub Actions runs it with -CI (no desktop shortcut).
param([switch]$CI)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest much faster
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location $PSScriptRoot

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    Write-Host "Rust was not found. Install it from https://rustup.rs, then run this again." -ForegroundColor Red
    exit 1
}

$tools = Join-Path $PSScriptRoot ".tools"
if (Test-Path $tools) { Remove-Item $tools -Recurse -Force }
New-Item -ItemType Directory $tools -Force | Out-Null

# --- 1. yt-dlp.exe -------------------------------------------------------------
Step "Downloading yt-dlp.exe"
Invoke-WebRequest "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" `
    -OutFile (Join-Path $tools "yt-dlp.exe") -UseBasicParsing

# --- 2. mpv.exe ----------------------------------------------------------------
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
# mpv's .7z uses the BCJ2 filter, so try real 7-Zip first, then Windows' built-in tar (libarchive)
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
if (-not $ok) { throw "Could not extract mpv. Install 7-Zip (https://7-zip.org) and run this again." }
$mpv = Get-ChildItem $tmp -Recurse -Filter "mpv.exe" | Select-Object -First 1
if (-not $mpv) { throw "mpv.exe not found in archive" }
Copy-Item $mpv.FullName $tools -Force
Remove-Item $tmp -Recurse -Force
Remove-Item $archive -Force

# --- 3. Pack the tools ----------------------------------------------------------
Step "Packing mpv + yt-dlp"
# stamp.txt tells installed copies whether their unpacked tools are current
$stamp = (Get-ChildItem $tools | Sort-Object Name | ForEach-Object { "$($_.Name):$($_.Length)" }) -join ";"
Set-Content -NoNewline -Encoding ASCII (Join-Path $tools "stamp.txt") "$stamp;$(Get-Date -Format yyyyMMddHHmmss)"
New-Item -ItemType Directory ".pack" -Force | Out-Null
$toolsZip = Join-Path $PSScriptRoot ".pack\tools.zip"
if (Test-Path $toolsZip) { Remove-Item $toolsZip -Force }
Compress-Archive -Path (Join-Path $tools "*") -DestinationPath $toolsZip -CompressionLevel Optimal
"tools.zip: {0:N0} MB" -f ((Get-Item $toolsZip).Length / 1MB)

# --- 4. Build Audex.exe -----------------------------------------------------------
Step "Building Audex.exe"
$n = 0
if (Get-Command git -ErrorAction SilentlyContinue) { $n = (& git rev-list --count HEAD) -as [int] }
$env:AUDEX_BUILD = "$n"            # the build number the app compares against the release's version.txt
$env:AUDEX_TOOLS_ZIP = $toolsZip
cargo build --release --manifest-path audex-rs/Cargo.toml
if ($LASTEXITCODE -ne 0) { throw "cargo build failed" }
New-Item -ItemType Directory "dist" -Force | Out-Null
$exe = Join-Path $PSScriptRoot "dist\Audex.exe"
Copy-Item audex-rs\target\release\audex.exe $exe -Force
Remove-Item $tools, ".pack" -Recurse -Force
"Audex.exe: {0:N1} MB" -f ((Get-Item $exe).Length / 1MB)

# --- 5. Shortcut -------------------------------------------------------------------
if (-not $CI) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path $desktop "Audex.lnk"))
    $lnk.TargetPath = $exe
    $lnk.Save()
}

Write-Host "`nDone!" -ForegroundColor Green
Write-Host "  App : $exe   (one file - copy it anywhere and run it)"
