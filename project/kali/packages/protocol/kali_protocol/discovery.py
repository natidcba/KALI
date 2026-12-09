"""LAN discovery client (UDP). The server side lives in kali_control_plane.discovery.
Discovery only tells you WHERE a KALI server is (name, URL, certificate fingerprint). It grants nothing: pairing still needs the
one-time code AND approval on the PC. Browsers cannot send UDP, so this is for the native app / PC agent."""
from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.parse

PORT = 8766
PREFIX = b"KALI-DISCOVER/1 "
PROBE_SIZE = 512            # probes are padded to this size and replies must be smaller: the server can never amplify traffic
_NONCE = re.compile(rb"^[A-Za-z0-9]{16,32}$")
_URL = re.compile(r"^https?://[A-Za-z0-9._\-\[\]:]{1,100}$")


def make_probe(nonce: bytes | None = None) -> tuple[bytes, bytes]:
    nonce = nonce or os.urandom(12).hex().encode()          # 24 hex chars
    return (PREFIX + nonce).ljust(PROBE_SIZE, b" "), nonce


def parse_reply(data: bytes, nonce: bytes) -> dict | None:
    """Accept only a well-formed reply that echoes OUR nonce (an attacker who can't see the probe can't forge one)."""
    try:
        d = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict) or d.get("service") != "kali" or d.get("v") != 1 or d.get("nonce") != nonce.decode():
        return None
    url, name, fp = d.get("url"), d.get("name"), d.get("tls_sha256")
    if not isinstance(url, str) or not _URL.match(url) or urllib.parse.urlsplit(url).hostname is None:
        return None
    if not isinstance(name, str) or not (1 <= len(name) <= 64) or any(ord(c) < 32 for c in name):
        return None
    if fp is not None and not (isinstance(fp, str) and re.fullmatch(r"[a-f0-9]{64}", fp)):
        return None
    return {"name": name, "url": url, "tls_sha256": fp}


def discover(timeout: float = 1.5, port: int = PORT, targets=("255.255.255.255",), now=time.monotonic) -> list[dict]:
    probe, nonce = make_probe()
    found: dict[str, dict] = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("", 0))
        for t in targets:
            try:
                s.sendto(probe, (t, port))
            except OSError:
                pass
        end = now() + timeout
        while (left := end - now()) > 0:
            s.settimeout(left)
            try:
                data, _ = s.recvfrom(2048)
            except (socket.timeout, OSError):
                break
            r = parse_reply(data, nonce)
            if r:
                found[r["url"]] = r
    finally:
        s.close()
    return list(found.values())
