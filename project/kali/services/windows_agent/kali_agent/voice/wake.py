"""Wake/sleep phrase matching and the wake-word state machine. A line-for-line port of apps/web/public/js/voice.js;
both are checked against packages/protocol/examples/voice_vectors.json so they cannot drift apart."""
from __future__ import annotations

import threading
import time
import unicodedata

WAKE_WORDS = {"hey", "hay", "hei", "hi"}
SLEEP_WORDS = {"bye", "by", "buy", "goodbye"}
DEFAULT_ALIASES = {"kali": ["callie", "cali", "kallie", "calli", "kally", "kalee", "kaly", "colly"]}


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s).lower())
    s = "".join(c for c in s if not ("\u0300" <= c <= "\u036f"))
    s = "".join(c if (unicodedata.category(c)[0] in "LN" or c.isspace()) else " " for c in s)
    return " ".join(s.replace("good bye", "goodbye").split())


def edit_distance(a: str, b: str) -> int:
    d = [[i] + [0] * len(b) for i in range(len(a) + 1)]
    d[0] = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (0 if a[i - 1] == b[j - 1] else 1))
    return d[len(a)][len(b)]


def _token_matches(heard: str, want: str, aliases) -> bool:
    if heard == want or heard in (aliases or []):
        return True
    return len(want) >= 4 and edit_distance(heard, want) <= 1     # names of 3 letters or fewer must match exactly


def match_phrase(transcript: str, words: set, name: str) -> tuple[bool, str]:
    tokens = normalize(transcript).split()
    name_tokens = normalize(name).split()
    if not name_tokens:
        return False, ""
    aliases = DEFAULT_ALIASES.get(name_tokens[0]) if len(name_tokens) == 1 else None
    for i in range(len(tokens)):
        if tokens[i] not in words:
            continue
        seg = tokens[i + 1: i + 1 + len(name_tokens)]
        if len(seg) == len(name_tokens) and all(_token_matches(t, name_tokens[k], aliases) for k, t in enumerate(seg)):
            return True, " ".join(tokens[i + 1 + len(name_tokens):])
    return False, ""


def match_wake(t: str, name: str):
    return match_phrase(t, WAKE_WORDS, name)


def match_sleep(t: str, name: str):
    return match_phrase(t, SLEEP_WORDS, name)


class VoiceController:
    """off -> sleeping --"hey <name>"--> awake --"bye <name>" / idle timeout--> sleeping. Only FINAL results dispatch commands."""

    def __init__(self, get_name, on_command, on_state=None, awake_timeout_s: float = 30.0, now=time.monotonic, make_timer=None):
        self.get_name, self.on_command, self.on_state, self.timeout, self.now = get_name, on_command, on_state, awake_timeout_s, now
        self.make_timer = make_timer or (lambda secs, fn: threading.Timer(secs, fn))
        self.state, self._timer, self._last, self._muted, self._lock = "off", None, ("", -1e9), False, threading.RLock()

    def _set(self, s):
        if s != self.state:
            self.state = s
            if self.on_state:
                self.on_state(s)

    def _cancel(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def _arm(self):
        self._cancel()
        self._timer = self.make_timer(self.timeout, self.sleep)
        if hasattr(self._timer, "daemon"):
            self._timer.daemon = True
        self._timer.start()

    def enable(self):
        with self._lock:
            if self.state == "off":
                self._set("sleeping")

    def disable(self):
        with self._lock:
            self._cancel()
            self._set("off")

    def sleep(self):
        with self._lock:
            self._cancel()
            if self.state != "off":
                self._set("sleeping")

    def mute(self, on: bool):
        self._muted = bool(on)

    def handle(self, text: str, final: bool) -> None:
        with self._lock:
            if self.state == "off" or not text:
                return
            name = self.get_name()
            if self._muted:   # assistant is speaking: ignore everything except "bye <name>"
                if self.state == "awake" and match_sleep(text, name)[0]:
                    self.sleep()
                return
            if self.state == "sleeping":
                ok, rest = match_wake(text, name)
                if not ok:
                    return
                self._set("awake")
                self._arm()
                if final and rest:
                    self._dispatch(rest)
                return
            if match_sleep(text, name)[0]:
                self.sleep()
                return
            if not final:
                return
            ok, rest = match_wake(text, name)
            cmd = rest if ok else text
            if cmd:
                self._dispatch(cmd)
            else:
                self._arm()

    def _dispatch(self, text: str) -> None:
        t, n = normalize(text), self.now()
        if not t or (t == self._last[0] and n - self._last[1] < 1.5):
            return
        self._last = (t, n)
        self._arm()
        self.on_command(text.strip())
