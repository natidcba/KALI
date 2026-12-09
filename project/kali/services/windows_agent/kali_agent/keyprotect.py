"""Private-key protection at rest.

  dpapi       Windows DPAPI (CryptProtectData): only the same Windows user on the same PC can decrypt.
              Implemented with ctypes. NOT executed in the Linux build environment - it is exercised by
              tests/test_dpapi_windows.py on a Windows CI runner.
  passphrase  scrypt + AES-256-GCM. Works everywhere; used for PORTABLE mode where the folder moves between PCs.
  none        owner-only file permissions (POSIX) - no cryptographic protection. Development/Linux default.

On-disk format (agent_key.json): {"v":1,"protector":"dpapi|passphrase|none","blob":"<b64url>"}"""
from __future__ import annotations

import json
import os
import sys

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from kali_protocol.crypto import b64u, b64u_decode

ENTROPY = b"KALI-agent-key-v1"  # application-specific entropy (not a secret): another app's DPAPI blob won't decrypt here
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1


class KeyProtectionError(Exception):
    pass


class Protector:
    name = "base"

    def protect(self, data: bytes) -> bytes:  # pragma: no cover
        raise NotImplementedError

    def unprotect(self, blob: bytes) -> bytes:  # pragma: no cover
        raise NotImplementedError


class NoneProtector(Protector):
    name = "none"

    def protect(self, data):
        return data

    def unprotect(self, blob):
        return blob


class PassphraseProtector(Protector):
    name = "passphrase"

    def __init__(self, passphrase: str, n: int = SCRYPT_N):
        if not passphrase or len(passphrase) < 8:
            raise KeyProtectionError("Passphrase must be at least 8 characters.")
        self._pass, self._n = passphrase.encode("utf-8"), n

    def _key(self, salt: bytes, n: int) -> bytes:
        return Scrypt(salt=salt, length=32, n=n, r=SCRYPT_R, p=SCRYPT_P).derive(self._pass)

    def protect(self, data):
        salt, nonce = os.urandom(16), os.urandom(12)
        ct = AESGCM(self._key(salt, self._n)).encrypt(nonce, data, ENTROPY)
        return self._n.to_bytes(4, "big") + salt + nonce + ct

    def unprotect(self, blob):
        if len(blob) < 4 + 16 + 12 + 16:
            raise KeyProtectionError("Key file is truncated or corrupt.")
        n, salt, nonce, ct = int.from_bytes(blob[:4], "big"), blob[4:20], blob[20:32], blob[32:]
        if n < 2**14 or n > 2**20:
            raise KeyProtectionError("Key file has unsupported parameters.")
        try:
            return AESGCM(self._key(salt, n)).decrypt(nonce, ct, ENTROPY)
        except InvalidTag:
            raise KeyProtectionError("Wrong passphrase, or the key file was modified.") from None


class DpapiProtector(Protector):
    name = "dpapi"

    def __init__(self):
        if sys.platform != "win32":
            raise KeyProtectionError("DPAPI is only available on Windows.")

    @staticmethod
    def _api():
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32, kernel32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
        for fn in (crypt32.CryptProtectData, crypt32.CryptUnprotectData):
            fn.restype = wintypes.BOOL
        crypt32.CryptProtectData.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB), ctypes.c_void_p,
                                             ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(DATA_BLOB),
                                               ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        return ctypes, DATA_BLOB, crypt32, kernel32

    def _call(self, protect: bool, data: bytes) -> bytes:
        ctypes, DATA_BLOB, crypt32, kernel32 = self._api()

        def blob(b: bytes):
            buf = ctypes.create_string_buffer(b, len(b))
            return DATA_BLOB(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf  # keep buf alive

        din, k1 = blob(data)
        ent, k2 = blob(ENTROPY)
        out = DATA_BLOB()
        UI_FORBIDDEN = 0x1
        if protect:
            ok = crypt32.CryptProtectData(ctypes.byref(din), "KALI agent key", ctypes.byref(ent), None, None, UI_FORBIDDEN, ctypes.byref(out))
        else:
            ok = crypt32.CryptUnprotectData(ctypes.byref(din), None, ctypes.byref(ent), None, None, UI_FORBIDDEN, ctypes.byref(out))
        if not ok:
            raise KeyProtectionError(f"DPAPI {'protect' if protect else 'unprotect'} failed (Windows error {ctypes.get_last_error()}). "
                                     "The key file may belong to a different Windows user or PC.")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))

    def protect(self, data):
        return self._call(True, data)

    def unprotect(self, blob):
        return self._call(False, blob)


def select_protector(mode: str = "auto", portable: bool = False, passphrase_provider=None) -> Protector:
    """mode: auto | dpapi | passphrase | none.  auto = portable -> passphrase; Windows -> dpapi; else none."""
    if mode == "auto":
        mode = "passphrase" if portable else ("dpapi" if sys.platform == "win32" else "none")
    if mode == "dpapi":
        return DpapiProtector()
    if mode == "passphrase":
        pw = passphrase_provider() if passphrase_provider else os.environ.get("KALI_KEY_PASSPHRASE")
        if not pw:
            raise KeyProtectionError("A passphrase is required: set KALI_KEY_PASSPHRASE or run interactively.")
        return PassphraseProtector(pw)
    if mode == "none":
        return NoneProtector()
    raise KeyProtectionError(f"Unknown key protector {mode!r}.")


def pack(protector: Protector, pem: bytes) -> bytes:
    return json.dumps({"v": 1, "protector": protector.name, "blob": b64u(protector.protect(pem))}).encode()


def unpack(raw: bytes, protector: Protector) -> bytes:
    try:
        doc = json.loads(raw)
        name, blob = doc["protector"], b64u_decode(doc["blob"], 100_000)
    except (ValueError, KeyError, TypeError):
        raise KeyProtectionError("Key file is corrupt.") from None
    if name != protector.name:
        raise KeyProtectionError(f"The key is protected with '{name}' but '{protector.name}' was selected. "
                                 f"Use --key-protector {name} (a key cannot be silently re-protected without unlocking it).")
    return protector.unprotect(blob)
