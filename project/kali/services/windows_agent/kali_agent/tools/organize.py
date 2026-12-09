"""Preview-first file organisation. Moves only inside one approved root, never deletes or overwrites,
stops on any collision, and records a manifest so moves can be undone."""
from __future__ import annotations

import datetime as dt
import json
import os
import secrets
import stat

from .. import paths as P
from .context import ToolError

PLAN_TTL_S = 600
MAX_MOVES = 2000
FOLDERS = {"document": "Documents", "pdf": "PDFs", "spreadsheet": "Spreadsheets", "presentation": "Presentations", "text": "Text",
           "image": "Images", "audio": "Audio", "video": "Video", "archive": "Archives", "other": "Other"}


def safe_move(src: str, dst: str) -> None:
    """Move without ever overwriting an existing destination."""
    if os.path.lexists(dst):
        raise FileExistsError(dst)
    if os.name == "nt":
        os.rename(src, dst)  # raises FileExistsError if dst exists on Windows
        return
    try:
        os.link(src, dst)  # atomic, fails with FileExistsError if dst exists
    except FileExistsError:
        raise
    except (OSError, NotImplementedError):
        if os.path.lexists(dst):
            raise FileExistsError(dst) from None
        os.rename(src, dst)
        return
    os.unlink(src)


def _dst_rel(scheme: str, category: str, mtime: float, name: str) -> tuple[str, str]:
    month = dt.datetime.fromtimestamp(mtime, dt.timezone.utc).strftime("%Y-%m")
    folder = FOLDERS.get(category, "Other")
    if scheme == "by_type":
        return f"{folder}/{name}", f"Group by type → {folder}"
    if scheme == "by_date":
        return f"{month}/{name}", f"Group by modified month → {month}"
    return f"{folder}/{month}/{name}", f"Group by type and month → {folder}/{month}"


def plan(ctx, args: dict) -> dict:
    from ..file_index.extractors import categorize
    root = ctx.indexer.root(args["root_id"])
    if root is None:
        raise ToolError("unknown_root", "That folder is not an approved root.", rejected=True)
    base = root["path"]
    moves, collisions = [], []
    try:
        entries = sorted(os.scandir(base), key=lambda e: e.name.lower())
    except OSError as e:
        raise ToolError("scan_failed", f"Cannot read the folder: {e.strerror}") from None
    for e in entries:
        full = os.path.join(base, e.name)
        if (e.is_dir(follow_symlinks=False) or P.is_link_like(full) or P.is_hidden_or_system(full, e.name) or P.excluded_file_name(e.name)):
            continue
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        ext = os.path.splitext(e.name)[1].lstrip(".").lower()
        dst_rel, reason = _dst_rel(args["scheme"], categorize(ext), st.st_mtime, e.name)
        item = {"src_rel": e.name, "dst_rel": dst_rel, "reason": reason, "size": st.st_size, "mtime": st.st_mtime, "problem": None}
        try:
            dst = P.resolve_in_root(base, dst_rel)
            if os.path.lexists(dst):
                item["problem"] = "destination_exists"
            else:
                for anc in _ancestors(base, dst_rel):
                    if os.path.lexists(anc) and (P.is_link_like(anc) or not os.path.isdir(anc)):
                        item["problem"] = "destination_folder_blocked"
        except P.PathError as pe:
            item["problem"] = pe.code
        (collisions if item["problem"] else moves).append(item)
        if len(moves) + len(collisions) > MAX_MOVES:
            raise ToolError("too_many_files", f"More than {MAX_MOVES} files; organise a smaller folder.")
    plan_id = secrets.token_hex(16)
    now = ctx.store.clock()
    ctx.store.execute("INSERT INTO org_plans(id,root_id,scheme,moves,created_at,expires_at) VALUES(?,?,?,?,?,?)",
                      (plan_id, root["id"], args["scheme"], json.dumps(moves + collisions), now, now + PLAN_TTL_S))
    ctx.store.audit("organize.planned", {"plan_id": plan_id, "moves": len(moves), "collisions": len(collisions)})
    pub = lambda m: {k: m[k] for k in ("src_rel", "dst_rel", "reason", "problem") if k in m}  # noqa: E731
    return {
        "plan_id": plan_id, "root_id": root["id"], "scheme": args["scheme"], "total_moves": len(moves),
        "moves": [pub(m) for m in moves[:100]], "moves_truncated": len(moves) > 100,
        "collisions": [pub(m) for m in collisions[:100]], "can_apply": bool(moves) and not collisions,
        "expires_in_s": PLAN_TTL_S, "dry_run": True, "note": "Nothing has been moved. Review, then confirm to apply.",
    }


def _ancestors(base: str, dst_rel: str) -> list[str]:
    parts = dst_rel.split("/")[:-1]
    return [os.path.join(base, *parts[: i + 1]) for i in range(len(parts))]


def _load_plan(ctx, plan_id: str, for_apply: bool):
    row = ctx.store.one("SELECT * FROM org_plans WHERE id=?", (plan_id,))
    if row is None:
        raise ToolError("plan_not_found", "No such plan. Create a new preview.", rejected=True)
    if row["applied"]:
        raise ToolError("plan_already_applied", "This plan was already applied.", rejected=True)
    if ctx.store.clock() > row["expires_at"]:
        raise ToolError("plan_expired", "This preview expired. Create a new one.", rejected=True)
    return row


def summarize_apply(ctx, args: dict) -> dict:
    row = _load_plan(ctx, args["plan_id"], True)
    moves = json.loads(row["moves"])
    if any(m["problem"] for m in moves):
        raise ToolError("collision", "The plan has collisions; nothing can be applied. Create a new preview.", rejected=True)
    return {"action": "Move files", "count": len(moves), "scheme": row["scheme"], "root_id": row["root_id"],
            "examples": [f"{m['src_rel']} → {m['dst_rel']}" for m in moves[:5]], "never_deletes_or_overwrites": True}


def apply(ctx, args: dict) -> dict:
    from .files import list_roots  # noqa: F401
    row = _load_plan(ctx, args["plan_id"], True)
    root = ctx.indexer.root(row["root_id"])
    if root is None:
        raise ToolError("unknown_root", "Folder is no longer approved.", rejected=True)
    if not ctx.org_lock.acquire(blocking=False):
        raise ToolError("busy", "Another organisation operation is running.")
    try:
        base = root["path"]
        moves = json.loads(row["moves"])
        if not moves or any(m["problem"] for m in moves):
            raise ToolError("collision", "The plan is empty or has collisions; nothing applied.", rejected=True)
        problems = []
        for m in moves:  # preflight everything before touching anything
            try:
                src = P.resolve_in_root(base, m["src_rel"])
                dst = P.resolve_in_root(base, m["dst_rel"])
                lex = os.path.join(base, m["src_rel"])
                if P.is_link_like(lex) or not os.path.isfile(src):
                    problems.append({"file": m["src_rel"], "problem": "source_missing_or_not_regular"})
                else:
                    st = os.stat(src)
                    if st.st_size != m["size"] or abs(st.st_mtime - m["mtime"]) > 1e-6:
                        problems.append({"file": m["src_rel"], "problem": "source_changed_since_preview"})
                if os.path.lexists(dst):
                    problems.append({"file": m["dst_rel"], "problem": "destination_exists"})
            except P.PathError as pe:
                problems.append({"file": m["src_rel"], "problem": pe.code})
        if problems:
            raise ToolError("preflight_failed", "Nothing was moved because the folder changed or a collision exists.", details=problems[:20])
        op_id = secrets.token_hex(16)
        manifest = {"root_id": root["id"], "entries": [{"src_rel": m["src_rel"], "dst_rel": m["dst_rel"], "status": "pending"} for m in moves], "created_dirs": []}
        ctx.store.execute("INSERT INTO org_operations(id,plan_id,root_id,status,manifest,created_at) VALUES(?,?,?,?,?,?)",
                          (op_id, row["id"], root["id"], "in_progress", json.dumps(manifest), ctx.store.clock()))
        ctx.store.execute("UPDATE org_plans SET applied=1 WHERE id=?", (row["id"],))
        failed = None
        for ent in manifest["entries"]:
            try:
                dst = P.resolve_in_root(base, ent["dst_rel"])
                for anc in _ancestors(base, ent["dst_rel"]):
                    if not os.path.lexists(anc):
                        os.mkdir(anc)
                        manifest["created_dirs"].append(os.path.relpath(anc, base).replace(os.sep, "/"))
                    elif P.is_link_like(anc) or not os.path.isdir(anc):
                        raise OSError("destination folder blocked")
                if not P.is_within(os.path.realpath(os.path.dirname(dst)), os.path.realpath(base)):
                    raise PermissionError("destination escaped approved root")
                safe_move(P.resolve_in_root(base, ent["src_rel"]), dst)
                ent["status"] = "done"
            except Exception as e:
                ent["status"], ent["error"] = "failed", type(e).__name__
                failed = ent
            ctx.store.execute("UPDATE org_operations SET manifest=? WHERE id=?", (json.dumps(manifest), op_id))
            if failed:
                break
        done = sum(1 for e in manifest["entries"] if e["status"] == "done")
        status = "completed" if not failed else "partial"
        ctx.store.execute("UPDATE org_operations SET status=? WHERE id=?", (status, op_id))
        ctx.store.audit("organize.applied", {"operation_id": op_id, "moved": done, "status": status})
        try:
            ctx.indexer.scan_root(root["id"])
        except Exception:
            pass
        return {"operation_id": op_id, "status": status, "moved": done,
                "failed": [{"file": failed["src_rel"], "error": failed["error"]}] if failed else [],
                "not_attempted": sum(1 for e in manifest["entries"] if e["status"] == "pending"), "undo_available": done > 0}
    finally:
        ctx.org_lock.release()


def _load_op(ctx, op_id: str):
    row = ctx.store.one("SELECT * FROM org_operations WHERE id=?", (op_id,))
    if row is None:
        raise ToolError("operation_not_found", "No such operation.", rejected=True)
    if row["status"] not in ("completed", "partial"):
        raise ToolError("not_undoable", f"Operation is {row['status']}; nothing to undo.", rejected=True)
    return row


def summarize_undo(ctx, args: dict) -> dict:
    row = _load_op(ctx, args["operation_id"])
    n = sum(1 for e in json.loads(row["manifest"])["entries"] if e["status"] == "done")
    return {"action": "Move files back to where they were", "count": n, "operation_id": row["id"]}


def undo(ctx, args: dict) -> dict:
    row = _load_op(ctx, args["operation_id"])
    root = ctx.indexer.root(row["root_id"])
    if root is None:
        raise ToolError("unknown_root", "Folder is no longer approved.", rejected=True)
    if not ctx.org_lock.acquire(blocking=False):
        raise ToolError("busy", "Another organisation operation is running.")
    try:
        base, manifest, report = root["path"], json.loads(row["manifest"]), []
        for ent in reversed(manifest["entries"]):
            if ent["status"] != "done":
                continue
            try:
                cur = P.resolve_in_root(base, ent["dst_rel"])
                orig = P.resolve_in_root(base, ent["src_rel"])
                if P.is_link_like(os.path.join(base, ent["dst_rel"])) or not os.path.isfile(cur):
                    raise FileNotFoundError
                safe_move(cur, orig)
                ent["status"] = "undone"
            except FileExistsError:
                report.append({"file": ent["src_rel"], "problem": "original_location_occupied"})
            except (FileNotFoundError, P.PathError):
                report.append({"file": ent["dst_rel"], "problem": "moved_file_missing"})
            except OSError as e:
                report.append({"file": ent["dst_rel"], "problem": type(e).__name__})
        for rel in sorted(set(manifest.get("created_dirs", [])), key=lambda r: -r.count("/")):
            try:
                os.rmdir(os.path.join(base, *rel.split("/")))  # only succeeds when empty; never removes data
            except OSError:
                pass
        remaining = sum(1 for e in manifest["entries"] if e["status"] == "done")
        status = "undone" if remaining == 0 else "partially_undone"
        ctx.store.execute("UPDATE org_operations SET status=?, manifest=?, undone_at=? WHERE id=?",
                          (status, json.dumps(manifest), ctx.store.clock(), row["id"]))
        ctx.store.audit("organize.undone", {"operation_id": row["id"], "status": status, "problems": len(report)})
        try:
            ctx.indexer.scan_root(root["id"])
        except Exception:
            pass
        return {"operation_id": row["id"], "status": status, "restored": sum(1 for e in manifest["entries"] if e["status"] == "undone"), "problems": report}
    finally:
        ctx.org_lock.release()
