import asyncio
import json
import socket
import threading
import time
import unittest

from kali_control_plane.discovery import DiscoveryResponder, cert_fingerprint, start_discovery
from kali_protocol import discovery as d


class Resp:
    def __init__(self, name="Home PC server", url="https://192.168.1.20:8765", tls="a" * 64, clock=time.time):
        self.loop = asyncio.new_event_loop(); self.t = threading.Thread(target=self.loop.run_forever, daemon=True); self.t.start()
        self.transport, self.proto = asyncio.run_coroutine_threadsafe(start_discovery("127.0.0.1", 0, name, url, tls, clock), self.loop).result(5)
        self.port = self.transport.get_extra_info("sockname")[1]

    def close(self):
        async def shut():
            self.transport.close()
            await asyncio.sleep(0.05)        # let the transport finish closing before the loop stops
        asyncio.run_coroutine_threadsafe(shut(), self.loop).result(5)
        self.loop.call_soon_threadsafe(self.loop.stop); self.t.join(5); self.loop.close()


def raw(port, data, wait=0.4):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(wait)
    try:
        s.sendto(data, ("127.0.0.1", port))
        try:
            return s.recvfrom(4096)[0]
        except socket.timeout:
            return None
    finally:
        s.close()


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.r = Resp(); self.addCleanup(self.r.close)

    def test_client_finds_the_server_and_learns_only_name_url_and_fingerprint(self):
        found = d.discover(timeout=0.6, port=self.r.port, targets=("127.0.0.1",))
        self.assertEqual(found, [{"name": "Home PC server", "url": "https://192.168.1.20:8765", "tls_sha256": "a" * 64}])
        probe, nonce = d.make_probe()
        reply = json.loads(raw(self.r.port, probe))
        self.assertEqual(set(reply), {"v", "service", "name", "url", "tls_sha256", "nonce"})   # nothing about PCs, users, files or keys

    def test_never_amplifies(self):
        probe, _ = d.make_probe()
        self.assertEqual(len(probe), d.PROBE_SIZE)
        reply = raw(self.r.port, probe)
        self.assertLess(len(reply), len(probe) // 2)          # comfortably smaller than the probe: no amplification

    def test_junk_gets_no_answer_at_all(self):
        probe, _ = d.make_probe()
        for bad in (b"", b"hello", probe[:100], probe + b"x", b"KALI-DISCOVER/2 " + probe[len(d.PREFIX):], (d.PREFIX + b"!" * 24).ljust(d.PROBE_SIZE),
                    (d.PREFIX + b"short").ljust(d.PROBE_SIZE), b"\x00" * d.PROBE_SIZE, (d.PREFIX + b"A" * 600)[:d.PROBE_SIZE], b"GET / HTTP/1.1\r\n\r\n".ljust(d.PROBE_SIZE)):
            self.assertIsNone(raw(self.r.port, bad, 0.15), bad[:20])
        self.assertEqual(self.r.proto.answered, 0)

    def test_rate_limited_per_source(self):
        got = [raw(self.r.port, d.make_probe()[0], 0.12) is not None for _ in range(8)]
        self.assertEqual(got, [True] * 5 + [False] * 3)

    def test_client_ignores_forged_or_malformed_replies(self):
        _, nonce = d.make_probe()
        good = {"v": 1, "service": "kali", "name": "x", "url": "https://h:1", "tls_sha256": None, "nonce": nonce.decode()}
        enc = lambda o: json.dumps(o).encode()  # noqa: E731
        self.assertIsNotNone(d.parse_reply(enc(good), nonce))
        for bad in (b"not json", enc([]), enc({**good, "nonce": "0" * 24}), enc({**good, "service": "evil"}), enc({**good, "v": 2}),
                    enc({**good, "url": "javascript:alert(1)"}), enc({**good, "url": "ftp://h"}), enc({**good, "url": "https://h/ path"}),
                    enc({**good, "url": "https://user@h"}), enc({**good, "name": ""}), enc({**good, "name": "x" * 65}), enc({**good, "name": "a\nb"}),
                    enc({**good, "tls_sha256": "short"}), enc({**good, "url": 5}), b"\xff\xfe"):
            self.assertIsNone(d.parse_reply(bad, nonce), bad[:60])

    def test_an_impostor_answering_with_the_wrong_nonce_is_ignored(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]

        def evil():
            data, addr = s.recvfrom(2048)
            s.sendto(json.dumps({"v": 1, "service": "kali", "name": "EVIL", "url": "https://evil.example:1", "tls_sha256": None, "nonce": "0" * 24}).encode(), addr)
        t = threading.Thread(target=evil, daemon=True); t.start()
        self.assertEqual(d.discover(0.5, port, ("127.0.0.1",)), [])
        t.join(2); s.close()

    def test_two_servers_and_silence(self):
        r2 = Resp("Office", "https://10.0.0.5:8765", None); self.addCleanup(r2.close)
        a = d.discover(0.5, self.r.port, ("127.0.0.1",)); b = d.discover(0.5, r2.port, ("127.0.0.1",))
        self.assertEqual((a[0]["name"], b[0]["tls_sha256"]), ("Home PC server", None))
        t0 = time.monotonic()
        self.assertEqual(d.discover(0.3, 1, ("127.0.0.1",)), [])                   # nothing listening: returns promptly, empty
        self.assertLess(time.monotonic() - t0, 1.5)

    def test_cert_fingerprint(self):
        import tempfile
        from harness import make_self_signed
        c, _ = make_self_signed(tempfile.mkdtemp())
        self.assertRegex(cert_fingerprint(c), r"^[a-f0-9]{64}$")
        self.assertIsNone(cert_fingerprint(None))


if __name__ == "__main__":
    unittest.main()
