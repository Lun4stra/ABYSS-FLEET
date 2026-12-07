#!/usr/bin/env python3
"""Correct the accidental third-party version rewrite in the v0.7.2 lockfiles."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
old = 'name = "serde_urlencoded"\nversion = "0.7.2"'
new = 'name = "serde_urlencoded"\nversion = "0.7.1"'
for name in ('Cargo.lock', 'desktop/Cargo.lock'):
    path = root / name
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8")
    if old in text:
        path.write_text(text.replace(old, new), encoding="utf-8")
        print(f"Corrected {name}: serde_urlencoded 0.7.1")
    elif new in text:
        print(f"Already correct: {name}")
    else:
        raise SystemExit(f"Unknown serde_urlencoded version in {name}")
