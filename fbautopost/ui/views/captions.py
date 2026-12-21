"""Caption style, a caption test bench and the audience report."""
from __future__ import annotations

import streamlit as st

from ... import workflows
from ...ai import default_style
from ...models import PROVIDERS, Page
from .. import components as ui
from .. import state


def render(page: Page | None) -> None:
    ui.hero("✍️", "แคปชัน", "สไตล์ของเพจ · ทดลองให้ AI เขียน · สิ่งที่คนดูชอบ")
    state.show_flash()
    if not ui.need_page(page):
        return
    ctx = state.app()
    view = st.segmented_control("แคปชัน", ["🎨 สไตล์ของเพจ", "🧪 ทดลองเขียน", "🧠 สิ่งที่คนดูชอบ"],
                                default="🎨 สไตล์ของเพจ", key="cap_view_mode",
                                label_visibility="collapsed") or "🎨 สไตล์ของเพจ"

    if view.startswith("🎨"):
        st.write(f"AI อ่านสไตล์นี้ทุกครั้งก่อนเขียนแคปชันของเพจ **{page.name}** (แต่ละเพจมีสไตล์ของตัวเอง)")
        text = st.text_area("style", page.style or default_style(), height=480, label_visibility="collapsed",
                            key=f"style_{page.id}")
        c1, c2 = st.columns([1, 3])
        if c1.button("บันทึกสไตล์", type="primary", icon=":material/save:"):
            ctx.repo.update_page(page.id, style=text)
            state.done("บันทึกสไตล์แล้ว")
        if c2.button("ใช้สไตล์เริ่มต้นของโปรแกรม", icon=":material/restart_alt:"):
            ctx.repo.update_page(page.id, style=default_style())
            st.session_state.pop(f"style_{page.id}", None)
            state.done("ใช้สไตล์เริ่มต้นแล้ว")

    elif view.startswith("🧪"):
        st.write("ให้ AI เขียนแคปชันจากรูปในคิวของเพจนี้ตามสไตล์ของเพจ — ไม่โพสต์ ไม่ย้ายไฟล์ (เสียค่า AI ครั้งละภาพ)")
        have = [p for p in PROVIDERS if ctx.settings.has_key(p)]
        if not have:
            st.info("ยังไม่มี API key ของ AI — ใส่ที่หน้า ตั้งค่าระบบ")
            return
        default = page.settings.ai_provider if page.settings.ai_provider in have else have[0]
        use = st.radio("ใช้ AI", have, index=have.index(default), format_func=PROVIDERS.get, horizontal=True,
                       help="ลองเทียบสองเจ้ากับรูปเดียวกันได้ ส่วนที่ใช้โพสต์จริงตั้งที่หน้า ตั้งค่าเพจ")
        files = ctx.library(page).queue()
        if not files:
            st.info("ไม่มีรูปในคิวของเพจนี้ — อัปโหลดที่หน้า คลังภาพ")
            return
        n = st.slider("จำนวนรูปที่แสดง", 1, min(12, len(files)), min(4, len(files))) if len(files) > 1 else 1
        cols = st.columns(4)
        for i, f in enumerate(files[:n]):
            with cols[i % 4]:
                ui.show_thumb(f)
                st.caption(f.name)
                key = f"cap_{use}_{f.name}_{f.stat().st_mtime}"
                if st.button(f"เขียนแคปชัน ({PROVIDERS[use].split()[0]})", key=f"btn_{key}",
                             icon=":material/auto_awesome:", width="stretch"):
                    with st.spinner("AI กำลังเขียน…"):
                        try:
                            st.session_state[key] = workflows.test_caption(ctx, page, f.read_bytes(), use)
                        except Exception as e:  # noqa: BLE001
                            st.session_state[key] = e
                res = st.session_state.get(key)
                if isinstance(res, Exception):
                    st.error(str(res))
                elif res is not None:
                    result, caption = res
                    if result.skip:
                        st.error(f"🚫 ห้ามโพสต์ภาพนี้: {result.skip_reason}")
                    else:
                        st.text_area("แคปชัน", caption, height=150, key=f"ta_{key}")
                        st.caption(" · ".join(result.tags.model_dump().values()))

    else:
        if page.insights:
            if page.insights_at:
                st.caption(f"อัปเดตล่าสุด {page.insights_at:%d %b %Y %H:%M}")
            st.markdown(page.insights)
        else:
            st.info(f"ยังไม่มีรายงานของเพจนี้ — ต้องมีโพสต์ที่ยอดนิ่งแล้วอย่างน้อย {workflows.MIN_POSTS_TO_ANALYZE} "
                    "โพสต์ แล้วกด วิเคราะห์ ที่แถบซ้าย (หรือเปิดระบบอัตโนมัติ)")
