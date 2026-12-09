#[tokio::main]
async fn main() {
    if let Err(error) = abyss_server::run_from_env().await {
        eprintln!("ABYSS FLEET server: {error}");
        std::process::exit(1);
    }
}
