"""Signed message envelopes. Commands are signed by the PHONE key and verified by the AGENT, so the
control plane (a router) cannot forge or alter commands. Results are signed by the agent key."""
from __future__ import annotations

import time
import uuid

from . import PROTOCOL_VERSION
from .crypto import KeyPair, canonical_json, new_nonce, verify
from .validation import ValidationError, validate

MAX_SKEW_S = 60
_ID = {"type": "string", "pattern": r"[A-Za-z0-9_-]{8,64}"}
_BASE = {
    "v": {"type": "integer", "const": PROTOCOL_VERSION},
    "command_id": _ID,
    "agent_id": _ID,
    "phone_id": _ID,
    "ts": {"type": "integer", "minimum": 1},
    "nonce": {"type": "string", "pattern": r"[A-Za-z0-9_-]{16,64}"},
}
COMMAND_SCHEMA = {
    "type": "object",
    "properties": {**_BASE, "type": {"const": "command.request"}, "tool": {"type": "string", "maxLength": 64}, "args": {"type": "object"}},
    "required": ["v", "type", "command_id", "agent_id", "phone_id", "tool", "args", "ts", "nonce"],
    "additionalProperties": False,
}
CONFIRM_SCHEMA = {
    "type": "object",
    "properties": {**_BASE, "type": {"const": "command.confirm"}, "confirmation_id": {"type": "string", "pattern": r"[a-f0-9]{32}"}},
    "required": ["v", "type", "command_id", "confirmation_id", "agent_id", "phone_id", "ts", "nonce"],
    "additionalProperties": False,
}
RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "v": {"type": "integer", "const": PROTOCOL_VERSION},
        "type": {"const": "command.result"},
        "command_id": _ID,
        "agent_id": _ID,
        "status": {"enum": ["ok", "error", "rejected", "confirmation_required"]},
        "data": {"type": ["object", "null"]},
        "error": {"type": ["object", "null"]},
        "ts": {"type": "integer", "minimum": 1},
    },
    "required": ["v", "type", "command_id", "agent_id", "status", "ts"],
    "additionalProperties": False,
}


def jsonable(v, _depth: int = 0):
    """Make tool output safe to sign for EVERY language. Python and JavaScript print floats differently (3.0 vs 3, 1e-07 vs 1e-7) and a
    JSON round-trip erases the difference, so signatures over floats can't be verified by the phone. Signed payloads therefore contain no
    floats: whole-number floats become ints, other floats become short decimal strings (the UI shows them as numbers), NaN/inf become null."""
    if _depth > 12:
        return None
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        if v.is_integer() and abs(v) < 2 ** 53:
            return int(v)
        return f"{v:.3f}".rstrip("0").rstrip(".") or "0"
    if isinstance(v, dict):
        return {str(k): jsonable(x, _depth + 1) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x, _depth + 1) for x in v]
    return str(v)


def new_command_id() -> str:
    return uuid.uuid4().hex


def sign_envelope(kp: KeyPair, payload: dict) -> dict:
    return {"payload": payload, "sig": kp.sign(b"KALI-ENV1\n" + canonical_json(payload))}


def open_envelope(public_b64: str, env: object, schema: dict, now: float | None = None, check_time: bool = True) -> dict:
    """Return the verified payload or raise ValidationError. Never returns unverified data."""
    if not isinstance(env, dict) or set(env) != {"payload", "sig"} or not isinstance(env["payload"], dict):
        raise ValidationError("malformed envelope")
    payload = env["payload"]
    validate(payload, schema)
    if not isinstance(env["sig"], str) or not verify(public_b64, b"KALI-ENV1\n" + canonical_json(payload), env["sig"]):
        raise ValidationError("bad signature")
    if check_time and abs((now if now is not None else time.time()) - payload["ts"]) > MAX_SKEW_S:
        raise ValidationError("timestamp outside allowed window")
    return payload


def build_command(kp: KeyPair, phone_id: str, agent_id: str, tool: str, args: dict, now: float | None = None) -> dict:
    return sign_envelope(
        kp,
        {
            "v": PROTOCOL_VERSION, "type": "command.request", "command_id": new_command_id(),
            "agent_id": agent_id, "phone_id": phone_id, "tool": tool, "args": args,
            "ts": int(now if now is not None else time.time()), "nonce": new_nonce(),
        },
    )


def build_confirm(kp: KeyPair, phone_id: str, agent_id: str, command_id: str, confirmation_id: str, now: float | None = None) -> dict:
    return sign_envelope(
        kp,
        {
            "v": PROTOCOL_VERSION, "type": "command.confirm", "command_id": command_id,
            "confirmation_id": confirmation_id, "agent_id": agent_id, "phone_id": phone_id,
            "ts": int(now if now is not None else time.time()), "nonce": new_nonce(),
        },
    )


def build_result(kp: KeyPair, agent_id: str, command_id: str, status: str, data=None, error=None, now: float | None = None) -> dict:
    return sign_envelope(
        kp,
        {
            "v": PROTOCOL_VERSION, "type": "command.result", "command_id": command_id, "agent_id": agent_id,
            "status": status, "data": jsonable(data), "error": jsonable(error), "ts": int(now if now is not None else time.time()),
        },
    )
