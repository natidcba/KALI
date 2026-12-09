"""Deterministic signing vectors so the Flutter/Dart client can prove it signs byte-for-byte like the Python reference."""
from __future__ import annotations

import json

from . import crypto, envelope


def build() -> dict:
    phone = crypto.KeyPair.from_seed(bytes(range(32)))
    agent = crypto.KeyPair.from_seed(bytes(range(32, 64)))
    body = b'{"envelope":{}}'
    ts, nonce = 1_700_000_000, "AAAAAAAAAAAAAAAAAAAAAA"
    signing = crypto.request_signing_string("POST", "/api/v1/devices/ag_0123456789abcdef/commands?wait=10", "ph_0123456789abcdef", ts, nonce, body)
    payload = {"v": 1, "type": "command.request", "command_id": "c" * 32, "agent_id": "ag_0123456789abcdef", "phone_id": "ph_0123456789abcdef",
               "tool": "files.search", "args": {"query": "chemistry", "limit": 5}, "ts": ts, "nonce": "BBBBBBBBBBBBBBBBBBBBBB"}
    env_msg = b"KALI-ENV1\n" + crypto.canonical_json(payload)
    pop = crypto.pairing_pop_message("ABCD2345", "Galaxy A31", phone.public_b64)
    result_env = envelope.build_result(agent, "ag_0123456789abcdef", "c" * 32, "ok",
                                       {"cpu_percent": 12.5, "whole": 3.0, "last_scan_at": 1700000000.123456, "tiny": 1e-7, "nested": [{"p": 99.999}], "name": "caf\u00e9"}, None, now=1_700_000_000)
    canon_cases = [{"obj": o, "expected": crypto.canonical_json(o).decode()} for o in (
        {"b": 1, "a": [True, False, None, 0, -7, 9007199254740991], "c": {"z": "x", "y": ""}},
        {"q": 'quote " backslash \\ slash / tab \t nl \n cr \r bs \b ff \f nul \u0000 bell \u0007 del \u007f'},
        {"u": "caf\u00e9 \u65e5\u672c\u8a9e \U0001f3b5 \u2028 \u0085"},
        {"tool": "media.open_in_app", "args": {"provider": "spotify", "query": "Blinding Lights \u2014 The Weeknd"}},
        [], {}, [[], {}, [{}]])]
    return {
        "canonical_json_cases": canon_cases,
        "result_envelope": result_env,
        "_note": "Ed25519 (RFC 8032) is deterministic: a correct client must reproduce every 'signature' exactly. base64url without padding.",
        "phone_seed_b64u": crypto.b64u(bytes(range(32))), "phone_public_key": phone.public_b64, "phone_fingerprint": crypto.fingerprint(phone.public_b64),
        "agent_seed_b64u": crypto.b64u(bytes(range(32, 64))), "agent_public_key": agent.public_b64,
        "http_request": {"method": "POST", "target": "/api/v1/devices/ag_0123456789abcdef/commands?wait=10", "device_id": "ph_0123456789abcdef", "timestamp": ts,
                        "nonce": nonce, "body": body.decode(), "signing_string": signing.decode(), "signature": phone.sign(signing)},
        "pairing_proof": {"code_normalized": "ABCD2345", "name": "Galaxy A31", "message": pop.decode(), "signature": phone.sign(pop)},
        "command_envelope": {"payload": payload, "canonical_payload_json": crypto.canonical_json(payload).decode(), "signed_message": env_msg.decode(),
                             "envelope": envelope.sign_envelope(phone, payload)},
    }


def render() -> str:
    return json.dumps(build(), indent=2) + "\n"
