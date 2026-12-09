"""Real Chromium (mobile viewport) drives the real phone web app against a real control plane and two real agents."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from harness import AgentThread, ServerThread, wait_for
from kali_protocol.crypto import fingerprint

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E2E = os.path.join(ROOT, "apps", "web", "test", "e2e.mjs")
HAVE = bool(shutil.which("node")) and any(os.path.isdir(os.path.join(p, "playwright")) for p in ("/home/claude/.npm-global/lib/node_modules", "/opt/npm-tools/node_modules")) \
    and os.path.isdir(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers"))


@unittest.skipUnless(HAVE, "needs node + playwright + a Chromium build (skipped, not passed)")
class PhoneAppInRealBrowser(unittest.TestCase):
    def test_whole_app(self):
        srv = ServerThread(time.time)  # real clock: the browser signs with real time
        self.addCleanup(srv.stop)
        a1, a2 = AgentThread(srv, "Living Room PC"), AgentThread(srv, "Office PC")
        self.addCleanup(a1.cleanup); self.addCleanup(a2.cleanup)
        a1.env.write("chemistry notes.pdf", b"%PDF-1.4 chemistry")
        big = bytes((i * 7 + 3) % 256 for i in range(250_000))
        a1.env.write("quarterly dataset.bin", big)
        a1.env.indexer.scan_root(a1.env.indexer.add_root(a1.env.files))
        codes = [a.client().request("POST", "/api/v1/pairing/challenges", {}).body["code"] for a in (a1, a2)]
        shots = os.environ.get("KALI_SHOTS") or tempfile.mkdtemp(prefix="kali-shots-")
        os.makedirs(shots, exist_ok=True)
        env = dict(os.environ, KALI_URL=srv.base_url, CODE1=codes[0], CODE2=codes[1], FP1=fingerprint(a1.kp.public_b64), OUT=shots, BIG_SHA=hashlib.sha256(big).hexdigest())
        proc = subprocess.Popen(["node", E2E], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        killer = threading.Timer(240, proc.kill); killer.start()
        log = []
        try:
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line.startswith("RPC "):
                    cmd = line[4:]
                    if cmd == "uris":
                        out = json.dumps({"a1": a1.env.uris, "a2": a2.env.uris})
                    elif cmd == "urls":
                        out = json.dumps({"a1": a1.env.urls, "a2": a2.env.urls})
                    elif cmd == "opened":
                        out = json.dumps({"a1": a1.env.opened, "a2": a2.env.opened})
                    elif cmd == "inbox":
                        inbox = os.path.join(a1.env.files, "KALI Inbox")
                        out = json.dumps({n: hashlib.sha256(open(os.path.join(inbox, n), "rb").read()).hexdigest() for n in sorted(os.listdir(inbox))} if os.path.isdir(inbox) else {})
                    elif cmd == "stop_agent2":
                        a2.stop()
                        wait_for(lambda: not srv.core.is_online(a2.id), what="agent 2 offline")
                        out = "OK"
                    else:
                        out = "ERR unknown rpc"
                    proc.stdin.write(out + "\n"); proc.stdin.flush()
                else:
                    log.append(line)
            rc = proc.wait(30)
        finally:
            killer.cancel()
            proc.kill()
            for s in (proc.stdin, proc.stdout):
                s.close()
        text = "\n".join(log)
        self.assertEqual(rc, 0, f"browser test failed (screenshots: {shots}):\n{text[-3000:]}")
        self.assertIn("E2E-OK", text)
        # server-side facts the browser can't see
        phone = srv.core.db.one("SELECT * FROM devices WHERE role='phone'")
        self.assertIsNotNone(phone)
        s = json.loads(srv.core.db.one("SELECT data FROM phone_settings WHERE phone_id=?", (phone["id"],))["data"])
        self.assertEqual((s["assistant_name"], s["accent_color"], s["wake_enabled"], s["voice"]["profile"]), ("Aria", "#2ECC8F", True, "feminine_warm"))
        self.assertEqual([m["text"] for m in srv.core.db.all("SELECT text FROM memory_items")], ["my cat is called Luna"])
        self.assertGreaterEqual(srv.core.db.one("SELECT COUNT(*) c FROM messages")["c"], 10)
        self.assertEqual(sum(1 for _ in srv.core.db.all("SELECT 1 FROM pairings WHERE state='active'")), 2)
        print("\nscreenshots:", shots)


if __name__ == "__main__":
    unittest.main()
