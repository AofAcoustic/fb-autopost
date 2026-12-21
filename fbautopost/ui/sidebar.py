"""Sidebar shared by every view: page picker, quick actions and automation status."""
from __future__ import annotations

import streamlit as st

from .. import workflows
from ..ai import default_style
from ..models import PROVIDERS, Page
from ..worker import heartbeat_age
from . import state


def create_page(name: str, copy_from: Page | None, **fb) -> Page:
    ctx = state.app()
    settings = None
    style = default_style()
    if copy_from:
        settings = copy_from.settings.model_copy(deep=True)
        settings.automation.enabled = False
        settings.folders = {}
        style = copy_from.style
    page = ctx.repo.create_page(name, settings=settings, style=style, **fb)
    if copy_from and ctx.library(copy_from).logo.is_file():
        ctx.library(page).logo.write_bytes(ctx.library(copy_from).logo.read_bytes())
    return page


@st.dialog("➕ เพิ่มเพจ")
def add_page_dialog() -> None:
    all_pages = state.pages()
    with st.form("f_new_page", border=False):
        name = st.text_input("ชื่อเพจ", placeholder="เช่น Beach Babes")
        copy = st.selectbox("คัดลอกสไตล์และการตั้งค่าจาก", [None] + all_pages,
                            format_func=lambda p: "— เริ่มใหม่ —" if p is None else p.name,
                            help="คัดลอกสไตล์แคปชัน ลายน้ำ จำนวนโพสต์/วัน และ AI ที่ใช้ (ไม่คัดลอกเพจ Facebook และภาพ)")
        if st.form_submit_button("สร้าง", type="primary", icon=":material/add:"):
            page = create_page(name, copy)
            state.select_page(page.id)
            state.flash(f"สร้างเพจ {page.name} แล้ว — เชื่อม Facebook ที่หน้า ตั้งค่าเพจ")
            st.rerun()
    st.caption("มีหลายเพจใน Facebook? เพิ่มทีเดียวทุกเพจได้ที่หน้า ตั้งค่าระบบ → Facebook")


def problems(page: Page) -> list[str]:
    ctx = state.app()
    out = []
    if not page.connected:
        out.append("ยังไม่ได้เชื่อม Facebook")
    if not ctx.settings.has_key(page.settings.ai_provider):
        out.append(f"ยังไม่มี API key ของ {PROVIDERS[page.settings.ai_provider]}")
    return out


def render() -> Page | None:
    ctx = state.app()
    all_pages = state.pages()
    page = state.current_page()
    with st.sidebar:
        st.markdown("### 📄 เพจ")
        if all_pages:
            ids = [p.id for p in all_pages]
            pick = st.selectbox("เพจที่จัดการ", ids, index=ids.index(page.id), label_visibility="collapsed",
                                format_func=lambda i: next(p.name for p in all_pages if p.id == i))
            if pick != page.id:
                state.select_page(pick)
                st.rerun()
        if st.button("เพิ่มเพจ", icon=":material/add:", width="stretch"):
            add_page_dialog()
        if page is None:
            return None

        issues = problems(page)
        if issues:
            st.warning(" · ".join(issues))

        st.markdown("### 🎛️ สั่งงานเพจนี้")
        dry = st.toggle("ทดลองเท่านั้น", value=True, key="dry_run",
                        help="ไม่โพสต์ ไม่ย้ายไฟล์ แต่ยังเรียก AI เขียนแคปชัน (เสียค่า AI) · ปิดเมื่อพร้อมโพสต์จริง")
        st.caption(":orange-badge[โหมดทดลอง]" if dry else ":green-badge[โพสต์จริง]")
        if st.button("ตั้งเวลาโพสต์", icon=":material/event_upcoming:", type="primary", width="stretch",
                     disabled=bool(issues) and not dry,
                     help="หยิบภาพจากคิว ให้ AI เขียนแคปชัน แล้วตั้งเวลาบน Facebook ในช่วงเวลาที่ยังว่าง"):
            state.run_action(lambda: workflows.schedule(ctx, page.id, dry_run=dry), "กำลังตั้งเวลาโพสต์…")
        c1, c2 = st.columns(2)
        if c1.button("ดึงยอด", icon=":material/monitoring:", width="stretch", disabled=not page.connected):
            state.run_action(lambda: workflows.collect(ctx, page.id), "กำลังดึงยอดจาก Facebook…")
        if c2.button("วิเคราะห์", icon=":material/psychology:", width="stretch",
                     help="ให้ AI สรุปว่าคนดูเพจนี้ชอบภาพแบบไหน"):
            state.run_action(lambda: workflows.analyze(ctx, page.id), "AI กำลังวิเคราะห์…")

        st.markdown("### 🤖 อัตโนมัติ")
        auto = [p for p in all_pages if p.settings.automation.enabled]
        w = state.worker()
        age = heartbeat_age(ctx)
        if not auto:
            st.caption("ยังไม่ได้เปิดกับเพจไหน — เปิดได้ที่หน้า ภาพรวม หรือ ตั้งค่าเพจ")
        else:
            alive = w.is_alive() and age is not None and age < 300
            st.caption(("🟢 ทำงานอยู่" if alive else "🟠 รอเริ่ม") + f" · {len(auto)} เพจ"
                       + (f" · เช็กล่าสุด {int(age // 60)} นาทีที่แล้ว" if age is not None else ""))
            st.caption("ตั้งโพสต์ทุกชั่วโมง · ดึงยอดทุก 6 ชม. · วิเคราะห์สัปดาห์ละครั้ง (ทำงานเฉพาะตอนเปิดโปรแกรมไว้)")
    return page
