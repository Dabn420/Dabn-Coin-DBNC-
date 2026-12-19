#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Recompute the BIP324 packet test vectors in src/test/bip324_tests.cpp for a network magic.

BIP324 mixes the network magic into its key derivation (salt "bitcoin_v2_shared_secret" +
magic), so the session IDs, garbage terminators and ciphertexts in the BIP's test vectors only
hold for Bitcoin's mainnet magic f9beb4d9. This script keeps every input of the vectors (keys,
packet index, contents, AAD) and recomputes the outputs with the Python BIP324 implementation
in test/functional/test_framework.

  contrib/dbnc/gen_bip324_vectors.py --check f9beb4d9   reproduce the BIP's own outputs
  contrib/dbnc/gen_bip324_vectors.py dbe5c0b4           rewrite the outputs for DBNC mainnet

Two vectors encrypt 4 MB and 17 MB in pure Python and take a few minutes.
"""

import argparse
import os
import re
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "../../test/functional"))

from test_framework.crypto.bip324_cipher import FSChaCha20Poly1305  # noqa: E402
from test_framework.crypto.chacha20 import FSChaCha20  # noqa: E402
from test_framework.crypto.ellswift import ellswift_ecdh_xonly  # noqa: E402
from test_framework.crypto.hkdf import hkdf_sha256  # noqa: E402
from test_framework.key import TaggedHash  # noqa: E402

TEST_FILE = os.path.join(os.path.dirname(__file__), "../../src/test/bip324_tests.cpp")
CALL_RE = re.compile(r"TestBIP324PacketVector\(\s*(\d.*?)\);", re.S)


def compute(args, magic):
    idx, priv, ours, theirs, initiating, contents, multiply, aad, ignore = args[:9]
    priv, ours, theirs = bytes.fromhex(priv), bytes.fromhex(ours), bytes.fromhex(theirs)
    initiating, ignore = initiating == "true", ignore == "true"
    ecdh = ellswift_ecdh_xonly(theirs, priv)
    pair = ours + theirs if initiating else theirs + ours
    secret = TaggedHash("bip324_ellswift_xonly_ecdh", pair + ecdh)
    salt = b"bitcoin_v2_shared_secret" + magic
    keys = {name: hkdf_sha256(salt=salt, ikm=secret, info=name.encode(), length=32)
            for name in ("initiator_L", "initiator_P", "responder_L", "responder_P", "garbage_terminators", "session_id")}
    side = "initiator" if initiating else "responder"
    send_l, send_p = FSChaCha20(keys[side + "_L"]), FSChaCha20Poly1305(keys[side + "_P"])
    terms = keys["garbage_terminators"]
    send_garbage, recv_garbage = (terms[:16], terms[16:]) if initiating else (terms[16:], terms[:16])

    def encrypt(data, aad_bytes, ign):
        header = (ign << 7).to_bytes(1, "little")
        aead = send_p.encrypt(aad_bytes, header + data)
        return send_l.crypt(len(data).to_bytes(3, "little")) + aead

    for _ in range(int(idx)):
        encrypt(b"", b"", True)
    ciphertext = encrypt(bytes.fromhex(contents) * int(multiply), bytes.fromhex(aad), ignore)
    short = args[12] != ""
    return {
        "mid_send_garbage": send_garbage.hex(),
        "mid_recv_garbage": recv_garbage.hex(),
        "out_session_id": keys["session_id"].hex(),
        "out_ciphertext": ciphertext.hex() if short else "",
        "out_ciphertext_endswith": "" if short else ciphertext[-128:].hex(),
    }


OUT_FIELDS = ["mid_send_garbage", "mid_recv_garbage", "out_session_id", "out_ciphertext", "out_ciphertext_endswith"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("magic", help="network magic in hex, e.g. dbe5c0b4")
    parser.add_argument("--check", action="store_true", help="compare with the outputs in the file instead of rewriting it")
    args = parser.parse_args()
    magic = bytes.fromhex(args.magic)

    src = open(TEST_FILE, encoding="utf8").read()
    start = src.index("BOOST_AUTO_TEST_CASE(packet_test_vectors)")
    head, body = src[:start], src[start:]
    failures = 0

    def redo(m):
        nonlocal failures
        call_args = [a.strip().strip('"') for a in m.group(1).split(",")]
        out = compute(call_args, magic)
        new_args = call_args[:9] + [out[f] for f in OUT_FIELDS]
        if args.check:
            for f, old, new in zip(OUT_FIELDS, call_args[9:], new_args[9:]):
                if old != new:
                    failures += 1
                    print(f"vector idx={call_args[0]}: {f} differs", file=sys.stderr)
            return m.group(0)
        quoted = [a if i in (0, 4, 6, 8) else f'"{a}"' for i, a in enumerate(new_args)]
        print(f"vector idx={call_args[0]} done", file=sys.stderr)
        return "TestBIP324PacketVector(\n        " + ",\n        ".join(quoted) + ");"

    body = CALL_RE.sub(redo, body)
    if args.check:
        print("all outputs match" if failures == 0 else f"{failures} outputs differ")
        sys.exit(1 if failures else 0)
    with open(TEST_FILE, "w", encoding="utf8") as f:
        f.write(head + body)


if __name__ == "__main__":
    main()
