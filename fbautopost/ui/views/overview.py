"""All pages at a glance, with per-page automation switches."""
from __future__ import annotations

from datetime import timedelta

import streamlit as st

from ... import workflows
from ...models import PROVIDERS
from .. import components as ui
from .. import state
from ..sidebar import problems


def summary(page) -> dict:
    ctx = state.app()
    now = ctx.now()
    posts = ctx.repo.posts(page.id, since=now - timedelta(days=7))
    upcoming = sorted(p.scheduled_at for p in posts if p.scheduled_at > now and p.cleared_at is None)
    week = [p for p in posts if p.scheduled_at <= now]
    eng = [p.engagement for p in week if p.engagement is not None]
    queue = len(ctx.library(page).queue())
    last = ctx.repo.runs(page.id, limit=1)
    return {"queue": queue, "upcoming": len(upcoming), "next": upcoming[0] if upcoming else None,
            "week": len(week), "eng": sum(eng) / len(eng) if eng else None,
            "days_left": queue / page.settings.posts_per_day, "last": last[0] if last else None}


def set_auto(page_id: str) -> None:
    ctx = state.app()
    page = ctx.repo.require_page(page_id)
    s = page.settings.model_copy(deep=True)
    s.automation.enabled = st.session_state[f"auto_{page_id}"]
    ctx.repo.save_settings(page_id, s)
    state.flash(f"{'เปิด' if s.automation.enabled else 'ปิด'}ระบบอัตโนมัติของ {page.name} แล้ว")


def render() -> None:
    ui.hero("📸", "FB AutoPose", "หลายเพจ · คลังภาพ · ลายน้ำ/ฟิลเตอร์ · AI เขียนแคปชัน · "
            "ตั้งเวลาโพสต์ช่วงที่คนดูเยอะที่สุด · เรียนรู้จากยอดจริง")
    state.show_flash()
    ctx = state.app()
    all_pages = state.pages()
    if not ui.need_page(all_pages[0] if all_pages else None):
        return
    current = state.current_page()

    top_l, top_r = st.columns([3, 1])
    top_l.caption("สวิตช์ 🤖 = ให้ระบบตั้งโพสต์/ดึงยอด/วิเคราะห์ให้เองขณะเปิดโปรแกรมไว้ · กด จัดการเพจนี้ เพื่อสลับเพจ")
    dry = st.session_state.get("dry_run", True)
    if len(all_pages) > 1 and top_r.button(f"รันประจำวันทุกเพจ ({len(all_pages)})" + (" · ทดลอง" if dry else ""), icon=":material/play_arrow:",
                                           width="stretch",
                                           help="ทีละเพจ: ดึงยอด + วิเคราะห์ (ถ้าถึงรอบ) + ตั้งเวลาโพสต์ · โหมดทดลองที่แถบซ้ายมีผลกับปุ่มนี้ด้วย"):
        def run_all():
            out = []
            for p in all_pages:
                if not problems(p):
                    try:
                        out += workflows.daily(ctx, p.id, dry_run=dry)
                    except workflows.Busy as e:
                        state.flash(f"{p.name}: {e}", "warning")
            return out or [workflows.Report("daily", None, "skipped", "ไม่มีเพจที่พร้อมทำงาน")]
        state.run_action(run_all, "กำลังทำงานทุกเพจ…")

    for start in range(0, len(all_pages), 3):
        cols = st.columns(3)
        for col, page in zip(cols, all_pages[start:start + 3]):
            r = summary(page)
            issues = problems(page)
            with col.container(border=True):
                head, tog = st.columns([3, 1])
                head.markdown(f"#### {'⚠️' if issues else '✅'} {page.name}"
                              + ("  \n:violet-badge[กำลังจัดการ]" if current and page.id == current.id else ""))
                tog.toggle("🤖", value=page.settings.automation.enabled, key=f"auto_{page.id}",
                           on_change=set_auto, args=(page.id,), disabled=bool(issues),
                           help="อัตโนมัติ" if not issues else "ตั้งค่าให้ครบก่อน: " + ", ".join(issues))
                if issues:
                    st.caption("ยังไม่ครบ: " + ", ".join(issues))
                m1, m2 = st.columns(2)
                m1.metric("รอในคิว", r["queue"], help=f"พอโพสต์ได้อีก {r['days_left']:.1f} วัน")
                m2.metric("ตั้งเวลาแล้ว", r["upcoming"])
                m3, m4 = st.columns(2)
                m3.metric("โพสต์ 7 วัน", r["week"])
                m4.metric("engagement เฉลี่ย", "—" if r["eng"] is None else f"{r['eng']:.0f}")
                st.caption(f"{PROVIDERS[page.settings.ai_provider]} · {page.settings.posts_per_day} โพสต์/วัน · ถัดไป "
                           + (f"{r['next']:%a %d %b %H:%M}" if r["next"] else "—")
                           + (" · ⚠️ ภาพใกล้หมด" if r["days_left"] < 1 else ""))
                if r["last"]:
                    last = r["last"]
                    st.caption(f"ล่าสุด: {ui.STATUS_ICON.get(last.status, '')} {ui.KIND_NAME.get(last.kind, last.kind)}"
                               f" {last.started_at:%d/%m %H:%M} — {last.summary}")
                if st.button("จัดการเพจนี้", key=f"go_{page.id}", icon=":material/arrow_forward:",
                             width="stretch"):
                    state.select_page(page.id)
                    st.switch_page(state.NAV["library"])
