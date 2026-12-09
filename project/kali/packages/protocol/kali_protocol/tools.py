"""Typed tool registry shared by control plane, agent and AI planner. The LLM can only name tools listed here."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .validation import validate

PERMISSIONS = frozenset(
    {"device.status", "apps.launch", "web.open", "media.open", "files.read", "files.open", "files.organize", "files.transfer"}
)
RISKS = ("low", "medium", "high")
_ID = r"[a-z0-9][a-z0-9._-]{0,63}"
_DATE = r"\d{4}-\d{2}-\d{2}"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    version: int
    description: str
    input_schema: dict
    permission: str
    risk: str
    timeout_s: int
    requires_confirmation: bool
    audit_event: str
    target: str = "pc"

    def validate_args(self, args: Any) -> None:
        validate(args, self.input_schema)


def _obj(props: dict | None = None, required: list | None = None) -> dict:
    return {"type": "object", "properties": props or {}, "required": required or [], "additionalProperties": False}


def _spec(name, desc, schema, perm, risk="low", timeout=10, confirm=False) -> ToolSpec:
    assert perm in PERMISSIONS and risk in RISKS
    return ToolSpec(name, 1, desc, schema, perm, risk, timeout, confirm, "tool." + name)


_TOOLS = [
    _spec("device.get_status", "Summarise this PC (OS, CPU, memory, disk, uptime).", _obj(), "device.status"),
    _spec("device.list_applications", "List applications the owner allowlisted for launching.", _obj(), "apps.launch"),
    _spec(
        "device.open_application",
        "Launch an allowlisted application by its allowlist id.",
        _obj({"app_id": {"type": "string", "pattern": _ID}}, ["app_id"]),
        "apps.launch",
    ),
    _spec(
        "device.open_url",
        "Open an http(s) URL in the default browser.",
        _obj({"url": {"type": "string", "minLength": 8, "maxLength": 2048}}, ["url"]),
        "web.open",
    ),
    _spec(
        "media.open_in_app",
        "Open a music/video service at a search for a song, artist or video (e.g. 'Blinding Lights' in Spotify). Opens the results; "
        "it does not press play.",
        _obj({"provider": {"type": "string", "enum": ["spotify", "youtube", "youtube_music"]},
              "query": {"type": "string", "minLength": 1, "maxLength": 120}}, ["provider", "query"]),
        "media.open",
    ),
    _spec(
        "files.find_and_open",
        "Search the approved folders and open the best match in one step (safe document/media types only).",
        _obj({"query": {"type": "string", "minLength": 1, "maxLength": 200},
              "category": {"type": "string", "enum": ["document", "spreadsheet", "presentation", "pdf", "text", "image", "audio", "video"]},
              "extension": {"type": "string", "pattern": r"[A-Za-z0-9]{1,10}"},
              "sort": {"type": "string", "enum": ["relevance", "newest", "oldest"]}}, ["query"]),
        "files.open",
        timeout=20,
    ),
    _spec("files.download_info", "Describe an indexed file for download: size, SHA-256 and chunk count.",
          _obj({"file_id": {"type": "integer", "minimum": 1}}, ["file_id"]), "files.transfer", timeout=60),
    _spec("files.download_chunk", "Read one chunk of an indexed file (the version from download_info must still match).",
          _obj({"file_id": {"type": "integer", "minimum": 1}, "version": {"type": "string", "pattern": r"\d{1,16}:\d{1,24}"},
                "index": {"type": "integer", "minimum": 0, "maximum": 1000}}, ["file_id", "version", "index"]), "files.transfer", timeout=20),
    _spec("files.upload_begin", "Start receiving a file from the phone into the 'KALI Inbox' folder of an approved root. Needs confirmation.",
          _obj({"root_id": {"type": "integer", "minimum": 1}, "name": {"type": "string", "minLength": 1, "maxLength": 255},
                "size": {"type": "integer", "minimum": 1, "maximum": 26214400}, "sha256": {"type": "string", "pattern": r"[a-f0-9]{64}"}},
               ["root_id", "name", "size", "sha256"]), "files.transfer", risk="medium", timeout=15, confirm=True),
    _spec("files.upload_chunk", "Send the next chunk (base64) of a confirmed upload.",
          _obj({"upload_id": {"type": "string", "pattern": r"[a-f0-9]{32}"}, "index": {"type": "integer", "minimum": 0, "maximum": 1000},
                "data": {"type": "string", "minLength": 1, "maxLength": 140000}}, ["upload_id", "index", "data"]), "files.transfer", timeout=20),
    _spec("files.upload_finish", "Finish an upload: verifies size and SHA-256, then places the file (never overwriting).",
          _obj({"upload_id": {"type": "string", "pattern": r"[a-f0-9]{32}"}}, ["upload_id"]), "files.transfer", timeout=60),
    _spec("files.upload_cancel", "Abort an upload and delete what was received.",
          _obj({"upload_id": {"type": "string", "pattern": r"[a-f0-9]{32}"}}, ["upload_id"]), "files.transfer"),
    _spec("files.list_roots", "List folders the owner approved for KALI.", _obj(), "files.read"),
    _spec(
        "files.search",
        "Search the index of approved folders by name, type, date or extracted text.",
        _obj(
            {
                "query": {"type": "string", "maxLength": 200},
                "extension": {"type": "string", "pattern": r"[A-Za-z0-9]{1,10}"},
                "category": {
                    "type": "string",
                    "enum": ["document", "spreadsheet", "presentation", "pdf", "text", "image", "audio", "video", "archive", "other"],
                },
                "modified_after": {"type": "string", "pattern": _DATE},
                "modified_before": {"type": "string", "pattern": _DATE},
                "sort": {"type": "string", "enum": ["relevance", "newest", "oldest", "name"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            }
        ),
        "files.read",
        timeout=15,
    ),
    _spec(
        "files.preview",
        "Show metadata and a short extracted-text excerpt of an indexed file.",
        _obj({"file_id": {"type": "integer", "minimum": 1}}, ["file_id"]),
        "files.read",
    ),
    _spec(
        "files.open",
        "Open an indexed file with the PC's default application (safe document/media types only).",
        _obj({"file_id": {"type": "integer", "minimum": 1}}, ["file_id"]),
        "files.open",
    ),
    _spec(
        "files.plan_organization",
        "Create a dry-run proposal for organising an approved folder. Moves nothing.",
        _obj(
            {
                "root_id": {"type": "integer", "minimum": 1},
                "scheme": {"type": "string", "enum": ["by_type", "by_date", "by_type_and_date"]},
            },
            ["root_id", "scheme"],
        ),
        "files.organize",
        timeout=30,
    ),
    _spec(
        "files.apply_organization",
        "Apply a previously previewed organisation plan (moves files; never deletes or overwrites).",
        _obj({"plan_id": {"type": "string", "pattern": r"[a-f0-9]{32}"}}, ["plan_id"]),
        "files.organize",
        risk="medium",
        timeout=120,
        confirm=True,
    ),
    _spec(
        "files.undo_organization",
        "Undo an applied organisation operation using its manifest.",
        _obj({"operation_id": {"type": "string", "pattern": r"[a-f0-9]{32}"}}, ["operation_id"]),
        "files.organize",
        risk="medium",
        timeout=120,
        confirm=True,
    ),
]

REGISTRY: dict[str, ToolSpec] = {t.name: t for t in _TOOLS}


def get_tool(name: str) -> ToolSpec | None:
    return REGISTRY.get(name) if isinstance(name, str) else None
