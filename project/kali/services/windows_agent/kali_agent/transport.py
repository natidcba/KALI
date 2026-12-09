"""Outbound authenticated WebSocket to the control plane. The agent never listens on a network port."""
from __future__ import annotations

import asyncio
import logging
import random
import ssl
import time
from typing import Callable

from kali_protocol import crypto
from kali_protocol.client import SignedClient, ws_target
from kali_protocol.crypto import KeyPair
from kali_protocol.tools import PERMISSIONS
from kali_protocol.wsframe import WSClosed, client_connect

from . import __version__
from .executor import Executor
from .store import AgentStore
from .tools import HANDLERS

log = logging.getLogger("kali.agent.transport")
PairingHandler = Callable[[dict], tuple[bool, list]]


class AgentTransport:
    def __init__(self, store: AgentStore, executor: Executor, kp: KeyPair, agent_id: str, server_url: str,
                 ca_file: str | None = None, pairing_handler: PairingHandler | None = None, on_event: Callable[[str, dict], None] | None = None,
                 clock=time.time):
        self.store, self.ex, self.kp, self.agent_id, self.server_url = store, executor, kp, agent_id, server_url
        self.ca_file, self.clock = ca_file, clock
        self.pairing_handler = pairing_handler or (lambda info: (False, []))  # no UI attached => deny
        self.on_event = on_event or (lambda kind, data: None)
        self.connected = False
        self._stop = asyncio.Event()
        self._handled_pairings: set[str] = set()
        self._ws = None
        self._tasks: set[asyncio.Task] = set()

    def status(self) -> dict:
        return {"connected": self.connected, "paused": self.store.paused, "active_sessions": sorted(self.ex.sessions), "last_action": self.ex.last_action}

    async def stop(self):
        self._stop.set()
        if self._ws:
            await self._ws.close()

    async def run_forever(self):
        delay = 1.0
        while not self._stop.is_set():
            try:
                await self._session()
                delay = 1.0
            except (OSError, ConnectionError, WSClosed, asyncio.TimeoutError, ssl.SSLError) as e:
                self.on_event("disconnected", {"reason": type(e).__name__})
            finally:
                self.connected = False
                self.ex.sessions.clear()
            if self._stop.is_set():
                break
            try:
                await asyncio.wait_for(self._stop.wait(), delay + random.random())
            except asyncio.TimeoutError:
                pass
            delay = min(delay * 2, 30.0)

    async def _session(self):
        host, port, tls = ws_target(self.server_url)
        ctx = ssl.create_default_context(cafile=self.ca_file) if tls else None
        ts, nonce = int(self.clock()), crypto.new_nonce()
        sig = self.kp.sign(crypto.request_signing_string("GET", "/ws/agent", self.agent_id, ts, nonce, b""))
        ws = await client_connect(host, port, "/ws/agent", {"X-Kali-Device": self.agent_id, "X-Kali-Timestamp": str(ts),
                                                            "X-Kali-Nonce": nonce, "X-Kali-Signature": sig}, ctx, host)
        self._ws = ws
        hb = None
        try:
            while not self._stop.is_set():
                msg = await ws.recv_json()
                if not isinstance(msg, dict):
                    continue
                t = msg.get("type")
                if t == "session.accepted":
                    self.connected = True
                    await ws.send_json({"type": "agent.hello", "version": __version__, "tools": sorted(HANDLERS)})
                    hb = asyncio.create_task(self._heartbeat(ws, float(msg.get("heartbeat_s", 15))))
                    self.on_event("connected", {})
                elif t in ("command.request", "command.confirm"):
                    self._spawn(self._run_command(ws, t, msg.get("envelope")))
                elif t == "pairing.requested":
                    self._spawn(self._on_pairing_request(msg))
                elif t == "pairing.active" and isinstance(msg.get("phone_id"), str):
                    if self.store.activate_phone(msg["phone_id"]):
                        self.store.audit("pairing.active", {}, msg["phone_id"])
                        self.on_event("pairing_active", {"phone_id": msg["phone_id"]})
                elif t == "pairing.revoked" and isinstance(msg.get("phone_id"), str):
                    self.store.revoke_phone(msg["phone_id"])
                    self.ex.sessions.discard(msg["phone_id"])
                    self.store.audit("pairing.revoked", {}, msg["phone_id"])
                    self.on_event("pairing_revoked", {"phone_id": msg["phone_id"]})
                elif t == "session.started" and isinstance(msg.get("phone_id"), str):
                    phone = self.store.get_phone(msg["phone_id"])
                    if phone and phone["state"] == "active":
                        self.ex.sessions.add(msg["phone_id"])
                        self.store.audit("session.started", {}, msg["phone_id"])
                        self.on_event("session_started", {"phone": phone["name"]})
                elif t == "session.ended" and isinstance(msg.get("phone_id"), str):
                    self.ex.sessions.discard(msg["phone_id"])
                    self.store.audit("session.ended", {}, msg["phone_id"])
                    self.on_event("session_ended", {"phone_id": msg["phone_id"]})
        finally:
            if hb:
                hb.cancel()
            for tk in list(self._tasks):
                tk.cancel()
            await ws.close()

    def _spawn(self, coro):
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _heartbeat(self, ws, every: float):
        while True:
            await asyncio.sleep(max(1.0, every))
            await ws.send_json({"type": "agent.heartbeat", "paused": self.store.paused})

    async def _run_command(self, ws, kind: str, envelope):
        fn = self.ex.handle if kind == "command.request" else self.ex.handle_confirm
        result = await asyncio.to_thread(fn, envelope)
        if result is not None:
            self.on_event("command", {"kind": kind})
            await ws.send_json({"type": "command.result", "envelope": result})

    async def _on_pairing_request(self, msg: dict):
        pid, phone = msg.get("pairing_id"), msg.get("phone") or {}
        if not isinstance(pid, str) or pid in self._handled_pairings or not crypto.valid_public_key(phone.get("public_key", "")):
            return
        self._handled_pairings.add(pid)
        requested = [s for s in msg.get("requested_scopes", []) if s in PERMISSIONS]
        info = {"pairing_id": pid, "phone_id": phone.get("id"), "name": str(phone.get("name", ""))[:64], "platform": phone.get("platform"),
                "fingerprint": crypto.fingerprint(phone["public_key"]),  # recomputed locally, never taken from the server
                "agent_fingerprint": crypto.fingerprint(self.kp.public_b64),
                "requested_scopes": requested}
        approve, granted = await asyncio.to_thread(self.pairing_handler, info)
        granted = [s for s in granted if s in requested] if approve else []
        client = SignedClient(self.server_url, self.agent_id, self.kp, self.ca_file, self.clock)
        if approve:  # store first so a fast 'pairing.active' event finds the record
            self.store.upsert_phone(info["phone_id"], info["name"], phone["public_key"], granted, "provisional")
        r = await asyncio.to_thread(client.request, "POST", f"/api/v1/pairing/{pid}/decision", {"approve": bool(approve), "granted_scopes": granted})
        if approve and not r.ok:
            self.store.revoke_phone(info["phone_id"])
        self.store.audit("pairing.approved" if approve and r.ok else "pairing.denied", {"scopes": granted, "http": r.status}, info["phone_id"])
        self.on_event("pairing_decided", {"approved": bool(approve and r.ok), "phone": info["name"]})
