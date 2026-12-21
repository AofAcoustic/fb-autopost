"""Settings of the selected page."""
from __future__ import annotations

import streamlit as st

from ...ai import api_error
from ...facebook import FacebookClient
from ...models import FOLDERS, PROVIDERS, Page
from .. import components as ui
from .. import state
from .system import fb_fetch_form

LANGS = ["English", "ไทย"]
FOLDER_NAMES = {"inbox": "คิวรอโพสต์ (inbox)", "archive": "โพสต์แล้ว (archive)",
                "rejected": "เอาออก (rejected)", "originals": "ต้นฉบับ (originals)"}


def _save(page: Page, msg: str = "บันทึกแล้ว", **changes) -> None:
    settings = page.settings.model_copy(deep=True)
    for k, v in changes.items():
        setattr(settings, k, v)
    state.app().repo.save_settings(page.id, settings)
    state.done(msg)


def render(page: Page | None) -> None:
    ui.hero("🎚️", "ตั้งค่าเพจ", "Facebook · AI และแคปชัน · จำนวนโพสต์ · อัตโนมัติ · ที่เก็บภาพ")
    state.show_flash()
    if not ui.need_page(page):
        return
    ctx = state.app()
    s = page.settings
    st.caption(f"การตั้งค่าของเพจ **{page.name}** เท่านั้น · API key ของ AI อยู่ที่หน้า ตั้งค่าระบบ")

    with st.expander("1. ชื่อเพจในโปรแกรม"):
        with st.form("f_name"):
            name = st.text_input("ชื่อ", page.name)
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                ctx.repo.update_page(page.id, name=name.strip() or page.name)
                state.done("เปลี่ยนชื่อแล้ว")

    with st.expander(("✅ " if page.connected else "❌ ") + "2. เพจ Facebook"
                     + (f" — ID {page.fb_page_id}" if page.connected else ""), expanded=not page.connected):
        found = st.session_state.get("fb_pages")
        if not found:
            st.caption("ถ้าเคยกด 'หาเพจของฉัน' ที่หน้า ตั้งค่าระบบ แล้ว รายชื่อเพจจะขึ้นตรงนี้ให้เลือกเลย")
            fb_fetch_form("f_fb_page")
        if found == []:
            st.warning("ไม่พบเพจ — ตอน Generate Access Token ต้องเลือกให้สิทธิ์กับเพจด้วย")
        elif found:
            taken = {p.fb_page_id: p for p in state.pages() if p.fb_page_id}
            choice = st.selectbox("เลือกเพจ Facebook สำหรับเพจนี้", found,
                                  format_func=lambda p: f"{p['name']} ({p['id']})"
                                  + (f" — ใช้กับ {taken[p['id']].name} อยู่"
                                     if p["id"] in taken and taken[p["id"]].id != page.id else ""))
            if st.button("ใช้เพจนี้", type="primary", icon=":material/link:"):
                upd = {"fb_page_id": choice["id"], "fb_token": choice["access_token"]}
                if page.name in ("เพจใหม่", "เพจหลัก"):
                    upd["name"] = choice["name"]
                ctx.repo.update_page(page.id, **upd)
                state.done(f"เชื่อมเพจ {choice['name']} แล้ว")
        if page.connected and st.button("ทดสอบการเชื่อมต่อ", icon=":material/science:"):
            try:
                fb = FacebookClient(page.fb_page_id, page.fb_token, ctx.settings.graph_version)
                missing = fb.missing_scopes()
                st.success(f"เชื่อมต่อเพจ **{fb.page_name()}** ได้ ✅")
                if missing:
                    st.warning(f"token ยังไม่มีสิทธิ์: {', '.join(sorted(missing))}")
            except Exception as e:  # noqa: BLE001
                st.error(f"เชื่อมต่อไม่ได้: {api_error(e)}")

    with st.expander(f"3. AI และแคปชัน — ใช้ {PROVIDERS[s.ai_provider]}"):
        with st.form("f_ai"):
            provider = st.radio("AI ที่ใช้เขียนแคปชันของเพจนี้", list(PROVIDERS), format_func=PROVIDERS.get,
                                index=list(PROVIDERS).index(s.ai_provider), horizontal=True)
            lang = st.selectbox("ภาษาแคปชัน", LANGS, index=LANGS.index(s.language) if s.language in LANGS else 0)
            disc = st.text_input("ป้ายบอกว่าเป็นภาพ AI ท้ายโพสต์", s.disclosure,
                                 help="Meta กำหนดให้บอกว่าภาพสมจริงสร้างด้วย AI — ไม่แนะนำให้ลบ")
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                _save(page, ai_provider=provider, language=lang, disclosure=disc.strip())
        if not ctx.settings.has_key(s.ai_provider):
            st.warning(f"ยังไม่ได้ใส่คีย์ของ {PROVIDERS[s.ai_provider]} — ใส่ที่หน้า ตั้งค่าระบบ")
        st.caption("สไตล์แคปชันของเพจนี้แก้ที่หน้า แคปชัน")

    with st.expander(f"4. การโพสต์ — {s.posts_per_day} โพสต์/วัน, ตั้งล่วงหน้า {s.schedule_days} วัน"):
        with st.form("f_posting"):
            ppd = st.number_input("จำนวนโพสต์ต่อวัน", 1, 24, s.posts_per_day)
            days = st.number_input("ตั้งโพสต์ล่วงหน้ากี่วัน", 1, 28, s.schedule_days,
                                   help="กดตั้งเวลาโพสต์ครั้งเดียว ได้โพสต์ครบหลายวัน เช่น 7 = กดสัปดาห์ละครั้ง")
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                _save(page, posts_per_day=int(ppd), schedule_days=int(days))
        st.caption("เวลาโพสต์ระบบเลือกให้เองจากยอดจริงของเพจนี้ (ดูที่หน้า โพสต์และผล) · ลายน้ำตั้งที่หน้า คลังภาพ")

    auto = s.automation.enabled
    with st.expander(("🟢 " if auto else "⚪ ") + "5. ระบบอัตโนมัติ — " + ("เปิดอยู่" if auto else "ปิดอยู่"),
                     expanded=False):
        st.markdown("ขณะเปิดโปรแกรมไว้ ระบบจะ **ตั้งโพสต์ช่วงเวลาที่ว่างทุกชั่วโมง** · **ดึงยอดทุก 6 ชั่วโมง** "
                    "(และลืมโพสต์ที่ถูกลบบน Facebook) · **วิเคราะห์สิ่งที่คนดูชอบสัปดาห์ละครั้ง** "
                    "— โพสต์จริง ไม่ใช่โหมดทดลอง · ดูผลได้ที่หน้า บันทึกการทำงาน")
        if not page.connected or not ctx.settings.has_key(s.ai_provider):
            st.warning("เชื่อม Facebook และใส่ API key ของ AI ก่อนเปิดระบบอัตโนมัติ")
        elif st.button("ปิดระบบอัตโนมัติ" if auto else "เปิดระบบอัตโนมัติ", type="secondary" if auto else "primary",
                       icon=":material/smart_toy:"):
            _save(page, "ปิดระบบอัตโนมัติแล้ว" if auto else "เปิดระบบอัตโนมัติแล้ว",
                  automation=s.automation.model_copy(update={"enabled": not auto}))

    lib = ctx.library(page)
    with st.expander("6. ที่เก็บภาพ"):
        st.markdown("อัปโหลดภาพที่หน้า คลังภาพ หรือก๊อปไฟล์ใส่โฟลเดอร์ **inbox** ของเพจนี้ได้โดยตรง")
        c1, c2 = st.columns(2)
        for i, kind in enumerate(FOLDERS):
            col = (c1, c2)[i % 2]
            col.caption(FOLDER_NAMES[kind] + (" · ตั้งเอง" if kind in s.folders else ""))
            col.code(str(lib.dir(kind)), language=None)
        if st.button("เปิดโฟลเดอร์ inbox", icon=":material/folder_open:"):
            ui.open_folder(lib.inbox)
        with st.form("f_folders"):
            st.caption("อยากใช้โฟลเดอร์อื่น? วาง path (เช่น C:\\Users\\me\\Pictures\\pageA) · เว้นว่าง = ใช้โฟลเดอร์ของโปรแกรม")
            vals = {k: st.text_input(FOLDER_NAMES[k], s.folders.get(k, "")) for k in ("inbox", "archive")}
            if st.form_submit_button("บันทึกโฟลเดอร์", type="primary", icon=":material/save:"):
                folders = dict(s.folders)
                for k, v in vals.items():
                    v = v.strip().strip('"')
                    if v:
                        folders[k] = v
                    else:
                        folders.pop(k, None)
                _save(page, "บันทึกโฟลเดอร์แล้ว", folders=folders)

    with st.expander("🗑️ ลบเพจนี้ออกจากโปรแกรม"):
        st.caption("ไม่ลบโพสต์บน Facebook · ประวัติโพสต์ของเพจนี้จะถูกลบจากฐานข้อมูล "
                   f"ส่วนไฟล์ภาพทั้งหมดจะถูกย้ายไปเก็บที่ `{ctx.settings.paths.trash}`")
        sure = st.checkbox(f"ยืนยันลบเพจ {page.name}", key=f"rm_sure_{page.id}")
        if st.button("ลบเพจ", icon=":material/delete:", disabled=not sure):
            dest = ctx.repo.delete_page(page.id)
            st.session_state.pop("page_id", None)
            state.done(f"ลบเพจ {page.name} แล้ว" + (f" (ไฟล์เก็บไว้ที่ {dest})" if dest else ""))
