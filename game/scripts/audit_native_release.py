#!/usr/bin/env python3
"""Check that all three native builds contain the final exact game resources.

Run after Windows, Linux and signed Android release builds. The checks inspect
real binaries and the APK; they do not claim native device execution.
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
import tomllib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/native-audit-v061.json"
VERSION = tomllib.loads((ROOT / "Cargo.toml").read_text())["workspace"]["package"]["version"]
SDK = pathlib.Path(os.environ.get("ANDROID_HOME", ROOT.parent / "android-tools/sdk"))
BUILD_TOOLS = SDK / "build-tools" / os.environ.get("ABYSS_ANDROID_BUILD_TOOLS", "36.0.0")
ENV = os.environ.copy()
JDK = pathlib.Path(os.environ.get("JAVA_HOME", ROOT.parent / "android-tools/jdk"))
if JDK.exists():
    ENV["JAVA_HOME"] = str(JDK)
    ENV["PATH"] = str(JDK / "bin") + os.pathsep + ENV.get("PATH", "")


def command(args):
    return subprocess.check_output([str(x) for x in args], env=ENV, text=True, stderr=subprocess.STDOUT)


def digest(data):
    return hashlib.sha256(data).hexdigest()


assets = {
    p.relative_to(ROOT / "web").as_posix(): p.read_bytes()
    for p in (ROOT / "web").rglob("*")
    if p.is_file()
}
assert assets, "No final frontend resources found"


def embedded(name, data):
    missing = [path for path, content in assets.items() if content not in data]
    assert not missing, f"Stale {name}: final resources missing: {missing}"
    for callsign in ["МАЯК", "ПРИБОЙ", "РИФ", "БАКЕН", "ШТИЛЬ", "ФАРВАТЕР"]:
        assert callsign.encode() in data, f"Stale {name}: neutral bot callsign missing: {callsign}"
    for removed in ["ЗОНА", "ЛУНА", "ПЕЛЬМЕНЬ", "ПАЛОЧНИК"]:
        assert removed.encode() not in data, f"Stale {name}: personal bot callsign still embedded"
    return {"bytes": len(data), "sha256": digest(data), "all_final_resources_embedded": True, "neutral_bot_callsigns": True}


report = {
    "version": VERSION,
    "assets": {name: {"bytes": len(data), "sha256": digest(data)} for name, data in assets.items()},
    "limits": ["Windows was not executed on Windows hardware.",
               "Android APK was not installed or executed on a physical Android device."],
}
linux_path = ROOT / "target/release/abyss-server"
linux = linux_path.read_bytes()
assert linux[:4] == b"\x7fELF" and struct.unpack_from("<H", linux, 18)[0] == 62
report["linux"] = embedded("Linux server", linux)
report["linux"]["machine"] = "ELF x86_64"

win_path = ROOT / "desktop/target/x86_64-pc-windows-gnu/release/abyss-fleet.exe"
windows = win_path.read_bytes()
assert windows[:2] == b"MZ"
pe = struct.unpack_from("<I", windows, 0x3C)[0]
assert windows[pe:pe + 4] == b"PE\x00\x00" and struct.unpack_from("<H", windows, pe + 4)[0] == 0x8664
report["windows"] = embedded("Windows executable", windows)
objdump = shutil.which("x86_64-w64-mingw32-objdump") or str(ROOT.parent / "cross-tools/usr/bin/x86_64-w64-mingw32-objdump")
imports = re.findall(r"DLL Name:\s*(\S+)", command([objdump, "-p", win_path]))
assert not any("abyss" in name.lower() or "libgcc" in name.lower() or "libstdc++" in name.lower() for name in imports), imports
assert (ROOT / "packaging/windows/WebView2Loader.dll").is_file()
report["windows"].update(machine="PE x86_64", imports=imports, loader_included=True)

apk_path = ROOT / "artifacts/android/ABYSS-FLEET-Android-arm64.apk"
with zipfile.ZipFile(apk_path) as apk:
    assert apk.testzip() is None
    native_names = [name for name in apk.namelist() if name.startswith("lib/") and name.endswith(".so")]
    assert native_names == ["lib/arm64-v8a/libabyss_fleet_lib.so"], native_names
    android = apk.read(native_names[0])
assert android[:4] == b"\x7fELF" and struct.unpack_from("<H", android, 18)[0] == 183
report["android"] = embedded("Android native library", android)
with tempfile.TemporaryDirectory() as temporary:
    native_path = pathlib.Path(temporary) / "libabyss_fleet_lib.so"
    native_path.write_bytes(android)
    segments = command(["readelf", "-lW", native_path])
alignments = [int(line.split()[-1], 16) for line in segments.splitlines() if line.strip().startswith("LOAD ")]
assert alignments and all(alignment >= 16384 for alignment in alignments), alignments
metadata = command([BUILD_TOOLS / "aapt", "dump", "badging", apk_path])
assert f"versionName='{VERSION}'" in metadata, metadata.splitlines()[0]
assert "sdkVersion:'26'" in metadata and "native-code: 'arm64-v8a'" in metadata
manifest = command([BUILD_TOOLS / "aapt", "dump", "xmltree", apk_path, "AndroidManifest.xml"])
assert re.search(r"android:screenOrientation[^\n]*\(type 0x10\)0x6", manifest), "APK is not sensorLandscape"
assert re.search(r"android:appCategory[^\n]*\(type 0x10\)0x0", manifest), "APK is not categorized as a game"
signature = command([BUILD_TOOLS / "apksigner", "verify", "--verbose", "--print-certs", apk_path])
assert "Verified using v2 scheme (APK Signature Scheme v2): true" in signature
assert "Verified using v3 scheme (APK Signature Scheme v3): true" in signature
certificate = re.search(r"certificate SHA-256 digest: ([0-9a-f]+)", signature).group(1)
# This existing test certificate must remain unchanged so v0.2 installations
# can update to v0.5 without deleting app data.
assert certificate == "1fa11c59830812113d7b1c84d58c8c020bb716a6ba6f7f4d3eb55cd58a0320fa"
command([BUILD_TOOLS / "zipalign", "-c", "-P", "16", "4", apk_path])
report["android"].update(
    apk_bytes=apk_path.stat().st_size, apk_sha256=digest(apk_path.read_bytes()),
    abi="arm64-v8a", min_sdk=26, target_sdk=36, orientation="sensorLandscape",
    app_category="game", elf_load_alignments=alignments, zip_alignment_16kb=True,
    signatures={"v2": True, "v3": True, "certificate_sha256": certificate},
    package=metadata.splitlines()[0],
)
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
print(f"PASS v{VERSION}: all {len(assets)} final UI resources embedded in Windows, Linux and Android")
print("PASS Android: landscape, game category, version, ARM64, existing signature and 16 KB alignment")
print("PASS Windows: PE architecture and portable DLL imports")
print(OUT)
