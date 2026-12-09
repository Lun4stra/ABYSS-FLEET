fn main() {
    // include_dir embeds the complete game. Rebuild whenever the scene, menus,
    // shaders or assets change, even if the Rust source itself is unchanged.
    println!("cargo:rerun-if-changed=../../web");
}
