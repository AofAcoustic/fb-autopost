"""Connecting Facebook pages: shared by the add-page dialog, page settings and system settings."""
from __future__ import annotations

import streamlit as st

from ..ai import default_style
from ..facebook import FacebookClient, long_lived_pages
from ..models import Page
from . import state

HELP = (
    "1. https://developers.facebook.com → **My Apps** → สร้างแอป → use case **Manage everything on your Page** "
    "ให้มีสิทธิ์ `pages_manage_posts` และ `pages_read_engagement` → **App settings → Basic** คัดลอก **App ID** และ **App Secret**\n"
    "2. [Graph API Explorer](https://developers.facebook.com/tools/explorer/) → เลือกแอป → เพิ่มสิทธิ์ `pages_show_list` "
    "`pages_manage_posts` `pages_read_engagement` `pages_read_user_content` → **Generate Access Token** "
    "(ตอนเลือกเพจ **ติ๊กให้ครบทุกเพจที่จะใช้**) → คัดลอก token\n"
    "3. **สำคัญ:** สลับแอปเป็นโหมด **Live** ไม่อย่างนั้นโพสต์จะเห็นแค่คุณคนเดียว")


def create_page(name: str, copy_from: Page | None, **fb) -> Page:
    ctx = state.app()
    settings, style = None, default_style()
    if copy_from:
        settings = copy_from.settings.model_copy(deep=True)
        settings.automation.enabled = False
        settings.folders = {}
        style = copy_from.style
    page = ctx.repo.create_page(name, settings=settings, style=style, **fb)
    if copy_from and ctx.library(copy_from).logo.is_file():
        ctx.library(page).logo.write_bytes(ctx.library(copy_from).logo.read_bytes())
    return page


def copy_select(key: str) -> Page | None:
    return st.selectbox("คัดลอกสไตล์และการตั้งค่าจาก", [None] + state.pages(), key=key,
                        format_func=lambda p: "— เริ่มใหม่ —" if p is None else p.name,
                        help="คัดลอกสไตล์แคปชัน ลายน้ำ จำนวนโพสต์/วัน และ AI ที่ใช้ (ไม่คัดลอกภาพ)")


def found_pages(key: str) -> list[dict]:
    """Facebook pages the user manages. Shows the token form until they have been fetched
    (kept for this browser session only, so every page can be connected with one token)."""
    ctx = state.app()
    found = st.session_state.get("fb_pages")
    if found:
        c1, c2 = st.columns([3, 2], vertical_alignment="center")
        c1.caption(f"พบ {len(found)} เพจที่คุณดูแล")
        if c2.button("ใช้ token ใหม่", key=f"refetch_{key}", icon=":material/refresh:", width="stretch"):
            st.session_state.pop("fb_pages")
            found = None
    if not found:
        with st.expander("วิธีเอา App ID / Secret / token", icon=":material/help:"):
            st.markdown(HELP)
        with st.form(f"f_token_{key}"):
            c1, c2 = st.columns(2)
            app_id = c1.text_input("App ID", ctx.settings.fb_app_id)
            secret = c2.text_input("App Secret", type="password", help="ใช้ครั้งเดียวตอนแปลง token ไม่ได้บันทึกไว้")
            short = st.text_input("User Access Token จาก Graph API Explorer", type="password")
            go = st.form_submit_button("หาเพจของฉัน", type="primary", icon=":material/search:")
        if go and not (app_id.strip() and secret.strip() and short.strip()):
            st.error("กรอกให้ครบทั้ง 3 ช่อง")
        elif go:
            try:
                with st.spinner("กำลังขอรายชื่อเพจจาก Facebook…"):
                    found = long_lived_pages(app_id.strip(), secret.strip(), short.strip(), ctx.settings.graph_version)
                ctx.settings.save({"FB_APP_ID": app_id.strip()})
            except Exception as e:  # noqa: BLE001
                st.error(f"ไม่สำเร็จ: {e}")
            else:
                st.session_state["fb_pages"] = found
                if not found:
                    st.warning("ไม่พบเพจ — ตอน Generate Access Token ต้องติ๊กเลือกเพจด้วย")
                else:
                    st.success(f"พบ {len(found)} เพจ")
    return found or []


def connected() -> dict[str, Page]:
    return {p.fb_page_id: p for p in state.pages() if p.fb_page_id}


def add_pages(key: str) -> None:
    """Pick Facebook pages and add them, already connected. Also refreshes tokens of known pages."""
    found = found_pages(key)
    if not found:
        return
    known = connected()
    new = [p for p in found if p["id"] not in known]
    old = [p for p in found if p["id"] in known]
    if new:
        by_id = {p["id"]: p for p in new}
        sel = st.multiselect("เลือกเพจที่จะเพิ่ม", list(by_id), default=list(by_id), key=f"sel_{key}",
                             format_func=lambda i: f"{by_id[i]['name']} ({i})")
        copy = copy_select(f"copy_{key}")
        if st.button(f"เพิ่มและเชื่อมต่อ {len(sel)} เพจ", type="primary", icon=":material/link:", key=f"add_{key}",
                     disabled=not sel, width="stretch"):
            made = [create_page(by_id[i]["name"], copy, fb_page_id=i, fb_token=by_id[i]["access_token"]) for i in sel]
            state.select_page(made[0].id)
            state.done(f"เพิ่มและเชื่อมต่อแล้ว: {', '.join(p.name for p in made)}")
    else:
        st.info("เพิ่มครบทุกเพจแล้ว — ถ้าเพจที่ต้องการไม่ขึ้น ให้สร้าง token ใหม่แล้วติ๊กเพจนั้นด้วย")
    if old:
        st.caption("เพจที่เชื่อมไว้แล้ว: " + ", ".join(known[p["id"]].name for p in old))
        if st.button(f"ต่ออายุ token ให้ {len(old)} เพจนี้", icon=":material/key:", key=f"renew_{key}"):
            for p in old:
                state.app().repo.update_page(known[p["id"]].id, fb_token=p["access_token"])
            state.done(f"อัปเดต token แล้ว {len(old)} เพจ")


def connect_page(page: Page) -> None:
    """Link one existing page of the app to a Facebook page."""
    found = found_pages(f"one_{page.id}")
    if found:
        known, by_id = connected(), {p["id"]: p for p in found}

        def label(i: str) -> str:
            other = known.get(i)
            return f"{by_id[i]['name']} ({i})" + (f" — ใช้กับ {other.name} อยู่" if other and other.id != page.id else "")

        ids = list(by_id)
        pick = st.selectbox(f"“{page.name}” คือเพจไหนใน Facebook", ids, format_func=label,
                            index=ids.index(page.fb_page_id) if page.fb_page_id in ids else 0)
        clash = pick in known and known[pick].id != page.id
        if clash:
            st.warning(f"เพจนี้เชื่อมกับ {known[pick].name} อยู่แล้ว เลือกเพจอื่น จะได้ไม่โพสต์ซ้ำกัน")
        if st.button("เชื่อมต่อเพจนี้", type="primary", icon=":material/link:", disabled=clash):
            state.app().repo.update_page(page.id, fb_page_id=pick, fb_token=by_id[pick]["access_token"])
            state.done(f"เชื่อม {page.name} กับเพจ {by_id[pick]['name']} แล้ว")


def test_connection(page: Page) -> None:
    try:
        fb = FacebookClient(page.fb_page_id, page.fb_token, state.app().settings.graph_version)
        st.success(f"เชื่อมต่อเพจ **{fb.page_name()}** ได้ ✅")
        if missing := fb.missing_scopes():
            st.warning(f"token ยังไม่มีสิทธิ์: {', '.join(sorted(missing))}")
    except Exception as e:  # noqa: BLE001
        st.error(f"เชื่อมต่อไม่ได้: {e}")
