#!/usr/bin/env bash
# Build the Android app. Setup of the toolchain and the signing key: android/README.md
#   scripts/build_android.sh          signed release APK for phones (arm64-v8a)
#   scripts/build_android.sh debug    debug APK for phones and the emulator, installed next to the release app
# The Gradle daemon is stopped afterwards: together with the emulator it exceeds the memory of a default WSL VM.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export JAVA_HOME="${JAVA_HOME:-$HOME/.local/jdk-17}"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"

VARIANT="${1:-release}"
case "$VARIANT" in
  release) ARGS=(assembleRelease -Pabis=arm64-v8a) ;;
  debug) ARGS=(assembleDebug) ;;
  *) echo "Usage: $0 [release|debug]" >&2; exit 2 ;;
esac
if [[ "$VARIANT" == release ]] && ! grep -qs '^jlTeacherKeystore=' "$HOME/.gradle/gradle.properties"; then
  echo "No signing key configured in ~/.gradle/gradle.properties, see android/README.md" >&2
  exit 1
fi

cd "$ROOT"
uv sync --frozen --quiet
uv run --frozen python scripts/export_android_requirements.py
scripts/build_android_wheels.sh
trap 'android/gradlew --project-dir android --quiet --stop' EXIT
android/gradlew --project-dir android --console=plain --quiet "${ARGS[@]}"
echo "APK: $ROOT/android/app/build/outputs/apk/$VARIANT/app-$VARIANT.apk"
