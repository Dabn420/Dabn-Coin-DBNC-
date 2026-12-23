#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""DBNC Shop: buy Dabns Domain games and apps with Dabn Coin.

The app reads the shop's catalog from the Dabn Coin website, pays through your own Dabn Coin
wallet (the wallet must be open, with its RPC server on), and unlocks what you bought once the
payment is in a block. See dbnc_shop_core.py for how orders and unlocking work.

    DBNC Shop.exe               the shop
    DBNC Shop.exe --seller      the seller tools (set up the shop, add items)
    --regtest                   use a regtest wallet (testing)
    --shop-url URL_OR_FOLDER    read catalog.json / orders.json from somewhere else (testing)
    --show-hidden               also show items marked hidden (for test purchases)
"""

import argparse
import base64
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
sys.path.insert(0, str(APP_DIR))
import dbnc_shop_core as core  # noqa: E402

APP_NAME = "DBNC Shop"
WINDOWS = os.name == "nt"
SHOP_URL = "https://dabn420.github.io/Dabn-Coin-DBNC-/shop/"
REPO = "Dabn420/Dabn-Coin-DBNC-"
FEE_RATE = 2            # sat/vB for purchases
FEE_ALLOWANCE = 10_000  # sats kept aside for the fee when checking the balance


def app_version() -> str:
    for p in (RES_DIR / "version.txt", APP_DIR / "version.txt"):
        try:
            v = p.read_text(encoding="utf8").strip()
            if re.fullmatch(r"\d+\.\d+\.\d+(rc\d+)?", v):
                return v
        except OSError:
            pass
    try:
        text = (Path(__file__).resolve().parents[1] / "CMakeLists.txt").read_text(encoding="utf8")
        return ".".join(re.search(rf"set\(CLIENT_VERSION_{k} (\d+)\)", text).group(1)
                        for k in ("MAJOR", "MINOR", "BUILD"))
    except (OSError, AttributeError):
        return "dev"


VERSION = app_version()
NETWORKS = {"main": (24199, ""), "regtest": (44199, "regtest")}

# Dabns Domain colours (same as DBNC Miner and the website).
BG, PANEL, EDGE, TEXT, BRIGHT, MUTED, GOLD, BAD, GOOD = (
    "#1e1a14", "#2b251c", "#6b5e4a", "#d8c8a8", "#f3e6c8", "#9a8d75", "#ffcf3f", "#ff9a7a", "#b5d98a")
SERIF = "Georgia" if WINDOWS else "DejaVu Serif"
MONO = "Consolas" if WINDOWS else "DejaVu Sans Mono"


# ---------------------------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------------------------

def _reg_value(key: str, name: str):
    if not WINDOWS:
        return None
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            pass
    return None


def wallet_datadir() -> Path:
    """The Dabn Coin data folder (the one picked on the wallet's first start), else the default."""
    chosen = _reg_value(r"Software\DabnCoin\DabnCoin-Qt", "strDataDir")
    if chosen and os.path.isdir(chosen):
        return Path(chosen)
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DabnCoin"
    return Path.home() / ".dabncoin"


def data_dir() -> Path:
    base = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "DBNC Shop"
    base.mkdir(parents=True, exist_ok=True)
    return base


def documents() -> Path:
    if WINDOWS:
        try:
            import ctypes.wintypes
            buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)   # CSIDL_PERSONAL
            if buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def downloads_dir() -> Path:
    return Path.home() / "Downloads" / "DBNC Shop"


def default_seller_dir() -> Path:
    d = Path(r"D:\Dabn Coin (DBNC)")
    return d / "Shop" if WINDOWS and d.is_dir() else documents() / "DBNC Shop Seller"


def open_folder(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        os.startfile(str(path))  # noqa: S606
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)])


# ---------------------------------------------------------------------------------------------
# The wallet (Dabn Coin node RPC) and the website
# ---------------------------------------------------------------------------------------------

class WalletError(Exception):
    pass


class Wallet:
    def __init__(self, network: str = "main"):
        self.port, self.sub = NETWORKS[network]
        self.datadir = wallet_datadir()

    @property
    def cookie(self) -> Path:
        return self.datadir / self.sub / ".cookie" if self.sub else self.datadir / ".cookie"

    def call(self, method, params=None, wallet=None, timeout=20):
        try:
            auth = self.cookie.read_text(encoding="utf8").strip()
        except OSError:
            raise WalletError("not connected")
        path = "/wallet/" + urllib.parse.quote(wallet, safe="") if wallet is not None else "/"
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps({"jsonrpc": "1.0", "id": "shop", "method": method,
                             "params": params if params is not None else []}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Basic " + base64.b64encode(auth.encode()).decode()})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout) as r:
                reply = json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                reply = json.loads(e.read())
            except ValueError:
                raise WalletError(f"the wallet answered HTTP {e.code}")
        except (urllib.error.URLError, OSError):
            raise WalletError("not connected")
        if reply.get("error"):
            raise WalletError(reply["error"].get("message", "wallet error"))
        return reply["result"]

    def server_enabled_in_conf(self) -> bool:
        conf = self.datadir / "dabncoin.conf"
        try:
            text = conf.read_text(encoding="utf8", errors="replace")
        except OSError:
            return False
        return re.search(r"(?m)^\s*server\s*=\s*1\s*$", text) is not None

    def enable_server(self) -> Path:
        conf = self.datadir / "dabncoin.conf"
        self.datadir.mkdir(parents=True, exist_ok=True)
        old = conf.read_text(encoding="utf8", errors="replace") if conf.exists() else ""
        lines = ["", "# DBNC Shop: lets programs on this PC use the wallet (this PC only).",
                 "server=1", "rpcbind=127.0.0.1", "rpcallowip=127.0.0.1", ""]
        with open(conf, "a", encoding="utf8", newline="\r\n" if WINDOWS else "\n") as f:
            f.write(("\n" if old and not old.endswith("\n") else "") + "\n".join(lines))
        return conf


def fetch(url: str, timeout=30) -> bytes:
    """Read a URL or a local file (for testing). Asks GitHub's cache for a fresh copy."""
    if "://" not in url:
        return Path(url).read_bytes()
    if url.startswith("file://"):
        return Path(urllib.request.url2pathname(urllib.parse.urlparse(url).path)).read_bytes()
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(f"{url}{sep}t={int(time.time())}",
                                 headers={"User-Agent": f"DBNC-Shop/{VERSION}", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def download(url: str, dest: Path, progress=None):
    if "://" not in url or url.startswith("file://"):
        src = Path(url) if "://" not in url else Path(urllib.request.url2pathname(urllib.parse.urlparse(url).path))
        shutil.copyfile(src, dest)
        return
    req = urllib.request.Request(url, headers={"User-Agent": f"DBNC-Shop/{VERSION}"})
    part = Path(str(dest) + ".part")
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    os.replace(part, dest)


def join_url(base: str, rel: str) -> str:
    if "://" in rel:
        return rel
    if "://" in base:
        return urllib.parse.urljoin(base, rel)
    return str(Path(base) / rel)


# ---------------------------------------------------------------------------------------------
# Purchases (what this PC bought, with the one-time keys that unlock them)
# ---------------------------------------------------------------------------------------------

class Purchases:
    """purchases.json in %APPDATA%\\DBNC Shop, with a backup copy in Documents\\DBNC Shop."""

    def __init__(self):
        self.path = data_dir() / "purchases.json"
        self.backup = documents() / "DBNC Shop" / "purchases backup.json"
        self.items = []
        for p in (self.path, self.backup):
            try:
                self.items = json.loads(p.read_text(encoding="utf8")).get("purchases", [])
                break
            except (OSError, ValueError):
                continue

    def save(self):
        blob = json.dumps({"version": 1, "note": "Keep this file: it unlocks what you bought in DBNC Shop.",
                           "purchases": self.items}, indent=1)
        for p in (self.path, self.backup):
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = Path(str(p) + ".tmp")
                tmp.write_text(blob, encoding="utf8")
                os.replace(tmp, p)
            except OSError:
                pass

    def for_item(self, shop_pub: str, item_id: int):
        return [p for p in self.items if p["shop"] == shop_pub and p["item"] == item_id]


class Shop:
    """Everything except the window: catalog, orders, buying, unlocking, downloading."""

    def __init__(self, network="main", shop_url=SHOP_URL, show_hidden=False):
        self.wallet = Wallet(network)
        self.shop_url = shop_url if shop_url.endswith(("/", "\\")) or "://" not in shop_url else shop_url + "/"
        self.show_hidden = show_hidden
        self.purchases = Purchases()
        self.catalog = None
        self.orders = {}

    def url(self, name):
        return join_url(self.shop_url, name)

    def load(self):
        self.catalog = core.load_catalog(fetch(self.url("catalog.json")).decode("utf8"))
        try:
            self.orders = json.loads(fetch(self.url("orders.json"))).get("orders", {})
        except (OSError, ValueError, urllib.error.URLError):
            self.orders = {}

    def items(self):
        if not self.catalog:
            return []
        return [i for i in self.catalog["items"] if not i.get("removed") and (self.show_hidden or not i.get("hidden"))]

    # -- wallet -------------------------------------------------------------------------------------
    def wallets(self):
        out = []
        for name in self.wallet.call("listwallets"):
            try:
                bal = self.wallet.call("getbalances", wallet=name)["mine"]
                info = self.wallet.call("getwalletinfo", wallet=name)
                out.append({"name": name, "trusted": round(bal["trusted"] * core.COIN),
                            "pending": round(bal.get("untrusted_pending", 0) * core.COIN),
                            "encrypted": "unlocked_until" in info,
                            "private_keys": info.get("private_keys_enabled", True)})
            except WalletError:
                continue
        return out

    def buy(self, item: dict, wallet_name: str, passphrase: str = None) -> dict:
        cat = self.catalog
        buyer = core.new_private_key()
        buyer_pub = core.public_bytes(buyer)
        rec = {"shop": cat["pubkey"], "item": item["id"], "name": item["name"], "price": item["price"],
               "wallet": wallet_name, "key": core.private_key_hex(buyer), "pub": buyer_pub.hex(),
               "txid": None, "time": int(time.time())}
        self.purchases.items.append(rec)
        self.purchases.save()          # saved before paying, so the key is never lost
        unlocked = False
        try:
            if passphrase:
                self.wallet.call("walletpassphrase", [passphrase, 60], wallet=wallet_name)
                unlocked = True
            outputs = [{cat["address"]: core.sats_to_dbnc(item["price_sats"])},
                       {"data": core.order_data(item["id"], buyer_pub).hex()}]
            sent = self.wallet.call("send", {"outputs": outputs, "fee_rate": FEE_RATE}, wallet=wallet_name, timeout=60)
            if not sent.get("complete") or not sent.get("txid"):
                raise WalletError("the wallet didn't send the payment")
            rec["txid"] = sent["txid"]
            self.purchases.save()
            return rec
        except Exception:
            self.purchases.items.remove(rec)
            self.purchases.save()
            raise
        finally:
            if unlocked:
                try:
                    self.wallet.call("walletlock", wallet=wallet_name)
                except WalletError:
                    pass

    # -- after paying -------------------------------------------------------------------------------
    def recover(self, rec: dict) -> bool:
        """Find the payment of a purchase whose txid wasn't saved (the app closed while paying)."""
        try:
            txs = self.wallet.call("listtransactions", ["*", 200], wallet=rec["wallet"])
        except WalletError:
            return False
        for t in txs:
            if t.get("category") != "send" or t.get("time", 0) < rec["time"] - 600:
                continue
            try:
                tx = self.wallet.call("gettransaction", [t["txid"], True, True], wallet=rec["wallet"])
            except WalletError:
                continue
            for out in tx.get("decoded", {}).get("vout", []):
                data = core.op_return_data(out.get("scriptPubKey", {}).get("hex", ""))
                order = core.parse_order_data(data) if data else None
                if order and order[1].hex() == rec["pub"]:
                    rec["txid"] = t["txid"]
                    self.purchases.save()
                    return True
        return False

    def status(self, rec: dict) -> str:
        """paid-waiting | confirmed | ready | <problem text>"""
        if rec.get("file_key"):
            return "ready"
        order = self.orders.get(rec.get("txid") or "")
        if order:
            if order["status"] == "ready" and order.get("box"):
                return "unlock"
            return order["status"]
        if not rec.get("txid"):
            return "not sent"
        try:
            tx = self.wallet.call("gettransaction", [rec["txid"]], wallet=rec["wallet"])
            if tx.get("confirmations", 0) < 0:
                return "payment cancelled"
            return "confirmed" if tx.get("confirmations", 0) >= 1 else "paid-waiting"
        except WalletError:
            return "paid-waiting"

    def unlock(self, rec: dict) -> bool:
        order = self.orders.get(rec.get("txid") or "")
        if not order or not order.get("box"):
            return False
        payload = core.open_box(core.private_key_from_hex(rec["key"]), bytes.fromhex(rec["shop"]),
                                rec["txid"], order["box"])
        rec["file_key"], rec["sha256"] = payload["file_key"], payload["sha256"]
        self.purchases.save()
        return True

    def fetch_item(self, item: dict, rec: dict, progress=None) -> Path:
        f = item["file"]
        if rec.get("sha256") != f["sha256"]:      # the item was updated since: get the new key
            rec.pop("file_key", None)
            if not self.unlock(rec):
                raise core.ShopError("this item was updated; its new unlock arrives with the next shop update")
        folder = downloads_dir() / core.slug(item["name"])
        folder.mkdir(parents=True, exist_ok=True)
        enc = data_dir() / "downloads" / f"{item['id']}-{f['sha256'][:16]}.dbncshop"
        enc.parent.mkdir(parents=True, exist_ok=True)
        if not enc.exists():
            download(self.url(f["url"]), enc, progress)
        dest = folder / Path(f["name"]).name
        core.decrypt_file(str(enc), str(dest), bytes.fromhex(rec["file_key"]), f["sha256"])
        try:
            enc.unlink()
        except OSError:
            pass
        return dest


# ---------------------------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------------------------

class Ui:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        root.configure(bg=BG)
        for icon in (RES_DIR / "dabncoin.ico", APP_DIR / "dabncoin.ico"):
            if WINDOWS and icon.exists():
                try:
                    root.iconbitmap(default=str(icon))
                except tk.TclError:
                    pass
                break
        root.after(150, self.pump)

    def pump(self):
        try:
            while True:
                fn = self.q.get_nowait()
                fn()
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def later(self, fn):
        self.q.put(fn)

    def work(self, job, done=None, fail=None):
        """Run job() in the background, then done(result) / fail(error) in the window."""
        def run():
            try:
                result = job()
            except Exception as e:   # noqa: BLE001 - shown to the user
                traceback.print_exc()
                self.later(lambda err=e: (fail or self.error)(err))
                return
            if done:
                self.later(lambda: done(result))
        threading.Thread(target=run, daemon=True).start()

    def error(self, e):
        messagebox.showerror(APP_NAME, str(e), parent=self.root)

    def panel(self, parent, title=None, pack=True, **kw):
        f = tk.Frame(parent, bg=PANEL, highlightbackground=EDGE, highlightthickness=2, padx=14, pady=10)
        if pack:
            f.pack(**{"fill": "x", "padx": 16, "pady": 6, **kw})
        if title:
            tk.Label(f, text=title, bg=PANEL, fg=GOLD, font=(SERIF, 13, "bold")).pack(anchor="w")
        return f

    def button(self, parent, text, cmd, big=False):
        return tk.Button(parent, text=text, command=cmd, bg=GOLD, fg=BG, activebackground="#ffe07a",
                         activeforeground=BG, relief="flat", bd=0, cursor="hand2", disabledforeground="#7a6a40",
                         font=(SERIF, 13 if big else 10, "bold"), padx=16 if big else 10, pady=6 if big else 4)

    def header(self, title, subtitle):
        top = tk.Frame(self.root, bg=BG, padx=16, pady=12)
        top.pack(fill="x")
        for png in (RES_DIR / "dabncoin64.png", APP_DIR / "dabncoin64.png",
                    APP_DIR.parent / "share" / "pixmaps" / "dabncoin64.png"):
            if png.exists():
                self.logo = tk.PhotoImage(file=str(png))
                tk.Label(top, image=self.logo, bg=BG).pack(side="left", padx=(0, 12))
                break
        brand = tk.Frame(top, bg=BG)
        brand.pack(side="left", fill="x", expand=True)
        tk.Label(brand, text=title, bg=BG, fg=GOLD, font=(SERIF, 26, "bold")).pack(anchor="w")
        tk.Label(brand, text=subtitle, bg=BG, fg=TEXT, font=(SERIF, 11)).pack(anchor="w")
        return top

    def scroll_area(self, parent):
        outer = tk.Frame(parent, bg=BG)
        outer.pack(fill="both", expand=True, padx=10)
        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        bar = tk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
        canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))
        return inner


class ShopWindow(Ui):
    STATUS_TEXT = {
        "paid-waiting": "Paid · waiting for a block, then the\n10-minute explorer update",
        "confirmed": "Paid · unlocks with the next\n10-minute explorer update",
        "unlock": "Unlocking…",
        "ready": "Yours",
        "underpaid": "Payment too small",
        "unknown item": "Not a shop item",
        "item not available": "Unlock not ready yet",
        "payment cancelled": "Payment cancelled",
        "not sent": "Not sent",
    }

    def __init__(self, root, shop: Shop):
        super().__init__(root)
        self.shop = shop
        self.wallet_list = []
        self.statuses = {}
        root.title(f"{APP_NAME} - Dabns Domain")
        root.minsize(780, 560)
        root.geometry("880x700")
        top = self.header("DBNC SHOP", "Spend your Dabn Coin on Dabns Domain games and apps")
        self.button(top, "Refresh", self.refresh).pack(side="right")

        bar = self.panel(self.root)
        row = tk.Frame(bar, bg=PANEL)
        row.pack(fill="x")
        tk.Label(row, text="Pay from wallet", bg=PANEL, fg=TEXT, font=(SERIF, 10)).pack(side="left")
        self.wallet_var = tk.StringVar(value="")
        self.wallet_menu = tk.OptionMenu(row, self.wallet_var, "")
        self.wallet_menu.configure(bg=BG, fg=GOLD, activebackground=PANEL, activeforeground=GOLD, relief="flat",
                                   highlightthickness=0, font=(SERIF, 10, "bold"))
        self.wallet_menu["menu"].configure(bg=BG, fg=GOLD, font=(SERIF, 10))
        self.wallet_menu.pack(side="left", padx=8)
        self.balance = tk.Label(row, text="", bg=PANEL, fg=BRIGHT, font=(SERIF, 12, "bold"))
        self.balance.pack(side="left", padx=8)
        self.button(row, "My downloads", lambda: open_folder(downloads_dir())).pack(side="right")
        self.connect_row = tk.Frame(bar, bg=PANEL)
        self.connect_msg = tk.Label(self.connect_row, text="", bg=PANEL, fg=BAD, font=(SERIF, 10),
                                    justify="left", wraplength=560)
        self.connect_msg.pack(side="left")
        self.connect_btn = self.button(self.connect_row, "Turn on the wallet connection", self.enable_server)

        self.list = self.scroll_area(self.root)
        self.status = tk.Label(self.root, text="Opening the shop…", bg=BG, fg=MUTED, font=(SERIF, 10), anchor="w")
        self.status.pack(fill="x", padx=18, pady=(4, 0))
        tk.Label(self.root, text=f"DBNC Shop {VERSION} · Dabns Domain · your purchases are backed up in "
                                 f"Documents\\DBNC Shop",
                 bg=BG, fg=MUTED, font=(SERIF, 8)).pack(pady=(0, 8))
        self.wallet_var.trace_add("write", lambda *a: self.show_balance())
        self.refresh()
        self.root.after(60_000, self.tick)

    # -- data -----------------------------------------------------------------------------------
    def refresh(self):
        self.status.configure(text="Checking the shop and your wallet…", fg=MUTED)

        def job():
            err = None
            try:
                self.shop.load()
            except Exception as e:     # noqa: BLE001
                err = f"Can't reach the shop right now ({e})."
            try:
                wallets = self.shop.wallets()
                werr = None
            except WalletError as e:
                wallets, werr = [], str(e)
            statuses = {}
            for rec in self.shop.purchases.items:
                if not rec.get("txid") and not werr:
                    self.shop.recover(rec)
                if rec.get("txid") and not rec.get("file_key"):
                    try:
                        self.shop.unlock(rec)
                    except core.ShopError:
                        pass
                statuses[rec["pub"]] = self.shop.status(rec)
            return err, wallets, werr, statuses

        self.work(job, self.refreshed)

    def refreshed(self, result):
        err, wallets, werr, self.statuses = result
        self.wallet_list = wallets
        menu = self.wallet_menu["menu"]
        menu.delete(0, "end")
        for w in wallets:
            menu.add_command(label=w["name"] or "(default wallet)", command=lambda n=w["name"]: self.wallet_var.set(n))
        names = [w["name"] for w in wallets]
        if self.wallet_var.get() not in names:
            spendable = [w for w in wallets if w["private_keys"]]
            self.wallet_var.set(max(spendable, key=lambda w: w["trusted"])["name"] if spendable else "")
        self.show_balance()
        if werr:
            self.connect_row.pack(fill="x", pady=(8, 0))
            if self.shop.wallet.server_enabled_in_conf():
                self.connect_msg.configure(text="Open the Dabn Coin wallet (or DBNC Miner) to pay and unlock. "
                                                "DBNC Shop uses the wallet on this PC.")
                self.connect_btn.pack_forget()
            else:
                self.connect_msg.configure(text="DBNC Shop can't reach your Dabn Coin wallet: its connection for "
                                                "programs on this PC is off.")
                self.connect_btn.pack(side="right")
        else:
            self.connect_row.pack_forget()
        self.draw_items()
        if err:
            self.status.configure(text=err, fg=BAD)
        elif not self.shop.items():
            self.status.configure(text="The shop is opening soon: no items yet.", fg=MUTED)
        else:
            self.status.configure(text=f"{len(self.shop.items())} item(s) · updated {time.strftime('%H:%M')}",
                                  fg=MUTED)

    def tick(self):
        self.refresh()
        self.root.after(60_000, self.tick)

    def current_wallet(self):
        return next((w for w in self.wallet_list if w["name"] == self.wallet_var.get()), None)

    def show_balance(self):
        w = self.current_wallet()
        if not w:
            self.balance.configure(text="")
            return
        text = f"{core.sats_to_dbnc(w['trusted'])} DBNC"
        if w["pending"]:
            text += f"  (+{core.sats_to_dbnc(w['pending'])} on the way)"
        self.balance.configure(text=text)

    # -- items ----------------------------------------------------------------------------------
    def draw_items(self):
        for child in self.list.winfo_children():
            child.destroy()
        items = self.shop.items()
        if not items:
            p = tk.Frame(self.list, bg=PANEL, highlightbackground=EDGE, highlightthickness=2, padx=14, pady=18)
            p.pack(fill="x", padx=6, pady=6)
            tk.Label(p, text="Opening soon", bg=PANEL, fg=GOLD, font=(SERIF, 15, "bold")).pack(anchor="w")
            tk.Label(p, text="Dabns Domain games and apps will be sold here for Dabn Coin. Keep mining!",
                     bg=PANEL, fg=TEXT, font=(SERIF, 11)).pack(anchor="w")
            return
        shop_pub = self.shop.catalog["pubkey"]
        for item in items:
            card = tk.Frame(self.list, bg=PANEL, highlightbackground=EDGE, highlightthickness=2, padx=14, pady=10)
            card.pack(fill="x", padx=6, pady=6)
            right = tk.Frame(card, bg=PANEL)
            right.pack(side="right", padx=(12, 0))
            left = tk.Frame(card, bg=PANEL)
            left.pack(side="left", fill="x", expand=True)
            tk.Label(left, text=item["name"], bg=PANEL, fg=GOLD, font=(SERIF, 15, "bold")).pack(anchor="w")
            if item.get("description"):
                tk.Label(left, text=item["description"], bg=PANEL, fg=TEXT, font=(SERIF, 10), justify="left",
                         wraplength=480).pack(anchor="w", pady=(2, 0))
            size_mb = item["file"]["size"] / 1_000_000
            tk.Label(left, text=f"{item['file']['name']} · {size_mb:.1f} MB" if size_mb >= 0.1 else item["file"]["name"],
                     bg=PANEL, fg=MUTED, font=(SERIF, 9)).pack(anchor="w", pady=(4, 0))
            tk.Label(right, text=f"{item['price']} DBNC", bg=PANEL, fg=BRIGHT, font=(SERIF, 15, "bold")).pack(anchor="e")
            recs = self.shop.purchases.for_item(shop_pub, item["id"])
            states = [(r, self.statuses.get(r["pub"], "not sent")) for r in recs]
            owned = next((r for r, s in states if s == "ready"), None)
            pending = next(((r, s) for r, s in states if s in ("paid-waiting", "confirmed", "unlock",
                                                             "item not available")), None)
            if owned:
                self.button(right, "Download", lambda i=item, r=owned: self.get(i, r)).pack(anchor="e", pady=(6, 0))
                tk.Label(right, text="Yours", bg=PANEL, fg=GOOD, font=(SERIF, 9, "bold")).pack(anchor="e")
            elif pending:
                tk.Label(right, text=self.STATUS_TEXT.get(pending[1], pending[1]), bg=PANEL, fg=GOLD,
                         font=(SERIF, 10, "bold"), justify="right").pack(anchor="e", pady=(6, 0))
            else:
                b = self.button(right, "Buy", lambda i=item: self.buy(i))
                b.pack(anchor="e", pady=(6, 0))
                problems = [s for r, s in states if s in ("underpaid", "payment cancelled", "unknown item")]
                if problems:
                    tk.Label(right, text=self.STATUS_TEXT.get(problems[-1], problems[-1]), bg=PANEL, fg=BAD,
                             font=(SERIF, 9)).pack(anchor="e")

    def buy(self, item):
        w = self.current_wallet()
        if not w:
            return self.error("Open the Dabn Coin wallet first, then press Refresh.")
        if not w["private_keys"]:
            return self.error(f"The wallet \"{w['name']}\" is watch-only and can't pay. Pick another wallet.")
        if w["trusted"] < item["price_sats"] + FEE_ALLOWANCE:
            return self.error(f"Not enough DBNC in \"{w['name'] or 'default'}\": {item['price']} DBNC plus a tiny "
                              f"fee is needed, it has {core.sats_to_dbnc(w['trusted'])} DBNC ready to spend.")
        if not messagebox.askyesno(
                APP_NAME, f"Buy {item['name']} for {item['price']} DBNC?\n\n"
                          f"It's paid from your wallet \"{w['name'] or 'default'}\" to the Dabns Domain shop, plus a "
                          f"network fee of well under 0.001 DBNC. Payments can't be undone.\n\n"
                          f"Reminder: purchases unlock with the 10-minute explorer updates. Once your "
                          f"payment is in a block, the next update unlocks it here (usually 10–30 "
                          f"minutes in all).", parent=self.root):
            return
        passphrase = None
        if w["encrypted"]:
            passphrase = simpledialog.askstring(APP_NAME, f"Wallet passphrase for \"{w['name']}\":", show="•",
                                                parent=self.root)
            if not passphrase:
                return
        self.status.configure(text=f"Paying for {item['name']}…", fg=GOLD)

        def done(rec):
            self.status.configure(text=f"Paid. Order {rec['txid'][:16]}… waits for a block, then the 10-minute explorer update.", fg=GOOD)
            self.refresh()

        def fail(e):
            self.status.configure(text="The payment wasn't sent.", fg=BAD)
            msg = str(e)
            if "passphrase" in msg.lower():
                msg = "That wallet passphrase isn't right. Nothing was sent."
            self.error(msg)

        self.work(lambda: self.shop.buy(item, w["name"], passphrase), done, fail)

    def get(self, item, rec):
        self.status.configure(text=f"Downloading {item['name']}…", fg=GOLD)

        def progress(done, total):
            if total:
                self.later(lambda: self.status.configure(text=f"Downloading {item['name']}… {done * 100 // total}%"))

        def done(path):
            self.status.configure(text=f"{item['name']} is in {path.parent}", fg=GOOD)
            open_folder(path.parent)

        self.work(lambda: self.shop.fetch_item(item, rec, progress), done)

    def enable_server(self):
        if not messagebox.askyesno(APP_NAME, "Turn on the wallet's connection for programs on this PC?\n\n"
                                             f"This adds server=1 to {self.shop.wallet.datadir / 'dabncoin.conf'} "
                                             "(only this PC can connect). Then close and reopen the Dabn Coin "
                                             "wallet.", parent=self.root):
            return
        try:
            conf = self.shop.wallet.enable_server()
        except OSError as e:
            return self.error(f"Couldn't change {e.filename}: {e.strerror}")
        messagebox.showinfo(APP_NAME, f"Done ({conf}).\n\nClose the Dabn Coin wallet and open it again, then press "
                                      "Refresh here.", parent=self.root)


# ---------------------------------------------------------------------------------------------
# Seller tools
# ---------------------------------------------------------------------------------------------

class SellerWindow(Ui):
    def __init__(self, root, shop: Shop, folder: Path):
        super().__init__(root)
        self.shop = shop
        self.folder = folder
        self.catalog_path = folder / "catalog.json"
        root.title(f"{APP_NAME} seller tools - Dabns Domain")
        root.minsize(760, 600)
        root.geometry("860x720")
        self.header("DBNC SHOP · SELLER", "Set up the shop and add items")

        self.setup = self.panel(self.root, "Your shop")
        self.setup_text = tk.Label(self.setup, text="", bg=PANEL, fg=TEXT, font=(SERIF, 10), justify="left",
                                   anchor="w")
        self.setup_text.pack(fill="x", pady=(4, 6))
        row = tk.Frame(self.setup, bg=PANEL)
        row.pack(fill="x")
        self.make_btn = self.button(row, "Set up the shop…", self.make_shop)
        self.make_btn.pack(side="left")
        self.button(row, "Open shop folder", lambda: open_folder(self.folder)).pack(side="left", padx=8)
        self.button(row, "GitHub secrets page", lambda: webbrowser.open(
            f"https://github.com/{REPO}/settings/secrets/actions")).pack(side="left")

        add = self.panel(self.root, "Add an item")
        self.fields = {}
        for label, key, width in (("Name", "name", 50), ("Description", "description", 70), ("Price (DBNC)", "price", 14)):
            r = tk.Frame(add, bg=PANEL)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=label, bg=PANEL, fg=TEXT, font=(SERIF, 10), width=12, anchor="w").pack(side="left")
            e = tk.Entry(r, bg=BG, fg=GOLD, insertbackground=GOLD, relief="flat", font=(SERIF, 10), width=width)
            e.pack(side="left", padx=6, ipady=3)
            self.fields[key] = e
        r = tk.Frame(add, bg=PANEL)
        r.pack(fill="x", pady=2)
        tk.Label(r, text="File", bg=PANEL, fg=TEXT, font=(SERIF, 10), width=12, anchor="w").pack(side="left")
        self.file_var = tk.StringVar()
        tk.Entry(r, textvariable=self.file_var, bg=BG, fg=GOLD, insertbackground=GOLD, relief="flat",
                 font=(MONO, 9), width=56).pack(side="left", padx=6, ipady=3)
        self.button(r, "Choose…", self.choose_file).pack(side="left")
        r = tk.Frame(add, bg=PANEL)
        r.pack(fill="x", pady=(6, 0))
        self.hidden = tk.BooleanVar(value=False)
        tk.Checkbutton(r, text="Hidden (only shows with --show-hidden, for a test purchase)", variable=self.hidden,
                       bg=PANEL, fg=TEXT, selectcolor=BG, activebackground=PANEL, font=(SERIF, 10)).pack(side="left")
        self.add_btn = self.button(r, "Add to the shop", self.add_item)
        self.add_btn.pack(side="right")

        self.items_panel = self.panel(self.root, "Items", fill="both", expand=True)
        self.items_box = tk.Frame(self.items_panel, bg=PANEL)
        self.items_box.pack(fill="both", expand=True)
        self.status = tk.Label(self.root, text="", bg=BG, fg=MUTED, font=(SERIF, 10), anchor="w", justify="left",
                               wraplength=720)
        self.status.pack(fill="x", padx=18, pady=(2, 8))
        self.redraw()

    def catalog(self):
        try:
            return json.loads(self.catalog_path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            return None

    def save_catalog(self, cat):
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(self.catalog_path) + ".tmp")
        tmp.write_text(json.dumps(cat, indent=1) + "\n", encoding="utf8")
        os.replace(tmp, self.catalog_path)

    def redraw(self):
        cat = self.catalog()
        if cat:
            self.setup_text.configure(text=f"Shop address: {cat['address']}\nShop key (public): {cat['pubkey']}\n"
                                           f"Orders count from block {cat['start_height']}. Folder: {self.folder}")
            self.make_btn.configure(state="disabled")
            self.add_btn.configure(state="normal")
        else:
            self.setup_text.configure(text=f"No shop yet. Setting it up makes the shop key (it goes into a GitHub "
                                           f"secret) and a shop address in your wallet.\nFolder: {self.folder}")
            self.make_btn.configure(state="normal")
            self.add_btn.configure(state="disabled")
        for child in self.items_box.winfo_children():
            child.destroy()
        items = [i for i in (cat or {}).get("items", []) if not i.get("removed")]
        if not items:
            tk.Label(self.items_box, text="No items yet.", bg=PANEL, fg=MUTED, font=(SERIF, 10)).pack(anchor="w")
        for item in items:
            r = tk.Frame(self.items_box, bg=PANEL)
            r.pack(fill="x", pady=1)
            tk.Label(r, text=f"#{item['id']}  {item['name']}{'  (hidden)' if item.get('hidden') else ''}", bg=PANEL,
                     fg=BRIGHT, font=(SERIF, 10, "bold")).pack(side="left")
            tk.Label(r, text=f"{item['price']} DBNC · {item['file']['name']}", bg=PANEL, fg=MUTED,
                     font=(SERIF, 9)).pack(side="left", padx=8)
            self.button(r, "Remove", lambda i=item: self.remove(i)).pack(side="right")

    def make_shop(self):
        try:
            wallets = [w for w in self.shop.wallets() if w["private_keys"]]
        except WalletError:
            return self.error("Open the Dabn Coin wallet first (with its connection on), then try again. "
                              "The shop address comes from your wallet.")
        if not wallets:
            return self.error("No wallet that can receive is open.")
        names = [w["name"] for w in wallets]
        name = names[0]
        if len(names) > 1:
            name = simpledialog.askstring(APP_NAME, "Which wallet receives the shop's payments?\n\n" +
                                          "\n".join(f"  {n}" for n in names), initialvalue=names[0], parent=self.root)
            if name not in names:
                return
        address = self.shop.wallet.call("getnewaddress", ["DBNC Shop", "bech32"], wallet=name)
        height = self.shop.wallet.call("getblockcount")
        key = core.new_private_key()
        key_hex = core.private_key_hex(key)
        private = self.folder / "Keep private"
        private.mkdir(parents=True, exist_ok=True)
        (private / "shop key - GitHub secret DBNC_SHOP_KEY.txt").write_text(
            "DBNC Shop private key. It goes into the GitHub secret DBNC_SHOP_KEY and nowhere else.\n"
            "Anyone with it can unlock every shop item. Don't share it or upload it.\n\n" + key_hex + "\n",
            encoding="utf8")
        self.save_catalog({"version": 1, "shop_name": "Dabns Domain Shop", "address": address,
                           "pubkey": core.public_bytes(key).hex(), "start_height": height, "items": []})
        self.redraw()
        KeyDialog(self.root, key_hex)
        self.status.configure(text="Shop set up. Next: put the key into the GitHub secret DBNC_SHOP_KEY, "
                                   "then publish catalog.json (tell Claude, or upload it to site/shop/).", fg=GOOD)

    def choose_file(self):
        path = filedialog.askopenfilename(title="File people get when they buy this item", parent=self.root)
        if path:
            self.file_var.set(path)
            if not self.fields["name"].get():
                self.fields["name"].insert(0, Path(path).stem)

    def add_item(self):
        cat = self.catalog()
        name = self.fields["name"].get().strip()
        desc = self.fields["description"].get().strip()
        price = self.fields["price"].get().strip()
        src = self.file_var.get().strip()
        if not name or not src or not os.path.isfile(src):
            return self.error("Give the item a name and choose its file.")
        try:
            core.dbnc_to_sats(price)
        except core.ShopError as e:
            return self.error(str(e))
        used = [i["id"] for i in cat["items"]]
        iid = max(used, default=0) + 1
        file_key = os.urandom(32)
        rel = f"files/{iid}-{core.slug(name)}.dbncshop"
        dst = self.folder / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        self.add_btn.configure(state="disabled")
        self.status.configure(text=f"Encrypting {Path(src).name}…", fg=GOLD)

        def job():
            info = core.encrypt_file(src, str(dst), file_key)
            keys_path = self.folder / "Keep private" / "item keys.json"
            keys = json.loads(keys_path.read_text(encoding="utf8")) if keys_path.exists() else {}
            keys[str(iid)] = {"file_key": file_key.hex(), "sha256": info["sha256"]}
            keys_path.parent.mkdir(parents=True, exist_ok=True)
            keys_path.write_text(json.dumps(keys, indent=1), encoding="utf8")
            return info

        def done(info):
            fresh = self.catalog()
            item = {"id": iid, "name": name, "description": desc, "price": price,
                    "added": time.strftime("%Y-%m-%d"),
                    "file": {"url": rel, "name": Path(src).name, "size": info["size"], "sha256": info["sha256"],
                             "sealed_key": core.seal_file_key(bytes.fromhex(fresh["pubkey"]), file_key, iid)}}
            if self.hidden.get():
                item["hidden"] = True
            fresh["items"].append(item)
            self.save_catalog(fresh)
            for e in self.fields.values():
                e.delete(0, "end")
            self.file_var.set("")
            self.redraw()
            self.status.configure(text=f"Added #{iid} {name}. Publish catalog.json and {rel} to put it in the shop "
                                       f"(tell Claude, or upload them to site/shop/ on GitHub).", fg=GOOD)

        def fail(e):
            self.add_btn.configure(state="normal")
            self.error(e)

        self.work(job, done, fail)

    def remove(self, item):
        if not messagebox.askyesno(APP_NAME, f"Take #{item['id']} {item['name']} out of the shop?\n\nPeople who "
                                             f"bought it keep it. Its number is never reused.", parent=self.root):
            return
        cat = self.catalog()
        for i in cat["items"]:
            if i["id"] == item["id"]:
                i["removed"] = True
        self.save_catalog(cat)
        self.redraw()


class KeyDialog(tk.Toplevel):
    """Shows the new shop key once, with what to do with it."""

    def __init__(self, root, key_hex):
        super().__init__(root, bg=BG, padx=18, pady=14)
        self.title("The shop key")
        self.transient(root)
        tk.Label(self, text="Your shop key", bg=BG, fg=GOLD, font=(SERIF, 16, "bold")).pack(anchor="w")
        steps = ("1. Press Copy key.\n"
                 "2. Press Open GitHub: it opens \"New repository secret\".\n"
                 "3. Name: DBNC_SHOP_KEY   Secret: paste (Ctrl+V)   then Add secret.\n\n"
                 "It's also saved in your shop folder under \"Keep private\". Don't share it or upload it: "
                 "anyone with it can unlock every shop item.")
        tk.Label(self, text=steps, bg=BG, fg=TEXT, font=(SERIF, 10), justify="left").pack(anchor="w", pady=(6, 8))
        e = tk.Entry(self, bg=PANEL, fg=BRIGHT, font=(MONO, 10), width=68, relief="flat", readonlybackground=PANEL)
        e.insert(0, key_hex)
        e.configure(state="readonly")
        e.pack(fill="x", ipady=4)
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", pady=(10, 0))

        def copy():
            self.clipboard_clear()
            self.clipboard_append(key_hex)

        for text, cmd in (("Copy key", copy),
                          ("Open GitHub", lambda: webbrowser.open(f"https://github.com/{REPO}/settings/secrets/actions/new")),
                          ("Done", self.destroy)):
            tk.Button(row, text=text, command=cmd, bg=GOLD, fg=BG, relief="flat", font=(SERIF, 10, "bold"),
                      padx=10, pady=4, cursor="hand2").pack(side="left", padx=(0, 8))


def self_test(path: str):
    """Exercise the bundled crypto without a window (the Windows build runs this on the .exe)."""
    import tempfile
    try:
        shop, buyer = core.new_private_key(), core.new_private_key()
        fk = os.urandom(32)
        assert core.unseal_file_key(shop, core.seal_file_key(core.public_bytes(shop), fk, 5), 5) == fk
        txid = os.urandom(32).hex()
        box = core.make_box(shop, core.public_bytes(buyer), txid, {"k": fk.hex()})
        assert core.open_box(buyer, core.public_bytes(shop), txid, box) == {"k": fk.hex()}
        with tempfile.TemporaryDirectory() as d:
            src, enc, out = (os.path.join(d, n) for n in ("a", "b", "c"))
            Path(src).write_bytes(os.urandom(3_000_000))
            info = core.encrypt_file(src, enc, fk)
            core.decrypt_file(enc, out, fk, info["sha256"])
        result = f"ok {VERSION}"
    except Exception as e:   # noqa: BLE001
        result = f"FAILED {e!r}"
    Path(path).write_text(result, encoding="utf8")
    return 0 if result.startswith("ok") else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seller", action="store_true")
    ap.add_argument("--regtest", action="store_true")
    ap.add_argument("--shop-url", default=os.environ.get("DBNC_SHOP_URL", SHOP_URL))
    ap.add_argument("--show-hidden", action="store_true")
    ap.add_argument("--seller-folder", default="")
    ap.add_argument("--self-test", default="", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test(args.self_test))
    shop = Shop("regtest" if args.regtest else "main", args.shop_url, args.show_hidden)
    root = tk.Tk()
    if args.seller:
        SellerWindow(root, shop, Path(args.seller_folder) if args.seller_folder else default_seller_dir())
    else:
        ShopWindow(root, shop)
    root.mainloop()


if __name__ == "__main__":
    main()
