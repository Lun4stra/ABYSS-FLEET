#!/usr/bin/env bash
# Build the existing Android project. Optional signing uses only environment secrets.
set -euo pipefail

if (( BASH_VERSINFO[0] < 4 )); then
  printf '%s\n' 'Bash 4 or newer is required.' >&2
  exit 1
fi

ABYSS_PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ABYSS_OUTPUT_DIR="${ABYSS_ANDROID_OUTPUT_DIR:-$ABYSS_PROJECT_ROOT/artifacts/android}"
if [[ "$ABYSS_OUTPUT_DIR" != /* ]]; then
  ABYSS_OUTPUT_DIR="$ABYSS_PROJECT_ROOT/$ABYSS_OUTPUT_DIR"
fi

: "${JAVA_HOME:?Set JAVA_HOME to the installed JDK directory.}"
: "${ANDROID_HOME:?Set ANDROID_HOME to the installed Android SDK directory.}"
: "${NDK_HOME:?Set NDK_HOME to the installed NDK 28.2 directory.}"

for ABYSS_TOOL in npm rustup; do
  if ! command -v "$ABYSS_TOOL" >/dev/null 2>&1; then
    printf 'Required tool is missing: %s\n' "$ABYSS_TOOL" >&2
    exit 1
  fi
done
if [[ ! -x "$JAVA_HOME/bin/java" ]]; then
  printf '%s\n' 'JAVA_HOME/bin/java is not executable.' >&2
  exit 1
fi
if [[ ! -f "$ANDROID_HOME/platforms/android-36/android.jar" ]]; then
  printf '%s\n' 'Install Android SDK Platform 36 before building.' >&2
  exit 1
fi
if [[ ! -f "$NDK_HOME/source.properties" ]]; then
  printf '%s\n' 'NDK_HOME does not point to an installed Android NDK.' >&2
  exit 1
fi
if [[ ! -f "$ABYSS_PROJECT_ROOT/desktop/gen/android/app/build.gradle.kts" ]]; then
  printf '%s\n' 'The prepared desktop/gen/android project is missing. Restore it from the source archive; do not silently regenerate it.' >&2
  exit 1
fi

ABYSS_BUILD_TOOLS_DIR="$ANDROID_HOME/build-tools/${ABYSS_ANDROID_BUILD_TOOLS:-36.0.0}"
ABYSS_SIGNING_ENABLED=0
if [[ -n "${ABYSS_ANDROID_KEYSTORE:-}" ]]; then
  ABYSS_SIGNING_ENABLED=1
  : "${ABYSS_ANDROID_KEY_ALIAS:?Set ABYSS_ANDROID_KEY_ALIAS to the signing key alias.}"
  : "${ABYSS_ANDROID_STORE_PASSWORD:?Set ABYSS_ANDROID_STORE_PASSWORD in the environment.}"
  : "${ABYSS_ANDROID_KEY_PASSWORD:?Set ABYSS_ANDROID_KEY_PASSWORD in the environment.}"
  if [[ "$ABYSS_ANDROID_KEYSTORE" != /* || ! -f "$ABYSS_ANDROID_KEYSTORE" ]]; then
    printf '%s\n' 'ABYSS_ANDROID_KEYSTORE must be an absolute path to an existing keystore.' >&2
    exit 1
  fi
  for ABYSS_TOOL in zipalign apksigner; do
    if [[ ! -x "$ABYSS_BUILD_TOOLS_DIR/$ABYSS_TOOL" ]]; then
      printf 'Android Build-Tools executable is missing: %s\n' "$ABYSS_TOOL" >&2
      exit 1
    fi
  done
fi

export JAVA_HOME ANDROID_HOME NDK_HOME
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
rustup target add aarch64-linux-android
cd "$ABYSS_PROJECT_ROOT/desktop"
npm ci
chmod +x gen/android/gradlew
npm run android:build

if [[ -n "${ABYSS_ANDROID_UNSIGNED_APK:-}" ]]; then
  if [[ "$ABYSS_ANDROID_UNSIGNED_APK" != /* || ! -f "$ABYSS_ANDROID_UNSIGNED_APK" ]]; then
    printf '%s\n' 'ABYSS_ANDROID_UNSIGNED_APK must be an absolute path to an existing release APK.' >&2
    exit 1
  fi
  ABYSS_UNSIGNED_INPUT="$ABYSS_ANDROID_UNSIGNED_APK"
else
  shopt -s globstar nullglob
  ABYSS_APK_CANDIDATES=("$ABYSS_PROJECT_ROOT"/desktop/gen/android/app/build/outputs/apk/**/*-release-unsigned.apk)
  if (( ${#ABYSS_APK_CANDIDATES[@]} != 1 )); then
    printf 'Found %s unsigned release APK candidates. Set ABYSS_ANDROID_UNSIGNED_APK explicitly.\n' "${#ABYSS_APK_CANDIDATES[@]}" >&2
    if (( ${#ABYSS_APK_CANDIDATES[@]} > 0 )); then
      printf '%s\n' "${ABYSS_APK_CANDIDATES[@]}" >&2
    fi
    exit 1
  fi
  ABYSS_UNSIGNED_INPUT="${ABYSS_APK_CANDIDATES[0]}"
fi

mkdir -p "$ABYSS_OUTPUT_DIR"
ABYSS_UNSIGNED_OUTPUT="$ABYSS_OUTPUT_DIR/ABYSS-FLEET-Android-arm64-unsigned.apk"
cp -- "$ABYSS_UNSIGNED_INPUT" "$ABYSS_UNSIGNED_OUTPUT"
printf 'Unsigned release APK: %s\n' "$ABYSS_UNSIGNED_OUTPUT"

if (( ABYSS_SIGNING_ENABLED == 0 )); then
  printf '%s\n' 'Signing was not requested. This unsigned APK is not the final installable package.'
  exit 0
fi

ABYSS_ALIGNED_OUTPUT="$ABYSS_OUTPUT_DIR/ABYSS-FLEET-Android-arm64-aligned-unsigned.apk"
ABYSS_SIGNED_OUTPUT="$ABYSS_OUTPUT_DIR/ABYSS-FLEET-Android-arm64.apk"
"$ABYSS_BUILD_TOOLS_DIR/zipalign" -P 16 -f 4 "$ABYSS_UNSIGNED_OUTPUT" "$ABYSS_ALIGNED_OUTPUT"
export ABYSS_ANDROID_STORE_PASSWORD ABYSS_ANDROID_KEY_PASSWORD
"$ABYSS_BUILD_TOOLS_DIR/apksigner" sign \
  --ks "$ABYSS_ANDROID_KEYSTORE" \
  --ks-key-alias "$ABYSS_ANDROID_KEY_ALIAS" \
  --ks-pass env:ABYSS_ANDROID_STORE_PASSWORD \
  --key-pass env:ABYSS_ANDROID_KEY_PASSWORD \
  --min-sdk-version 26 \
  --out "$ABYSS_SIGNED_OUTPUT" \
  "$ABYSS_ALIGNED_OUTPUT"
"$ABYSS_BUILD_TOOLS_DIR/zipalign" -c -P 16 4 "$ABYSS_SIGNED_OUTPUT"
"$ABYSS_BUILD_TOOLS_DIR/apksigner" verify --verbose --print-certs "$ABYSS_SIGNED_OUTPUT"
printf 'Signed release APK: %s\n' "$ABYSS_SIGNED_OUTPUT"
printf '%s\n' 'Build and signature checks completed. Installation and gameplay on a physical Android device are separate checks.'
