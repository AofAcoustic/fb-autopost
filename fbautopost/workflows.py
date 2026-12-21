"""Use cases. Each public workflow records a run in the database and returns a :class:`Report`
instead of printing, so the UI, the background worker and the CLI share exactly the same code.
"""
from __future__ import annotations

import os
import socket
import traceback
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import timing
from .ai import AIError, CaptionContext, CaptionResult
from .context import AppContext
from .facebook import FacebookError, PageClient
from .imaging.meta import fit_for_facebook
from .library import image_key
from .models import NewPost, Page, Post

SETTLE = timedelta(hours=48)        # stats are considered final after this
TRACK_FOR = timedelta(days=14)      # stop refreshing stats after this
ANALYZE_EVERY = timedelta(days=7)
MIN_POSTS_TO_ANALYZE = 10
SLOT_CLEARANCE = timedelta(minutes=45)  # never schedule this close to an existing post
RECONCILE_WINDOW = timedelta(days=3)
MAX_CONSECUTIVE_FAILURES = 3
PAGE_LOCK_TTL = 30 * 60

OWNER = f"{socket.gethostname()}:{os.getpid()}"  # identifies this process (worker lease)


class Busy(RuntimeError):
    """Another run holds this page's lock."""


@dataclass
class Report:
    kind: str
    page_id: str | None
    status: str = "ok"          # ok | warning | error | skipped
    summary: str = ""
    lines: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    keep_lock: Callable[[], bool] = field(default=lambda: True, repr=False)  # extends the page lock

    def log(self, msg: str) -> None:
        self.lines.append(msg)

    def warn(self, msg: str) -> None:
        self.lines.append(f"⚠️ {msg}")
        if self.status == "ok":
            self.status = "warning"

    def fail(self, msg: str) -> None:
        self.lines.append(f"❌ {msg}")
        self.status = "error"

    def skip(self, msg: str) -> Report:
        self.status, self.summary = "skipped", msg
        return self

    @property
    def ok(self) -> bool:
        return self.status in ("ok", "warning", "skipped")

    @property
    def text(self) -> str:
        return "\n".join(([self.summary] if self.summary else []) + self.lines)


@contextmanager
def recorded(ctx: AppContext, kind: str, page_id: str | None, trigger: str = "manual",
             lock: bool = False) -> Iterator[Report]:
    """Record a run; optionally hold the page lock. Unexpected exceptions become an error report."""
    lock_name = f"page:{page_id}"
    owner = f"{OWNER}:{uuid.uuid4().hex}"  # per run: the UI and the worker share one process
    if lock and not ctx.repo.acquire(lock_name, owner, PAGE_LOCK_TTL):
        raise Busy("เพจนี้กำลังทำงานอยู่ (ตั้งโพสต์/ลบโพสต์) รอสักครู่แล้วลองใหม่")
    run_id = ctx.repo.start_run(kind, page_id, trigger)
    report = Report(kind, page_id)
    if lock:
        report.keep_lock = lambda: ctx.repo.acquire(lock_name, owner, PAGE_LOCK_TTL)
    try:
        yield report
    except Exception as e:  # noqa: BLE001 - recorded, then surfaced through the report
        report.fail(f"{type(e).__name__}: {e}")
        report.data["traceback"] = traceback.format_exc()
        report.summary = report.summary or "ทำงานไม่สำเร็จ"
    finally:
        ctx.repo.finish_run(run_id, report.status, report.summary, report.lines)
        if lock:
            ctx.repo.release(lock_name, owner)


# ---------------------------------------------------------------- helpers
def with_disclosure(caption: str, disclosure: str) -> str:
    """Append the AI disclosure tags; on the same line when the caption ends with hashtags."""
    caption, tag_line = caption.rstrip(), disclosure.strip()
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


def samples(posts: list[Post]) -> list[timing.Sample]:
    return [(p.scheduled_at, p.engagement) for p in posts if p.stats is not None]


def measured(ctx: AppContext, page: Page) -> list[Post]:
    return ctx.repo.measured_posts(page.id, ctx.now() - SETTLE)


def caption_context(page: Page) -> CaptionContext:
    return CaptionContext(style=page.style, insights=page.insights, language=page.settings.language)


def open_slots(ctx: AppContext, page: Page) -> list[tuple[datetime, str]]:
    """Upcoming slots that have no post yet."""
    s = page.settings
    slots = timing.next_window(ctx.now(), s.posts_per_day, samples(measured(ctx, page)), days=s.schedule_days)
    taken = [p.scheduled_at for p in ctx.repo.active_posts(page.id)]
    return [(dt, why) for dt, why in slots if all(abs(dt - t) > SLOT_CLEARANCE for t in taken)]


def plan(ctx: AppContext, page: Page) -> tuple[str, list[tuple[datetime, str]], list[tuple[datetime, str]]]:
    """(timing summary, all planned slots, slots still open)."""
    s = page.settings
    data = samples(measured(ctx, page))
    return (timing.summary(data),
            timing.next_window(ctx.now(), s.posts_per_day, data, days=s.schedule_days),
            open_slots(ctx, page))


def _reconcile(ctx: AppContext, page: Page, fb: PageClient, report: Report) -> int:
    """Forget posts deleted on Facebook (upcoming or published in the last 3 days),
    freeing their slot. Their image stays in the archive."""
    since = ctx.now() - RECONCILE_WINDOW
    dropped = []
    for p in ctx.repo.active_posts(page.id):
        if p.scheduled_at >= since and p.fb_ids and any(fb.exists(i) is False for i in p.fb_ids):
            ctx.repo.delete_post(p.id)
            dropped.append(p)
    if dropped:
        report.log(f"🗑️ พบ {len(dropped)} โพสต์ที่ถูกลบบน Facebook — เอาออกจากบันทึกแล้ว ช่วงเวลานั้นว่างให้ตั้งใหม่")
        for p in dropped:
            report.log(f"   - {p.image_name} ({p.scheduled_at:%Y-%m-%d %H:%M})")
    return len(dropped)


# ---------------------------------------------------------------- schedule
def schedule(ctx: AppContext, page_id: str, *, dry_run: bool = False, trigger: str = "manual") -> Report:
    """Fill open slots: caption each queued image with AI, upload it as a scheduled Facebook post
    and move it to the archive."""
    # a preview is recorded separately so it never postpones the automatic schedule
    with recorded(ctx, "preview" if dry_run else "schedule", page_id, trigger, lock=not dry_run) as report:
        page = ctx.repo.require_page(page_id)
        _schedule(ctx, page, report, dry_run)
    return report


def _schedule(ctx: AppContext, page: Page, report: Report, dry_run: bool) -> None:
    if not page.connected and not dry_run:
        report.fail("เพจนี้ยังไม่ได้เชื่อม Facebook")
        report.summary = "ยังไม่ได้เชื่อม Facebook"
        return
    fb = ctx.facebook(page) if page.connected else None
    if fb:
        _reconcile(ctx, page, fb, report)

    slots = open_slots(ctx, page)
    if not slots:
        report.skip("ไม่มีช่วงเวลาว่างที่ต้องตั้งโพสต์")
        return
    lib = ctx.library(page)
    used = {p.image_key for p in ctx.repo.active_posts(page.id)}
    queue = [f for f in lib.queue() if image_key(f) not in used]
    if not queue:
        report.warn(f"ไม่มีรูปในคิว แต่มี {len(slots)} ช่วงเวลาว่าง — อัปโหลดรูปเพิ่มที่หน้า คลังภาพ")
        report.summary = "รูปในคิวหมด"
        return
    if len(queue) < len(slots):
        report.warn(f"รูปในคิวมี {len(queue)} รูป แต่มี {len(slots)} ช่วงเวลา")

    if fb and not dry_run:
        missing = fb.missing_scopes()
        if missing:
            report.fail(f"Facebook token ยังไม่มีสิทธิ์ {', '.join(sorted(missing))} — ยังไม่ได้ส่งรูปให้ AI "
                        "(ไม่เสียเงิน) แก้สิทธิ์ของแอปแล้วเชื่อมเพจใหม่ที่หน้า ตั้งค่าระบบ")
            report.summary = "token ไม่มีสิทธิ์โพสต์"
            return

    try:
        provider = ctx.ai(page.settings.ai_provider)
    except AIError as e:
        report.fail(str(e))
        report.summary = "ยังตั้งค่า AI ไม่ครบ"
        return
    cctx = caption_context(page)
    wm = lib.watermarker(page.settings.watermark)

    done = rejected = failures = 0
    si = qi = 0
    while si < len(slots) and qi < len(queue):
        (dt, why), f = slots[si], queue[qi]
        qi += 1  # the slot only advances on success
        if failures >= MAX_CONSECUTIVE_FAILURES:
            report.fail(f"ผิดพลาดติดกัน {MAX_CONSECUTIVE_FAILURES} รูป หยุดก่อน — รูปยังอยู่ในคิว")
            break
        if not report.keep_lock():
            report.fail("มีงานอื่นเข้ามาทำเพจนี้แทน หยุดก่อน")
            break
        report.log(f"— {dt:%Y-%m-%d %H:%M} ({why}) ← {f.name}")
        try:
            raw = f.read_bytes()
            key = image_key(f)
            result = provider.caption(raw, cctx)
            if result.skip:
                where = None if dry_run else lib.reject(f)
                rejected += 1
                report.log(f"🚫 ไม่โพสต์ภาพนี้: {result.skip_reason}" + (" — ย้ายไปภาพที่เอาออก" if where else ""))
                continue
            caption = with_disclosure(result.caption, page.settings.disclosure)
            report.log(caption)
            if dry_run:
                failures, si, done = 0, si + 1, done + 1
                continue
            name = f.name
            if wm.enabled:
                raw, name = wm.apply(raw), Path(name).stem + ".jpg"
            image, name = fit_for_facebook(raw, name)
            res = fb.schedule_photo(image, name, caption, int(dt.timestamp()))
            failures, si = 0, si + 1
        except FacebookError as e:
            report.warn(f"Facebook ไม่รับ: {e}")
            if e.fatal:
                report.fail("เป็นปัญหาเรื่อง token/สิทธิ์ของแอป ทุกรูปจะเจอเหมือนกัน หยุดก่อน (รูปยังอยู่ในคิว)")
                break
            failures += 1
            continue
        except Exception as e:  # noqa: BLE001 - skip this image, try the next one
            report.warn(f"ไม่สำเร็จ: {e}")
            failures += 1
            continue

        # Save the post before moving the file so it can never be posted twice.
        post = ctx.repo.add_post(NewPost(
            page_id=page.id, image_name=f.name, image_key=key, fb_photo_id=res.get("id"),
            fb_post_id=res.get("post_id"), scheduled_at=dt, slot_reason=why, caption=caption,
            tags=result.tags.model_dump()))
        done += 1
        try:
            ctx.repo.set_archived(post.id, lib.archive_file(f))
        except Exception as e:  # noqa: BLE001
            report.warn(f"ตั้งโพสต์แล้วแต่ย้ายรูปไปคลังที่โพสต์แล้วไม่สำเร็จ: {e}")
        report.log(f"✅ ตั้งเวลาแล้ว {dt:%d/%m %H:%M}")

    verb = "จะตั้ง" if dry_run else "ตั้งเวลาแล้ว"
    report.summary = f"{verb} {done} โพสต์" + (f" · ไม่ผ่านกฎ {rejected} ภาพ" if rejected else "")
    report.data.update(done=done, rejected=rejected)
    if done == 0 and report.status == "ok" and rejected:
        report.status = "warning"


# ---------------------------------------------------------------- collect
def collect(ctx: AppContext, page_id: str, *, trigger: str = "manual") -> Report:
    """Refresh reactions / comments / shares of posts published 1 h – 15 days ago,
    and forget posts that were deleted on Facebook."""
    with recorded(ctx, "collect", page_id, trigger) as report:
        page = ctx.repo.require_page(page_id)
        if not page.connected:
            return report.skip("ยังไม่ได้เชื่อม Facebook")
        fb = ctx.facebook(page)
        _reconcile(ctx, page, fb, report)
        t = ctx.now()
        updated = failed = 0
        for p in ctx.repo.posts(page.id, since=t - TRACK_FOR - timedelta(days=1), until=t - timedelta(hours=1)):
            obj, is_post = p.stats_object
            if not obj:
                continue
            try:
                ctx.repo.save_stats(p.id, fb.get_stats(obj, is_post=is_post), t)
                updated += 1
            except Exception as e:  # noqa: BLE001
                failed += 1
                report.warn(f"ดึงยอด {p.image_name} ไม่ได้: {e}")
                if isinstance(e, FacebookError) and e.fatal:
                    break
        report.summary = f"อัปเดตยอด {updated} โพสต์" + (f" · ไม่สำเร็จ {failed}" if failed else "")
    return report


# ---------------------------------------------------------------- analyze
def analysis_due(ctx: AppContext, page: Page) -> bool:
    return page.insights_at is None or ctx.now() - page.insights_at >= ANALYZE_EVERY


def analyze(ctx: AppContext, page_id: str, *, trigger: str = "manual") -> Report:
    """Ask the AI what the audience likes; saved as the page's insights (used by captions)."""
    with recorded(ctx, "analyze", page_id, trigger) as report:
        page = ctx.repo.require_page(page_id)
        data = measured(ctx, page)
        if len(data) < MIN_POSTS_TO_ANALYZE:
            return report.skip(f"มีโพสต์ที่วัดผลได้ {len(data)}/{MIN_POSTS_TO_ANALYZE} โพสต์ — ยังวิเคราะห์ไม่ได้")
        text = ctx.ai(page.settings.ai_provider).analyze(data)
        t = ctx.now()
        insights = (f"# สิ่งที่คนดูชอบ (อัปเดต {t:%Y-%m-%d}, จาก {len(data)} โพสต์)\n\n{text}\n\n"
                    f"## ช่วงเวลาโพสต์ (คำนวณจากยอดจริง)\n{timing.summary(samples(data))}\n")
        ctx.repo.update_page(page.id, insights=insights, insights_at=t)
        report.summary = f"วิเคราะห์จาก {len(data)} โพสต์แล้ว"
    return report


# ---------------------------------------------------------------- daily cycle
def daily(ctx: AppContext, page_id: str, *, dry_run: bool = False, trigger: str = "manual") -> list[Report]:
    reports = []
    if not dry_run:
        reports.append(collect(ctx, page_id, trigger=trigger))
        page = ctx.repo.require_page(page_id)
        if analysis_due(ctx, page) and len(measured(ctx, page)) >= MIN_POSTS_TO_ANALYZE:
            reports.append(analyze(ctx, page_id, trigger=trigger))
    reports.append(schedule(ctx, page_id, dry_run=dry_run, trigger=trigger))
    return reports


# ---------------------------------------------------------------- delete / clear
def delete_posts(ctx: AppContext, page_id: str, post_ids: list[int], *, back_to_queue: bool = True,
                 trigger: str = "manual") -> Report:
    """Delete posts on Facebook (published or scheduled) and forget them.
    ``back_to_queue`` moves their images from the archive back to the queue."""
    with recorded(ctx, "delete", page_id, trigger, lock=True) as report:
        page = ctx.repo.require_page(page_id)
        fb = ctx.facebook(page) if page.connected else None
        lib = ctx.library(page)
        done = 0
        for pid in post_ids:
            p = ctx.repo.post(pid)
            if p is None or p.page_id != page.id:
                continue
            try:
                if p.fb_ids and fb is None:
                    raise FacebookError("เพจยังไม่ได้เชื่อม Facebook")
                for oid in p.fb_ids:
                    fb.delete(oid)
            except Exception as e:  # noqa: BLE001
                report.warn(f"{p.image_name}: {e}")
                continue
            ctx.repo.delete_post(p.id)
            done += 1
            if back_to_queue:
                lib.restore_from_archive(p.archived_as)
        report.summary = f"ลบแล้ว {done} โพสต์" + (" · ภาพกลับเข้าคิวแล้ว" if back_to_queue and done else "")
        report.data["done"] = done
        if done == 0 and post_ids:
            report.status = "error"
    return report


def clear_history(ctx: AppContext, page_id: str) -> Report:
    """Free all images and slots for re-posting. Stats are kept for learning."""
    with recorded(ctx, "clear", page_id) as report:
        n, upcoming = ctx.repo.clear_history(page_id)
        report.summary = f"ล้างประวัติแล้ว {n} โพสต์ — รูปเดิมตั้งโพสต์ใหม่ได้"
        if upcoming:
            report.warn(f"ยังมี {upcoming} โพสต์ตั้งเวลาค้างบน Facebook — ลบด้วยถ้าไม่อยากให้ขึ้นซ้ำ")
        report.data.update(cleared=n, upcoming=upcoming)
    return report


# ---------------------------------------------------------------- caption test (no posting, no run record)
def test_caption(ctx: AppContext, page: Page, image: bytes, provider: str | None = None) -> tuple[CaptionResult, str]:
    """Caption an image without posting. Returns (result, caption with disclosure)."""
    result = ctx.ai(provider or page.settings.ai_provider).caption(image, caption_context(page))
    return result, ("" if result.skip else with_disclosure(result.caption, page.settings.disclosure))
