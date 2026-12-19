# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or https://opensource.org/license/mit/.

# RandomX (src/randomx) is Dabn Coin's proof-of-work algorithm. It is built as a
# static library; its own tests, benchmark and install rules are skipped.
function(add_randomx subdir)
  message("")
  message("Configuring RandomX subtree...")
  set(BUILD_SHARED_LIBS OFF)
  set(CMAKE_EXPORT_COMPILE_COMMANDS OFF)
  set(RANDOMX_EMBEDDED ON)
  # Portable build: hardware AES and the JIT are chosen at runtime by randomx_get_flags().
  set(ARCH "default")
  add_subdirectory(${subdir} EXCLUDE_FROM_ALL)
  target_include_directories(randomx INTERFACE
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/${subdir}/src>
  )
endfunction()
