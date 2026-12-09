"""End-to-end: real control plane + real agent(s) over real sockets + phone client. Nothing mocked except OS launchers."""
import os
import unittest

import kali_control_plane.core as cpcore
from harness import AgentThread, Clock, PhoneStub, ServerThread, finish_pairing, pair_live, wait_for
from kali_protocol import envelope as env


class Live(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.srv = ServerThread(self.clock)
        self.cleanups = []

    def tearDown(self):
        for c in reversed(self.cleanups):
            c()
        self.srv.stop()

    def agent(self, *a, **k) -> AgentThread:
        ag = AgentThread(self.srv, *a, **k)
        self.cleanups.append(ag.cleanup)
        return ag

    def paired(self, agent=None, scopes=None, phone=None):
        agent = agent or self.agent()
        phone = phone or PhoneStub(self.srv)
        pid = pair_live(self.srv, agent, phone, scopes)
        finish_pairing(agent, phone, pid)
        return agent, phone

    def connect(self, phone, agent):
        r = phone.client().request("POST", f"/api/v1/devices/{agent.id}/connect", {})
        self.assertTrue(r.ok, r.body)
        wait_for(lambda: phone_id_in(agent, phone), what="agent sees session")
        return r

    def send(self, phone, agent, tool, args=None, wait=10):
        e = env.build_command(phone.kp, phone.device_id, agent.id, tool, args or {}, self.clock())
        r = phone.client().request("POST", f"/api/v1/devices/{agent.id}/commands?wait={wait}", {"envelope": e})
        return r, e

    def verified(self, agent, r):
        return env.open_envelope(agent.kp.public_b64, r.body["result"], env.RESULT_SCHEMA, check_time=False)


def phone_id_in(agent, phone):
    return phone.device_id in agent.executor.sessions


class JourneyTests(Live):
    def test_journey_a_first_setup_and_pairing_with_fingerprint_check(self):
        agent = self.agent()
        phone = PhoneStub(self.srv)
        pid = pair_live(self.srv, agent, phone)
        # approval happened on the PC side with a locally computed fingerprint matching what the phone sees
        req = agent.pairing_requests[0]
        st = phone.client().request("GET", f"/api/v1/pairing/{pid}").body
        self.assertEqual(st["state"], "approved")
        self.assertEqual(req["fingerprint"], phone_fp(phone))
        self.assertEqual(st["agent"]["fingerprint"], fp(agent.kp.public_b64))
        # not usable until the phone confirms
        self.assertEqual(phone.client().request("GET", "/api/v1/devices").error_code, "device_pending")
        self.assertEqual(agent.store.get_phone(phone.device_id)["state"], "provisional")
        finish_pairing(agent, phone, pid)
        devs = phone.client().request("GET", "/api/v1/devices").body["devices"]
        self.assertEqual([(d["id"], d["online"]) for d in devs], [(agent.id, True)])

    def test_journey_b_connect_and_run_safe_command_with_signed_result(self):
        agent, phone = self.paired()
        r, _ = self.send(phone, agent, "device.get_status")
        self.assertEqual((r.status, r.error_code), (409, "no_active_session"))  # must connect first
        self.connect(phone, agent)
        r, _ = self.send(phone, agent, "device.get_status")
        self.assertEqual((r.status, r.body["status"]), (200, "completed"))
        p = self.verified(agent, r)
        self.assertEqual((p["status"], p["agent_id"]), ("ok", agent.id))
        self.assertTrue(p["data"]["hostname"])
        # poll endpoint returns the same record
        g = phone.client().request("GET", f"/api/v1/commands/{r.body['command_id']}").body
        self.assertEqual((g["status"], g["tool"]), ("completed", "device.get_status"))
        ev = phone.client().request("GET", "/api/v1/activity").body["events"]
        self.assertTrue({"command.requested", "command.result", "session.started", "pairing.completed"} <= {e["event"] for e in ev})
        r = phone.client().request("POST", f"/api/v1/devices/{agent.id}/disconnect", {})
        self.assertTrue(r.ok)
        wait_for(lambda: not phone_id_in(agent, phone), what="session ended on agent")
        self.assertEqual(self.send(phone, agent, "device.get_status")[0].error_code, "no_active_session")

    def test_journey_c_find_and_open_file_only_from_approved_roots(self):
        agent, phone = self.paired()
        outside = os.path.join(agent.env.tmp, "unapproved"); os.makedirs(outside)
        agent.env.write("chemistry secret.pdf", b"%PDF-1.4", root=outside)
        agent.env.write("Chemistry lab.pdf", b"%PDF-1.4", mtime=1_700_000_000)
        agent.env.write("Chemistry old.pdf", b"%PDF-1.4", mtime=1_600_000_000)
        rid = agent.env.indexer.add_root(agent.env.files); agent.env.indexer.scan_root(rid)
        self.connect(phone, agent)
        r, _ = self.send(phone, agent, "files.search", {"query": "chemistry", "category": "pdf", "sort": "newest", "limit": 5})
        data = self.verified(agent, r)["data"]
        self.assertEqual([x["name"] for x in data["results"]], ["Chemistry lab.pdf", "Chemistry old.pdf"])  # the unapproved folder never appears
        fid = data["results"][0]["file_id"]
        r, _ = self.send(phone, agent, "files.open", {"file_id": fid})
        self.assertEqual(self.verified(agent, r)["status"], "ok")
        self.assertEqual(agent.env.opened, [os.path.join(os.path.realpath(agent.env.files), "Chemistry lab.pdf")])
        r, _ = self.send(phone, agent, "files.open", {"file_id": 424242})
        p = self.verified(agent, r)
        self.assertEqual((p["status"], p["error"]["code"]), ("rejected", "file_not_found"))

    def test_one_sentence_to_action_pipeline(self):
        """'open Blinding Lights in Spotify' -> assistant proposal -> phone-signed command -> the agent opens Spotify's search."""
        agent, phone = self.paired()
        self.connect(phone, agent)
        plan = phone.client().request("POST", "/api/v1/assistant/plan", {"agent_id": agent.id, "text": "open Blinding Lights in Spotify"}).body
        self.assertEqual(plan["executed"], False)
        prop = plan["proposals"][0]
        self.assertEqual((prop["tool"], prop["requires_confirmation"]), ("media.open_in_app", False))
        self.assertEqual(agent.env.uris, [])  # a plan opens nothing
        r, _ = self.send(phone, agent, prop["tool"], prop["args"])  # the phone (user's key) is what authorises execution
        self.assertEqual(self.verified(agent, r)["status"], "ok")
        self.assertEqual(agent.env.uris, ["spotify:search:Blinding%20Lights"])
        r, _ = self.send(phone, agent, "files.find_and_open", {"query": "nothing"})
        self.assertEqual(self.verified(agent, r)["error"]["code"], "no_match")

    def test_media_scope_is_enforced(self):
        agent, phone = self.paired(scopes=["device.status"])
        self.connect(phone, agent)
        r, _ = self.send(phone, agent, "media.open_in_app", {"provider": "spotify", "query": "x"})
        self.assertEqual((r.status, r.error_code), (403, "permission_denied"))
        self.assertEqual(agent.env.uris, [])
        r, _ = self.send(phone, agent, "media.open_in_app", {"provider": "netflix", "query": "x"})
        self.assertEqual(r.error_code in ("permission_denied", "invalid_arguments"), True)

    def test_launch_allowlisted_app_and_open_url(self):
        agent, phone = self.paired()
        from kali_agent.tools import apps
        script = agent.env.write("tool.sh", "#!/bin/sh\n"); os.chmod(script, 0o755)
        apps.add_app(agent.store, "demo", "Demo", script)
        self.connect(phone, agent)
        self.assertEqual(self.verified(agent, self.send(phone, agent, "device.open_application", {"app_id": "demo"})[0])["status"], "ok")
        self.assertEqual(agent.env.launched, [os.path.realpath(script)])
        p = self.verified(agent, self.send(phone, agent, "device.open_application", {"app_id": "notepad"})[0])
        self.assertEqual(p["error"]["code"], "app_not_allowlisted")
        self.assertEqual(self.verified(agent, self.send(phone, agent, "device.open_url", {"url": "https://example.com"})[0])["status"], "ok")
        p = self.verified(agent, self.send(phone, agent, "device.open_url", {"url": "file:///etc/passwd"})[0])
        self.assertEqual(p["error"]["code"], "scheme_not_allowed")
        self.assertEqual(agent.env.urls, ["https://example.com"])

    def test_journey_d_organize_with_confirmation_and_undo_over_the_network(self):
        agent, phone = self.paired()
        for n in ("a.pdf", "b.txt", "c.jpg"):
            agent.env.write(n, n)
        rid = agent.env.indexer.add_root(agent.env.files)
        self.connect(phone, agent)
        p = self.verified(agent, self.send(phone, agent, "files.plan_organization", {"root_id": rid, "scheme": "by_type"})[0])
        self.assertEqual(p["data"]["total_moves"], 3)
        self.assertEqual(sorted(os.listdir(agent.env.files)), ["a.pdf", "b.txt", "c.jpg"])
        r, e = self.send(phone, agent, "files.apply_organization", {"plan_id": p["data"]["plan_id"]})
        self.assertEqual(r.body["status"], "confirmation_required")  # CP and agent both stop here
        conf = self.verified(agent, r)["data"]["confirmation_id"]
        self.assertEqual(sorted(os.listdir(agent.env.files)), ["a.pdf", "b.txt", "c.jpg"])
        cid = e["payload"]["command_id"]
        ce = env.build_confirm(phone.kp, phone.device_id, agent.id, cid, conf, self.clock())
        r = phone.client().request("POST", f"/api/v1/commands/{cid}/confirm?wait=10", {"envelope": ce})
        out = self.verified(agent, r)
        self.assertEqual((out["status"], out["data"]["moved"]), ("ok", 3))
        self.assertEqual(sorted(os.listdir(agent.env.files)), ["Images", "PDFs", "Text"])
        replay = phone.client().request("POST", f"/api/v1/commands/{cid}/confirm?wait=5", {"envelope": env.build_confirm(phone.kp, phone.device_id, agent.id, cid, conf, self.clock())})
        self.assertEqual((replay.status, replay.error_code), (409, "bad_state"))
        op = out["data"]["operation_id"]
        r, e = self.send(phone, agent, "files.undo_organization", {"operation_id": op})
        conf = self.verified(agent, r)["data"]["confirmation_id"]
        ce = env.build_confirm(phone.kp, phone.device_id, agent.id, e["payload"]["command_id"], conf, self.clock())
        r = phone.client().request("POST", f"/api/v1/commands/{e['payload']['command_id']}/confirm?wait=10", {"envelope": ce})
        self.assertEqual(self.verified(agent, r)["data"]["status"], "undone")
        self.assertEqual(sorted(os.listdir(agent.env.files)), ["a.pdf", "b.txt", "c.jpg"])


class SecurityTests(Live):
    def test_scope_enforced_at_control_plane_and_agent(self):
        agent, phone = self.paired(scopes=["device.status"])
        self.connect(phone, agent)
        r, _ = self.send(phone, agent, "files.list_roots")
        self.assertEqual((r.status, r.error_code), (403, "permission_denied"))
        self.assertEqual(self.verified(agent, self.send(phone, agent, "device.get_status")[0])["status"], "ok")

    def test_owner_can_grant_fewer_scopes_than_requested(self):
        agent = self.agent(grant=["device.status"])
        phone = PhoneStub(self.srv)
        pid = pair_live(self.srv, agent, phone)
        finish_pairing(agent, phone, pid)
        d = phone.client().request("GET", "/api/v1/devices").body["devices"][0]
        self.assertEqual(d["scopes"], ["device.status"])

    def test_pc_owner_denial_means_no_pairing(self):
        agent = self.agent(approve=False)
        phone = PhoneStub(self.srv)
        pid = pair_live(self.srv, agent, phone)
        self.assertEqual(phone.client().request("GET", f"/api/v1/pairing/{pid}").body["state"], "denied")
        self.assertEqual(phone.confirm(pid).error_code, "bad_state")
        self.assertIsNone(agent.store.get_phone(phone.device_id))

    def test_pairing_request_is_replayed_to_an_agent_that_connects_later(self):
        agent = self.agent(start=False)
        phone = PhoneStub(self.srv)
        ch = agent.client().request("POST", "/api/v1/pairing/challenges", {}).body
        self.assertTrue(phone.redeem(ch["code"]).ok)  # agent is offline right now
        agent.start()
        wait_for(lambda: agent.pairing_requests, what="replayed pairing request")
        wait_for(lambda: phone.client().request("GET", f"/api/v1/pairing/{ch['pairing_id']}").body["state"] == "approved")

    def test_revoke_from_phone_blocks_everything_immediately(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        stale, _ = self.send(phone, agent, "device.get_status")
        self.assertTrue(stale.ok)
        pre_signed = env.build_command(phone.kp, phone.device_id, agent.id, "device.get_status", {}, self.clock())
        r = phone.client().request("DELETE", f"/api/v1/devices/{agent.id}")
        self.assertEqual(r.body["revoked"], "pairing")
        self.assertEqual(self.send(phone, agent, "device.get_status")[0].error_code, "not_paired")
        self.assertEqual(phone.client().request("POST", f"/api/v1/devices/{agent.id}/connect", {}).error_code, "not_paired")
        wait_for(lambda: agent.store.get_phone(phone.device_id)["state"] == "revoked", what="agent learns of revocation")
        res = agent.executor.handle(pre_signed)  # even a previously signed, still-fresh command is dead on the agent
        self.assertEqual(env.open_envelope(agent.kp.public_b64, res, env.RESULT_SCHEMA, check_time=False)["error"]["code"], "unknown_phone")
        self.assertEqual(agent.executor.sessions, set())

    def test_revoke_on_the_pc_works_even_if_control_plane_says_active(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        agent.store.revoke_phone(phone.device_id)  # `kali_agent revoke-phone` locally, control plane not informed
        r, _ = self.send(phone, agent, "device.get_status")
        self.assertEqual(r.body["status"], "rejected")
        self.assertEqual(self.verified(agent, r)["error"]["code"], "unknown_phone")

    def test_re_pairing_after_revoke_needs_fresh_pairing(self):
        agent, phone = self.paired()
        phone.client().request("DELETE", f"/api/v1/devices/{agent.id}")
        wait_for(lambda: agent.store.get_phone(phone.device_id)["state"] == "revoked")
        pid = pair_live(self.srv, agent, phone)  # same phone key may re-pair via a new code + approval
        finish_pairing(agent, phone, pid)
        self.connect(phone, agent)
        self.assertEqual(self.verified(agent, self.send(phone, agent, "device.get_status")[0])["status"], "ok")

    def test_phone_paired_with_one_pc_cannot_command_another(self):
        a1, phone = self.paired()
        a2 = self.agent(name="PC2")
        r = phone.client().request("POST", f"/api/v1/devices/{a2.id}/connect", {})
        self.assertEqual((r.status, r.error_code), (403, "not_paired"))
        e = env.build_command(phone.kp, phone.device_id, a2.id, "device.get_status", {}, self.clock())
        self.assertEqual(phone.client().request("POST", f"/api/v1/devices/{a2.id}/commands", {"envelope": e}).error_code, "not_paired")

    def test_unknown_phone_cannot_reach_any_agent(self):
        agent, _ = self.paired()
        stranger = PhoneStub(self.srv, "Stranger")
        stranger.device_id = "ph_neverpaired1"
        self.assertEqual(stranger.client().request("POST", f"/api/v1/devices/{agent.id}/connect", {}).error_code, "unknown_device")

    def test_control_plane_cannot_forge_commands(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        from kali_protocol.crypto import KeyPair
        forged = env.build_command(KeyPair.generate(), phone.device_id, agent.id, "device.open_url", {"url": "https://evil.example"}, self.clock())
        self.srv.call(self.srv.core._push(agent.id, {"type": "command.request", "envelope": forged}))
        wait_for(lambda: any(r["event"] == "command.rejected" for r in agent.store.all("SELECT * FROM audit")), what="agent rejects forged command")
        self.assertEqual(agent.env.urls, [])

    def test_cp_sees_command_metadata_but_not_arguments(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        self.send(phone, agent, "device.open_url", {"url": "https://example.com/?private=VERYSECRETVALUE"})
        import json
        dump = json.dumps([dict(r) for r in self.srv.core.db.all("SELECT * FROM command_requests")] + [dict(r) for r in self.srv.core.db.all("SELECT * FROM audit_events")])
        self.assertNotIn("VERYSECRETVALUE", dump)
        self.assertIn("device.open_url", dump)

    def test_agent_can_be_paused_by_owner(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        agent.store.set_setting("paused", True)
        r, _ = self.send(phone, agent, "device.get_status")
        self.assertEqual(self.verified(agent, r)["error"]["code"], "agent_paused")
        agent.store.set_setting("paused", False)
        self.assertEqual(self.verified(agent, self.send(phone, agent, "device.get_status")[0])["status"], "ok")

    def test_malicious_command_rejected_by_control_plane_before_reaching_agent(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        for tool, args, code in [("shell.exec", {"cmd": "calc"}, "unknown_tool"), ("device.open_application", {"app_id": "../x"}, "invalid_arguments"),
                                 ("files.open", {"file_id": "1"}, "invalid_arguments")]:
            r, _ = self.send(phone, agent, tool, args)
            self.assertEqual((r.status, r.error_code), (400, code), tool)
        self.assertEqual([e for e in agent.events if e[0] == "command"], [])  # none of them reached the agent


class PresenceTests(Live):
    def test_multiple_pcs_independent_online_state(self):
        a1 = self.agent(name="PC One")
        a2 = self.agent(name="PC Two")
        phone = PhoneStub(self.srv)
        for a in (a1, a2):
            finish_pairing(a, phone, pair_live(self.srv, a, phone))
        devs = {d["name"]: d for d in phone.client().request("GET", "/api/v1/devices").body["devices"]}
        self.assertEqual({n: d["online"] for n, d in devs.items()}, {"PC One": True, "PC Two": True})
        self.connect(phone, a1); self.connect(phone, a2)
        a1.stop()  # PC One goes offline
        wait_for(lambda: not self.srv.core.is_online(a1.id), what="PC One offline")
        devs = {d["name"]: d for d in phone.client().request("GET", "/api/v1/devices").body["devices"]}
        self.assertEqual({n: d["online"] for n, d in devs.items()}, {"PC One": False, "PC Two": True})
        r, _ = self.send(phone, a1, "device.get_status")
        self.assertIn(r.error_code, ("agent_offline", "no_active_session"))  # never silently queued
        self.assertEqual(self.verified(a2, self.send(phone, a2, "device.get_status")[0])["status"], "ok")  # PC Two unaffected
        self.assertEqual(phone.client().request("POST", f"/api/v1/devices/{a1.id}/connect", {}).error_code, "agent_offline")

    def test_each_pc_enforces_its_own_scopes_and_roots(self):
        a1 = self.agent(name="PC One"); a2 = self.agent(name="PC Two", grant=["device.status"])
        phone = PhoneStub(self.srv)
        for a in (a1, a2):
            finish_pairing(a, phone, pair_live(self.srv, a, phone))
        self.connect(phone, a1); self.connect(phone, a2)
        self.assertEqual(self.verified(a1, self.send(phone, a1, "files.list_roots")[0])["status"], "ok")
        self.assertEqual(self.send(phone, a2, "files.list_roots")[0].error_code, "permission_denied")

    def test_agent_reconnects_after_connection_loss_and_sessions_reset(self):
        agent, phone = self.paired()
        self.connect(phone, agent)
        conn = self.srv.core.agents[agent.id]
        self.srv.call(conn.ws.close())  # network drop
        wait_for(lambda: not self.srv.core.is_online(agent.id), what="offline after drop")
        wait_for(lambda: agent.executor.sessions == set(), what="agent clears sessions on disconnect")
        wait_for(lambda: self.srv.core.is_online(agent.id), timeout=8, what="automatic reconnect")
        self.assertEqual(self.send(phone, agent, "device.get_status")[0].error_code, "no_active_session")  # sessions never survive a drop
        self.connect(phone, agent)
        self.assertEqual(self.verified(agent, self.send(phone, agent, "device.get_status")[0])["status"], "ok")

    def test_presence_expires_without_heartbeats_and_recovers(self):
        old = cpcore.HEARTBEAT_S
        cpcore.HEARTBEAT_S = 1
        try:
            agent, phone = self.paired()
            self.clock.advance(50)  # > HEARTBEAT_TIMEOUT_S with no heartbeat yet at the new time
            self.assertFalse(self.srv.core.is_online(agent.id))
            self.assertFalse(phone.client().request("GET", "/api/v1/devices").body["devices"][0]["online"])
            wait_for(lambda: self.srv.core.is_online(agent.id), timeout=5, what="heartbeat restores presence")
        finally:
            cpcore.HEARTBEAT_S = old

    def test_search_results_identify_the_correct_pc(self):
        a1, a2 = self.agent(name="Living Room PC"), self.agent(name="Office PC")
        phone = PhoneStub(self.srv)
        for a, fname in ((a1, "alpha report.txt"), (a2, "beta report.txt")):
            finish_pairing(a, phone, pair_live(self.srv, a, phone))
            a.env.write(fname, "quarterly report")
            a.env.indexer.scan_root(a.env.indexer.add_root(a.env.files))
            self.connect(phone, a)
        seen = {}
        for a in (a1, a2):
            data = self.verified(a, self.send(phone, a, "files.search", {"query": "report"})[0])["data"]
            seen[a.name] = ([r["name"] for r in data["results"]], data["device"], {r["device_name"] for r in data["results"]})
        self.assertEqual(seen["Living Room PC"][0], ["alpha report.txt"])
        self.assertEqual(seen["Office PC"][0], ["beta report.txt"])
        self.assertEqual((seen["Living Room PC"][1]["id"], seen["Living Room PC"][1]["name"]), (a1.id, "Living Room PC"))
        self.assertEqual((seen["Office PC"][1]["id"], seen["Office PC"][2]), (a2.id, {"Office PC"}))

    def test_agent_restart_re_registers(self):
        agent, phone = self.paired()
        first = self.srv.core.agents[agent.id]
        agent.restart()
        self.assertIsNot(self.srv.core.agents[agent.id], first)
        self.assertTrue(self.srv.core.is_online(agent.id))
        self.assertEqual(phone.client().request("GET", "/api/v1/devices").body["devices"][0]["online"], True)

    def test_second_live_connection_replaces_first(self):
        agent, phone = self.paired()
        first = self.srv.core.agents[agent.id]
        other = agent._new_transport()  # e.g. an accidental second copy of the same agent
        import asyncio
        loop = asyncio.new_event_loop()
        import threading
        t = threading.Thread(target=loop.run_forever, daemon=True); t.start()
        fut = asyncio.run_coroutine_threadsafe(other.run_forever(), loop)
        try:
            wait_for(lambda: self.srv.core.agents.get(agent.id) not in (None, first), what="replacement connection")
            self.assertEqual(len(self.srv.core.agents), 1)  # exactly one live connection per agent identity
        finally:
            asyncio.run_coroutine_threadsafe(other.stop(), loop).result(5)
            fut.result(8)
            loop.call_soon_threadsafe(loop.stop); t.join(5); loop.close()


def fp(pub):
    from kali_protocol.crypto import fingerprint
    return fingerprint(pub)


def phone_fp(phone):
    return fp(phone.kp.public_b64)


if __name__ == "__main__":
    unittest.main()


class PowerSwitchTests(Live):
    def setUp(self):
        super().setUp()
        self.agent_, self.phone = self.paired()
        self.connect(self.phone, self.agent_)

    def power(self, on):
        return self.phone.client().request("PUT", "/api/v1/settings", {"power_on": on})

    def test_default_is_on_and_a_command_works(self):
        self.assertTrue(self.phone.client().request("GET", "/api/v1/settings").body["power_on"])
        self.assertEqual(self.verified(self.agent_, self.send(self.phone, self.agent_, "device.get_status")[0])["status"], "ok")

    def test_switching_off_ends_sessions_everywhere_and_refuses_everything(self):
        self.assertTrue(self.power(False).ok)
        wait_for(lambda: not phone_id_in(self.agent_, self.phone), what="agent drops the session")      # the PC itself was told
        self.assertFalse(self.phone.client().request("GET", "/api/v1/devices").body["devices"][0]["session_active"])
        c = self.phone.client()
        for r in (self.send(self.phone, self.agent_, "device.get_status")[0],
                  c.request("POST", f"/api/v1/devices/{self.agent_.id}/connect", {}),
                  c.request("POST", "/api/v1/assistant/chat", {"agent_id": self.agent_.id, "text": "status"}),
                  c.request("POST", "/api/v1/assistant/plan", {"agent_id": self.agent_.id, "text": "status"})):
            self.assertEqual((r.status, r.error_code), (423, "kali_off"))
        e = env.build_confirm(self.phone.kp, self.phone.device_id, self.agent_.id, "c" * 32, "a" * 32, self.clock())
        self.assertEqual(c.request("POST", f"/api/v1/commands/{'c' * 32}/confirm", {"envelope": e}).error_code, "kali_off")
        # what must keep working while off: reading/changing settings (to switch back on), listing PCs, forgetting a PC
        self.assertEqual(c.request("GET", "/api/v1/settings").status, 200)
        self.assertEqual(c.request("GET", "/api/v1/devices").status, 200)
        self.assertEqual(self.agent_.executor.sessions, set())

    def test_switching_back_on_restores_service(self):
        self.power(False); self.power(True)
        self.connect(self.phone, self.agent_)
        self.assertEqual(self.verified(self.agent_, self.send(self.phone, self.agent_, "device.get_status")[0])["status"], "ok")
        ev = [e["event"] for e in self.phone.client().request("GET", "/api/v1/activity").body["events"]]
        self.assertTrue({"power.off", "power.on"} <= set(ev))

    def test_power_is_per_phone_and_agents_cannot_flip_it(self):
        other = PhoneStub(self.srv, "Second phone")
        finish_pairing(self.agent_, other, pair_live(self.srv, self.agent_, other))
        self.power(False)
        self.connect(other, self.agent_)                                   # the other phone is unaffected
        self.assertEqual(self.verified(self.agent_, self.send(other, self.agent_, "device.get_status")[0])["status"], "ok")
        self.assertEqual(self.agent_.client().request("PUT", "/api/v1/settings", {"power_on": False}).error_code, "phones_only")

    def test_non_boolean_values_are_rejected(self):
        for v in ("off", 0, None, "false"):
            self.assertEqual(self.phone.client().request("PUT", "/api/v1/settings", {"power_on": v}).error_code, "invalid_request")
