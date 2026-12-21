"""One-time import from the previous file-based versions.

Two old layouts are understood:

* **profiles** (v1.5) — ``profiles/<slug>/profile.env``, ``style.md``, ``insights.md``, ``posts.json``,
  ``images/{inbox,archive,rejected,originals}`` and ``watermark_logo.png``
* **single page** (v1) — page keys in the root ``.env``, ``data/posts.json``, ``images/``,
  ``insights.md``, ``style.local.md`` and ``watermark_logo.png``

Images are moved into ``data/pages/<id>/images``; folders the user had pointed outside the project
stay where they are (saved as folder overrides). Everything else that was read is moved into
``data/legacy-backup/<timestamp>/`` so nothing is lost and the import never runs twice.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values, unset_key

from .config import ENV_FILE, ROOT
from .context import AppContext
from .models import NewPost, PageSettings, Stats, WatermarkSettings

PAGE_KEYS = [
    "PROFILE_NAME", "FB_PAGE_ID", "FB_PAGE_TOKEN", "AI_PROVIDER", "POSTS_PER_DAY", "SCHEDULE_DAYS",
    "AI_DISCLOSURE", "POST_LANGUAGE", "IMAGE_SOURCE", "DRIVE_INBOX_FOLDER_ID", "DRIVE_ARCHIVE_FOLDER_ID",
    "WATERMARK_TEXT", "WATERMARK_LOGO", "WATERMARK_POSITION", "WATERMARK_OPACITY", "WATERMARK_SIZE",
    "LOCAL_INBOX_DIR", "LOCAL_ARCHIVE_DIR", "LOCAL_REJECTED_DIR", "LOCAL_ORIGINALS_DIR",
    "POST_LOG", "INSIGHTS_FILE", "STYLE_FILE",
]
FOLDER_KEYS = {"inbox": "LOCAL_INBOX_DIR", "archive": "LOCAL_ARCHIVE_DIR",
               "rejected": "LOCAL_REJECTED_DIR", "originals": "LOCAL_ORIGINALS_DIR"}


class Source:
    """One old page: its values and where its files are."""

    def __init__(self, page_id: str, base: Path, values: dict[str, str], legacy: bool):
        self.page_id, self.base, self.values, self.legacy = page_id, base, values, legacy

    def path(self, key: str, default: str) -> Path:
        raw = (self.values.get(key) or "").strip().strip('"')
        p = Path(raw).expanduser() if raw else Path(default)
        return p if p.is_absolute() else self.base / p

    def folder(self, kind: str) -> tuple[Path, bool]:
        """(old folder, is it the default location we should move from)."""
        key = FOLDER_KEYS[kind]
        p = self.path(key, f"images/{kind}")
        custom = bool(self.values.get(key)) and not _inside(p, self.base if not self.legacy else ROOT)
        return p, not custom

    @property
    def posts_file(self) -> Path:
        return self.path("POST_LOG", "data/posts.json" if self.legacy else "posts.json")

    @property
    def insights_file(self) -> Path:
        return self.path("INSIGHTS_FILE", "insights.md")

    @property
    def style_file(self) -> Path:
        return self.path("STYLE_FILE", "style.local.md" if self.legacy else "style.md")

    @property
    def logo_file(self) -> Path | None:
        raw = (self.values.get("WATERMARK_LOGO") or "").strip().strip('"')
        if not raw:
            return None
        p = Path(raw).expanduser()
        p = p if p.is_absolute() else self.base / p
        return p if p.is_file() else None


def _inside(p: Path, parent: Path) -> bool:
    try:
        p.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _env(path: Path) -> dict[str, str]:
    return {k: (v or "") for k, v in dotenv_values(path).items()} if path.is_file() else {}


def find_sources(root: Path = ROOT, env_file: Path = ENV_FILE) -> list[Source]:
    profiles = root / "profiles"
    out = []
    if profiles.is_dir():
        for d in sorted(profiles.iterdir()):
            if d.is_dir() and not d.name.startswith(".") and (d / "profile.env").is_file():
                out.append(Source(d.name, d, _env(d / "profile.env"), legacy=False))
    if out:
        return out
    env = _env(env_file)
    legacy = Source("page1", root, env, legacy=True)
    has_images = any(legacy.folder(k)[0].is_dir() and any(legacy.folder(k)[0].iterdir())
                     for k in ("inbox", "archive", "originals"))
    if env.get("FB_PAGE_ID") or env.get("FB_PAGE_TOKEN") or legacy.posts_file.is_file() or has_images:
        legacy.values.setdefault("PROFILE_NAME", "เพจหลัก")
        return [legacy]
    return []


def needed(ctx: AppContext, root: Path = ROOT, env_file: Path = ENV_FILE) -> bool:
    if ctx.repo.get_meta("migrated_at"):
        return False
    # "started" without "migrated_at" = a previous import was interrupted: resume it
    resumable = not ctx.repo.pages() or bool(ctx.repo.get_meta("migration_started"))
    return resumable and bool(find_sources(root, env_file))


def _int(v: str | None, default: int) -> int:
    try:
        return int(float(v)) if v not in (None, "") else default
    except ValueError:
        return default


def _settings(src: Source, logo: bool) -> PageSettings:
    v = src.values
    wm_size_default = 15 if logo else 4
    return PageSettings(
        ai_provider=v.get("AI_PROVIDER", "claude").strip().lower() if v.get("AI_PROVIDER", "").strip().lower()
        in ("claude", "grok") else "claude",
        language=v.get("POST_LANGUAGE") or "English",
        disclosure=v["AI_DISCLOSURE"] if "AI_DISCLOSURE" in v else "#AIart #AIgenerated",
        posts_per_day=max(1, min(24, _int(v.get("POSTS_PER_DAY"), 5))),
        schedule_days=max(1, min(28, _int(v.get("SCHEDULE_DAYS"), 1))),
        watermark=WatermarkSettings(
            text=v.get("WATERMARK_TEXT", "").strip(), use_logo=logo,
            position=v.get("WATERMARK_POSITION") or "bottom-right",
            opacity=max(10, min(100, _int(v.get("WATERMARK_OPACITY"), 60))),
            size=max(2, min(40, _int(v.get("WATERMARK_SIZE"), wm_size_default))),
        ),
        folders={k: str(src.folder(k)[0]) for k in FOLDER_KEYS if not src.folder(k)[1]},
    )


def _move_contents(src: Path, dest: Path) -> int:
    if not src.is_dir():
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(src.iterdir()):
        target = dest / f.name
        i = 1
        while target.exists():
            target = dest / f"{f.stem}_{i}{f.suffix}"
            i += 1
        shutil.move(str(f), str(target))  # keeps modification time = queue order
        n += 1
    return n


def _dt(s: str | None, ctx: AppContext) -> datetime | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=ctx.settings.tz)


def _import_posts(ctx: AppContext, src: Source, page_id: str, fb_ids: dict[str, str]) -> int:
    try:
        records = json.loads(src.posts_file.read_text(encoding="utf-8")) if src.posts_file.is_file() else []
    except (OSError, ValueError) as e:
        raise RuntimeError(f"อ่านประวัติโพสต์ {src.posts_file} ไม่ได้: {e}") from e
    n = 0
    known = {(p.image_key, int(p.scheduled_at.timestamp())) for pid in {page_id, *fb_ids.values()}
             for p in ctx.repo.posts(pid)}  # already imported by an interrupted run
    for r in records:
        if not r.get("publish_at_local"):
            continue
        owner = fb_ids.get(str(r.get("page_id") or ""), page_id)
        fid = str(r.get("drive_file_id") or "")
        key = fid[len("local:"):] if fid.startswith("local:") else (f"drive:{fid}" if fid else r.get("filename", ""))
        if (key, int(_dt(r["publish_at_local"], ctx).timestamp())) in known:
            continue
        stats = r.get("stats")
        ctx.repo.import_post(
            NewPost(page_id=owner, image_name=r.get("filename") or "?", image_key=key,
                    fb_photo_id=r.get("photo_id"), fb_post_id=r.get("post_id"),
                    scheduled_at=_dt(r["publish_at_local"], ctx), slot_reason=r.get("slot_reason") or "",
                    caption=r.get("caption") or "", tags=r.get("tags") or {}),
            archived_as=r.get("archived_as"),
            cleared_at=_dt(r.get("cleared_at"), ctx) or (ctx.now() if r.get("cleared") else None),
            stats=Stats.model_validate(stats) if stats else None,
            stats_at=_dt(r.get("stats_updated_at"), ctx),
            created_at=_dt(r["publish_at_local"], ctx),
        )
        n += 1
    return n


def run(ctx: AppContext, root: Path = ROOT, env_file: Path = ENV_FILE) -> list[str]:
    """Import everything; returns human-readable lines. Safe to call when nothing is to import."""
    if not needed(ctx, root, env_file):
        return []
    sources = find_sources(root, env_file)
    ctx.repo.set_meta("migration_started", datetime.now().isoformat(timespec="seconds"))
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = ctx.settings.paths.data / "legacy-backup" / stamp
    backup.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    created: list[tuple[Source, str]] = []

    for src in sources:
        logo = src.logo_file
        page = ctx.repo.page(src.page_id) or ctx.repo.create_page(
            src.values.get("PROFILE_NAME") or src.page_id, page_id=src.page_id,
            fb_page_id=src.values.get("FB_PAGE_ID", "").strip(), fb_token=src.values.get("FB_PAGE_TOKEN", "").strip(),
            style=src.style_file.read_text(encoding="utf-8") if src.style_file.is_file() else "",
            insights=src.insights_file.read_text(encoding="utf-8") if src.insights_file.is_file() else "",
            insights_at=(datetime.fromtimestamp(src.insights_file.stat().st_mtime, ctx.settings.tz)
                         if src.insights_file.is_file() else None),
            settings=_settings(src, logo is not None))
        created.append((src, page.id))
        lib = ctx.library(page)
        moved = 0
        for kind in FOLDER_KEYS:
            old, is_default = src.folder(kind)
            if is_default:
                moved += _move_contents(old, lib.dir(kind))
        if logo:
            shutil.copy2(logo, lib.logo)
        lines.append(f"เพจ {page.name}: ย้ายรูป {moved} ไฟล์")

    fb_ids = {ctx.repo.require_page(pid).fb_page_id: pid for _, pid in created if ctx.repo.require_page(pid).fb_page_id}
    for src, pid in created:
        n = _import_posts(ctx, src, pid, fb_ids)
        if src.values.get("IMAGE_SOURCE", "").strip().lower() == "drive":
            lines.append(f"เพจ {ctx.repo.require_page(pid).name}: เลิกใช้ Google Drive แล้ว — อัปโหลดภาพที่หน้า คลังภาพ แทน")
        lines.append(f"เพจ {ctx.repo.require_page(pid).name}: นำเข้าประวัติ {n} โพสต์")

    # filters shared by all pages
    filters = ctx.settings.paths.filters
    if (root / "luts").is_dir():
        _move_contents(root / "luts", filters / "luts")
        shutil.move(str(root / "luts"), str(backup / "luts"))
    if (root / "data" / "my_presets.json").is_file() and not (filters / "my_presets.json").exists():
        shutil.move(str(root / "data" / "my_presets.json"), str(filters / "my_presets.json"))

    # keep everything that was read, out of the way
    def stash(p: Path) -> None:
        if p.exists() and _inside(p, root) and not _inside(p, ctx.settings.paths.pages):
            dest = backup / p.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dest))

    if (root / "profiles").is_dir() and not sources[0].legacy:
        stash(root / "profiles")
    else:
        src = sources[0]
        for p in (src.posts_file, src.insights_file, src.style_file, src.logo_file, root / "images"):
            if p:
                stash(p)
        if env_file.is_file():
            shutil.copy2(env_file, backup / ".env")
            present = _env(env_file)
            for k in PAGE_KEYS:
                if k in present:
                    unset_key(str(env_file), k)
    for leftover in ("comfy_jobs.json",):
        if (root / "data" / leftover).is_file():
            shutil.copy2(root / "data" / leftover, backup / leftover)

    ctx.repo.set_meta("migrated_at", datetime.now().isoformat(timespec="seconds"))
    lines.append(f"สำรองไฟล์เดิมไว้ที่ {backup}")
    return lines
