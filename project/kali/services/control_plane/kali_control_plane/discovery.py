"""Opt-in LAN discovery responder (start with --discovery --advertise-url URL). Answers exact probes only; see kali_protocol.discovery."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import ssl
import time

from kali_protocol import discovery as proto

from .security import SlidingWindowLimiter

_NONCE = re.compile(rb"^[A-Za-z0-9]{16,32}$")


def cert_fingerprint(cert_path: str | None) -> str | None:
    if not cert_path:
        return None
    with open(cert_path) as f:
        der = ssl.PEM_cert_to_DER_cert(f.read())
    return hashlib.sha256(der).hexdigest()


class DiscoveryResponder(asyncio.DatagramProtocol):
    def __init__(self, name: str, url: str, tls_sha256: str | None = None, clock=time.time):
        self.name, self.url, self.tls = name[:64], url, tls_sha256
        self.limit = SlidingWindowLimiter(5, 10, clock)      # per source address
        self.transport = None
        self.answered = 0

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data: bytes, addr):
        ip = addr[0]
        if len(data) != proto.PROBE_SIZE or not data.startswith(proto.PREFIX) or not self.limit.allowed(ip):
            return                                           # silence: nothing to learn from probing it with junk
        self.limit.record(ip)
        nonce = data[len(proto.PREFIX):].rstrip(b" ")
        if not _NONCE.match(nonce):
            return
        reply = json.dumps({"v": 1, "service": "kali", "name": self.name, "url": self.url, "tls_sha256": self.tls, "nonce": nonce.decode()},
                           separators=(",", ":")).encode()
        if len(reply) >= len(data):                          # never answer with more bytes than we received (no amplification)
            return
        self.transport.sendto(reply, addr)
        self.answered += 1


async def start_discovery(host: str, port: int, name: str, url: str, tls_sha256: str | None = None, clock=time.time):
    loop = asyncio.get_running_loop()
    transport, proto_obj = await loop.create_datagram_endpoint(lambda: DiscoveryResponder(name, url, tls_sha256, clock), local_addr=(host, port))
    return transport, proto_obj
