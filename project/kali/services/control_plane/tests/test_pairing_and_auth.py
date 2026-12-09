import json
import os
import tempfile
import unittest

from harness import ALL_SCOPES, Clock, HttpAgentStub, PhoneStub, ServerThread, make_self_signed, pair
from kali_control_plane.security import SlidingWindowLimiter, redact
from kali_control_plane.server import ensure_safe_bind
from kali_protocol.client import SignedClient
from kali_protocol.crypto import KeyPair


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.srv = ServerThread(self.clock)
        self.agent = HttpAgentStub(self.srv)
        self.assertTrue(self.agent.enroll().ok)
        self.phone = PhoneStub(self.srv)

    def tearDown(self):
        self.srv.stop()


class PairingTests(Base):
    def test_health_is_unauthenticated_and_minimal(self):
        r = SignedClient(self.srv.base_url).request("GET", "/api/v1/health", signed=False)
        self.assertEqual((r.status, r.body["status"]), (200, "ok"))
        self.assertEqual(set(r.body), {"status", "version", "protocol", "server_time"})  # still minimal: no host/OS/user details

    def test_happy_path_and_device_listing(self):
        pid = pair(self.srv, self.agent, self.phone, ["device.status", "files.read"])
        devs = self.phone.client().request("GET", "/api/v1/devices").body["devices"]
        self.assertEqual(len(devs), 1)
        self.assertEqual(devs[0]["id"], self.agent.device_id)
        self.assertFalse(devs[0]["online"])  # no websocket yet
        self.assertEqual(sorted(devs[0]["scopes"]), ["device.status", "files.read"])
        st = self.agent.client().request("GET", f"/api/v1/pairing/{pid}").body
        self.assertEqual(st["state"], "active")
        self.assertEqual(st["phone"]["id"], self.phone.device_id)

    def test_fingerprints_match_on_both_sides(self):
        ch = self.agent.challenge().body
        r = self.phone.redeem(ch["code"]).body
        pending = self.agent.client().request("GET", f"/api/v1/pairing/{ch['pairing_id']}").body
        self.assertEqual(r["phone_fingerprint"], pending["phone"]["fingerprint"])
        self.assertEqual(r["agent"]["fingerprint"], pending["agent"]["fingerprint"])

    def test_expired_code_rejected(self):
        ch = self.agent.challenge().body
        self.clock.advance(121)
        r = self.phone.redeem(ch["code"])
        self.assertEqual((r.status, r.error_code), (400, "invalid_pairing_code"))

    def test_code_is_single_use(self):
        ch = self.agent.challenge().body
        self.assertTrue(self.phone.redeem(ch["code"]).ok)
        r = PhoneStub(self.srv, "Other").redeem(ch["code"])
        self.assertEqual((r.status, r.error_code), (400, "invalid_pairing_code"))

    def test_new_challenge_cancels_old(self):
        old = self.agent.challenge().body
        self.agent.challenge()
        self.assertEqual(self.phone.redeem(old["code"]).error_code, "invalid_pairing_code")

    def test_wrong_attempts_lock_the_challenge(self):
        ch = self.agent.challenge().body
        loc = ch["code"][:4]
        for i in range(5):
            wrong = loc + "-" + ("AAAA" if i % 2 else "BBBB")
            self.assertEqual(self.phone.redeem(wrong).error_code, "invalid_pairing_code")
            self.clock.advance(7)  # stay under the per-IP rate limit
        r = self.phone.redeem(ch["code"])  # even the correct code is now refused
        self.assertEqual(r.error_code, "invalid_pairing_code")

    def test_failed_attempts_are_rate_limited(self):
        codes = []
        for _ in range(10):
            codes.append(self.phone.redeem("AAAA-BBBB").status)
        self.assertTrue(all(c == 400 for c in codes))
        self.assertEqual(self.phone.redeem("AAAA-BBBB").status, 429)
        ch = self.agent.challenge().body  # even a correct code is refused while limited
        self.assertEqual(self.phone.redeem(ch["code"]).status, 429)
        self.clock.advance(61)
        self.assertTrue(self.phone.redeem(ch["code"]).ok)

    def test_bad_proof_of_possession(self):
        ch = self.agent.challenge().body
        r = self.phone.redeem(ch["code"], tamper_pop=True)
        self.assertEqual(r.error_code, "bad_proof_of_possession")
        self.assertTrue(self.phone.redeem(ch["code"]).ok)  # code was not consumed by the bad attempt

    def test_approval_window_expires(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"])
        self.clock.advance(301)
        self.assertEqual(self.agent.decide(ch["pairing_id"]).error_code, "bad_state")
        self.assertEqual(self.agent.client().request("GET", f"/api/v1/pairing/{ch['pairing_id']}").body["state"], "expired")

    def test_cannot_confirm_before_pc_approval(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"])
        self.assertEqual(self.phone.confirm(ch["pairing_id"]).error_code, "bad_state")

    def test_denied_pairing_never_activates(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"])
        self.assertTrue(self.agent.decide(ch["pairing_id"], approve=False).ok)
        self.assertEqual(self.phone.confirm(ch["pairing_id"]).error_code, "bad_state")
        self.assertEqual(self.phone.client().request("GET", "/api/v1/devices").error_code, "device_pending")

    def test_cannot_grant_unrequested_scopes(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"], ["device.status"])
        r = self.agent.decide(ch["pairing_id"], True, ["device.status", "files.organize"])
        self.assertEqual(r.error_code, "scope_not_requested")

    def test_other_agent_cannot_decide(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"])
        other = HttpAgentStub(self.srv, "PC2")
        other.enroll()
        self.assertEqual(other.decide(ch["pairing_id"]).status, 404)

    def test_other_phone_cannot_confirm(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"])
        self.agent.decide(ch["pairing_id"])
        intruder = PhoneStub(self.srv, "Intruder")
        pair(self.srv, self._second_agent(), intruder)  # intruder is legitimately paired elsewhere
        self.assertEqual(intruder.confirm(ch["pairing_id"]).status, 404)

    def _second_agent(self):
        a = HttpAgentStub(self.srv, "PC2")
        a.enroll()
        return a

    def test_phone_cannot_create_challenge_or_decide(self):
        pair(self.srv, self.agent, self.phone)
        r = self.phone.client().request("POST", "/api/v1/pairing/challenges", {})
        self.assertEqual(r.error_code, "agents_only")

    def test_enrollment_requires_owner_token(self):
        a = HttpAgentStub(self.srv, "Rogue")
        self.assertEqual(a.enroll("wrong-token").error_code, "bad_enroll_token")
        self.assertIsNone(a.device_id)

    def test_pairing_codes_are_never_stored_or_logged(self):
        ch = self.agent.challenge().body
        self.phone.redeem(ch["code"])
        norm = ch["code"].replace("-", "")
        dump = json.dumps([dict(r) for r in self.srv.core.db.all("SELECT * FROM audit_events")]) + json.dumps(
            [dict(r) for r in self.srv.core.db.all("SELECT * FROM pairing_challenges")])
        self.assertNotIn(norm, dump)
        self.assertNotIn(ch["code"], dump)


class AuthTests(Base):
    def setUp(self):
        super().setUp()
        pair(self.srv, self.agent, self.phone)

    def test_unsigned_request_rejected(self):
        r = SignedClient(self.srv.base_url).request("GET", "/api/v1/devices", signed=False)
        self.assertEqual((r.status, r.error_code), (401, "missing_auth"))

    def test_replayed_request_rejected(self):
        c = self.phone.client()
        self.assertTrue(c.request("GET", "/api/v1/devices", nonce="N" * 22).ok)
        r = c.request("GET", "/api/v1/devices", nonce="N" * 22)
        self.assertEqual((r.status, r.error_code), (401, "replayed_request"))

    def test_stale_timestamp_rejected(self):
        c = self.phone.client()
        r = c.request("GET", "/api/v1/devices", ts=int(self.clock()) - 120)
        self.assertEqual(r.error_code, "stale_timestamp")

    def test_signature_by_wrong_key_rejected(self):
        c = SignedClient(self.srv.base_url, self.phone.device_id, KeyPair.generate(), clock=self.clock)
        self.assertEqual(c.request("GET", "/api/v1/devices").error_code, "bad_signature")

    def test_signature_binds_path(self):
        # a valid signature for one path must not authorise another path
        import urllib.request
        from kali_protocol.crypto import new_nonce, request_signing_string
        ts, nonce = int(self.clock()), new_nonce()
        sig = self.phone.kp.sign(request_signing_string("GET", "/api/v1/devices", self.phone.device_id, ts, nonce, b""))
        req = urllib.request.Request(self.srv.base_url + "/api/v1/activity", headers={
            "X-Kali-Device": self.phone.device_id, "X-Kali-Timestamp": str(ts), "X-Kali-Nonce": nonce, "X-Kali-Signature": sig})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 401)

    def test_signature_binds_body(self):
        c = self.phone.client()
        import urllib.request
        from kali_protocol.crypto import new_nonce, request_signing_string
        ts, nonce = int(self.clock()), new_nonce()
        sig = self.phone.kp.sign(request_signing_string("POST", f"/api/v1/devices/{self.agent.device_id}/disconnect", self.phone.device_id, ts, nonce, b"{}"))
        req = urllib.request.Request(self.srv.base_url + f"/api/v1/devices/{self.agent.device_id}/disconnect", data=b'{"x":1}', method="POST",
                                     headers={"X-Kali-Device": self.phone.device_id, "X-Kali-Timestamp": str(ts), "X-Kali-Nonce": nonce, "X-Kali-Signature": sig})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 401)

    def test_auth_failures_are_rate_limited(self):
        bad = SignedClient(self.srv.base_url, self.phone.device_id, KeyPair.generate(), clock=self.clock)
        codes = [bad.request("GET", "/api/v1/devices").status for _ in range(31)]
        self.assertEqual(codes[:30], [401] * 30)
        self.assertEqual(codes[30], 429)

    def test_revoked_phone_is_locked_out_and_cannot_repair_with_same_key(self):
        r = self.phone.client().request("DELETE", f"/api/v1/devices/{self.phone.device_id}")
        self.assertEqual(r.body["revoked"], "device")
        self.assertEqual(self.phone.client().request("GET", "/api/v1/devices").error_code, "device_revoked")
        ch = self.agent.challenge().body
        self.assertEqual(self.phone.redeem(ch["code"]).error_code, "device_revoked")
        fresh = PhoneStub(self.srv, "New key")  # re-pairing requires a brand new key
        self.assertTrue(fresh.redeem(ch["code"]).ok)

    def test_forget_device_revokes_pairing_only(self):
        r = self.phone.client().request("DELETE", f"/api/v1/devices/{self.agent.device_id}")
        self.assertEqual(r.body["revoked"], "pairing")
        self.assertEqual(self.phone.client().request("GET", "/api/v1/devices").body["devices"], [])
        self.assertEqual(self.phone.client().request("POST", f"/api/v1/devices/{self.agent.device_id}/connect", {}).error_code, "not_paired")
        self.assertTrue(self.agent.client().request("GET", "/api/v1/devices").ok)  # agent itself is unaffected

    def test_agent_can_remove_a_phone(self):
        r = self.agent.client().request("DELETE", f"/api/v1/devices/{self.phone.device_id}")
        self.assertEqual(r.body["revoked"], "pairing")
        self.assertEqual(self.phone.client().request("GET", "/api/v1/devices").body["devices"], [])

    def test_activity_is_scoped_and_redacted(self):
        ev = self.phone.client().request("GET", "/api/v1/activity").body["events"]
        self.assertTrue(any(e["event"] == "pairing.completed" for e in ev))
        stranger = PhoneStub(self.srv, "Stranger")
        a2 = HttpAgentStub(self.srv, "PC2"); a2.enroll(); pair(self.srv, a2, stranger)
        ev2 = stranger.client().request("GET", "/api/v1/activity").body["events"]
        self.assertFalse(any(e.get("peer_id") == self.agent.device_id or e["device_id"] == self.phone.device_id for e in ev2))


class HttpHardeningTests(Base):
    def _raw(self, data: bytes) -> bytes:
        import socket
        s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=5)
        s.sendall(data)
        out = b""
        try:
            while chunk := s.recv(4096):
                out += chunk
        except socket.timeout:
            pass
        s.close()
        return out

    def test_oversized_body_rejected(self):
        out = self._raw(b"POST /api/v1/pairing/complete HTTP/1.1\r\nHost: x\r\nContent-Length: 999999\r\n\r\n")
        self.assertIn(b" 413 ", out.split(b"\r\n")[0] + b" ")

    def test_chunked_rejected(self):
        out = self._raw(b"POST /api/v1/pairing/complete HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n")
        self.assertIn(b"501", out.split(b"\r\n")[0])

    def test_malformed_json_and_unknown_fields(self):
        c = SignedClient(self.srv.base_url)
        r = c.request("POST", "/api/v1/pairing/complete", {"code": "x", "evil": 1}, signed=False)
        self.assertEqual((r.status, r.error_code), (400, "invalid_request"))
        out = self._raw(b"POST /api/v1/pairing/complete HTTP/1.1\r\nHost: x\r\nContent-Length: 3\r\n\r\n{{{")
        self.assertIn(b"400", out.split(b"\r\n")[0])

    def test_unknown_route_and_method(self):
        c = SignedClient(self.srv.base_url)
        self.assertEqual(c.request("GET", "/nope", signed=False).status, 404)
        self.assertEqual(c.request("POST", "/api/v1/health", {}, signed=False).status, 405)

    def test_no_plaintext_off_loopback(self):
        with self.assertRaises(RuntimeError):
            ensure_safe_bind("0.0.0.0", tls=False)
        with self.assertRaises(RuntimeError):
            ensure_safe_bind("192.168.1.20", tls=False)
        ensure_safe_bind("127.0.0.1", tls=False)
        ensure_safe_bind("::1", tls=False)
        ensure_safe_bind("0.0.0.0", tls=True)


class TlsTests(unittest.TestCase):
    def test_tls_transport_and_certificate_validation(self):
        d = tempfile.mkdtemp()
        cert, key = make_self_signed(d)
        srv = ServerThread(tls=(cert, key))
        try:
            ok = SignedClient(srv.base_url, ca_file=cert).request("GET", "/api/v1/health", signed=False)
            self.assertEqual(ok.status, 200)
            with self.assertRaises(Exception):  # untrusted certificate must fail verification
                SignedClient(srv.base_url).request("GET", "/api/v1/health", signed=False)
            with self.assertRaises(Exception):  # plaintext to a TLS port must not work
                SignedClient(f"http://127.0.0.1:{srv.port}").request("GET", "/api/v1/health", signed=False, timeout=3)
        finally:
            srv.stop()


class RedactionTests(unittest.TestCase):
    def test_redacts_secrets_by_key_and_pattern(self):
        out = redact({"token": "abc", "nested": {"private_key": "x", "ok": "fine"}, "uri": "kali://pair?v=1&code=ABCD-EFGH",
                      "blob": "A" * 50, "pem": "-----BEGIN PRIVATE KEY-----\nMII\n-----END PRIVATE KEY-----", "sig": "s", "list": [{"password": "p"}]})
        s = json.dumps(out)
        for leaked in ("abc", "ABCD-EFGH", "A" * 50, "MII", '"p"'):
            self.assertNotIn(leaked, s)
        self.assertEqual(out["nested"]["ok"], "fine")

    def test_limiter_window(self):
        t = [0.0]
        lim = SlidingWindowLimiter(2, 10, lambda: t[0])
        lim.record("k"); lim.record("k")
        self.assertFalse(lim.allowed("k"))
        t[0] = 11
        self.assertTrue(lim.allowed("k"))


if __name__ == "__main__":
    unittest.main()


class StaticHostingTests(unittest.TestCase):
    def setUp(self):
        import shutil
        self.web = tempfile.mkdtemp()
        for name, text in (("index.html", "<h1>hi</h1>"), ("app.js", "1"), ("secret.txt", "nope"), (".hidden.js", "x")):
            with open(os.path.join(self.web, name), "w") as f:
                f.write(text)
        os.makedirs(os.path.join(self.web, "js")); open(os.path.join(self.web, "js", "m.js"), "w").close()
        self.outside = tempfile.mkdtemp()
        with open(os.path.join(self.outside, "leak.js"), "w") as f:
            f.write("LEAK")
        try:
            os.symlink(self.outside, os.path.join(self.web, "link"))
        except (OSError, NotImplementedError):
            pass
        import harness
        self.srv = harness.ServerThread()
        self.srv.srv.web_root = os.path.realpath(self.web)
        self._shutil = shutil

    def tearDown(self):
        self.srv.stop()

    def get(self, path):
        import urllib.error, urllib.request
        try:
            with urllib.request.urlopen(self.srv.base_url + path, timeout=5) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_serves_files_with_strict_security_headers(self):
        st, h, body = self.get("/app/")
        self.assertEqual((st, body), (200, b"<h1>hi</h1>"))
        self.assertIn("script-src 'self'", h["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", h["Content-Security-Policy"])
        self.assertNotIn("unsafe-eval", h["Content-Security-Policy"])
        self.assertEqual((h["X-Content-Type-Options"], h["X-Frame-Options"]), ("nosniff", "DENY"))
        self.assertTrue(h["Content-Type"].startswith("text/html"))
        self.assertTrue(self.get("/app/js/m.js")[1]["Content-Type"].startswith("text/javascript"))

    def test_root_redirects_to_app(self):
        import urllib.request
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        with self.assertRaises(Exception) as cm:
            opener.open(self.srv.base_url + "/")
        self.assertEqual(getattr(cm.exception, "code", None), 302)

    def test_no_traversal_hidden_symlink_or_disallowed_types(self):
        for p in ["/app/../secret.txt", "/app/%2e%2e/secret.txt", "/app/..%2fsecret.txt", "/app/secret.txt", "/app/.hidden.js", "/app/js/../../x",
                  "/app/%00.js", "/app/..\\secret.txt", "/app/link/leak.js", "/app/nope.js", "/app/js"]:
            st, _, body = self.get(p)
            self.assertEqual(st, 404, p)
            self.assertNotIn(b"LEAK", body); self.assertNotIn(b"nope", body)

    def test_post_to_static_is_refused_and_unconfigured_server_404s(self):
        c = SignedClient(self.srv.base_url)
        self.assertEqual(c.request("POST", "/app/", {}, signed=False).status, 405)
        self.srv.srv.web_root = None
        self.assertEqual(self.get("/app/")[0], 404)
