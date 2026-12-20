#!/usr/bin/env python3
"""Runs DBNC Wallet's steps (the same RPC calls, in the same order) against a local dabncoind.

  contrib/dbnc/wallet_flow_test.py build/bin/dabncoind "<xprv printed by the app's Seed code>" "<12 words>"

1. Main network, offline: create the wallet from the xprv, check that its first receiving address
   matches an independent BIP32/BIP84 derivation along m/84'/4200'/0'/0/0, and that the wallet
   loads again by itself after a restart.
2. Regtest: the same wallet (with the test-network key prefix), mine to it, preview a payment's fee,
   send, send everything, and restore from the same key with a rescan.
"""
import base64, hashlib, hmac, json, os, shutil, subprocess, sys, tempfile, time, urllib.request

DBNCD, XPRV, WORDS = sys.argv[1], sys.argv[2], sys.argv[3].split()
FEE_RATE = 2
ok_count = 0


def check(cond, what):
    global ok_count
    if not cond:
        raise SystemExit("FAILED: " + what)
    ok_count += 1
    print("  ok:", what)


# ---- independent BIP32 + bech32 -------------------------------------------------------------------
P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def add(a, b):
    if a is None: return b
    if b is None: return a
    if a[0] == b[0] and (a[1] + b[1]) % P == 0: return None
    lam = ((3 * a[0] * a[0]) * pow(2 * a[1], -1, P)) if a == b else ((b[1] - a[1]) * pow(b[0] - a[0], -1, P))
    x = (lam * lam - a[0] - b[0]) % P
    return x, (lam * (a[0] - x) - a[1]) % P


def mul(k, pt=G):
    r = None
    while k:
        if k & 1: r = add(r, pt)
        pt = add(pt, pt)
        k >>= 1
    return r


def pub(k):
    x, y = mul(k)
    return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")


B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58decode_check(s):
    n = 0
    for c in s: n = n * 58 + B58.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    raw = b"\0" * (len(s) - len(s.lstrip("1"))) + raw
    data, chk = raw[:-4], raw[-4:]
    assert hashlib.sha256(hashlib.sha256(data).digest()).digest()[:4] == chk
    return data


def b58encode_check(data):
    data += hashlib.sha256(hashlib.sha256(data).digest()).digest()[:4]
    n = int.from_bytes(data, "big")
    s = ""
    while n: n, r = divmod(n, 58); s = B58[r] + s
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + s


def child(k, c, i):
    data = (b"\0" + k.to_bytes(32, "big") if i >= 2**31 else pub(k)) + i.to_bytes(4, "big")
    I = hmac.new(c, data, hashlib.sha512).digest()
    return (int.from_bytes(I[:32], "big") + k) % N, I[32:]


def bech32_address(hrp, prog):
    CH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    def polymod(v):
        g = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]; c = 1
        for x in v:
            b = c >> 25; c = (c & 0x1ffffff) << 5 ^ x
            for i in range(5): c ^= g[i] if (b >> i) & 1 else 0
        return c
    acc = bits = 0; five = []
    for b in prog:
        acc = (acc << 8) | b; bits += 8
        while bits >= 5: bits -= 5; five.append((acc >> bits) & 31)
    if bits: five.append((acc << (5 - bits)) & 31)
    data = [0] + five
    hx = [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]
    pm = polymod(hx + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(CH[d] for d in data + [(pm >> 5 * (5 - i)) & 31 for i in range(6)])


def first_address(xprv, hrp):
    raw = b58decode_check(xprv)
    k, c = int.from_bytes(raw[46:78], "big"), raw[13:45]
    for i in (84 + 2**31, 4200 + 2**31, 0 + 2**31, 0, 0):
        k, c = child(k, c, i)
    h160 = hashlib.new("ripemd160", hashlib.sha256(pub(k)).digest()).digest()
    return bech32_address(hrp, h160)


def bip39_xprv(words):
    seed = hashlib.pbkdf2_hmac("sha512", " ".join(words).encode(), b"mnemonic", 2048)
    I = hmac.new(b"Bitcoin seed", seed, hashlib.sha512).digest()
    return b58encode_check(bytes.fromhex("0488ade4") + b"\0" * 9 + I[32:] + b"\0" + I[:32])


# ---- node helpers ---------------------------------------------------------------------------------
class Node:
    def __init__(self, chain, port):
        self.dir = tempfile.mkdtemp(prefix="dbnc-walletflow-")
        self.chain, self.port = chain, port
        self.proc = None

    def start(self):
        args = [DBNCD, "-datadir=" + self.dir, "-rpcport=%d" % self.port, "-listen=0", "-server=1",
                "-fallbackfee=0.00002", "-printtoconsole=0"]
        args += ["-regtest"] if self.chain == "regtest" else ["-connect=0", "-dnsseed=0"]
        self.proc = subprocess.Popen(args)
        for _ in range(120):
            try:
                self.rpc("getblockchaininfo"); return
            except Exception:
                time.sleep(0.5)
        raise SystemExit("node did not start")

    def stop(self):
        try: self.rpc("stop")
        except Exception: pass
        self.proc.wait(60)

    def rpc(self, method, params=None, wallet=None):
        sub = "regtest/" if self.chain == "regtest" else ""
        auth = open(os.path.join(self.dir, sub + ".cookie")).read().strip()
        req = urllib.request.Request("http://127.0.0.1:%d/%s" % (self.port, "wallet/" + wallet if wallet else ""),
                                     json.dumps({"jsonrpc": "1.0", "id": "t", "method": method,
                                                 "params": [] if params is None else params}).encode(),
                                     {"Authorization": "Basic " + base64.b64encode(auth.encode()).decode(),
                                      "Content-Type": "application/json"})
        try:
            reply = json.loads(urllib.request.urlopen(req, timeout=600).read())
        except urllib.error.HTTPError as e:
            reply = json.loads(e.read())
        if reply.get("error"):
            raise RuntimeError("%s: %s" % (method, reply["error"]))
        return reply["result"]


def create_wallet(node, name, xprv, restoring):
    """Engine.createWallet, step by step."""
    pw = base64.b64encode(os.urandom(32)).decode()
    node.rpc("createwallet", {"wallet_name": name, "blank": True, "passphrase": pw, "load_on_startup": True})
    node.rpc("walletpassphrase", [pw, 600], wallet=name)
    req = []
    base = xprv + "/84h/4200h/0h/"
    for i, d in enumerate(["wpkh(%s0/*)" % base, "wpkh(%s1/*)" % base]):
        chk = node.rpc("getdescriptorinfo", [d])["checksum"]
        req.append({"desc": d + "#" + chk, "active": True, "internal": i == 1, "timestamp": 0 if restoring else "now"})
    res = node.rpc("importdescriptors", [req], wallet=name)
    node.rpc("walletlock", wallet=name)
    return pw, res


def main():
    check(bip39_xprv(WORDS) == XPRV, "the app's master key matches an independent BIP39/BIP32 calculation")
    print("1. Main network (offline)")
    main_node = Node("main", 24298)
    main_node.start()
    try:
        _, res = create_wallet(main_node, "dbnc", XPRV, False)
        check(all(r["success"] for r in res), "importdescriptors accepted both descriptors")
        addr = main_node.rpc("getnewaddress", {"label": "", "address_type": "bech32"}, wallet="dbnc")
        expect = first_address(XPRV, "dbnc")
        print("     first address:", addr)
        check(addr == expect, "first address is m/84'/4200'/0'/0/0 (" + expect + ")")
        info = main_node.rpc("getwalletinfo", wallet="dbnc")
        check(info.get("unlocked_until") == 0, "wallet is encrypted and locked after setup")
        main_node.stop()
        main_node.start()
        check("dbnc" in main_node.rpc("listwallets"), "wallet loads again by itself after a restart")
        b = main_node.rpc("getbalances", wallet="dbnc")["mine"]
        check(b["trusted"] == 0, "getbalances works (empty wallet)")
    finally:
        main_node.stop()
        shutil.rmtree(main_node.dir, ignore_errors=True)

    print("2. Regtest: receive, send, send everything, restore")
    raw = b58decode_check(XPRV)
    tprv = b58encode_check(bytes.fromhex("04358394") + raw[4:])
    rt = Node("regtest", 24297)
    rt.start()
    try:
        pw, res = create_wallet(rt, "dbnc", tprv, False)
        check(all(r["success"] for r in res), "wallet created on regtest")
        addr = rt.rpc("getnewaddress", {"label": "", "address_type": "bech32"}, wallet="dbnc")
        check(addr.startswith("rdbnc1q"), "regtest address " + addr)
        rt.rpc("generatetoaddress", [101, addr])
        b = rt.rpc("getbalances", wallet="dbnc")["mine"]
        check(b["trusted"] > 0 and b["immature"] > 0, "mined coins show as trusted %s and immature %s" % (b["trusted"], b["immature"]))
        rt.rpc("createwallet", {"wallet_name": "other"})
        dest = rt.rpc("getnewaddress", wallet="other")
        check(rt.rpc("validateaddress", [dest])["isvalid"], "validateaddress")
        psbt = rt.rpc("walletcreatefundedpsbt", {"inputs": [], "outputs": [{dest: "1.5"}],
                                                 "options": {"fee_rate": FEE_RATE}}, wallet="dbnc")
        check(0 < psbt["fee"] < 0.0001, "fee preview works while locked: %.8f DBNC" % psbt["fee"])
        try:
            rt.rpc("sendtoaddress", {"address": dest, "amount": "1.5", "fee_rate": FEE_RATE}, wallet="dbnc")
            check(False, "sending is refused while the wallet is locked")
        except RuntimeError as e:
            check("walletpassphrase" in str(e) or "unlock" in str(e).lower(), "sending is refused while the wallet is locked")
        rt.rpc("walletpassphrase", [pw, 60], wallet="dbnc")
        txid = rt.rpc("sendtoaddress", {"address": dest, "amount": "1.5", "subtractfeefromamount": False,
                                        "fee_rate": FEE_RATE}, wallet="dbnc")
        rt.rpc("walletlock", wallet="dbnc")
        tx = rt.rpc("gettransaction", [txid], wallet="dbnc")
        check(abs(tx["fee"] + psbt["fee"]) < 1e-7, "the fee paid equals the previewed fee")
        rt.rpc("generatetoaddress", [1, dest])
        check(rt.rpc("getbalances", wallet="other")["mine"]["trusted"] == 1.5, "the other wallet received exactly 1.5")
        lt = rt.rpc("listtransactions", ["*", 100], wallet="dbnc")
        check(any(e["category"] == "send" and e["txid"] == txid for e in lt), "listtransactions shows the payment")

        trusted = rt.rpc("getbalances", wallet="dbnc")["mine"]["trusted"]
        amt = "%.8f" % trusted
        psbt = rt.rpc("walletcreatefundedpsbt", {"inputs": [], "outputs": [{dest: amt}],
                                                 "options": {"fee_rate": FEE_RATE, "subtractFeeFromOutputs": [0]}}, wallet="dbnc")
        rt.rpc("walletpassphrase", [pw, 60], wallet="dbnc")
        rt.rpc("sendtoaddress", {"address": dest, "amount": amt, "subtractfeefromamount": True, "fee_rate": FEE_RATE}, wallet="dbnc")
        rt.rpc("walletlock", wallet="dbnc")
        left = rt.rpc("getbalances", wallet="dbnc")["mine"]["trusted"]
        check(left == 0, "'All' sends the whole available balance (left: %s)" % left)
        rt.rpc("generatetoaddress", [1, dest])

        _, res = create_wallet(rt, "dbnc-2", tprv, True)
        check(all(r["success"] for r in res), "restore with rescan")
        a = rt.rpc("getbalances", wallet="dbnc")["mine"]
        r = rt.rpc("getbalances", wallet="dbnc-2")["mine"]
        n1 = len(rt.rpc("listtransactions", ["*", 1000], wallet="dbnc"))
        n2 = len(rt.rpc("listtransactions", ["*", 1000], wallet="dbnc-2"))
        check(a == r and n1 == n2, "restored wallet has the same balances and %d history entries" % n2)
    finally:
        rt.stop()
        shutil.rmtree(rt.dir, ignore_errors=True)
    print("All %d checks passed." % ok_count)


main()
