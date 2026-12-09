"""Minimal RFC 6455 WebSocket (text frames, ping/pong, close, fragmentation) for asyncio streams."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import struct

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 1 << 20  # 1 MiB


class WSClosed(Exception):
    pass


def accept_key(client_key: str) -> str:
    return base64.b64encode(hashlib.sha1((client_key + GUID).encode()).digest()).decode()


def encode_frame(opcode: int, payload: bytes, mask: bool) -> bytes:
    head = bytes([0x80 | opcode])
    n = len(payload)
    mbit = 0x80 if mask else 0
    if n < 126:
        head += bytes([mbit | n])
    elif n < 65536:
        head += bytes([mbit | 126]) + struct.pack("!H", n)
    else:
        head += bytes([mbit | 127]) + struct.pack("!Q", n)
    if mask:
        key = os.urandom(4)
        payload = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
        return head + key + payload
    return head + payload


class WebSocket:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, is_client: bool):
        self.reader, self.writer, self.is_client = reader, writer, is_client
        self.closed = False
        self._send_lock = asyncio.Lock()

    async def _read_frame(self):
        b1, b2 = await self.reader.readexactly(2)
        fin, opcode = bool(b1 & 0x80), b1 & 0x0F
        if b1 & 0x70:
            raise WSClosed("reserved bits set")
        masked, n = bool(b2 & 0x80), b2 & 0x7F
        if masked == self.is_client:  # server must receive masked, client must receive unmasked
            raise WSClosed("masking violation")
        if n == 126:
            n = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        if n > MAX_MESSAGE or (opcode >= 8 and n > 125):
            raise WSClosed("frame too large")
        key = await self.reader.readexactly(4) if masked else b""
        data = await self.reader.readexactly(n)
        if masked:
            data = bytes(b ^ key[i % 4] for i, b in enumerate(data))
        return fin, opcode, data

    async def recv_text(self) -> str:
        buf, started = b"", False
        while True:
            try:
                fin, op, data = await self._read_frame()
            except (asyncio.IncompleteReadError, ConnectionError) as e:
                self.closed = True
                raise WSClosed("connection lost") from e
            if op == 0x9:
                await self._send(0xA, data)
                continue
            if op == 0xA:
                continue
            if op == 0x8:
                self.closed = True
                try:
                    await self._send(0x8, data[:2])
                except Exception:
                    pass
                raise WSClosed("closed by peer")
            if op in (0x1, 0x0):
                if (op == 0x1) == started:
                    raise WSClosed("bad fragmentation")
                started = True
                buf += data
                if len(buf) > MAX_MESSAGE:
                    raise WSClosed("message too large")
                if fin:
                    try:
                        return buf.decode("utf-8")
                    except UnicodeDecodeError as e:
                        raise WSClosed("invalid utf-8") from e
            else:
                raise WSClosed("binary/unknown frames unsupported")

    async def recv_json(self):
        text = await self.recv_text()
        try:
            return json.loads(text)
        except ValueError as e:
            raise WSClosed("invalid json") from e

    async def _send(self, opcode: int, payload: bytes):
        async with self._send_lock:
            self.writer.write(encode_frame(opcode, payload, self.is_client))
            await self.writer.drain()

    async def send_json(self, obj) -> None:
        if self.closed:
            raise WSClosed("closed")
        await self._send(0x1, json.dumps(obj, separators=(",", ":")).encode())

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                await self._send(0x8, struct.pack("!H", 1000))
            except Exception:
                pass
        try:
            self.writer.close()
        except Exception:
            pass


async def client_connect(host: str, port: int, path: str, headers: dict, ssl_ctx=None, server_hostname=None) -> WebSocket:
    reader, writer = await asyncio.open_connection(host, port, ssl=ssl_ctx, server_hostname=server_hostname if ssl_ctx else None)
    key = base64.b64encode(os.urandom(16)).decode()
    lines = [f"GET {path} HTTP/1.1", f"Host: {host}:{port}", "Upgrade: websocket", "Connection: Upgrade",
             f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13"]
    lines += [f"{k}: {v}" for k, v in headers.items()]
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
    await writer.drain()
    raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
    head = raw.decode("latin-1").split("\r\n")
    if " 101 " not in head[0]:
        writer.close()
        raise ConnectionError("websocket upgrade refused: " + head[0])
    hdrs = {h.split(":", 1)[0].strip().lower(): h.split(":", 1)[1].strip() for h in head[1:] if ":" in h}
    if hdrs.get("sec-websocket-accept") != accept_key(key):
        writer.close()
        raise ConnectionError("bad Sec-WebSocket-Accept")
    return WebSocket(reader, writer, is_client=True)
