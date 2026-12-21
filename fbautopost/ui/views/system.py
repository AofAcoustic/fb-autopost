"""Settings shared by every page: AI keys, Facebook multi-page connection, updates."""
from __future__ import annotations

import subprocess

import streamlit as st

from ...ai import api_error
from ...config import ROOT
from ...facebook import long_lived_pages
from .. import components as ui
from .. import state
from ..sidebar import create_page


def fb_fetch_form(form_key: str) -> None:
    """Exchange a user token for every page the user manages (kept in session_state['fb_pages'])."""
    ctx = state.app()
    with st.popover("วิธีเอา App ID / token", icon=":material/help:"):
        st.markdown(
            "1. https://developers.facebook.com → **My Apps** → สร้างแอป → use case **Manage everything on your Page** "
            "ให้มีสิทธิ์ `pages_manage_posts` และ `pages_read_engagement` → **App settings → Basic** คัดลอก **App ID** และ **App Secret**\n"
            "2. [Graph API Explorer](https://developers.facebook.com/tools/explorer/) → เลือกแอป → เพิ่มสิทธิ์ `pages_show_list` "
            "`pages_manage_posts` `pages_read_engagement` `pages_read_user_content` → **Generate Access Token** "
            "(ตอนเลือกเพจ ติ๊กให้ครบทุกเพจที่จะใช้) → คัดลอก token\n"
            "3. **สำคัญ:** สลับแอปเป็นโหมด **Live** ไม่อย่างนั้นโพสต์จะเห็นแค่คุณคนเดียว")
    with st.form(form_key):
        c1, c2 = st.columns(2)
        app_id = c1.text_input("App ID", ctx.settings.fb_app_id)
        app_secret = c2.text_input("App Secret", type="password", help="ใช้ครั้งเดียวตอนแปลง token ไม่ได้บันทึกไว้")
        short = st.text_input("User Access Token จาก Graph API Explorer", type="password")
        find = st.form_submit_button("หาเพจของฉัน", type="primary", icon=":material/search:")
    if find:
        try:
            with st.spinner("กำลังขอรายชื่อเพจจาก Facebook…"):
                st.session_state["fb_pages"] = long_lived_pages(app_id.strip(), app_secret.strip(), short.strip(),
                                                                ctx.settings.graph_version)
            if app_id.strip():
                ctx.settings.save({"FB_APP_ID": app_id.strip()})
        except Exception as e:  # noqa: BLE001
            st.error(f"ไม่สำเร็จ: {e}")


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
        fb_fetch_form("f_fb_all")
        found = st.session_state.get("fb_pages")
        if found == []:
            st.warning("ไม่พบเพจ — ตอน Generate Access Token ต้องเลือกให้สิทธิ์กับเพจด้วย")
        elif found:
            existing = {p.fb_page_id: p for p in state.pages() if p.fb_page_id}
            new = [p for p in found if p["id"] not in existing]
            old = [p for p in found if p["id"] in existing]
            if new:
                sel = st.multiselect("สร้างเพจในโปรแกรมให้เพจเหล่านี้", new, default=new,
                                     format_func=lambda p: f"{p['name']} ({p['id']})")
                copy = st.selectbox("คัดลอกสไตล์และการตั้งค่าจาก", [None] + state.pages(), key="copy_g",
                                    format_func=lambda p: "— เริ่มใหม่ —" if p is None else p.name)
                if st.button(f"สร้าง {len(sel)} เพจ", type="primary", icon=":material/library_add:", disabled=not sel):
                    for p in sel:
                        create_page(p["name"], copy, fb_page_id=p["id"], fb_token=p["access_token"])
                    state.done(f"สร้างแล้ว {len(sel)} เพจ — เลือกเพจที่แถบซ้าย")
            if old:
                st.caption("เพจที่มีในโปรแกรมแล้ว: " + ", ".join(p["name"] for p in old))
                if st.button(f"อัปเดต token ให้ {len(old)} เพจนี้", icon=":material/key:"):
                    for p in old:
                        ctx.repo.update_page(existing[p["id"]].id, fb_token=p["access_token"])
                    state.done(f"อัปเดต token แล้ว {len(old)} เพจ")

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
