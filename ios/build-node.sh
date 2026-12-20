#!/usr/bin/env bash
# Builds the Dabn Coin node, with the wallet, as one static library for DBNC Wallet on iPhone.
#
#   ios/build-node.sh iphoneos          ->  ios/build/iphoneos/libdbncnode.a          (the phone)
#   ios/build-node.sh iphonesimulator   ->  ios/build/iphonesimulator/libdbncnode.a   (tests)
#
# Runs on a Mac with Xcode and CMake, and needs the Boost headers (brew install boost). The app
# calls dbnc_ios_node_main() (ios/include/dbncnode.h) on a thread, which runs the node exactly as
# dabncoind would run with the same arguments. The wallet uses the iPhone's own SQLite.
set -euo pipefail
sdk="${1:?usage: ios/build-node.sh iphoneos|iphonesimulator}"
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(dirname "$here")"
build="${BUILD_DIR:-$repo/build-ios-$sdk}"
prefix="$repo/build-ios-prefix"
out="$here/build/$sdk"
sysroot="$(xcrun --sdk "$sdk" --show-sdk-path)"

# Boost is used as headers only (the same trick as android/build-node.sh).
boost_src="${BOOST_INCLUDE:-$(brew --prefix boost)/include}"
if [ ! -f "$prefix/lib/cmake/Boost/BoostConfig.cmake" ]; then
  mkdir -p "$prefix/include" "$prefix/lib/cmake/Boost"
  cp -R "$boost_src/boost" "$prefix/include/"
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

launcher=()
if command -v ccache >/dev/null 2>&1; then
  launcher=(-DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache)
fi

cmake -S "$repo" -B "$build" "${launcher[@]}" \
  -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_SYSROOT="$sdk" -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=16.0 -DCMAKE_BUILD_TYPE=Release \
  -DBoost_DIR="$prefix/lib/cmake/Boost" \
  -DSQLite3_INCLUDE_DIR="$sysroot/usr/include" -DSQLite3_LIBRARY="$sysroot/usr/lib/libsqlite3.tbd" \
  -DDBNC_IOS_NODE=ON -DBUILD_DAEMON=OFF -DBUILD_GUI=OFF \
  -DENABLE_WALLET=ON -DBUILD_WALLET_TOOL=OFF -DENABLE_EXTERNAL_SIGNER=OFF \
  -DENABLE_IPC=OFF -DWITH_ZMQ=OFF -DWITH_USDT=OFF \
  -DBUILD_TESTS=OFF -DBUILD_BENCH=OFF -DBUILD_FUZZ_BINARY=OFF -DBUILD_KERNEL_LIB=OFF \
  -DBUILD_UTIL=OFF -DBUILD_TX=OFF -DBUILD_CLI=OFF -DBUILD_BITCOIN_BIN=OFF
# -k: on a failure, keep building the rest so one run shows every problem.
cmake --build "$build" --target dabncoin_ios_check -j"$(sysctl -n hw.ncpu)" -- -k

# One library for the app: the node and everything it uses.
mkdir -p "$out"
libs=$(find "$build" -name '*.a' ! -name 'libtest_util.a' ! -name 'libbitcoin_cli.a' | sort)
echo "Merging:"; echo "$libs" | sed 's/^/  /'
rm -f "$out/libdbncnode.a"
# shellcheck disable=SC2086
libtool -static -no_warning_for_no_symbols -o "$out/libdbncnode.a" $libs
ls -l "$out/libdbncnode.a"
# (No grep -q here: it would stop reading early and, with pipefail, fail the pipeline.)
if ! nm -gU "$out/libdbncnode.a" 2>/dev/null | grep " _dbnc_ios_node_main$" >/dev/null; then
  echo "dbnc_ios_node_main missing" >&2
  exit 1
fi
