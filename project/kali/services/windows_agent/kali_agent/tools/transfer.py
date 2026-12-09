"""File transfer. DOWNLOAD: chunked reads of indexed files, SHA-256 verified by the phone. UPLOAD: confirmed first (name/size/destination shown),
lands only in '<approved root>/KALI Inbox', never overwrites, no executables/scripts, size+hash verified before the file appears."""
from __future__ import annotations

import base64
import binascii
import hashlib
import math
import os
import re
import secrets
import unicodedata

from .. import paths as P
from .context import ToolError
from .files import OPEN_ALLOWED, device_identity

CHUNK = 96 * 1024                 # raw bytes per chunk -> 128 KiB base64: fits the 200 KB result limit and the 256 KB request limit
MAX_TRANSFER = 25 * 1024 * 1024
UPLOAD_TTL_S = 900
MAX_ACTIVE_UPLOADS = 2
INBOX = "KALI Inbox"
UPLOAD_ALLOWED = OPEN_ALLOWED | {"zip", "json", "xml", "yaml", "yml", "log"}     # no executables, scripts, shortcuts, macro-enabled Office files
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = {"con", "prn", "aux", "nul", *{f"com{i}" for i in range(1, 10)}, *{f"lpt{i}" for i in range(1, 10)}}


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _file_for(ctx, file_id: int):
    row = ctx.indexer.get_file(file_id)
    if row is None or not row["root_enabled"]:
        raise ToolError("file_not_found", "No such indexed file in an approved folder.", rejected=True)
    try:
        real = P.resolve_in_root(row["root_path"], row["rel_path"])
    except P.PathError as e:
        raise ToolError(e.code, e.message, rejected=True) from None
    if not os.path.isfile(real) or P.is_link_like(os.path.join(row["root_path"], *row["rel_path"].split("/"))) and real != os.path.realpath(real):
        raise ToolError("file_not_found", "The file no longer exists. Re-run indexing.")
    if P.excluded_file_name(os.path.basename(real)):
        raise ToolError("excluded_file", "That file is excluded from KALI by default.", rejected=True)
    if P.is_cloud_placeholder(real):
        raise ToolError("cloud_only", "This file is stored online-only; make it available offline on the PC first.", rejected=True)
    st = os.stat(real)
    if st.st_size > MAX_TRANSFER:
        raise ToolError("too_large", f"Files over {MAX_TRANSFER // (1024 * 1024)} MB can't be transferred.", rejected=True)
    return row, real, st


def download_info(ctx, args: dict) -> dict:
    row, real, st = _file_for(ctx, args["file_id"])
    return {"file_id": row["id"], "name": row["name"], "size": st.st_size, "sha256": _sha256_file(real), "chunk_size": CHUNK,
            "chunks": max(1, math.ceil(st.st_size / CHUNK)), "version": f"{st.st_size}:{st.st_mtime_ns}", "device": device_identity(ctx)}


def download_chunk(ctx, args: dict) -> dict:
    row, real, st = _file_for(ctx, args["file_id"])
    if args["version"] != f"{st.st_size}:{st.st_mtime_ns}":
        raise ToolError("file_changed", "The file changed during the transfer. Start again.")
    total = max(1, math.ceil(st.st_size / CHUNK))
    if args["index"] >= total:
        raise ToolError("bad_index", "Chunk index is past the end of the file.")
    with open(real, "rb") as f:
        f.seek(args["index"] * CHUNK)
        data = f.read(CHUNK)
    return {"index": args["index"], "data": base64.b64encode(data).decode("ascii"), "last": args["index"] == total - 1}


# ------------------------------------------------------------------ upload
def safe_name(name: str) -> str:
    n = unicodedata.normalize("NFC", str(name)).replace("\\", "/").split("/")[-1]
    n = _BAD.sub("_", n).strip(" .")
    if not n:
        raise ToolError("invalid_name", "That file name isn't usable.", rejected=True)
    stem, ext = os.path.splitext(n)
    ext = ext.lower()
    if ext.lstrip(".") not in UPLOAD_ALLOWED:
        raise ToolError("type_not_allowed", f"'{ext or 'files without an extension'}' can't be sent to this PC (no programs, scripts or shortcuts).", rejected=True)
    if len(stem) + len(ext) > 100:
        stem = stem[: 100 - len(ext)]
    if stem.split(".")[0].lower() in _RESERVED:
        stem = "_" + stem
    return stem + ext


def _root(ctx, root_id: int):
    r = ctx.indexer.root(root_id)
    if r is None:
        raise ToolError("unknown_root", "That folder is not an approved root.", rejected=True)
    return r


def _uploads_dir(ctx) -> str:
    if not ctx.store.dir:
        raise ToolError("no_storage", "Uploads need a data directory.")
    d = os.path.join(ctx.store.dir, "uploads")
    os.makedirs(d, exist_ok=True)
    return d


def summarize_begin(ctx, args: dict) -> dict:
    root = _root(ctx, args["root_id"])
    return {"action": "Receive a file from your phone", "name": safe_name(args["name"]), "size": args["size"],
            "destination": os.path.join(root["path"], INBOX), "never_overwrites": True, "count": 1}


def _purge_expired(ctx) -> None:
    for r in ctx.store.all("SELECT id FROM uploads WHERE state='open' AND expires_at < ?", (ctx.store.clock(),)):
        _drop(ctx, r["id"], "expired")


def _drop(ctx, upload_id: str, state: str) -> None:
    try:
        os.remove(os.path.join(_uploads_dir(ctx), upload_id + ".part"))
    except (OSError, ToolError):
        pass
    ctx.store.execute("UPDATE uploads SET state=? WHERE id=?", (state, upload_id))


def upload_begin(ctx, args: dict) -> dict:
    caller = ctx.caller.get()
    if caller is None:
        raise ToolError("phone_required", "Uploads can only come from a paired phone.", rejected=True)
    root = _root(ctx, args["root_id"])
    name = safe_name(args["name"])
    if args["size"] > MAX_TRANSFER:
        raise ToolError("too_large", f"Files over {MAX_TRANSFER // (1024 * 1024)} MB can't be transferred.", rejected=True)
    _purge_expired(ctx)
    active = ctx.store.one("SELECT COUNT(*) c FROM uploads WHERE phone_id=? AND state='open'", (caller,))["c"]
    if active >= MAX_ACTIVE_UPLOADS:
        raise ToolError("too_many_uploads", "Finish or cancel your current uploads first.")
    uid = secrets.token_hex(16)
    now = ctx.store.clock()
    ctx.store.execute("INSERT INTO uploads(id,phone_id,root_id,name,size,sha256,state,created_at,expires_at) VALUES(?,?,?,?,?,?,'open',?,?)",
                      (uid, caller, root["id"], name, args["size"], args["sha256"], now, now + UPLOAD_TTL_S))
    open(os.path.join(_uploads_dir(ctx), uid + ".part"), "wb").close()
    ctx.store.audit("upload.begun", {"size": args["size"]}, caller)
    return {"upload_id": uid, "name": name, "chunk_size": CHUNK, "chunks": max(1, math.ceil(args["size"] / CHUNK)), "expires_in_s": UPLOAD_TTL_S}


def _mine(ctx, upload_id: str):
    row = ctx.store.one("SELECT * FROM uploads WHERE id=?", (upload_id,))
    if row is None or row["phone_id"] != ctx.caller.get():          # another phone's upload id is indistinguishable from a missing one
        raise ToolError("upload_not_found", "No such upload.", rejected=True)
    if row["state"] != "open":
        raise ToolError("upload_closed", f"This upload is {row['state']}.", rejected=True)
    if ctx.store.clock() > row["expires_at"]:
        _drop(ctx, upload_id, "expired")
        raise ToolError("upload_expired", "This upload expired. Start again.", rejected=True)
    return row


def upload_chunk(ctx, args: dict) -> dict:
    row = _mine(ctx, args["upload_id"])
    if args["index"] != row["next_index"]:
        raise ToolError("out_of_order", f"Expected chunk {row['next_index']}.", details={"expected": row["next_index"]})
    try:
        data = base64.b64decode(args["data"], validate=True)
    except (binascii.Error, ValueError):
        raise ToolError("bad_data", "Chunk is not valid base64.", rejected=True) from None
    if not data or len(data) > CHUNK or row["received"] + len(data) > row["size"]:
        raise ToolError("bad_size", "Chunk is empty, too big, or exceeds the declared file size.", rejected=True)
    with open(os.path.join(_uploads_dir(ctx), row["id"] + ".part"), "ab") as f:
        f.write(data)
    ctx.store.execute("UPDATE uploads SET received=received+?, next_index=next_index+1 WHERE id=?", (len(data), row["id"]))
    return {"received": row["received"] + len(data), "next_index": row["next_index"] + 1}


def upload_finish(ctx, args: dict) -> dict:
    row = _mine(ctx, args["upload_id"])
    part = os.path.join(_uploads_dir(ctx), row["id"] + ".part")
    if row["received"] != row["size"] or os.path.getsize(part) != row["size"]:
        raise ToolError("incomplete", f"Received {row['received']} of {row['size']} bytes.")
    if _sha256_file(part) != row["sha256"]:
        _drop(ctx, row["id"], "failed")
        raise ToolError("hash_mismatch", "The file arrived damaged (checksum mismatch). Nothing was saved.")
    root = _root(ctx, row["root_id"])
    inbox = os.path.join(root["path"], INBOX)
    if os.path.lexists(inbox) and (P.is_link_like(inbox) or not os.path.isdir(inbox)):
        _drop(ctx, row["id"], "failed")
        raise ToolError("inbox_blocked", f"'{INBOX}' exists but isn't a normal folder. Nothing was saved.", rejected=True)
    os.makedirs(inbox, exist_ok=True)
    if not P.is_within(os.path.realpath(inbox), os.path.realpath(root["path"])):
        _drop(ctx, row["id"], "failed")
        raise ToolError("outside_approved_root", "Destination resolves outside the approved folder.", rejected=True)
    stem, ext = os.path.splitext(row["name"])
    final = None
    for n in range(0, 1000):
        cand = os.path.join(inbox, row["name"] if n == 0 else f"{stem} ({n}){ext}")
        try:
            fd = os.open(cand, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)      # O_EXCL: can never overwrite anything
        except FileExistsError:
            continue
        final = cand
        break
    if final is None:
        _drop(ctx, row["id"], "failed")
        raise ToolError("name_exhausted", "Too many files with that name.")
    try:
        with os.fdopen(fd, "wb") as out, open(part, "rb") as src:
            while chunk := src.read(1024 * 1024):
                out.write(chunk)
    except OSError:
        try:
            os.remove(final)
        except OSError:
            pass
        raise ToolError("write_failed", "Could not write the file. Nothing was saved.") from None
    _drop(ctx, row["id"], "done")
    ctx.store.audit("upload.saved", {"size": row["size"]}, row["phone_id"])
    try:
        ctx.indexer.scan_root(root["id"])
    except Exception:
        pass
    return {"saved_as": os.path.basename(final), "path": final, "size": row["size"], "sha256": row["sha256"], "device": device_identity(ctx)}


def upload_cancel(ctx, args: dict) -> dict:
    row = _mine(ctx, args["upload_id"])
    _drop(ctx, row["id"], "cancelled")
    return {"cancelled": True}
