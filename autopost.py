"""ลงรูปจาก Google Drive พร้อมแคปชันจาก Claude ตามเวลาที่คนดูเล่นเยอะ แล้วเรียนรู้จากยอดไลก์/คอมเมนต์

คำสั่ง:
  python autopost.py drive-login   # ล็อกอิน Google ครั้งแรก (สร้าง token.json)
  python autopost.py schedule      # หยิบรูปจาก Inbox ตั้งเวลาโพสต์ล่วงหน้า SCHEDULE_DAYS วัน แล้วย้ายรูปไป Archive
  python autopost.py collect       # ดึงยอด reaction / คอมเมนต์ / แชร์ ของโพสต์ที่ลงแล้ว
  python autopost.py analyze       # ให้ Claude สรุปว่าคนดูชอบภาพแบบไหน -> insights.md
  python autopost.py plan          # ดูเวลาโพสต์ที่ระบบเลือก (ไม่โพสต์)
  python autopost.py daily         # collect + analyze (สัปดาห์ละครั้ง) + schedule  <- ใช้ตัวนี้ตั้งรันทุกวัน
  เติม --dry-run กับ schedule/daily เพื่อดูว่าจะทำอะไรโดยไม่โพสต์และไม่ย้ายไฟล์

หลายเพจ (โปรไฟล์ในโฟลเดอร์ profiles/):
  python autopost.py daily --profile <ชื่อโฟลเดอร์>   # ทำเฉพาะเพจนี้
  python autopost.py daily --all                     # ทำทีละเพจจนครบทุกเพจ
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import profiles  # noqa: E402  (โหลด .env ก่อน import โมดูลที่อ่าน env)
import timing  # noqa: E402

TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Bangkok"))


# ค่าของเพจ อ่านทุกครั้งที่ใช้ (เปลี่ยนเพจในหน้า UI แล้วมีผลทันที)
def _int(key: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(os.getenv(key, str(default)))))
    except ValueError:
        return default


def log_path() -> Path:
    return Path(os.getenv("POST_LOG") or "data/posts.json")


def insights_path() -> Path:
    return Path(os.getenv("INSIGHTS_FILE") or "insights.md")


def posts_per_day() -> int:
    return _int("POSTS_PER_DAY", 5, 1, 24)


def schedule_days() -> int:
    """ตั้งโพสต์ล่วงหน้ากี่วัน (Facebook ได้ไม่เกิน 30 วัน)"""
    return _int("SCHEDULE_DAYS", 1, 1, 28)


def disclosure() -> str:
    return os.getenv("AI_DISCLOSURE", "#AIart #AIgenerated").strip()


def with_disclosure(caption: str) -> str:
    """ต่อป้าย AI ท้ายแคปชัน: ถ้าบรรทัดสุดท้ายเป็นแฮชแท็กอยู่แล้ว ใส่ต่อในบรรทัดเดียวกัน"""
    caption, tag_line = caption.rstrip(), disclosure()
    if not tag_line:
        return caption
    have = {w.lower() for w in caption.split()}
    tags = " ".join(t for t in tag_line.split() if t.lower() not in have)
    if not tags:
        return caption
    last = caption.rsplit("\n", 1)[-1].split()
    if last and all(w.startswith("#") for w in last):
        return f"{caption} {tags}"
    return f"{caption}\n\n{tags}"
FB_MAX_BYTES = 8 * 1024 * 1024
SETTLE = timedelta(hours=48)       # ยอดถือว่านิ่งหลังจากนี้
TRACK_FOR = timedelta(days=14)     # เลิกอัปเดตยอดหลังจากนี้
ANALYZE_EVERY = timedelta(days=7)
MIN_POSTS_TO_ANALYZE = 10


# ---------- บันทึกโพสต์ ----------
def load_log() -> list[dict]:
    p = log_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def save_log(log: list[dict]) -> None:
    p = log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def now() -> datetime:
    return datetime.now(TZ)


def page_id() -> str:
    return os.getenv("FB_PAGE_ID", "")


def this_page(log: list[dict]) -> list[dict]:
    """โพสต์ของเพจที่ตั้งค่าอยู่ (โพสต์เก่าที่ไม่ได้บันทึกเพจไว้ นับเป็นของเพจนี้)"""
    pid = page_id()
    return [r for r in log if r.get("page_id", pid) == pid]


def active(log: list[dict]) -> list[dict]:
    """โพสต์ที่ยังกันไม่ให้ตั้งซ้ำ: ของเพจนี้ และยังไม่ถูกล้างประวัติ"""
    return [r for r in this_page(log) if not r.get("cleared")]


def measured(log: list[dict]) -> list[dict]:
    """โพสต์ของเพจนี้ที่ยอดนิ่งแล้ว ใช้เรียนรู้เวลา/ความชอบ (รวมที่ล้างประวัติแล้ว เพราะยอดยังใช้ได้)"""
    cutoff = now() - SETTLE
    return [r for r in this_page(log)
            if r.get("stats") and datetime.fromisoformat(r["publish_at_local"]) <= cutoff]


def clear_history() -> tuple[int, int]:
    """ล้างประวัติของเพจนี้: รูปและช่วงเวลาเดิมตั้งโพสต์ใหม่ได้ ยอดเดิมยังเก็บไว้ใช้เรียนรู้
    คืน (จำนวนที่ล้าง, จำนวนที่ยังตั้งเวลาค้างอยู่บน Facebook)"""
    log, t = load_log(), now()
    targets = active(log)
    for r in targets:
        r["cleared"] = True
        r["cleared_at"] = t.isoformat()
    save_log(log)
    upcoming = sum(datetime.fromisoformat(r["publish_at_local"]) > t for r in targets)
    return len(targets), upcoming


def record_key(r: dict) -> str:
    return r.get("photo_id") or r.get("post_id") or f"{r.get('filename')}@{r.get('publish_at_local')}"


def delete_posts(keys: list[str], back_to_queue: bool = True) -> tuple[int, list[str]]:
    """ลบโพสต์บน Facebook (โพสต์แล้วหรือที่ตั้งเวลาไว้) แล้วเอาออกจากบันทึก
    back_to_queue = ย้ายภาพจาก Archive กลับเข้าคิวเพื่อโพสต์ใหม่ได้
    คืน (จำนวนที่ลบสำเร็จ, ข้อความ error)"""
    import facebook
    import images

    log, keys_set = load_log(), set(keys)
    keep, done, errors = [], 0, []
    for r in log:
        if record_key(r) not in keys_set:
            keep.append(r)
            continue
        try:
            for oid in dict.fromkeys(i for i in (r.get("post_id"), r.get("photo_id")) if i):
                facebook.delete(oid)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{r.get('filename')}: {e}")
            keep.append(r)
            continue
        done += 1
        if back_to_queue and str(r.get("drive_file_id", "")).startswith("local:"):
            src = images.archive_dir() / (r.get("archived_as") or r.get("filename", ""))
            if src.is_file():
                images.back_to_inbox(src)
    save_log(keep)
    return done, errors


# ---------- schedule ----------
def fit_for_facebook(image: bytes, name: str) -> tuple[bytes, str]:
    if len(image) <= FB_MAX_BYTES:
        return image, name
    from PIL import Image

    img = Image.open(io.BytesIO(image))
    icc = img.info.get("icc_profile")
    img.thumbnail((2048, 2048), Image.LANCZOS)  # 2048 = ขนาดที่ Facebook ใช้แสดงสูงสุดอยู่แล้ว
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92, subsampling=0, optimize=True, icc_profile=icc)
    return buf.getvalue(), Path(name).stem + ".jpg"


def drop_deleted(log: list[dict]) -> list[dict]:
    """เอาโพสต์ที่ถูกลบบน Facebook ออกจากบันทึก ช่วงเวลาและรูปนั้นจะว่างให้ตั้งใหม่ได้
    เช็กเฉพาะโพสต์ที่ยังไม่ถึงเวลา หรือเพิ่งโพสต์ไม่เกิน 3 วัน"""
    import facebook

    if not os.getenv("FB_PAGE_TOKEN"):
        return log
    recent = now() - timedelta(days=3)
    keep, dropped = [], []
    mine = {id(r) for r in active(log)}  # เช็กเฉพาะโพสต์ของเพจนี้ token เพจอื่นเช็กไม่ได้
    for r in log:
        if id(r) in mine and datetime.fromisoformat(r["publish_at_local"]) >= recent:
            ids = [i for i in (r.get("post_id"), r.get("photo_id")) if i]
            if ids and any(facebook.exists(i) is False for i in ids):
                dropped.append(r)
                continue
        keep.append(r)
    if dropped:
        save_log(keep)
        print(f"🗑️ พบ {len(dropped)} โพสต์ที่ถูกลบบน Facebook — เอาออกจากบันทึกแล้ว "
              "(รูปพวกนี้ถ้าย้ายกลับ Inbox จะถูกตั้งโพสต์ใหม่ได้)")
        for r in dropped:
            print(f"   - {r['filename']} ({r['publish_at_local'][:16].replace('T', ' ')})")
    return keep


def cmd_schedule(dry_run: bool) -> None:
    import ai
    import facebook
    import images
    import watermark

    log = drop_deleted(load_log())
    slots = timing.next_window(now(), posts_per_day(), measured(log), days=schedule_days())
    taken = [datetime.fromisoformat(r["publish_at_local"]) for r in active(log)]
    slots = [(dt, why) for dt, why in slots
             if all(abs(dt - t) > timedelta(minutes=45) for t in taken)]
    if not slots:
        print("ไม่มีช่วงเวลาว่างที่ต้องตั้งโพสต์")
        return

    used = {r["drive_file_id"] for r in active(log)}
    queue = [f for f in images.list_inbox(len(slots) + len(used) + 20) if f["id"] not in used]
    if len(queue) < len(slots):
        print(f"⚠️ รูปใน Inbox มี {len(queue)} รูป แต่มี {len(slots)} ช่วงเวลา", file=sys.stderr)

    if not dry_run:
        missing = facebook.missing_scopes()
        if missing:
            print(f"⛔ Facebook token ยังไม่มีสิทธิ์ {', '.join(sorted(missing))} — ยังไม่ได้ส่งรูปให้ AI "
                  "(ไม่เสียเงิน) แก้สิทธิ์ของแอปแล้วเชื่อมเพจใหม่ในแท็บ ⚙️ ตั้งค่า")
            return

    failures, si, qi = 0, 0, 0
    while si < len(slots) and qi < len(queue):
        (dt, why), f = slots[si], queue[qi]
        qi += 1  # รูปถัดไป; ช่วงเวลาจะเลื่อนเมื่อโพสต์สำเร็จเท่านั้น
        if failures >= 3:
            print("⛔ ผิดพลาดติดกัน 3 รูป หยุดก่อน — แก้ตามข้อความ error ด้านบนแล้วลองใหม่ (รูปยังอยู่ใน Inbox)")
            break
        print(f"\n=== {dt:%Y-%m-%d %H:%M} ({why}) ← {f['name']}")
        try:
            raw = images.read(f["id"])
            result = ai.caption_image(raw)
            if result.skip:
                where = None if dry_run else images.reject(f["id"])
                print(f"🚫 ไม่โพสต์ภาพนี้: {result.skip_reason}"
                      + (f" — ย้ายไป {where}" if where else ""), flush=True)
                continue
            caption = with_disclosure(result.caption)
            print(caption)
            if dry_run:
                failures, si = 0, si + 1
                continue
            name = f["name"]
            if watermark.enabled():
                raw, name = watermark.apply(raw), Path(name).stem + ".jpg"
            image, name = fit_for_facebook(raw, name)
            fb = facebook.schedule_photo(image, name, caption, int(dt.timestamp()))
            failures, si = 0, si + 1
        except facebook.FacebookError as e:
            print(f"❌ Facebook ไม่รับ: {e}", flush=True)
            if e.fatal:
                print("⛔ เป็นปัญหาเรื่อง token/สิทธิ์ของแอป ทุกรูปจะเจอเหมือนกัน หยุดก่อน (รูปยังอยู่ใน Inbox)")
                break
            failures += 1
            continue
        except Exception as e:  # noqa: BLE001 - ข้ามรูปนี้ ทำรูปต่อไป
            print(f"❌ ไม่สำเร็จ: {e}", flush=True)
            failures += 1
            continue

        log.append({
            "page_id": page_id(),
            "drive_file_id": f["id"],
            "filename": f["name"],
            "photo_id": fb.get("id"),
            "post_id": fb.get("post_id"),
            "publish_at_local": dt.isoformat(),
            "slot_reason": why,
            "caption": caption,
            "tags": result.tags.model_dump(),
            "stats": None,
            "engagement": None,
        })
        save_log(log)  # บันทึกก่อนย้ายไฟล์ จะได้ไม่โพสต์รูปซ้ำแม้ย้ายไม่สำเร็จ
        try:
            if archived := images.archive(f["id"]):
                log[-1]["archived_as"] = archived
                save_log(log)
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ ตั้งโพสต์แล้วแต่ย้ายไป Archive ไม่สำเร็จ: {e}", flush=True)
        print(f"✅ ตั้งเวลาแล้ว (photo_id={fb.get('id')})")


# ---------- collect ----------
def cmd_collect() -> None:
    import facebook

    log, t = load_log(), now()
    updated = 0
    for r in this_page(log):
        published = datetime.fromisoformat(r["publish_at_local"])
        if published > t - timedelta(hours=1) or published < t - TRACK_FOR - timedelta(days=1):
            continue
        obj = r.get("post_id") or r.get("photo_id")
        try:
            r["stats"] = facebook.get_stats(obj, is_post=bool(r.get("post_id")))
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ ดึงยอด {obj} ไม่ได้: {e}", file=sys.stderr)
            continue
        r["engagement"] = timing.engagement(r["stats"])
        r["stats_updated_at"] = t.isoformat()
        updated += 1
    save_log(log)
    print(f"อัปเดตยอด {updated} โพสต์")


# ---------- analyze ----------
def insights_age() -> timedelta:
    p = insights_path()
    if not p.exists():
        return timedelta.max
    return now() - datetime.fromtimestamp(p.stat().st_mtime, TZ)


def cmd_analyze() -> None:
    import ai

    data = measured(load_log())
    if len(data) < MIN_POSTS_TO_ANALYZE:
        print(f"ยังมีโพสต์ที่วัดผลได้แค่ {len(data)} โพสต์ (ต้องการ {MIN_POSTS_TO_ANALYZE}) — ข้ามการวิเคราะห์")
        return
    report = ai.analyze(data)
    insights_path().parent.mkdir(parents=True, exist_ok=True)
    insights_path().write_text(
        f"# สิ่งที่คนดูชอบ (อัปเดต {now():%Y-%m-%d}, จาก {len(data)} โพสต์)\n\n{report}\n\n"
        f"## ช่วงเวลาโพสต์ (คำนวณจากยอดจริง)\n{timing.summary(data)}\n",
        encoding="utf-8",
    )
    print(f"เขียน {insights_path()} แล้ว")


def cmd_plan() -> None:
    data = measured(load_log())
    print(timing.summary(data), "\n")
    for dt, why in timing.next_window(now(), posts_per_day(), data, days=schedule_days()):
        print(f"{dt:%Y-%m-%d %H:%M}  ({why})")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["drive-login", "schedule", "collect", "analyze", "plan", "daily",
                                           "clear-history"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--profile", help="ชื่อโฟลเดอร์โปรไฟล์เพจใน profiles/")
    p.add_argument("--all", action="store_true", help="ทำทุกเพจ")
    a = p.parse_args()

    slugs = profiles.all_slugs()  # ไม่มีโปรไฟล์ = ทำงานแบบเดิม (เพจเดียว ค่าใน .env) เช่นบน GitHub Actions
    if a.all and slugs:
        import subprocess
        failed = 0
        for slug in slugs:
            print(f"\n########## {profiles.display_name(slug)} ##########", flush=True)
            rc = subprocess.run([sys.executable, __file__, a.command, "--profile", slug,
                                 *(["--dry-run"] if a.dry_run else [])]).returncode
            failed += rc != 0
        sys.exit(1 if failed else 0)
    if a.profile:
        if a.profile not in slugs:
            sys.exit(f"ไม่มีโปรไฟล์ {a.profile} (มี: {', '.join(slugs) or '-'})")
        profiles.activate(a.profile)
    elif slugs:
        if len(slugs) > 1 and a.command != "drive-login":
            sys.exit(f"มีหลายเพจ ระบุ --profile <ชื่อ> หรือ --all (มี: {', '.join(slugs)})")
        profiles.activate(slugs[0])

    if a.command == "drive-login":
        import drive
        drive.login()
    elif a.command == "schedule":
        cmd_schedule(a.dry_run)
    elif a.command == "collect":
        cmd_collect()
    elif a.command == "analyze":
        cmd_analyze()
    elif a.command == "clear-history":
        n, upcoming = clear_history()
        print(f"ล้างประวัติแล้ว {n} โพสต์ — รูปเดิมตั้งโพสต์ใหม่ได้"
              + (f" (ยังมี {upcoming} โพสต์ตั้งเวลาค้างบน Facebook ลบที่ Facebook ด้วยถ้าไม่อยากให้ขึ้นซ้ำ)"
                 if upcoming else ""))
    elif a.command == "plan":
        cmd_plan()
    elif a.command == "daily":
        if not a.dry_run:
            cmd_collect()
            if insights_age() >= ANALYZE_EVERY:
                cmd_analyze()
        cmd_schedule(a.dry_run)


if __name__ == "__main__":
    main()
