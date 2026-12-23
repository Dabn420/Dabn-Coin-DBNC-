#!/usr/bin/env python3
"""End-to-end test of DBNC Shop on regtest: shop setup, an item, purchases (plain, encrypted
wallet, underpaid, unknown item), fulfillment, unlocking, downloading, recovery.

    python3 shop/test_shop_e2e.py /path/to/dabncoind
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="dbnc-shop-e2e-"))
os.environ["HOME"] = str(TMP / "home")
os.environ["APPDATA"] = str(TMP / "appdata")
(TMP / "home").mkdir()
sys.path.insert(0, str(HERE))
import dbnc_shop as app          # noqa: E402
import dbnc_shop_core as core    # noqa: E402

DAEMON = sys.argv[1] if len(sys.argv) > 1 else shutil.which("dabncoind")
DATADIR = TMP / "node"
SHOPDIR = TMP / "site-shop"


def check(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        raise SystemExit(1)


def main():
    DATADIR.mkdir()
    SHOPDIR.mkdir()
    subprocess.run([DAEMON, "-regtest", f"-datadir={DATADIR}", "-daemon", "-listen=0", "-server=1",
                    "-rpcport=44199", "-fallbackfee=0.0001"], check=True)
    w = app.Wallet("regtest")
    w.datadir = DATADIR
    for _ in range(60):
        try:
            w.call("getblockcount")
            break
        except app.WalletError:
            time.sleep(0.5)
    try:
        run(w)
    finally:
        try:
            w.call("stop")
        except app.WalletError:
            pass
        time.sleep(2)
    print("ALL PASSED")


def fulfill(shop_priv_hex):
    env = dict(os.environ, DBNC_SHOP_KEY=shop_priv_hex)
    out = subprocess.run([sys.executable, str(HERE / "fulfill.py"), "--datadir", str(DATADIR / "regtest"),
                          "--rpcport", "44199", "--catalog", str(SHOPDIR / "catalog.json"),
                          "--out", str(SHOPDIR / "orders.json"), "--state", str(TMP / "shop-state.json")],
                         env=env, capture_output=True, text=True)
    print(out.stdout.strip())
    check(out.returncode == 0, "fulfill.py ran" + (": " + out.stderr if out.returncode else ""))
    check(shop_priv_hex not in out.stdout + out.stderr, "the shop key isn't printed")
    return json.loads((SHOPDIR / "orders.json").read_text())


def run(w):
    for name in ("shop", "buyer", "buyer2"):
        w.call("createwallet", [name])
    mine = lambda n, wallet="buyer": w.call("generatetoaddress", [n, w.call("getnewaddress", wallet=wallet)])  # noqa
    mine(110)
    w.call("sendtoaddress", [w.call("getnewaddress", wallet="buyer2"), 50], wallet="buyer")
    mine(1)

    # -- seller: shop key, address, one item (what the seller window does) ----------------------
    shop_key = core.new_private_key()
    shop_hex = core.private_key_hex(shop_key)
    address = w.call("getnewaddress", ["DBNC Shop", "bech32"], wallet="shop")
    cat = {"version": 1, "shop_name": "Test shop", "address": address, "pubkey": core.public_bytes(shop_key).hex(),
           "start_height": w.call("getblockcount"), "items": []}
    src = TMP / "Zero Wallpapers.zip"
    src.write_bytes(os.urandom(2_500_000))
    file_key = os.urandom(32)
    (SHOPDIR / "files").mkdir()
    info = core.encrypt_file(str(src), str(SHOPDIR / "files" / "1-zero.dbncshop"), file_key)
    cat["items"].append({"id": 1, "name": "Zero Wallpapers", "description": "Test item", "price": "42.5",
                         "file": {"url": "files/1-zero.dbncshop", "name": src.name, "size": info["size"],
                                  "sha256": info["sha256"],
                                  "sealed_key": core.seal_file_key(core.public_bytes(shop_key), file_key, 1)}})
    cat["items"].append({"id": 2, "name": "Secret test", "price": "1", "hidden": True,
                         "file": dict(cat["items"][0]["file"],
                                      sealed_key=core.seal_file_key(core.public_bytes(shop_key), file_key, 2))})
    (SHOPDIR / "catalog.json").write_text(json.dumps(cat, indent=1))

    # -- before any order, fulfillment publishes an empty list ----------------------------------
    orders = fulfill(shop_hex)
    check(orders["orders"] == {}, "no orders yet")

    # -- buyer ----------------------------------------------------------------------------------
    shop = app.Shop("regtest", str(SHOPDIR) + "/", show_hidden=False)
    shop.wallet = w
    shop.load()
    check([i["id"] for i in shop.items()] == [1], "hidden items stay hidden")
    wallets = {x["name"]: x for x in shop.wallets()}
    check(wallets["buyer"]["trusted"] > 42.5 * core.COIN, "buyer has DBNC")
    item = shop.items()[0]
    rec = shop.buy(item, "buyer")
    check(len(rec["txid"]) == 64, f"paid: {rec['txid']}")
    check(shop.status(rec) == "paid-waiting", "waits for a block")
    tx = w.call("gettransaction", [rec["txid"], True, True], wallet="buyer")
    outs = tx["decoded"]["vout"]
    check(any(o["scriptPubKey"].get("address") == address and abs(o["value"] - 42.5) < 1e-9 for o in outs),
          "42.5 DBNC went to the shop address")
    check(any(o["scriptPubKey"]["type"] == "nulldata" for o in outs), "the order is in an OP_RETURN")
    check(Path(os.environ["APPDATA"], "DBNC Shop", "purchases.json").exists(), "purchase saved")
    check(Path(os.environ["HOME"], "Documents", "DBNC Shop", "purchases backup.json").exists(), "backup saved")

    mine(1, "shop")
    check(shop.status(rec) == "confirmed", "confirmed, waiting for the shop update")

    # an underpaid order and an order for an item that doesn't exist (made by hand)
    buyer2 = core.new_private_key()
    under = w.call("send", {"outputs": [{address: 1}, {"data": core.order_data(1, core.public_bytes(buyer2)).hex()}],
                            "fee_rate": 2}, wallet="buyer2")["txid"]
    ghost = w.call("send", {"outputs": [{address: 5}, {"data": core.order_data(9, core.public_bytes(buyer2)).hex()}],
                            "fee_rate": 2}, wallet="buyer2")["txid"]
    # an encrypted wallet buying the hidden item
    w.call("encryptwallet", ["correct horse"], wallet="buyer2")
    shop2 = app.Shop("regtest", str(SHOPDIR) + "/", show_hidden=True)
    shop2.wallet = w
    shop2.load()
    hidden = [i for i in shop2.items() if i["id"] == 2][0]
    try:
        shop2.buy(hidden, "buyer2", "wrong")
        check(False, "a wrong passphrase must fail")
    except app.WalletError as e:
        check("passphrase" in str(e).lower(), f"wrong passphrase refused ({e})")
    check(not any(r["item"] == 2 for r in shop2.purchases.items), "failed purchase not kept")
    rec2 = shop2.buy(hidden, "buyer2", "correct horse")
    check(w.call("getwalletinfo", wallet="buyer2")["unlocked_until"] == 0, "wallet locked again after paying")
    mine(1, "shop")

    orders = fulfill(shop_hex)["orders"]
    check(orders[rec["txid"]]["status"] == "ready" and "box" in orders[rec["txid"]], "order 1 unlocked")
    check(orders[under]["status"] == "underpaid" and "box" not in orders[under], "underpaid order not unlocked")
    check(orders[ghost]["status"] == "unknown item", "unknown item order flagged")
    check(orders[rec2["txid"]]["status"] == "ready", "encrypted-wallet order unlocked")

    again = fulfill(shop_hex)["orders"]
    check(again == orders, "running again changes nothing (incremental scan, same boxes)")

    # wrong secret: nothing published
    env = dict(os.environ, DBNC_SHOP_KEY=core.private_key_hex(core.new_private_key()))
    out = subprocess.run([sys.executable, str(HERE / "fulfill.py"), "--datadir", str(DATADIR / "regtest"),
                          "--rpcport", "44199", "--catalog", str(SHOPDIR / "catalog.json"),
                          "--out", str(TMP / "wrong.json"), "--state", str(TMP / "wrong-state.json")],
                         env=env, capture_output=True, text=True)
    check(out.returncode == 0 and not (TMP / "wrong.json").exists(), "a wrong shop key publishes nothing")

    # -- unlock and download --------------------------------------------------------------------
    shop.load()
    check(shop.unlock(rec), "buyer opened the box")
    check(shop.status(rec) == "ready", "item is the buyer's")
    path = shop.fetch_item(item, rec)
    check(path.read_bytes() == src.read_bytes(), f"downloaded file matches ({path})")
    try:
        core.open_box(buyer2, bytes.fromhex(cat["pubkey"]), rec["txid"], orders[rec["txid"]]["box"])
        check(False, "someone else must not open the box")
    except core.ShopError:
        check(True, "someone else's key can't open the box")

    # -- a purchase whose txid wasn't saved is found again in the wallet ------------------------
    shop3 = app.Shop("regtest", str(SHOPDIR) + "/")
    shop3.wallet = w
    shop3.load()
    lost = next(r for r in shop3.purchases.items if r["txid"] == rec["txid"])
    lost.pop("file_key", None)
    lost["txid"] = None
    check(shop3.recover(lost) and lost["txid"] == rec["txid"], "lost txid recovered from the wallet")

    # -- the item is updated: the buyer gets the new key automatically --------------------------
    src.write_bytes(os.urandom(700_000))
    new_key = os.urandom(32)
    info = core.encrypt_file(str(src), str(SHOPDIR / "files" / "1-zero-v2.dbncshop"), new_key)
    cat["items"][0]["file"] = {"url": "files/1-zero-v2.dbncshop", "name": src.name, "size": info["size"],
                               "sha256": info["sha256"],
                               "sealed_key": core.seal_file_key(core.public_bytes(shop_key), new_key, 1)}
    (SHOPDIR / "catalog.json").write_text(json.dumps(cat, indent=1))
    fulfill(shop_hex)
    shop.load()
    path = shop.fetch_item(shop.items()[0], rec)
    check(path.read_bytes() == src.read_bytes(), "updated item downloads with its new key")


if __name__ == "__main__":
    main()
