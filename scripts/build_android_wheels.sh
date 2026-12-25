#!/usr/bin/env bash
# Cross-build pydantic-core for Android (no wheels on PyPI) in the version of uv.lock, into android/wheels/dist.
# Needed once, and again after an update of pydantic-core. Setup: android/README.md
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$ROOT/android/wheels"
CHAQUOPY_PYTHON="3.12.15-0" # target version of the Chaquopy release in android/build.gradle.kts
NDK_VERSION="28.2.13676358"
API=24
MAVEN="https://repo.maven.apache.org/maven2/com/chaquo/python/target/$CHAQUOPY_PYTHON"
SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"
BIN="$SDK/ndk/$NDK_VERSION/toolchains/llvm/prebuilt/linux-x86_64/bin"
PYTHON="$ROOT/.venv/bin/python"
export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"

# Value of a field in the source distribution entry of pydantic-core in uv.lock
locked() {
  "$PYTHON" - "$ROOT/uv.lock" "$1" <<'PY'
import sys
import tomllib
from pathlib import Path

packages = tomllib.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["package"]
package = next(entry for entry in packages if entry["name"] == "pydantic-core")
print({"version": package["version"], **package["sdist"]}[sys.argv[2]])
PY
}

# Download $1 to $2 unless it exists, and check it with the command $3 and the checksum $4
download() {
  [[ -f "$2" ]] || curl -sSfL -o "$2" "$1"
  echo "$4  $2" | "$3" --check --quiet
}

VERSION="$(locked version)"
WHEEL="$WORK/dist/pydantic_core-$VERSION-cp312-cp312-android_$API"
if [[ -f "${WHEEL}_arm64_v8a.whl" && -f "${WHEEL}_x86_64.whl" ]]; then
  echo "pydantic-core $VERSION: Android wheels exist"
  exit 0
fi

mkdir -p "$WORK/downloads" "$WORK/src" "$WORK/dist"
SDIST="$WORK/downloads/pydantic_core-$VERSION.tar.gz"
download "$(locked url)" "$SDIST" sha256sum "$(locked hash | cut -d: -f2)"
tar xzf "$SDIST" -C "$WORK/src"

target_archive() {
  local file="target-$CHAQUOPY_PYTHON-$1.zip"
  download "$MAVEN/$file" "$WORK/downloads/$file" sha1sum "$(curl -sSf "$MAVEN/$file.sha1")"
}

build() {
  local abi="$1" triple="$2" var="${2//-/_}"
  local cross="$WORK/cross/$abi"
  mkdir -p "$cross"
  target_archive "$abi"
  # libpython to link against; maturin also expects the sysconfig data in the same directory
  unzip -qoj "$WORK/downloads/target-$CHAQUOPY_PYTHON-$abi.zip" "jniLibs/$abi/libpython3.12.so" -d "$cross"
  unzip -qoj "$WORK/downloads/target-$CHAQUOPY_PYTHON-stdlib.zip" _sysconfigdata__linux_.py -d "$cross"
  env "CC_$var=$BIN/${triple}${API}-clang" "AR_$var=$BIN/llvm-ar" \
    "CARGO_TARGET_${var^^}_LINKER=$BIN/${triple}${API}-clang" \
    "CARGO_TARGET_${var^^}_RUSTFLAGS=-C link-arg=-Wl,-z,max-page-size=16384" \
    ANDROID_API_LEVEL="$API" PYO3_CROSS_LIB_DIR="$cross" PYO3_CROSS_PYTHON_VERSION=3.12 \
    maturin build --release --target "$triple" --interpreter "$PYTHON" \
    --manifest-path "$WORK/src/pydantic_core-$VERSION/Cargo.toml" --out "$WORK/dist"
}

target_archive stdlib
build arm64-v8a aarch64-linux-android
build x86_64 x86_64-linux-android
