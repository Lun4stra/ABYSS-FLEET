$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
# Optional, before building: $env:ABYSS_SERVER_URL = "http://203.0.113.10:8787"
cargo test --workspace --locked
if ($LASTEXITCODE -ne 0) { throw "Game tests failed" }
cargo build --manifest-path desktop/Cargo.toml --release --locked --features tauri/custom-protocol
if ($LASTEXITCODE -ne 0) { throw "Desktop build failed" }
Write-Host "Built: desktop/target/release/abyss-fleet.exe"
