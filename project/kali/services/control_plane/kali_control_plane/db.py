"""SQLite persistence with versioned migrations."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
CREATE TABLE profile(id INTEGER PRIMARY KEY CHECK(id=1), display_name TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE devices(
  id TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN('agent','phone')), name TEXT NOT NULL,
  platform TEXT NOT NULL, public_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK(status IN('pending','active','revoked')),
  last_seen REAL, created_at REAL NOT NULL, revoked_at REAL);
CREATE TABLE pairing_challenges(
  id TEXT PRIMARY KEY, agent_id TEXT NOT NULL REFERENCES devices(id), locator TEXT NOT NULL,
  code_hash TEXT NOT NULL, expires_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, used_at REAL,
  state TEXT NOT NULL, phone_id TEXT REFERENCES devices(id), requested_scopes TEXT, granted_scopes TEXT,
  created_at REAL NOT NULL);
CREATE INDEX idx_challenge_locator ON pairing_challenges(locator, state);
CREATE TABLE pairings(
  id TEXT PRIMARY KEY, agent_id TEXT NOT NULL REFERENCES devices(id), phone_id TEXT NOT NULL REFERENCES devices(id),
  scopes TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN('active','revoked')),
  created_at REAL NOT NULL, revoked_at REAL);
CREATE UNIQUE INDEX one_active_pairing ON pairings(agent_id, phone_id) WHERE state='active';
CREATE TABLE sessions(id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, phone_id TEXT NOT NULL, started_at REAL NOT NULL, ended_at REAL);
CREATE TABLE command_requests(
  id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, phone_id TEXT NOT NULL, tool_name TEXT NOT NULL,
  args_sha256 TEXT NOT NULL, risk_level TEXT NOT NULL, status TEXT NOT NULL, error_code TEXT,
  requested_at REAL NOT NULL, completed_at REAL);
CREATE TABLE audit_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, actor TEXT NOT NULL, device_id TEXT,
  peer_id TEXT, event_type TEXT NOT NULL, details TEXT NOT NULL);
CREATE INDEX idx_audit_device ON audit_events(device_id, id);
CREATE INDEX idx_audit_peer ON audit_events(peer_id, id);
CREATE TABLE nonces(device_id TEXT NOT NULL, nonce TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY(device_id, nonce));
""",
    ),
    (
        2,
        """
CREATE TABLE phone_settings(phone_id TEXT PRIMARY KEY REFERENCES devices(id), data TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE conversations(id TEXT PRIMARY KEY, phone_id TEXT NOT NULL REFERENCES devices(id), title TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX idx_conv_phone ON conversations(phone_id, updated_at);
CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  phone_id TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN('user','assistant')), text TEXT NOT NULL, meta TEXT, created_at REAL NOT NULL);
CREATE INDEX idx_msg_conv ON messages(conversation_id, id);
CREATE TABLE memory_items(id TEXT PRIMARY KEY, phone_id TEXT NOT NULL REFERENCES devices(id), text TEXT NOT NULL, source TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX idx_mem_phone ON memory_items(phone_id, created_at);
""",
    ),
]


class Database:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()

    def migrate(self) -> int:
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY)")
            done = {r[0] for r in self.conn.execute("SELECT version FROM schema_migrations")}
            for version, sql in MIGRATIONS:
                if version in done:
                    continue
                self.conn.execute("BEGIN")
                try:
                    for stmt in [s for s in sql.split(";\n") if s.strip()]:
                        self.conn.execute(stmt)
                    self.conn.execute("INSERT INTO schema_migrations(version) VALUES(?)", (version,))
                    self.conn.execute("COMMIT")
                except Exception:
                    self.conn.execute("ROLLBACK")
                    raise
            return max(v for v, _ in MIGRATIONS)

    def execute(self, sql: str, params: tuple = ()):
        with self.lock:
            return self.conn.execute(sql, params)

    def one(self, sql: str, params: tuple = ()):
        with self.lock:
            return self.conn.execute(sql, params).fetchone()

    def all(self, sql: str, params: tuple = ()):
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    @contextmanager
    def tx(self):
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    def close(self):
        self.conn.close()
