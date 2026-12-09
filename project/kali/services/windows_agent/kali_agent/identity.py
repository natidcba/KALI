"""Agent device key, protected at rest (see keyprotect.py). Never written in plaintext when a protector is configured."""
from __future__ import annotations

import os
import sys

from kali_protocol.crypto import KeyPair

from . import keyprotect
from .keyprotect import KeyProtectionError, Protector

KEY_FILE, LEGACY_PEM = "agent_key.json", "agent_key.pem"


def portable_data_dir() -> str:
    """Portable mode: everything lives in KALI-Data next to the program (the .exe when frozen, else the working directory)."""
    base = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.getcwd()
    return os.path.join(base, "KALI-Data")


def default_data_dir(portable: bool = False) -> str:
    if portable or os.environ.get("KALI_PORTABLE") == "1":
        return portable_data_dir()
    if os.environ.get("KALI_AGENT_DATA_DIR"):
        return os.environ["KALI_AGENT_DATA_DIR"]
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "KALI", "agent")


def _write_private(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)  # atomic: a crash never leaves a half-written key


def _shred(path: str) -> None:
    """Best-effort removal of a legacy plaintext key (overwrite then delete; SSD wear-levelling may retain remnants)."""
    try:
        size = os.path.getsize(path)
        with open(path, "r+b") as f:
            f.write(os.urandom(size))
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    try:
        os.remove(path)
    except OSError:
        pass


def load_or_create_key(data_dir: str, protector: Protector | None = None) -> KeyPair:
    os.makedirs(data_dir, exist_ok=True)
    protector = protector or keyprotect.select_protector("auto")
    path, legacy = os.path.join(data_dir, KEY_FILE), os.path.join(data_dir, LEGACY_PEM)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return KeyPair.from_pem(keyprotect.unpack(f.read(), protector))
    if os.path.exists(legacy):  # v0.1 plaintext key: migrate, verify it round-trips, only then destroy the plaintext
        with open(legacy, "rb") as f:
            pem = f.read()
        kp = KeyPair.from_pem(pem)
        _write_private(path, keyprotect.pack(protector, pem))
        try:
            with open(path, "rb") as f:
                ok = KeyPair.from_pem(keyprotect.unpack(f.read(), protector)).public_b64 == kp.public_b64
        except Exception:  # any failure to read the new file back means it can't be trusted
            ok = False
        if not ok:
            os.remove(path)  # a bad key file must never shadow the intact legacy key
            raise KeyProtectionError("Migration verification failed; the original key was left untouched.")
        _shred(legacy)
        return kp
    kp = KeyPair.generate()
    _write_private(path, keyprotect.pack(protector, kp.to_pem()))
    return kp
