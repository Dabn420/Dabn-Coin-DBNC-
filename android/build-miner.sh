#!/usr/bin/env bash
# Builds dbncminer (the RandomX engine for DBNC Node's phone mining) for 64-bit Android phones and
# puts it into the app as app/src/main/jniLibs/arm64-v8a/libdbncminer.so.
#
#   ANDROID_NDK=/path/to/android-ndk-r28c android/build-miner.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(dirname "$here")"
ndk="${ANDROID_NDK:-${ANDROID_NDK_HOME:-${ANDROID_NDK_LATEST_HOME:-}}}"
[ -n "$ndk" ] || { echo "Set ANDROID_NDK to the Android NDK folder" >&2; exit 1; }
build="${BUILD_DIR:-$repo/build-miner-android}"
cmake -S "$here/miner" -B "$build" \
  -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 -DANDROID_STL=c++_static \
  -DCMAKE_BUILD_TYPE=Release
cmake --build "$build" -j"$(nproc)" --target dbncminer
out="$here/app/src/main/jniLibs/arm64-v8a"
mkdir -p "$out"
"$ndk"/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip -o "$out/libdbncminer.so" "$build/dbncminer"
ls -l "$out/libdbncminer.so"
