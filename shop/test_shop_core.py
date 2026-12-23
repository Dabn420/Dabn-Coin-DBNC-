#!/usr/bin/env python3
"""Unit tests for dbnc_shop_core.py:  python3 -m unittest shop/test_shop_core.py"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbnc_shop_core as core  # noqa: E402


class ShopCoreTest(unittest.TestCase):
    def test_keys_round_trip(self):
        k = core.new_private_key()
        again = core.private_key_from_hex(core.private_key_hex(k))
        self.assertEqual(core.public_bytes(k), core.public_bytes(again))
        pub = core.public_bytes(k)
        self.assertEqual(len(pub), 33)
        core.public_key_from_bytes(pub)
        with self.assertRaises(core.ShopError):
            core.private_key_from_hex("00" * 32)
        with self.assertRaises(core.ShopError):
            core.private_key_from_hex("xyz")
        with self.assertRaises(core.ShopError):
            core.public_key_from_bytes(b"\x04" + bytes(32))

    def test_seal_and_unseal(self):
        shop = core.new_private_key()
        fk = os.urandom(32)
        sealed = core.seal_file_key(core.public_bytes(shop), fk, 7)
        self.assertEqual(core.unseal_file_key(shop, sealed, 7), fk)
        with self.assertRaises(core.ShopError):
            core.unseal_file_key(shop, sealed, 8)            # wrong item id
        with self.assertRaises(core.ShopError):
            core.unseal_file_key(core.new_private_key(), sealed, 7)   # wrong shop key

    def test_order_data(self):
        buyer = core.new_private_key()
        data = core.order_data(513, core.public_bytes(buyer))
        self.assertEqual(len(data), core.ORDER_LEN)
        self.assertEqual(core.parse_order_data(data), (513, core.public_bytes(buyer)))
        self.assertIsNone(core.parse_order_data(b"DBNS\x02" + data[5:]))
        self.assertIsNone(core.parse_order_data(data[:-1]))
        self.assertIsNone(core.parse_order_data(b"XXXX" + data[4:]))
        script = "6a" + f"{len(data):02x}" + data.hex()
        self.assertEqual(core.op_return_data(script), data)
        self.assertEqual(core.op_return_data("6a4c" + f"{len(data):02x}" + data.hex()), data)
        self.assertIsNone(core.op_return_data("6a05" + "00" * 4))
        self.assertIsNone(core.op_return_data("0014" + "00" * 20))
        with self.assertRaises(core.ShopError):
            core.order_data(0, core.public_bytes(buyer))

    def test_box(self):
        shop, buyer = core.new_private_key(), core.new_private_key()
        txid = os.urandom(32).hex()
        payload = {"item": 3, "file_key": os.urandom(32).hex(), "sha256": "ab" * 32}
        box = core.make_box(shop, core.public_bytes(buyer), txid, payload)
        self.assertEqual(box, core.make_box(shop, core.public_bytes(buyer), txid, payload))  # deterministic
        self.assertEqual(core.open_box(buyer, core.public_bytes(shop), txid, box), payload)
        with self.assertRaises(core.ShopError):
            core.open_box(core.new_private_key(), core.public_bytes(shop), txid, box)
        with self.assertRaises(core.ShopError):
            core.open_box(buyer, core.public_bytes(shop), os.urandom(32).hex(), box)
        other = dict(payload, sha256="cd" * 32)
        self.assertNotEqual(box[:24], core.make_box(shop, core.public_bytes(buyer), txid, other)[:24])

    def test_files(self):
        key = os.urandom(32)
        with tempfile.TemporaryDirectory() as d:
            for size in (0, 1, core.FILE_CHUNK - 1, core.FILE_CHUNK, core.FILE_CHUNK + 1, 3 * core.FILE_CHUNK + 5):
                src, enc, out = (os.path.join(d, n) for n in ("src", "enc", "out"))
                data = os.urandom(size)
                with open(src, "wb") as f:
                    f.write(data)
                info = core.encrypt_file(src, enc, key)
                self.assertEqual(info["size"], size)
                self.assertEqual(core.decrypt_file(enc, out, key, info["sha256"]), info["sha256"])
                with open(out, "rb") as f:
                    self.assertEqual(f.read(), data)
                with self.assertRaises(core.ShopError):
                    core.decrypt_file(enc, out + "2", os.urandom(32))
                self.assertFalse(os.path.exists(out + "2") or os.path.exists(out + "2.part"))
                if size > core.FILE_CHUNK:   # cut off the last chunk: must fail
                    with open(enc, "rb") as f:
                        blob = f.read()
                    cut = len(core.FILE_MAGIC) + 12 + core.FILE_CHUNK + core.TAG
                    with open(enc, "wb") as f:
                        f.write(blob[:cut])
                    with self.assertRaises(core.ShopError):
                        core.decrypt_file(enc, out + "3", key)

    def test_amounts_and_catalog(self):
        self.assertEqual(core.dbnc_to_sats("420"), 420 * core.COIN)
        self.assertEqual(core.dbnc_to_sats("0.00000001"), 1)
        self.assertEqual(core.sats_to_dbnc(4_200_000_000), "42")
        self.assertEqual(core.sats_to_dbnc(12_345), "0.00012345")
        for bad in ("0", "-1", "1.000000001", "abc"):
            with self.assertRaises(core.ShopError):
                core.dbnc_to_sats(bad)
        shop = core.new_private_key()
        cat = core.load_catalog('{"version":1,"address":"dbnc1q","pubkey":"%s","items":[{"id":1,"name":"A",'
                                '"price":"1.5","file":{"url":"f","name":"a.zip","size":1,"sha256":"x",'
                                '"sealed_key":"y"}}]}' % core.public_bytes(shop).hex())
        self.assertEqual(cat["items"][0]["price_sats"], 150_000_000)


if __name__ == "__main__":
    unittest.main()
