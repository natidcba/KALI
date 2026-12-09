"""Ed25519 device keys and request signing. No bearer tokens: every request is signed by a device key."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

_B64U = re.compile(r"^[A-Za-z0-9_-]*$")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64u_decode(text: str, max_len: int = 4096) -> bytes:
    if not isinstance(text, str) or len(text) > max_len or not _B64U.match(text):
        raise ValueError("invalid base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def new_nonce() -> str:
    return secrets.token_urlsafe(16)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj: Any) -> bytes:
    """Deterministic JSON used for signing (sorted keys, no whitespace, ASCII only)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


class KeyPair:
    def __init__(self, private: Ed25519PrivateKey):
        self._private = private

    @classmethod
    def generate(cls) -> "KeyPair":
        return cls(Ed25519PrivateKey.generate())

    @classmethod
    def from_seed(cls, seed: bytes) -> "KeyPair":
        """Deterministic key from a 32-byte seed (test vectors only; real keys come from generate())."""
        return cls(Ed25519PrivateKey.from_private_bytes(seed))

    @classmethod
    def from_pem(cls, pem: bytes) -> "KeyPair":
        key = serialization.load_pem_private_key(pem, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("not an Ed25519 key")
        return cls(key)

    def to_pem(self) -> bytes:
        return self._private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

    @property
    def public_b64(self) -> str:
        raw = self._private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        return b64u(raw)

    def sign(self, message: bytes) -> str:
        return b64u(self._private.sign(message))


def verify(public_b64: str, message: bytes, signature_b64: str) -> bool:
    try:
        pub = Ed25519PublicKey.from_public_bytes(b64u_decode(public_b64, 64))
        pub.verify(b64u_decode(signature_b64, 256), message)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def valid_public_key(public_b64: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(b64u_decode(public_b64, 64))
        return True
    except (ValueError, TypeError):
        return False


def fingerprint(public_b64: str) -> str:
    """Human-comparable fingerprint shown on BOTH devices during pairing."""
    digest = hashlib.sha256(b64u_decode(public_b64, 64)).hexdigest()[:20].upper()
    return "-".join(digest[i : i + 4] for i in range(0, 20, 4))


def request_signing_string(method: str, target: str, device_id: str, ts: int, nonce: str, body: bytes) -> bytes:
    return "\n".join(
        ["KALI1", method.upper(), target, device_id, str(int(ts)), nonce, sha256_hex(body)]
    ).encode("utf-8")


def pairing_pop_message(code_norm: str, name: str, public_b64: str) -> bytes:
    """Proof-of-possession: the phone signs the code it was given with the key it is registering."""
    return "\n".join(["KALI-PAIR1", code_norm, name, public_b64]).encode("utf-8")
