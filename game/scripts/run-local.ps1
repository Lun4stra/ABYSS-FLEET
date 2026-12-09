$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$env:BIND_ADDR = "127.0.0.1:8787"
$env:PUBLIC_URL = "http://127.0.0.1:8787"
Write-Host "Open http://127.0.0.1:8787 after the server starts."
cargo run --locked -p abyss-server --release
