#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Dabn Coin (DBNC) proof-of-work helpers, shared by the mining gateway and the genesis tool.

The consensus rules these mirror live in src/pow_randomx.cpp:

  * The RandomX input ("hashing blob") of a header is 87 bytes:
      "DBNCPOW" | prev hash (32) | nonce (4, LE) | merkle root (32) | time (4) | bits (4) | version (4)
    The nonce sits at byte 39, which is where XMRig writes its nonce.
  * The RandomX key changes every 7 days of block time:
      key = SHA256("Dabn Coin DBNC RandomX epoch <time // 604800>")
  * The RandomX hash, read as a little-endian 256-bit number, must be <= the nBits target.

RandomX itself is used through ctypes, from librandomx.so (see mining/README.md for how to build it).
"""

import ctypes
import ctypes.util
import hashlib
import os
import struct
import threading

POW_BLOB_TAG = b"DBNCPOW"
POW_BLOB_NONCE_OFFSET = 39
POW_BLOB_SIZE = 87
RANDOMX_EPOCH_SECONDS = 7 * 24 * 60 * 60


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def sha256d(data: bytes) -> bytes:
    return sha256(sha256(data))


def randomx_epoch(ntime: int) -> int:
    return ntime // RANDOMX_EPOCH_SECONDS


def randomx_key(epoch: int) -> bytes:
    return sha256(f"Dabn Coin DBNC RandomX epoch {epoch}".encode())


def randomx_key_for_time(ntime: int) -> bytes:
    return randomx_key(randomx_epoch(ntime))


def pow_blob(version: int, prev_hash: bytes, merkle_root: bytes, ntime: int, nbits: int, nonce: int) -> bytes:
    """prev_hash and merkle_root are raw (internal byte order), as serialized in the header."""
    blob = (POW_BLOB_TAG + prev_hash + struct.pack("<I", nonce) + merkle_root +
            struct.pack("<IIi", ntime, nbits, version))
    assert len(blob) == POW_BLOB_SIZE
    return blob


def header_bytes(version: int, prev_hash: bytes, merkle_root: bytes, ntime: int, nbits: int, nonce: int) -> bytes:
    """The 80-byte Bitcoin-style header; its double SHA256 is the block hash (block ID)."""
    return struct.pack("<i", version) + prev_hash + merkle_root + struct.pack("<III", ntime, nbits, nonce)


def bits_to_target(nbits: int) -> int:
    exponent = nbits >> 24
    mantissa = nbits & 0x007fffff
    if exponent <= 3:
        return mantissa >> (8 * (3 - exponent))
    return mantissa << (8 * (exponent - 3))


def hash_to_int(h: bytes) -> int:
    return int.from_bytes(h, "little")


def target_to_difficulty(target: int) -> float:
    """Expected number of hashes to find a block (the same "difficulty" XMRig reports)."""
    return (1 << 256) / (target + 1)


# ---------------------------------------------------------------------------------------------
# RandomX through ctypes
# ---------------------------------------------------------------------------------------------

FLAG_DEFAULT = 0
FLAG_LARGE_PAGES = 1
FLAG_HARD_AES = 2
FLAG_FULL_MEM = 4
FLAG_JIT = 8
FLAG_SECURE = 16


def find_randomx_library(explicit=None):
    candidates = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("DBNC_RANDOMX_LIB"):
        candidates.append(os.environ["DBNC_RANDOMX_LIB"])
    here = os.path.dirname(os.path.abspath(__file__))
    candidates += [
        os.path.join(here, "librandomx.so"),
        os.path.join(here, "randomx-build", "librandomx.so"),
        os.path.join(here, "librandomx.dylib"),
        os.path.join(here, "randomx.dll"),
        os.path.join(here, "librandomx.dll"),
    ]
    found = ctypes.util.find_library("randomx")
    if found:
        candidates.append(found)
    for path in candidates:
        if path and (os.path.exists(path) or not os.path.dirname(path)):
            try:
                return ctypes.CDLL(path)
            except OSError:
                continue
    raise RuntimeError(
        "Could not load librandomx. Build it with:\n"
        "  cmake -S src/randomx -B mining/gateway/randomx-build -DBUILD_SHARED_LIBS=ON\n"
        "  cmake --build mining/gateway/randomx-build -j\n"
        "or point DBNC_RANDOMX_LIB at librandomx.so (randomx.dll on Windows)")


class RandomX:
    """Thread-safe RandomX hasher. Light mode uses 256 MiB; full (fast) mode about 2.3 GiB."""

    def __init__(self, lib_path=None, full_mem=False, init_threads=None):
        lib = find_randomx_library(lib_path)
        vp = ctypes.c_void_p
        lib.randomx_get_flags.restype = ctypes.c_int
        lib.randomx_alloc_cache.restype = vp
        lib.randomx_alloc_cache.argtypes = [ctypes.c_int]
        lib.randomx_init_cache.argtypes = [vp, ctypes.c_char_p, ctypes.c_size_t]
        lib.randomx_release_cache.argtypes = [vp]
        lib.randomx_alloc_dataset.restype = vp
        lib.randomx_alloc_dataset.argtypes = [ctypes.c_int]
        lib.randomx_dataset_item_count.restype = ctypes.c_ulong
        lib.randomx_init_dataset.argtypes = [vp, vp, ctypes.c_ulong, ctypes.c_ulong]
        lib.randomx_release_dataset.argtypes = [vp]
        lib.randomx_create_vm.restype = vp
        lib.randomx_create_vm.argtypes = [ctypes.c_int, vp, vp]
        lib.randomx_destroy_vm.argtypes = [vp]
        lib.randomx_calculate_hash.argtypes = [vp, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
        self.lib = lib
        self.flags = lib.randomx_get_flags()
        self.full_mem = full_mem
        self.init_threads = init_threads or os.cpu_count() or 1
        self.key = None
        self.cache = None
        self.dataset = None
        self.lock = threading.Lock()
        self.local = threading.local()
        self.generation = 0

    def _vm(self):
        vm_state = getattr(self.local, "vm", None)
        if vm_state and vm_state[0] == self.generation:
            return vm_state[1]
        if vm_state:
            self.lib.randomx_destroy_vm(vm_state[1])
        flags = self.flags | (FLAG_FULL_MEM if self.full_mem else 0)
        vm = self.lib.randomx_create_vm(flags, None if self.full_mem else self.cache, self.dataset)
        if not vm:
            raise MemoryError("randomx_create_vm failed")
        self.local.vm = (self.generation, vm)
        return vm

    def set_key(self, key: bytes):
        with self.lock:
            self._set_key_locked(key)

    def _set_key_locked(self, key: bytes):
        if key == self.key:
            return
        if self.cache is None:
            self.cache = self.lib.randomx_alloc_cache(self.flags)
            if not self.cache:
                raise MemoryError("randomx_alloc_cache failed")
        self.lib.randomx_init_cache(self.cache, key, len(key))
        if self.full_mem:
            if self.dataset is None:
                self.dataset = self.lib.randomx_alloc_dataset(self.flags)
                if not self.dataset:
                    raise MemoryError("randomx_alloc_dataset failed (needs about 2.3 GiB)")
            count = self.lib.randomx_dataset_item_count()
            step = count // self.init_threads
            workers = []
            for i in range(self.init_threads):
                start = i * step
                n = count - start if i == self.init_threads - 1 else step
                t = threading.Thread(target=self.lib.randomx_init_dataset, args=(self.dataset, self.cache, start, n))
                t.start()
                workers.append(t)
            for t in workers:
                t.join()
        self.key = key
        self.generation += 1

    def hash(self, key: bytes, data: bytes) -> bytes:
        out = ctypes.create_string_buffer(32)
        if self.full_mem:
            # Fast mode is for grinding one key from many threads; the key is set up front.
            if key != self.key:
                self.set_key(key)
            self.lib.randomx_calculate_hash(self._vm(), data, len(data), out)
        else:
            # Light-mode VMs share one cache, which a key change rebuilds; keep hashing serialized.
            with self.lock:
                self._set_key_locked(key)
                self.lib.randomx_calculate_hash(self._vm(), data, len(data), out)
        return out.raw
