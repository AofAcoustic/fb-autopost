"""หน้าควบคุม fb-autopost   เปิดด้วย:  streamlit run ui.py"""

from __future__ import annotations

import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import autopost
import timing

ROOT = Path(__file__).parent
BAR = "#257de0"  # สีเดียวทั้งหน้า: กราฟทุกอันมีชุดข้อมูลเดียว
TIME_COL = {"เวลาโพสต์": st.column_config.DatetimeColumn("เวลาโพสต์", format="ddd D MMM HH:mm")}

st.set_page_config(page_title="fb-autopost", page_icon="📸", layout="wide")
st.title("📸 fb-autopost")


# ---------- helpers ----------
def run(*args: str) -> None:
    """รันคำสั่งของ autopost.py แล้วแสดงผล"""
    with st.status(f"กำลังรัน: {' '.join(args)}", expanded=True) as s:
        p = subprocess.run([sys.executable, "autopost.py", *args], cwd=ROOT,
                           capture_output=True, text=True)
        st.code((p.stdout + p.stderr).strip() or "(ไม่มีข้อความ)", language=None)
        s.update(label=f"{' '.join(args)} — {'สำเร็จ' if p.returncode == 0 else 'มีข้อผิดพลาด'}",
                 state="complete" if p.returncode == 0 else "error")
    st.cache_data.clear()


def posts_df() -> pd.DataFrame:
    rows = []
    for r in autopost.load_log():
        s = r.get("stats") or {}
        rows.append({
            "เวลาโพสต์": datetime.fromisoformat(r["publish_at_local"]),
            "ไฟล์": r.get("filename", ""),
            "แคปชัน": r.get("caption", ""),
            "reactions": s.get("reactions"),
            "comments": s.get("comments"),
            "shares": s.get("shares"),
            "engagement": r.get("engagement"),
            "ช่วงเวลา": r.get("slot_reason", ""),
            **{f"tag_{k}": v for k, v in (r.get("tags") or {}).items()},
        })
    return pd.DataFrame(rows)


def bar(df: pd.DataFrame, x: str, y: str, x_title: str, y_title: str) -> alt.Chart:
    return (
        alt.Chart(df)
        .mark_bar(color=BAR, cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=18)
        .encode(
            x=alt.X(f"{x}:N", title=x_title, sort=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y(f"{y}:Q", title=y_title, axis=alt.Axis(grid=True, gridOpacity=0.3)),
            tooltip=[alt.Tooltip(f"{x}:N", title=x_title),
                     alt.Tooltip(f"{y}:Q", title=y_title, format=".2f"),
                     alt.Tooltip("โพสต์:Q")],
        )
        .properties(height=280)
    )


@st.cache_data(ttl=300, show_spinner="กำลังอ่าน Inbox ใน Google Drive…")
def inbox(limit: int = 50) -> list[dict]:
    import drive
    return drive.list_inbox_images(limit)


@st.cache_data(show_spinner=False)
def image_bytes(file_id: str) -> bytes:
    import drive
    return drive.download(file_id)


def setup_status() -> dict[str, bool]:
    return {
        "Claude API key (ANTHROPIC_API_KEY)": bool(os.getenv("ANTHROPIC_API_KEY")),
        "Facebook Page ID (FB_PAGE_ID)": bool(os.getenv("FB_PAGE_ID")),
        "Facebook Page token (FB_PAGE_TOKEN)": bool(os.getenv("FB_PAGE_TOKEN")),
        "โฟลเดอร์ Inbox (DRIVE_INBOX_FOLDER_ID)": bool(os.getenv("DRIVE_INBOX_FOLDER_ID")),
        "โฟลเดอร์ Archive (DRIVE_ARCHIVE_FOLDER_ID)": bool(os.getenv("DRIVE_ARCHIVE_FOLDER_ID")),
        "ล็อกอิน Google แล้ว (token.json)": (ROOT / os.getenv("GOOGLE_TOKEN_FILE", "token.json")).exists(),
    }


# ---------- sidebar ----------
with st.sidebar:
    st.header("สั่งงาน")
    ready = all(setup_status().values())
    if not ready:
        st.warning("ตั้งค่ายังไม่ครบ — ดูแท็บ ⚙️ ตั้งค่า")
    if st.button("🔄 ดึงข้อมูลล่าสุดจาก GitHub", use_container_width=True,
                 help="ถ้าให้ GitHub Actions รันอยู่ กดก่อนทุกครั้ง จะได้ไม่ตั้งโพสต์ซ้ำเวลาเดิม"):
        with st.status("git pull", expanded=True):
            p = subprocess.run(["git", "pull", "--ff-only"], cwd=ROOT, capture_output=True, text=True)
            st.code((p.stdout + p.stderr).strip(), language=None)
        st.cache_data.clear()
    st.divider()
    dry = st.toggle("ทดลองเท่านั้น (ไม่โพสต์ ไม่ย้ายไฟล์)", value=True)
    if st.button("▶️ รันประจำวัน (daily)", type="primary", use_container_width=True, disabled=not ready):
        run("daily", *(["--dry-run"] if dry else []))
    if st.button("🗓️ ตั้งเวลาโพสต์ (schedule)", use_container_width=True, disabled=not ready):
        run("schedule", *(["--dry-run"] if dry else []))
    if st.button("📊 ดึงยอดล่าสุด (collect)", use_container_width=True, disabled=not ready):
        run("collect")
    if st.button("🧠 วิเคราะห์ความชอบ (analyze)", use_container_width=True, disabled=not ready):
        run("analyze")
    st.caption("ถ้าใช้ GitHub Actions ด้วย: หลังรันจริงจากหน้านี้ ให้ commit และ push `data/posts.json` "
               "ไม่อย่างนั้นรอบถัดไปบน GitHub จะไม่รู้ว่ามีโพสต์ไหนตั้งไว้แล้ว")

tab_home, tab_try, tab_stats, tab_style, tab_insights, tab_setup = st.tabs(
    ["🏠 ภาพรวม", "✍️ ทดลองแคปชัน", "📈 ผลโพสต์", "🎨 สไตล์", "🧠 สิ่งที่คนดูชอบ", "⚙️ ตั้งค่า"])

df = posts_df()
now = autopost.now()

# ---------- ภาพรวม ----------
with tab_home:
    measured = autopost.measured(autopost.load_log())
    upcoming = df[df["เวลาโพสต์"] > now] if not df.empty else df
    week = df[(df["เวลาโพสต์"] <= now) & (df["เวลาโพสต์"] > now - timedelta(days=7))] if not df.empty else df

    c1, c2, c3, c4 = st.columns(4)
    try:
        c1.metric("รูปรอใน Inbox", len(inbox()) if ready else "—")
    except Exception as e:  # noqa: BLE001
        c1.metric("รูปรอใน Inbox", "—")
        st.error(f"อ่าน Google Drive ไม่ได้: {e}")
    c2.metric("โพสต์ที่ตั้งเวลาไว้", len(upcoming))
    c3.metric("โพสต์ 7 วันล่าสุด", len(week))
    avg = week["engagement"].dropna().mean() if not week.empty else None
    c4.metric("engagement เฉลี่ย 7 วัน", f"{avg:.0f}" if avg == avg and avg is not None else "—")

    left, right = st.columns(2)
    with left:
        st.subheader("คิวที่ตั้งไว้แล้ว")
        if upcoming.empty:
            st.info("ยังไม่มีโพสต์ที่ตั้งเวลาไว้")
        else:
            st.dataframe(upcoming.sort_values("เวลาโพสต์")[["เวลาโพสต์", "ไฟล์", "แคปชัน", "ช่วงเวลา"]],
                         hide_index=True, use_container_width=True, column_config=TIME_COL)
    with right:
        st.subheader("เวลาที่ระบบจะเลือกรอบถัดไป")
        plan = timing.next_window(now, autopost.POSTS_PER_DAY, measured)
        st.dataframe(pd.DataFrame(
            [{"เวลา": f"{dt:%a %d %b %H:%M}",
              "ที่มา": {"default": "ช่วงพีคทั่วไป", "learned": "จากยอดจริง", "explore": "ลองเวลาใหม่"}[w]}
             for dt, w in plan]), hide_index=True, use_container_width=True)
        st.caption(f"เรียนรู้จากโพสต์ที่ยอดนิ่งแล้ว {len(measured)} โพสต์ "
                   f"(เริ่มใช้ข้อมูลจริงเมื่อครบ {timing.MIN_POSTS_TO_LEARN})")

# ---------- ทดลองแคปชัน ----------
with tab_try:
    st.write("ให้ Claude เขียนแคปชันจากรูปใน Inbox ตาม `style.md` — ไม่โพสต์ ไม่ย้ายไฟล์")
    if not ready:
        st.info("ตั้งค่าให้ครบก่อน (แท็บ ⚙️ ตั้งค่า)")
    else:
        files = inbox()
        if not files:
            st.info("ไม่มีรูปในโฟลเดอร์ Inbox")
        n = st.slider("จำนวนรูปที่แสดง", 1, 12, min(4, len(files))) if len(files) > 1 else len(files)
        cols = st.columns(4)
        for i, f in enumerate(files[:n]):
            with cols[i % 4]:
                img = image_bytes(f["id"])
                st.image(img, caption=f["name"], use_container_width=True)
                key = f"cap_{f['id']}"
                if st.button("✍️ เขียนแคปชัน", key=f"btn_{f['id']}", use_container_width=True):
                    import ai
                    with st.spinner("Claude กำลังเขียน…"):
                        try:
                            st.session_state[key] = ai.caption_image(img)
                        except Exception as e:  # noqa: BLE001
                            st.session_state[key] = e
                res = st.session_state.get(key)
                if isinstance(res, Exception):
                    st.error(str(res))
                elif res is not None:
                    disclosure = f"\n\n{autopost.AI_DISCLOSURE}" if autopost.AI_DISCLOSURE else ""
                    st.text_area("แคปชัน", res.caption + disclosure, height=150, key=f"ta_{f['id']}")
                    st.caption(" · ".join(v for v in res.tags.model_dump().values()))

# ---------- ผลโพสต์ ----------
with tab_stats:
    done = df[df["engagement"].notna()] if not df.empty else df
    if done.empty:
        st.info("ยังไม่มียอดของโพสต์ — กด 📊 ดึงยอดล่าสุด หลังโพสต์ขึ้นแล้ว")
    else:
        st.caption("engagement = reactions + 2×comments + 3×shares")
        left, right = st.columns(2)
        with left:
            st.subheader("engagement เฉลี่ยตามชั่วโมงที่โพสต์")
            by_hour = (done.assign(ชั่วโมง=done["เวลาโพสต์"].map(lambda d: f"{d.hour:02d}:00"))
                       .groupby("ชั่วโมง").agg(engagement=("engagement", "mean"), โพสต์=("engagement", "size"))
                       .reset_index().sort_values("ชั่วโมง"))
            st.altair_chart(bar(by_hour, "ชั่วโมง", "engagement", "ชั่วโมง", "engagement เฉลี่ย"),
                            use_container_width=True)
            with st.expander("ดูเป็นตาราง"):
                st.dataframe(by_hour, hide_index=True, use_container_width=True)
        with right:
            tag_cols = [c for c in done.columns if c.startswith("tag_")]
            labels = {"tag_outfit": "ชุด", "tag_setting": "ฉาก", "tag_mood": "อารมณ์", "tag_shot": "มุมกล้อง",
                      "tag_hair": "ผม", "tag_colors": "โทนสี", "tag_look": "ลุค"}
            if tag_cols:
                pick = st.selectbox("engagement เฉลี่ยตาม", tag_cols, format_func=lambda c: labels.get(c, c))
                by_tag = (done.groupby(pick).agg(engagement=("engagement", "mean"), โพสต์=("engagement", "size"))
                          .reset_index().sort_values("engagement", ascending=False).head(12))
                st.subheader(f"engagement เฉลี่ยตาม{labels.get(pick, pick)}")
                st.altair_chart(bar(by_tag, pick, "engagement", labels.get(pick, pick), "engagement เฉลี่ย"),
                                use_container_width=True)
                st.caption("กลุ่มที่มีไม่ถึง 3 โพสต์ยังเชื่อไม่ได้ — ดูคอลัมน์ โพสต์ ใน tooltip")
        st.subheader("ทุกโพสต์")
        st.dataframe(done.sort_values("เวลาโพสต์", ascending=False)
                     [["เวลาโพสต์", "แคปชัน", "reactions", "comments", "shares", "engagement"]],
                     hide_index=True, use_container_width=True, column_config=TIME_COL)

# ---------- สไตล์ ----------
with tab_style:
    style_path = ROOT / "style.md"
    st.write("AI อ่านไฟล์นี้ทุกครั้งก่อนเขียนแคปชัน แก้แล้วลองที่แท็บ ✍️ ทดลองแคปชัน ได้ทันที")
    text = st.text_area("style.md", style_path.read_text(encoding="utf-8") if style_path.exists() else "",
                        height=480, label_visibility="collapsed")
    if st.button("💾 บันทึกสไตล์", type="primary"):
        style_path.write_text(text, encoding="utf-8")
        for k in [k for k in st.session_state if k.startswith("cap_")]:
            del st.session_state[k]
        st.success("บันทึกแล้ว")

# ---------- insights ----------
with tab_insights:
    ins = autopost.INSIGHTS_PATH
    if ins.exists():
        st.markdown(ins.read_text(encoding="utf-8"))
    else:
        st.info(f"ยังไม่มีรายงาน — ต้องมีโพสต์ที่ยอดนิ่งแล้วอย่างน้อย {autopost.MIN_POSTS_TO_ANALYZE} โพสต์ "
                "แล้วกด 🧠 วิเคราะห์ความชอบ")

# ---------- ตั้งค่า ----------
with tab_setup:
    st.write("สถานะการตั้งค่า (ค่าจริงอยู่ในไฟล์ `.env` — หน้านี้ไม่แสดงคีย์)")
    for name, ok in setup_status().items():
        st.write(("✅ " if ok else "❌ ") + name)
    st.write(f"จำนวนโพสต์ต่อวัน: **{autopost.POSTS_PER_DAY}**  ·  เขตเวลา: **{autopost.TZ.key}**  ·  "
             f"ป้าย AI ท้ายโพสต์: **{autopost.AI_DISCLOSURE or '(ปิด)'}**")
    if not (ROOT / "token.json").exists():
        st.info("ยังไม่ได้ล็อกอิน Google: วาง `client_secret.json` ในโฟลเดอร์โปรเจกต์ แล้วกดปุ่มด้านล่าง "
                "(เบราว์เซอร์จะเปิดให้ล็อกอิน)")
        if st.button("🔑 ล็อกอิน Google Drive"):
            run("drive-login")
    st.caption("วิธีเอาคีย์แต่ละตัว ดูใน README.md")
