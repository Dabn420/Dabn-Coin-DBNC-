# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""DBNC Shop: the order format and the encryption shared by the DBNC Shop app, the seller tools
and the fulfillment step that runs on GitHub with the explorer update.

How a purchase works (no server, no accounts):

  1. Each shop item's file is encrypted with its own random file key. The file key is sealed to
     the shop's public key (only the shop's private key, kept as a GitHub secret, can open it).
     The encrypted file and the sealed key are public on the website (catalog.json).
  2. The buyer's DBNC Shop app makes a one-time key pair (e, E) and pays the item's price to the
     shop address in a transaction that also carries an OP_RETURN order:
         "DBNS" | version 0x01 | item id (2 bytes, big-endian) | E (33-byte compressed key)
  3. On GitHub, the fulfillment step finds the order in a block, checks the payment, opens the
     sealed file key and puts it in a "box" that only E's owner can open (ECDH shop key x E).
     The boxes are published in orders.json on the website.
  4. The app opens its box with e, downloads the encrypted file and decrypts it.

Everything uses secp256k1 ECDH, HKDF-SHA256 and AES-256-GCM from the "cryptography" package.
"""

import hashlib
import hmac
import json
import os
import re
import struct
from decimal import Decimal, InvalidOperation

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

COIN = 100_000_000
ORDER_MAGIC = b"DBNS"
ORDER_VERSION = 1
ORDER_LEN = 4 + 1 + 2 + 33
FILE_MAGIC = b"DBNCSHOP\x01"
FILE_CHUNK = 1 << 20          # 1 MiB of the original file per encrypted chunk
TAG = 16
CURVE = ec.SECP256K1()


class ShopError(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------------------------

def new_private_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(CURVE)


def private_key_hex(key: ec.EllipticCurvePrivateKey) -> str:
    return key.private_numbers().private_value.to_bytes(32, "big").hex()


def private_key_from_hex(text: str) -> ec.EllipticCurvePrivateKey:
    text = (text or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", text):
        raise ShopError("a shop private key is 64 hex characters")
    value = int(text, 16)
    try:
        return ec.derive_private_key(value, CURVE)
    except ValueError as e:
        raise ShopError(f"not a valid secp256k1 private key: {e}")


def public_bytes(key) -> bytes:
    pub = key.public_key() if isinstance(key, ec.EllipticCurvePrivateKey) else key
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.CompressedPoint)


def public_key_from_bytes(data: bytes) -> ec.EllipticCurvePublicKey:
    if len(data) != 33 or data[0] not in (2, 3):
        raise ShopError("a public key is 33 bytes starting with 02 or 03")
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(CURVE, data)
    except ValueError as e:
        raise ShopError(f"not a valid secp256k1 public key: {e}")


def _shared(priv: ec.EllipticCurvePrivateKey, pub: ec.EllipticCurvePublicKey) -> bytes:
    return priv.exchange(ec.ECDH(), pub)


def _hkdf(secret: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(secret)


# ---------------------------------------------------------------------------------------------
# Sealed file keys (seller -> shop key)
# ---------------------------------------------------------------------------------------------

def seal_file_key(shop_pub: bytes, file_key: bytes, item_id: int) -> str:
    """Seal an item's 32-byte file key so only the shop's private key can open it. Hex string."""
    if len(file_key) != 32:
        raise ShopError("file keys are 32 bytes")
    eph = new_private_key()
    eph_pub = public_bytes(eph)
    kek = _hkdf(_shared(eph, public_key_from_bytes(shop_pub)),
                b"DBNC-SHOP-1 seal" + eph_pub + struct.pack(">H", item_id))
    nonce = os.urandom(12)
    ct = AESGCM(kek).encrypt(nonce, file_key, b"item:%d" % item_id)
    return (eph_pub + nonce + ct).hex()


def unseal_file_key(shop_priv: ec.EllipticCurvePrivateKey, sealed_hex: str, item_id: int) -> bytes:
    try:
        raw = bytes.fromhex(sealed_hex)
    except (TypeError, ValueError):
        raise ShopError("sealed key is not hex")
    if len(raw) != 33 + 12 + 32 + TAG:
        raise ShopError("sealed key has the wrong length")
    eph_pub, nonce, ct = raw[:33], raw[33:45], raw[45:]
    kek = _hkdf(_shared(shop_priv, public_key_from_bytes(eph_pub)),
                b"DBNC-SHOP-1 seal" + eph_pub + struct.pack(">H", item_id))
    try:
        return AESGCM(kek).decrypt(nonce, ct, b"item:%d" % item_id)
    except Exception:
        raise ShopError(f"sealed key for item {item_id} doesn't open with this shop key")


# ---------------------------------------------------------------------------------------------
# Orders (buyer -> chain) and boxes (shop -> buyer)
# ---------------------------------------------------------------------------------------------

def order_data(item_id: int, buyer_pub: bytes) -> bytes:
    if not 0 < item_id < 65536:
        raise ShopError("item ids are 1-65535")
    if len(buyer_pub) != 33:
        raise ShopError("buyer key must be 33 bytes")
    return ORDER_MAGIC + bytes([ORDER_VERSION]) + struct.pack(">H", item_id) + buyer_pub


def parse_order_data(data: bytes):
    """(item_id, buyer_pub) for a DBNC Shop order, else None."""
    if len(data) != ORDER_LEN or not data.startswith(ORDER_MAGIC) or data[4] != ORDER_VERSION:
        return None
    item_id = struct.unpack(">H", data[5:7])[0]
    buyer_pub = data[7:]
    if item_id == 0 or buyer_pub[0] not in (2, 3):
        return None
    return item_id, buyer_pub


def op_return_data(script_hex: str):
    """The pushed bytes of an OP_RETURN script (hex), or None."""
    try:
        s = bytes.fromhex(script_hex)
    except (TypeError, ValueError):
        return None
    if len(s) < 2 or s[0] != 0x6a:
        return None
    op = s[1]
    if 1 <= op <= 75:
        data = s[2:2 + op]
        return data if len(data) == op and len(s) == 2 + op else None
    if op == 0x4c and len(s) >= 3:
        n = s[2]
        data = s[3:3 + n]
        return data if len(data) == n and len(s) == 3 + n else None
    return None


def _box_key(shared: bytes, txid: str) -> bytes:
    return _hkdf(shared, b"DBNC-SHOP-1 box" + bytes.fromhex(txid))


def make_box(shop_priv: ec.EllipticCurvePrivateKey, buyer_pub: bytes, txid: str, payload: dict) -> str:
    """Encrypt payload for the order's buyer. Deterministic: the same payload gives the same box."""
    key = _box_key(_shared(shop_priv, public_key_from_bytes(buyer_pub)), txid)
    plain = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    nonce = hmac.new(key, plain, hashlib.sha256).digest()[:12]
    return (nonce + AESGCM(key).encrypt(nonce, plain, bytes.fromhex(txid))).hex()


def open_box(buyer_priv: ec.EllipticCurvePrivateKey, shop_pub: bytes, txid: str, box_hex: str) -> dict:
    try:
        raw = bytes.fromhex(box_hex)
    except (TypeError, ValueError):
        raise ShopError("box is not hex")
    key = _box_key(_shared(buyer_priv, public_key_from_bytes(shop_pub)), txid)
    try:
        plain = AESGCM(key).decrypt(raw[:12], raw[12:], bytes.fromhex(txid))
    except Exception:
        raise ShopError("this order's box doesn't open with your purchase key")
    return json.loads(plain)


# ---------------------------------------------------------------------------------------------
# Item files: AES-256-GCM in 1 MiB chunks (the last chunk is marked, so cutting the file fails)
# ---------------------------------------------------------------------------------------------

def encrypt_file(src: str, dst: str, file_key: bytes, progress=None) -> dict:
    """Encrypt src into dst. Returns {"size", "sha256"} of the original file."""
    aes = AESGCM(file_key)
    base = os.urandom(8)
    total = os.path.getsize(src)
    sha = hashlib.sha256()
    done = 0
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(FILE_MAGIC + base + struct.pack(">I", FILE_CHUNK))
        index = 0
        chunk = fin.read(FILE_CHUNK)
        while True:
            nxt = fin.read(FILE_CHUNK) if len(chunk) == FILE_CHUNK else b""
            last = not nxt
            sha.update(chunk)
            fout.write(aes.encrypt(base + struct.pack(">I", index), chunk, b"\x01" if last else b"\x00"))
            done += len(chunk)
            if progress:
                progress(done, total)
            if last:
                break
            chunk, index = nxt, index + 1
    return {"size": total, "sha256": sha.hexdigest()}


def decrypt_file(src: str, dst: str, file_key: bytes, expect_sha256: str = "", progress=None) -> str:
    """Decrypt src into dst (written to dst + '.part' first). Returns the sha256 of the result."""
    aes = AESGCM(file_key)
    sha = hashlib.sha256()
    total = os.path.getsize(src)
    part = dst + ".part"
    try:
        with open(src, "rb") as fin, open(part, "wb") as fout:
            head = fin.read(len(FILE_MAGIC) + 12)
            if len(head) != len(FILE_MAGIC) + 12 or not head.startswith(FILE_MAGIC):
                raise ShopError("not a DBNC Shop file")
            base = head[len(FILE_MAGIC):len(FILE_MAGIC) + 8]
            size = struct.unpack(">I", head[-4:])[0] + TAG
            index = 0
            block = fin.read(size)
            while True:
                nxt = fin.read(size) if len(block) == size else b""
                last = not nxt
                try:
                    plain = aes.decrypt(base + struct.pack(">I", index), block, b"\x01" if last else b"\x00")
                except Exception:
                    raise ShopError("the file is damaged or the key is wrong")
                sha.update(plain)
                fout.write(plain)
                if progress:
                    progress(fin.tell(), total)
                if last:
                    break
                block, index = nxt, index + 1
        digest = sha.hexdigest()
        if expect_sha256 and digest != expect_sha256.lower():
            raise ShopError("the unlocked file doesn't match the shop's checksum")
        os.replace(part, dst)
        return digest
    finally:
        if os.path.exists(part):
            os.remove(part)


# ---------------------------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------------------------

def dbnc_to_sats(text) -> int:
    try:
        d = Decimal(str(text).strip())
    except (InvalidOperation, ValueError):
        raise ShopError(f"not an amount: {text!r}")
    if d <= 0 or d != d.quantize(Decimal("0.00000001")):
        raise ShopError(f"prices are positive with at most 8 decimals: {text!r}")
    return int(d * COIN)


def sats_to_dbnc(sats: int) -> str:
    s = f"{Decimal(sats) / COIN:.8f}".rstrip("0").rstrip(".")
    return s or "0"


def load_catalog(text: str) -> dict:
    cat = json.loads(text)
    if cat.get("version") != 1:
        raise ShopError("unknown catalog version")
    for key in ("address", "pubkey"):
        if not cat.get(key):
            raise ShopError(f"catalog has no {key}")
    public_key_from_bytes(bytes.fromhex(cat["pubkey"]))
    seen = set()
    for item in cat.setdefault("items", []):
        iid = item.get("id")
        if not isinstance(iid, int) or not 0 < iid < 65536 or iid in seen:
            raise ShopError(f"bad or repeated item id: {iid!r}")
        seen.add(iid)
        item["price_sats"] = dbnc_to_sats(item["price"])
        f = item.get("file") or {}
        for key in ("url", "name", "size", "sha256", "sealed_key"):
            if key not in f:
                raise ShopError(f"item {iid} file has no {key}")
    return cat


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    return s[:40] or "item"
