fn main() {
    // the Windows exe gets Audex's icon and version info; the tools archive (mpv + yt-dlp) is embedded when CI
    // provides one
    println!("cargo:rerun-if-env-changed=AUDEX_TOOLS_ZIP");
    println!("cargo:rerun-if-env-changed=AUDEX_BUILD");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        let mut res = winresource::WindowsResource::new();
        if std::path::Path::new("../icon.ico").exists() {
            res.set_icon("../icon.ico");
        }
        // file details (Properties → Details); antivirus treats exes without any as more suspicious
        let n: u64 = std::env::var("AUDEX_BUILD").ok().and_then(|s| s.trim().parse().ok()).unwrap_or(0);
        let ver = format!("1.0.{n}.0");
        res.set_version_info(winresource::VersionInfo::FILEVERSION, (1 << 48) | (n << 16));
        res.set_version_info(winresource::VersionInfo::PRODUCTVERSION, (1 << 48) | (n << 16));
        res.set("FileVersion", &ver);
        res.set("ProductVersion", &ver);
        res.set("ProductName", "Audex");
        res.set("FileDescription", "Audex music player");
        res.set("CompanyName", "Pedro");
        res.set("InternalName", "Audex");
        res.set("OriginalFilename", "Audex.exe");
        res.set("LegalCopyright", "Pedro - github.com/elpedro-real/audex");
        let _ = res.compile();
    }
    let tools = std::env::var("AUDEX_TOOLS_ZIP").unwrap_or_default();
    let out = std::path::PathBuf::from(std::env::var("OUT_DIR").unwrap()).join("tools.zip");
    if !tools.is_empty() && std::path::Path::new(&tools).exists() {
        std::fs::copy(&tools, &out).unwrap();
    } else {
        std::fs::write(&out, b"").unwrap();
    }
}
