"""Posts of the page: upcoming plan, management (delete / clear history) and performance."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ... import timing, workflows
from ...models import Page
from .. import components as ui
from .. import state

TIME_COL = {"เวลาโพสต์": st.column_config.DatetimeColumn("เวลาโพสต์", format="ddd D MMM HH:mm")}
TAG_NAMES = {"outfit": "ชุด", "setting": "ฉาก", "mood": "อารมณ์", "shot": "มุมกล้อง", "hair": "ผม",
             "colors": "โทนสี", "look": "ลุค"}


def frame(posts) -> pd.DataFrame:
    rows = [{
        "_id": p.id,
        "เวลาโพสต์": p.scheduled_at.replace(tzinfo=None),
        "ไฟล์": p.image_name,
        "แคปชัน": p.caption,
        "reactions": p.stats.reactions if p.stats else None,
        "comments": p.stats.comments if p.stats else None,
        "shares": p.stats.shares if p.stats else None,
        "engagement": p.engagement,
        "ช่วงเวลา": ui.SLOT_REASON.get(p.slot_reason, p.slot_reason),
        "ล้างแล้ว": p.cleared_at is not None,
        **{f"tag_{k}": v for k, v in p.tags.items()},
    } for p in posts]
    return pd.DataFrame(rows)


def render(page: Page | None) -> None:
    ui.hero("📈", "โพสต์และผล", "คิวที่ตั้งไว้ · เวลาที่ระบบเลือก · ลบโพสต์ · ยอดและสิ่งที่ได้ผล")
    state.show_flash()
    if not ui.need_page(page):
        return
    ctx = state.app()
    now = ctx.now()
    posts = ctx.repo.posts(page.id, newest_first=True)
    df = frame(posts)
    naive_now = now.replace(tzinfo=None)

    tab_plan, tab_manage, tab_perf = st.tabs(["🗓️ คิวและเวลาโพสต์", "🗂️ จัดการโพสต์", "📊 ผลโพสต์"])

    with tab_plan:
        summary, slots, open_ = workflows.plan(ctx, page)
        upcoming = df[(df["เวลาโพสต์"] > naive_now) & ~df["ล้างแล้ว"]] if not df.empty else df
        left, right = st.columns(2)
        with left:
            st.subheader("ตั้งเวลาไว้แล้ว")
            if upcoming.empty:
                st.info("ยังไม่มีโพสต์ที่ตั้งเวลาไว้")
            else:
                st.dataframe(upcoming.sort_values("เวลาโพสต์")[["เวลาโพสต์", "ไฟล์", "แคปชัน", "ช่วงเวลา"]],
                             hide_index=True, width="stretch", column_config=TIME_COL)
        with right:
            st.subheader("เวลาที่ระบบเลือกรอบนี้")
            st.dataframe(pd.DataFrame([{"เวลา": f"{dt:%a %d %b %H:%M}", "ที่มา": ui.SLOT_REASON.get(w, w),
                                        "สถานะ": "ว่าง" if (dt, w) in open_ else "มีโพสต์แล้ว"} for dt, w in slots]),
                         hide_index=True, width="stretch")
            n_measured = len(workflows.measured(ctx, page))
            st.caption(f"เรียนรู้จากโพสต์ที่ยอดนิ่งแล้ว {n_measured} โพสต์ "
                       f"(เริ่มใช้ข้อมูลจริงเมื่อครบ {timing.MIN_POSTS_TO_LEARN})")
        with st.expander("คะแนนแต่ละชั่วโมง"):
            st.markdown(summary)

    with tab_manage:
        mine = df[~df["ล้างแล้ว"] | (df["เวลาโพสต์"] > naive_now)] if not df.empty else df
        if mine.empty:
            st.info("ยังไม่มีโพสต์ที่ตั้งเวลาหรือโพสต์ไปแล้ว")
        else:
            table = (mine.assign(เลือก=False, สถานะ=mine["เวลาโพสต์"].map(
                        lambda t: "🗓️ ตั้งเวลาไว้" if t > naive_now else "✅ โพสต์แล้ว"))
                     [["เลือก", "สถานะ", "เวลาโพสต์", "ไฟล์", "แคปชัน", "reactions", "comments", "_id"]])
            edited = st.data_editor(
                table, hide_index=True, width="stretch", key=f"posts_{page.id}",
                disabled=[c for c in table.columns if c != "เลือก"],
                column_config=TIME_COL | {"_id": None, "เลือก": st.column_config.CheckboxColumn("เลือก", width="small"),
                                          "แคปชัน": st.column_config.TextColumn("แคปชัน", width="large")})
            chosen = [int(i) for i in edited.loc[edited["เลือก"], "_id"].tolist()]
            d1, d2, d3 = st.columns([2, 2, 3])
            back = d1.checkbox("เอาภาพกลับเข้าคิว", value=True, help="ภาพจะถูกตั้งโพสต์ใหม่ได้ในรอบถัดไป")
            sure = d2.checkbox(f"ยืนยันลบ {len(chosen)} โพสต์", key=f"del_sure_{len(chosen)}", disabled=not chosen)
            if d3.button(f"ลบโพสต์ที่เลือกบน Facebook ({len(chosen)})", icon=":material/delete_forever:",
                         type="primary", disabled=not (chosen and sure), width="stretch"):
                state.run_action(lambda: workflows.delete_posts(ctx, page.id, chosen, back_to_queue=back),
                                 "กำลังลบบน Facebook…")
            st.caption("ลบแล้วโพสต์จะหายจาก Facebook จริง (ทั้งที่โพสต์แล้วและที่ตั้งเวลาไว้) "
                       "ยอดของโพสต์นั้นจะไม่ถูกใช้เรียนรู้อีก")

        n_active = len(ctx.repo.active_posts(page.id))
        with st.expander(f"🧹 ล้างประวัติโดยไม่ลบโพสต์ ({n_active})"):
            st.caption("ใช้เมื่อแก้ภาพแล้วอยากลงใหม่ — ระบบจะลืมว่าภาพไหนเคยโพสต์และช่วงเวลาไหนถูกจองไว้ของเพจนี้ "
                       "แต่ไม่ลบโพสต์บน Facebook ยอดไลก์/คอมเมนต์เดิมยังเก็บไว้ใช้เรียนรู้")
            sure_c = st.checkbox("เข้าใจแล้ว ล้างเลย", key=f"clear_sure_{n_active}")
            if st.button("ล้างประวัติ", icon=":material/delete_sweep:", disabled=not (sure_c and n_active)):
                state.run_action(lambda: workflows.clear_history(ctx, page.id), "กำลังล้างประวัติ…")

    with tab_perf:
        done = df[df["engagement"].notna()] if not df.empty else df
        if done.empty:
            st.info("ยังไม่มียอดของโพสต์ — กด ดึงยอด ที่แถบซ้ายหลังโพสต์ขึ้นแล้ว (หรือเปิดระบบอัตโนมัติ)")
            return
        st.caption("engagement = reactions + 2×comments + 3×shares")
        left, right = st.columns(2)
        with left:
            st.subheader("engagement เฉลี่ยตามชั่วโมงที่โพสต์")
            by_hour = (done.assign(ชั่วโมง=done["เวลาโพสต์"].map(lambda d: f"{d.hour:02d}:00"))
                       .groupby("ชั่วโมง").agg(engagement=("engagement", "mean"), โพสต์=("engagement", "size"))
                       .reset_index().sort_values("ชั่วโมง"))
            st.altair_chart(ui.bar(by_hour, "ชั่วโมง", "engagement", "ชั่วโมง", "engagement เฉลี่ย"),
                            width="stretch")
        with right:
            tag_cols = [c for c in done.columns if c.startswith("tag_")]
            if tag_cols:
                pick = st.selectbox("engagement เฉลี่ยตาม", tag_cols,
                                    format_func=lambda c: TAG_NAMES.get(c[4:], c[4:]))
                name = TAG_NAMES.get(pick[4:], pick[4:])
                by_tag = (done.groupby(pick).agg(engagement=("engagement", "mean"), โพสต์=("engagement", "size"))
                          .reset_index().sort_values("engagement", ascending=False).head(12))
                st.subheader(f"engagement เฉลี่ยตาม{name}")
                st.altair_chart(ui.bar(by_tag, pick, "engagement", name, "engagement เฉลี่ย"),
                                width="stretch")
                st.caption("กลุ่มที่มีไม่ถึง 3 โพสต์ยังเชื่อไม่ได้ — ดูจำนวนโพสต์ใน tooltip")
        st.subheader("ทุกโพสต์")
        st.dataframe(done[["เวลาโพสต์", "แคปชัน", "reactions", "comments", "shares", "engagement"]],
                     hide_index=True, width="stretch", column_config=TIME_COL)
