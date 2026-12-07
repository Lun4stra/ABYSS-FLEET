#!/usr/bin/env python3
"""Repair upstream dependency versions altered by the game's v0.7.2 version bump.

The archive's earlier global 0.7.1 -> 0.7.2 replacement affected
serde_urlencoded and cssparser-macros in the Cargo.lock files.
Only repair these third-party versions; preserve abyss-* packages at 0.7.2.
"""
from pathlib import Path
import re
import sys

project = Path(sys.argv[1])
for rel in ("Cargo.lock", "desktop/Cargo.lock"):
    path = project / rel
    source = path.read_text(encoding="utf-8")
    n_changed = 0
    for package in ("serde_urlencoded", "cssparser-macros"):
        pattern = r'(\[\[package\]\]\s*name\s*=\s*"' + re.escape(package) + r'"\s*version\s*=\s*")0\.7\.2(")'
        source, count = re.subn(pattern, r'\g<1>0.7.1\2', source)
        n_changed += count
    if n_changed:
        path.write_text(source, encoding="utf-8")
    print(f"{rel}: corrected {n_changed} upstream dependency records")
