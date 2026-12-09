#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export BIND_ADDR="${BIND_ADDR:-0.0.0.0:8787}"
export SERVER_NAME="${SERVER_NAME:-ABYSS / PRIVATE HOST}"
export MAX_PLAYERS="${MAX_PLAYERS:-64}"
export MAX_SPECTATORS="${MAX_SPECTATORS:-128}"
exec ./abyss-server
