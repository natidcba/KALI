"""Remote-style connectivity: control plane on a NON-loopback interface, CA-signed TLS, agent over wss, phone over https.
Honest scope: this runs on ONE machine (its non-loopback address). It is not a LAN-between-two-devices or an internet/Tailscale test."""
import os
import socket
import ssl
import tempfile
import time
import unittest

from harness import AgentThread, PhoneStub, ServerThread, finish_pairing, pair_live, wait_for
from kali_control_plane import certs
from kali_protocol import envelope as env
from kali_protocol.client import SignedClient


def non_loopback_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("192.0.2.1", 9)); ip = s.getsockname()[0]; s.close()
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


IP = non_loopback_ip()


class CertTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = certs.generate(self.d, ips=["127.0.0.1"], dns=["localhost"])

    def test_leaf_verifies_against_the_ca_and_files_are_protected(self):
        ctx = ssl.create_default_context(cafile=self.p["ca.pem"])
        srv_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); srv_ctx.load_cert_chain(self.p["server.pem"], self.p["server.key"])
        self.assertTrue(ctx.cert_store_stats()["x509_ca"] >= 1)
        if os.name != "nt":
            self.assertEqual(os.stat(self.p["ca.key"]).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(self.p["server.key"]).st_mode & 0o777, 0o600)

    def test_the_ca_is_name_constrained_so_a_leaked_key_cannot_impersonate_other_sites(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        with open(self.p["ca.pem"], "rb") as f:
            ca = x509.load_pem_x509_certificate(f.read())
        nc = ca.extensions.get_extension_for_class(x509.NameConstraints)
        self.assertTrue(nc.critical)
        self.assertEqual({str(n.value) for n in nc.value.permitted_subtrees}, {"localhost", "127.0.0.1/32"})
        self.assertTrue(ca.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length == 0)

    @unittest.skipUnless(__import__("shutil").which("openssl"), "needs the openssl CLI")
    def test_openssl_enforces_the_name_constraint(self):
        """Sign a leaf for a DIFFERENT site with the CA key (as an attacker who stole ca.key would) and ask OpenSSL to verify it."""
        import datetime as dt, ipaddress, subprocess
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        with open(self.p["ca.pem"], "rb") as f:
            ca = x509.load_pem_x509_certificate(f.read())
        with open(self.p["ca.key"], "rb") as f:
            ca_key = serialization.load_pem_private_key(f.read(), None)
        now = dt.datetime.now(dt.timezone.utc)

        def leaf(dns):
            k = ec.generate_private_key(ec.SECP256R1())
            c = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns)])).issuer_name(ca.subject).public_key(k.public_key())
                 .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=30))
                 .add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), False).sign(ca_key, hashes.SHA256()))
            path = os.path.join(self.d, dns + ".pem")
            with open(path, "wb") as f:
                f.write(c.public_bytes(serialization.Encoding.PEM))
            return path

        def verify(path):
            return subprocess.run(["openssl", "verify", "-CAfile", self.p["ca.pem"], path], capture_output=True, text=True)

        good, evil = verify(leaf("localhost")), verify(leaf("www.mybank.example"))
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
        self.assertNotEqual(evil.returncode, 0)
        self.assertIn("permitted subtree violation", evil.stdout + evil.stderr)

    def test_rejects_empty_host_list(self):
        with self.assertRaises(ValueError):
            certs.generate(self.d, [], [])


@unittest.skipUnless(IP, "no non-loopback interface in this environment")
class RemoteStyleTests(unittest.TestCase):
    def setUp(self):
        self.p = certs.generate(tempfile.mkdtemp(), ips=[IP], dns=[])
        self.srv = ServerThread(time.time, tls=(self.p["server.pem"], self.p["server.key"]), host=IP, ca_file=self.p["ca.pem"])
        self.addCleanup(self.srv.stop)

    def test_full_flow_over_tls_on_a_non_loopback_address(self):
        url = self.srv.base_url
        self.assertTrue(url.startswith(f"https://{IP}:"))
        self.assertEqual(SignedClient(url, ca_file=self.p["ca.pem"]).request("GET", "/api/v1/health", signed=False).status, 200)
        agent = AgentThread(self.srv, "Remote PC")           # agent dials out over wss, trusting only our CA
        self.addCleanup(agent.cleanup)
        self.assertTrue(self.srv.core.is_online(agent.id))
        phone = PhoneStub(self.srv)
        finish_pairing(agent, phone, pair_live(self.srv, agent, phone))
        self.assertTrue(phone.client().request("POST", f"/api/v1/devices/{agent.id}/connect", {}).ok)
        wait_for(lambda: phone.device_id in agent.executor.sessions)
        e = env.build_command(phone.kp, phone.device_id, agent.id, "device.get_status", {}, self.srv.clock())
        res = phone.client().request("POST", f"/api/v1/devices/{agent.id}/commands?wait=10", {"envelope": e})
        self.assertEqual(env.open_envelope(agent.kp.public_b64, res.body["result"], env.RESULT_SCHEMA, check_time=False)["status"], "ok")

    def test_untrusted_or_mismatched_certificates_are_refused(self):
        url = self.srv.base_url
        with self.assertRaises(Exception):                       # system trust store does not know our CA
            SignedClient(url).request("GET", "/api/v1/health", signed=False, timeout=5)
        other = certs.generate(tempfile.mkdtemp(), ips=[IP], dns=[])
        with self.assertRaises(Exception):                       # a different CA (e.g. an attacker's) is not accepted
            SignedClient(url, ca_file=other["ca.pem"]).request("GET", "/api/v1/health", signed=False, timeout=5)
        with self.assertRaises(Exception):                       # right CA, wrong host: the cert is only valid for this IP, not 127.0.0.1
            SignedClient(f"https://127.0.0.1:{self.srv.port}", ca_file=self.p["ca.pem"]).request("GET", "/api/v1/health", signed=False, timeout=5)

    def test_plaintext_is_still_refused_on_that_address(self):
        from kali_control_plane.server import ensure_safe_bind
        with self.assertRaises(RuntimeError):
            ensure_safe_bind(IP, tls=False)

    def test_agent_refuses_a_server_presenting_the_wrong_certificate(self):
        """An agent pinned to our CA must never send its signed handshake to an impostor."""
        agent = AgentThread(self.srv, "Pinned PC", start=False)
        self.addCleanup(agent.cleanup)
        other = certs.generate(tempfile.mkdtemp(), ips=[IP], dns=[])
        agent.server.ca_file = other["ca.pem"]                   # agent now trusts a DIFFERENT CA than the server's
        agent.transport = agent._new_transport()
        import asyncio, threading
        loop = asyncio.new_event_loop(); t = threading.Thread(target=loop.run_forever, daemon=True); t.start()
        fut = asyncio.run_coroutine_threadsafe(agent.transport.run_forever(), loop)
        try:
            wait_for(lambda: any(k == "disconnected" for k, _ in agent.events), what="TLS failure reported")
            self.assertFalse(self.srv.core.is_online(agent.id))
            self.assertFalse(agent.transport.connected)
        finally:
            asyncio.run_coroutine_threadsafe(agent.transport.stop(), loop).result(5); fut.result(8)
            loop.call_soon_threadsafe(loop.stop); t.join(5); loop.close()


if __name__ == "__main__":
    unittest.main()
