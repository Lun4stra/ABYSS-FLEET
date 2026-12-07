fn main() {
    println!("cargo:rerun-if-changed=assets/icon.ico");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        let mut res = winres::WindowsResource::new();
        res.set_icon("assets/icon.ico");
        res.set("FileDescription", "ABYSS FLEET Launcher");
        res.set("ProductName", "ABYSS FLEET");
        res.set("ProductVersion", env!("CARGO_PKG_VERSION"));
        res.compile().expect("Windows icon/resource compilation failed");
    }
}
