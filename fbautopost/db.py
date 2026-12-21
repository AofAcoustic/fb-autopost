"""SQLite storage: connection handling and versioned schema migrations.

Timestamps are stored as integer unix seconds (UTC) so they sort and compare correctly
regardless of timezone; :mod:`fbautopost.repo` converts them to aware datetimes.
"""
from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# Each entry upgrades the schema by one version. Never edit a released entry: append a new one.
MIGRATIONS: list[str] = [
    # v1 — initial schema
    """
    CREATE TABLE pages (
        id           TEXT PRIMARY KEY,            -- short slug, also the folder name
        name         TEXT NOT NULL,
        fb_page_id   TEXT NOT NULL DEFAULT '',
        fb_token     TEXT NOT NULL DEFAULT '',
        settings     TEXT NOT NULL DEFAULT '{}',  -- PageSettings JSON
        style        TEXT NOT NULL DEFAULT '',    -- caption style guide (markdown)
        insights     TEXT NOT NULL DEFAULT '',    -- latest audience analysis (markdown)
        insights_at  INTEGER,
        position     INTEGER NOT NULL DEFAULT 0,
        created_at   INTEGER NOT NULL
    );

    CREATE TABLE posts (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        page_id       TEXT NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
        image_name    TEXT NOT NULL,              -- file name when it was picked from the queue
        image_key     TEXT NOT NULL,              -- "name:size" identity used to avoid double posting
        archived_as   TEXT,                       -- file name inside the archive folder
        fb_photo_id   TEXT,
        fb_post_id    TEXT,
        scheduled_at  INTEGER NOT NULL,
        slot_reason   TEXT NOT NULL DEFAULT '',
        caption       TEXT NOT NULL DEFAULT '',
        tags          TEXT NOT NULL DEFAULT '{}',
        cleared_at    INTEGER,                    -- history cleared: no longer blocks the slot/image
        created_at    INTEGER NOT NULL,
        -- latest stats snapshot (history lives in post_stats)
        reactions     INTEGER,
        comments      INTEGER,
        shares        INTEGER,
        engagement    INTEGER,
        top_comments  TEXT,
        stats_at      INTEGER
    );
    CREATE INDEX posts_page_time ON posts(page_id, scheduled_at);

    CREATE TABLE post_stats (
        post_id       INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
        collected_at  INTEGER NOT NULL,
        reactions     INTEGER NOT NULL,
        comments      INTEGER NOT NULL,
        shares        INTEGER NOT NULL,
        engagement    INTEGER NOT NULL
    );
    CREATE INDEX post_stats_post ON post_stats(post_id, collected_at);

    CREATE TABLE runs (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        page_id      TEXT,                        -- NULL = not tied to one page
        kind         TEXT NOT NULL,               -- schedule | collect | analyze | delete | ...
        trigger      TEXT NOT NULL DEFAULT 'manual',  -- manual | auto | cli
        started_at   INTEGER NOT NULL,
        finished_at  INTEGER,
        status       TEXT NOT NULL DEFAULT 'running', -- running | ok | warning | error | skipped
        summary      TEXT NOT NULL DEFAULT '',
        lines        TEXT NOT NULL DEFAULT '[]'
    );
    CREATE INDEX runs_page_time ON runs(page_id, started_at);

    CREATE TABLE locks (
        name        TEXT PRIMARY KEY,
        owner       TEXT NOT NULL,
        expires_at  INTEGER NOT NULL
    );

    CREATE TABLE meta (
        key    TEXT PRIMARY KEY,
        value  TEXT NOT NULL
    );
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)


class Database:
    """Thread-safe access to one SQLite file. Each :meth:`tx` uses its own short-lived connection,
    so the UI threads and the background worker never share a connection object."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate_lock = threading.Lock()
        self.migrate()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A transaction: committed on success, rolled back on any exception."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @property
    def version(self) -> int:
        with self.read() as c:
            return c.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> None:
        with self._migrate_lock:
            conn = self.connect()
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                current = conn.execute("PRAGMA user_version").fetchone()[0]
                if current > SCHEMA_VERSION:
                    raise RuntimeError(
                        f"ฐานข้อมูลเป็นเวอร์ชันใหม่กว่าโปรแกรม (db v{current} > v{SCHEMA_VERSION}) — อัปเดตโปรแกรมก่อน")
                for version in range(current, SCHEMA_VERSION):
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        for stmt in _statements(MIGRATIONS[version]):
                            conn.execute(stmt)
                        conn.execute(f"PRAGMA user_version = {version + 1}")
                        conn.execute("COMMIT")
                    except BaseException:
                        conn.execute("ROLLBACK")
                        raise
            finally:
                conn.close()


def _statements(script: str) -> list[str]:
    """Split a migration script into statements (executescript would commit implicitly)."""
    out, buf = [], []
    for line in script.splitlines():
        buf.append(line.split("--", 1)[0])
        joined = "\n".join(buf).strip()
        if joined.endswith(";") and sqlite3.complete_statement(joined):
            out.append(joined)
            buf = []
    rest = "\n".join(buf).strip()
    if rest:
        out.append(rest)
    return out
