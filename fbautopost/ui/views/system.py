"""Settings shared by every page: AI keys, Facebook multi-page connection, updates."""
from __future__ import annotations

import subprocess

import streamlit as st

from ...ai import api_error
from ...config import ROOT
from .. import components as ui
from .. import connect, state


def render() -> None:
    ui.hero("⚙️", "ตั้งค่าระบบ", "ค่าที่ใช้ร่วมกันทุกเพจ — เก็บใน .env ที่โฟลเดอร์โปรแกรม (ไม่ขึ้น GitHub)")
    state.show_flash()
    ctx = state.app()
    s = ctx.settings
    any_key = bool(s.anthropic_api_key or s.xai_api_key)

    with st.expander(("✅ " if any_key else "❌ ") + "1. API key ของ AI", expanded=not any_key):
        st.caption("ใส่ได้ทั้งสองเจ้า แต่ละเพจเลือกเองว่าจะใช้เจ้าไหน (ตั้งค่าเพจ) · ช่องที่ตั้งไว้แล้วเว้นว่างได้ · "
                   "เปิดโปรแกรมทิ้งไว้ไม่เสียเงิน เสียเฉพาะตอนเขียนแคปชัน/วิเคราะห์")
        c_claude, c_grok = st.columns(2)
        with c_claude:
            st.markdown(("✅ " if s.anthropic_api_key else "") + "**Claude** — สร้างคีย์ที่ https://console.anthropic.com")
            with st.form("f_claude"):
                key = st.text_input("ANTHROPIC_API_KEY", type="password",
                                    placeholder="ตั้งไว้แล้ว — เว้นว่างเพื่อใช้ค่าเดิม" if s.anthropic_api_key else "sk-ant-…")
                model = st.text_input("ชื่อรุ่น", s.claude_model)
                c1, c2 = st.columns(2)
                save, test = c1.form_submit_button("บันทึก", type="primary"), c2.form_submit_button("ทดสอบ")
            if save:
                s.save({"ANTHROPIC_API_KEY": key, "CLAUDE_MODEL": model})
                state.done("บันทึกการตั้งค่า Claude แล้ว")
            if test:
                try:
                    import anthropic
                    anthropic.Anthropic(api_key=s.anthropic_api_key).models.retrieve(s.claude_model)
                    st.success("เชื่อมต่อ Claude ได้ ✅")
                except Exception as e:  # noqa: BLE001
                    st.error(f"เชื่อมต่อไม่ได้: {api_error(e)}")
        with c_grok:
            st.markdown(("✅ " if s.xai_api_key else "") + "**Grok** — สร้างคีย์ที่ https://console.x.ai")
            with st.form("f_grok"):
                gkey = st.text_input("XAI_API_KEY", type="password",
                                     placeholder="ตั้งไว้แล้ว — เว้นว่างเพื่อใช้ค่าเดิม" if s.xai_api_key else "xai-…")
                gmodel = st.text_input("ชื่อรุ่น (ต้องดูรูปได้ ดูชื่อใน console.x.ai → Models)", s.grok_model)
                c1, c2 = st.columns(2)
                gsave, gtest = c1.form_submit_button("บันทึก", type="primary"), c2.form_submit_button("ทดสอบ")
            if gsave:
                s.save({"XAI_API_KEY": gkey, "GROK_MODEL": gmodel})
                state.done("บันทึกการตั้งค่า Grok แล้ว")
            if gtest:
                try:
                    from openai import OpenAI

                    from ...ai import XAI_BASE_URL
                    m = OpenAI(api_key=s.xai_api_key, base_url=XAI_BASE_URL).models.retrieve(s.grok_model)
                    st.success(f"เชื่อมต่อ Grok ได้ ✅ (รุ่น {m.id})")
                except Exception as e:  # noqa: BLE001
                    st.error(f"เชื่อมต่อไม่ได้: {api_error(e)}")

    with st.expander("2. Facebook — เพิ่มหลายเพจทีเดียว / ต่ออายุ token"):
        st.caption("กรอกครั้งเดียว ได้รายชื่อทุกเพจที่คุณดูแล แล้วสร้างเพจในโปรแกรมให้ทุกเพจที่เลือก "
                   "หรืออัปเดต token ให้เพจที่มีอยู่แล้ว (ใช้ตอน token เสีย/เปลี่ยนสิทธิ์)")
        connect.add_pages("system")

    with st.expander("3. เวลาและอื่นๆ"):
        with st.form("f_misc"):
            tz = st.text_input("เขตเวลา (IANA)", s.get("TIMEZONE", "Asia/Bangkok"),
                               help="เช่น Asia/Bangkok — ใช้คำนวณเวลาโพสต์")
            graph = st.text_input("Facebook Graph API version", s.graph_version)
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                s.save({"TIMEZONE": tz, "FB_GRAPH_VERSION": graph})
                state.done("บันทึกแล้ว — ปิดแล้วเปิดโปรแกรมใหม่เพื่อใช้เขตเวลาใหม่")
        st.caption(f"ข้อมูลทั้งหมด (ฐานข้อมูล ภาพ ฟิลเตอร์) อยู่ที่ `{s.paths.data}` — สำรองโฟลเดอร์นี้โฟลเดอร์เดียวพอ")
        if st.button("เปิดโฟลเดอร์ข้อมูล", icon=":material/folder_open:"):
            ui.open_folder(s.paths.data)

    with st.expander("4. อัปเดตโปรแกรม"):
        if st.button("ดึงเวอร์ชันล่าสุดจาก GitHub", icon=":material/sync:"):
            with st.status("git pull", expanded=True):
                p = subprocess.run(["git", "pull", "--ff-only"], cwd=ROOT, capture_output=True, text=True)
                st.code((p.stdout + p.stderr).strip(), language=None)
            st.caption("อัปเดตแล้ว ปิดแล้วเปิดโปรแกรมใหม่ (start.bat) เพื่อใช้เวอร์ชันใหม่")
