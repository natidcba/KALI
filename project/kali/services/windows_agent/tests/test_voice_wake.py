"""The Python wake-word implementation must satisfy the SAME vectors as the JavaScript one (packages/protocol/examples/voice_vectors.json)."""
import json
import os
import unittest

from kali_agent.voice import wake

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
with open(os.path.join(ROOT, "packages", "protocol", "examples", "voice_vectors.json"), encoding="utf-8") as f:
    V = json.load(f)


class FakeTimer:
    def __init__(self, bus, secs, fn):
        self.bus, self.at, self.fn, self.alive, self.daemon = bus, bus.t + secs, fn, True, True

    def start(self):
        self.bus.timers.append(self)

    def cancel(self):
        self.alive = False


class Bus:
    def __init__(self):
        self.t, self.timers = 0.0, []

    def advance(self, secs):
        self.t += secs
        due = [x for x in self.timers if x.alive and x.at <= self.t]
        self.timers = [x for x in self.timers if x.alive and x.at > self.t]
        for x in due:
            x.alive = False
            x.fn()


class VectorTests(unittest.TestCase):
    def test_phrase_vectors(self):
        self.assertGreater(len(V["phrases"]), 40)
        for c in V["phrases"]:
            fn = wake.match_wake if c["kind"] == "wake" else wake.match_sleep
            ok, rest = fn(c["text"], c["name"])
            self.assertEqual(ok, c["matched"], c)
            if c["matched"]:
                self.assertEqual(rest, c["rest"], c)

    def test_session_vectors(self):
        for sess in V["sessions"]:
            bus, cmds = Bus(), []
            c = wake.VoiceController(lambda n=sess["assistant_name"]: n, cmds.append, awake_timeout_s=sess["timeout_ms"] / 1000,
                                     now=lambda: bus.t, make_timer=lambda secs, fn: FakeTimer(bus, secs, fn))
            for i, st in enumerate(sess["steps"]):
                op = st["op"]
                if op == "enable": c.enable()
                elif op == "disable": c.disable()
                elif op == "handle": c.handle(st["text"], st["final"])
                elif op == "mute": c.mute(st["on"])
                elif op == "advance": bus.advance(st["ms"] / 1000)
                if "state" in st:
                    self.assertEqual(c.state, st["state"], f"{sess['name']} step {i}")
                if "commands" in st:
                    self.assertEqual(cmds, st["commands"], f"{sess['name']} step {i}")

    def test_default_timers_are_real_threading_timers_and_do_not_leak(self):
        cmds = []
        c = wake.VoiceController(lambda: "Kali", cmds.append, awake_timeout_s=0.05)
        c.enable(); c.handle("hey kali", True)
        self.assertEqual(c.state, "awake")
        import time
        time.sleep(0.2)
        self.assertEqual(c.state, "sleeping")      # real timer fired
        c.disable()


if __name__ == "__main__":
    unittest.main()
