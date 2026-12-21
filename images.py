"""ที่เก็บรูป: โฟลเดอร์ในเครื่อง (ค่าเริ่มต้น) หรือ Google Drive

IMAGE_SOURCE=local  -> หยิบรูปจาก LOCAL_INBOX_DIR แล้วย้ายไป LOCAL_ARCHIVE_DIR
IMAGE_SOURCE=drive  -> ใช้ Google Drive (ดู drive.py)
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def source() -> str:
    return "drive" if os.getenv("IMAGE_SOURCE", "local").strip().lower() == "drive" else "local"


def inbox_dir() -> Path:
    return _dir("LOCAL_INBOX_DIR", "images/inbox")


def archive_dir() -> Path:
    return _dir("LOCAL_ARCHIVE_DIR", "images/archive")


def rejected_dir() -> Path:
    return _dir("LOCAL_REJECTED_DIR", "images/rejected")


def originals_dir() -> Path:
    """ต้นฉบับ (ก่อนใส่ลายน้ำ) ถูกย้ายมาเก็บที่นี่"""
    return _dir("LOCAL_ORIGINALS_DIR", "images/originals")


def _dir(env: str, default: str) -> Path:
    p = Path(os.path.expanduser(os.getenv(env, "").strip() or default))
    return p if p.is_absolute() else ROOT / p


def list_inbox(limit: int) -> list[dict]:
    """รูปที่รอโพสต์ เรียงจากเก่าสุด: [{id, name}]"""
    if source() == "drive":
        import drive
        return drive.list_inbox_images(limit)
    d = inbox_dir()
    d.mkdir(parents=True, exist_ok=True)
    files = sorted((f for f in d.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXT),
                   key=lambda f: f.stat().st_mtime)
    return [{"id": f"local:{f.name}:{f.stat().st_size}", "name": f.name} for f in files[:limit]]


def _local_path(file_id: str) -> Path:
    return inbox_dir() / file_id.split(":", 2)[1]


def read(file_id: str) -> bytes:
    if file_id.startswith("local:"):
        return _local_path(file_id).read_bytes()
    import drive
    return drive.download(file_id)


def reject(file_id: str) -> str | None:
    """ย้ายภาพที่ไม่ผ่านกฎไปโฟลเดอร์ rejected (เฉพาะโฟลเดอร์ในเครื่อง) คืน path ปลายทาง"""
    if not file_id.startswith("local:"):
        return None
    return str(_move(_local_path(file_id), rejected_dir()))


def archive(file_id: str) -> str | None:
    """ย้ายรูปไป Archive คืนชื่อไฟล์ใน Archive (None ถ้าเป็น Google Drive)"""
    if not file_id.startswith("local:"):
        import drive
        drive.move_to_archive(file_id)
        return None
    return _move(_local_path(file_id), archive_dir()).name


def _move(src: Path, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    n = 1
    while dest.exists():  # ชื่อซ้ำใน Archive -> เติมเลขต่อท้าย
        dest = dest_dir / f"{src.stem}_{n}{src.suffix}"
        n += 1
    shutil.move(str(src), str(dest))
    return dest


def _free_name(d: Path, stem: str, suffix: str) -> Path:
    dest, n = d / f"{stem}{suffix}", 1
    while dest.exists():
        dest = d / f"{stem}_{n}{suffix}"
        n += 1
    return dest


def folder_files(d: Path) -> list[Path]:
    """ภาพในโฟลเดอร์ เรียงตามลำดับคิว (เวลาแก้ไขไฟล์ เก่าสุดก่อน)"""
    d.mkdir(parents=True, exist_ok=True)
    return sorted((f for f in d.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXT
                   and not f.name.startswith(".")), key=lambda f: f.stat().st_mtime)


def inbox_files() -> list[Path]:
    return folder_files(inbox_dir())


def save_upload(name: str, data: bytes) -> Path:
    """บันทึกไฟล์ที่อัปโหลดเข้า Inbox (ต่อท้ายคิว) ชื่อซ้ำจะเติมเลข"""
    p = Path(Path(name).name)  # ทิ้ง path ที่ติดมากับชื่อไฟล์
    if p.suffix.lower() not in IMAGE_EXT:
        raise ValueError(f"{p.name}: รองรับเฉพาะ {', '.join(sorted(IMAGE_EXT))}")
    d = inbox_dir()
    d.mkdir(parents=True, exist_ok=True)
    dest = _free_name(d, p.stem or "image", p.suffix.lower())
    dest.write_bytes(data)
    return dest


def move_to_front(path: Path) -> None:
    """ให้ภาพนี้ถูกโพสต์ก่อนภาพอื่นใน Inbox"""
    files = inbox_files()
    first = files[0].stat().st_mtime if files else path.stat().st_mtime
    t = min(first, path.stat().st_mtime) - 1
    os.utime(path, (t, t))


def remove_from_inbox(path: Path) -> Path:
    """เอาภาพออกจากคิว (ย้ายไป rejected ไม่ลบทิ้ง)"""
    return _move(path, rejected_dir())


def back_to_inbox(path: Path) -> Path:
    """ย้ายภาพกลับเข้าคิว (ต่อท้าย)"""
    dest = _move(path, inbox_dir())
    os.utime(dest, None)
    return dest


def _source_of(path: Path) -> tuple[bytes, dict, str | None]:
    """ต้นฉบับของภาพใน Inbox: (bytes ต้นฉบับ, meta ของไฟล์ปัจจุบัน, ชื่อต้นฉบับใน originals หรือ None)"""
    import watermark

    data = path.read_bytes()
    meta = watermark.read_meta(data)
    orig = originals_dir() / meta["orig"] if meta["orig"] else None
    if orig and orig.is_file():
        return orig.read_bytes(), meta, orig.name
    return data, meta, None


def _replace_in_inbox(src: Path, out: bytes, original: Path | None) -> Path:
    """เขียนผลลัพธ์แทนไฟล์เดิมใน Inbox (เป็น .jpg) ย้ายต้นฉบับไป originals ถ้ายังไม่ได้ย้าย คงลำดับคิว"""
    mtime = src.stat().st_mtime
    tmp = src.with_name(f".{src.stem}.tmp")
    tmp.write_bytes(out)  # เขียนให้เสร็จก่อนค่อยย้าย/ลบ ถ้าพังกลางทางไฟล์เดิมยังอยู่
    if original is not None:
        shutil.move(str(src), str(original))
        dest = _free_name(src.parent, src.stem, ".jpg")
    elif src.suffix.lower() == ".jpg":
        dest = src
    else:
        src.unlink()
        dest = _free_name(src.parent, src.stem, ".jpg")
    tmp.replace(dest)
    os.utime(dest, (mtime, mtime))
    return dest


def bake_watermark(src: Path, cfg: dict | None = None) -> Path | None:
    """ใส่ลายน้ำลงไฟล์ใน Inbox: ต้นฉบับย้ายไป originals แล้วเขียนภาพมีลายน้ำ (.jpg) ไว้แทน
    คืน path ภาพใหม่ หรือ None ถ้าภาพนี้มีลายน้ำแล้ว"""
    import watermark

    data = src.read_bytes()
    meta = watermark.read_meta(data)
    if meta["wm"]:
        return None
    if meta["orig"] and (originals_dir() / meta["orig"]).is_file():  # แต่งฟิลเตอร์ไว้แล้ว ต้นฉบับเก็บอยู่แล้ว
        return _replace_in_inbox(src, watermark.apply(data, cfg), None)
    od = originals_dir()
    od.mkdir(parents=True, exist_ok=True)
    original = _free_name(od, src.stem, src.suffix)
    return _replace_in_inbox(src, watermark.apply(data, cfg, source_name=original.name), original)


def apply_filter(src: Path, params: dict, name: str, wm_cfg: dict | None = None) -> Path:
    """ใส่ฟิลเตอร์ให้ภาพใน Inbox โดยแต่งจากต้นฉบับเสมอ (เปลี่ยนฟิลเตอร์กี่ครั้งก็ไม่เสียคุณภาพสะสม)
    ภาพที่มีลายน้ำอยู่แล้ว จะใส่ลายน้ำให้ใหม่ทับฟิลเตอร์ (ลายน้ำไม่ติดสีฟิลเตอร์)"""
    import filters
    import watermark

    base, meta, orig_name = _source_of(src)
    od = originals_dir()
    od.mkdir(parents=True, exist_ok=True)
    original = None if orig_name else _free_name(od, src.stem, src.suffix)
    img, icc = filters.render_bytes(base, params)
    new_meta = {"wm": False, "filter": "" if filters.is_identity(params) else name,
                "orig": orig_name or original.name}
    out = watermark.save_jpeg(img, new_meta, icc)
    if meta["wm"]:
        out = watermark.apply(out, wm_cfg)
    return _replace_in_inbox(src, out, original)


def restore_originals() -> tuple[int, int]:
    """เอาต้นฉบับกลับเข้า Inbox แทนภาพที่ใส่ลายน้ำ (ใช้ตอนอยากเปลี่ยนลายน้ำ)
    คืน (จำนวนที่คืน, ต้นฉบับที่ภาพลายน้ำไม่อยู่ใน Inbox แล้ว เช่นโพสต์ไปแล้ว จึงเก็บไว้ที่เดิม)"""
    import watermark

    od = originals_dir()
    restored = 0
    for f in inbox_files():
        name = watermark.original_name(f.read_bytes())
        if name and (od / name).is_file():
            mtime = f.stat().st_mtime
            f.unlink()
            back = _move(od / name, inbox_dir())
            os.utime(back, (mtime, mtime))
            restored += 1
    kept = sum(1 for o in od.iterdir() if o.is_file() and o.suffix.lower() in IMAGE_EXT) if od.exists() else 0
    return restored, kept


def ready() -> bool:
    if source() == "drive":
        return (bool(os.getenv("DRIVE_INBOX_FOLDER_ID")) and bool(os.getenv("DRIVE_ARCHIVE_FOLDER_ID"))
                and (ROOT / os.getenv("GOOGLE_TOKEN_FILE", "token.json")).exists())
    return True
