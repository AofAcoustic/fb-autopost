"""Data access: the only module that writes SQL. Everything above it works with models."""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import Paths
from .db import Database
from .models import NewPost, Page, PageSettings, Post, Run, Stats


def to_ts(dt: datetime | None) -> int | None:
    return None if dt is None else int(dt.timestamp())


class Repository:
    def __init__(self, db: Database, paths: Paths, tz: ZoneInfo):
        self.db, self.paths, self.tz = db, paths, tz

    # ------------------------------------------------------------------ helpers
    def now(self) -> datetime:
        return datetime.now(self.tz)

    def _dt(self, ts: int | None) -> datetime | None:
        return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).astimezone(self.tz)

    # ------------------------------------------------------------------ pages
    def _page(self, row: sqlite3.Row) -> Page:
        return Page(
            id=row["id"], name=row["name"], fb_page_id=row["fb_page_id"], fb_token=row["fb_token"],
            settings=PageSettings.model_validate_json(row["settings"] or "{}"),
            style=row["style"], insights=row["insights"], insights_at=self._dt(row["insights_at"]),
            position=row["position"], created_at=self._dt(row["created_at"]),
        )

    def pages(self) -> list[Page]:
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM pages ORDER BY position, created_at").fetchall()
        return [self._page(r) for r in rows]

    def page(self, page_id: str) -> Page | None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
        return self._page(row) if row else None

    def require_page(self, page_id: str) -> Page:
        page = self.page(page_id)
        if page is None:
            raise KeyError(f"ไม่มีเพจ {page_id}")
        return page

    def page_by_fb_id(self, fb_page_id: str) -> Page | None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM pages WHERE fb_page_id = ? AND fb_page_id != ''",
                            (fb_page_id,)).fetchone()
        return self._page(row) if row else None

    def _free_id(self, c: sqlite3.Connection, name: str) -> str:
        base = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        base = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:30] or "page"
        taken = {r[0] for r in c.execute("SELECT id FROM pages")}
        taken |= {p.name for p in self.paths.pages.iterdir()} if self.paths.pages.exists() else set()
        slug, n = base, 2
        while slug in taken:
            slug, n = f"{base}-{n}", n + 1
        return slug

    def create_page(self, name: str, *, fb_page_id: str = "", fb_token: str = "", style: str = "",
                    settings: PageSettings | None = None, page_id: str | None = None,
                    insights: str = "", insights_at: datetime | None = None) -> Page:
        name = name.strip() or "เพจใหม่"
        with self.db.tx() as c:
            pid = page_id or self._free_id(c, name)
            pos = c.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM pages").fetchone()[0]
            c.execute(
                "INSERT INTO pages (id, name, fb_page_id, fb_token, settings, style, insights, insights_at,"
                " position, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (pid, name, fb_page_id, fb_token, (settings or PageSettings()).model_dump_json(), style,
                 insights, to_ts(insights_at), pos, int(time.time())))
        self.paths.page_dir(pid).mkdir(parents=True, exist_ok=True)
        return self.require_page(pid)

    def update_page(self, page_id: str, **fields) -> Page:
        """Update columns. ``settings`` accepts a PageSettings; ``insights_at`` a datetime."""
        allowed = {"name", "fb_page_id", "fb_token", "settings", "style", "insights", "insights_at", "position"}
        unknown = set(fields) - allowed
        if unknown:
            raise KeyError(f"unknown page fields: {unknown}")
        if "settings" in fields:
            fields["settings"] = PageSettings.model_validate(fields["settings"]).model_dump_json()
        if "insights_at" in fields:
            fields["insights_at"] = to_ts(fields["insights_at"])
        if fields:
            cols = ", ".join(f"{k} = ?" for k in fields)
            with self.db.tx() as c:
                if c.execute(f"UPDATE pages SET {cols} WHERE id = ?", (*fields.values(), page_id)).rowcount == 0:
                    raise KeyError(f"ไม่มีเพจ {page_id}")
        return self.require_page(page_id)

    def save_settings(self, page_id: str, settings: PageSettings) -> Page:
        return self.update_page(page_id, settings=settings)

    def delete_page(self, page_id: str) -> Path | None:
        """Remove the page and its posts. Its folder is moved to data/trash (not deleted)."""
        with self.db.tx() as c:
            c.execute("DELETE FROM pages WHERE id = ?", (page_id,))
        src = self.paths.page_dir(page_id)
        if not src.exists():
            return None
        self.paths.trash.mkdir(parents=True, exist_ok=True)
        dest = self.paths.trash / f"{page_id}-{datetime.now():%Y%m%d-%H%M%S}"
        shutil.move(str(src), str(dest))
        return dest

    # ------------------------------------------------------------------ posts
    def _post(self, row: sqlite3.Row) -> Post:
        stats = None
        if row["stats_at"] is not None:
            stats = Stats(reactions=row["reactions"] or 0, comments=row["comments"] or 0,
                          shares=row["shares"] or 0, top_comments=json.loads(row["top_comments"] or "[]"))
        return Post(
            id=row["id"], page_id=row["page_id"], image_name=row["image_name"], image_key=row["image_key"],
            archived_as=row["archived_as"], fb_photo_id=row["fb_photo_id"], fb_post_id=row["fb_post_id"],
            scheduled_at=self._dt(row["scheduled_at"]), slot_reason=row["slot_reason"],
            caption=row["caption"], tags=json.loads(row["tags"] or "{}"),
            cleared_at=self._dt(row["cleared_at"]), created_at=self._dt(row["created_at"]),
            stats=stats, stats_at=self._dt(row["stats_at"]),
        )

    def add_post(self, p: NewPost, *, created_at: datetime | None = None) -> Post:
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO posts (page_id, image_name, image_key, fb_photo_id, fb_post_id, scheduled_at,"
                " slot_reason, caption, tags, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (p.page_id, p.image_name, p.image_key, p.fb_photo_id, p.fb_post_id, to_ts(p.scheduled_at),
                 p.slot_reason, p.caption, json.dumps(p.tags, ensure_ascii=False),
                 to_ts(created_at) or int(time.time())))
            pid = cur.lastrowid
        return self.post(pid)

    def import_post(self, p: NewPost, *, archived_as: str | None, cleared_at: datetime | None,
                    stats: Stats | None, stats_at: datetime | None, created_at: datetime | None) -> Post:
        """Insert a historical post (migration), including its latest stats."""
        post = self.add_post(p, created_at=created_at)
        with self.db.tx() as c:
            c.execute("UPDATE posts SET archived_as = ?, cleared_at = ? WHERE id = ?",
                      (archived_as, to_ts(cleared_at), post.id))
        if stats is not None:
            self.save_stats(post.id, stats, stats_at or p.scheduled_at)
        return self.post(post.id)

    def post(self, post_id: int) -> Post | None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        return self._post(row) if row else None

    def posts(self, page_id: str, *, include_cleared: bool = True, since: datetime | None = None,
              until: datetime | None = None, newest_first: bool = False) -> list[Post]:
        q, args = "SELECT * FROM posts WHERE page_id = ?", [page_id]
        if not include_cleared:
            q += " AND cleared_at IS NULL"
        if since is not None:
            q += " AND scheduled_at >= ?"
            args.append(to_ts(since))
        if until is not None:
            q += " AND scheduled_at <= ?"
            args.append(to_ts(until))
        q += " ORDER BY scheduled_at" + (" DESC" if newest_first else "")
        with self.db.read() as c:
            return [self._post(r) for r in c.execute(q, args).fetchall()]

    def active_posts(self, page_id: str) -> list[Post]:
        """Posts that still block their slot and image from being scheduled again."""
        return self.posts(page_id, include_cleared=False)

    def measured_posts(self, page_id: str, settled_before: datetime) -> list[Post]:
        """Posts with stats that were published before ``settled_before`` (cleared ones included:
        clearing history frees the image, the numbers remain valid for learning)."""
        return [p for p in self.posts(page_id, until=settled_before) if p.stats is not None]

    def set_archived(self, post_id: int, archived_as: str | None) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE posts SET archived_as = ? WHERE id = ?", (archived_as, post_id))

    def save_stats(self, post_id: int, stats: Stats, at: datetime | None = None) -> None:
        ts = to_ts(at) or int(time.time())
        with self.db.tx() as c:
            c.execute(
                "UPDATE posts SET reactions = ?, comments = ?, shares = ?, engagement = ?, top_comments = ?,"
                " stats_at = ? WHERE id = ?",
                (stats.reactions, stats.comments, stats.shares, stats.engagement,
                 json.dumps(stats.top_comments, ensure_ascii=False), ts, post_id))
            c.execute("INSERT INTO post_stats (post_id, collected_at, reactions, comments, shares, engagement)"
                      " VALUES (?,?,?,?,?,?)",
                      (post_id, ts, stats.reactions, stats.comments, stats.shares, stats.engagement))

    def stats_history(self, post_id: int) -> list[tuple[datetime, Stats]]:
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM post_stats WHERE post_id = ? ORDER BY collected_at",
                             (post_id,)).fetchall()
        return [(self._dt(r["collected_at"]),
                 Stats(reactions=r["reactions"], comments=r["comments"], shares=r["shares"])) for r in rows]

    def delete_post(self, post_id: int) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM posts WHERE id = ?", (post_id,))

    def clear_history(self, page_id: str, at: datetime | None = None) -> tuple[int, int]:
        """Mark active posts cleared. Returns (cleared, still upcoming on Facebook)."""
        at = at or self.now()
        with self.db.tx() as c:
            upcoming = c.execute("SELECT COUNT(*) FROM posts WHERE page_id = ? AND cleared_at IS NULL"
                                 " AND scheduled_at > ?", (page_id, to_ts(at))).fetchone()[0]
            n = c.execute("UPDATE posts SET cleared_at = ? WHERE page_id = ? AND cleared_at IS NULL",
                          (to_ts(at), page_id)).rowcount
        return n, upcoming

    def counts(self, page_id: str, now: datetime | None = None) -> dict[str, int]:
        ts = to_ts(now or self.now())
        with self.db.read() as c:
            row = c.execute(
                "SELECT COUNT(*) total, SUM(scheduled_at > ?) upcoming, SUM(scheduled_at <= ?) published,"
                " SUM(stats_at IS NOT NULL) measured FROM posts WHERE page_id = ?",
                (ts, ts, page_id)).fetchone()
        return {k: int(row[k] or 0) for k in ("total", "upcoming", "published", "measured")}

    # ------------------------------------------------------------------ runs
    def start_run(self, kind: str, page_id: str | None, trigger: str = "manual") -> int:
        with self.db.tx() as c:
            return c.execute("INSERT INTO runs (page_id, kind, trigger, started_at) VALUES (?,?,?,?)",
                             (page_id, kind, trigger, int(time.time()))).lastrowid

    def finish_run(self, run_id: int, status: str, summary: str, lines: list[str]) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE runs SET finished_at = ?, status = ?, summary = ?, lines = ? WHERE id = ?",
                      (int(time.time()), status, summary, json.dumps(lines, ensure_ascii=False), run_id))

    def _run(self, r: sqlite3.Row) -> Run:
        return Run(id=r["id"], page_id=r["page_id"], kind=r["kind"], trigger=r["trigger"],
                   started_at=self._dt(r["started_at"]), finished_at=self._dt(r["finished_at"]),
                   status=r["status"], summary=r["summary"], lines=json.loads(r["lines"] or "[]"))

    def runs(self, page_id: str | None = None, kind: str | None = None, limit: int = 100) -> list[Run]:
        q, args = "SELECT * FROM runs WHERE 1=1", []
        if page_id is not None:
            q += " AND page_id = ?"
            args.append(page_id)
        if kind is not None:
            q += " AND kind = ?"
            args.append(kind)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self.db.read() as c:
            return [self._run(r) for r in c.execute(q, args).fetchall()]

    def last_run(self, page_id: str, kind: str, *, ok_only: bool = False) -> Run | None:
        q = "SELECT * FROM runs WHERE page_id = ? AND kind = ? AND status != 'running'"
        if ok_only:
            q += " AND status IN ('ok', 'warning', 'skipped')"
        with self.db.read() as c:
            row = c.execute(q + " ORDER BY id DESC LIMIT 1", (page_id, kind)).fetchone()
        return self._run(row) if row else None

    def fail_stale_runs(self, older_than_s: int = 3600) -> int:
        """Runs left 'running' by a crashed process."""
        with self.db.tx() as c:
            return c.execute("UPDATE runs SET status = 'error', finished_at = ?, summary = 'หยุดกลางคัน'"
                             " WHERE status = 'running' AND started_at < ?",
                             (int(time.time()), int(time.time()) - older_than_s)).rowcount

    def prune_runs(self, keep_days: int = 60) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM runs WHERE started_at < ?", (int(time.time()) - keep_days * 86400,))

    # ------------------------------------------------------------------ locks (leases)
    def acquire(self, name: str, owner: str, ttl_s: int) -> bool:
        now = int(time.time())
        with self.db.tx() as c:
            row = c.execute("SELECT owner, expires_at FROM locks WHERE name = ?", (name,)).fetchone()
            if row and row["owner"] != owner and row["expires_at"] > now:
                return False
            c.execute("INSERT INTO locks (name, owner, expires_at) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE"
                      " SET owner = excluded.owner, expires_at = excluded.expires_at", (name, owner, now + ttl_s))
        return True

    def release(self, name: str, owner: str) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM locks WHERE name = ? AND owner = ?", (name, owner))

    def lock_holder(self, name: str) -> str | None:
        with self.db.read() as c:
            row = c.execute("SELECT owner FROM locks WHERE name = ? AND expires_at > ?",
                            (name, int(time.time()))).fetchone()
        return row["owner"] if row else None

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str, default: str = "") -> str:
        with self.db.read() as c:
            row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE"
                      " SET value = excluded.value", (key, value))
