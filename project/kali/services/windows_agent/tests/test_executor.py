import dataclasses
import json
import os
import time
import unittest
from unittest import mock

from harness import AgentEnv, Clock
from kali_agent import tools as agent_tools
from kali_agent.executor import Executor
from kali_protocol import envelope as env
from kali_protocol.crypto import KeyPair
from kali_protocol.tools import REGISTRY

AGENT_ID = "ag_testagent01"
PHONE_ID = "ph_testphone01"


class ExecBase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.e = AgentEnv(self.clock)
        self.agent_kp = KeyPair.generate()
        self.phone_kp = KeyPair.generate()
        self.ex = Executor(self.e.store, self.e.ctx, self.agent_kp, AGENT_ID, self.clock)
        self.e.store.upsert_phone(PHONE_ID, "Test Phone", self.phone_kp.public_b64, ["device.status", "apps.launch", "web.open", "media.open", "files.read", "files.open", "files.organize", "files.transfer"], "active")
        self.ex.sessions.add(PHONE_ID)

    def tearDown(self):
        self.ex.shutdown()
        self.e.cleanup()

    def cmd(self, tool, args=None, kp=None, phone_id=PHONE_ID, agent_id=AGENT_ID, now=None):
        return env.build_command(kp or self.phone_kp, phone_id, agent_id, tool, args or {}, now if now is not None else self.clock())

    def run_cmd(self, *a, **k):
        return self.parse(self.ex.handle(self.cmd(*a, **k)))

    def parse(self, result):
        return env.open_envelope(self.agent_kp.public_b64, result, env.RESULT_SCHEMA, check_time=False)

    def code(self, p):
        return (p["error"] or {}).get("code")


class PolicyTests(ExecBase):
    def test_ok_command_returns_signed_result(self):
        p = self.run_cmd("device.get_status")
        self.assertEqual(p["status"], "ok")
        self.assertTrue(p["data"]["hostname"])
        res = self.ex.handle(self.cmd("device.get_status"))
        res["payload"]["data"]["hostname"] = "evil"  # tampering with a result is detectable by the phone
        with self.assertRaises(Exception):
            self.parse(res)

    def test_unknown_phone_and_revoked_phone(self):
        self.assertEqual(self.code(self.run_cmd("device.get_status", phone_id="ph_stranger01")), "unknown_phone")
        c = self.cmd("device.get_status")  # valid, signed *before* revocation
        self.e.store.revoke_phone(PHONE_ID)
        self.assertEqual(self.code(self.parse(self.ex.handle(c))), "unknown_phone")  # local revocation is immediate

    def test_provisional_phone_cannot_command(self):
        self.e.store.upsert_phone(PHONE_ID, "Test Phone", self.phone_kp.public_b64, ["device.status"], "provisional")
        self.assertEqual(self.code(self.run_cmd("device.get_status")), "pairing_incomplete")

    def test_forged_and_tampered_envelopes_rejected(self):
        self.assertEqual(self.code(self.run_cmd("device.get_status", kp=KeyPair.generate())), "invalid_envelope")  # wrong key
        c = self.cmd("device.open_url", {"url": "https://good.example/"})
        c["payload"]["args"]["url"] = "https://evil.example/"  # a malicious router rewriting arguments
        self.assertEqual(self.code(self.parse(self.ex.handle(c))), "invalid_envelope")
        self.assertEqual(self.e.urls, [])

    def test_garbage_input_never_crashes(self):
        for junk in (None, 5, "x", {}, {"payload": 1, "sig": 2}, {"payload": {"command_id": "abc"}, "sig": "x"}, {"payload": {"command_id": "validid123", "phone_id": PHONE_ID}, "sig": "x"}):
            res = self.ex.handle(junk)
            self.assertTrue(res is None or self.parse(res)["status"] == "rejected")

    def test_replay_rejected(self):
        c = self.cmd("device.get_status")
        self.assertEqual(self.parse(self.ex.handle(c))["status"], "ok")
        self.assertEqual(self.code(self.parse(self.ex.handle(c))), "replayed_command")

    def test_stale_and_future_timestamps_rejected(self):
        self.assertEqual(self.code(self.run_cmd("device.get_status", now=self.clock() - 120)), "invalid_envelope")
        self.assertEqual(self.code(self.run_cmd("device.get_status", now=self.clock() + 120)), "invalid_envelope")

    def test_addressed_to_other_agent_rejected(self):
        self.assertEqual(self.code(self.run_cmd("device.get_status", agent_id="ag_someoneelse1")), "wrong_agent")

    def test_requires_active_session(self):
        self.ex.sessions.clear()
        self.assertEqual(self.code(self.run_cmd("device.get_status")), "no_active_session")

    def test_scope_toggle_and_pause(self):
        self.e.store.upsert_phone(PHONE_ID, "Test Phone", self.phone_kp.public_b64, ["device.status"], "active")
        self.assertEqual(self.code(self.run_cmd("files.list_roots")), "permission_denied")
        self.assertEqual(self.run_cmd("device.get_status")["status"], "ok")
        self.e.store.set_tool_enabled("device.get_status", False)
        self.assertEqual(self.code(self.run_cmd("device.get_status")), "tool_disabled")
        self.e.store.set_tool_enabled("device.get_status", True)
        self.e.store.set_setting("paused", True)
        self.assertEqual(self.code(self.run_cmd("device.get_status")), "agent_paused")
        self.e.store.set_setting("paused", False)
        self.assertEqual(self.run_cmd("device.get_status")["status"], "ok")

    def test_arguments_are_strictly_validated(self):
        for tool, args in [("device.get_status", {"extra": 1}), ("device.open_application", {"app_id": "../../windows/system32/cmd.exe"}),
                           ("device.open_application", {"app_id": "a b"}), ("device.open_application", {}), ("device.open_url", {"url": 5}),
                           ("files.search", {"limit": 5000}), ("files.search", {"query": "x" * 500}), ("files.search", {"modified_after": "yesterday"}),
                           ("files.open", {"file_id": "1; rm -rf"}), ("files.open", {"file_id": True}), ("files.plan_organization", {"root_id": 1, "scheme": "delete_all"}),
                           ("files.apply_organization", {"plan_id": "../../etc/passwd"})]:
            p = self.run_cmd(tool, args)
            self.assertEqual((p["status"], self.code(p)), ("rejected", "invalid_arguments"), (tool, args))

    def test_unregistered_tools_rejected_and_no_shell_tool_exists(self):
        for t in ("shell.exec", "system.run", "powershell", "device.run_command", "files.delete", "files.overwrite", ""):
            self.assertEqual(self.code(self.run_cmd(t)), "unknown_tool", t)
        for name, spec in REGISTRY.items():
            self.assertFalse(any(w in name for w in ("shell", "exec", "run_command", "delete", "overwrite", "powershell")), name)
            props = spec.input_schema.get("properties", {})
            self.assertFalse(set(props) & {"command", "cmd", "script", "args", "argv", "shell"}, name)
            self.assertIs(spec.input_schema.get("additionalProperties"), False, name)
        self.assertEqual(set(REGISTRY), set(agent_tools.HANDLERS))

    def test_tool_crash_does_not_leak_details(self):
        with mock.patch.dict(agent_tools.HANDLERS, {"device.get_status": mock.Mock(side_effect=RuntimeError("secret-path C:\\Users\\me\\token"))}):
            p = self.run_cmd("device.get_status")
        self.assertEqual((p["status"], self.code(p)), ("error", "internal_error"))
        self.assertNotIn("secret", json.dumps(p))

    def test_tool_timeout(self):
        slow = lambda ctx, args: time.sleep(2.5)  # noqa: E731
        spec = dataclasses.replace(REGISTRY["device.get_status"], timeout_s=1)
        with mock.patch.dict(agent_tools.HANDLERS, {"device.get_status": slow}), mock.patch.dict(REGISTRY, {"device.get_status": spec}):
            t0 = time.time()
            p = self.run_cmd("device.get_status")
        self.assertEqual(self.code(p), "timeout")
        self.assertLess(time.time() - t0, 2.2)

    def test_oversized_result_rejected(self):
        with mock.patch.dict(agent_tools.HANDLERS, {"device.get_status": lambda c, a: {"x": "y" * 300_000}}):
            self.assertEqual(self.code(self.run_cmd("device.get_status")), "result_too_large")

    def test_audit_records_tools_not_arguments_and_redacts(self):
        root = self.e.indexer.add_root(self.e.files); self.e.write("a.txt", "x"); self.e.indexer.scan_root(root)
        self.run_cmd("files.search", {"query": "PRIVATEQUERYWORD"})
        self.run_cmd("device.open_url", {"url": "https://example.com/?token=SUPERSECRETTOKENVALUE"})
        dump = json.dumps([dict(r) for r in self.e.store.all("SELECT * FROM audit")])
        self.assertIn("command.executed", dump)
        self.assertNotIn("PRIVATEQUERYWORD", dump)
        self.assertNotIn("SUPERSECRETTOKENVALUE", dump)

    def test_remote_cannot_modify_allowlist_roots_or_toggles(self):
        # there is simply no tool for it: the owner-only surfaces are the local CLI/UI
        self.assertFalse([n for n in REGISTRY if any(w in n for w in ("add_app", "add_root", "allowlist", "enable", "disable", "permission", "pause"))])


class ConfirmationTests(ExecBase):
    def setUp(self):
        super().setUp()
        self.rid = self.e.indexer.add_root(self.e.files)
        self.e.write("report.pdf", "PDF"); self.e.write("notes.txt", "TXT")
        plan = self.run_cmd("files.plan_organization", {"root_id": self.rid, "scheme": "by_type"})
        self.assertEqual(plan["status"], "ok")
        self.plan_id = plan["data"]["plan_id"]

    def files(self):
        return sorted(os.listdir(self.e.files))

    def request_apply(self):
        c = self.cmd("files.apply_organization", {"plan_id": self.plan_id})
        return c["payload"]["command_id"], self.parse(self.ex.handle(c))

    def confirm(self, cid, conf_id, kp=None, phone_id=PHONE_ID, now=None):
        return self.parse(self.ex.handle_confirm(env.build_confirm(kp or self.phone_kp, phone_id, AGENT_ID, cid, conf_id, now if now is not None else self.clock())))

    def test_medium_risk_tool_never_runs_without_confirmation(self):
        cid, p = self.request_apply()
        self.assertEqual(p["status"], "confirmation_required")
        self.assertEqual(p["data"]["summary"]["count"], 2)
        self.assertTrue(p["data"]["summary"]["never_deletes_or_overwrites"])
        self.assertEqual(self.files(), ["notes.txt", "report.pdf"])  # nothing happened yet

    def test_confirm_executes_exactly_once(self):
        cid, p = self.request_apply()
        r = self.confirm(cid, p["data"]["confirmation_id"])
        self.assertEqual((r["status"], r["data"]["moved"]), ("ok", 2))
        self.assertEqual(self.files(), ["PDFs", "Text"])
        again = self.confirm(cid, p["data"]["confirmation_id"])
        self.assertEqual(again["status"], "rejected")

    def test_confirmation_is_bound_to_command_and_phone(self):
        cid, p = self.request_apply()
        conf = p["data"]["confirmation_id"]
        self.assertEqual(self.code(self.confirm("0" * 16 + "deadbeef", conf)), "confirmation_invalid")
        other_kp = KeyPair.generate()
        self.e.store.upsert_phone("ph_otherphone1", "Other", other_kp.public_b64, ["files.organize"], "active"); self.ex.sessions.add("ph_otherphone1")
        self.assertEqual(self.code(self.confirm(cid, conf, kp=other_kp, phone_id="ph_otherphone1")), "confirmation_invalid")
        self.assertEqual(self.files(), ["notes.txt", "report.pdf"])
        self.assertEqual(self.confirm(cid, conf)["status"], "ok")  # the right phone can still confirm

    def test_confirmation_expires(self):
        cid, p = self.request_apply()
        self.clock.advance(125)  # past CONFIRM_TTL_S (and nonce/skew rules apply with the new clock)
        r = self.confirm(cid, p["data"]["confirmation_id"])
        self.assertEqual(self.code(r), "confirmation_expired")
        self.assertEqual(self.files(), ["notes.txt", "report.pdf"])

    def test_confirmation_cannot_outlive_revocation_or_session(self):
        cid, p = self.request_apply()
        self.ex.sessions.clear()
        self.assertEqual(self.code(self.confirm(cid, p["data"]["confirmation_id"])), "no_active_session")
        self.ex.sessions.add(PHONE_ID); self.e.store.revoke_phone(PHONE_ID)
        self.assertEqual(self.code(self.confirm(cid, p["data"]["confirmation_id"])), "unknown_phone")
        self.assertEqual(self.files(), ["notes.txt", "report.pdf"])

    def test_args_are_frozen_at_request_time(self):
        cid, p = self.request_apply()
        row = self.e.store.one("SELECT args FROM confirmations")
        self.assertEqual(json.loads(row["args"]), {"plan_id": self.plan_id})  # confirm carries no arguments, so none can be swapped

    def test_undo_also_requires_confirmation(self):
        cid, p = self.request_apply()
        op = self.confirm(cid, p["data"]["confirmation_id"])["data"]["operation_id"]
        c = self.cmd("files.undo_organization", {"operation_id": op})
        q = self.parse(self.ex.handle(c))
        self.assertEqual(q["status"], "confirmation_required")
        self.assertEqual(self.files(), ["PDFs", "Text"])
        r = self.confirm(c["payload"]["command_id"], q["data"]["confirmation_id"])
        self.assertEqual((r["status"], r["data"]["status"]), ("ok", "undone"))
        self.assertEqual(self.files(), ["notes.txt", "report.pdf"])

    def test_confirmation_for_missing_plan_is_refused_up_front(self):
        c = self.cmd("files.apply_organization", {"plan_id": "a" * 32})
        p = self.parse(self.ex.handle(c))
        self.assertEqual((p["status"], self.code(p)), ("rejected", "plan_not_found"))


if __name__ == "__main__":
    unittest.main()
