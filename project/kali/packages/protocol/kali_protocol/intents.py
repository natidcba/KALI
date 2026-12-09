"""Deterministic intent routing shared by the control plane (phone commands) and the PC agent (local voice mode).
Turns one sentence into validated tool PROPOSALS using only the typed tool registry. It never executes anything."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .tools import REGISTRY
from .validation import ValidationError

CATEGORIES = {"pdf": "pdf", "pdfs": "pdf", "word": "document", "docx": "document", "document": "document", "documents": "document",
              "spreadsheet": "spreadsheet", "excel": "spreadsheet", "xlsx": "spreadsheet", "presentation": "presentation", "slides": "presentation",
              "pptx": "presentation", "photo": "image", "photos": "image", "image": "image", "images": "image", "picture": "image", "video": "video", "music": "audio"}




@dataclass
class Proposal:
    tool: str
    args: dict
    risk: str
    permission: str
    requires_confirmation: bool
    summary: str


@dataclass
class Plan:
    reply: str
    proposals: list[Proposal] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    source: str = "deterministic"
    ai_available: bool = False
    notice: str | None = None
    executed: bool = False  # a plan is never an execution; success is reported only from signed tool results

    def to_dict(self) -> dict:
        return asdict(self)



def build_proposal(tool_name, args, granted: set[str] | None) -> tuple[Proposal | None, dict | None]:
    spec = REGISTRY.get(tool_name) if isinstance(tool_name, str) else None
    if spec is None:
        return None, {"tool": str(tool_name)[:64], "reason": "unknown_tool"}
    if not isinstance(args, dict):
        return None, {"tool": spec.name, "reason": "invalid_arguments"}
    try:
        spec.validate_args(args)
    except ValidationError as e:
        return None, {"tool": spec.name, "reason": "invalid_arguments", "detail": str(e)[:120]}
    if granted is not None and spec.permission not in granted:
        return None, {"tool": spec.name, "reason": "permission_not_granted"}
    # risk / confirmation come from the registry ONLY; any such fields in the model output are ignored
    return Proposal(spec.name, args, spec.risk, spec.permission, spec.requires_confirmation, spec.description), None



# ------------------------------------------------------------------ deterministic fallback
_URL = re.compile(r"^(?:open|go to|visit)\s+(?:url\s+)?(https?://\S+)$", re.I)
_FIND = re.compile(r"^(?:find|search(?:\s+for)?|look\s+for|where(?:'s| is))\s+(?:my\s+|the\s+|me\s+)?(?P<rest>.+)$", re.I)
_PROV = {"spotify": "spotify", "youtube music": "youtube_music", "yt music": "youtube_music", "ytmusic": "youtube_music", "youtube": "youtube", "yt": "youtube"}
_MEDIA = re.compile(r"^(?:please\s+)?(?:open|play|put\s+on|search(?:\s+for)?|find|show(?:\s+me)?)\s+(?P<q>.+?)\s+(?:in|on|with|using|from)\s+(?P<prov>spotify|youtube\s+music|yt\s*music|youtube|yt)$", re.I)
_OPENFILE = re.compile(r"^(?:please\s+)?(?:open|show(?:\s+me)?|pull\s+up|bring\s+up)\s+(?:my\s+|the\s+)?(?P<rest>.+?\s+(?:files?|pdfs?|documents?|docs?|spreadsheets?|presentations?|slides|photos?|images?|pictures?|videos?)|(?:latest|newest|last)\s+.+)$", re.I)
_OPEN = re.compile(r"^(?:open|launch|start)\s+(?P<app>[a-z0-9][a-z0-9 ._-]{0,40})$", re.I)


def deterministic_plan(text: str, granted: set[str] | None = None) -> Plan:
    t = (text or "").strip().strip("?!. ")
    proposals, rejected, reply = [], [], ""

    def add(tool, args):
        p, r = build_proposal(tool, args, granted)
        (proposals.append(p) if p else rejected.append(r))

    if re.fullmatch(r"(help|what can you do|commands)", t, re.I):
        reply = ("I can: show this PC's status ('status'), open an allowlisted app ('open vscode'), open a link ('open https://…'), "
                 "find files in folders you approved ('find my latest chemistry pdf'), and list approved folders ('list folders').")
    elif re.fullmatch(r"(?:system\s+)?(?:status|summary)|(?:how(?:'s| is) my pc.*)", t, re.I):
        add("device.get_status", {}); reply = "I'll check this PC's status."
    elif re.fullmatch(r"list\s+(?:my\s+)?(?:approved\s+)?(?:folders|roots)", t, re.I):
        add("files.list_roots", {}); reply = "Here are the folders you approved."
    elif _MEDIA.match(t):
        m = _MEDIA.match(t)
        add("media.open_in_app", {"provider": _PROV[re.sub(r"\s+", " ", m.group("prov").lower())], "query": m.group("q").strip()[:120]})
        reply = f"I'll open {m.group('prov')} at \"{m.group('q').strip()}\"."
    elif _URL.match(t):
        add("device.open_url", {"url": _URL.match(t).group(1)}); reply = "I'll open that link on the PC."
    elif _OPENFILE.match(t) and not _URL.match(t):
        rest = _OPENFILE.match(t).group("rest")
        words = rest.split()
        newest = bool(re.search(r"\b(latest|newest|recent|last)\b", rest, re.I))
        category = next((CATEGORIES[w.lower().rstrip("s") if w.lower().rstrip("s") in CATEGORIES else w.lower()] for w in words if w.lower() in CATEGORIES or w.lower().rstrip("s") in CATEGORIES), None)
        stop = {"latest", "newest", "recent", "last", "file", "files", "my", "the", "a", "doc", "docs"}
        q = " ".join(w for w in words if w.lower() not in stop and w.lower() not in CATEGORIES and w.lower().rstrip("s") not in CATEGORIES)
        args = {"query": (q or rest)[:200], "sort": "newest" if newest else "relevance"}
        if category:
            args["category"] = category
        add("files.find_and_open", args); reply = "I'll find that and open it."
    elif _FIND.match(t):
        rest = _FIND.match(t).group("rest")
        words = rest.split()
        newest = bool(re.search(r"\b(latest|newest|recent|last)\b", rest, re.I))
        category = next((CATEGORIES[w.lower()] for w in words if w.lower() in CATEGORIES), None)
        q = " ".join(w for w in words if w.lower() not in CATEGORIES and w.lower() not in {"latest", "newest", "recent", "last", "files", "file", "my", "the", "a"})
        args = {"limit": 10, "sort": "newest" if newest else "relevance"}
        if q:
            args["query"] = q[:200]
        if category:
            args["category"] = category
        add("files.search", args); reply = "I'll search your approved folders."
    elif re.match(r"^organi[sz]e\b", t, re.I):
        reply = ("To organise a folder I need to know which approved folder. Open the Files tab, pick a folder and choose 'Preview organisation'. "
                 "Nothing will move until you review and confirm.")
    elif _OPEN.match(t):
        app = re.sub(r"[ ._]+", "", _OPEN.match(t).group("app").lower())
        add("device.open_application", {"app_id": app}); reply = f"I'll try to start '{app}' if it's on this PC's allowlist."
    else:
        reply = "I couldn't match that to a supported action. Say 'help' to see what I can do."
    return Plan(reply, proposals, rejected, "deterministic")


