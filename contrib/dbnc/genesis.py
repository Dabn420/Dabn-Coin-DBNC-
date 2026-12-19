#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Mine Dabn Coin genesis blocks with RandomX and write them into src/kernel/chainparams.cpp.

Usage (from the repository root):

    cmake -S src/randomx -B mining/gateway/randomx-build -DBUILD_SHARED_LIBS=ON
    cmake --build mining/gateway/randomx-build -j
    contrib/dbnc/genesis.py --write                      # mine main, test and regtest
    contrib/dbnc/genesis.py --network main --time 1800000000 \\
        --message "Your launch-day headline" --write    # re-mine mainnet before launch

The genesis message and time are read from chainparams.cpp unless given on the command line.
Mining mainnet/testnet genesis needs about 65,536 RandomX hashes: about a minute in fast mode.
"""

import argparse
import os
import re
import struct
import sys
import threading
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "mining", "gateway"))
import dbncpow  # noqa: E402

CHAINPARAMS = os.path.join(ROOT, "src", "kernel", "chainparams.cpp")
COIN = 100_000_000
BLOCK_REWARD = 420_000_000  # 4.2 DBNC (main and testnet)
NETWORKS = {
    # name: (constant prefix, nBits, genesis reward)
    "main": ("MAIN", 0x1f00ffff, BLOCK_REWARD),
    "test": ("TEST", 0x1f00ffff, BLOCK_REWARD),
    "regtest": ("REGTEST", 0x207fffff, 50 * COIN),  # regtest keeps Bitcoin's 50 for the inherited tests
}


def push_data(data: bytes) -> bytes:
    assert len(data) <= 75, "genesis message must be 75 bytes or less"
    return bytes([len(data)]) + data


def genesis_coinbase(message: str, reward: int) -> bytes:
    # scriptSig: <486604799> <4> <message>, as in Bitcoin's genesis block.
    script_sig = push_data(struct.pack("<I", 486604799)) + push_data(b"\x04") + push_data(message.encode())
    script_pubkey = b"\x6a"  # OP_RETURN: the genesis output can never be spent
    tx = struct.pack("<i", 1)
    tx += b"\x01" + b"\x00" * 32 + b"\xff\xff\xff\xff"
    tx += bytes([len(script_sig)]) + script_sig + b"\xff\xff\xff\xff"
    tx += b"\x01" + struct.pack("<q", reward) + bytes([len(script_pubkey)]) + script_pubkey
    tx += struct.pack("<I", 0)
    return tx


def read_constants():
    src = open(CHAINPARAMS, encoding="utf8").read()
    consts = {}
    for m in re.finditer(r'static constexpr [\w:<> *]+ (DBNC_\w+)\{([^}]*)\};', src):
        consts[m.group(1)] = m.group(2).strip().strip('"')
    return src, consts


def mine(network, message, ntime, hasher, threads):
    prefix, nbits, reward = NETWORKS[network]
    merkle = dbncpow.sha256d(genesis_coinbase(message, reward))
    prev = b"\x00" * 32
    target = dbncpow.bits_to_target(nbits)
    key = dbncpow.randomx_key_for_time(ntime)
    hasher.set_key(key)
    found = []
    counter = [0]
    stop = threading.Event()

    def worker(start):
        nonce = start
        while not stop.is_set() and nonce < 2**32:
            blob = dbncpow.pow_blob(1, prev, merkle, ntime, nbits, nonce)
            if dbncpow.hash_to_int(hasher.hash(key, blob)) <= target:
                found.append(nonce)
                stop.set()
                return
            counter[0] += 1
            nonce += threads

    started = time.time()
    workers = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(threads)]
    for w in workers:
        w.start()
    while not stop.is_set():
        stop.wait(10)
        if not stop.is_set():
            rate = counter[0] / max(time.time() - started, 1e-9)
            print(f"  {network}: {counter[0]} hashes, {rate:.0f} H/s", file=sys.stderr)
    for w in workers:
        w.join()
    nonce = min(found)
    block_hash = dbncpow.sha256d(dbncpow.header_bytes(1, prev, merkle, ntime, nbits, nonce))
    # Re-check the winning nonce on its own.
    assert dbncpow.hash_to_int(hasher.hash(key, dbncpow.pow_blob(1, prev, merkle, ntime, nbits, nonce))) <= target
    return {
        "prefix": prefix,
        "nonce": nonce,
        "hash": block_hash[::-1].hex(),
        "merkle": merkle[::-1].hex(),
        "seconds": time.time() - started,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--network", choices=["main", "test", "regtest", "all"], default="all")
    parser.add_argument("--time", type=int, help="genesis timestamp (applies to every network mined)")
    parser.add_argument("--message", help="genesis message (only with a single --network)")
    parser.add_argument("--threads", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--randomx-lib", help="path to librandomx.so")
    parser.add_argument("--light", action="store_true", help="use RandomX light mode (256 MiB, much slower)")
    parser.add_argument("--write", action="store_true", help="update src/kernel/chainparams.cpp")
    args = parser.parse_args()
    if args.message and args.network == "all":
        parser.error("--message needs a single --network")

    src, consts = read_constants()
    ntime = args.time if args.time is not None else int(consts["DBNC_GENESIS_TIME"])
    networks = ["main", "test", "regtest"] if args.network == "all" else [args.network]

    full = not args.light and any(n != "regtest" for n in networks)
    hasher = dbncpow.RandomX(args.randomx_lib, full_mem=full, init_threads=args.threads)
    results = []
    for net in networks:
        prefix = NETWORKS[net][0]
        message = args.message or consts[f"DBNC_{prefix}_GENESIS_MESSAGE"]
        print(f"Mining {net} genesis: time={ntime} message={message!r}", file=sys.stderr)
        r = mine(net, message, ntime, hasher, 1 if net == "regtest" else args.threads)
        r["message"] = message
        results.append(r)
        print(f"  nonce={r['nonce']} hash={r['hash']} merkle={r['merkle']} ({r['seconds']:.0f}s)", file=sys.stderr)

    for r in results:
        p = r["prefix"]
        print(f'static constexpr const char* DBNC_{p}_GENESIS_MESSAGE{{"{r["message"]}"}};')
        print(f'static constexpr uint32_t DBNC_{p}_GENESIS_NONCE{{{r["nonce"]}}};')
        print(f'static constexpr std::string_view DBNC_{p}_GENESIS_HASH{{"{r["hash"]}"}};')
        print(f'static constexpr std::string_view DBNC_{p}_GENESIS_MERKLE{{"{r["merkle"]}"}};')

    if args.write:
        if args.time is not None:
            if args.network != "all":
                print("warning: --time changes DBNC_GENESIS_TIME for every network; re-mine the others too",
                      file=sys.stderr)
            src = re.sub(r'(static constexpr uint32_t DBNC_GENESIS_TIME\{)\d+(\};)[^\n]*',
                         lambda m: f"{m.group(1)}{ntime}{m.group(2)}", src)
        for r in results:
            p = r["prefix"]
            for field, value in (("MESSAGE", f'"{r["message"]}"'), ("NONCE", str(r["nonce"])),
                                 ("HASH", f'"{r["hash"]}"'), ("MERKLE", f'"{r["merkle"]}"')):
                src, n = re.subn(rf'(DBNC_{p}_GENESIS_{field}\{{)[^}}]*(\}};)',
                                 lambda m: m.group(1) + value + m.group(2), src)
                assert n == 1, f"DBNC_{p}_GENESIS_{field} not found"
        with open(CHAINPARAMS, "w", encoding="utf8") as f:
            f.write(src)
        print(f"Updated {os.path.relpath(CHAINPARAMS, ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
