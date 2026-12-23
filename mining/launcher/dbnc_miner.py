#!/usr/bin/env python3
# Copyright (c) 2026 The Dabn Coin developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""DBNC Miner: the Dabn Coin node, the mining gateway and XMRig in one program.

Press Start and it
  1. uses the Dabn Coin node that is already running (the wallet, with its RPC server on), or
     starts dabncoind.exe hidden in the background,
  2. runs the solo mining gateway inside this program (mining/gateway/dbnc-gateway.py), and
  3. runs XMRig hidden, pointed at that gateway, paying every block to your DBNC address.

Press Stop (or close the window) and all three stop again. Settings are kept next to the program
("DBNC Miner settings.json") when that folder is writable, otherwise in %LOCALAPPDATA%\\DabnCoin.
"""

import asyncio
import base64
import importlib.util
import json
import logging
import logging.handlers
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
from argparse import Namespace
from pathlib import Path
from tkinter import filedialog, messagebox

APP_NAME = "DBNC Miner"
WINDOWS = os.name == "nt"
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))


def coin_version() -> str:
    """DBNC Miner always carries the Dabn Coin version it was built with: the build writes it into
    version.txt (from CMakeLists.txt), and a copy run from the source tree reads CMakeLists.txt."""
    try:
        v = (RES_DIR / "version.txt").read_text(encoding="utf8").strip()
        if re.fullmatch(r"\d+\.\d+\.\d+(rc\d+)?", v):
            return v
    except OSError:
        pass
    try:
        text = (Path(__file__).resolve().parents[2] / "CMakeLists.txt").read_text(encoding="utf8")
        nums = [re.search(rf"set\(CLIENT_VERSION_{k} (\d+)\)", text).group(1) for k in ("MAJOR", "MINOR", "BUILD")]
        return ".".join(nums)
    except (OSError, IndexError, AttributeError):
        return "dev"


def node_version(net) -> str:
    """The Dabn Coin version of the node DBNC Miner is talking to, from getnetworkinfo ("/DabnCoin:1.0.4/")."""
    m = re.search(r"DabnCoin:([0-9][0-9.]*(?:rc\d+)?)", (net or {}).get("subversion", ""))
    return m.group(1) if m else ""


VERSION = coin_version()
COIN = 100_000_000

NETWORKS = {
    # name: (RPC port, P2P port, data subfolder, node flag)
    "main": (24199, 24200, "", None),
    "test": (34199, 34200, "testnet", "-testnet"),
    "regtest": (44199, 44200, "regtest", "-regtest"),
}
STRATUM_PORT = 3333
WEB_PORT = 8420

# XMRig is not shipped inside the Dabn Coin installer (Windows Security blocks installers that
# contain a miner). DBNC Miner downloads the official release when it is first needed and only
# uses it if its files match these checksums.
XMRIG_VERSION = "6.27.0"
XMRIG_URL = f"https://github.com/xmrig/xmrig/releases/download/v{XMRIG_VERSION}/xmrig-{XMRIG_VERSION}-windows-x64.zip"
XMRIG_SHA256 = {
    "xmrig.exe": "b4cb89df0aaa03aea57a4d91359c6a2ce6034b9ecc0c8d36f381e79d9b2b435c",
}

# Dabns Domain colours (the same as the gateway dashboard).
BG, PANEL, EDGE, TEXT, BRIGHT, MUTED, GOLD, BAD, GOOD = (
    "#1e1a14", "#2b251c", "#6b5e4a", "#d8c8a8", "#f3e6c8", "#9a8d75", "#ffcf3f", "#ff9a7a", "#b5d98a")
SERIF = "Georgia" if WINDOWS else "DejaVu Serif"
MONO = "Consolas" if WINDOWS else "DejaVu Sans Mono"

CREATE_NO_WINDOW = 0x08000000
log = logging.getLogger("dbnc-miner")


# ---------------------------------------------------------------------------------------------
# Paths and settings
# ---------------------------------------------------------------------------------------------

def _writable(folder: Path) -> bool:
    try:
        test = folder / ".dbnc-miner-write-test"
        test.write_text("ok")
        test.unlink()
        return True
    except OSError:
        return False


def settings_dir() -> Path:
    if _writable(APP_DIR):
        return APP_DIR
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DabnCoin"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _reg_value(key: str, name: str):
    if not WINDOWS:
        return None
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            continue
    return None


def default_datadir() -> str:
    """The data folder the Dabn Coin wallet uses (the one picked on its first start), else the default."""
    chosen = _reg_value(r"Software\DabnCoin\DabnCoin-Qt", "strDataDir")
    if chosen and os.path.isdir(chosen):
        return chosen
    if WINDOWS:
        return os.path.join(os.environ.get("LOCALAPPDATA", str(Path.home())), "DabnCoin")
    return os.path.expanduser("~/.dabncoin")


def install_dir():
    path = _reg_value(r"Software\Dabn Coin", "Path")
    return Path(path) if path else None


def find_node(setting: str) -> Path | None:
    exe = "dabncoind.exe" if WINDOWS else "dabncoind"
    candidates = [Path(setting)] if setting else []
    candidates += [APP_DIR / "node" / exe, APP_DIR / exe, APP_DIR.parent / "daemon" / exe]
    inst = install_dir()
    if inst:
        candidates += [inst / "daemon" / exe, inst / exe]
    if WINDOWS:
        candidates.append(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Dabn Coin" / "daemon" / exe)
    return next((c for c in candidates if c.is_file()), None)


def find_wallet() -> Path | None:
    for folder in (install_dir(), APP_DIR.parent):
        if folder and (folder / "dabncoin-qt.exe").is_file():
            return folder / "dabncoin-qt.exe"
    return None


def find_xmrig(setting: str) -> Path | None:
    exe = "xmrig.exe" if WINDOWS else "xmrig"
    candidates = [Path(setting)] if setting else []
    candidates += [APP_DIR / "xmrig" / exe, APP_DIR / exe, settings_dir() / "xmrig" / exe]
    return next((c for c in candidates if c.is_file()), None)


def download_xmrig() -> Path:
    """Downloads the official XMRig for Windows, checks its files and puts them next to the settings."""
    import hashlib
    import io
    import zipfile
    dest = settings_dir() / "xmrig"
    dest.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(XMRIG_URL, headers={"User-Agent": f"DBNC-Miner/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Could not download XMRig: {getattr(e, 'reason', e)}")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name, digest in XMRIG_SHA256.items():
            member = next((n for n in z.namelist() if n == name or n.endswith("/" + name)), None)
            if member is None:
                raise RuntimeError(f"{name} is missing from the XMRig download.")
            blob = z.read(member)
            if hashlib.sha256(blob).hexdigest() != digest:
                raise RuntimeError(f"{name} in the XMRig download does not match its known checksum, so it was not used.")
            try:
                (dest / name).write_bytes(blob)
            except OSError as e:
                raise RuntimeError(f"Could not save {name} ({e}). Windows Security may have blocked it.")
    time.sleep(2)
    exe = dest / "xmrig.exe"
    if not exe.is_file():
        raise RuntimeError("Windows Security removed xmrig.exe right after the download. Allow it in Windows Security > "
                           "Virus & threat protection > Protection history, or press \"Choose xmrig.exe…\".")
    return exe


def gateway_dir() -> Path:
    for d in (RES_DIR / "gateway", APP_DIR / "gateway", APP_DIR.parent / "gateway"):
        if (d / "dbnc-gateway.py").is_file():
            return d
    raise FileNotFoundError("the mining gateway (dbnc-gateway.py) is missing")


class Settings(dict):
    DEFAULTS = {
        "address": "",
        "worker": socket.gethostname()[:32],
        "cpu_percent": 100,
        "lan": False,
        "autostart": False,
        "network": "main",
        "datadir": "",
        "node": "",
        "xmrig": "",
    }

    def __init__(self):
        super().__init__(self.DEFAULTS)
        self.path = settings_dir() / "DBNC Miner settings.json"
        try:
            self.update(json.loads(self.path.read_text(encoding="utf8")))
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            self.path.write_text(json.dumps(self, indent=2), encoding="utf8")
        except OSError as e:
            log.warning("could not save settings: %s", e)

    @property
    def datadir(self) -> str:
        return self["datadir"] or default_datadir()


# ---------------------------------------------------------------------------------------------
# Node RPC
# ---------------------------------------------------------------------------------------------

class RPCError(Exception):
    pass


def rpc(settings: Settings, method: str, *params, timeout=8):
    port, _, sub, _ = NETWORKS[settings["network"]]
    cookie = os.path.join(settings.datadir, sub, ".cookie")
    try:
        with open(cookie, encoding="utf8") as f:
            auth = f.read().strip()
    except OSError:
        raise RPCError("node not running (no .cookie)")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/",
        data=json.dumps({"jsonrpc": "1.0", "id": "miner", "method": method, "params": list(params)}).encode(),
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
            raise RPCError(f"HTTP {e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise RPCError(str(getattr(e, "reason", e)))
    if reply.get("error"):
        raise RPCError(reply["error"].get("message", "RPC error"))
    return reply["result"]


# ---------------------------------------------------------------------------------------------
# Windows helpers: kill XMRig with the program, firewall rules
# ---------------------------------------------------------------------------------------------

class KillOnCloseJob:
    """A Windows job object: processes put in it end when DBNC Miner ends, even if it crashes."""

    def __init__(self):
        self.handle = None
        if not WINDOWS:
            return
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        self.k32 = k32
        self.handle = k32.CreateJobObjectW(None, None)
        info = EXTENDED()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(wintypes.HANDLE(self.handle), 9, ctypes.byref(info), ctypes.sizeof(info))

    def add(self, proc: subprocess.Popen):
        if self.handle:
            from ctypes import wintypes
            self.k32.AssignProcessToJobObject(wintypes.HANDLE(self.handle), wintypes.HANDLE(int(proc._handle)))


FW_GATEWAY_RULE = "DBNC Miner (mining gateway)"
FW_NODE_RULE = "Dabn Coin node"
FW_WALLET_RULE = "Dabn Coin wallet"


def firewall_rule_exists(name: str) -> bool:
    if not WINDOWS:
        return False
    try:
        r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={name}"],
                           capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=15)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def allow_in_firewall(node_exe: Path | None, wallet_exe: Path | None) -> bool:
    """Adds inbound Windows Firewall rules (asks for administrator rights with a Windows prompt).

    - DBNC Miner itself, TCP 3333 (miners) and 8420 (dashboard), from the local network only.
    - The node and the wallet, TCP 24200 (Dabn Coin peers), from anywhere.
    """
    me = sys.executable
    lines = ["@echo off",
             f'netsh advfirewall firewall delete rule name="{FW_GATEWAY_RULE}" >nul 2>&1',
             f'netsh advfirewall firewall add rule name="{FW_GATEWAY_RULE}" dir=in action=allow '
             f'program="{me}" protocol=TCP localport={STRATUM_PORT},{WEB_PORT} remoteip=LocalSubnet '
             f'profile=any enable=yes']
    for rule, exe in ((FW_NODE_RULE, node_exe), (FW_WALLET_RULE, wallet_exe)):
        if exe:
            lines += [f'netsh advfirewall firewall delete rule name="{rule}" >nul 2>&1',
                      f'netsh advfirewall firewall add rule name="{rule}" dir=in action=allow '
                      f'program="{exe}" protocol=TCP localport=24200 profile=any enable=yes']
    script = Path(tempfile.gettempdir()) / "dbnc-miner-firewall.cmd"
    script.write_text("\r\n".join(lines) + "\r\n", encoding="utf8")
    import ctypes
    SEE_MASK_NOCLOSEPROCESS = 0x40

    class SHELLEXECUTEINFO(ctypes.Structure):
        from ctypes import wintypes as w
        _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR),
                    ("lpFile", w.LPCWSTR), ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                    ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]

    sei = SHELLEXECUTEINFO()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = "cmd.exe"
    sei.lpParameters = f'/c "{script}"'
    sei.nShow = 0
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return False  # the Windows prompt was declined
    ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 30_000)
    ctypes.windll.kernel32.CloseHandle(sei.hProcess)
    return firewall_rule_exists(FW_GATEWAY_RULE)


# ---------------------------------------------------------------------------------------------
# The three parts
# ---------------------------------------------------------------------------------------------

def load_gateway_module():
    d = gateway_dir()
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
    spec = importlib.util.spec_from_file_location("dbnc_gateway", d / "dbnc-gateway.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, d


class Runner:
    """Starts and stops the node, the gateway and XMRig, and keeps their latest numbers."""

    SPEED = re.compile(r"speed 10s/60s/15m\s+(\S+)\s+(\S+)")
    ACCEPTED = re.compile(r"accepted \((\d+)/(\d+)\)")

    def __init__(self, settings: Settings, events: queue.Queue):
        self.s = settings
        self.events = events
        self.state = "stopped"
        self.node_proc = None
        self.own_node = False
        self.gw = None
        self.gw_loop = None
        self.gw_task = None
        self.gw_thread = None
        self.xmrig = None
        self.job = KillOnCloseJob()
        self.hashrate = None
        self.accepted = 0
        self.rejected = 0
        self.session_blocks = 0

    def emit(self, kind, *data):
        self.events.put((kind,) + data)

    # -- start ----------------------------------------------------------------------------------
    def start(self):
        if self.state != "stopped":
            return
        self.state = "starting"
        self.hashrate, self.accepted, self.rejected = None, 0, 0
        threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        try:
            self._start_node()
            self._check_address()
            self._start_gateway()
            self._start_xmrig()
            self.state = "running"
            log.info("Mining Dabn Coin to %s", self.s["address"])
        except Exception as e:  # noqa: BLE001 - show any failure on the screen
            log.error("%s", e)
            self.emit("error", str(e))
            self._stop()
            self.state = "stopped"
        self.emit("state")

    def _start_node(self):
        try:
            info = rpc(self.s, "getblockchaininfo", timeout=4)
            log.info("Using the Dabn Coin node that is already running (block %d).", info["blocks"])
            self.own_node = False
            return
        except RPCError:
            pass
        node = find_node(self.s["node"])
        if node is None:
            raise RuntimeError("dabncoind.exe was not found. Install Dabn Coin, or put DBNC Miner's node folder back.")
        datadir = self.s.datadir
        os.makedirs(datadir, exist_ok=True)
        args = [str(node), f"-datadir={datadir}", "-server=1", "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1",
                "-listenonion=0", "-printtoconsole=0"]
        flag = NETWORKS[self.s["network"]][3]
        if flag:
            args.append(flag)
        log.info("Starting the Dabn Coin node (%s)...", node.name)
        self.node_proc = subprocess.Popen(args, cwd=datadir, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL,
                                          creationflags=CREATE_NO_WINDOW if WINDOWS else 0)
        self.own_node = True
        deadline = time.time() + 300
        while time.time() < deadline:
            if self.node_proc.poll() is not None:
                raise RuntimeError(self._node_failure())
            try:
                info = rpc(self.s, "getblockchaininfo", timeout=4)
                log.info("Node running: block %d.", info["blocks"])
                return
            except RPCError as e:
                if "Loading" in str(e) or "Verifying" in str(e) or "Rewinding" in str(e):
                    pass
            time.sleep(1)
        raise RuntimeError("The node did not start within 5 minutes.")

    def _node_failure(self):
        sub = NETWORKS[self.s["network"]][2]
        try:
            with open(os.path.join(self.s.datadir, sub, "debug.log"), encoding="utf8", errors="replace") as f:
                tail = f.readlines()[-30:]
        except OSError:
            tail = []
        text = "".join(tail)
        if "Cannot obtain a lock" in text:
            return ("The Dabn Coin wallet already has the data folder open. Close the wallet, or turn on its "
                    "RPC server (server=1 in dabncoin.conf) so DBNC Miner can use it.")
        last = next((l.strip() for l in reversed(tail) if "Error" in l or "error" in l), "")
        return "The Dabn Coin node stopped while starting." + (f" {last}" if last else "")

    def _check_address(self):
        address = self.s["address"].strip()
        if not address:
            raise RuntimeError("Enter your DBNC address first (from the wallet's Receive tab).")
        try:
            info = rpc(self.s, "validateaddress", address)
        except RPCError as e:
            raise RuntimeError(f"Could not check the address: {e}")
        if not info.get("isvalid"):
            raise RuntimeError(f"{address} is not a valid DBNC address for this network.")

    def _start_gateway(self):
        mod, gdir = load_gateway_module()
        port, _, sub, _ = NETWORKS[self.s["network"]]
        host = "0.0.0.0" if self.s["lan"] else "127.0.0.1"
        args = Namespace(network=self.s["network"], rpc_url=f"http://127.0.0.1:{port}/", rpc_user=None,
                         rpc_password=None, rpc_cookie=os.path.join(self.s.datadir, sub, ".cookie"),
                         datadir=self.s.datadir, stratum_host=host, stratum_port=STRATUM_PORT, web_host=host,
                         web_port=WEB_PORT, start_diff=5000, min_diff=500, share_time=15, refresh=30,
                         idle_timeout=600, randomx_lib=str(gdir / ("randomx.dll" if WINDOWS else "librandomx.so"))
                         if (gdir / ("randomx.dll" if WINDOWS else "librandomx.so")).exists() else None,
                         no_verify=False, state_file=str(settings_dir() / f"gateway-{self.s['network']}.json"),
                         verbose=False)
        ready = threading.Event()
        failure = []

        def run():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self.gw_loop = loop
            try:
                self.gw = mod.Gateway(args)
                self.gw_task = loop.create_task(self.gw.run())
                ready.set()
                loop.run_until_complete(self.gw_task)
            except asyncio.CancelledError:
                pass
            except Exception as e:  # noqa: BLE001
                failure.append(e)
                log.error("Gateway stopped: %s", e)
            finally:
                ready.set()
                pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                for t in pending:
                    t.cancel()
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                if self.gw:
                    self.gw.rx_executor.shutdown(wait=False)
                loop.close()

        self.gw_thread = threading.Thread(target=run, name="gateway", daemon=True)
        self.gw_thread.start()
        ready.wait(60)
        deadline = time.time() + 60
        while time.time() < deadline:
            if failure or not self.gw_thread.is_alive():
                raise RuntimeError(f"The mining gateway did not start: {failure[0] if failure else 'stopped'}")
            try:
                socket.create_connection(("127.0.0.1", STRATUM_PORT), timeout=1).close()
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError(f"The mining gateway is not listening on port {STRATUM_PORT}.")

    def _start_xmrig(self):
        exe = find_xmrig(self.s["xmrig"])
        if exe is None:
            raise RuntimeError("xmrig.exe is missing. Windows Security may have removed it: open Windows Security > "
                               "Protection history and allow it, press Start to download it again, or press "
                               "\"Choose xmrig.exe…\".")
        config = {
            "autosave": False,
            "background": False,
            "colors": False,
            "title": False,
            "print-time": 10,
            "cpu": {"enabled": True, "huge-pages": True, "max-threads-hint": int(self.s["cpu_percent"])},
            # Never touch the CPU's MSRs: on Windows that needs the WinRing0 driver, which has a known
            # security hole. Without this XMRig prints "FAILED TO APPLY MSR MOD" at every start.
            "randomx": {"wrmsr": False, "rdmsr": False},
            "opencl": False,
            "cuda": False,
            "pools": [{"algo": "rx/0", "url": f"127.0.0.1:{STRATUM_PORT}",
                       "user": f"{self.s['address'].strip()}.{self.s['worker'] or 'pc'}",
                       "pass": "x", "keepalive": True, "tls": False}],
        }
        cfg = settings_dir() / "xmrig-dbnc.json"
        cfg.write_text(json.dumps(config, indent=2), encoding="utf8")
        log.info("Starting XMRig (%d%% of the processor)...", int(self.s["cpu_percent"]))
        try:
            self.xmrig = subprocess.Popen([str(exe), "-c", str(cfg), "--no-color"], cwd=str(exe.parent),
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          creationflags=CREATE_NO_WINDOW if WINDOWS else 0)
        except OSError as e:
            if getattr(e, "winerror", None) == 225 or "virus" in str(e).lower():
                raise RuntimeError(
                    f"Windows Security blocked {exe} (it treats every cryptocurrency miner as potentially unwanted).\n\n"
                    "Either allow it in Windows Security > Virus & threat protection > Protection history, or press "
                    "\"Choose xmrig.exe…\" and pick an XMRig that Windows already allows.") from e
            raise
        self.job.add(self.xmrig)
        threading.Thread(target=self._read_xmrig, args=(self.xmrig,), name="xmrig-output", daemon=True).start()

    def _read_xmrig(self, proc):
        xlog = logging.getLogger("xmrig")
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf8", "replace").rstrip()
            line = re.sub(r"\x1b\[[0-9;]*m", "", line)
            if not line:
                continue
            m = self.SPEED.search(line)
            if m:
                for v in (m.group(1), m.group(2)):
                    try:
                        self.hashrate = float(v)
                        break
                    except ValueError:
                        continue
            m = self.ACCEPTED.search(line)
            if m:
                self.accepted, self.rejected = int(m.group(1)), int(m.group(2))
                continue  # too many to show
            if " new job " in line:
                continue
            xlog.info("%s", line.split("]", 1)[-1].strip() if line.startswith("[") else line)
        code = proc.wait()
        if self.state in ("running", "starting") and proc is self.xmrig:
            log.error("XMRig stopped (exit code %s).", code)
            self.emit("error", "XMRig stopped by itself. If Windows Security removed it, allow it in "
                               "Protection history, then press Start again.")
            self.stop()

    # -- stop -----------------------------------------------------------------------------------
    def stop(self, then=None):
        if self.state in ("stopped", "stopping"):
            if then:
                then()
            return
        self.state = "stopping"
        self.emit("state")

        def work():
            self._stop()
            self.state = "stopped"
            self.emit("state")
            if then:
                then()

        threading.Thread(target=work, daemon=True).start()

    def _stop(self):
        proc, self.xmrig = self.xmrig, None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self.gw_loop and self.gw_task and not self.gw_task.done():
            self.gw_loop.call_soon_threadsafe(self.gw_task.cancel)
        if self.gw_thread:
            self.gw_thread.join(15)
        self.gw = self.gw_loop = self.gw_task = self.gw_thread = None
        if self.own_node and self.node_proc and self.node_proc.poll() is None:
            log.info("Stopping the Dabn Coin node...")
            try:
                rpc(self.s, "stop")
            except RPCError:
                self.node_proc.terminate()
            try:
                self.node_proc.wait(120)
            except subprocess.TimeoutExpired:
                self.node_proc.kill()
        self.node_proc, self.own_node = None, False
        self.hashrate = None
        log.info("Stopped.")

    # -- numbers --------------------------------------------------------------------------------
    def gateway_stats(self):
        if not (self.gw and self.gw_loop and self.gw_loop.is_running()):
            return None

        async def get():
            return self.gw.stats()
        try:
            return asyncio.run_coroutine_threadsafe(get(), self.gw_loop).result(3)
        except Exception:  # noqa: BLE001
            return None


# ---------------------------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------------------------

class QueueHandler(logging.Handler):
    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(("log", record.levelno, self.format(record)))


def fmt_rate(h):
    if h is None:
        return "–"
    for unit, scale in (("MH/s", 1e6), ("kH/s", 1e3)):
        if h >= scale:
            return f"{h / scale:,.2f} {unit}"
    return f"{h:,.0f} H/s"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.s = Settings()
        self.events = queue.Queue()
        self.runner = Runner(self.s, self.events)
        self.closing = False
        self.banner_until = 0

        handler = QueueHandler(self.events)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        logfile = logging.handlers.RotatingFileHandler(settings_dir() / "DBNC Miner.log", maxBytes=1_000_000,
                                                       backupCount=2, encoding="utf8")
        logfile.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root_log = logging.getLogger()
        root_log.setLevel(logging.INFO)
        root_log.addHandler(handler)
        root_log.addHandler(logfile)

        self.build()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(200, self.pump)
        self.root.after(1000, self.poll)
        threading.Thread(target=self.check_firewall, daemon=True).start()
        log.info("DBNC Miner %s. Data folder: %s", VERSION, self.s.datadir)
        if self.s["autostart"] and self.s["address"]:
            self.root.after(800, self.toggle)

    # -- layout ---------------------------------------------------------------------------------
    def panel(self, parent, title=None, **grid):
        f = tk.Frame(parent, bg=PANEL, highlightbackground=EDGE, highlightthickness=2, padx=14, pady=10)
        f.grid(sticky="nsew", padx=6, pady=6, **grid)
        if title:
            tk.Label(f, text=title, bg=PANEL, fg=GOLD, font=(SERIF, 13, "bold")).pack(anchor="w")
        return f

    def tile(self, parent, col, label):
        f = self.panel(parent, row=0, column=col)
        tk.Label(f, text=label, bg=PANEL, fg=MUTED, font=(SERIF, 10)).pack(anchor="w")
        value = tk.Label(f, text="–", bg=PANEL, fg=BRIGHT, font=(SERIF, 17, "bold"))
        value.pack(anchor="w")
        hint = tk.Label(f, text="", bg=PANEL, fg=MUTED, font=(SERIF, 9))
        hint.pack(anchor="w")
        parent.grid_columnconfigure(col, weight=1, uniform="tiles")
        return value, hint

    def button(self, parent, text, cmd, big=False):
        return tk.Button(parent, text=text, command=cmd, bg=GOLD, fg=BG, activebackground="#ffe07a",
                         activeforeground=BG, relief="flat", bd=0, cursor="hand2",
                         font=(SERIF, 15 if big else 10, "bold"), padx=18 if big else 10, pady=8 if big else 4)

    def build(self):
        r = self.root
        r.title(f"{APP_NAME} - Dabns Domain")
        r.configure(bg=BG)
        r.minsize(760, 560)
        small = r.winfo_screenheight() < 900
        for icon in (RES_DIR / "dabncoin.ico", APP_DIR / "dabncoin.ico"):
            if WINDOWS and icon.exists():
                try:
                    r.iconbitmap(default=str(icon))
                except tk.TclError:
                    pass
                break

        top = tk.Frame(r, bg=BG, padx=16, pady=8 if small else 12)
        top.pack(fill="x")
        for png in (RES_DIR / "dabncoin64.png", APP_DIR / "dabncoin64.png",
                    APP_DIR.parent.parent / "share" / "pixmaps" / "dabncoin64.png"):
            if png.exists():
                self.logo = tk.PhotoImage(file=str(png))
                tk.Label(top, image=self.logo, bg=BG).pack(side="left", padx=(0, 12))
                break
        brand = tk.Frame(top, bg=BG)
        brand.pack(side="left", fill="x", expand=True)
        tk.Label(brand, text="DBNC MINER", bg=BG, fg=GOLD, font=(SERIF, 26, "bold")).pack(anchor="w")
        tk.Label(brand, text="Dabn Coin node, gateway and miner in one · Dabns Domain", bg=BG, fg=TEXT,
                 font=(SERIF, 11)).pack(anchor="w")
        self.go = self.button(top, "Start mining", self.toggle, big=True)
        self.go.pack(side="right")

        self.banner = tk.Label(r, text="", bg=BG, fg=BG, font=(SERIF, 14 if small else 16, "bold"), pady=2)
        self.banner.pack(fill="x", padx=16)

        tiles = tk.Frame(r, bg=BG, padx=10)
        tiles.pack(fill="x")
        self.t_status, self.h_status = self.tile(tiles, 0, "Status")
        self.t_speed, self.h_speed = self.tile(tiles, 1, "Your speed")
        self.t_blocks, self.h_blocks = self.tile(tiles, 2, "Blocks found here")
        self.t_net, self.h_net = self.tile(tiles, 3, "Network")

        mid = tk.Frame(r, bg=BG, padx=10)
        mid.pack(fill="x")
        mid.grid_columnconfigure(0, weight=1)
        cfg = self.panel(mid, "Settings", row=0, column=0)
        row = tk.Frame(cfg, bg=PANEL)
        row.pack(fill="x", pady=(6, 2))
        tk.Label(row, text="Rewards go to", bg=PANEL, fg=TEXT, font=(SERIF, 10)).pack(side="left")
        self.addr = tk.Entry(row, bg=BG, fg=GOLD, insertbackground=GOLD, relief="flat", font=(MONO, 10), width=48,
                             disabledbackground=BG, disabledforeground=MUTED)
        self.addr.insert(0, self.s["address"])
        self.addr.pack(side="left", padx=8, fill="x", expand=True, ipady=3)
        row2 = tk.Frame(cfg, bg=PANEL)
        row2.pack(fill="x", pady=4)
        tk.Label(row2, text="Processor use", bg=PANEL, fg=TEXT, font=(SERIF, 10)).pack(side="left")
        self.cpu = tk.Scale(row2, from_=10, to=100, resolution=10, orient="horizontal", length=220, bg=PANEL,
                            fg=BRIGHT, troughcolor=BG, highlightthickness=0, activebackground=GOLD,
                            font=(SERIF, 9), command=lambda v: None)
        self.cpu.set(int(self.s["cpu_percent"]))
        self.cpu.pack(side="left", padx=8)
        tk.Label(row2, text="%  (applies the next time you start)", bg=PANEL, fg=MUTED,
                 font=(SERIF, 9)).pack(side="left")
        row3 = tk.Frame(cfg, bg=PANEL)
        row3.pack(fill="x", pady=2)
        self.lan = tk.BooleanVar(value=bool(self.s["lan"]))
        self.auto = tk.BooleanVar(value=bool(self.s["autostart"]))
        for var, text in ((self.lan, "Let other PCs on my network mine here"),
                          (self.auto, "Start mining when DBNC Miner opens")):
            tk.Checkbutton(row3, text=text, variable=var, bg=PANEL, fg=TEXT, selectcolor=BG,
                           activebackground=PANEL, activeforeground=BRIGHT, font=(SERIF, 10),
                           command=self.save_settings).pack(side="left", padx=(0, 18))

        tools = tk.Frame(cfg, bg=PANEL)
        tools.pack(fill="x", pady=(8, 0))
        self.button(tools, "Open dashboard", lambda: webbrowser.open(f"http://127.0.0.1:{WEB_PORT}/")).pack(
            side="left")
        self.fw_button = self.button(tools, "Allow in Windows Firewall", self.firewall)
        self.fw_button.pack(side="left", padx=8)
        self.button(tools, "Choose xmrig.exe…", self.choose_xmrig).pack(side="left")
        self.button(tools, "Open folder", self.open_folder).pack(side="left", padx=8)
        self.fw_label = tk.Label(cfg, text="", bg=PANEL, fg=MUTED, font=(SERIF, 9))
        self.fw_label.pack(anchor="w", pady=(4, 0))

        logp = tk.Frame(r, bg=BG, padx=10)
        logp.pack(fill="both", expand=True)
        logp.grid_columnconfigure(0, weight=1)
        logp.grid_rowconfigure(0, weight=1)
        lp = self.panel(logp, "Log", row=0, column=0)
        self.log = tk.Text(lp, bg=BG, fg=MUTED, font=(MONO, 9), height=6 if small else 10, relief="flat", wrap="word",
                           state="disabled", insertbackground=GOLD)
        self.log.pack(fill="both", expand=True, pady=(6, 0))
        self.log.tag_configure("err", foreground=BAD)
        self.log.tag_configure("gold", foreground=GOLD)
        self.footer = tk.Label(r, text=self.footer_text(""), bg=BG, fg=MUTED, font=(SERIF, 9))
        self.footer.pack(pady=(0, 8))

    @staticmethod
    def footer_text(node: str) -> str:
        text = f"Dabn Coin · 4.2 DBNC per block · {APP_NAME} {VERSION}"
        return text + (f" · node {node}" if node else "")

    # -- actions --------------------------------------------------------------------------------
    def save_settings(self):
        self.s["address"] = self.addr.get().strip()
        self.s["cpu_percent"] = int(self.cpu.get())
        self.s["lan"] = bool(self.lan.get())
        self.s["autostart"] = bool(self.auto.get())
        self.s.save()

    def toggle(self):
        if self.runner.state == "stopped":
            self.save_settings()
            if not self.s["address"]:
                messagebox.showinfo(APP_NAME, "Enter your DBNC address first. In the Dabn Coin wallet: Receive > "
                                              "Create new receiving address, then Copy Address.")
                return
            if find_xmrig(self.s["xmrig"]) is None:
                self.get_xmrig()
                return
            self.runner.start()
        elif self.runner.state in ("running", "starting"):
            self.runner.stop()
        self.refresh_button()

    def refresh_button(self):
        st = self.runner.state
        self.go.configure(text={"stopped": "Start mining", "starting": "Starting…", "running": "Stop mining",
                                "stopping": "Stopping…"}[st],
                          state="normal" if st in ("stopped", "running", "starting") else "disabled")
        self.addr.configure(state="normal" if st == "stopped" else "disabled")

    def firewall(self):
        if not WINDOWS:
            messagebox.showinfo(APP_NAME, "The firewall button is for Windows.")
            return
        if not messagebox.askyesno(APP_NAME, "Add Windows Firewall rules so other PCs can reach DBNC Miner?\n\n"
                                             "• DBNC Miner: ports 3333 and 8420, from your own network only\n"
                                             "• Dabn Coin node and wallet: port 24200, for Dabn Coin peers\n\n"
                                             "Windows will ask for administrator permission."):
            return
        self.fw_label.configure(text="Waiting for the Windows permission prompt…")

        def work():
            ok = allow_in_firewall(find_node(self.s["node"]), find_wallet())
            self.events.put(("firewall", ok, True))
        threading.Thread(target=work, daemon=True).start()

    def get_xmrig(self):
        if not messagebox.askyesno(
                APP_NAME, f"DBNC Miner uses XMRig, a free open-source miner, for the hashing.\n\n"
                          f"Download the official XMRig {XMRIG_VERSION} from github.com/xmrig now? About 4 MB; its files "
                          "are checked against known checksums before use.\n\nWindows Security may block it as a "
                          "\"potentially unwanted\" app; the README explains how to allow it.\n\nTo use an XMRig you "
                          "already have, press No, then \"Choose xmrig.exe…\"."):
            return
        self.go.configure(text="Getting XMRig…", state="disabled")

        def work():
            try:
                path = download_xmrig()
                log.info("XMRig %s saved to %s", XMRIG_VERSION, path)
                self.events.put(("xmrig_ready",))
            except Exception as e:  # noqa: BLE001
                log.error("%s", e)
                self.events.put(("error", str(e)))
                self.events.put(("state",))
        threading.Thread(target=work, daemon=True).start()

    def check_firewall(self):
        self.events.put(("firewall", firewall_rule_exists(FW_GATEWAY_RULE), False))

    def choose_xmrig(self):
        path = filedialog.askopenfilename(title="Choose xmrig.exe",
                                          filetypes=[("XMRig", "xmrig.exe" if WINDOWS else "xmrig"), ("All", "*")])
        if path:
            self.s["xmrig"] = path
            self.s.save()
            log.info("XMRig: %s", path)

    def open_folder(self):
        folder = str(settings_dir())
        if WINDOWS:
            os.startfile(folder)  # noqa: S606 - opens Explorer on our own folder
        else:
            webbrowser.open(folder)

    def on_close(self):
        if self.closing:
            return
        self.closing = True
        self.save_settings()
        if self.runner.state == "stopped":
            self.root.destroy()
            return
        self.root.title(f"{APP_NAME} - stopping…")
        self.runner.stop(then=lambda: self.events.put(("quit",)))

    # -- updates --------------------------------------------------------------------------------
    def add_log(self, level, text):
        tag = "err" if level >= logging.WARNING else ("gold" if "BLOCK FOUND" in text else "")
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > 400:
            self.log.delete("1.0", f"{lines - 400}.0")
        self.log.see("end")
        self.log.configure(state="disabled")
        if "BLOCK FOUND" in text:
            self.runner.session_blocks += 1
            m = re.search(r"at height (\d+)", text)
            amount = re.search(r"\(([\d.]+) DBNC\)", text)
            reward = f"+{float(amount.group(1)):g} DBNC" if amount else ""
            self.banner.configure(text=f"BLOCK FOUND{' at height ' + m.group(1) if m else ''}  ·  {reward}",
                                  bg=GOLD, fg=BG)
            self.banner_until = time.time() + 12

    def pump(self):
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "log":
                    self.add_log(ev[1], ev[2])
                elif kind == "state":
                    self.refresh_button()
                elif kind == "error":
                    if not self.closing:
                        messagebox.showerror(APP_NAME, ev[1])
                elif kind == "firewall":
                    ok, asked = ev[1], ev[2]
                    self.fw_label.configure(
                        text="Windows Firewall: DBNC Miner and Dabn Coin are allowed." if ok else
                        ("Windows Firewall: not changed." if asked else
                         "Windows Firewall: not set up (only needed for other PCs or a public node)."),
                        fg=GOOD if ok else MUTED)
                elif kind == "xmrig_ready":
                    if self.runner.state == "stopped" and not self.closing:
                        self.runner.start()
                        self.refresh_button()
                elif kind == "quit":
                    self.root.destroy()
                    return
        except queue.Empty:
            pass
        if self.banner_until and time.time() > self.banner_until:
            self.banner.configure(text="", bg=BG)
            self.banner_until = 0
        self.root.after(200, self.pump)

    def poll(self):
        threading.Thread(target=self._poll, daemon=True).start()
        self.root.after(3000, self.poll)

    def _poll(self):
        st = self.runner.state
        chain = net = None
        try:
            chain = rpc(self.s, "getblockchaininfo", timeout=3)
            net = rpc(self.s, "getnetworkinfo", timeout=3)
        except RPCError:
            pass
        gw = self.runner.gateway_stats()
        self.root.after(0, self.show, st, chain, net, gw)

    def show(self, st, chain, net, gw):
        if self.closing:
            return
        names = {"stopped": ("Stopped", MUTED), "starting": ("Starting…", GOLD), "running": ("Mining", GOOD),
                 "stopping": ("Stopping…", GOLD)}
        text, colour = names[st]
        self.t_status.configure(text=text, fg=colour)
        node = node_version(net)
        self.footer.configure(text=self.footer_text(node), fg=MUTED if node in ("", VERSION) else GOLD)
        if chain:
            peers = net["connections"] if net else 0
            self.h_status.configure(text=f"block {chain['blocks']:,} · {peers} peer{'s' if peers != 1 else ''}"
                                         + ("" if self.runner.own_node or st == "stopped" else " · wallet's node"))
        else:
            self.h_status.configure(text="node not running")
        self.t_speed.configure(text=fmt_rate(self.runner.hashrate) if st == "running" else "–")
        self.h_speed.configure(text=f"{self.runner.accepted} shares · {self.runner.rejected} rejected"
                               if st == "running" else "")
        if gw:
            found = gw["gateway"]["blocks_found"]
            self.t_blocks.configure(text=f"{found:,}")
            rewards = gw["gateway"].get("rewards_found", found * 4.2)
            self.h_blocks.configure(text=f"{rewards:,.1f} DBNC · {self.runner.session_blocks} now")
            n = gw["network"]
            diff = n.get("difficulty") or 0
            nh = max(n.get("hashrate") or 0, gw["gateway"]["hashrate"] or 0)
            self.t_net.configure(text=fmt_rate(nh))
            self.h_net.configure(text=f"difficulty {diff:,.0f}")
        elif chain:
            self.t_net.configure(text=f"block {chain['blocks']:,}")
            self.h_net.configure(text=f"difficulty {chain.get('difficulty', 0):,.0f}")
        else:
            self.t_net.configure(text="–")
            self.h_net.configure(text="")
        self.refresh_button()


def single_instance():
    """Only one DBNC Miner at a time (they would fight over the same ports)."""
    if not WINDOWS:
        return True
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\DabnCoinDBNCMiner")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main():
    if WINDOWS:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    if not single_instance():
        root.withdraw()
        messagebox.showinfo(APP_NAME, "DBNC Miner is already running.")
        return
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
