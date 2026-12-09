from __future__ import annotations

import contextvars
import subprocess
import sys
import threading
import webbrowser
from dataclasses import dataclass, field
from typing import Callable

from .. import __version__
from ..file_index.indexer import Indexer
from ..store import AgentStore


class ToolError(Exception):
    """rejected=True means a policy refusal (unauthorised path, disallowed scheme...), not a runtime failure."""

    def __init__(self, code: str, message: str, rejected: bool = False, details=None):
        super().__init__(message)
        self.code, self.message, self.rejected, self.details = code, message, rejected, details


def default_launcher(path: str) -> None:
    # POSIX: new session. Windows: new process group so Ctrl+C in the agent console doesn't kill launched programs.
    kwargs = {"start_new_session": True} if sys.platform != "win32" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    subprocess.Popen([path], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kwargs)


def default_file_opener(path: str) -> None:
    import os
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]  # default association; extension allowlist enforced by caller
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "--", path], shell=False)
    else:
        subprocess.Popen(["xdg-open", path], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def default_uri_opener(uri: str) -> bool:
    """Open a registered-protocol URI (e.g. spotify:...) with its handler app. Returns False if no handler is available."""
    import os
    try:
        if sys.platform == "win32":
            os.startfile(uri)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.run(["open", "--", uri], check=True, timeout=10)
        else:
            subprocess.run(["xdg-open", uri], check=True, timeout=10, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


@dataclass
class ToolContext:
    store: AgentStore
    indexer: Indexer
    version: str = __version__
    launcher: Callable[[str], None] = default_launcher
    url_opener: Callable[[str], object] = webbrowser.open
    file_opener: Callable[[str], None] = default_file_opener
    uri_opener: Callable[[str], bool] = default_uri_opener
    org_lock: threading.Lock = field(default_factory=threading.Lock)
    caller: contextvars.ContextVar = field(default_factory=lambda: contextvars.ContextVar('kali_caller', default=None))   # phone id of the current command (None = local owner)
