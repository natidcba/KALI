"""Control-plane business logic. Transport-independent: the HTTP/WS layer only parses and calls this."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass

from kali_protocol import crypto, settings as ksettings
from kali_protocol import envelope as env
from kali_protocol.tools import PERMISSIONS, get_tool
from kali_protocol.validation import ValidationError
from kali_protocol.wsframe import WebSocket, WSClosed

from .ai import Assistant, Plan
from .db import Database
from .security import SlidingWindowLimiter, redact

SKEW_S = 60
PAIR_TTL_S = 120
APPROVAL_TTL_S = 300
MAX_CODE_ATTEMPTS = 5
HEARTBEAT_S = 15
HEARTBEAT_TIMEOUT_S = 45
RESULT_TTL_S = 600
MAX_MEMORY_ITEMS = 200
MAX_CONVERSATIONS = 100
MAX_MESSAGES_PER_CONVERSATION = 2000
_REMEMBER = re.compile(r"^(?:please\s+)?remember(?:\s+that)?\s+(?P<t>.{3,500})$", re.I | re.S)
_RECALL = re.compile(r"^(?:what\s+do\s+you\s+(?:remember|know)\s+about\s+me|show\s+(?:my\s+)?memor(?:y|ies))\??$", re.I)
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_NONCE = re.compile(r"[A-Za-z0-9_-]{16,64}")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def normalize_code(code: str) -> str:
    return re.sub(r"[\s-]", "", str(code)).upper()


@dataclass
class AgentConn:
    device_id: str
    ws: WebSocket
    connected_at: float
    last_hb: float
    info: dict


class ControlPlane:
    def __init__(self, db: Database, pepper: bytes, enroll_token: str, clock=time.time):
        self.db, self.pepper, self.enroll_token, self.clock = db, pepper, enroll_token, clock
        self.agents: dict[str, AgentConn] = {}
        self.pending: dict[str, tuple[str, asyncio.Future]] = {}
        self.results: dict[str, tuple[float, dict]] = {}
        self.auth_fail = SlidingWindowLimiter(30, 60, clock)
        self.pair_fail_ip = SlidingWindowLimiter(10, 60, clock)
        self.pair_fail_all = SlidingWindowLimiter(30, 600, clock)
        self.enroll_fail = SlidingWindowLimiter(10, 60, clock)
        self._auth_calls = 0
        self.assistant = Assistant(None)  # deterministic until a provider is configured

    # ------------------------------------------------------------------ helpers
    def now(self) -> float:
        return self.clock()

    def device(self, device_id: str):
        return self.db.one("SELECT * FROM devices WHERE id=?", (device_id,))

    def audit(self, actor: str, event: str, details: dict | None = None, device_id: str | None = None, peer_id: str | None = None):
        self.db.execute(
            "INSERT INTO audit_events(ts,actor,device_id,peer_id,event_type,details) VALUES(?,?,?,?,?,?)",
            (self.now(), actor, device_id, peer_id, event, json.dumps(redact(details or {}))),
        )

    def is_online(self, agent_id: str) -> bool:
        c = self.agents.get(agent_id)
        return bool(c and not c.ws.closed and self.now() - c.last_hb < HEARTBEAT_TIMEOUT_S)

    def _active_pairing(self, agent_id: str, phone_id: str):
        return self.db.one("SELECT * FROM pairings WHERE agent_id=? AND phone_id=? AND state='active'", (agent_id, phone_id))

    def _session_active(self, agent_id: str, phone_id: str) -> bool:
        return self.db.one("SELECT 1 FROM sessions WHERE agent_id=? AND phone_id=? AND ended_at IS NULL", (agent_id, phone_id)) is not None

    async def _push(self, agent_id: str, msg: dict) -> bool:
        conn = self.agents.get(agent_id)
        if not conn:
            return False
        try:
            await conn.ws.send_json(msg)
            return True
        except Exception:
            return False

    @staticmethod
    def _public(d) -> dict:
        return {"id": d["id"], "name": d["name"], "platform": d["platform"], "public_key": d["public_key"], "fingerprint": crypto.fingerprint(d["public_key"])}

    # ----------------------------------------------------------------- auth
    def authenticate(self, method: str, target: str, headers: dict, body: bytes, remote: str, allow_pending: bool = False):
        key = "auth:" + remote
        if not self.auth_fail.allowed(key):
            raise ApiError(429, "rate_limited", "Too many failed authentication attempts; slow down.")

        def fail(status: int, code: str, msg: str):
            self.auth_fail.record(key)
            raise ApiError(status, code, msg)

        did, ts_s, nonce, sig = (headers.get(h) for h in ("x-kali-device", "x-kali-timestamp", "x-kali-nonce", "x-kali-signature"))
        if not (did and ts_s and nonce and sig):
            fail(401, "missing_auth", "Request must be signed with a device key.")
        try:
            ts = int(ts_s)
        except ValueError:
            fail(401, "missing_auth", "Bad timestamp.")
        if abs(self.now() - ts) > SKEW_S:
            fail(401, "stale_timestamp", "Clock skew too large; check the device clock.")
        if not _NONCE.fullmatch(nonce):
            fail(401, "missing_auth", "Bad nonce.")
        dev = self.device(did)
        if dev is None:
            fail(401, "unknown_device", "Unknown device.")
        if dev["status"] == "revoked":
            fail(401, "device_revoked", "This device has been revoked and must pair again with a new key.")
        if not crypto.verify(dev["public_key"], crypto.request_signing_string(method, target, did, ts, nonce, body), sig):
            fail(401, "bad_signature", "Signature verification failed.")
        if dev["status"] == "pending" and not allow_pending:
            raise ApiError(403, "device_pending", "Pairing has not been completed for this device.")
        self._claim_nonce(did, nonce)
        return dev

    def _claim_nonce(self, scope: str, nonce: str):
        self._auth_calls += 1
        if self._auth_calls % 200 == 0:
            self.db.execute("DELETE FROM nonces WHERE ts < ?", (self.now() - 3 * SKEW_S,))
        try:
            self.db.execute("INSERT INTO nonces(device_id,nonce,ts) VALUES(?,?,?)", (scope, nonce, self.now()))
        except sqlite3.IntegrityError:
            raise ApiError(401, "replayed_request", "Nonce already used.") from None

    # ----------------------------------------------------------- enrollment
    def enroll_agent(self, token: str, name: str, platform: str, public_key: str, remote: str) -> dict:
        if not self.enroll_fail.allowed(remote):
            raise ApiError(429, "rate_limited", "Too many enrollment attempts.")
        if not hmac.compare_digest(str(token or ""), self.enroll_token):
            self.enroll_fail.record(remote)
            raise ApiError(403, "bad_enroll_token", "Enrollment token is wrong.")
        if not crypto.valid_public_key(public_key):
            raise ApiError(400, "invalid_public_key", "Not a valid Ed25519 public key.")
        row = self.db.one("SELECT * FROM devices WHERE public_key=?", (public_key,))
        if row:
            if row["role"] != "agent" or row["status"] == "revoked":
                raise ApiError(409, "key_unavailable", "This key cannot be used to enroll an agent.")
            self.db.execute("UPDATE devices SET name=?, platform=? WHERE id=?", (name, platform, row["id"]))
            return {"device_id": row["id"], "already_enrolled": True}
        did = "ag_" + secrets.token_hex(8)
        self.db.execute(
            "INSERT INTO devices(id,role,name,platform,public_key,status,created_at) VALUES(?,?,?,?,?,'active',?)",
            (did, "agent", name, platform, public_key, self.now()),
        )
        self.audit(did, "agent.enrolled", {"name": name, "platform": platform}, did)
        return {"device_id": did, "already_enrolled": False}

    # -------------------------------------------------------------- pairing
    def _code_hash(self, code_norm: str) -> str:
        return hmac.new(self.pepper, code_norm.encode(), hashlib.sha256).hexdigest()

    def create_challenge(self, agent) -> dict:
        if agent["role"] != "agent":
            raise ApiError(403, "agents_only", "Only a PC agent can create pairing challenges.")
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        pid = "pr_" + secrets.token_hex(8)
        with self.db.tx() as c:
            c.execute(
                "UPDATE pairing_challenges SET state='cancelled' WHERE agent_id=? AND state IN('awaiting_code','pending_approval','approved')",
                (agent["id"],),
            )
            c.execute(
                "INSERT INTO pairing_challenges(id,agent_id,locator,code_hash,expires_at,state,created_at) VALUES(?,?,?,?,?,'awaiting_code',?)",
                (pid, agent["id"], code[:4], self._code_hash(code), self.now() + PAIR_TTL_S, self.now()),
            )
        self.audit(agent["id"], "pairing.challenge_created", {"pairing_id": pid}, agent["id"])
        return {"pairing_id": pid, "code": f"{code[:4]}-{code[4:]}", "expires_at": int(self.now() + PAIR_TTL_S)}

    async def complete_pairing(self, body: dict, remote: str) -> dict:
        if not (self.pair_fail_ip.allowed(remote) and self.pair_fail_all.allowed("all")):
            raise ApiError(429, "rate_limited", "Too many failed pairing attempts. Wait and try again.")

        def fail(status=400, code="invalid_pairing_code", msg="Pairing code is invalid, expired or already used."):
            self.pair_fail_ip.record(remote)
            self.pair_fail_all.record("all")
            raise ApiError(status, code, msg)

        code_norm = normalize_code(body["code"])
        if len(code_norm) != 8 or any(ch not in CODE_ALPHABET for ch in code_norm):
            fail()
        if not crypto.valid_public_key(body["public_key"]) or not crypto.verify(
            body["public_key"], crypto.pairing_pop_message(code_norm, body["name"], body["public_key"]), body["pop_sig"]
        ):
            fail(400, "bad_proof_of_possession", "Phone could not prove it holds the key it is registering.")
        now = self.now()
        cands = self.db.all(
            "SELECT * FROM pairing_challenges WHERE locator=? AND state='awaiting_code' AND expires_at>?", (code_norm[:4], now)
        )
        match = None
        for ch in cands:
            if hmac.compare_digest(ch["code_hash"], self._code_hash(code_norm)):
                match = ch
            else:
                attempts = ch["attempts"] + 1
                self.db.execute(
                    "UPDATE pairing_challenges SET attempts=?, state=CASE WHEN ?>=? THEN 'locked' ELSE state END WHERE id=?",
                    (attempts, attempts, MAX_CODE_ATTEMPTS, ch["id"]),
                )
        if match is None:
            fail()
        agent = self.device(match["agent_id"])
        if agent is None or agent["status"] != "active":
            fail()
        existing = self.db.one("SELECT * FROM devices WHERE public_key=?", (body["public_key"],))
        with self.db.tx() as c:
            if existing:
                if existing["status"] == "revoked":
                    raise ApiError(403, "device_revoked", "This phone key was revoked; generate a new key and pair again.")
                if existing["role"] != "phone":
                    fail()
                phone_id = existing["id"]
                c.execute("UPDATE devices SET name=?, platform=? WHERE id=?", (body["name"], body["platform"], phone_id))
            else:
                phone_id = "ph_" + secrets.token_hex(8)
                c.execute(
                    "INSERT INTO devices(id,role,name,platform,public_key,status,created_at) VALUES(?,?,?,?,?,'pending',?)",
                    (phone_id, "phone", body["name"], body["platform"], body["public_key"], now),
                )
            c.execute(
                "UPDATE pairing_challenges SET state='pending_approval', used_at=?, phone_id=?, requested_scopes=?, expires_at=? WHERE id=?",
                (now, phone_id, json.dumps(sorted(set(body["requested_scopes"]))), now + APPROVAL_TTL_S, match["id"]),
            )
        phone = self.device(phone_id)
        self.audit(phone_id, "pairing.code_redeemed", {"pairing_id": match["id"], "phone": body["name"]}, phone_id, agent["id"])
        await self._push(agent["id"], self._pairing_request_msg(match["id"]))
        return {
            "pairing_id": match["id"], "phone_id": phone_id, "state": "pending_approval",
            "agent": self._public(agent), "approval_expires_at": int(now + APPROVAL_TTL_S),
            "phone_fingerprint": crypto.fingerprint(phone["public_key"]),
        }

    def _pairing_request_msg(self, pairing_id: str) -> dict:
        ch = self.db.one("SELECT * FROM pairing_challenges WHERE id=?", (pairing_id,))
        phone = self.device(ch["phone_id"])
        return {
            "type": "pairing.requested", "pairing_id": pairing_id, "phone": self._public(phone),
            "requested_scopes": json.loads(ch["requested_scopes"] or "[]"), "expires_at": int(ch["expires_at"]),
        }

    def _load_challenge(self, dev, pairing_id: str):
        ch = self.db.one("SELECT * FROM pairing_challenges WHERE id=?", (pairing_id,))
        if ch is None or dev["id"] not in (ch["agent_id"], ch["phone_id"]):
            raise ApiError(404, "not_found", "No such pairing.")
        if ch["state"] in ("awaiting_code", "pending_approval", "approved") and self.now() > ch["expires_at"]:
            self.db.execute("UPDATE pairing_challenges SET state='expired' WHERE id=?", (pairing_id,))
            ch = self.db.one("SELECT * FROM pairing_challenges WHERE id=?", (pairing_id,))
        return ch

    def get_pairing(self, dev, pairing_id: str) -> dict:
        ch = self._load_challenge(dev, pairing_id)
        out = {"pairing_id": ch["id"], "state": ch["state"], "agent": self._public(self.device(ch["agent_id"])),
               "granted_scopes": json.loads(ch["granted_scopes"] or "[]"), "requested_scopes": json.loads(ch["requested_scopes"] or "[]")}
        if ch["phone_id"]:
            out["phone"] = self._public(self.device(ch["phone_id"]))
        return out

    def decide_pairing(self, agent, pairing_id: str, approve: bool, granted: list[str]) -> dict:
        ch = self._load_challenge(agent, pairing_id)
        if ch["agent_id"] != agent["id"]:
            raise ApiError(404, "not_found", "No such pairing.")
        if ch["state"] != "pending_approval":
            raise ApiError(409, "bad_state", f"Pairing is {ch['state']}; cannot decide.")
        requested = set(json.loads(ch["requested_scopes"] or "[]"))
        if not set(granted) <= requested:
            raise ApiError(400, "scope_not_requested", "Cannot grant scopes the phone did not request.")
        state = "approved" if approve else "denied"
        self.db.execute("UPDATE pairing_challenges SET state=?, granted_scopes=? WHERE id=?",
                        (state, json.dumps(sorted(set(granted))) if approve else "[]", pairing_id))
        self.audit(agent["id"], f"pairing.{state}", {"pairing_id": pairing_id, "scopes": sorted(granted) if approve else []}, agent["id"], ch["phone_id"])
        return {"pairing_id": pairing_id, "state": state}

    async def confirm_pairing(self, phone, pairing_id: str) -> dict:
        ch = self._load_challenge(phone, pairing_id)
        if ch["phone_id"] != phone["id"]:
            raise ApiError(404, "not_found", "No such pairing.")
        if ch["state"] != "approved":
            raise ApiError(409, "bad_state", f"Pairing is {ch['state']}; it must be approved on the PC first.")
        scopes = json.loads(ch["granted_scopes"] or "[]")
        rid = "pg_" + secrets.token_hex(8)
        with self.db.tx() as c:
            c.execute("UPDATE pairings SET state='revoked', revoked_at=? WHERE agent_id=? AND phone_id=? AND state='active'",
                      (self.now(), ch["agent_id"], phone["id"]))
            c.execute("INSERT INTO pairings(id,agent_id,phone_id,scopes,state,created_at) VALUES(?,?,?,?, 'active', ?)",
                      (rid, ch["agent_id"], phone["id"], json.dumps(scopes), self.now()))
            c.execute("UPDATE devices SET status='active' WHERE id=? AND status='pending'", (phone["id"],))
            c.execute("UPDATE pairing_challenges SET state='active' WHERE id=?", (pairing_id,))
        self.audit(phone["id"], "pairing.completed", {"pairing_id": pairing_id, "scopes": scopes}, phone["id"], ch["agent_id"])
        await self._push(ch["agent_id"], {"type": "pairing.active", "pairing_id": pairing_id, "phone_id": phone["id"], "scopes": scopes})
        return {"pairing_id": pairing_id, "state": "active", "agent_id": ch["agent_id"], "scopes": scopes}

    # -------------------------------------------------------------- devices
    def list_devices(self, dev) -> list[dict]:
        out = []
        if dev["role"] == "phone":
            rows = self.db.all(
                "SELECT d.*, p.scopes FROM pairings p JOIN devices d ON d.id=p.agent_id WHERE p.phone_id=? AND p.state='active' AND d.status='active'", (dev["id"],))
            for r in rows:
                out.append({"id": r["id"], "name": r["name"], "platform": r["platform"], "online": self.is_online(r["id"]),
                            "last_seen": r["last_seen"], "scopes": json.loads(r["scopes"]),
                            "session_active": self._session_active(r["id"], dev["id"]), "fingerprint": crypto.fingerprint(r["public_key"]),
                            "public_key": r["public_key"]})
        else:
            rows = self.db.all(
                "SELECT d.*, p.scopes FROM pairings p JOIN devices d ON d.id=p.phone_id WHERE p.agent_id=? AND p.state='active' AND d.status='active'", (dev["id"],))
            for r in rows:
                out.append({"id": r["id"], "name": r["name"], "platform": r["platform"], "last_seen": r["last_seen"],
                            "scopes": json.loads(r["scopes"]), "session_active": self._session_active(dev["id"], r["id"]),
                            "fingerprint": crypto.fingerprint(r["public_key"])})
        return out

    def _end_sessions(self, agent_id: str, phone_id: str | None = None):
        if phone_id:
            self.db.execute("UPDATE sessions SET ended_at=? WHERE agent_id=? AND phone_id=? AND ended_at IS NULL", (self.now(), agent_id, phone_id))
        else:
            self.db.execute("UPDATE sessions SET ended_at=? WHERE agent_id=? AND ended_at IS NULL", (self.now(), agent_id))

    async def revoke(self, dev, target_id: str) -> dict:
        target = self.device(target_id)
        if target is None:
            raise ApiError(404, "not_found", "No such device.")
        if target["id"] == dev["id"]:  # self-revocation: invalidate this device's credentials entirely
            affected = self.db.all("SELECT * FROM pairings WHERE (agent_id=? OR phone_id=?) AND state='active'", (dev["id"], dev["id"]))
            with self.db.tx() as c:
                c.execute("UPDATE devices SET status='revoked', revoked_at=? WHERE id=?", (self.now(), dev["id"]))
                c.execute("UPDATE pairings SET state='revoked', revoked_at=? WHERE (agent_id=? OR phone_id=?) AND state='active'", (self.now(), dev["id"], dev["id"]))
            for p in affected:
                self._end_sessions(p["agent_id"], p["phone_id"])
                await self._push(p["agent_id"], {"type": "pairing.revoked", "phone_id": p["phone_id"]})
            self.audit(dev["id"], "device.revoked", {}, dev["id"])
            conn = self.agents.get(dev["id"])
            if conn:
                await conn.ws.close()
            return {"revoked": "device", "id": dev["id"]}
        agent_id, phone_id = (dev["id"], target["id"]) if dev["role"] == "agent" else (target["id"], dev["id"])
        if dev["role"] == target["role"] or not self._active_pairing(agent_id, phone_id):
            raise ApiError(404, "not_found", "No active pairing with that device.")
        self.db.execute("UPDATE pairings SET state='revoked', revoked_at=? WHERE agent_id=? AND phone_id=? AND state='active'", (self.now(), agent_id, phone_id))
        self._end_sessions(agent_id, phone_id)
        await self._push(agent_id, {"type": "pairing.revoked", "phone_id": phone_id})
        self._fail_pending(agent_id, "pairing_revoked", only_phone=phone_id)
        self.audit(dev["id"], "pairing.revoked", {}, dev["id"], target["id"])
        return {"revoked": "pairing", "id": target["id"]}

    async def connect(self, phone, agent_id: str) -> dict:
        if phone["role"] == "phone":
            self._require_power(phone)
        if phone["role"] != "phone" or not self._active_pairing(agent_id, phone["id"]):
            raise ApiError(403, "not_paired", "This phone is not paired with that PC.")
        if not self.is_online(agent_id):
            raise ApiError(409, "agent_offline", "That PC is offline. KALI will not queue commands silently.")
        self._end_sessions(agent_id, phone["id"])
        sid = "ss_" + secrets.token_hex(8)
        self.db.execute("INSERT INTO sessions(id,agent_id,phone_id,started_at) VALUES(?,?,?,?)", (sid, agent_id, phone["id"], self.now()))
        await self._push(agent_id, {"type": "session.started", "session_id": sid, "phone_id": phone["id"], "phone_name": phone["name"]})
        self.audit(phone["id"], "session.started", {"session_id": sid}, phone["id"], agent_id)
        return {"session_id": sid, "agent_id": agent_id}

    async def disconnect(self, phone, agent_id: str) -> dict:
        if not self._active_pairing(agent_id, phone["id"]):
            raise ApiError(403, "not_paired", "This phone is not paired with that PC.")
        self._end_sessions(agent_id, phone["id"])
        await self._push(agent_id, {"type": "session.ended", "phone_id": phone["id"]})
        self.audit(phone["id"], "session.ended", {}, phone["id"], agent_id)
        return {"disconnected": True}

    # ------------------------------------------------------------ settings
    def _phone_only(self, dev):
        if dev["role"] != "phone":
            raise ApiError(403, "phones_only", "Only paired phones have personal settings, history and memory.")

    def get_settings(self, phone) -> dict:
        self._phone_only(phone)
        row = self.db.one("SELECT data FROM phone_settings WHERE phone_id=?", (phone["id"],))
        cur = ksettings.merge(ksettings.defaults(), json.loads(row["data"])) if row else ksettings.defaults()
        return {**cur, **ksettings.wake_phrases(cur["assistant_name"]), "voice_presets": ksettings.VOICE_PRESETS}

    def _require_power(self, phone):
        if not self.get_settings(phone)["power_on"]:
            raise ApiError(423, "kali_off", "KALI is switched off. Switch it on to use it.")

    async def put_settings(self, phone, patch: dict) -> dict:
        self._phone_only(phone)
        cur = self.get_settings(phone)
        base = {k: cur[k] for k in ksettings.DEFAULTS}
        new = ksettings.merge(base, patch)
        self.db.execute("INSERT INTO phone_settings(phone_id,data,updated_at) VALUES(?,?,?) ON CONFLICT(phone_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                        (phone["id"], json.dumps(new), self.now()))
        self.audit(phone["id"], "settings.updated", {"fields": sorted(patch)}, phone["id"])
        if patch.get("power_on") is False and cur["power_on"]:      # switching OFF: cut every live session right now
            for p in self.db.all("SELECT agent_id FROM pairings WHERE phone_id=? AND state='active'", (phone["id"],)):
                self._end_sessions(p["agent_id"], phone["id"])
                await self._push(p["agent_id"], {"type": "session.ended", "phone_id": phone["id"]})
            self.audit(phone["id"], "power.off", {}, phone["id"])
        elif patch.get("power_on") is True and not cur["power_on"]:
            self.audit(phone["id"], "power.on", {}, phone["id"])
        return self.get_settings(phone)

    # ------------------------------------------------------------ conversations & memory
    def _own_conversation(self, phone, cid: str):
        row = self.db.one("SELECT * FROM conversations WHERE id=? AND phone_id=?", (cid, phone["id"]))
        if row is None:
            raise ApiError(404, "not_found", "No such conversation.")
        return row

    def create_conversation(self, phone, title: str = "New conversation") -> dict:
        self._phone_only(phone)
        n = self.db.one("SELECT COUNT(*) c FROM conversations WHERE phone_id=?", (phone["id"],))["c"]
        if n >= MAX_CONVERSATIONS:  # prune the oldest so storage stays bounded
            for r in self.db.all("SELECT id FROM conversations WHERE phone_id=? ORDER BY updated_at LIMIT ?", (phone["id"], n - MAX_CONVERSATIONS + 1)):
                self.db.execute("DELETE FROM conversations WHERE id=?", (r["id"],))
        cid = "cv_" + secrets.token_hex(8)
        self.db.execute("INSERT INTO conversations(id,phone_id,title,created_at,updated_at) VALUES(?,?,?,?,?)", (cid, phone["id"], title[:80], self.now(), self.now()))
        return {"conversation_id": cid, "title": title[:80]}

    def rename_conversation(self, phone, cid: str, title: str) -> dict:
        self._phone_only(phone)
        self._own_conversation(phone, cid)
        title = " ".join(title.split())
        if not title or len(title) > 80:
            raise ApiError(400, "invalid_request", "Conversation title must contain 1 to 80 characters.")
        self.db.execute(
            "UPDATE conversations SET title=? WHERE id=? AND phone_id=?",
            (title, cid, phone["id"]),
        )
        self.audit(phone["id"], "conversation.renamed", {"conversation_id": cid}, phone["id"])
        return {"conversation_id": cid, "title": title}

    def list_conversations(self, phone) -> list[dict]:
        self._phone_only(phone)
        rows = self.db.all("SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) n FROM conversations c WHERE phone_id=? ORDER BY updated_at DESC LIMIT 100", (phone["id"],))
        return [{"id": r["id"], "title": r["title"], "updated_at": r["updated_at"], "message_count": r["n"]} for r in rows]

    def get_messages(self, phone, cid: str, limit: int = 100) -> list[dict]:
        self._phone_only(phone)
        self._own_conversation(phone, cid)
        rows = self.db.all("SELECT * FROM (SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id", (cid, max(1, min(limit, 500))))
        return [{"id": r["id"], "role": r["role"], "text": r["text"], "meta": json.loads(r["meta"]) if r["meta"] else None, "at": r["created_at"]} for r in rows]

    def delete_conversation(self, phone, cid: str | None) -> dict:
        self._phone_only(phone)
        if cid is None:  # delete ALL of this phone's history
            n = self.db.execute("DELETE FROM conversations WHERE phone_id=?", (phone["id"],)).rowcount
            self.db.execute("DELETE FROM messages WHERE phone_id=?", (phone["id"],))
        else:
            self._own_conversation(phone, cid)
            self.db.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
            n = self.db.execute("DELETE FROM conversations WHERE id=?", (cid,)).rowcount
        self.audit(phone["id"], "conversation.deleted", {"all": cid is None, "count": n}, phone["id"])
        return {"deleted": n}

    def list_memory(self, phone) -> list[dict]:
        self._phone_only(phone)
        return [{"id": r["id"], "text": r["text"], "source": r["source"], "created_at": r["created_at"]}
                for r in self.db.all("SELECT * FROM memory_items WHERE phone_id=? ORDER BY created_at", (phone["id"],))]

    def add_memory(self, phone, text: str, source: str = "user") -> dict:
        self._phone_only(phone)
        text = " ".join(text.split())[:500]
        if len(text) < 3:
            raise ApiError(400, "invalid_request", "Memory text is too short.")
        if self.db.one("SELECT COUNT(*) c FROM memory_items WHERE phone_id=?", (phone["id"],))["c"] >= MAX_MEMORY_ITEMS:
            raise ApiError(409, "memory_full", f"Memory is full ({MAX_MEMORY_ITEMS} items). Delete some first.")
        mid = "mm_" + secrets.token_hex(8)
        self.db.execute("INSERT INTO memory_items(id,phone_id,text,source,created_at) VALUES(?,?,?,?,?)", (mid, phone["id"], text, source, self.now()))
        self.audit(phone["id"], "memory.added", {"source": source}, phone["id"])  # the text itself is never audited
        return {"id": mid, "text": text}

    def delete_memory(self, phone, mid: str | None) -> dict:
        self._phone_only(phone)
        if mid is None:
            n = self.db.execute("DELETE FROM memory_items WHERE phone_id=?", (phone["id"],)).rowcount
        else:
            n = self.db.execute("DELETE FROM memory_items WHERE id=? AND phone_id=?", (mid, phone["id"])).rowcount
            if n == 0:
                raise ApiError(404, "not_found", "No such memory item.")
        self.audit(phone["id"], "memory.deleted", {"all": mid is None, "count": n}, phone["id"])
        return {"deleted": n}

    async def chat(self, phone, agent_id: str, text: str, conversation_id: str | None, incognito: bool) -> dict:
        self._phone_only(phone)
        self._require_power(phone)
        pair = self._active_pairing(agent_id, phone["id"])
        if not pair:
            raise ApiError(403, "not_paired", "This phone is not paired with that PC.")
        st = self.get_settings(phone)
        if conversation_id:
            self._own_conversation(phone, conversation_id)
        keep = st["save_history"] and not incognito
        remember = _REMEMBER.match(text.strip())
        if remember and st["memory_enabled"] and not incognito:  # memory is only ever written on an explicit user request
            saved = self.add_memory(phone, remember.group("t"), "voice_or_chat")
            plan = Plan(f"Okay, I'll remember: {saved['text']}", source="memory")
        elif remember:
            plan = Plan("Memory is off (or this is a private chat), so I haven't saved that.", source="memory")
        elif _RECALL.match(text.strip()):
            items = self.list_memory(phone) if st["memory_enabled"] else []
            plan = Plan("Here is what you asked me to remember: " + "; ".join(i["text"] for i in items[:20]) if items else "You haven't asked me to remember anything yet.", source="memory")
        else:
            history = []
            if conversation_id and keep:
                history = [{"role": m["role"], "content": m["text"]} for m in self.get_messages(phone, conversation_id, 10)]
            notes = [i["text"] for i in self.list_memory(phone)] if st["memory_enabled"] and not incognito else []
            plan = await asyncio.to_thread(self.assistant.respond, text, set(json.loads(pair["scopes"])), history, notes, st["assistant_name"])
        if keep:
            if not conversation_id:
                conversation_id = self.create_conversation(phone, " ".join(text.split())[:40] or "Conversation")["conversation_id"]
            n = self.db.one("SELECT COUNT(*) c FROM messages WHERE conversation_id=?", (conversation_id,))["c"]
            if n >= MAX_MESSAGES_PER_CONVERSATION:
                self.db.execute("DELETE FROM messages WHERE id IN (SELECT id FROM messages WHERE conversation_id=? ORDER BY id LIMIT 100)", (conversation_id,))
            now = self.now()
            self.db.execute("INSERT INTO messages(conversation_id,phone_id,role,text,created_at) VALUES(?,?,?,?,?)", (conversation_id, phone["id"], "user", text[:2000], now))
            self.db.execute("INSERT INTO messages(conversation_id,phone_id,role,text,meta,created_at) VALUES(?,?,?,?,?,?)",
                            (conversation_id, phone["id"], "assistant", plan.reply[:2000], json.dumps({"proposals": [p.tool for p in plan.proposals]}), now))
            self.db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conversation_id))
        self.audit(phone["id"], "assistant.chat", {"source": plan.source, "saved": keep, "proposals": [p.tool for p in plan.proposals]}, phone["id"], agent_id)
        return {"conversation_id": conversation_id if keep else None, "plan": plan.to_dict()}

    # ------------------------------------------------------------ assistant
    async def assistant_plan(self, phone, agent_id: str, text: str) -> dict:
        if phone["role"] != "phone":
            raise ApiError(403, "phones_only", "Only paired phones can use the assistant.")
        self._require_power(phone)
        pair = self._active_pairing(agent_id, phone["id"])
        if not pair:
            raise ApiError(403, "not_paired", "This phone is not paired with that PC.")
        plan = await asyncio.to_thread(self.assistant.respond, text, set(json.loads(pair["scopes"])))
        self.audit(phone["id"], "assistant.planned", {"source": plan.source, "proposals": [p.tool for p in plan.proposals], "rejected": [r["reason"] for r in plan.rejected]}, phone["id"], agent_id)
        return plan.to_dict()

    # ------------------------------------------------------------- commands
    async def submit_command(self, phone, agent_id: str, envelope: dict, wait: float) -> tuple[int, dict]:
        if phone["role"] != "phone":
            raise ApiError(403, "phones_only", "Only paired phones can send commands.")
        self._require_power(phone)
        pair = self._active_pairing(agent_id, phone["id"])
        if not pair:
            raise ApiError(403, "not_paired", "This phone is not paired with that PC.")
        try:
            p = env.open_envelope(phone["public_key"], envelope, env.COMMAND_SCHEMA, self.now())
        except ValidationError as e:
            raise ApiError(400, "invalid_envelope", str(e)) from None
        if p["agent_id"] != agent_id or p["phone_id"] != phone["id"]:
            raise ApiError(400, "invalid_envelope", "Envelope addressed to a different device.")
        tool = get_tool(p["tool"])
        if tool is None:
            raise ApiError(400, "unknown_tool", "Tool is not in the registry.")
        try:
            tool.validate_args(p["args"])
        except ValidationError as e:
            raise ApiError(400, "invalid_arguments", str(e)) from None
        if tool.permission not in json.loads(pair["scopes"]):
            self.audit(phone["id"], "command.denied", {"tool": tool.name, "reason": "scope"}, phone["id"], agent_id)
            raise ApiError(403, "permission_denied", f"This phone was not granted '{tool.permission}'.")
        if not self._session_active(agent_id, phone["id"]):
            raise ApiError(409, "no_active_session", "Connect to the PC first.")
        if not self.is_online(agent_id):
            raise ApiError(409, "agent_offline", "That PC is offline. KALI will not queue commands silently.")
        self._claim_nonce("cmd:" + phone["id"], p["nonce"])
        try:
            self.db.execute(
                "INSERT INTO command_requests(id,agent_id,phone_id,tool_name,args_sha256,risk_level,status,requested_at) VALUES(?,?,?,?,?,?,'sent',?)",
                (p["command_id"], agent_id, phone["id"], tool.name, crypto.sha256_hex(crypto.canonical_json(p["args"])), tool.risk, self.now()),
            )
        except sqlite3.IntegrityError:
            raise ApiError(409, "duplicate_command", "command_id already used.") from None
        self.audit(phone["id"], "command.requested", {"command_id": p["command_id"], "tool": tool.name, "risk": tool.risk}, phone["id"], agent_id)
        return await self._dispatch(agent_id, p["command_id"], {"type": "command.request", "envelope": envelope}, wait)

    async def confirm_command(self, phone, command_id: str, envelope: dict, wait: float) -> tuple[int, dict]:
        self._phone_only(phone)
        self._require_power(phone)
        row = self.db.one("SELECT * FROM command_requests WHERE id=?", (command_id,))
        if row is None or row["phone_id"] != phone["id"]:
            raise ApiError(404, "not_found", "No such command.")
        if row["status"] != "confirmation_required":
            raise ApiError(409, "bad_state", f"Command is {row['status']}; nothing to confirm.")
        try:
            p = env.open_envelope(phone["public_key"], envelope, env.CONFIRM_SCHEMA, self.now())
        except ValidationError as e:
            raise ApiError(400, "invalid_envelope", str(e)) from None
        if p["command_id"] != command_id or p["phone_id"] != phone["id"] or p["agent_id"] != row["agent_id"]:
            raise ApiError(400, "invalid_envelope", "Envelope does not match this command.")
        if not self._active_pairing(row["agent_id"], phone["id"]) or not self._session_active(row["agent_id"], phone["id"]):
            raise ApiError(409, "no_active_session", "Connect to the PC first.")
        if not self.is_online(row["agent_id"]):
            raise ApiError(409, "agent_offline", "That PC is offline.")
        self._claim_nonce("cmd:" + phone["id"], p["nonce"])
        self.db.execute("UPDATE command_requests SET status='sent' WHERE id=?", (command_id,))
        self.audit(phone["id"], "command.confirmed", {"command_id": command_id}, phone["id"], row["agent_id"])
        return await self._dispatch(row["agent_id"], command_id, {"type": "command.confirm", "envelope": envelope}, wait)

    async def _dispatch(self, agent_id: str, command_id: str, msg: dict, wait: float) -> tuple[int, dict]:
        fut = asyncio.get_running_loop().create_future()
        self.pending[command_id] = (agent_id, fut)
        if not await self._push(agent_id, msg):
            self.pending.pop(command_id, None)
            self.db.execute("UPDATE command_requests SET status='failed', error_code='agent_offline', completed_at=? WHERE id=?", (self.now(), command_id))
            raise ApiError(409, "agent_offline", "That PC is offline.")
        try:
            result = await asyncio.wait_for(asyncio.shield(fut), max(0.0, wait))
        except asyncio.TimeoutError:
            return 202, {"command_id": command_id, "status": "pending"}
        if result is None:
            raise ApiError(502, "agent_offline", "The PC disconnected before answering.")
        return 200, {"command_id": command_id, **result}

    def get_command(self, dev, command_id: str) -> dict:
        row = self.db.one("SELECT * FROM command_requests WHERE id=?", (command_id,))
        if row is None or dev["id"] not in (row["phone_id"], row["agent_id"]):
            raise ApiError(404, "not_found", "No such command.")
        out = {"command_id": command_id, "status": row["status"], "tool": row["tool_name"], "error_code": row["error_code"]}
        cached = self.results.get(command_id)
        if cached and cached[0] > self.now():
            out["result"] = cached[1]["result"]
        return out

    def _fail_pending(self, agent_id: str, code: str, only_phone: str | None = None):
        for cid, (aid, fut) in list(self.pending.items()):
            if aid != agent_id:
                continue
            row = self.db.one("SELECT phone_id FROM command_requests WHERE id=?", (cid,))
            if only_phone and (row is None or row["phone_id"] != only_phone):
                continue
            self.db.execute("UPDATE command_requests SET status='failed', error_code=?, completed_at=? WHERE id=? AND status IN('sent','confirmation_required')", (code, self.now(), cid))
            if not fut.done():
                fut.set_result(None)
            self.pending.pop(cid, None)

    def activity(self, dev, limit: int = 50) -> list[dict]:
        limit = max(1, min(int(limit), 200))
        rows = self.db.all("SELECT * FROM audit_events WHERE device_id=? OR peer_id=? ORDER BY id DESC LIMIT ?", (dev["id"], dev["id"], limit))
        return [{"id": r["id"], "ts": r["ts"], "actor": r["actor"], "device_id": r["device_id"], "peer_id": r["peer_id"],
                 "event": r["event_type"], "details": json.loads(r["details"])} for r in rows]

    # ------------------------------------------------------- agent websocket
    async def run_agent_connection(self, agent, ws: WebSocket):
        now = self.now()
        conn = AgentConn(agent["id"], ws, now, now, {})
        old = self.agents.get(agent["id"])
        self.agents[agent["id"]] = conn
        if old:
            await old.ws.close()
        self.db.execute("UPDATE devices SET last_seen=? WHERE id=?", (now, agent["id"]))
        self.audit(agent["id"], "agent.connected", {}, agent["id"])
        try:
            await ws.send_json({"type": "session.accepted", "server_time": int(now), "heartbeat_s": HEARTBEAT_S})
            for ch in self.db.all("SELECT id FROM pairing_challenges WHERE agent_id=? AND state='pending_approval' AND expires_at>?", (agent["id"], now)):
                await ws.send_json(self._pairing_request_msg(ch["id"]))
            while True:
                msg = await asyncio.wait_for(ws.recv_json(), HEARTBEAT_TIMEOUT_S)
                await self._on_agent_message(conn, agent, msg)
        except (WSClosed, asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            if self.agents.get(agent["id"]) is conn:
                del self.agents[agent["id"]]
                self._end_sessions(agent["id"])
                self._fail_pending(agent["id"], "agent_offline")
                self.audit(agent["id"], "agent.disconnected", {}, agent["id"])
            await ws.close()

    async def _on_agent_message(self, conn: AgentConn, agent, msg):
        if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
            return
        t = msg["type"]
        if t == "agent.heartbeat":
            conn.last_hb = self.now()
            self.db.execute("UPDATE devices SET last_seen=? WHERE id=?", (conn.last_hb, agent["id"]))
        elif t == "agent.hello":
            conn.last_hb = self.now()
            conn.info = {"version": str(msg.get("version", ""))[:32], "tools": [str(x)[:64] for x in (msg.get("tools") or [])][:50]}
        elif t == "command.result":
            self._on_result(conn, agent, msg.get("envelope"))
        elif t == "pairing.local_revoked" and isinstance(msg.get("phone_id"), str):
            if self.device(msg["phone_id"]) and self._active_pairing(agent["id"], msg["phone_id"]):
                await self.revoke(agent, msg["phone_id"])

    def _on_result(self, conn: AgentConn, agent, envelope):
        try:
            p = env.open_envelope(agent["public_key"], envelope, env.RESULT_SCHEMA, check_time=False)
        except ValidationError:
            self.audit(agent["id"], "agent.bad_result", {}, agent["id"])
            return
        row = self.db.one("SELECT * FROM command_requests WHERE id=?", (p["command_id"],))
        if row is None or row["agent_id"] != agent["id"] or p["agent_id"] != agent["id"] or row["status"] not in ("sent",):
            return
        status = {"ok": "completed", "error": "failed", "rejected": "rejected", "confirmation_required": "confirmation_required"}[p["status"]]
        err = (p.get("error") or {}).get("code") if isinstance(p.get("error"), dict) else None
        done = None if status == "confirmation_required" else self.now()
        self.db.execute("UPDATE command_requests SET status=?, error_code=?, completed_at=? WHERE id=?", (status, err, done, row["id"]))
        self.audit(agent["id"], "command.result", {"command_id": row["id"], "tool": row["tool_name"], "status": status, "error_code": err}, agent["id"], row["phone_id"])
        out = {"status": status, "result": envelope}
        self.results[row["id"]] = (self.now() + RESULT_TTL_S, out)
        item = self.pending.pop(row["id"], None)
        if item and not item[1].done():
            item[1].set_result(out)
