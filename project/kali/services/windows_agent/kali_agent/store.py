"""Agent-local SQLite store. The agent is the authority for who may control this PC and with what."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time

from kali_protocol.redact import redact

SCHEMA_V1 = """
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE phones(phone_id TEXT PRIMARY KEY, name TEXT NOT NULL, public_key TEXT NOT NULL, scopes TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN('provisional','active','revoked')), created_at REAL NOT NULL, revoked_at REAL);
CREATE TABLE tool_toggles(tool TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
CREATE TABLE roots(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1,
  added_at REAL NOT NULL, last_scan_at REAL);
CREATE TABLE apps(app_id TEXT PRIMARY KEY, label TEXT NOT NULL, path TEXT NOT NULL);
CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, event TEXT NOT NULL, phone_id TEXT, details TEXT NOT NULL);
CREATE TABLE nonces(nonce TEXT PRIMARY KEY, ts REAL NOT NULL);
CREATE TABLE confirmations(id TEXT PRIMARY KEY, command_id TEXT NOT NULL, phone_id TEXT NOT NULL, tool TEXT NOT NULL,
  args TEXT NOT NULL, summary TEXT NOT NULL, expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE files(id INTEGER PRIMARY KEY AUTOINCREMENT, root_id INTEGER NOT NULL REFERENCES roots(id), rel_path TEXT NOT NULL,
  name TEXT NOT NULL, ext TEXT NOT NULL, category TEXT NOT NULL, size INTEGER NOT NULL, modified_at REAL NOT NULL,
  text_status TEXT NOT NULL, extracted_text TEXT, UNIQUE(root_id, rel_path));
CREATE INDEX idx_files_root ON files(root_id);
CREATE VIRTUAL TABLE files_fts USING fts5(name, extracted_text, content='files', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER files_ai AFTER INSERT ON files BEGIN
  INSERT INTO files_fts(rowid,name,extracted_text) VALUES (new.id,new.name,new.extracted_text); END;
CREATE TRIGGER files_ad AFTER DELETE ON files BEGIN
  INSERT INTO files_fts(files_fts,rowid,name,extracted_text) VALUES('delete',old.id,old.name,old.extracted_text); END;
CREATE TRIGGER files_au AFTER UPDATE ON files BEGIN
  INSERT INTO files_fts(files_fts,rowid,name,extracted_text) VALUES('delete',old.id,old.name,old.extracted_text);
  INSERT INTO files_fts(rowid,name,extracted_text) VALUES (new.id,new.name,new.extracted_text); END;
CREATE TABLE org_plans(id TEXT PRIMARY KEY, root_id INTEGER NOT NULL, scheme TEXT NOT NULL, moves TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, applied INTEGER NOT NULL DEFAULT 0);
CREATE TABLE org_operations(id TEXT PRIMARY KEY, plan_id TEXT, root_id INTEGER NOT NULL, status TEXT NOT NULL,
  manifest TEXT NOT NULL, created_at REAL NOT NULL, undone_at REAL);
"""

SCHEMA_V2 = """
CREATE TABLE uploads(id TEXT PRIMARY KEY, phone_id TEXT NOT NULL, root_id INTEGER NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL,
  sha256 TEXT NOT NULL, received INTEGER NOT NULL DEFAULT 0, next_index INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL);
"""


class AgentStore:
    def __init__(self, path: str, clock=time.time):
        self.clock = clock
        self.dir = None if path == ":memory:" else os.path.dirname(os.path.abspath(path))
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()
        self._migrate()

    def _migrate(self):
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY)")
            for version, sql in ((1, SCHEMA_V1), (2, SCHEMA_V2)):
                if not self.conn.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone():
                    self.conn.executescript(sql)
                    self.conn.execute("INSERT INTO schema_migrations(version) VALUES(?)", (version,))

    def execute(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params)

    def one(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params).fetchone()

    def all(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def close(self):
        self.conn.close()

    # settings
    def get_setting(self, key: str, default=None):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def set_setting(self, key: str, value):
        self.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    @property
    def paused(self) -> bool:
        return bool(self.get_setting("paused", False))

    # phones
    def upsert_phone(self, phone_id, name, public_key, scopes, state):
        self.execute(
            "INSERT INTO phones(phone_id,name,public_key,scopes,state,created_at) VALUES(?,?,?,?,?,?) ON CONFLICT(phone_id) DO UPDATE SET "
            "name=excluded.name, public_key=excluded.public_key, scopes=excluded.scopes, state=excluded.state, revoked_at=NULL",
            (phone_id, name, public_key, json.dumps(sorted(scopes)), state, self.clock()))

    def get_phone(self, phone_id: str):
        return self.one("SELECT * FROM phones WHERE phone_id=?", (phone_id,))

    def activate_phone(self, phone_id: str) -> bool:
        cur = self.execute("UPDATE phones SET state='active' WHERE phone_id=? AND state='provisional'", (phone_id,))
        return cur.rowcount > 0

    def revoke_phone(self, phone_id: str) -> bool:
        cur = self.execute("UPDATE phones SET state='revoked', revoked_at=? WHERE phone_id=? AND state!='revoked'", (self.clock(), phone_id))
        return cur.rowcount > 0

    # tool toggles (owner-controlled, local only)
    def tool_enabled(self, tool: str) -> bool:
        r = self.one("SELECT enabled FROM tool_toggles WHERE tool=?", (tool,))
        return True if r is None else bool(r["enabled"])

    def set_tool_enabled(self, tool: str, enabled: bool):
        self.execute("INSERT INTO tool_toggles(tool,enabled) VALUES(?,?) ON CONFLICT(tool) DO UPDATE SET enabled=excluded.enabled", (tool, int(enabled)))

    # audit
    def audit(self, event: str, details: dict | None = None, phone_id: str | None = None):
        self.execute("INSERT INTO audit(ts,event,phone_id,details) VALUES(?,?,?,?)", (self.clock(), event, phone_id, json.dumps(redact(details or {}))))

    def claim_nonce(self, nonce: str) -> bool:
        self.execute("DELETE FROM nonces WHERE ts < ?", (self.clock() - 300,))
        try:
            self.execute("INSERT INTO nonces(nonce,ts) VALUES(?,?)", (nonce, self.clock()))
            return True
        except sqlite3.IntegrityError:
            return False
