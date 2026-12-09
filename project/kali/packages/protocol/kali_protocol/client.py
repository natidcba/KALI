"""Blocking signed-HTTP client used by the agent CLI and by the test/'phone simulator' client.
The Flutter app must implement the same signing scheme (see packages/protocol/examples/signing_vector.json)."""
from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from .crypto import KeyPair, new_nonce, request_signing_string


class ApiResult:
    def __init__(self, status: int, body: dict):
        self.status, self.body = status, body

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def error_code(self) -> str | None:
        return (self.body.get("error") or {}).get("code") if isinstance(self.body, dict) else None


class SignedClient:
    def __init__(self, base_url: str, device_id: str | None = None, keypair: KeyPair | None = None, ca_file: str | None = None, clock=time.time):
        self.base_url = base_url.rstrip("/")
        self.device_id, self.keypair, self.clock = device_id, keypair, clock
        self._ctx = ssl.create_default_context(cafile=ca_file) if self.base_url.startswith("https") else None

    def request(self, method: str, path: str, body: dict | None = None, signed: bool = True, headers: dict | None = None, timeout: float = 30, nonce: str | None = None, ts: int | None = None) -> ApiResult:
        data = json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
        hdrs = {"Content-Type": "application/json", **(headers or {})}
        if signed:
            ts, nonce = (int(self.clock()) if ts is None else ts), (nonce or new_nonce())
            sig = self.keypair.sign(request_signing_string(method, path, self.device_id, ts, nonce, data))
            hdrs.update({"X-Kali-Device": self.device_id, "X-Kali-Timestamp": str(ts), "X-Kali-Nonce": nonce, "X-Kali-Signature": sig})
        req = urllib.request.Request(self.base_url + path, data=data if method != "GET" else None, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx) as resp:
                return ApiResult(resp.status, json.loads(resp.read() or b"{}"))
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return ApiResult(e.code, json.loads(raw or b"{}"))
            except ValueError:
                return ApiResult(e.code, {"error": {"code": "non_json", "message": raw[:200].decode("latin-1")}})


def ws_target(base_url: str) -> tuple[str, int, bool]:
    u = urllib.parse.urlparse(base_url)
    tls = u.scheme == "https"
    return u.hostname, u.port or (443 if tls else 80), tls
