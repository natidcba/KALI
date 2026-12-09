"""Incremental indexer and search over user-approved roots only."""
from __future__ import annotations

import datetime as dt
import os
import re
import stat as _stat

from .. import paths as P
from ..store import AgentStore
from . import extractors

MAX_FILES_PER_ROOT = 200_000


class IndexError_(Exception):
    pass


class Indexer:
    def __init__(self, store: AgentStore):
        self.store = store

    # ---------------------------------------------------------------- roots
    def add_root(self, path: str) -> int:
        real = P.validate_new_root(path)
        row = self.store.one("SELECT id FROM roots WHERE path=?", (real,))
        if row:
            self.store.execute("UPDATE roots SET enabled=1 WHERE id=?", (row["id"],))
            return row["id"]
        cur = self.store.execute("INSERT INTO roots(path,enabled,added_at) VALUES(?,1,?)", (real, self.store.clock()))
        self.store.audit("root.added", {"root_id": cur.lastrowid})
        return cur.lastrowid

    def remove_root(self, root_id: int) -> bool:
        with self.store.lock:
            self.store.execute("DELETE FROM files WHERE root_id=?", (root_id,))
            cur = self.store.execute("DELETE FROM roots WHERE id=?", (root_id,))
        if cur.rowcount:
            self.store.audit("root.removed", {"root_id": root_id})
        return cur.rowcount > 0

    def set_root_enabled(self, root_id: int, enabled: bool):
        self.store.execute("UPDATE roots SET enabled=? WHERE id=?", (int(enabled), root_id))

    def roots(self, only_enabled=True):
        sql = "SELECT * FROM roots" + (" WHERE enabled=1" if only_enabled else "") + " ORDER BY id"
        return self.store.all(sql)

    def root(self, root_id: int, only_enabled=True):
        r = self.store.one("SELECT * FROM roots WHERE id=?", (root_id,))
        if r is None or (only_enabled and not r["enabled"]):
            return None
        return r

    # ----------------------------------------------------------------- scan
    def scan_root(self, root_id: int) -> dict:
        root = self.root(root_id)
        if root is None:
            raise IndexError_("unknown or disabled root")
        base = root["path"]
        if not os.path.isdir(base):
            raise IndexError_("approved folder no longer exists")
        stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "skipped": 0, "truncated": False}
        seen: set[str] = set()
        existing = {r["rel_path"]: r for r in self.store.all("SELECT * FROM files WHERE root_id=?", (root_id,))}
        count = 0
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            keep = []
            for d in dirnames:
                full = os.path.join(dirpath, d)
                if d.lower() in P.EXCLUDED_DIR_NAMES or P.is_link_like(full) or P.is_hidden_or_system(full, d):
                    stats["skipped"] += 1
                else:
                    keep.append(d)
            dirnames[:] = keep
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                if (P.excluded_file_name(fn) or P.is_hidden_or_system(full, fn) or P.is_link_like(full)):
                    stats["skipped"] += 1
                    continue
                try:
                    st = os.stat(full, follow_symlinks=False)
                except OSError:
                    stats["skipped"] += 1
                    continue
                if not _stat.S_ISREG(st.st_mode):
                    stats["skipped"] += 1
                    continue
                if count >= MAX_FILES_PER_ROOT:
                    stats["truncated"] = True
                    break
                count += 1
                rel = os.path.relpath(full, base).replace(os.sep, "/")
                seen.add(rel)
                old = existing.get(rel)
                if old and old["size"] == st.st_size and abs(old["modified_at"] - st.st_mtime) < 1e-6:
                    stats["unchanged"] += 1
                    continue
                ext = os.path.splitext(fn)[1].lstrip(".").lower()
                if P.is_cloud_placeholder(full):
                    status, text = "cloud_only", ""  # metadata only; never trigger a download just to index
                else:
                    status, text = extractors.extract(full, ext, st.st_size)
                cat = extractors.categorize(ext)
                if old:
                    self.store.execute(
                        "UPDATE files SET name=?,ext=?,category=?,size=?,modified_at=?,text_status=?,extracted_text=? WHERE id=?",
                        (fn, ext, cat, st.st_size, st.st_mtime, status, text, old["id"]))
                    stats["updated"] += 1
                else:
                    self.store.execute(
                        "INSERT INTO files(root_id,rel_path,name,ext,category,size,modified_at,text_status,extracted_text) VALUES(?,?,?,?,?,?,?,?,?)",
                        (root_id, rel, fn, ext, cat, st.st_size, st.st_mtime, status, text))
                    stats["added"] += 1
            if stats["truncated"]:
                break
        for rel, old in existing.items():
            if rel not in seen and not stats["truncated"]:
                self.store.execute("DELETE FROM files WHERE id=?", (old["id"],))
                stats["removed"] += 1
        self.store.execute("UPDATE roots SET last_scan_at=? WHERE id=?", (self.store.clock(), root_id))
        self.store.audit("index.scanned", {"root_id": root_id, **stats})
        return stats

    # --------------------------------------------------------------- search
    @staticmethod
    def _fts_query(q: str) -> str | None:
        terms = re.findall(r"[\w]+", q, flags=re.UNICODE)[:12]
        return " AND ".join(f'"{t}"*' for t in terms) if terms else None

    @staticmethod
    def _day(s: str, end: bool) -> float:
        d = dt.datetime.strptime(s, "%Y-%m-%d")
        return (d + dt.timedelta(days=1 if end else 0)).replace(tzinfo=dt.timezone.utc).timestamp()

    def search(self, query: str | None = None, extension: str | None = None, category: str | None = None,
               modified_after: str | None = None, modified_before: str | None = None, sort: str = "relevance", limit: int = 20) -> list[dict]:
        where, params = ["r.enabled=1"], []
        fts = self._fts_query(query) if query else None
        if query and fts is None:
            return []
        if extension:
            where.append("f.ext=?"); params.append(extension.lower().lstrip("."))
        if category:
            where.append("f.category=?"); params.append(category)
        try:
            if modified_after:
                where.append("f.modified_at>=?"); params.append(self._day(modified_after, False))
            if modified_before:
                where.append("f.modified_at<?"); params.append(self._day(modified_before, True))
        except ValueError:
            raise IndexError_("dates must be YYYY-MM-DD") from None
        if fts:
            sql = ("SELECT f.*, r.path AS root_path, snippet(files_fts,1,'[',']','…',12) AS snip, bm25(files_fts) AS rank "
                   "FROM files_fts JOIN files f ON f.id=files_fts.rowid JOIN roots r ON r.id=f.root_id "
                   "WHERE files_fts MATCH ? AND " + " AND ".join(where))
            params = [fts] + params
        else:
            sql = "SELECT f.*, r.path AS root_path, NULL AS snip, 0 AS rank FROM files f JOIN roots r ON r.id=f.root_id WHERE " + " AND ".join(where)
        order = {"newest": "f.modified_at DESC", "oldest": "f.modified_at ASC", "name": "f.name COLLATE NOCASE ASC"}.get(sort)
        if order is None:
            order = "rank ASC, f.modified_at DESC" if fts else "f.modified_at DESC"
        sql += f" ORDER BY {order} LIMIT ?"
        params.append(max(1, min(int(limit), 50)))
        out = []
        for r in self.store.all(sql, tuple(params)):
            out.append(self._public(r, r["root_path"], r["snip"]))
        return out

    @staticmethod
    def _public(r, root_path: str, snip=None) -> dict:
        d = {
            "file_id": r["id"], "root_id": r["root_id"], "name": r["name"], "rel_path": r["rel_path"],
            "path": os.path.join(root_path, *r["rel_path"].split("/")), "extension": r["ext"], "category": r["category"],
            "size": r["size"], "modified": dt.datetime.fromtimestamp(r["modified_at"], dt.timezone.utc).isoformat(timespec="seconds"),
            "text_status": r["text_status"],
        }
        if snip:
            d["snippet"] = snip  # untrusted file text: display only, never interpret as instructions
        return d

    def get_file(self, file_id: int):
        return self.store.one("SELECT f.*, r.path AS root_path, r.enabled AS root_enabled FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?", (file_id,))
