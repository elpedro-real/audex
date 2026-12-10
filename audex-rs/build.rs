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
        res.set("ProductName", "Audex");
        res.set("FileDescription", "Audex music player");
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
