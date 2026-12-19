#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Dabn Coin (DBNC) solo mining gateway for XMRig.

Run it next to a dabncoind node. Miners point stock XMRig at it with their own DBNC address
as the login; every job a miner gets pays the whole block reward (plus fees) straight to that
address, so whoever finds a block keeps all of it. The gateway never holds anyone's coins.

    xmrig -o <gateway-host>:3333 -u <your dbnc1... address> -p x -a rx/0

It also serves a live dashboard (default http://<gateway-host>:8420/).

Only the Python standard library is needed. If librandomx can be loaded (see mining/README.md),
shares are verified with RandomX; otherwise miners' hashes are trusted for statistics, and only
block candidates are checked (by the node itself).
"""

import argparse
import asyncio
import base64
import json
import logging
import os
import secrets
import struct
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbncpow  # noqa: E402

log = logging.getLogger("dbnc-gateway")

COIN = 100_000_000
BLOCK_REWARD = 420_000_000      # 4.2 DBNC per block on mainnet and testnet
REWARD_END_HEIGHT = 100_100_000  # first block without a reward: 420,420,000 DBNC in total
NETWORKS = {
    # name: (RPC port, datadir subfolder, (initial reward, halving interval, reward end height or 0))
    "main": (24199, "", (BLOCK_REWARD, REWARD_END_HEIGHT, REWARD_END_HEIGHT)),
    "test": (34199, "testnet", (BLOCK_REWARD, REWARD_END_HEIGHT, REWARD_END_HEIGHT)),
    "regtest": (44199, "regtest", (50 * COIN, 150, 0)),  # Bitcoin's regtest schedule, as in the node
}
COINBASE_TAG = b"/DBNC gateway/"
MAX_LINE = 64 * 1024
JOB_KEEP_SECONDS = 180
SHARE_WINDOW = 600  # seconds of shares used for hashrate estimates
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
WEB_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/coin.svg": ("coin.svg", "image/svg+xml"),
}


# ---------------------------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------------------------

def varint(n: int) -> bytes:
    if n < 0xfd:
        return bytes([n])
    if n <= 0xffff:
        return b"\xfd" + struct.pack("<H", n)
    if n <= 0xffffffff:
        return b"\xfe" + struct.pack("<I", n)
    return b"\xff" + struct.pack("<Q", n)


def push_data(data: bytes) -> bytes:
    assert len(data) <= 75
    return bytes([len(data)]) + data


def script_num(n: int) -> bytes:
    out = bytearray()
    while n:
        out.append(n & 0xff)
        n >>= 8
    if out and out[-1] & 0x80:
        out.append(0)
    return bytes(out)


def bip34_height(height: int) -> bytes:
    """Same encoding as CScript() << height, which BIP34 requires at the start of the coinbase."""
    if 1 <= height <= 16:
        return bytes([0x50 + height])
    return push_data(script_num(height))


def merkle_branch(txids):
    """Sibling hashes on the path from the coinbase (position 0) to the merkle root."""
    branch = []
    layer = [None] + list(txids)
    while len(layer) > 1:
        branch.append(layer[1])
        if len(layer) % 2:
            layer.append(layer[-1])
        layer = [None] + [dbncpow.sha256d(layer[i] + layer[i + 1]) for i in range(2, len(layer), 2)]
    return branch


def block_subsidy(height: int, schedule) -> int:
    """Same rule as GetBlockSubsidy() in src/validation.cpp."""
    reward, halving_interval, end_height = schedule
    if end_height and height >= end_height:
        return 0
    era = height // halving_interval
    return 0 if era >= 64 else reward >> era


def supply_at_height(height: int, schedule) -> int:
    """Coins created by blocks 1..height (the genesis output can't be spent)."""
    reward, halving_interval, end_height = schedule
    last = min(height, end_height - 1) if end_height else height
    total = 0
    for era in range(64):
        start, end = max(1, era * halving_interval), min(last, (era + 1) * halving_interval - 1)
        if start > end:
            break
        total += (end - start + 1) * (reward >> era)
    return total


def next_reward_change(height: int, schedule):
    """(height, new reward) of the next block whose reward differs from block height + 1's."""
    reward, halving_interval, end_height = schedule
    nxt = height + 1
    change = (nxt // halving_interval + 1) * halving_interval
    if end_height and nxt < end_height:
        change = min(change, end_height)
    elif end_height:
        return None
    return change, block_subsidy(change, schedule)


# ---------------------------------------------------------------------------------------------
# Node RPC
# ---------------------------------------------------------------------------------------------

class RPCError(Exception):
    pass


class NodeRPC:
    def __init__(self, url, user=None, password=None, cookie=None):
        self.url = url
        self.user, self.password, self.cookie = user, password, cookie
        self.counter = 0

    def _auth(self):
        if self.user is not None:
            creds = f"{self.user}:{self.password or ''}"
        else:
            try:
                with open(self.cookie, encoding="utf8") as f:
                    creds = f.read().strip()
            except OSError as e:
                raise RPCError(f"cannot read the node's cookie file {self.cookie} ({e.strerror}). Is dabncoind "
                               "running? Pass --datadir, or --rpc-user and --rpc-password") from e
        return "Basic " + base64.b64encode(creds.encode()).decode()

    def call(self, method, *params):
        self.counter += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.counter, "method": method, "params": list(params)}).encode()
        req = urllib.request.Request(self.url, data=body, headers={
            "Content-Type": "application/json", "Authorization": self._auth()})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                reply = json.load(resp)
        except urllib.error.HTTPError as e:
            try:
                reply = json.load(e)
            except Exception:
                raise RPCError(f"{method}: HTTP {e.code}") from e
        except (urllib.error.URLError, OSError) as e:
            raise RPCError(f"{method}: cannot reach node at {self.url}: {e}") from e
        if reply.get("error"):
            raise RPCError(f"{method}: {reply['error'].get('message', reply['error'])}")
        return reply.get("result")


# ---------------------------------------------------------------------------------------------
# Block templates and jobs
# ---------------------------------------------------------------------------------------------

class Template:
    def __init__(self, gbt):
        self.height = gbt["height"]
        self.prev_hash = bytes.fromhex(gbt["previousblockhash"])[::-1]
        self.prev_hash_hex = gbt["previousblockhash"]
        self.version = gbt["version"]
        self.bits = int(gbt["bits"], 16)
        self.target = int(gbt["target"], 16)
        self.mintime = gbt["mintime"]
        self.coinbase_value = gbt["coinbasevalue"]
        self.witness_commitment = bytes.fromhex(gbt.get("default_witness_commitment", ""))
        txs = gbt["transactions"]
        self.tx_count = len(txs)
        self.tx_data = b"".join(bytes.fromhex(t["data"]) for t in txs)
        self.branch = merkle_branch([bytes.fromhex(t["txid"])[::-1] for t in txs])
        self.fees = sum(t.get("fee", 0) for t in txs)
        self.created = time.time()


class Job:
    __slots__ = ("job_id", "template", "ntime", "merkle_root", "coinbase", "key", "blob",
                 "share_target", "difficulty", "created", "nonces")

    def __init__(self, template, script_pubkey, extranonce, difficulty):
        self.job_id = secrets.token_hex(8)
        self.template = template
        self.ntime = max(template.mintime, int(time.time()))
        script_sig = bip34_height(template.height) + push_data(extranonce) + push_data(COINBASE_TAG)
        outputs = [struct.pack("<q", template.coinbase_value) + varint(len(script_pubkey)) + script_pubkey]
        if template.witness_commitment:
            outputs.append(struct.pack("<q", 0) + varint(len(template.witness_commitment)) + template.witness_commitment)
        tx_in = b"\x00" * 32 + b"\xff\xff\xff\xff" + varint(len(script_sig)) + script_sig + b"\xff\xff\xff\xff"
        body = b"\x01" + tx_in + varint(len(outputs)) + b"".join(outputs)
        version, locktime = struct.pack("<i", 2), struct.pack("<I", 0)
        txid = dbncpow.sha256d(version + body + locktime)
        if template.witness_commitment:
            # The witness reserved value (32 zero bytes) goes with the witness commitment.
            self.coinbase = version + b"\x00\x01" + body + b"\x01\x20" + b"\x00" * 32 + locktime
        else:
            self.coinbase = version + body + locktime
        root = txid
        for sibling in template.branch:
            root = dbncpow.sha256d(root + sibling)
        self.merkle_root = root
        self.key = dbncpow.randomx_key_for_time(self.ntime)
        self.blob = dbncpow.pow_blob(template.version, template.prev_hash, root, self.ntime, template.bits, 0)
        # Never ask for shares harder than a block, or block-solving hashes would be withheld.
        block_target64 = template.target >> 192
        share_target64 = max((1 << 64) // max(int(difficulty), 1), block_target64 + 1)
        self.share_target = min(share_target64, (1 << 64) - 1)
        self.difficulty = (1 << 64) / self.share_target
        self.created = time.time()
        self.nonces = set()

    def header(self, nonce):
        t = self.template
        return dbncpow.header_bytes(t.version, t.prev_hash, self.merkle_root, self.ntime, t.bits, nonce)

    def block_hex(self, nonce):
        t = self.template
        return (self.header(nonce) + varint(1 + t.tx_count) + self.coinbase + t.tx_data).hex()

    def to_stratum(self):
        return {
            "blob": self.blob.hex(),
            "job_id": self.job_id,
            "target": struct.pack("<Q", self.share_target).hex(),
            "algo": "rx/0",
            "height": self.template.height,
            "seed_hash": self.key.hex(),
        }


# ---------------------------------------------------------------------------------------------
# Miner sessions
# ---------------------------------------------------------------------------------------------

class Session:
    counter = 0

    def __init__(self, gateway, reader, writer):
        Session.counter += 1
        self.number = Session.counter
        self.gateway = gateway
        self.reader, self.writer = reader, writer
        self.peer = writer.get_extra_info("peername")
        self.session_id = secrets.token_hex(8)
        self.address = None
        self.worker = "default"
        self.script_pubkey = None
        self.difficulty = gateway.args.start_diff
        self.fixed_diff = False
        self.jobs = {}
        self.job_counter = 0
        self.share_times = deque(maxlen=24)
        self.last_retarget = time.time()
        self.connected = time.time()
        self.last_share = None
        self.accepted = 0
        self.rejected = 0
        self.blocks = 0
        self.share_log = deque()  # (time, difficulty) of accepted shares

    # -- I/O ----------------------------------------------------------------------------------
    async def send(self, msg):
        try:
            self.writer.write((json.dumps(msg) + "\n").encode())
            await self.writer.drain()
        except (ConnectionError, OSError):
            pass

    async def reply(self, msg_id, result=None, error=None):
        await self.send({"id": msg_id, "jsonrpc": "2.0",
                         "error": {"code": -1, "message": error} if error else None, "result": result})

    async def run(self):
        try:
            while True:
                line = await asyncio.wait_for(self.reader.readline(), timeout=self.gateway.args.idle_timeout)
                if not line:
                    break
                if len(line) > MAX_LINE:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    break
                await self.handle(msg)
        except (asyncio.TimeoutError, ConnectionError, OSError, ValueError):
            pass
        finally:
            self.gateway.sessions.discard(self)
            if self.address:
                log.info("miner disconnected: %s/%s", self.address, self.worker)
            try:
                self.writer.close()
            except Exception:
                pass

    # -- stratum ------------------------------------------------------------------------------
    async def handle(self, msg):
        method, params, msg_id = msg.get("method"), msg.get("params") or {}, msg.get("id")
        if method == "login":
            await self.login(msg_id, params)
        elif method == "submit":
            await self.submit(msg_id, params)
        elif method == "keepalived":
            await self.reply(msg_id, {"status": "KEEPALIVED"})
        elif method == "getjob":
            job = self.new_job()
            await self.reply(msg_id, job.to_stratum() if job else None, None if job else "No work yet")
        else:
            await self.reply(msg_id, error=f"Unknown method {method}")

    async def login(self, msg_id, params):
        login = str(params.get("login", "")).strip()
        if "+" in login:
            login, diff = login.split("+", 1)
            if diff.isdigit() and int(diff) > 0:
                self.difficulty, self.fixed_diff = int(diff), True
        address, _, worker = login.partition(".")
        worker = worker or str(params.get("rigid") or params.get("pass") or "default")
        info = await self.gateway.validate_address(address)
        if not info:
            await self.reply(msg_id, error="Login must be your DBNC address (dbnc1...), optionally followed by .workername")
            return
        self.address, self.script_pubkey = address, info
        self.worker = "".join(c for c in worker if c.isalnum() or c in "-_")[:32] or "default"
        job = self.new_job()
        if job is None:
            await self.reply(msg_id, error="Gateway has no block template yet; is the node synced?")
            return
        log.info("miner connected: %s/%s from %s (%s)", self.address, self.worker,
                 self.peer[0] if self.peer else "?", params.get("agent", "unknown agent"))
        await self.reply(msg_id, {"id": self.session_id, "job": job.to_stratum(),
                                  "extensions": ["algo", "keepalive"], "status": "OK"})

    def new_job(self):
        template = self.gateway.template
        if template is None or self.script_pubkey is None:
            return None
        self.job_counter += 1
        extranonce = struct.pack("<II", self.number, self.job_counter)
        job = Job(template, self.script_pubkey, extranonce, self.difficulty)
        self.jobs[job.job_id] = job
        cutoff = time.time() - JOB_KEEP_SECONDS
        for jid in [j for j, old in self.jobs.items() if old.created < cutoff and j != job.job_id]:
            del self.jobs[jid]
        return job

    async def push_job(self):
        job = self.new_job()
        if job:
            await self.send({"jsonrpc": "2.0", "method": "job", "params": job.to_stratum()})

    async def submit(self, msg_id, params):
        if params.get("id") != self.session_id or self.address is None:
            await self.reply(msg_id, error="Unauthenticated")
            return
        job = self.jobs.get(params.get("job_id"))
        if job is None:
            self.rejected += 1
            await self.reply(msg_id, error="Block expired")
            return
        try:
            nonce_bytes = bytes.fromhex(params.get("nonce", ""))
            result = bytes.fromhex(params.get("result", ""))
            assert len(nonce_bytes) == 4 and len(result) == 32
        except (ValueError, AssertionError):
            self.rejected += 1
            await self.reply(msg_id, error="Malformed share")
            return
        nonce = struct.unpack("<I", nonce_bytes)[0]
        if nonce in job.nonces:
            self.rejected += 1
            await self.reply(msg_id, error="Duplicate share")
            return
        job.nonces.add(nonce)

        blob = job.blob[:dbncpow.POW_BLOB_NONCE_OFFSET] + nonce_bytes + job.blob[dbncpow.POW_BLOB_NONCE_OFFSET + 4:]
        if self.gateway.randomx is not None:
            actual = await self.gateway.loop.run_in_executor(self.gateway.rx_executor, self.gateway.randomx.hash, job.key, blob)
            if actual != result:
                self.rejected += 1
                log.warning("invalid share from %s/%s", self.address, self.worker)
                await self.reply(msg_id, error="Invalid result")
                return
        if int.from_bytes(result[24:], "little") >= job.share_target:
            self.rejected += 1
            await self.reply(msg_id, error="Low difficulty share")
            return

        now = time.time()
        self.accepted += 1
        self.last_share = now
        self.share_times.append(now)
        self.share_log.append((now, job.difficulty))
        while self.share_log and self.share_log[0][0] < now - SHARE_WINDOW:
            self.share_log.popleft()
        await self.reply(msg_id, {"status": "OK"})

        if dbncpow.hash_to_int(result) <= job.template.target:
            await self.gateway.submit_block(self, job, nonce)
        await self.maybe_retarget()

    # -- variable difficulty ------------------------------------------------------------------
    async def maybe_retarget(self, idle=False):
        if self.fixed_diff:
            return
        now = time.time()
        target = self.gateway.args.share_time
        if idle:
            since = now - (self.last_share or self.connected)
            if since < 4 * target or now - self.last_retarget < 2 * target:
                return
            new_diff = self.difficulty / 2
        else:
            if len(self.share_times) < 6 or now - self.last_retarget < 2 * target:
                return
            avg = (self.share_times[-1] - self.share_times[0]) / (len(self.share_times) - 1)
            new_diff = self.difficulty * target / max(avg, 0.1)
            if 0.75 < new_diff / self.difficulty < 1.33:
                return
        self.difficulty = max(self.gateway.args.min_diff, min(new_diff, self.difficulty * 8))
        self.last_retarget = now
        self.share_times.clear()
        await self.push_job()

    def hashrate(self):
        now = time.time()
        while self.share_log and self.share_log[0][0] < now - SHARE_WINDOW:
            self.share_log.popleft()
        window = min(SHARE_WINDOW, max(now - self.connected, 30))
        return sum(d for _, d in self.share_log) / window


# ---------------------------------------------------------------------------------------------
# Gateway
# ---------------------------------------------------------------------------------------------

class Gateway:
    def __init__(self, args):
        self.args = args
        self.rpc = NodeRPC(args.rpc_url, args.rpc_user, args.rpc_password, args.rpc_cookie)
        self.sessions = set()
        self.template = None
        self.tip = None
        self.addresses = {}
        self.mining_info = {}
        self.blocks = []        # the latest 200 blocks found through this gateway
        self.found_total = 0    # every block ever found through it, and their rewards
        self.reward_total = 0.0
        self.started = time.time()
        self.loop = None
        self.randomx = None
        # RandomX hashing gets its own thread so it never holds up calls to the node.
        self.rx_executor = ThreadPoolExecutor(max_workers=1)
        self.state_file = args.state_file
        if self.state_file and os.path.exists(self.state_file):
            try:
                with open(self.state_file, encoding="utf8") as f:
                    state = json.load(f)
                self.blocks = state.get("blocks", [])
                self.found_total = int(state.get("found", len(self.blocks)))
                self.reward_total = float(state.get("rewards", sum(b.get("reward", 0) for b in self.blocks)))
            except (OSError, ValueError):
                log.warning("could not read %s", self.state_file)
        if not args.no_verify:
            try:
                self.randomx = dbncpow.RandomX(args.randomx_lib)
                log.info("verifying shares with RandomX (light mode)")
            except (RuntimeError, OSError) as e:
                log.warning("RandomX library not loaded, shares are not verified: %s", str(e).splitlines()[0])

    async def call(self, method, *params):
        return await self.loop.run_in_executor(None, self.rpc.call, method, *params)

    async def validate_address(self, address):
        if not address:
            return None
        if address in self.addresses:
            return self.addresses[address]
        try:
            info = await self.call("validateaddress", address)
        except RPCError as e:
            log.warning("validateaddress failed: %s", e)
            return None
        spk = bytes.fromhex(info["scriptPubKey"]) if info.get("isvalid") else None
        if spk:
            self.addresses[address] = spk
        return spk

    async def refresh_template(self, reason):
        try:
            gbt = await self.call("getblocktemplate", {"rules": ["segwit"]})
        except RPCError as e:
            log.warning("getblocktemplate: %s", e)
            return
        new_tip = gbt["previousblockhash"] != (self.template.prev_hash_hex if self.template else None)
        self.template = Template(gbt)
        self.tip = gbt["previousblockhash"]
        if new_tip:
            log.info("new block template: height %d, %d transactions (%s)", self.template.height,
                     self.template.tx_count, reason)
        await asyncio.gather(*(s.push_job() for s in list(self.sessions) if s.address))

    async def template_loop(self):
        last_refresh = 0
        while True:
            try:
                best = await self.call("getbestblockhash")
                if best != self.tip or time.time() - last_refresh > self.args.refresh:
                    await self.refresh_template("new block" if best != self.tip else "refresh")
                    last_refresh = time.time()
            except RPCError as e:
                log.warning("%s", e)
                await asyncio.sleep(5)
            await asyncio.sleep(1)

    async def info_loop(self):
        while True:
            try:
                self.mining_info = await self.call("getmininginfo")
            except RPCError:
                pass
            for s in list(self.sessions):
                if s.address:
                    await s.maybe_retarget(idle=True)
            await asyncio.sleep(10)

    async def submit_block(self, session, job, nonce):
        block_hash = dbncpow.sha256d(job.header(nonce))[::-1].hex()
        height = job.template.height
        log.info("block candidate at height %d from %s/%s: %s", height, session.address, session.worker, block_hash)
        try:
            result = await self.call("submitblock", job.block_hex(nonce))
        except RPCError as e:
            result = str(e)
        if result in (None, "duplicate", "inconclusive"):
            session.blocks += 1
            reward = job.template.coinbase_value / COIN
            log.info("BLOCK FOUND at height %d by %s/%s: %s (%.8f DBNC)", height, session.address, session.worker,
                     block_hash, reward)
            self.blocks.insert(0, {"height": height, "hash": block_hash, "address": session.address,
                                   "worker": session.worker, "time": int(time.time()), "reward": reward})
            del self.blocks[200:]
            self.found_total += 1
            self.reward_total += reward
            self.save_state()
        else:
            log.warning("block at height %d rejected by node: %s", height, result)
        await self.refresh_template("block submitted")

    def save_state(self):
        if not self.state_file:
            return
        tmp = self.state_file + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            json.dump({"found": self.found_total, "rewards": round(self.reward_total, 8), "blocks": self.blocks}, f)
        os.replace(tmp, self.state_file)

    # -- dashboard ----------------------------------------------------------------------------
    def stats(self):
        schedule = NETWORKS[self.args.network][2]
        info = self.mining_info or {}
        height = info.get("blocks", self.template.height - 1 if self.template else 0)
        miners = {}
        for s in self.sessions:
            if not s.address:
                continue
            m = miners.setdefault(s.address, {"address": s.address, "workers": [], "hashrate": 0.0,
                                              "accepted": 0, "rejected": 0, "blocks": 0, "last_share": None})
            hr = s.hashrate()
            m["workers"].append({"name": s.worker, "hashrate": hr, "difficulty": round(s.difficulty),
                                 "accepted": s.accepted, "rejected": s.rejected, "last_share": s.last_share,
                                 "connected": s.connected})
            m["hashrate"] += hr
            m["accepted"] += s.accepted
            m["rejected"] += s.rejected
            m["blocks"] += s.blocks
            m["last_share"] = max(filter(None, [m["last_share"], s.last_share]), default=None)
        reward = block_subsidy(height + 1, schedule) / COIN
        change = next_reward_change(height, schedule)
        end_height = schedule[2] or schedule[1] * 64
        t = self.template
        return {
            "chain": info.get("chain", self.args.network),
            "network": {
                "height": height,
                "difficulty": info.get("difficulty"),
                "hashrate": info.get("networkhashps"),
                "reward": reward,
                "fees": (t.fees / COIN) if t else 0,
                "next_change": change[0] if change else None,
                "next_reward": change[1] / COIN if change else 0,
                "blocks_to_change": change[0] - height if change else 0,
                "supply": supply_at_height(height, schedule) / COIN,
                "max_supply": supply_at_height(end_height, schedule) / COIN,
                "seed_hash": dbncpow.randomx_key_for_time(int(time.time())).hex(),
                "pooled_tx": info.get("pooledtx"),
            },
            "gateway": {
                "stratum_port": self.args.stratum_port,
                "miners": len(miners),
                "workers": sum(len(m["workers"]) for m in miners.values()),
                "hashrate": sum(m["hashrate"] for m in miners.values()),
                "blocks_found": self.found_total,
                "rewards_found": round(self.reward_total, 8),
                "uptime": time.time() - self.started,
                "verifying_shares": self.randomx is not None,
                "template_age": (time.time() - t.created) if t else None,
            },
            "miners": sorted(miners.values(), key=lambda m: -m["hashrate"]),
            "blocks": self.blocks[:25],
            "now": time.time(),
        }

    async def handle_http(self, reader, writer):
        try:
            request = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
            line = request.split(b"\r\n", 1)[0].decode("latin-1")
            parts = line.split(" ")
            path = parts[1].split("?", 1)[0] if len(parts) >= 2 else "/"
            if parts[0] != "GET":
                status, ctype, body = "405 Method Not Allowed", "text/plain", b"GET only\n"
            elif path == "/api/stats":
                status, ctype = "200 OK", "application/json"
                body = json.dumps(self.stats()).encode()
            elif path in WEB_FILES:
                name, ctype = WEB_FILES[path]
                with open(os.path.join(WEB_DIR, name), "rb") as f:
                    body = f.read()
                status = "200 OK"
            else:
                status, ctype, body = "404 Not Found", "text/plain", b"Not found\n"
            writer.write((f"HTTP/1.1 {status}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
                          "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
                          "Connection: close\r\n\r\n").encode() + body)
            await writer.drain()
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, OSError):
            pass
        finally:
            writer.close()

    async def handle_stratum(self, reader, writer):
        session = Session(self, reader, writer)
        self.sessions.add(session)
        await session.run()

    async def run(self):
        self.loop = asyncio.get_running_loop()
        await self.refresh_template("startup")
        stratum = await asyncio.start_server(self.handle_stratum, self.args.stratum_host, self.args.stratum_port,
                                             limit=MAX_LINE * 2)
        log.info("stratum listening on %s:%d (XMRig: -o <host>:%d -u <your DBNC address> -a rx/0)",
                 self.args.stratum_host, self.args.stratum_port, self.args.stratum_port)
        servers = [stratum]
        if self.args.web_port:
            web = await asyncio.start_server(self.handle_http, self.args.web_host, self.args.web_port)
            log.info("dashboard on http://%s:%d/", self.args.web_host, self.args.web_port)
            servers.append(web)
        await asyncio.gather(self.template_loop(), self.info_loop(), *(s.serve_forever() for s in servers))


def default_datadir():
    """The node's default data folder, the same one dabncoind and dabncoin-qt use."""
    if os.name == "nt":
        legacy = os.path.join(os.environ.get("APPDATA", ""), "DabnCoin")
        if os.environ.get("APPDATA") and os.path.isdir(legacy):
            return legacy
        return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "DabnCoin")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/DabnCoin")
    return os.path.expanduser("~/.dabncoin")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--network", choices=NETWORKS, default="main")
    parser.add_argument("--rpc-url", help="node RPC URL (default: http://127.0.0.1:<network RPC port>/)")
    parser.add_argument("--rpc-user")
    parser.add_argument("--rpc-password")
    parser.add_argument("--rpc-cookie", help="path to the node's .cookie file (default: in the data folder)")
    parser.add_argument("--datadir", default=default_datadir(),
                        help="node data folder (default: %(default)s)")
    parser.add_argument("--stratum-host", default="0.0.0.0")
    parser.add_argument("--stratum-port", type=int, default=3333)
    parser.add_argument("--web-host", default="0.0.0.0")
    parser.add_argument("--web-port", type=int, default=8420, help="dashboard port (0 to disable)")
    parser.add_argument("--start-diff", type=float, default=5000, help="starting share difficulty")
    parser.add_argument("--min-diff", type=float, default=500, help="lowest share difficulty")
    parser.add_argument("--share-time", type=float, default=15, help="seconds between shares vardiff aims for")
    parser.add_argument("--refresh", type=float, default=30, help="seconds between template refreshes")
    parser.add_argument("--idle-timeout", type=float, default=600, help="drop miners silent for this long")
    parser.add_argument("--randomx-lib", help="path to the RandomX library (librandomx.so or randomx.dll) for share verification")
    parser.add_argument("--no-verify", action="store_true", help="don't verify shares with RandomX")
    parser.add_argument("--state-file", default=None, help="where found blocks are remembered")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    port, subdir, _ = NETWORKS[args.network]
    args.rpc_url = args.rpc_url or f"http://127.0.0.1:{port}/"
    if args.rpc_user is None and args.rpc_cookie is None:
        args.rpc_cookie = os.path.join(args.datadir, subdir, ".cookie")
    if args.state_file is None:
        args.state_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"gateway-{args.network}.json")

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(Gateway(args).run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
