from __future__ import annotations

import os
import socket

from .. import paths as P
from ..file_index.indexer import IndexError_
from .context import ToolError

OPEN_ALLOWED = {
    "pdf", "txt", "md", "csv", "rtf", "docx", "xlsx", "pptx", "odt", "ods", "odp",
    "png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff", "heic",
    "mp3", "wav", "flac", "m4a", "ogg", "aac", "mp4", "mkv", "avi", "mov", "webm", "wmv",
}  # executables, scripts, shortcuts, macro-enabled Office files and SVG/HTML are deliberately absent


def device_identity(ctx) -> dict:
    """Which PC produced a result. Results are also signed by this agent's key, so a phone can't mix PCs up."""
    return {"id": ctx.store.get_setting("device_id"), "name": ctx.store.get_setting("device_name") or socket.gethostname()}


def list_roots(ctx, args: dict) -> dict:
    roots = []
    for r in ctx.indexer.roots(only_enabled=False):
        n = ctx.store.one("SELECT COUNT(*) c FROM files WHERE root_id=?", (r["id"],))["c"]
        roots.append({"root_id": r["id"], "path": r["path"], "enabled": bool(r["enabled"]), "last_scan_at": r["last_scan_at"], "file_count": n})
    return {"device": device_identity(ctx), "roots": roots, "note": "KALI only indexes folders you approved on this PC." if roots else "No folders approved yet. Add one on the PC."}


def search(ctx, args: dict) -> dict:
    try:
        results = ctx.indexer.search(args.get("query"), args.get("extension"), args.get("category"), args.get("modified_after"),
                                     args.get("modified_before"), args.get("sort", "relevance"), args.get("limit", 20))
    except IndexError_ as e:
        raise ToolError("invalid_arguments", str(e)) from None
    dev = device_identity(ctx)
    for r in results:
        r["device_name"] = dev["name"]
    return {"device": dev, "count": len(results), "results": results, "searched_roots": len(ctx.indexer.roots())}


def _row(ctx, file_id: int):
    row = ctx.indexer.get_file(file_id)
    if row is None or not row["root_enabled"]:
        raise ToolError("file_not_found", "No such indexed file in an approved folder.", rejected=True)
    return row


def preview(ctx, args: dict) -> dict:
    row = _row(ctx, args["file_id"])
    info = ctx.indexer._public(row, row["root_path"])
    text = row["extracted_text"] or ""
    info["excerpt"] = text[:600]
    info["untrusted_content"] = True
    if row["text_status"] != "ok":
        info["note"] = {"none": "No extractable text (unsupported type, scanned image or empty). OCR is not implemented.",
                        "too_large": "File too large to index its text.", "cloud_only": "Stored online-only (cloud placeholder); not downloaded just to index it.", "error": "Could not read this file's text."}.get(
            row["text_status"], "Text not available: " + row["text_status"])
    return info


def open_file(ctx, args: dict) -> dict:
    row = _row(ctx, args["file_id"])
    try:
        real = P.resolve_in_root(row["root_path"], row["rel_path"])
    except P.PathError as e:
        raise ToolError(e.code, e.message, rejected=True) from None
    if not os.path.isfile(real):
        raise ToolError("file_not_found", "The file no longer exists. Re-run indexing.")
    if P.is_cloud_placeholder(real):
        raise ToolError("cloud_only", "This file is stored online-only. Make it available offline on the PC first.", rejected=True)
    if row["ext"] not in OPEN_ALLOWED or os.path.splitext(real)[1].lstrip(".").lower() not in OPEN_ALLOWED:
        raise ToolError("type_not_openable", f"'.{row['ext']}' files are not opened remotely for safety.", rejected=True)
    if P.excluded_file_name(os.path.basename(real)):
        raise ToolError("excluded_file", "That file is excluded from KALI by default.", rejected=True)
    try:
        ctx.file_opener(real)
    except OSError as e:
        raise ToolError("open_failed", f"The OS could not open it: {e.strerror or 'error'}") from None
    return {"opened": row["name"], "path": real}


def find_and_open(ctx, args: dict) -> dict:
    try:
        hits = ctx.indexer.search(args["query"], args.get("extension"), args.get("category"), None, None, args.get("sort", "relevance"), 5)
    except IndexError_ as e:
        raise ToolError("invalid_arguments", str(e)) from None
    openable = [h for h in hits if h["extension"] in OPEN_ALLOWED]
    if not openable:
        raise ToolError("no_match", "I couldn't find a matching file in your approved folders." if not hits
                        else "I found matches, but none of those file types can be opened remotely.")
    top = openable[0]
    out = open_file(ctx, {"file_id": top["file_id"]})  # same safety checks as files.open
    out["device"] = device_identity(ctx)
    out["alternatives"] = [{"file_id": h["file_id"], "name": h["name"], "modified": h["modified"]} for h in openable[1:4]]
    return out
