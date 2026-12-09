"""Speech input and output adapters for PC voice mode.

  StdinSource   text lines as if spoken (development, tests, accessibility keyboards)     - tested
  VoskSource    offline microphone recognition (needs `pip install vosk sounddevice` + a model) - UNTESTED: no microphone here
  SapiTts       Windows built-in text-to-speech via PowerShell (female/male hint)            - UNTESTED on Windows (argv built + verified)
  EspeakTts     eSpeak on Linux/macOS                                                         - argv built + verified, audio not
Text to speak is ALWAYS passed on stdin, never in the command line, so spoken text can never become a command."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys

PROFILE_GENDER = {"feminine_warm": "Female", "masculine_deep": "Male", "neutral": "NotSet"}
SAPI_SCRIPT = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
               "try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::%s) } catch { }; $s.Rate = %d; $s.Speak([Console]::In.ReadToEnd())")


class StdinSource:
    """Each line is a final utterance; a leading '~' marks an interim (partial) result."""

    def __init__(self, stream):
        self.stream = stream

    def __iter__(self):
        for line in self.stream:
            line = line.rstrip("\r\n")
            if not line.strip():
                continue
            yield (line[1:], False) if line.startswith("~") else (line, True)


class VoskSource:
    def __init__(self, model_path: str, device=None, samplerate: int = 16000):
        self.model_path, self.device, self.samplerate = model_path, device, samplerate

    def __iter__(self):
        try:
            import queue

            import sounddevice as sd
            import vosk
        except ImportError as e:
            raise RuntimeError("Vosk voice input needs: pip install vosk sounddevice (and a Vosk model folder)") from e
        rec = vosk.KaldiRecognizer(vosk.Model(self.model_path), self.samplerate)
        q: "queue.Queue[bytes]" = queue.Queue()
        with sd.RawInputStream(samplerate=self.samplerate, blocksize=8000, device=self.device, dtype="int16", channels=1,
                               callback=lambda data, frames, t, status: q.put(bytes(data))):
            while True:
                if rec.AcceptWaveform(q.get()):
                    yield json.loads(rec.Result()).get("text", ""), True
                else:
                    yield json.loads(rec.PartialResult()).get("partial", ""), False


class NullTts:
    name = "none"

    def speak(self, text: str) -> None:
        pass


class SapiTts:
    name = "sapi"

    def __init__(self, profile: str = "feminine_warm", rate: float = 1.0, runner=subprocess.run):
        self.gender = PROFILE_GENDER.get(profile, "NotSet")
        self.sapi_rate = max(-10, min(10, int(round((rate - 1.0) * 10))))
        self.runner = runner

    def argv(self) -> list[str]:
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI_SCRIPT % (self.gender, self.sapi_rate)]   # constants only

    def speak(self, text: str) -> None:
        self.runner(self.argv(), input=text[:400], text=True, timeout=30, check=False, capture_output=True)


class EspeakTts:
    name = "espeak"

    def __init__(self, binary: str, profile: str = "feminine_warm", rate: float = 1.0, runner=subprocess.run):
        self.binary, self.runner = binary, runner
        self.voice = {"feminine_warm": "en+f3", "masculine_deep": "en+m3"}.get(profile, "en")
        self.wpm = max(80, min(300, int(170 * rate)))

    def argv(self) -> list[str]:
        return [self.binary, "-v", self.voice, "-s", str(self.wpm), "--stdin"]

    def speak(self, text: str) -> None:
        self.runner(self.argv(), input=text[:400], text=True, timeout=30, check=False, capture_output=True)


def make_tts(profile: str = "feminine_warm", rate: float = 1.0, platform: str | None = None, which=shutil.which, runner=subprocess.run):
    platform = platform or sys.platform
    if platform == "win32":
        return SapiTts(profile, rate, runner)
    exe = which("espeak-ng") or which("espeak")
    return EspeakTts(exe, profile, rate, runner) if exe else NullTts()
