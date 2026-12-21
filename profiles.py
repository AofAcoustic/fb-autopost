"""โปรไฟล์เพจ: แต่ละเพจมีโฟลเดอร์ของตัวเองใน profiles/<ชื่อ>/

profiles/<ชื่อ>/
  profile.env      ค่าเฉพาะเพจ: ชื่อ, Page ID/token, AI ที่ใช้, จำนวนโพสต์/วัน, ลายน้ำ ฯลฯ
  style.md         สไตล์แคปชันของเพจนี้
  insights.md      สิ่งที่คนดูเพจนี้ชอบ (ระบบเขียนให้)
  posts.json       ประวัติโพสต์และยอดของเพจนี้
  images/          inbox, archive, rejected, originals ของเพจนี้
  watermark_logo.png

.env ที่โฟลเดอร์หลักเก็บค่าที่ใช้ร่วมกันทุกเพจ: API key ของ Claude/Grok, เขตเวลา, Google Drive
ถ้ายังไม่มีโปรไฟล์เลย โปรแกรมทำงานแบบเดิม (ค่าทั้งหมดใน .env) เช่นตอนรันบน GitHub Actions
"""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from dotenv import dotenv_values, load_dotenv, set_key, unset_key

ROOT = Path(__file__).parent
GLOBAL_ENV = ROOT / ".env"
PROFILES_DIR = Path(os.getenv("PROFILES_DIR") or ROOT / "profiles")
TRASH_DIR = PROFILES_DIR / ".deleted"

load_dotenv(GLOBAL_ENV)

# ค่าที่แยกตามเพจ (อยู่ใน profile.env)
PROFILE_KEYS = [
    "PROFILE_NAME", "FB_PAGE_ID", "FB_PAGE_TOKEN", "AI_PROVIDER", "POSTS_PER_DAY", "SCHEDULE_DAYS",
    "AI_DISCLOSURE", "POST_LANGUAGE", "IMAGE_SOURCE", "DRIVE_INBOX_FOLDER_ID", "DRIVE_ARCHIVE_FOLDER_ID",
    "WATERMARK_TEXT", "WATERMARK_LOGO", "WATERMARK_POSITION", "WATERMARK_OPACITY", "WATERMARK_SIZE",
    "WATERMARK_FONT",
]
# ที่เก็บไฟล์ของเพจ: ค่าเริ่มต้นอยู่ในโฟลเดอร์โปรไฟล์ (ใส่ใน profile.env เพื่อชี้ไปที่อื่นได้)
PATH_KEYS = {
    "LOCAL_INBOX_DIR": "images/inbox",
    "LOCAL_ARCHIVE_DIR": "images/archive",
    "LOCAL_REJECTED_DIR": "images/rejected",
    "LOCAL_ORIGINALS_DIR": "images/originals",
    "POST_LOG": "posts.json",
    "INSIGHTS_FILE": "insights.md",
    "STYLE_FILE": "style.md",
}
DEFAULTS = {"AI_PROVIDER": "claude", "POSTS_PER_DAY": "5", "SCHEDULE_DAYS": "1",
            "AI_DISCLOSURE": "#AIart #AIgenerated", "IMAGE_SOURCE": "local"}
ALLOW_EMPTY = {"AI_DISCLOSURE", "WATERMARK_TEXT", "WATERMARK_LOGO"}

_BASE = dict(os.environ)  # ค่าตอนเริ่มโปรแกรม (ใช้คืนค่าเมื่อไม่ได้เลือกโปรไฟล์)
_current: str | None = None


# ---------- รายชื่อโปรไฟล์ ----------
def folder(slug: str) -> Path:
    return PROFILES_DIR / slug


def env_file(slug: str) -> Path:
    return folder(slug) / "profile.env"


def all_slugs() -> list[str]:
    if not PROFILES_DIR.is_dir():
        return []
    slugs = [d.name for d in PROFILES_DIR.iterdir()
             if d.is_dir() and not d.name.startswith(".") and (d / "profile.env").is_file()]
    return sorted(slugs, key=lambda s: display_name(s).lower())


def read(slug: str) -> dict[str, str]:
    """ค่าใน profile.env (รวมค่าเริ่มต้น)"""
    vals = {k: v or "" for k, v in dotenv_values(env_file(slug)).items()}
    return DEFAULTS | {k: v for k, v in vals.items() if v or k in ALLOW_EMPTY}


def display_name(slug: str) -> str:
    try:
        return dotenv_values(env_file(slug)).get("PROFILE_NAME") or slug
    except OSError:
        return slug


def last_used() -> str | None:
    try:
        slug = (PROFILES_DIR / ".last").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return slug if env_file(slug).is_file() else None


def remember(slug: str) -> None:
    try:
        (PROFILES_DIR / ".last").write_text(slug, encoding="utf-8")
    except OSError:
        pass


def current() -> str | None:
    return _current


# ---------- เปิดใช้โปรไฟล์ ----------
def activate(slug: str | None) -> None:
    """ตั้ง os.environ ให้เป็นของเพจนี้ (ค่าของเพจก่อนหน้าถูกล้างออกทั้งหมด)"""
    global _current
    keys = list(PROFILE_KEYS) + list(PATH_KEYS)
    _current = slug
    if slug is None:  # แบบเดิม: ค่าทั้งหมดจาก .env / environment
        for k in keys:
            if k in _BASE:
                os.environ[k] = _BASE[k]
            else:
                os.environ.pop(k, None)
        os.environ.pop("PROFILE", None)
        return
    if not env_file(slug).is_file():
        raise ValueError(f"ไม่มีโปรไฟล์ {slug}")
    for k in keys:  # ค่าของเพจมาจาก profile.env เท่านั้น ไม่รั่วจาก .env หรือเพจก่อนหน้า
        os.environ.pop(k, None)
    base = folder(slug)
    vals = read(slug)
    for k, v in vals.items():
        os.environ[k] = v
    for k, rel in PATH_KEYS.items():
        p = Path(os.path.expanduser(vals.get(k) or rel))
        os.environ[k] = str(p if p.is_absolute() else base / p)
    logo = vals.get("WATERMARK_LOGO", "")
    if logo and not Path(logo).is_absolute():
        os.environ["WATERMARK_LOGO"] = str(base / logo)
    os.environ["PROFILE"] = slug


def activate_from_env() -> None:
    """ใช้ตอนเริ่มโปรแกรม: PROFILE=<ชื่อ> ใน environment (ตัวเรียกส่งมา)"""
    slug = os.getenv("PROFILE")
    if slug and env_file(slug).is_file():
        activate(slug)


# ---------- สร้าง / แก้ / ลบ ----------
def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
    return s or "page"


def _free_slug(name: str) -> str:
    base = _slugify(name)
    slug, n = base, 2
    while folder(slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def default_style() -> str:
    for p in (ROOT / "style.local.md", ROOT / "style.md"):
        if p.is_file():
            return p.read_text(encoding="utf-8")
    return ""


def create(name: str, copy_from: str | None = None, values: dict[str, str] | None = None) -> str:
    """สร้างโปรไฟล์ใหม่ คืนชื่อโฟลเดอร์ (copy_from = คัดลอกสไตล์และการตั้งค่าจากเพจเดิม ยกเว้น Page ID/token)"""
    name = name.strip() or "เพจใหม่"
    slug = _free_slug(name if _slugify(name) != "page" else f"page{len(all_slugs()) + 1}")
    base = folder(slug)
    for sub in ("inbox", "archive", "rejected", "originals"):
        (base / "images" / sub).mkdir(parents=True, exist_ok=True)
    vals: dict[str, str] = {}
    if copy_from and env_file(copy_from).is_file():
        vals = {k: v for k, v in read(copy_from).items() if k not in ("FB_PAGE_ID", "FB_PAGE_TOKEN")}
        src = folder(copy_from)
        for f in ("style.md", "watermark_logo.png"):
            if (src / f).is_file():
                shutil.copy2(src / f, base / f)
    if not (base / "style.md").is_file():
        (base / "style.md").write_text(default_style(), encoding="utf-8")
    vals = vals | (values or {}) | {"PROFILE_NAME": name}
    env_file(slug).touch()
    save(slug, vals)
    return slug


def save(slug: str, values: dict[str, str]) -> None:
    """เขียนค่าลง profile.env (ค่าว่าง = คงค่าเดิม ยกเว้นคีย์ที่ลบได้)"""
    path = env_file(slug)
    path.touch(exist_ok=True)
    for k, v in values.items():
        v = (v or "").strip()
        if v or k in ALLOW_EMPTY:
            set_key(str(path), k, v, quote_mode="never")
    if slug == _current:
        activate(slug)


def remove(slug: str) -> Path:
    """ย้ายโปรไฟล์ไปไว้ใน profiles/.deleted (ไม่ลบทิ้งจริง เอากลับได้)"""
    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    dest = TRASH_DIR / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.move(str(folder(slug)), dest)
    if slug == _current:
        activate(None)
    return dest


def save_global(values: dict[str, str]) -> None:
    """ค่าที่ใช้ร่วมกันทุกเพจ (.env หลัก)"""
    GLOBAL_ENV.touch(exist_ok=True)
    for k, v in values.items():
        v = (v or "").strip()
        if v:
            set_key(str(GLOBAL_ENV), k, v, quote_mode="never")
            os.environ[k] = v
            _BASE[k] = v


# ---------- ย้ายของเดิม (เพจเดียว) เข้าโปรไฟล์ ----------
def legacy_exists() -> bool:
    env = dotenv_values(GLOBAL_ENV) if GLOBAL_ENV.is_file() else {}
    return bool(env.get("FB_PAGE_ID") or env.get("FB_PAGE_TOKEN") or (ROOT / "data" / "posts.json").is_file()
                or any((ROOT / "images" / s).is_dir() and any((ROOT / "images" / s).iterdir())
                       for s in ("inbox", "archive", "originals")))


def migrate_legacy(name: str = "เพจหลัก") -> str | None:
    """ถ้ายังไม่มีโปรไฟล์ แต่มีการตั้งค่าแบบเดิม: ย้ายทุกอย่างเข้าโปรไฟล์แรก คืนชื่อโฟลเดอร์ (None = ไม่มีอะไรต้องย้าย)"""
    if all_slugs() or not legacy_exists():
        return None
    env = {k: v or "" for k, v in dotenv_values(GLOBAL_ENV).items()} if GLOBAL_ENV.is_file() else {}
    vals = {k: env[k] for k in PROFILE_KEYS if env.get(k)}
    # ที่เก็บรูปที่ผู้ใช้ตั้งเองไว้นอกโปรเจกต์: ชี้ไปที่เดิม ไม่ย้าย
    for k in ("LOCAL_INBOX_DIR", "LOCAL_ARCHIVE_DIR", "LOCAL_REJECTED_DIR", "LOCAL_ORIGINALS_DIR"):
        if env.get(k):
            vals[k] = env[k]
    slug = create(name, values=vals)
    base = folder(slug)

    def move(src: Path, dest: Path) -> None:
        if src.exists():
            if dest.is_dir() and src.is_dir():
                for f in src.iterdir():
                    shutil.move(str(f), dest / f.name)
                src.rmdir()
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), dest)

    for sub, key in (("inbox", "LOCAL_INBOX_DIR"), ("archive", "LOCAL_ARCHIVE_DIR"),
                     ("rejected", "LOCAL_REJECTED_DIR"), ("originals", "LOCAL_ORIGINALS_DIR")):
        if not env.get(key):
            move(ROOT / "images" / sub, base / "images" / sub)
    move(Path(env.get("POST_LOG") or ROOT / "data" / "posts.json"), base / "posts.json")
    move(Path(env.get("INSIGHTS_FILE") or ROOT / "insights.md"), base / "insights.md")
    if (ROOT / "style.local.md").is_file():
        shutil.copy2(ROOT / "style.local.md", base / "style.md")
    logo = env.get("WATERMARK_LOGO", "")
    if logo and not Path(logo).is_absolute() and (ROOT / logo).is_file():
        move(ROOT / logo, base / "watermark_logo.png")
        save(slug, {"WATERMARK_LOGO": "watermark_logo.png"})
    for k in vals:
        if k in env:
            unset_key(str(GLOBAL_ENV), k)
            _BASE.pop(k, None)
    return slug
