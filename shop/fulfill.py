#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""DBNC Shop fulfillment: runs on GitHub with every explorer update (pages.yml).

Reads the shop's catalog (site/shop/catalog.json), scans new blocks on the running node for shop
orders (OP_RETURN "DBNS" ...), checks each payment to the shop address, and writes
site/shop/orders.json with a box per paid order that only the buyer's DBNC Shop app can open.

The shop's private key comes from the DBNC_SHOP_KEY environment variable (a GitHub secret) and is
never printed or written anywhere. Without it (or without a catalog) the script does nothing and
exits 0, so the explorer update never fails because of the shop.

    python3 shop/fulfill.py --datadir chain --catalog site/shop/catalog.json \\
        --out site/shop/orders.json --state chain/shop-state.json
"""

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbnc_shop_core as core  # noqa: E402

REORG_DEPTH = 6   # blocks re-checked every run in case the chain tip changed


class Node:
    def __init__(self, datadir: str, port: int):
        self.datadir, self.port = datadir, port

    def __call__(self, method, *params):
        with open(os.path.join(self.datadir, ".cookie"), encoding="utf8") as f:
            auth = f.read().strip()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/",
            data=json.dumps({"jsonrpc": "1.0", "id": "shop", "method": method, "params": list(params)}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Basic " + base64.b64encode(auth.encode()).decode()})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=60) as r:
                reply = json.loads(r.read(), parse_float=Decimal)
        except urllib.error.HTTPError as e:
            reply = json.loads(e.read(), parse_float=Decimal)
        if reply.get("error"):
            raise RuntimeError(f"{method}: {reply['error'].get('message')}")
        return reply["result"]


def write_json(path: str, data: dict):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def scan(node, cat: dict, state: dict, log=print) -> dict:
    """Bring state["orders"] up to the node's tip. Returns the state."""
    items = {i["id"]: i for i in cat["items"]}
    start_height = int(cat.get("start_height", 0))
    tip = node("getblockcount")
    orders = state.get("orders", {})
    done = state.get("scanned_to")
    if done is not None and state.get("scanned_hash") and done <= tip and \
            node("getblockhash", done) == state["scanned_hash"]:
        start = max(start_height, done - REORG_DEPTH + 1)
    else:
        if done is not None:
            log("Shop: the chain changed below the last scan; scanning again from the start.")
        start, orders = start_height, {}
    orders = {t: o for t, o in orders.items() if o["height"] < start}

    for height in range(start, tip + 1):
        block = node("getblock", node("getblockhash", height), 2)
        for tx in block["tx"]:
            order = None
            paid = 0
            for out in tx["vout"]:
                spk = out["scriptPubKey"]
                if spk.get("type") == "nulldata" and order is None:
                    data = core.op_return_data(spk.get("hex", ""))
                    if data:
                        order = core.parse_order_data(data)
                elif spk.get("address") == cat["address"]:
                    paid += int(Decimal(out["value"]) * core.COIN)
            if not order or paid == 0:      # not an order, or an order for some other shop
                continue
            item_id, buyer = order
            item = items.get(item_id)
            if item is None:
                status = "unknown item"
            elif paid < item["price_sats"]:
                status = "underpaid"
            else:
                status = "ready"
            orders[tx["txid"]] = {"item": item_id, "buyer": buyer.hex(), "height": height,
                                  "paid_sats": paid, "status": status}
            log(f"Shop: order {tx['txid'][:16]}… item {item_id} at block {height}: {status} "
                f"({core.sats_to_dbnc(paid)} DBNC)")
    state.update({"scanned_to": tip, "scanned_hash": node("getblockhash", tip), "orders": orders})
    return state


def publish(cat: dict, shop_priv, state: dict) -> dict:
    """orders.json: per order its status and, when paid, the buyer's box."""
    file_keys = {}
    for item in cat["items"]:
        try:
            file_keys[item["id"]] = core.unseal_file_key(shop_priv, item["file"]["sealed_key"], item["id"])
        except core.ShopError as e:
            print(f"Shop: item {item['id']} can't be unlocked: {e}")
    items = {i["id"]: i for i in cat["items"]}
    out = {}
    for txid, o in sorted(state["orders"].items()):
        entry = {"item": o["item"], "height": o["height"], "status": o["status"]}
        if o["status"] == "ready":
            if o["item"] in file_keys:
                f = items[o["item"]]["file"]
                entry["box"] = core.make_box(shop_priv, bytes.fromhex(o["buyer"]), txid, {
                    "item": o["item"], "file_key": file_keys[o["item"]].hex(), "sha256": f["sha256"]})
            else:
                entry["status"] = "item not available"
        out[txid] = entry
    return {"version": 1, "height": state["scanned_to"],
            "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "orders": out}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--datadir", required=True, help="node data folder (for .cookie)")
    ap.add_argument("--rpcport", type=int, default=24199)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--state", required=True)
    args = ap.parse_args()

    if not os.path.exists(args.catalog):
        print("Shop: no catalog yet; nothing to do.")
        return 0
    with open(args.catalog, encoding="utf8") as f:
        cat = core.load_catalog(f.read())
    key_hex = os.environ.get("DBNC_SHOP_KEY", "").strip()
    if not key_hex:
        print("Shop: the DBNC_SHOP_KEY secret isn't set; orders aren't being unlocked.")
        return 0
    shop_priv = core.private_key_from_hex(key_hex)
    if core.public_bytes(shop_priv).hex() != cat["pubkey"].lower():
        print("Shop: DBNC_SHOP_KEY doesn't belong to the catalog's shop key; nothing published.")
        return 0

    state = {}
    if os.path.exists(args.state):
        with open(args.state, encoding="utf8") as f:
            state = json.load(f)
        if state.get("pubkey") != cat["pubkey"] or state.get("address") != cat["address"]:
            state = {}
    state.update({"pubkey": cat["pubkey"], "address": cat["address"]})
    node = Node(args.datadir, args.rpcport)
    scan(node, cat, state)
    write_json(args.state, state)
    result = publish(cat, shop_priv, state)
    write_json(args.out, result)
    ready = sum(1 for o in result["orders"].values() if o["status"] == "ready")
    print(f"Shop: {len(result['orders'])} order(s), {ready} unlocked, scanned to block {result['height']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
