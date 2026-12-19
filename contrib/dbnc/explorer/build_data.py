#!/usr/bin/env python3
"""Builds the data for the Dabn Coin block explorer.

Reads every block from a running DBNC node over RPC and writes small JSON files that the static
explorer pages (site/explorer/) load:

    data/stats.json            chain summary, newest blocks, waiting transactions
    data/block/<height>.json   one block with its transactions
    data/hash/<xx>.json        block hash -> height, split by the first two hex digits
    data/tx/<txid>.json        one transaction (inputs, outputs, where each output was spent)
    data/addr/<address>.json   one address (balance, received, sent, its transactions)
    data/rich.json             addresses with the largest balances

Usage:
    build_data.py --datadir <node data folder> --out <site folder> [--network main|test|regtest]
                  [--rpcport N] [--rpcuser U --rpcpassword P]

Everything is rebuilt on each run, so a reorganised chain never leaves stale files behind
(the whole data folder is replaced at the end).
"""
import argparse
import base64
import json
import os
import shutil
import sys
import time
import urllib.request
from decimal import Decimal

COIN = Decimal("100000000")
NETWORKS = {  # name -> (RPC port, data subfolder)
    "main": (24199, ""),
    "test": (34199, "testnet"),
    "regtest": (44199, "regtest"),
}
RECENT_BLOCKS = 30
ADDR_TX_LIMIT = 1000  # newest transactions listed per address
RICH_LIST = 100


class RPC:
    def __init__(self, port, auth):
        self.url = f"http://127.0.0.1:{port}/"
        self.auth = "Basic " + base64.b64encode(auth.encode()).decode()
        self.n = 0

    def __call__(self, method, *params):
        self.n += 1
        body = json.dumps({"jsonrpc": "1.0", "id": self.n, "method": method, "params": list(params)}).encode()
        req = urllib.request.Request(self.url, body, {"Authorization": self.auth, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                reply = json.loads(r.read(), parse_float=Decimal)
        except urllib.error.HTTPError as e:
            reply = json.loads(e.read(), parse_float=Decimal)
        if reply.get("error"):
            raise RuntimeError(f"{method}: {reply['error']}")
        return reply["result"]


def sats(v):
    """Amount in DBNC (Decimal) -> whole satoshis (int)."""
    return int((Decimal(v) * COIN).to_integral_value())


def script_addr(spk):
    if "address" in spk:
        return spk["address"]
    return None


def script_kind(spk):
    t = spk.get("type", "")
    return {"nulldata": "data", "nonstandard": "nonstandard", "pubkey": "pubkey", "multisig": "multisig"}.get(t, t)


def wait_for_sync(rpc, seconds):
    """Waits until the node is up, has peers, and has every block its peers have told it about.
    Gives up quietly after `seconds` (the data is then built from whatever the node has)."""
    deadline = time.time() + seconds
    steady = 0
    while time.time() < deadline:
        try:
            chain = rpc("getblockchaininfo")
            peers = rpc("getpeerinfo")
        except Exception:  # noqa: BLE001  (still starting)
            time.sleep(2)
            continue
        best_peer = max([p.get("synced_headers", -1) for p in peers] + [p.get("startingheight", -1) for p in peers] + [-1])
        caught_up = peers and chain["blocks"] == chain["headers"] and chain["blocks"] >= best_peer
        print(f"sync: block {chain['blocks']}, headers {chain['headers']}, {len(peers)} peers, peers' best {best_peer}", flush=True)
        steady = steady + 1 if caught_up else 0
        if steady >= 3:
            return True
        time.sleep(5)
    print("sync: gave up waiting; building from what the node has", flush=True)
    return False


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--datadir", required=True)
    ap.add_argument("--out", required=True, help="site folder; data/ is written inside it")
    ap.add_argument("--network", default="main", choices=NETWORKS)
    ap.add_argument("--rpcport", type=int)
    ap.add_argument("--rpcuser")
    ap.add_argument("--rpcpassword")
    ap.add_argument("--wait-sync", type=int, default=0, metavar="SECONDS",
                    help="first wait (up to SECONDS) for the node to start, find peers and catch up")
    a = ap.parse_args()

    port, sub = NETWORKS[a.network]
    port = a.rpcport or port
    if a.rpcuser:
        auth = f"{a.rpcuser}:{a.rpcpassword}"
    else:
        cookie = os.path.join(a.datadir, sub, ".cookie")
        deadline = time.time() + max(a.wait_sync, 1)
        while not os.path.exists(cookie) and time.time() < deadline:
            time.sleep(1)
        with open(cookie, encoding="utf-8") as f:
            auth = f.read().strip()
    rpc = RPC(port, auth)
    if a.wait_sync:
        wait_for_sync(rpc, a.wait_sync)

    started = time.time()
    chain = rpc("getblockchaininfo")
    tip = chain["blocks"]
    net = rpc("getnetworkinfo")
    tmp = os.path.join(a.out, "data.new")
    shutil.rmtree(tmp, ignore_errors=True)

    spent_by = {}       # "txid:n" -> spending txid
    tx_height = {}      # txid -> height
    txs = {}            # txid -> tx record (written at the end, after spends are known)
    addrs = {}          # address -> {"recv": sats, "sent": sats, "txs": {txid: delta}, "mined": n}
    hashes = {}         # first two hex digits -> {hash: height}
    recent = []
    issued = 0          # coins created by block rewards (spendable ones)
    block_times = []

    def touch(addr):
        return addrs.setdefault(addr, {"recv": 0, "sent": 0, "txs": {}, "mined": 0})

    for h in range(tip + 1):
        bh = rpc("getblockhash", h)
        b = rpc("getblock", bh, 3)
        hashes.setdefault(bh[:2], {})[bh] = h
        block_times.append(b["time"])
        tx_list = []
        miner = None
        reward = 0
        fees = 0
        for i, t in enumerate(b["tx"]):
            txid = t["txid"]
            tx_height[txid] = h
            coinbase = "coinbase" in t["vin"][0]
            ins, outs = [], []
            in_total = 0
            deltas = {}
            if not coinbase:
                for vin in t["vin"]:
                    prev = vin.get("prevout", {})
                    addr = script_addr(prev.get("scriptPubKey", {}))
                    value = sats(prev.get("value", 0))
                    in_total += value
                    spent_by[f"{vin['txid']}:{vin['vout']}"] = txid
                    ins.append({"txid": vin["txid"], "n": vin["vout"], "addr": addr, "value": value})
                    if addr:
                        deltas[addr] = deltas.get(addr, 0) - value
            out_total = 0
            for o in t["vout"]:
                spk = o["scriptPubKey"]
                addr = script_addr(spk)
                value = sats(o["value"])
                out_total += value
                outs.append({"n": o["n"], "addr": addr, "kind": script_kind(spk), "value": value})
                if addr:
                    deltas[addr] = deltas.get(addr, 0) + value
                    if coinbase and miner is None and value > 0:
                        miner = addr
            fee = 0 if coinbase else in_total - out_total
            if coinbase:
                reward = out_total
            else:
                fees += fee
            for x in ins:
                if x["addr"]:
                    touch(x["addr"])["sent"] += x["value"]
            for x in outs:
                if x["addr"]:
                    touch(x["addr"])["recv"] += x["value"]
            for addr, d in deltas.items():
                rec = touch(addr)
                rec["txs"][txid] = rec["txs"].get(txid, 0) + d
            if coinbase and miner:
                touch(miner)["mined"] += 1
            txs[txid] = {"txid": txid, "height": h, "time": b["time"], "coinbase": coinbase,
                         "size": t["size"], "vsize": t["vsize"], "weight": t["weight"], "fee": fee,
                         "in": ins, "out": outs, "total": out_total}
            tx_list.append({"txid": txid, "coinbase": coinbase, "total": out_total, "fee": fee,
                            "nin": len(ins), "nout": len(outs)})
        if h > 0:  # new coins = block reward minus the fees it collected; the genesis reward can never be spent
            issued += reward - fees
        block = {"height": h, "hash": bh, "prev": b.get("previousblockhash"), "next": b.get("nextblockhash"),
                 "time": b["time"], "mediantime": b["mediantime"], "difficulty": float(b["difficulty"]),
                 "bits": b["bits"], "nonce": b["nonce"], "version": b["version"], "merkleroot": b["merkleroot"],
                 "size": b["size"], "weight": b["weight"], "ntx": b["nTx"], "reward": reward, "fees": fees,
                 "miner": miner, "confirmations": b["confirmations"], "txs": tx_list}
        write(os.path.join(tmp, "block", f"{h}.json"), block)
        if h > tip - RECENT_BLOCKS:
            recent.append({"height": h, "hash": bh, "time": b["time"], "ntx": b["nTx"], "size": b["size"],
                           "reward": reward, "miner": miner, "difficulty": float(b["difficulty"])})

    for txid, t in txs.items():
        for o in t["out"]:
            o["spent"] = spent_by.get(f"{txid}:{o['n']}")
        t["confirmations"] = tip - t["height"] + 1
        write(os.path.join(tmp, "tx", f"{txid}.json"), t)

    for prefix, table in hashes.items():
        write(os.path.join(tmp, "hash", f"{prefix}.json"), table)

    rich = []
    for addr, rec in addrs.items():
        listed = sorted(rec["txs"].items(), key=lambda kv: tx_height[kv[0]], reverse=True)
        balance = rec["recv"] - rec["sent"]
        write(os.path.join(tmp, "addr", f"{addr}.json"), {
            "address": addr, "balance": balance, "received": rec["recv"], "sent": rec["sent"],
            "ntx": len(listed), "mined": rec["mined"],
            "txs": [{"txid": t, "height": tx_height[t], "time": txs[t]["time"], "delta": d}
                    for t, d in listed[:ADDR_TX_LIMIT]],
        })
        rich.append((balance, addr, rec["mined"]))
    rich.sort(reverse=True)
    write(os.path.join(tmp, "rich.json"),
          [{"address": a_, "balance": b_, "mined": m_} for b_, a_, m_ in rich[:RICH_LIST] if b_ > 0])

    mempool = rpc("getrawmempool", True)
    pending = sorted(({"txid": k, "vsize": v["vsize"], "fee": sats(v["fees"]["base"]), "time": v["time"]}
                      for k, v in mempool.items()), key=lambda x: -x["time"])[:50]
    # average over the last 100 blocks, leaving out the genesis block (its date is set by hand)
    first = max(1, len(block_times) - 101)
    nspan = len(block_times) - 1 - first
    span = block_times[-1] - block_times[first] if nspan > 0 else 0
    try:
        hashps = float(rpc("getnetworkhashps", 30))
    except Exception:  # noqa: BLE001
        hashps = 0.0
    stats = {
        "network": chain["chain"], "height": tip, "hash": chain["bestblockhash"],
        "time": block_times[-1], "difficulty": float(chain["difficulty"]), "hashps": hashps,
        "avg_block_seconds": round(span / nspan, 1) if nspan else None,
        "supply": issued, "max_supply": 420_420_000 * 100_000_000, "reward": 420_000_000,
        "transactions": len(txs), "addresses": len(addrs),
        "node": net["subversion"], "peers": net["connections"],
        "mempool": {"count": len(mempool), "txs": pending},
        "recent": list(reversed(recent)),
        "updated": int(time.time()), "build_seconds": round(time.time() - started, 1),
    }
    write(os.path.join(tmp, "stats.json"), stats)

    final = os.path.join(a.out, "data")
    old = os.path.join(a.out, "data.old")
    shutil.rmtree(old, ignore_errors=True)
    if os.path.exists(final):
        os.rename(final, old)
    os.rename(tmp, final)
    shutil.rmtree(old, ignore_errors=True)
    print(f"explorer data: {tip + 1} blocks, {len(txs)} transactions, {len(addrs)} addresses "
          f"in {stats['build_seconds']} s ({rpc.n} RPC calls)")


if __name__ == "__main__":
    sys.exit(main())
