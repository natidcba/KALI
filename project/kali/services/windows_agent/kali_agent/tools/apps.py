"""Application launching is limited to an owner-maintained allowlist. Remote callers can only pass an allowlist id."""
from __future__ import annotations

import os
import re
import sys

from .context import ToolError

APP_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
BLOCKED_BASENAMES = {
    "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe", "wscript.exe", "cscript.exe", "mshta.exe", "rundll32.exe",
    "regsvr32.exe", "msiexec.exe", "wsl.exe", "bash", "sh", "zsh", "dash", "fish", "python", "python3", "python.exe", "pythonw.exe",
    "node", "node.exe", "perl", "ruby", "reg.exe", "schtasks.exe", "sc.exe", "net.exe", "bitsadmin.exe", "certutil.exe", "xterm", "env",
}
CANDIDATES = {
    "win32": {
        "notepad": ("Notepad", [r"C:\Windows\System32\notepad.exe"]),
        "calculator": ("Calculator", [r"C:\Windows\System32\calc.exe"]),
        "chrome": ("Google Chrome", [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]),
        "edge": ("Microsoft Edge", [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]),
        "vscode": ("Visual Studio Code", [os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"), r"C:\Program Files\Microsoft VS Code\Code.exe"]),
        "explorer": ("File Explorer", [r"C:\Windows\explorer.exe"]),
    },
    "linux": {"firefox": ("Firefox", ["/usr/bin/firefox"]), "gedit": ("gedit", ["/usr/bin/gedit"]), "vscode": ("VS Code", ["/usr/bin/code"])},
}


def add_app(store, app_id: str, label: str, path: str) -> None:
    """Owner-only (local CLI/UI). Never reachable from a remote command."""
    if not APP_ID.match(app_id or ""):
        raise ToolError("invalid_app_id", "app id must be lowercase letters/digits/._- (max 64).")
    if not label or len(label) > 64 or any(ord(c) < 32 for c in label):
        raise ToolError("invalid_label", "label must be 1-64 printable characters.")
    if not os.path.isabs(path) or "\x00" in path or not os.path.isfile(path):
        raise ToolError("invalid_path", "path must be an absolute path to an existing file.")
    real = os.path.realpath(path)
    if os.path.basename(real).lower() in BLOCKED_BASENAMES or os.path.basename(path).lower() in BLOCKED_BASENAMES:
        raise ToolError("blocked_program", "Shells and script interpreters cannot be allowlisted.")
    if sys.platform != "win32" and not os.access(real, os.X_OK):
        raise ToolError("not_executable", "File is not executable.")
    store.execute("INSERT INTO apps(app_id,label,path) VALUES(?,?,?) ON CONFLICT(app_id) DO UPDATE SET label=excluded.label, path=excluded.path",
                  (app_id, label, real))
    store.audit("app.allowlisted", {"app_id": app_id})


def discover() -> list[dict]:
    out = []
    for app_id, (label, paths) in CANDIDATES.get("win32" if sys.platform == "win32" else "linux", {}).items():
        for p in paths:
            if os.path.isfile(p):
                out.append({"app_id": app_id, "label": label, "path": p})
                break
    return out


def list_applications(ctx, args: dict) -> dict:
    return {"applications": [{"app_id": r["app_id"], "label": r["label"]} for r in ctx.store.all("SELECT app_id,label FROM apps ORDER BY label")]}


def open_application(ctx, args: dict) -> dict:
    row = ctx.store.one("SELECT * FROM apps WHERE app_id=?", (args["app_id"],))
    if row is None:
        raise ToolError("app_not_allowlisted", "That application is not on this PC's allowlist.", rejected=True)
    if not os.path.isfile(row["path"]):
        raise ToolError("app_missing", "The allowlisted program no longer exists at its recorded location.")
    if os.path.basename(row["path"]).lower() in BLOCKED_BASENAMES:
        raise ToolError("blocked_program", "Shells and script interpreters cannot be launched.", rejected=True)
    try:
        ctx.launcher(row["path"])
    except OSError as e:
        raise ToolError("launch_failed", f"Could not start the program: {e.strerror or 'OS error'}") from None
    return {"started": row["app_id"], "label": row["label"], "note": "Process started; KALI cannot confirm a window appeared."}
