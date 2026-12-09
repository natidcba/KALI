"""Model providers. The model is UNTRUSTED: providers only return text; nothing here can execute anything."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request


class ProviderUnavailable(Exception):
    pass


class Provider:
    name = "base"

    def complete(self, messages: list[dict]) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class MockProvider(Provider):
    """Deterministic provider for tests: returns scripted replies in order (or via a callable)."""
    name = "mock"

    def __init__(self, script):
        self.script, self.calls = script, []

    def complete(self, messages):
        self.calls.append(messages)
        if callable(self.script):
            return self.script(messages)
        if not self.script:
            raise ProviderUnavailable("mock provider has no more scripted replies")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, endpoint: str = "http://127.0.0.1:11434", model: str = "llama3.2:3b", timeout: float = 60.0):
        u = urllib.parse.urlsplit(endpoint)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError("Ollama endpoint must be an http(s) URL")
        self.endpoint, self.model, self.timeout = endpoint.rstrip("/"), model, timeout

    def complete(self, messages):
        body = json.dumps({"model": self.model, "messages": messages, "stream": False, "format": "json", "options": {"temperature": 0.1}}).encode()
        req = urllib.request.Request(self.endpoint + "/api/chat", data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read(2_000_000))
            content = data["message"]["content"]
            if not isinstance(content, str):
                raise TypeError
            return content
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            raise ProviderUnavailable(f"cannot reach Ollama at {self.endpoint}: {type(e).__name__}") from None
        except (ValueError, KeyError, TypeError):
            raise ProviderUnavailable("Ollama returned an unexpected response") from None
