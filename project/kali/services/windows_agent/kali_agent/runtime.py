from __future__ import annotations

import os
import time
from dataclasses import dataclass

from kali_protocol.client import SignedClient
from kali_protocol.crypto import KeyPair

from .executor import Executor
from .file_index.indexer import Indexer
from .identity import load_or_create_key
from .store import AgentStore
from .tools.context import ToolContext


@dataclass
class Runtime:
    data_dir: str
    store: AgentStore
    indexer: Indexer
    ctx: ToolContext
    kp: KeyPair
    executor: Executor | None
    agent_id: str | None
    server_url: str | None
    ca_file: str | None
    clock: object = time.time

    def client(self) -> SignedClient:
        return SignedClient(self.server_url, self.agent_id, self.kp, self.ca_file, self.clock)


def open_runtime(data_dir: str, clock=time.time, ctx_overrides: dict | None = None, key_protector=None) -> Runtime:
    os.makedirs(data_dir, exist_ok=True)
    store = AgentStore(os.path.join(data_dir, "agent.db"), clock)
    kp = load_or_create_key(data_dir, key_protector)
    indexer = Indexer(store)
    ctx = ToolContext(store, indexer, **(ctx_overrides or {}))
    agent_id = store.get_setting("device_id")
    ex = Executor(store, ctx, kp, agent_id, clock) if agent_id else None
    return Runtime(data_dir, store, indexer, ctx, kp, ex, agent_id, store.get_setting("server_url"), store.get_setting("ca_file"), clock)


def enroll(rt: Runtime, server_url: str, token: str, name: str, ca_file: str | None = None) -> str:
    c = SignedClient(server_url, ca_file=ca_file)
    r = c.request("POST", "/api/v1/agents/enroll", {"name": name, "platform": "windows" if os.name == "nt" else "linux", "public_key": rt.kp.public_b64},
                  signed=False, headers={"X-Kali-Enroll-Token": token})
    if not r.ok:
        raise RuntimeError(f"enrollment failed: {r.error_code or r.status} - {(r.body.get('error') or {}).get('message', '')}")
    rt.store.set_setting("device_id", r.body["device_id"])
    rt.store.set_setting("server_url", server_url)
    rt.store.set_setting("device_name", name)
    if ca_file:
        rt.store.set_setting("ca_file", os.path.abspath(ca_file))
    rt.store.audit("agent.enrolled", {"server": server_url})
    return r.body["device_id"]
