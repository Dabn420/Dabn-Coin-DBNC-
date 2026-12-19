#!/usr/bin/env python3
"""Connects to a Dabn Coin node, does the version handshake and prints what the node says.

Usage: p2pcheck.py host:port [host:port ...]
"""
import hashlib
import socket
import struct
import sys
import time

MAGIC = bytes.fromhex("dbe5c0b4")  # Dabn Coin main network


def dsha(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def msg(cmd, payload=b""):
    return MAGIC + cmd.encode().ljust(12, b"\0") + struct.pack("<I", len(payload)) + dsha(payload)[:4] + payload


def netaddr(ip="0.0.0.0", port=0):
    return struct.pack("<Q", 0) + b"\0" * 10 + b"\xff\xff" + socket.inet_aton(ip) + struct.pack(">H", port)


def version_payload():
    return (struct.pack("<iQq", 70016, 0, int(time.time())) + netaddr() + netaddr()
            + struct.pack("<Q", 0x5eed) + b"\x0f/dbnc-check:1/" + struct.pack("<i", 0) + b"\0")


def recv_msg(s):
    head = b""
    while len(head) < 24:
        chunk = s.recv(24 - len(head))
        if not chunk:
            raise EOFError("connection closed")
        head += chunk
    if head[:4] != MAGIC:
        raise ValueError("wrong network magic " + head[:4].hex())
    cmd = head[4:16].rstrip(b"\0").decode()
    n = struct.unpack("<I", head[16:20])[0]
    body = b""
    while len(body) < n:
        chunk = s.recv(n - len(body))
        if not chunk:
            raise EOFError("connection closed")
        body += chunk
    return cmd, body


def check(target):
    host, port = target.rsplit(":", 1)
    t0 = time.time()
    s = socket.create_connection((host, int(port)), timeout=10)
    s.settimeout(10)
    s.sendall(msg("version", version_payload()))
    while True:
        cmd, body = recv_msg(s)
        if cmd == "version":
            ver = struct.unpack("<i", body[:4])[0]
            ualen = body[80]
            ua = body[81:81 + ualen].decode(errors="replace")
            height = struct.unpack("<i", body[81 + ualen:85 + ualen])[0]
            ms = int((time.time() - t0) * 1000)
            print(f"OK {target}: {ua} protocol {ver}, block height {height}, {ms} ms")
            s.sendall(msg("verack"))
            s.close()
            return True


ok = True
for t in sys.argv[1:]:
    try:
        check(t)
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"FAIL {t}: {type(e).__name__}: {e}")
sys.exit(0 if ok else 1)
