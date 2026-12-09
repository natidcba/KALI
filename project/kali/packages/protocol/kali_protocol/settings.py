"""User-customisable settings shared by the server (validation) and every client (rendering)."""
from __future__ import annotations

import copy

VOICE_PRESETS = {  # client applies these to the device's text-to-speech; actual timbre depends on the voices installed
    "feminine_warm": {"rate": 0.92, "pitch": 1.12, "volume": 1.0},     # softer, slower, slightly higher: warm / sultry delivery
    "masculine_deep": {"rate": 0.95, "pitch": 0.78, "volume": 1.0},    # lower pitch, steady pace
    "neutral": {"rate": 1.0, "pitch": 1.0, "volume": 1.0},
}
DEFAULTS = {
    "assistant_name": "KALI",
    "accent_color": "#D4AF37",   # gold; the interface background stays black, the accent is what you customise
    "voice": {"profile": "feminine_warm", "voice_name": None, **VOICE_PRESETS["feminine_warm"]},
    "wake_enabled": False,
    "memory_enabled": True,
    "save_history": True,
    "power_on": True,            # master switch: when False every client is refused (server-enforced) and live sessions are ended
    "auto_run_low_risk": True,    # single-voice-command mode: low-risk proposals run immediately; medium/high always ask
}
_NAME = r"[^\x00-\x1f\x7f<>&\"`\\]{1,24}"
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "assistant_name": {"type": "string", "minLength": 1, "maxLength": 24, "pattern": _NAME},
        "accent_color": {"type": "string", "pattern": r"#[0-9a-fA-F]{6}"},
        "voice": {"type": "object", "additionalProperties": False, "properties": {
            "profile": {"enum": sorted(VOICE_PRESETS)},
            "voice_name": {"type": ["string", "null"], "maxLength": 100, "pattern": r"[^\x00-\x1f\x7f]*"},
            "rate": {"type": "number", "minimum": 0.5, "maximum": 1.5},
            "pitch": {"type": "number", "minimum": 0.5, "maximum": 1.5},
            "volume": {"type": "number", "minimum": 0, "maximum": 1}}},
        "wake_enabled": {"type": "boolean"}, "memory_enabled": {"type": "boolean"}, "save_history": {"type": "boolean"},
        "auto_run_low_risk": {"type": "boolean"}, "power_on": {"type": "boolean"},
    },
}


def defaults() -> dict:
    return copy.deepcopy(DEFAULTS)


def merge(current: dict, patch: dict) -> dict:
    """Apply a validated patch. Choosing a voice profile without explicit rate/pitch/volume applies that profile's preset."""
    out = copy.deepcopy(current)
    for k, v in patch.items():
        if k == "voice":
            voice = dict(out["voice"])
            if "profile" in v and v["profile"] != voice["profile"]:
                voice.update(VOICE_PRESETS[v["profile"]])
            voice.update(v)
            out["voice"] = voice
        elif k == "assistant_name":
            out[k] = v.strip()
        else:
            out[k] = v
    return out


def wake_phrases(name: str) -> dict:
    n = " ".join(name.lower().split())
    return {"wake_phrase": f"hey {n}", "sleep_phrase": f"bye {n}"}
