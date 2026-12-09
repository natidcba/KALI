"""Local policy gate. The agent never trusts the control plane or the LLM: every command is re-verified here
(phone signature, local pairing record, scope, session, tool toggle, argument schema, confirmation) before a tool runs."""
from __future__ import annotations

import collections
import contextvars
import json
import logging
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from kali_protocol import envelope as env
from kali_protocol.crypto import KeyPair
from kali_protocol.tools import get_tool
from kali_protocol.validation import ValidationError

from .paths import PathError
from .store import AgentStore
from .tools import HANDLERS, SUMMARIZERS
from .tools.context import ToolContext, ToolError

log = logging.getLogger("kali.agent")
CONFIRM_TTL_S = 120
LOCAL_RATE_PER_MIN = 10
MAX_RESULT_BYTES = 200_000
_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class Reject(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Executor:
    def __init__(self, store: AgentStore, ctx: ToolContext, kp: KeyPair, agent_id: str, clock=time.time):
        self.store, self.ctx, self.kp, self.agent_id, self.clock = store, ctx, kp, agent_id, clock
        self.sessions: set[str] = set()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="kali-tool")
        self.last_action: dict | None = None
        self._local_times = collections.deque()

    # ------------------------------------------------------------ helpers
    def _res(self, command_id: str, status: str, data=None, error=None) -> dict:
        return env.build_result(self.kp, self.agent_id, command_id, status, data, error, now=self.clock())

    def _reject(self, command_id: str, code: str, message: str, phone_id: str | None = None, tool: str | None = None) -> dict:
        self.store.audit("command.rejected", {"reason": code, "tool": tool}, phone_id)
        return self._res(command_id, "rejected", error={"code": code, "message": message})

    @staticmethod
    def _peek(envelope) -> tuple[str | None, str | None]:
        p = envelope.get("payload") if isinstance(envelope, dict) else None
        if not isinstance(p, dict):
            return None, None
        cid, pid = p.get("command_id"), p.get("phone_id")
        return (cid if isinstance(cid, str) and _ID.match(cid) else None), (pid if isinstance(pid, str) else None)

    def _verified(self, envelope, schema):
        """Return (command_id, phone_row, payload). Raises Reject; command_id is only set once it's safe to answer."""
        cid, pid = self._peek(envelope)
        if cid is None:
            raise Reject("invalid_envelope", "Malformed envelope.")
        if self.store.paused:
            raise Reject("agent_paused", "KALI is paused on this PC.")
        phone = self.store.get_phone(pid) if pid else None
        if phone is None or phone["state"] == "revoked":
            raise Reject("unknown_phone", "This phone is not paired with this PC.")
        if phone["state"] != "active":
            raise Reject("pairing_incomplete", "Pairing has not been completed.")
        try:
            payload = env.open_envelope(phone["public_key"], envelope, schema, self.clock())
        except ValidationError as e:
            raise Reject("invalid_envelope", str(e)) from None
        if payload["agent_id"] != self.agent_id:
            raise Reject("wrong_agent", "Command is addressed to a different PC.")
        if not self.store.claim_nonce(payload["nonce"]):
            raise Reject("replayed_command", "Command was already received.")
        return cid, phone, payload

    def _authorize(self, phone, tool_name: str, args: dict):
        tool = get_tool(tool_name)
        if tool is None or tool_name not in HANDLERS:
            raise Reject("unknown_tool", "Tool is not in the registry.")
        if phone["phone_id"] not in self.sessions:
            raise Reject("no_active_session", "No active session for this phone. Connect first.")
        if tool.permission not in json.loads(phone["scopes"]):
            raise Reject("permission_denied", f"This phone was not granted '{tool.permission}'.")
        if not self.store.tool_enabled(tool.name):
            raise Reject("tool_disabled", "The PC owner disabled this tool.")
        try:
            tool.validate_args(args)
        except ValidationError as e:
            raise Reject("invalid_arguments", str(e)) from None
        return tool

    # ------------------------------------------------------------ commands
    def handle(self, envelope) -> dict | None:
        cid = self._peek(envelope)[0]
        try:
            cid, phone, p = self._verified(envelope, env.COMMAND_SCHEMA)
            tool = self._authorize(phone, p["tool"], p["args"])
        except Reject as e:
            self.store.audit("command.rejected", {"reason": e.code}, self._peek(envelope)[1])
            return self._res(cid, "rejected", error={"code": e.code, "message": e.message}) if cid else None
        if tool.requires_confirmation:
            try:
                summary = SUMMARIZERS[tool.name](self.ctx, p["args"])
            except (ToolError, PathError) as e:
                return self._reject(cid, e.code, e.message, phone["phone_id"], tool.name)
            conf = secrets.token_hex(16)
            self.store.execute("INSERT INTO confirmations(id,command_id,phone_id,tool,args,summary,expires_at) VALUES(?,?,?,?,?,?,?)",
                               (conf, cid, phone["phone_id"], tool.name, json.dumps(p["args"]), json.dumps(summary), self.clock() + CONFIRM_TTL_S))
            self.store.audit("command.confirmation_required", {"tool": tool.name}, phone["phone_id"])
            return self._res(cid, "confirmation_required", {"confirmation_id": conf, "tool": tool.name, "risk": tool.risk, "summary": summary, "expires_in_s": CONFIRM_TTL_S})
        return self._execute(cid, phone, tool, p["args"])

    def handle_confirm(self, envelope) -> dict | None:
        cid = self._peek(envelope)[0]
        try:
            cid, phone, p = self._verified(envelope, env.CONFIRM_SCHEMA)
            row = self.store.one("SELECT * FROM confirmations WHERE id=? AND command_id=? AND phone_id=?", (p["confirmation_id"], cid, phone["phone_id"]))
            if row is None or row["used"]:
                raise Reject("confirmation_invalid", "No such pending confirmation.")
            if self.clock() > row["expires_at"]:
                raise Reject("confirmation_expired", "Confirmation expired; request the action again.")
            if self.store.execute("UPDATE confirmations SET used=1 WHERE id=? AND used=0", (row["id"],)).rowcount != 1:
                raise Reject("confirmation_invalid", "Confirmation already used.")
            args = json.loads(row["args"])
            tool = self._authorize(phone, row["tool"], args)
        except Reject as e:
            self.store.audit("command.rejected", {"reason": e.code}, self._peek(envelope)[1])
            return self._res(cid, "rejected", error={"code": e.code, "message": e.message}) if cid else None
        self.store.audit("command.confirmed", {"tool": tool.name}, phone["phone_id"])
        return self._execute(cid, phone, tool, args)

    def _run_tool(self, tool, args: dict):
        """Run a handler with timeout/size limits. Returns (status, data, error). Shared by phone commands and PC voice."""
        status, data, error = "ok", None, None
        fut = self._pool.submit(contextvars.copy_context().run, HANDLERS[tool.name], self.ctx, args)
        try:
            data = fut.result(timeout=tool.timeout_s)
            if len(json.dumps(data, default=str)) > MAX_RESULT_BYTES:
                status, data, error = "error", None, {"code": "result_too_large", "message": "Result too large; narrow the request."}
        except FutureTimeout:
            status, error = "error", {"code": "timeout", "message": f"Timed out after {tool.timeout_s}s."}
        except (ToolError, PathError) as e:
            status = "rejected" if getattr(e, "rejected", True if isinstance(e, PathError) else False) else "error"
            error = {"code": e.code, "message": e.message}
            if getattr(e, "details", None):
                error["details"] = e.details
        except Exception:
            log.exception("tool %s crashed", tool.name)
            status, error = "error", {"code": "internal_error", "message": "The tool failed unexpectedly."}
        return status, (data if status == "ok" else None), error

    def _execute(self, cid: str, phone, tool, args: dict) -> dict:
        t0 = time.time()
        token = self.ctx.caller.set(phone["phone_id"])
        try:
            status, data, error = self._run_tool(tool, args)
        finally:
            self.ctx.caller.reset(token)
        self.last_action = {"tool": tool.name, "status": status, "at": int(self.clock())}
        self.store.audit("command.executed", {"tool": tool.name, "status": status, "error_code": (error or {}).get("code"), "ms": int((time.time() - t0) * 1000)}, phone["phone_id"])
        return self._res(cid, status, data, error)

    def run_local(self, tool_name: str, args: dict, allowed=None, source: str = "local") -> dict:
        """Execute a tool on THIS PC on the owner's local authority (PC voice mode). No phone signature exists here, so the caller
        must restrict `allowed`; confirmation-required tools are never runnable this way; tool toggles, pause and rate limits apply."""
        def rej(code, msg):
            self.store.audit("local.rejected", {"reason": code, "tool": tool_name, "source": source})
            return {"status": "rejected", "data": None, "error": {"code": code, "message": msg}}
        if self.store.paused:
            return rej("agent_paused", "KALI is paused on this PC.")
        tool = get_tool(tool_name)
        if tool is None or tool_name not in HANDLERS:
            return rej("unknown_tool", "Tool is not in the registry.")
        if allowed is not None and tool_name not in allowed:
            return rej("not_allowed_here", "That can't be done this way.")
        if tool.requires_confirmation:
            return rej("needs_confirmation", "That action needs explicit confirmation, so it can't run by voice.")
        if not self.store.tool_enabled(tool_name):
            return rej("tool_disabled", "The PC owner disabled this tool.")
        try:
            tool.validate_args(args)
        except ValidationError as e:
            return rej("invalid_arguments", str(e))
        now = time.monotonic()
        while self._local_times and now - self._local_times[0] > 60:
            self._local_times.popleft()
        if len(self._local_times) >= LOCAL_RATE_PER_MIN:
            return rej("rate_limited", "Too many voice commands in a minute. Slow down.")
        self._local_times.append(now)
        status, data, error = self._run_tool(tool, args)
        self.last_action = {"tool": tool.name, "status": status, "at": int(self.clock())}
        self.store.audit("local.executed", {"tool": tool.name, "status": status, "error_code": (error or {}).get("code"), "source": source})
        return {"status": status, "data": data, "error": error}

    def shutdown(self):
        self._pool.shutdown(wait=False, cancel_futures=True)
