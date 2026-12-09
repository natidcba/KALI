"""Secret redaction for audit records and logs."""
from __future__ import annotations

import re
from typing import Any


_SECRET_KEY = re.compile(
    r"(token|secret|password|passwd|private|signature|^sig$|authorization|cookie|api_?key|pepper|pairing_code|^code$|otp)", re.I
)
_VALUE_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED]"),
    (re.compile(r"(code=)[A-Za-z0-9-]{8,12}", re.I), r"\1[REDACTED]"),
    (re.compile(r"[A-Za-z0-9_-]{40,}"), "[REDACTED]"),
]


def redact(value: Any, _depth: int = 0) -> Any:
    if _depth > 6:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if _SECRET_KEY.search(str(k)) else redact(v, _depth + 1)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, _depth + 1) for v in value]
    if isinstance(value, str):
        for pat, repl in _VALUE_PATTERNS:
            value = pat.sub(repl, value)
        return value[:500]
    return value
