import json
import os
import tempfile
import unittest

from kali_control_plane import openapi
from kali_control_plane.server import build_server
from kali_protocol import crypto, vectors

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ArtifactTests(unittest.TestCase):
    def test_openapi_matches_route_table(self):
        srv = build_server(tempfile.mkdtemp(), db_path=":memory:")
        with open(os.path.join(ROOT, "packages/protocol/openapi.yaml")) as f:
            self.assertEqual(f.read(), openapi.render(srv), "openapi.yaml is stale: run scripts/gen_protocol_artifacts.py")
        doc = json.loads(openapi.render(srv))
        for r in srv.routes:
            self.assertIn(r.method.lower(), doc["paths"][r.pattern])
        self.assertIn("/ws/agent", doc["paths"])

    def test_signing_vector_is_current_and_verifies_independently(self):
        with open(os.path.join(ROOT, "packages/protocol/examples/signing_vector.json")) as f:
            on_disk = f.read()
        self.assertEqual(on_disk, vectors.render(), "signing vector is stale")
        v = json.loads(on_disk)
        h = v["http_request"]
        self.assertTrue(crypto.verify(v["phone_public_key"], h["signing_string"].encode(), h["signature"]))
        self.assertEqual(h["signing_string"].split("\n")[0], "KALI1")
        e = v["command_envelope"]
        self.assertTrue(crypto.verify(v["phone_public_key"], e["signed_message"].encode(), e["envelope"]["sig"]))
        self.assertEqual(e["canonical_payload_json"], json.dumps(e["payload"], sort_keys=True, separators=(",", ":")))
        # determinism: regenerating gives identical signatures (Ed25519), so Dart can compare byte-for-byte
        self.assertEqual(vectors.build()["http_request"]["signature"], h["signature"])


if __name__ == "__main__":
    unittest.main()


def parse_without_floats(text):
    """json.loads that FAILS on any real float literal (string contents like "6.18.44" are fine: they are strings)."""
    def boom(lit):
        raise AssertionError(f"float literal in signed JSON: {lit}")
    return json.loads(text, parse_float=boom)


class ResultSigningTests(unittest.TestCase):
    def test_no_floats_survive_into_signed_results_and_round_trip_stays_valid(self):
        from kali_protocol import envelope as env
        kp = crypto.KeyPair.generate()
        data = {"a": 12.5, "b": 3.0, "c": 1e-7, "d": float("nan"), "e": float("inf"), "f": [0.1 + 0.2, {"g": 2.0 ** 70}], "h": (1.5,), "i": True, "j": None}
        e = env.build_result(kp, "ag_0123456789abcdef", "c" * 32, "ok", data, {"details": 0.25}, now=1)
        wire = json.loads(json.dumps(e))                                   # what the phone receives
        p = env.open_envelope(kp.public_b64, wire, env.RESULT_SCHEMA, check_time=False)
        self.assertEqual(p["data"], {"a": "12.5", "b": 3, "c": "0", "d": None, "e": None, "f": ["0.3", {"g": "1180591620717411303424"}], "h": ["1.5"], "i": True, "j": None})
        self.assertEqual(p["error"], {"details": "0.25"})
        parse_without_floats(json.dumps(wire))                              # not one real float literal anywhere in the signed JSON

    def test_every_real_tool_result_is_float_free(self):
        import tempfile
        from harness import AgentEnv
        from kali_agent.tools import files, system
        from kali_protocol import envelope as env
        e = AgentEnv()
        try:
            rid = e.indexer.add_root(e.files); e.write("a.txt", "x"); e.indexer.scan_root(rid)
            for out in (system.get_status(e.ctx, {}), files.list_roots(e.ctx, {}), files.search(e.ctx, {"query": "a"})):
                parse_without_floats(json.dumps(env.jsonable(out)))
        finally:
            e.cleanup()
