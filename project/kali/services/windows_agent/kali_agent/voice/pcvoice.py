"""PC voice mode: the PC's own microphone listens for "Hey <name>", so KALI works with no phone involved.

Safety model (anyone within earshot of a PC can speak to it, exactly like a smart speaker):
  * OFF by default; only the owner can turn it on (local CLI/UI - there is no remote tool for it)
  * only the LOW-RISK tools in LOCAL_VOICE_TOOLS can run; nothing that changes files, nothing that needs confirmation
  * respects the owner's per-tool toggles and the global pause; rate-limited; every command audited (tool + status, never the transcript)
  * while asleep the transcript is discarded - nothing is stored or sent anywhere."""
from __future__ import annotations

import re

from kali_protocol.intents import deterministic_plan

from .wake import VoiceController

LOCAL_VOICE_TOOLS = frozenset({
    "device.get_status", "device.list_applications", "device.open_application", "device.open_url", "media.open_in_app",
    "files.find_and_open", "files.search", "files.list_roots", "files.preview",
})
DEFAULTS = {"enabled": False, "name": "KALI", "profile": "feminine_warm"}
NAME_OK = re.compile(r"^[^\x00-\x1f\x7f<>&\"`\\]{1,24}$")


def speech_for(tool: str, res: dict) -> str:
    if res["status"] != "ok":
        err = res.get("error") or {}
        return f"Sorry, I couldn't do that. {err.get('message', '')}".strip()
    d = res["data"] or {}
    if tool == "media.open_in_app":
        return f"Opening {d.get('opened')} for {d.get('query')}. Press play there."
    if tool == "files.find_and_open":
        return f"Opening {d.get('opened')}."
    if tool == "device.get_status":
        return f"{d.get('hostname')} is running {d.get('os_family')}."
    if tool == "device.open_application":
        return f"Starting {d.get('label')}."
    if tool == "device.open_url":
        return "Opening the link."
    if tool == "files.search":
        return f"I found {d.get('count', 0)} files."
    if tool == "files.list_roots":
        return f"You have {len(d.get('roots', []))} approved folders."
    return "Done."


class PcVoice:
    def __init__(self, store, executor, tts=None, on_event=None, awake_timeout_s: float = 30.0, now=None, make_timer=None):
        import time
        self.store, self.executor, self.tts = store, executor, tts
        self.on_event = on_event or (lambda kind, data=None: None)
        kw = {"awake_timeout_s": awake_timeout_s, "now": now or time.monotonic}
        if make_timer:
            kw["make_timer"] = make_timer
        self.controller = VoiceController(lambda: self.config()["name"], self._command, lambda st: self.on_event("state", st), **kw)

    def config(self) -> dict:
        return {**DEFAULTS, **(self.store.get_setting("pc_voice", {}) or {})}

    def set_config(self, **patch) -> dict:
        cur = self.config()
        if "name" in patch and not NAME_OK.match(patch["name"].strip()):
            raise ValueError("name must be 1-24 characters without control characters or < > & \" ` \\")
        if "profile" in patch and patch["profile"] not in ("feminine_warm", "masculine_deep", "neutral"):
            raise ValueError("unknown voice profile")
        cur.update({k: (v.strip() if k == "name" else v) for k, v in patch.items()})
        self.store.set_setting("pc_voice", cur)
        self.store.audit("pc_voice.config", {"fields": sorted(patch), "enabled": cur["enabled"]})
        if cur["enabled"]:
            self.controller.enable()
        else:
            self.controller.disable()
        return cur

    def start(self):
        if self.config()["enabled"]:
            self.controller.enable()

    def stop(self):
        self.controller.disable()

    def feed(self, text: str, final: bool) -> None:
        """Entry point for the speech engine. Re-checks the owner switch on every utterance so turning it off is instant."""
        if not self.config()["enabled"]:
            self.controller.disable()
            return
        self.controller.enable()
        self.controller.handle(text, final)

    def _say(self, text: str) -> None:
        self.on_event("say", text)
        if self.tts:
            self.controller.mute(True)
            try:
                self.tts.speak(text)
            finally:
                self.controller.mute(False)

    def _command(self, text: str) -> None:
        if not self.config()["enabled"]:
            return
        plan = deterministic_plan(text, None)
        if not plan.proposals:
            return self._say(plan.reply or "Sorry, I didn't understand.")
        spoken, tools, statuses = [], [], []
        for p in plan.proposals[:3]:
            if p.tool not in LOCAL_VOICE_TOOLS:
                res = {"status": "rejected", "error": {"message": "That isn't available by voice on the PC."}}
                self.store.audit("pc_voice.refused", {"tool": p.tool})
            else:
                res = self.executor.run_local(p.tool, p.args, LOCAL_VOICE_TOOLS, "pc_voice")
            tools.append(p.tool); statuses.append(res["status"]); spoken.append(speech_for(p.tool, res))
        self.store.audit("pc_voice.command", {"tools": tools, "statuses": statuses})
        self._say(" ".join(spoken))
