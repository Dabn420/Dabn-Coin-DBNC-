#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Convert Bitcoin addresses and keys in test data to their Dabn Coin (DBNC) forms.

Bitcoin Core's tests use Bitcoin mainnet addresses (1..., 3..., bc1...), private keys
(5..., K..., L...) and testnet/regtest bech32 addresses (tb1..., bcrt1...). DBNC keeps the
same keys and scripts but encodes them with its own prefixes:

  mainnet base58   P2PKH 0 -> 90 ('d'), P2SH 5 -> 85 ('b'), private key 128 -> 218
  bech32 HRP       bc -> dbnc, tb -> tdbnc (testnet), bcrt -> rdbnc
  test networks    base58 prefixes (111, 196, 239) and extended keys are unchanged

Only strings that decode with a valid checksum are converted, so running this twice
changes nothing. Usage:

  contrib/dbnc/convert_vectors.py FILE [FILE ...]          rewrite files in place
  contrib/dbnc/convert_vectors.py --keep-tb FILE ...       leave tb1 addresses alone
  contrib/dbnc/convert_vectors.py --check STRING           print the converted string

Descriptor strings with a '#checksum' are given a new checksum when a key inside changes.
"""

import argparse
import hashlib
import re
import sys

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
BECH32_CONST = 1
BECH32M_CONST = 0x2bc830a3

BASE58_VERSION_MAP = {0: 90, 5: 85, 128: 218}
HRP_MAP = {"bc": "dbnc", "tb": "tdbnc", "bcrt": "rdbnc"}


def sha256d(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def b58decode_check(s):
    n = 0
    for c in s:
        if c not in B58_ALPHABET:
            return None
        n = n * 58 + B58_ALPHABET.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    raw = b"\x00" * pad + raw
    if len(raw) < 5 or sha256d(raw[:-4])[:4] != raw[-4:]:
        return None
    return raw[:-4]


def b58encode_check(payload):
    raw = payload + sha256d(payload)[:4]
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58_ALPHABET[r] + out
    pad = len(raw) - len(raw.lstrip(b"\x00"))
    return "1" * pad + out


def bech32_polymod(values):
    gen = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if ((top >> i) & 1) else 0
    return chk


def bech32_hrp_expand(hrp):
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def bech32_decode_any(s):
    """Return (hrp, data, const) for a string with a valid bech32/bech32m checksum, else None."""
    if s.lower() != s and s.upper() != s:
        return None
    s_low = s.lower()
    pos = s_low.rfind("1")
    if pos < 1 or pos + 7 > len(s_low):
        return None
    hrp, rest = s_low[:pos], s_low[pos + 1:]
    if any(c not in BECH32_CHARSET for c in rest):
        return None
    data = [BECH32_CHARSET.find(c) for c in rest]
    const = bech32_polymod(bech32_hrp_expand(hrp) + data)
    if const not in (BECH32_CONST, BECH32M_CONST):
        return None
    return hrp, data[:-6], const


def bech32_encode(hrp, data, const):
    values = bech32_hrp_expand(hrp) + data
    polymod = bech32_polymod(values + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(BECH32_CHARSET[d] for d in data + checksum)


def convert_base58(s):
    payload = b58decode_check(s)
    if payload is None or len(payload) not in (21, 33, 34):
        return s
    version = payload[0]
    if version not in BASE58_VERSION_MAP:
        return s
    if version == 128 and len(payload) not in (33, 34):
        return s
    if version in (0, 5) and len(payload) != 21:
        return s
    return b58encode_check(bytes([BASE58_VERSION_MAP[version]]) + payload[1:])


def convert_bech32(s, keep_tb=False):
    dec = bech32_decode_any(s)
    if dec is None:
        return s
    hrp, data, const = dec
    if hrp not in HRP_MAP or (keep_tb and hrp == "tb"):
        return s
    out = bech32_encode(HRP_MAP[hrp], data, const)
    return out.upper() if s.isupper() else out


# Base58 runs of 26 to 52 characters (addresses and WIF keys) and bech32 strings with a
# Bitcoin HRP. Extended keys (xpub/tpub...) are 111 characters and are left alone.
B58_RE = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])[1-9A-HJ-NP-Za-km-z]{26,52}(?![1-9A-HJ-NP-Za-km-z])")
BECH32_RE = re.compile(r"(?<![0-9A-Za-z])(?:bc|tb|bcrt|BC|TB|BCRT)1[0-9A-Za-z]{6,}(?![0-9A-Za-z])")


def convert_string(text, keep_tb=False):
    text = BECH32_RE.sub(lambda m: convert_bech32(m.group(0), keep_tb), text)
    return B58_RE.sub(lambda m: convert_base58(m.group(0)), text)


# Output descriptor checksums (BIP 380), as in src/script/descriptor.cpp.
INPUT_CHARSET = "0123456789()[],'/*abcdefgh@:$%{}IJKLMNOPQRSTUVWXYZ&+-.;<=>?!^_|~ijklmnopqrstuvwxyzABCDEFGH`#\"\\ "
CHECKSUM_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def descsum_polymod(symbols):
    chk = 1
    for value in symbols:
        top = chk >> 35
        chk = (chk & 0x7ffffffff) << 5 ^ value
        for i in range(5):
            chk ^= [0xf5dee51989, 0xa9fdca3312, 0x1bab10e32d, 0x3706b1677a, 0x644d626ffd][i] if ((top >> i) & 1) else 0
    return chk


def descsum_expand(s):
    groups = []
    symbols = []
    for c in s:
        if c not in INPUT_CHARSET:
            return None
        v = INPUT_CHARSET.find(c)
        symbols.append(v & 31)
        groups.append(v >> 5)
        if len(groups) == 3:
            symbols.append(groups[0] * 9 + groups[1] * 3 + groups[2])
            groups = []
    if len(groups) == 1:
        symbols.append(groups[0])
    elif len(groups) == 2:
        symbols.append(groups[0] * 3 + groups[1])
    return symbols


def descsum_create(s):
    symbols = descsum_expand(s) + [0, 0, 0, 0, 0, 0, 0, 0]
    checksum = descsum_polymod(symbols) ^ 1
    return s + "#" + "".join(CHECKSUM_CHARSET[(checksum >> (5 * (7 - i))) & 31] for i in range(8))


def descsum_ok(s):
    if "#" not in s:
        return False
    desc, _ = s.rsplit("#", 1)
    return descsum_expand(desc) is not None and descsum_create(desc) == s


# A descriptor with a checksum, as it appears inside a C++ or JSON string literal.
DESC_RE = re.compile(r"[A-Za-z0-9_()\[\],'/*@:$%{}&+\-.;<=>?!^|~`]+#[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{8}")


def convert_text(text, keep_tb=False):
    def fix_desc(m):
        whole = m.group(0)
        desc = whole[:-9]
        new_desc = convert_string(desc, keep_tb)
        if new_desc == desc or not descsum_ok(whole):
            return whole
        return descsum_create(new_desc)
    text = DESC_RE.sub(fix_desc, text)
    return convert_string(text, keep_tb)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep-tb", action="store_true", help="leave tb1 (testnet4/signet) addresses unchanged")
    parser.add_argument("--check", metavar="STRING", help="print the converted form of one string")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()
    if args.check is not None:
        print(convert_text(args.check, args.keep_tb))
        return
    for path in args.files:
        with open(path, encoding="utf8") as f:
            old = f.read()
        new = convert_text(old, args.keep_tb)
        if new != old:
            with open(path, "w", encoding="utf8") as f:
                f.write(new)
            print(f"converted {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
