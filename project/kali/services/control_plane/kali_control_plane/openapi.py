"""Generates packages/protocol/openapi.yaml (JSON syntax, which is valid YAML) from the real route table."""
from __future__ import annotations

import json

from . import __version__
from .server import SCHEMAS, ControlPlaneServer

BODIES = {
    ("POST", "/api/v1/agents/enroll"): "enroll", ("POST", "/api/v1/pairing/challenges"): "empty", ("POST", "/api/v1/pairing/complete"): "complete",
    ("POST", "/api/v1/pairing/{pairing_id}/decision"): "decision", ("POST", "/api/v1/pairing/{pairing_id}/confirm"): "empty",
    ("POST", "/api/v1/devices/{device_id}/commands"): "command", ("POST", "/api/v1/commands/{command_id}/confirm"): "command",
    ("POST", "/api/v1/assistant/plan"): "assistant", ("PUT", "/api/v1/settings"): "settings", ("POST", "/api/v1/conversations"): "conversation",
    ("PATCH", "/api/v1/conversations/{conversation_id}"): "conversation_rename",
    ("POST", "/api/v1/assistant/chat"): "chat", ("POST", "/api/v1/memory"): "memory",
}


def build_openapi(server: ControlPlaneServer) -> dict:
    paths: dict = {}
    for r in server.routes:
        op = {"summary": r.summary, "x-auth": r.auth,
              "responses": {"2XX": {"description": "Success"}, "4XX": {"description": "Error: {\"error\": {\"code\": str, \"message\": str}}"}}}
        key = BODIES.get((r.method, r.pattern))
        if key:
            op["requestBody"] = {"required": True, "content": {"application/json": {"schema": SCHEMAS[key]}}}
        params = [{"name": n, "in": "path", "required": True, "schema": {"type": "string"}} for n in _names(r.pattern)]
        if params:
            op["parameters"] = params
        paths.setdefault(r.pattern, {})[r.method.lower()] = op
    paths["/ws/agent"] = {"get": {"summary": "Agent WebSocket (signed upgrade request). Messages: agent.hello, agent.heartbeat, command.result, "
                                  "pairing.local_revoked <- session.accepted, command.request, command.confirm, pairing.requested, pairing.active, "
                                  "pairing.revoked, session.started, session.ended", "x-auth": "device:agent", "responses": {"101": {"description": "Switching Protocols"}}}}
    return {
        "openapi": "3.0.3",
        "info": {"title": "KALI Control Plane", "version": __version__,
                 "description": "Every authenticated request carries X-Kali-Device, X-Kali-Timestamp, X-Kali-Nonce and X-Kali-Signature "
                                "(Ed25519 over KALI1\\nMETHOD\\ntarget\\ndevice\\nts\\nnonce\\nsha256(body)). No bearer tokens. See docs/PAIRING_AND_NETWORKING.md."},
        "paths": paths,
    }


def _names(pattern: str):
    import re
    return re.findall(r"\{(\w+)\}", pattern)


def render(server: ControlPlaneServer) -> str:
    return json.dumps(build_openapi(server), indent=2, sort_keys=True) + "\n"
