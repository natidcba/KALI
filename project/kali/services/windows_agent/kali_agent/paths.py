"""PathGuard: every file the agent touches must resolve (after symlink/junction resolution) inside an approved root."""
from __future__ import annotations

import fnmatch
import os
import re

WIN = os.name == "nt"

EXCLUDED_DIR_NAMES = {
    # system / application data / profiles
    "appdata", "$recycle.bin", "system volume information", "windows", "program files", "program files (x86)", "programdata",
    "library", ".cache", ".config", ".local", ".mozilla", ".var", ".thunderbird", "snap",
    # credential stores
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".gcloud", ".password-store",
    # noise / tooling
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv",
}
# Subset that also blocks approving a folder as a root (kept small to avoid rejecting ordinary project folders).
ROOT_BLOCKED_COMPONENTS = {"appdata", "$recycle.bin", "system volume information", ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker",
                           ".gcloud", ".password-store", ".mozilla", ".thunderbird", ".config"}
EXCLUDED_FILE_PATTERNS = [
    "*.pem", "*.key", "*.pfx", "*.p12", "*.ppk", "*.kdbx", "*.keystore", "*.jks", "id_rsa*", "id_ed25519*", "id_ecdsa*", ".env", ".env.*",
    "credentials*", "*.pgpass", ".netrc", "ntuser.dat*", "*.ovpn", "wallet.dat", "*.gpg",
]
BLOCKED_ROOT_PREFIXES_POSIX = ["/etc", "/proc", "/sys", "/dev", "/boot", "/bin", "/sbin", "/usr", "/lib", "/lib64", "/var", "/run", "/root", "/snap"]
_RESERVED = {"con", "prn", "aux", "nul", *{f"com{i}" for i in range(1, 10)}, *{f"lpt{i}" for i in range(1, 10)}}


class PathError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _real(p: str) -> str:
    return os.path.normcase(os.path.realpath(p))


def is_within(child: str, parent: str) -> bool:
    child, parent = os.path.normcase(child), os.path.normcase(parent)
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:
        return False


def is_link_like(path: str) -> bool:
    return os.path.islink(path) or (hasattr(os.path, "isjunction") and os.path.isjunction(path))


def is_hidden_or_system(path: str, name: str) -> bool:
    if name.startswith("."):
        return True
    if WIN:
        try:
            attrs = os.stat(path).st_file_attributes  # type: ignore[attr-defined]
            return bool(attrs & 0x2 or attrs & 0x4)  # HIDDEN | SYSTEM
        except (OSError, AttributeError):
            return False
    return False


def is_cloud_placeholder(path: str) -> bool:
    """OneDrive/Dropbox 'online-only' files: reading them would silently download them, so we never open them for indexing."""
    if not WIN:
        return False
    try:
        attrs = os.stat(path).st_file_attributes  # type: ignore[attr-defined]
    except (OSError, AttributeError):
        return False
    OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS = 0x1000, 0x40000, 0x400000
    return bool(attrs & (OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS))


def excluded_file_name(name: str) -> bool:
    low = name.lower()
    return any(fnmatch.fnmatch(low, pat) for pat in EXCLUDED_FILE_PATTERNS)


def validate_relative(rel: str) -> list[str]:
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        raise PathError("invalid_path", "Path is empty or contains NUL.")
    norm = rel.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or norm.startswith("//"):
        raise PathError("invalid_path", "Absolute paths are not accepted.")
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if not parts:
        raise PathError("invalid_path", "Empty path.")
    for p in parts:
        if p == "..":
            raise PathError("path_traversal", "'..' is not allowed.")
        if WIN:
            if ":" in p or p.endswith((".", " ")) or p.split(".")[0].lower() in _RESERVED:
                raise PathError("invalid_path", "Invalid Windows path component.")
    return parts


def resolve_in_root(root_path: str, rel: str) -> str:
    """Return the real path of rel inside root_path; raise PathError if it escapes (traversal or symlink)."""
    parts = validate_relative(rel)
    real_root = os.path.realpath(root_path)
    real = os.path.realpath(os.path.join(real_root, *parts))
    if not is_within(real, real_root) or os.path.normcase(real) == os.path.normcase(real_root):
        raise PathError("outside_approved_root", "Path resolves outside the approved folder.")
    return real


def validate_new_root(path: str) -> str:
    """Return canonical real path if acceptable as an approved root; otherwise raise PathError."""
    if not isinstance(path, str) or "\x00" in path or not path.strip():
        raise PathError("invalid_path", "Invalid folder path.")
    real = os.path.realpath(os.path.abspath(path))
    if not os.path.isdir(real):
        raise PathError("not_a_directory", "Folder does not exist.")
    if os.path.dirname(real) == real:
        raise PathError("root_too_broad", "A whole drive/filesystem root cannot be approved.")
    low = os.path.normcase(real)
    if WIN:
        for var in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA"):
            v = os.environ.get(var)
            if v and is_within(low, os.path.normcase(os.path.realpath(v))):
                raise PathError("blocked_location", f"{var} locations cannot be approved.")
    else:
        for pre in BLOCKED_ROOT_PREFIXES_POSIX:
            if is_within(low, pre) and not low.startswith("/var/folders") and not low.startswith(("/tmp", "/var/tmp")):
                raise PathError("blocked_location", "System locations cannot be approved.")
    for comp in re.split(r"[\\/]", low):
        if comp in ROOT_BLOCKED_COMPONENTS:
            raise PathError("blocked_location", f"'{comp}' folders (system/credential/app data) cannot be approved.")
    return real
