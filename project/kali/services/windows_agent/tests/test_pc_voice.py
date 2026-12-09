import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from harness import AgentEnv, Clock
from kali_agent import tools as agent_tools
from kali_agent.executor import LOCAL_RATE_PER_MIN, Executor
from kali_agent.voice import engines
from kali_agent.voice.pcvoice import LOCAL_VOICE_TOOLS, PcVoice
from kali_protocol.crypto import KeyPair
from kali_protocol.tools import REGISTRY

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ENV = dict(os.environ, PYTHONPATH=os.pathsep.join(os.path.join(ROOT, p) for p in ("packages/protocol", "services/control_plane", "services/windows_agent")))


class FakeTts:
    def __init__(self):
        self.said = []

    def speak(self, text):
        self.said.append(text)


class FakeTimer:
    def __init__(self, secs, fn): self.fn, self.daemon = fn, True
    def start(self): pass
    def cancel(self): pass


class Base(unittest.TestCase):
    def setUp(self):
        self.e = AgentEnv(Clock())
        self.ex = Executor(self.e.store, self.e.ctx, KeyPair.generate(), "ag_local000001", self.e.clock)
        self.tts = FakeTts()
        self.pv = PcVoice(self.e.store, self.ex, self.tts, make_timer=FakeTimer)

    def tearDown(self):
        self.ex.shutdown(); self.e.cleanup()

    def say(self, *phrases):
        for t in phrases:
            self.pv.feed(t, False); self.pv.feed(t, True)

    def audit(self):
        return json.dumps([dict(r) for r in self.e.store.all("SELECT * FROM audit")])


class PcVoiceFlowTests(Base):
    def test_off_by_default_nothing_happens(self):
        self.say("hey kali", "open blinding lights in spotify")
        self.assertEqual((self.e.uris, self.tts.said), ([], []))
        self.assertEqual(self.pv.controller.state, "off")

    def test_the_headline_command_by_voice_with_no_phone(self):
        self.pv.set_config(enabled=True)
        self.say("hey kali open blinding lights in spotify")
        self.assertEqual(self.e.uris, ["spotify:search:blinding%20lights"])
        self.assertIn("Spotify", self.tts.said[-1])
        self.assertEqual(self.pv.controller.state, "awake")

    def test_asleep_ignores_everything_and_bye_sleeps(self):
        self.pv.set_config(enabled=True)
        self.say("open notepad", "delete everything", "open lofi in spotify")
        self.assertEqual((self.e.uris, self.e.launched, self.tts.said), ([], [], []))
        self.say("hey kali"); self.say("bye kali")
        self.assertEqual(self.pv.controller.state, "sleeping")
        self.say("open radiohead in spotify")
        self.assertEqual(self.e.uris, [])

    def test_name_follows_the_owner_setting(self):
        self.pv.set_config(enabled=True, name="Aria")
        self.say("hey kali open a in spotify"); self.assertEqual(self.e.uris, [])
        self.say("hey aria open a song in spotify"); self.assertEqual(self.e.uris, ["spotify:search:a%20song"])

    def test_owner_switch_is_checked_on_every_utterance(self):
        self.pv.set_config(enabled=True)
        self.say("hey kali"); self.pv.set_config(enabled=False)
        self.say("open lofi in spotify")
        self.assertEqual(self.e.uris, []); self.assertEqual(self.pv.controller.state, "off")

    def test_only_low_risk_tools_can_run_by_voice(self):
        self.pv.set_config(enabled=True)
        for name in LOCAL_VOICE_TOOLS:
            t = REGISTRY[name]
            self.assertTrue(t.risk == "low" and not t.requires_confirmation, name)
        self.assertFalse({"files.plan_organization", "files.apply_organization", "files.undo_organization"} & LOCAL_VOICE_TOOLS)
        self.say("hey kali organize my downloads folder")
        self.assertIn("approved folder", self.tts.said[-1])
        self.assertEqual(self.e.store.one("SELECT COUNT(*) c FROM org_plans")["c"], 0)

    def test_even_a_hostile_plan_cannot_run_a_tool_outside_the_allowlist(self):
        from kali_protocol.intents import Plan, Proposal
        evil = Plan("ok", [Proposal("files.apply_organization", {"plan_id": "a" * 32}, "medium", "files.organize", True, "x")])
        self.pv.set_config(enabled=True)
        with mock.patch("kali_agent.voice.pcvoice.deterministic_plan", return_value=evil):
            self.say("hey kali anything")
        self.assertIn("isn't available by voice", self.tts.said[-1])
        self.assertIn("pc_voice.refused", self.audit())

    def test_owner_toggles_and_pause_are_respected(self):
        self.pv.set_config(enabled=True); self.say("hey kali")
        self.e.store.set_tool_enabled("media.open_in_app", False)
        self.say("open a in spotify"); self.assertEqual(self.e.uris, []); self.assertIn("disabled", self.tts.said[-1])
        self.e.store.set_tool_enabled("media.open_in_app", True); self.e.store.set_setting("paused", True)
        self.say("open b in spotify"); self.assertEqual(self.e.uris, []); self.assertIn("paused", self.tts.said[-1])
        self.e.store.set_setting("paused", False)
        self.say("open c in spotify"); self.assertEqual(self.e.uris, ["spotify:search:c"])

    def test_audit_records_tools_and_status_never_the_transcript(self):
        self.pv.set_config(enabled=True)
        self.say("hey kali open my secret playlist HUNTER2 in spotify")
        a = self.audit()
        self.assertIn("media.open_in_app", a); self.assertNotIn("HUNTER2", a); self.assertNotIn("hunter2", a)

    def test_the_assistants_own_speech_cannot_trigger_it(self):
        self.pv.set_config(enabled=True); self.say("hey kali")
        spoke = []

        class Echo(FakeTts):
            def speak(s, text):
                spoke.append(text)
                self.pv.feed("hey kali open echo in spotify", True)     # its own voice picked up by the mic while talking
                self.pv.feed("open echo in spotify", True)
        self.pv.tts = Echo()
        self.say("open first in spotify")
        self.assertEqual(self.e.uris, ["spotify:search:first"])         # the echoes were muted

    def test_rate_limit(self):
        self.pv.set_config(enabled=True); self.say("hey kali")
        for i in range(LOCAL_RATE_PER_MIN + 3):
            self.say(f"open song{i} in spotify")
        self.assertEqual(len(self.e.uris), LOCAL_RATE_PER_MIN)
        self.assertIn("Too many", self.tts.said[-1])

    def test_config_validation(self):
        for bad in ({"name": ""}, {"name": "x" * 25}, {"name": "a<b"}, {"name": 'a"b'}, {"profile": "robot"}):
            with self.assertRaises(ValueError, msg=bad):
                self.pv.set_config(**bad)
        self.assertEqual(self.pv.set_config(name="  Aria  ", profile="masculine_deep")["name"], "Aria")


class RunLocalTests(Base):
    def test_rejections(self):
        r = self.ex.run_local
        self.assertEqual(r("shell.exec", {})["error"]["code"], "unknown_tool")
        self.assertEqual(r("files.apply_organization", {"plan_id": "a" * 32})["error"]["code"], "needs_confirmation")
        self.assertEqual(r("device.get_status", {}, allowed={"media.open_in_app"})["error"]["code"], "not_allowed_here")
        self.assertEqual(r("device.open_url", {"url": 5})["error"]["code"], "invalid_arguments")
        self.assertEqual(r("device.open_url", {"url": "file:///etc/passwd"})["error"]["code"], "scheme_not_allowed")
        self.assertEqual(self.e.urls, [])


class TtsAdapterTests(unittest.TestCase):
    HOSTILE = 'Hello"; Remove-Item -Recurse C:\\ ; $(calc) `whoami` \n&& shutdown /s'

    def test_sapi_text_goes_through_stdin_never_the_command_line(self):
        calls = []
        t = engines.SapiTts("masculine_deep", 1.0, runner=lambda argv, **kw: calls.append((argv, kw)))
        t.speak(self.HOSTILE)
        argv, kw = calls[0]
        self.assertEqual(argv[:4], ["powershell", "-NoProfile", "-NonInteractive", "-Command"])
        self.assertNotIn("Remove-Item", " ".join(argv)); self.assertNotIn("calc", " ".join(argv))
        self.assertIn("VoiceGender]::Male", argv[4]); self.assertIn("$s.Rate = 0;", argv[4])
        self.assertEqual(kw["input"], self.HOSTILE[:400]); self.assertNotIn("shell", kw)

    def test_sapi_gender_and_rate_mapping(self):
        f = engines.SapiTts("feminine_warm", 0.92).argv()[4]
        self.assertIn("VoiceGender]::Female", f); self.assertIn("$s.Rate = -1;", f)
        self.assertIn("NotSet", engines.SapiTts("neutral", 1.0).argv()[4])
        self.assertIn("$s.Rate = 10;", engines.SapiTts("neutral", 9.0).argv()[4])

    def test_espeak_argv_and_selection(self):
        calls = []
        t = engines.EspeakTts("/usr/bin/espeak-ng", "feminine_warm", 1.0, runner=lambda argv, **kw: calls.append((argv, kw)))
        t.speak(self.HOSTILE)
        self.assertEqual(calls[0][0], ["/usr/bin/espeak-ng", "-v", "en+f3", "-s", "170", "--stdin"])
        self.assertEqual(calls[0][1]["input"], self.HOSTILE[:400])
        self.assertEqual(engines.make_tts("x", platform="win32").name, "sapi")
        self.assertEqual(engines.make_tts("x", platform="linux", which=lambda n: None).name, "none")
        self.assertEqual(engines.make_tts("x", platform="linux", which=lambda n: "/bin/espeak" if n == "espeak" else None).name, "espeak")

    def test_stdin_source(self):
        self.assertEqual(list(engines.StdinSource(io.StringIO("hey kali\n~par\n\n  \nstatus\n"))), [("hey kali", True), ("par", False), ("status", True)])


class PcVoiceCliTests(unittest.TestCase):
    def run_agent(self, d, *args, inp=None):
        return subprocess.run([sys.executable, "-m", "kali_agent", "--data-dir", d, *args], env=ENV, capture_output=True, text=True, input=inp, timeout=60)

    def test_real_process_flow(self):
        d = tempfile.mkdtemp()
        st = json.loads(self.run_agent(d, "voice", "status").stdout)
        self.assertEqual((st["enabled"], st["name"]), (False, "KALI"))
        off = self.run_agent(d, "voice", "run", "--no-speak", inp="hey kali\nlist folders\n")
        self.assertNotEqual(off.returncode, 0); self.assertIn("voice enable", off.stderr)
        bad = self.run_agent(d, "voice", "config", "--name", "<b>x")
        self.assertNotEqual(bad.returncode, 0); self.assertIn("refused", bad.stderr)
        self.assertEqual(self.run_agent(d, "voice", "enable").returncode, 0)
        self.assertEqual(json.loads(self.run_agent(d, "voice", "config", "--name", "Aria", "--voice", "male").stdout)["profile"], "masculine_deep")
        r = self.run_agent(d, "voice", "run", "--no-speak", inp="open the pod bay doors\nhey aria\nlist folders\nbye aria\nlist folders\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("running. Say 'Hey Aria'", r.stdout)
        self.assertEqual(r.stdout.count("approved folders"), 1)            # only the one spoken while awake; the others were ignored
        audit = self.run_agent(d, "audit").stdout
        self.assertIn("pc_voice.command", audit); self.assertNotIn("pod bay", audit); self.assertNotIn("list folders", audit)
        self.assertIn("pc_voice.config", audit)
        self.assertNotEqual(self.run_agent(d, "voice", "run", "--source", "vosk", "--no-speak").returncode, 0)   # needs --model


if __name__ == "__main__":
    unittest.main()
