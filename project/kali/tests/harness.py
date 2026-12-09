"""Shared test harness: in-process control plane on a background thread, fake clock, phone/agent stubs."""
from __future__ import annotations

import asyncio
import datetime
import ipaddress
import os
import shutil
import tempfile
import threading
import time

from kali_control_plane.server import build_server
from kali_protocol.client import SignedClient
from kali_protocol.crypto import KeyPair, pairing_pop_message

ALL_SCOPES = ["device.status", "apps.launch", "web.open", "media.open", "files.read", "files.open", "files.organize", "files.transfer"]


class Clock:
    def __init__(self, t: float | None = None):
        self.t = t if t is not None else time.time()

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float):
        self.t += s


def make_self_signed(dirpath: str) -> tuple[str, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "kali-test")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    c, k = os.path.join(dirpath, "cert.pem"), os.path.join(dirpath, "key.pem")
    with open(c, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(k, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return c, k


class ServerThread:
    def __init__(self, clock: Clock | None = None, tls: tuple[str, str] | None = None, host: str = "127.0.0.1", ca_file: str | None = None):
        self.clock = clock or Clock()
        self.host, self.ca_file = host, ca_file
        self.tmp = tempfile.mkdtemp(prefix="kali-cp-")
        self.tls = tls
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.srv = build_server(self.tmp, self.clock)
        self.core = self.srv.core
        self.thread.start()
        self.port = self.call(self.srv.start(host, 0, *(tls or (None, None))))
        self.scheme = "https" if tls else "http"

    def call(self, coro, timeout=15):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    @property
    def base_url(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}"

    @property
    def enroll_token(self) -> str:
        with open(os.path.join(self.tmp, "enroll_token")) as f:
            return f.read().strip()

    def stop(self):
        try:
            self.call(self.srv.stop())
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(5)
            self.loop.close()
            self.srv.core.db.close()
            shutil.rmtree(self.tmp, ignore_errors=True)


class HttpAgentStub:
    """Enrolls/pairs like a real agent but speaks only HTTP (used for pairing/auth tests)."""

    def __init__(self, server: ServerThread, name="Test PC"):
        self.server, self.name, self.kp, self.device_id = server, name, KeyPair.generate(), None

    def client(self) -> SignedClient:
        return SignedClient(self.server.base_url, self.device_id, self.kp, ca_file=self.server.ca_file, clock=self.server.clock)

    def enroll(self, token: str | None = None):
        r = SignedClient(self.server.base_url, ca_file=self.server.ca_file).request(
            "POST", "/api/v1/agents/enroll", {"name": self.name, "platform": "windows", "public_key": self.kp.public_b64},
            signed=False, headers={"X-Kali-Enroll-Token": token or self.server.enroll_token})
        if r.ok:
            self.device_id = r.body["device_id"]
        return r

    def challenge(self):
        return self.client().request("POST", "/api/v1/pairing/challenges", {})

    def decide(self, pairing_id: str, approve=True, scopes=None):
        return self.client().request("POST", f"/api/v1/pairing/{pairing_id}/decision",
                                     {"approve": approve, "granted_scopes": ALL_SCOPES if scopes is None else scopes})


class PhoneStub:
    def __init__(self, server: ServerThread, name="Test Phone"):
        self.server, self.name, self.kp, self.device_id = server, name, KeyPair.generate(), None

    def client(self) -> SignedClient:
        return SignedClient(self.server.base_url, self.device_id, self.kp, ca_file=self.server.ca_file, clock=self.server.clock)

    def redeem(self, code: str, scopes=None, kp: KeyPair | None = None, tamper_pop=False):
        kp = kp or self.kp
        norm = code.replace("-", "").upper()
        pop = kp.sign(pairing_pop_message("ZZZZZZZZ" if tamper_pop else norm, self.name, kp.public_b64))
        r = SignedClient(self.server.base_url, ca_file=self.server.ca_file).request(
            "POST", "/api/v1/pairing/complete",
            {"code": code, "name": self.name, "platform": "android", "public_key": kp.public_b64,
             "requested_scopes": ALL_SCOPES if scopes is None else scopes, "pop_sig": pop}, signed=False)
        if r.ok:
            self.device_id = r.body["phone_id"]
        return r

    def confirm(self, pairing_id: str):
        return self.client().request("POST", f"/api/v1/pairing/{pairing_id}/confirm", {})


def pair(server: ServerThread, agent: HttpAgentStub, phone: PhoneStub, scopes=None) -> str:
    """Full happy-path pairing; returns pairing_id."""
    ch = agent.challenge().body
    r = phone.redeem(ch["code"], scopes)
    assert r.ok, r.body
    assert agent.decide(ch["pairing_id"], True, scopes).ok
    assert phone.confirm(ch["pairing_id"]).ok
    return ch["pairing_id"]


# ---------------------------------------------------------------- agent-side helpers
def make_pdf(path: str, text: str) -> None:
    """Minimal single-page PDF with a real text layer (no external deps)."""
    stream = f"BT /F1 18 Tf 72 700 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)
    with open(path, "wb") as f:
        f.write(out)


class AgentEnv:
    """An isolated agent runtime (own data dir) with fake launchers/openers recording calls."""

    def __init__(self, clock: Clock | None = None):
        from kali_agent.runtime import open_runtime
        self.tmp = tempfile.mkdtemp(prefix="kali-ag-")
        self.clock = clock or Clock()
        self.launched, self.urls, self.opened, self.uris = [], [], [], []
        self.uri_ok = True
        self.rt = open_runtime(os.path.join(self.tmp, "data"), self.clock, {
            "launcher": self.launched.append, "url_opener": lambda u: self.urls.append(u) or True, "file_opener": self.opened.append,
            "uri_opener": lambda u: (self.uris.append(u), self.uri_ok)[1]})
        self.store, self.indexer, self.ctx = self.rt.store, self.rt.indexer, self.rt.ctx
        self.files = os.path.join(self.tmp, "files")
        os.makedirs(self.files)

    def write(self, rel: str, content=b"x", root: str | None = None, mtime: float | None = None) -> str:
        p = os.path.join(root or self.files, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(content if isinstance(content, bytes) else content.encode())
        if mtime:
            os.utime(p, (mtime, mtime))
        return p

    def cleanup(self):
        self.rt.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


def wait_for(cond, timeout=6.0, step=0.03, what="condition"):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    raise AssertionError(f"timed out waiting for {what}")


class AgentThread:
    """A real agent (store, executor, outbound WebSocket transport) running in a background thread."""

    def __init__(self, server: ServerThread, name="Test PC", approve=True, grant=None, start=True):
        from kali_agent.executor import Executor
        from kali_agent.runtime import enroll
        from kali_agent.transport import AgentTransport
        self.server, self.name = server, name
        self.env = AgentEnv(server.clock)
        rt = self.env.rt
        self.id = enroll(rt, server.base_url, server.enroll_token, name, server.ca_file)
        rt.ca_file = server.ca_file
        rt.agent_id = self.id
        rt.server_url = server.base_url
        rt.executor = Executor(rt.store, rt.ctx, rt.kp, self.id, server.clock)
        self.executor, self.store, self.kp = rt.executor, rt.store, rt.kp
        self.pairing_requests, self.events = [], []

        def handler(info):
            self.pairing_requests.append(info)
            if not approve:
                return False, []
            return True, info["requested_scopes"] if grant is None else grant

        self._handler, self._AgentTransport = handler, AgentTransport
        self.transport = self._new_transport()
        self.loop = None
        self.thread = None
        if start:
            self.start()

    def _new_transport(self):
        return self._AgentTransport(self.store, self.executor, self.kp, self.id, self.server.base_url, self.server.ca_file, self._handler,
                                    lambda k, d: self.events.append((k, d)), self.server.clock)

    def restart(self):
        self.stop()
        self.transport = self._new_transport()
        self.start()

    def start(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.future = asyncio.run_coroutine_threadsafe(self.transport.run_forever(), self.loop)
        wait_for(lambda: self.server.core.is_online(self.id), what=f"{self.name} online")

    def stop(self):
        if self.loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.transport.stop(), self.loop).result(5)
            self.future.result(8)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(5)
            self.loop.close()
            self.loop = None

    def client(self) -> SignedClient:
        return self.env.rt.client()

    def cleanup(self):
        self.stop()
        self.executor.shutdown()
        self.env.cleanup()


def pair_live(server: ServerThread, agent: AgentThread, phone: PhoneStub, scopes=None) -> str:
    ch = agent.client().request("POST", "/api/v1/pairing/challenges", {}).body
    r = phone.redeem(ch["code"], scopes)
    assert r.ok, r.body
    pid = ch["pairing_id"]
    wait_for(lambda: phone.client().request("GET", f"/api/v1/pairing/{pid}").body["state"] in ("approved", "denied"), what="agent decision")
    return pid


def finish_pairing(agent: AgentThread, phone: PhoneStub, pid: str):
    assert phone.confirm(pid).ok
    wait_for(lambda: (agent.store.get_phone(phone.device_id) or {"state": ""})["state"] == "active", what="agent activates phone")
