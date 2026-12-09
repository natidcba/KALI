"""Real OS processes: control plane, agent CLI (enroll/run/roots/index/apps), phone simulator CLI. Nothing imported in-process."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = dict(os.environ, PYTHONPATH=os.pathsep.join(os.path.join(ROOT, p) for p in ("packages/protocol", "services/control_plane", "services/windows_agent")), PYTHONUNBUFFERED="1")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class CliE2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kali-e2e-")
        self.procs = []
        self.bufs = {}
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.cp_dir, self.ag_dir, self.ph_dir = (os.path.join(self.tmp, n) for n in ("cp", "agent", "phone"))
        self.docs = os.path.join(self.tmp, "docs"); os.makedirs(self.docs)

    def tearDown(self):
        for p in self.procs:
            p.terminate()
        for p in self.procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill(); p.wait()
            for s in (p.stdin, p.stdout):
                if s:
                    s.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_py(self, *args, input=None, timeout=60):
        return subprocess.run([sys.executable, *args], env=ENV, capture_output=True, text=True, input=input, timeout=timeout)

    def spawn(self, *args):
        p = subprocess.Popen([sys.executable, *args], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.procs.append(p)
        self._pump(p)
        return p

    def _pump(self, p):
        """Reader thread per process (portable: select() does not work on Windows pipes)."""
        import threading
        st = {"buf": "", "pos": 0, "lock": threading.Lock()}
        self.bufs[p] = st

        def run():
            fd = p.stdout.fileno()
            while True:
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    return
                if not data:
                    return
                with st["lock"]:
                    st["buf"] += data.decode("utf-8", "replace")

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return st

    def read_until(self, p, pattern, timeout=15):
        st = self.bufs.get(p) or self._pump(p)
        end = time.time() + timeout
        while True:
            with st["lock"]:
                m = re.search(pattern, st["buf"][st["pos"]:])
                if m:
                    chunk = st["buf"][st["pos"]:st["pos"] + m.end()]
                    st["pos"] += m.end()
                    return chunk
                rest = st["buf"][st["pos"]:]
            if time.time() > end:
                self.fail(f"timeout waiting for {pattern!r}; unread output:\n{rest}")
            time.sleep(0.05)

    def agent(self, *a, **k):
        return self.run_py("-m", "kali_agent", "--data-dir", self.ag_dir, *a, **k)

    def phone(self, *a, **k):
        return self.run_py("-m", "kali_protocol.phone_sim", "--state-dir", self.ph_dir, *a, **k)

    def test_full_flow_with_real_processes(self):
        cp = self.spawn("-m", "kali_control_plane", "--data-dir", self.cp_dir, "--port", str(self.port))
        self.read_until(cp, "listening on")
        tok = self.run_py("-m", "kali_control_plane", "--data-dir", self.cp_dir, "--print-enroll-token").stdout.strip()
        self.assertGreater(len(tok), 20)
        # wrong token must fail; right token (via file) must work
        bad = self.agent("enroll", "--server", self.url, "--token", "nope", "--name", "E2E PC")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("bad_enroll_token", bad.stdout + bad.stderr)
        r = self.agent("enroll", "--server", self.url, "--token-file", os.path.join(self.cp_dir, "enroll_token"), "--name", "E2E PC")
        self.assertEqual(r.returncode, 0, r.stderr)
        agent_id = re.search(r"Enrolled as (ag_\w+)", r.stdout).group(1)
        # owner-side configuration happens locally on the PC
        with open(os.path.join(self.docs, "chemistry notes.txt"), "w") as f:
            f.write("reaction rates and chemistry")
        self.assertEqual(self.agent("roots", "add", self.docs).returncode, 0)
        refused = self.agent("roots", "add", "/etc")
        self.assertNotEqual(refused.returncode, 0); self.assertIn("refused", refused.stderr)
        self.assertIn("added", self.agent("index").stdout.replace("'added'", "added"))
        # run the agent; it will prompt for pairing approval on stdin
        ag = self.spawn("-m", "kali_agent", "--data-dir", self.ag_dir, "run")
        self.read_until(ag, r"\[kali\] connected")
        pair = self.agent("pair")
        code = re.search(r"Pairing code:\s+([A-Z2-9]{4}-[A-Z2-9]{4})", pair.stdout).group(1)
        phone_pair = self.spawn("-m", "kali_protocol.phone_sim", "--state-dir", self.ph_dir, "pair", "--server", self.url, "--code", code, "--name", "Sim Phone", "--yes")
        out = self.read_until(ag, r"Approve this phone\?")
        self.assertIn("Sim Phone", out); self.assertRegex(out, r"Phone fingerprint:\s+([0-9A-F]{4}-){4}[0-9A-F]{4}"); self.assertRegex(out, r"PC fingerprint:\s+([0-9A-F]{4}-){4}[0-9A-F]{4}")
        ag.stdin.write("y\ny\n"); ag.stdin.flush()  # approve + grant everything requested
        self.read_until(phone_pair, r"Paired with E2E PC")
        self.read_until(ag, r"pairing_active")
        # use it
        self.assertIn(agent_id, self.phone("devices").stdout)
        self.assertIn("session_id", self.phone("connect", agent_id).stdout)
        self.read_until(ag, r"session_started")
        st = json.loads(self.phone("send", agent_id, "device.get_status").stdout)
        self.assertEqual(st["status"], "ok")
        res = json.loads(self.phone("send", agent_id, "files.search", '{"query":"chemistry"}').stdout)
        self.assertEqual([x["name"] for x in res["data"]["results"]], ["chemistry notes.txt"])
        rej = json.loads(self.phone("send", agent_id, "device.open_url", '{"url":"file:///etc/passwd"}').stdout)
        self.assertEqual((rej["status"], rej["error"]["code"]), ("rejected", "scheme_not_allowed"))
        bogus = self.phone("send", agent_id, "shell.exec", '{"cmd":"calc"}')
        self.assertNotEqual(bogus.returncode, 0); self.assertIn("unknown_tool", bogus.stderr)
        plan = json.loads(self.phone("plan", agent_id, "find my latest chemistry pdf").stdout)
        self.assertEqual(plan["proposals"][0]["tool"], "files.search")
        # owner-only controls on the PC take effect immediately on the next remote command
        self.assertEqual(self.agent("apps", "discover").returncode, 0)
        self.assertIn("OFF device.get_status", self.agent("tools", "disable", "device.get_status").stdout)
        self.assertEqual(json.loads(self.phone("send", agent_id, "device.get_status").stdout)["error"]["code"], "tool_disabled")
        self.assertIn("ON  device.get_status", self.agent("tools", "enable", "device.get_status").stdout)
        self.assertIn("paused", self.agent("pause").stdout)
        self.assertEqual(json.loads(self.phone("send", agent_id, "device.get_status").stdout)["error"]["code"], "agent_paused")
        self.assertIn("resumed", self.agent("resume").stdout)
        self.assertEqual(json.loads(self.phone("send", agent_id, "device.get_status").stdout)["status"], "ok")
        self.assertIn("disconnected", self.phone("disconnect", agent_id).stdout)
        gone = self.phone("send", agent_id, "device.get_status")
        self.assertNotEqual(gone.returncode, 0); self.assertIn("no_active_session", gone.stderr)
        self.phone("connect", agent_id)
        # owner revokes locally, instantly blocks the phone
        phone_id = re.search(r"(ph_\w+)", self.agent("phones").stdout).group(1)
        self.assertIn("revoked", self.agent("revoke-phone", phone_id).stdout)
        after = self.phone("send", agent_id, "device.get_status")
        self.assertTrue("not_paired" in after.stderr or '"rejected"' in after.stdout, after.stdout + after.stderr)
        audit = self.agent("audit").stdout
        self.assertIn("command.executed", audit); self.assertNotIn("chemistry", audit)  # audit never records arguments

    def test_control_plane_refuses_public_bind_without_tls(self):
        r = self.run_py("-m", "kali_control_plane", "--data-dir", self.cp_dir, "--host", "0.0.0.0", "--port", str(free_port()), timeout=15)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Refusing to bind", r.stderr)


if __name__ == "__main__":
    unittest.main()
