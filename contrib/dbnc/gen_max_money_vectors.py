#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Print the MAX_MONEY transaction test vectors for Dabn Coin.

Bitcoin Core's src/test/data/tx_valid.json and tx_invalid.json test outputs of exactly
21,000,000 BTC (valid) and one satoshi more (invalid). DBNC's MAX_MONEY is 420,420,000 DBNC,
so those amounts are all valid here. This script builds the same four transactions at DBNC's
limit and signs them (a P2SH input whose redeem script is <pubkey> CHECKSIG), so the valid
ones pass every script check. Paste its output over the Bitcoin entries:

  contrib/dbnc/gen_max_money_vectors.py
"""

import hashlib
import json
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "../../test/functional"))

from test_framework.key import ECKey  # noqa: E402
from test_framework.messages import COutPoint, CTransaction, CTxIn, CTxOut  # noqa: E402
from test_framework.script import CScript, OP_1, OP_CHECKSIG, SIGHASH_ALL, LegacySignatureHash, hash160  # noqa: E402

COIN = 100_000_000
MAX_MONEY = 420_420_000 * COIN  # src/consensus/amount.h
PREVOUT_TXID = "0000000000000000000000000000000000000000000000000000000000000100"


def make_vector(amounts):
    key = ECKey()
    key.set(hashlib.sha256(f"Dabn Coin MAX_MONEY vector {amounts}".encode()).digest(), True)
    redeem = CScript([key.get_pubkey().get_bytes(), OP_CHECKSIG])
    tx = CTransaction()
    tx.version = 1
    tx.vin = [CTxIn(COutPoint(int(PREVOUT_TXID, 16), 0), b"", 0xffffffff)]
    tx.vout = [CTxOut(a, CScript([OP_1])) for a in amounts]
    sighash, err = LegacySignatureHash(redeem, tx, 0, SIGHASH_ALL)
    assert err is None
    sig = key.sign_ecdsa(sighash, low_s=True, rfc6979=True) + bytes([SIGHASH_ALL])
    tx.vin[0].scriptSig = CScript([sig, redeem])
    prevout = [[PREVOUT_TXID, 0, f"HASH160 0x14 0x{hash160(redeem).hex()} EQUAL"]]
    return prevout, tx.serialize().hex()


def main():
    cases = [
        ("tx_valid.json", "MAX_MONEY output", [MAX_MONEY], "NONE"),
        ("tx_valid.json", "MAX_MONEY output + 0 output", [MAX_MONEY, 0], "NONE"),
        ("tx_invalid.json", "MAX_MONEY + 1 output", [MAX_MONEY + 1], "BADTX"),
        ("tx_invalid.json", "MAX_MONEY output + 1 output", [MAX_MONEY, 1], "BADTX"),
    ]
    for filename, comment, amounts, flags in cases:
        prevout, txhex = make_vector(amounts)
        print(f"{filename}:")
        print(json.dumps([comment]) + ",")
        print("[" + json.dumps(prevout) + ",")
        print(f'"{txhex}", "{flags}"],')
        print()


if __name__ == "__main__":
    main()
