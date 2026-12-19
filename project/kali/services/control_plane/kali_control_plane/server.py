"""Asyncio HTTP/1.1 + WebSocket server and the versioned REST API (see packages/protocol/openapi.yaml)."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import secrets
import ssl
import time
import urllib.parse
from dataclasses import dataclass
from typing import Awaitable, Callable

from kali_protocol import PROTOCOL_VERSION
from kali_protocol import settings as ksettings
from kali_protocol.tools import PERMISSIONS
from kali_protocol.validation import ValidationError, validate
from kali_protocol.wsframe import WebSocket, accept_key

from . import __version__
from .core import ApiError, ControlPlane
from .db import Database

log = logging.getLogger("kali.control_plane")
MAX_BODY = 256 * 1024
_ID = r"[A-Za-z0-9_-]{8,64}"
_NAME = {"type": "string", "minLength": 1, "maxLength": 64, "pattern": r"[^\x00-\x1f\x7f]+"}
_SCOPES = {"type": "array", "maxItems": len(PERMISSIONS), "items": {"enum": sorted(PERMISSIONS)}}
_PUB = {"type": "string", "minLength": 43, "maxLength": 44}


def _obj(props, required):
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


SCHEMAS = {
    "enroll": _obj({"name": _NAME, "platform": {"enum": ["windows", "linux", "macos"]}, "public_key": _PUB}, ["name", "platform", "public_key"]),
    "complete": _obj(
        {"code": {"type": "string", "maxLength": 16}, "name": _NAME, "platform": {"enum": ["android", "ios", "windows", "linux", "macos", "other"]},
         "public_key": _PUB, "requested_scopes": _SCOPES, "pop_sig": {"type": "string", "maxLength": 100}},
        ["code", "name", "platform", "public_key", "requested_scopes", "pop_sig"]),
    "decision": _obj({"approve": {"type": "boolean"}, "granted_scopes": _SCOPES}, ["approve", "granted_scopes"]),
    "command": _obj({"envelope": {"type": "object"}}, ["envelope"]),
    "empty": _obj({}, []),
    "settings": ksettings.SCHEMA,
    "conversation": _obj({"title": {"type": "string", "minLength": 1, "maxLength": 80}}, []),
    "conversation_rename": _obj({"title": {"type": "string", "minLength": 1, "maxLength": 80}}, ["title"]),
    "chat": _obj({"agent_id": {"type": "string", "pattern": _ID}, "text": {"type": "string", "minLength": 1, "maxLength": 2000},
                  "conversation_id": {"type": ["string", "null"], "pattern": _ID}, "incognito": {"type": "boolean"}}, ["agent_id", "text"]),
    "memory": _obj({"text": {"type": "string", "minLength": 3, "maxLength": 500}}, ["text"]),
    "assistant": _obj({"agent_id": {"type": "string", "pattern": _ID}, "text": {"type": "string", "minLength": 1, "maxLength": 2000}}, ["agent_id", "text"]),
}


@dataclass
class Request:
    method: str
    target: str
    path: str
    query: dict
    headers: dict
    body: bytes
    remote: str

    def json(self, schema: dict | None) -> dict:
        try:
            data = json.loads(self.body or b"{}")
        except ValueError:
            raise ApiError(400, "invalid_json", "Body is not valid JSON.") from None
        if schema is not None:
            try:
                validate(data, schema)
            except ValidationError as e:
                raise ApiError(400, "invalid_request", str(e)) from None
        return data


@dataclass
class Route:
    method: str
    pattern: str
    handler: Callable[..., Awaitable[tuple[int, dict]]]
    auth: str
    summary: str
    regex: re.Pattern | None = None


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def ensure_safe_bind(host: str, tls: bool) -> None:
    """Plaintext is for loopback development only (docs/SECURITY.md)."""
    if not tls and not is_loopback(host):
        raise RuntimeError(
            f"Refusing to bind {host!r} without TLS. Use --tls-cert/--tls-key (see docs/PAIRING_AND_NETWORKING.md) or bind 127.0.0.1."
        )


STATIC_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".mjs": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json",
                ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json"}
APP_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; media-src 'self' blob:; "
           "manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
MAX_STATIC = 5 * 1024 * 1024


def default_web_root() -> str | None:
    if os.environ.get("KALI_WEB_DIR"):
        return os.environ["KALI_WEB_DIR"]
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.normpath(os.path.join(here, "..", "..", "..", "apps", "web", "public"))
    return cand if os.path.isdir(cand) else None


class ControlPlaneServer:
    def __init__(self, core: ControlPlane, web_root: str | None = None):
        self.core = core
        self.web_root = os.path.realpath(web_root) if web_root else None
        self.routes: list[Route] = []
        self._register()
        self._server: asyncio.AbstractServer | None = None

    # ------------------------------------------------------------ routes
    def _register(self):
        def add(method, path, handler, auth, summary):
            rx = re.compile("^" + re.sub(r"\{(\w+)\}", rf"(?P<\1>{_ID})", path) + "$")
            self.routes.append(Route(method, path, handler, auth, summary, rx))

        add("GET", "/api/v1/health", self.h_health, "none", "Liveness probe")
        add("POST", "/api/v1/agents/enroll", self.h_enroll, "enroll-token", "Enroll a Windows agent (owner-held enrollment token)")
        add("POST", "/api/v1/pairing/challenges", self.h_challenge, "device:agent", "Agent creates a one-time pairing code")
        add("POST", "/api/v1/pairing/complete", self.h_complete, "proof-of-possession", "Phone redeems a pairing code")
        add("GET", "/api/v1/pairing/{pairing_id}", self.h_get_pairing, "device:any(pending ok)", "Read pairing state")
        add("POST", "/api/v1/pairing/{pairing_id}/decision", self.h_decision, "device:agent", "Agent owner approves or denies")
        add("POST", "/api/v1/pairing/{pairing_id}/confirm", self.h_confirm, "device:phone(pending ok)", "Phone confirms after approval")
        add("GET", "/api/v1/devices", self.h_devices, "device:any", "List paired devices with presence")
        add("DELETE", "/api/v1/devices/{device_id}", self.h_revoke, "device:any", "Revoke a pairing (or self-revoke)")
        add("POST", "/api/v1/devices/{device_id}/connect", self.h_connect, "device:phone", "Start a session with a PC")
        add("POST", "/api/v1/devices/{device_id}/disconnect", self.h_disconnect, "device:phone", "End the session")
        add("POST", "/api/v1/devices/{device_id}/commands", self.h_command, "device:phone", "Send a phone-signed command envelope")
        add("GET", "/api/v1/commands/{command_id}", self.h_get_command, "device:any", "Poll a command")
        add("POST", "/api/v1/commands/{command_id}/confirm", self.h_confirm_command, "device:phone", "Confirm a previewed command")
        add("POST", "/api/v1/assistant/plan", self.h_assistant, "device:phone", "Turn text into validated tool PROPOSALS (never executes)")
        add("GET", "/api/v1/settings", self.h_get_settings, "device:phone", "Assistant name, accent colour, voice and privacy settings")
        add("PUT", "/api/v1/settings", self.h_put_settings, "device:phone", "Change settings at any time (partial update)")
        add("POST", "/api/v1/conversations", self.h_new_conv, "device:phone", "Start a saved conversation")
        add("GET", "/api/v1/conversations", self.h_list_conv, "device:phone", "List saved conversations")
        add("PATCH", "/api/v1/conversations/{conversation_id}", self.h_rename_conv, "device:phone", "Rename one conversation")
        add("DELETE", "/api/v1/conversations", self.h_del_all_conv, "device:phone", "Delete ALL saved conversations")
        add("GET", "/api/v1/conversations/{conversation_id}/messages", self.h_messages, "device:phone", "Read a conversation")
        add("DELETE", "/api/v1/conversations/{conversation_id}", self.h_del_conv, "device:phone", "Delete one conversation")
        add("POST", "/api/v1/assistant/chat", self.h_chat, "device:phone", "Chat with memory + history; returns PROPOSALS only (never executes)")
        add("GET", "/api/v1/memory", self.h_list_mem, "device:phone", "List what the assistant was asked to remember")
        add("POST", "/api/v1/memory", self.h_add_mem, "device:phone", "Add a memory item (explicit user action)")
        add("DELETE", "/api/v1/memory", self.h_del_all_mem, "device:phone", "Forget everything")
        add("DELETE", "/api/v1/memory/{memory_id}", self.h_del_mem, "device:phone", "Forget one item")
        add("GET", "/api/v1/activity", self.h_activity, "device:any", "Audit history for this device")

    def _auth(self, req: Request, allow_pending=False):
        return self.core.authenticate(req.method, req.target, req.headers, req.body, req.remote, allow_pending)

    @staticmethod
    def _wait(req: Request) -> float:
        try:
            return max(0.0, min(30.0, float(req.query.get("wait", ["10"])[0])))
        except ValueError:
            return 10.0

    async def h_health(self, req, p):
        return 200, {"status": "ok", "version": __version__, "protocol": PROTOCOL_VERSION, "server_time": int(self.core.now())}

    async def h_enroll(self, req, p):
        body = req.json(SCHEMAS["enroll"])
        return 201, self.core.enroll_agent(req.headers.get("x-kali-enroll-token", ""), body["name"], body["platform"], body["public_key"], req.remote)

    async def h_challenge(self, req, p):
        dev = self._auth(req)
        req.json(SCHEMAS["empty"])
        return 201, self.core.create_challenge(dev)

    async def h_complete(self, req, p):
        return 200, await self.core.complete_pairing(req.json(SCHEMAS["complete"]), req.remote)

    async def h_get_pairing(self, req, p):
        return 200, self.core.get_pairing(self._auth(req, allow_pending=True), p["pairing_id"])

    async def h_decision(self, req, p):
        dev = self._auth(req)
        if dev["role"] != "agent":
            raise ApiError(403, "agents_only", "Only the PC owner can decide.")
        b = req.json(SCHEMAS["decision"])
        return 200, self.core.decide_pairing(dev, p["pairing_id"], b["approve"], b["granted_scopes"])

    async def h_confirm(self, req, p):
        dev = self._auth(req, allow_pending=True)
        if dev["role"] != "phone":
            raise ApiError(403, "phones_only", "Only the phone confirms.")
        req.json(SCHEMAS["empty"])
        return 200, await self.core.confirm_pairing(dev, p["pairing_id"])

    async def h_devices(self, req, p):
        return 200, {"devices": self.core.list_devices(self._auth(req))}

    async def h_revoke(self, req, p):
        return 200, await self.core.revoke(self._auth(req), p["device_id"])

    async def h_connect(self, req, p):
        return 200, await self.core.connect(self._auth(req), p["device_id"])

    async def h_disconnect(self, req, p):
        return 200, await self.core.disconnect(self._auth(req), p["device_id"])

    async def h_command(self, req, p):
        dev = self._auth(req)
        return await self.core.submit_command(dev, p["device_id"], req.json(SCHEMAS["command"])["envelope"], self._wait(req))

    async def h_get_command(self, req, p):
        return 200, self.core.get_command(self._auth(req), p["command_id"])

    async def h_confirm_command(self, req, p):
        dev = self._auth(req)
        return await self.core.confirm_command(dev, p["command_id"], req.json(SCHEMAS["command"])["envelope"], self._wait(req))

    async def h_assistant(self, req, p):
        dev = self._auth(req)
        b = req.json(SCHEMAS["assistant"])
        return 200, await self.core.assistant_plan(dev, b["agent_id"], b["text"])

    async def h_get_settings(self, req, p):
        return 200, self.core.get_settings(self._auth(req))

    async def h_put_settings(self, req, p):
        dev = self._auth(req)
        return 200, await self.core.put_settings(dev, req.json(SCHEMAS["settings"]))

    async def h_new_conv(self, req, p):
        dev = self._auth(req)
        return 201, self.core.create_conversation(dev, req.json(SCHEMAS["conversation"]).get("title", "New conversation"))

    async def h_list_conv(self, req, p):
        return 200, {"conversations": self.core.list_conversations(self._auth(req))}

    async def h_rename_conv(self, req, p):
        dev = self._auth(req)
        title = req.json(SCHEMAS["conversation_rename"])["title"]
        return 200, self.core.rename_conversation(dev, p["conversation_id"], title)

    async def h_del_all_conv(self, req, p):
        return 200, self.core.delete_conversation(self._auth(req), None)

    async def h_messages(self, req, p):
        dev = self._auth(req)
        try:
            limit = int(req.query.get("limit", ["100"])[0])
        except ValueError:
            limit = 100
        return 200, {"messages": self.core.get_messages(dev, p["conversation_id"], limit)}

    async def h_del_conv(self, req, p):
        return 200, self.core.delete_conversation(self._auth(req), p["conversation_id"])

    async def h_chat(self, req, p):
        dev = self._auth(req)
        b = req.json(SCHEMAS["chat"])
        return 200, await self.core.chat(dev, b["agent_id"], b["text"], b.get("conversation_id"), bool(b.get("incognito", False)))

    async def h_list_mem(self, req, p):
        return 200, {"items": self.core.list_memory(self._auth(req))}

    async def h_add_mem(self, req, p):
        dev = self._auth(req)
        return 201, self.core.add_memory(dev, req.json(SCHEMAS["memory"])["text"], "user")

    async def h_del_all_mem(self, req, p):
        return 200, self.core.delete_memory(self._auth(req), None)

    async def h_del_mem(self, req, p):
        return 200, self.core.delete_memory(self._auth(req), p["memory_id"])

    async def h_activity(self, req, p):
        dev = self._auth(req)
        try:
            limit = int(req.query.get("limit", ["50"])[0])
        except ValueError:
            limit = 50
        return 200, {"events": self.core.activity(dev, limit)}

    # -------------------------------------------------------- HTTP plumbing
    async def start(self, host: str, port: int, tls_cert: str | None = None, tls_key: str | None = None):
        ensure_safe_bind(host, bool(tls_cert and tls_key))
        ctx = None
        if tls_cert and tls_key:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(tls_cert, tls_key)
        self._server = await asyncio.start_server(self._client, host, port, ssl=ctx, limit=65536)
        return self._server.sockets[0].getsockname()[1]

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        for c in list(self.core.agents.values()):
            await c.ws.close()

    def _static(self, req: "Request") -> tuple[int, bytes, dict]:
        """Serve the phone web app. Containment-checked, extension-allowlisted, strict CSP; GET only."""
        if req.method != "GET":
            raise ApiError(405, "method_not_allowed", "Method not allowed.")
        if not self.web_root:
            raise ApiError(404, "not_found", "The web app is not installed on this server.")
        rel = urllib.parse.unquote(req.path[len("/app"):]).lstrip("/") or "index.html"
        parts = [p for p in rel.replace("\\", "/").split("/") if p]
        if not parts or any(p.startswith(".") or "\x00" in p or p == ".." for p in parts):
            raise ApiError(404, "not_found", "Not found.")
        full = os.path.realpath(os.path.join(self.web_root, *parts))
        ext = os.path.splitext(full)[1].lower()
        if os.path.commonpath([full, self.web_root]) != self.web_root or not os.path.isfile(full) or ext not in STATIC_TYPES:
            raise ApiError(404, "not_found", "Not found.")
        if os.path.getsize(full) > MAX_STATIC:
            raise ApiError(404, "not_found", "Not found.")
        with open(full, "rb") as f:
            data = f.read()
        headers = {"Content-Type": STATIC_TYPES[ext], "Content-Security-Policy": APP_CSP, "Referrer-Policy": "no-referrer",
                   "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()", "X-Frame-Options": "DENY",
                   "Cache-Control": "no-cache"}
        return 200, data, headers

    @staticmethod
    async def _respond_raw(writer, status: int, body: bytes, headers: dict):
        reasons = {200: "OK", 302: "Found"}
        head = [f"HTTP/1.1 {status} {reasons.get(status, 'Status')}", f"Content-Length: {len(body)}", "Connection: close", "X-Content-Type-Options: nosniff"]
        head += [f"{k}: {v}" for k, v in headers.items()]
        writer.write(("\r\n".join(head) + "\r\n\r\n").encode() + body)
        await writer.drain()

    @staticmethod
    async def _respond(writer, status: int, body: dict, extra: dict | None = None):
        reasons = {200: "OK", 201: "Created", 202: "Accepted", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
                   405: "Method Not Allowed", 409: "Conflict", 411: "Length Required", 413: "Payload Too Large", 423: "Locked", 429: "Too Many Requests",
                   500: "Internal Server Error", 501: "Not Implemented", 502: "Bad Gateway"}
        data = json.dumps(body, separators=(",", ":")).encode()
        head = [f"HTTP/1.1 {status} {reasons.get(status, 'Status')}", "Content-Type: application/json", f"Content-Length: {len(data)}",
                "Connection: close", "Cache-Control: no-store", "X-Content-Type-Options: nosniff"]
        head += [f"{k}: {v}" for k, v in (extra or {}).items()]
        writer.write(("\r\n".join(head) + "\r\n\r\n").encode() + data)
        await writer.drain()

    async def _read_request(self, reader, remote: str) -> Request:
        line = (await reader.readuntil(b"\r\n")).decode("latin-1").strip()
        parts = line.split(" ")
        if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
            raise ApiError(400, "bad_request", "Malformed request line.")
        method, target = parts[0].upper(), parts[1]
        if len(target) > 4096 or not target.startswith("/"):
            raise ApiError(400, "bad_request", "Bad request target.")
        headers: dict[str, str] = {}
        for _ in range(64):
            h = (await reader.readuntil(b"\r\n")).decode("latin-1").rstrip("\r\n")
            if not h:
                break
            if ":" not in h:
                raise ApiError(400, "bad_request", "Malformed header.")
            k, v = h.split(":", 1)
            headers[k.strip().lower()] = v.strip()
        else:
            raise ApiError(400, "bad_request", "Too many headers.")
        if "transfer-encoding" in headers:
            raise ApiError(501, "not_implemented", "Chunked bodies are not supported.")
        try:
            n = int(headers.get("content-length", "0"))
        except ValueError:
            raise ApiError(400, "bad_request", "Bad Content-Length.") from None
        if n < 0 or n > MAX_BODY:
            raise ApiError(413, "too_large", "Body too large.")
        body = await reader.readexactly(n) if n else b""
        u = urllib.parse.urlsplit(target)
        return Request(method, target, u.path, urllib.parse.parse_qs(u.query), headers, body, remote)

    async def _client(self, reader, writer):
        peer = writer.get_extra_info("peername")
        remote = peer[0] if peer else "unknown"
        try:
            try:
                req = await asyncio.wait_for(self._read_request(reader, remote), 15)
                if req.path == "/ws/agent":
                    await self._ws_upgrade(req, reader, writer)
                    return
                if req.path == "/" and req.method == "GET":
                    await self._respond_raw(writer, 302, b"", {"Location": "/app/"})
                elif req.path == "/app" or req.path.startswith("/app/"):
                    status, data, headers = self._static(req)
                    await self._respond_raw(writer, status, data, headers)
                else:
                    status, body = await self._dispatch(req)
                    await self._respond(writer, status, body)
            except ApiError as e:
                await self._respond(writer, e.status, {"error": {"code": e.code, "message": e.message}})
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, ssl.SSLError):
            pass
        except Exception:
            log.exception("unhandled error")
            try:
                await self._respond(writer, 500, {"error": {"code": "internal", "message": "Internal error."}})
            except Exception:
                pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _dispatch(self, req: Request) -> tuple[int, dict]:
        path_matched = False
        for r in self.routes:
            m = r.regex.match(req.path)
            if not m:
                continue
            path_matched = True
            if r.method == req.method:
                return await r.handler(req, m.groupdict())
        if path_matched:
            raise ApiError(405, "method_not_allowed", "Method not allowed.")
        raise ApiError(404, "not_found", "No such endpoint.")

    async def _ws_upgrade(self, req: Request, reader, writer):
        if req.method != "GET" or req.headers.get("upgrade", "").lower() != "websocket":
            raise ApiError(400, "bad_request", "WebSocket upgrade required.")
        agent = self._auth(req)
        if agent["role"] != "agent":
            raise ApiError(403, "agents_only", "Only agents may open this socket.")
        key = req.headers.get("sec-websocket-key", "")
        if not key or len(key) > 64:
            raise ApiError(400, "bad_request", "Missing Sec-WebSocket-Key.")
        writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Accept: {accept_key(key)}\r\n\r\n").encode())
        await writer.drain()
        await self.core.run_agent_connection(agent, WebSocket(reader, writer, is_client=False))


# ------------------------------------------------------------- bootstrapping
def load_or_create_secrets(data_dir: str) -> tuple[bytes, str]:
    os.makedirs(data_dir, exist_ok=True)

    def _file(name: str, make):
        path = os.path.join(data_dir, name)
        if not os.path.exists(path):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(make())
        with open(path) as f:
            return f.read().strip()

    pepper = bytes.fromhex(_file("pepper", lambda: secrets.token_hex(32)))
    token = _file("enroll_token", lambda: secrets.token_urlsafe(24))
    return pepper, token


def build_server(data_dir: str, clock=time.time, db_path: str | None = None, web_root: str | None = None) -> ControlPlaneServer:
    pepper, token = load_or_create_secrets(data_dir)
    db = Database(db_path or os.path.join(data_dir, "control_plane.db"))
    db.migrate()
    core = ControlPlane(db, pepper, token, clock)
    provider_name = os.environ.get("KALI_AI_PROVIDER", "none").lower()
    if provider_name == "ollama":
        from .ai import Assistant, OllamaProvider
        core.assistant = Assistant(OllamaProvider(os.environ.get("KALI_OLLAMA_ENDPOINT", "http://127.0.0.1:11434"), os.environ.get("KALI_OLLAMA_MODEL", "llama3.2:3b")))
    elif provider_name == "groq":
        from .ai import Assistant, GroqProvider
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("KALI_AI_PROVIDER=groq requires GROQ_API_KEY in the server environment.")
        core.assistant = Assistant(GroqProvider(api_key, os.environ.get("KALI_GROQ_MODEL", "openai/gpt-oss-120b"),
                                                os.environ.get("KALI_GROQ_ENDPOINT", "https://api.groq.com/openai/v1/chat/completions")))
    return ControlPlaneServer(core, web_root or default_web_root())
