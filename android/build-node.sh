#!/usr/bin/env bash
# Builds the Dabn Coin node (dabncoind, no GUI) for 64-bit Android phones.
#
#   ANDROID_NDK=/path/to/android-ndk-r28c android/build-node.sh
#       DBNC Node: no wallet, into app/src/main/jniLibs/arm64-v8a/libdabncoind.so
#   ANDROID_NDK=... SQLITE_SRC=/path/to/sqlite-amalgamation WALLET=1 android/build-node.sh
#       DBNC Wallet: with the wallet, into wallet/src/main/jniLibs/arm64-v8a/libdabncoind.so
#
# Needs the Android NDK, CMake and the Boost headers (Ubuntu: apt install libboost-dev). The
# wallet build also needs the SQLite amalgamation (sqlite3.c and sqlite3.h, version 3.7.17 or newer).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(dirname "$here")"
ndk="${ANDROID_NDK:-${ANDROID_NDK_HOME:-${ANDROID_NDK_LATEST_HOME:-}}}"
[ -n "$ndk" ] || { echo "Set ANDROID_NDK to the Android NDK folder" >&2; exit 1; }
build="${BUILD_DIR:-$repo/build-android}"
prefix="$build/prefix"

# Boost is used as headers only; copy them into a prefix with a tiny CMake config so the
# cross build never sees the host's own /usr/include.
boost_src="${BOOST_INCLUDE:-/usr/include}"
if [ ! -f "$prefix/lib/cmake/Boost/BoostConfig.cmake" ]; then
  mkdir -p "$prefix/include" "$prefix/lib/cmake/Boost"
  cp -r "$boost_src/boost" "$prefix/include/"
  version=$(sed -n 's/^#define BOOST_LIB_VERSION "\(.*\)"/\1/p' "$prefix/include/boost/version.hpp" | tr _ .)
  cat > "$prefix/lib/cmake/Boost/BoostConfig.cmake" <<CFG
set(Boost_VERSION ${version})
get_filename_component(_boost_prefix "\${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)
set(Boost_INCLUDE_DIR "\${_boost_prefix}/include")
if(NOT TARGET Boost::headers)
  add_library(Boost::headers INTERFACE IMPORTED)
  set_target_properties(Boost::headers PROPERTIES INTERFACE_INCLUDE_DIRECTORIES "\${_boost_prefix}/include")
endif()
set(Boost_FOUND TRUE)
CFG
  cat > "$prefix/lib/cmake/Boost/BoostConfigVersion.cmake" <<CFG
set(PACKAGE_VERSION ${version})
if(PACKAGE_FIND_VERSION VERSION_GREATER PACKAGE_VERSION)
  set(PACKAGE_VERSION_COMPATIBLE FALSE)
else()
  set(PACKAGE_VERSION_COMPATIBLE TRUE)
endif()
CFG
fi

wallet="${WALLET:-0}"
wallet_flags=(-DENABLE_WALLET=OFF)
app=app
if [ "$wallet" = 1 ]; then
  app=wallet
  if [ ! -f "$prefix/lib/libsqlite3.a" ]; then
    [ -n "${SQLITE_SRC:-}" ] || { echo "Set SQLITE_SRC to the folder with sqlite3.c and sqlite3.h" >&2; exit 1; }
    mkdir -p "$prefix/include" "$prefix/lib"
    cc="$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang"
    "$cc" -O2 -fPIC -DSQLITE_THREADSAFE=1 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_DQS=0 \
      -DSQLITE_DEFAULT_MEMSTATUS=0 -DSQLITE_OMIT_DEPRECATED -c "$SQLITE_SRC/sqlite3.c" -o "$prefix/sqlite3.o"
    "$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-ar" rcs "$prefix/lib/libsqlite3.a" "$prefix/sqlite3.o"
    cp "$SQLITE_SRC/sqlite3.h" "$prefix/include/"
  fi
  wallet_flags=(-DENABLE_WALLET=ON -DBUILD_WALLET_TOOL=OFF -DENABLE_EXTERNAL_SIGNER=OFF
    -DSQLite3_INCLUDE_DIR="$prefix/include" -DSQLite3_LIBRARY="$prefix/lib/libsqlite3.a")
fi

cmake -S "$repo" -B "$build" \
  -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 -DANDROID_STL=c++_static \
  -DCMAKE_FIND_ROOT_PATH="$prefix" -DBoost_DIR="$prefix/lib/cmake/Boost" \
  -DCMAKE_BUILD_TYPE=Release -DREDUCE_EXPORTS=ON \
  -DBUILD_GUI=OFF "${wallet_flags[@]}" -DENABLE_IPC=OFF -DWITH_ZMQ=OFF -DWITH_USDT=OFF \
  -DBUILD_TESTS=OFF -DBUILD_BENCH=OFF -DBUILD_FUZZ_BINARY=OFF -DBUILD_KERNEL_LIB=OFF \
  -DBUILD_UTIL=OFF -DBUILD_TX=OFF -DBUILD_CLI=OFF -DBUILD_BITCOIN_BIN=OFF
cmake --build "$build" -j"$(nproc)" --target bitcoind

out="$here/$app/src/main/jniLibs/arm64-v8a"
mkdir -p "$out"
"$ndk"/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip -o "$out/libdabncoind.so" "$build/bin/dabncoind"
ls -l "$out/libdabncoind.so"
