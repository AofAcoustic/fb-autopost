"""Run history: every manual, automatic and CLI run with its details."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .. import components as ui
from .. import state


def render() -> None:
    ui.hero("🧾", "บันทึกการทำงาน", "ทุกครั้งที่ตั้งโพสต์ ดึงยอด วิเคราะห์ หรือลบ — ทั้งที่กดเองและที่ระบบทำอัตโนมัติ")
    state.show_flash()
    ctx = state.app()
    pages = {p.id: p.name for p in state.pages()}
    c1, c2, c3 = st.columns(3)
    pid = c1.selectbox("เพจ", [None] + list(pages), format_func=lambda i: "ทุกเพจ" if i is None else pages[i])
    kind = c2.selectbox("งาน", [None] + list(ui.KIND_NAME), format_func=lambda k: "ทุกงาน" if k is None else ui.KIND_NAME[k])
    limit = c3.select_slider("แสดง", [25, 50, 100, 200], value=50)
    runs = ctx.repo.runs(pid, kind, limit)
    if not runs:
        st.info("ยังไม่มีบันทึก")
        return
    st.dataframe(pd.DataFrame([{
        "เวลา": r.started_at.replace(tzinfo=None),
        "เพจ": pages.get(r.page_id, r.page_id or "-"),
        "งาน": ui.KIND_NAME.get(r.kind, r.kind),
        "สั่งโดย": ui.TRIGGER_NAME.get(r.trigger, r.trigger),
        "ผล": f"{ui.STATUS_ICON.get(r.status, '')} {r.summary}",
        "ใช้เวลา (วิ)": int((r.finished_at - r.started_at).total_seconds()) if r.finished_at else None,
    } for r in runs]), hide_index=True, width="stretch",
        column_config={"เวลา": st.column_config.DatetimeColumn("เวลา", format="D MMM HH:mm:ss")})
    st.markdown("#### รายละเอียด")
    for r in runs[:20]:
        if r.lines:
            with st.expander(f"{ui.STATUS_ICON.get(r.status, '')} {r.started_at:%d/%m %H:%M} · "
                             f"{pages.get(r.page_id, r.page_id or '-')} · {ui.KIND_NAME.get(r.kind, r.kind)} — {r.summary}"):
                st.code("\n".join(r.lines), language=None, wrap_lines=True)
