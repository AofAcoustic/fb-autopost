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
import images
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
                 state="complete" if p.returncode == 0 else "error", expanded=p.returncode != 0)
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


@st.cache_data(ttl=15, show_spinner="กำลังอ่านรูปใน Inbox…")
def inbox(limit: int = 50) -> list[dict]:
    import images
    return images.list_inbox(limit)


@st.cache_data(show_spinner=False)
def image_bytes(file_id: str) -> bytes:
    import images
    return images.read(file_id)


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def ai_provider() -> str:
    p = os.getenv("AI_PROVIDER", "claude").strip().lower()
    return p if p in ("claude", "grok") else "claude"


def ai_name(p: str | None = None) -> str:
    return {"claude": "Claude", "grok": "Grok"}[p or ai_provider()]


def setup_status() -> dict[str, bool]:
    return {
        f"คีย์ AI ({ai_name()})": bool(os.getenv("XAI_API_KEY" if ai_provider() == "grok" else "ANTHROPIC_API_KEY")),
        "Facebook Page ID (FB_PAGE_ID)": bool(os.getenv("FB_PAGE_ID")),
        "Facebook Page token (FB_PAGE_TOKEN)": bool(os.getenv("FB_PAGE_TOKEN")),
        "ที่เก็บรูป": images.ready(),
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

tab_home, tab_gen, tab_try, tab_stats, tab_style, tab_insights, tab_setup = st.tabs(
    ["🏠 ภาพรวม", "🖼️ สร้างภาพ", "✍️ ทดลองแคปชัน", "📈 ผลโพสต์", "🎨 สไตล์", "🧠 สิ่งที่คนดูชอบ", "⚙️ ตั้งค่า"])

df = posts_df()
now = autopost.now()

# ---------- สร้างภาพ (ComfyUI) ----------
with tab_gen:
    import comfy

    st.caption("ส่งชุด prompt เข้า ComfyUI ในเครื่องนี้ แล้วดึงภาพที่เสร็จเข้า Inbox ให้รอโพสต์")
    c1, c2 = st.columns([3, 1])
    curl = c1.text_input("ที่อยู่ ComfyUI", comfy.url(), help="ปกติคือ http://127.0.0.1:8188")
    if curl.rstrip("/") != comfy.url():
        os.environ["COMFYUI_URL"] = curl.strip()
        from dotenv import set_key
        (ROOT / ".env").touch(exist_ok=True)
        set_key(str(ROOT / ".env"), "COMFYUI_URL", curl.strip(), quote_mode="never")
    try:
        comfy.ping()
        online = True
        c2.success(f"ComfyUI ออนไลน์ ✅ คิว {comfy.queue_size()}")
    except Exception:  # noqa: BLE001
        online = False
        c2.error("ต่อ ComfyUI ไม่ได้ — เปิด ComfyUI ก่อน")

    sets = comfy.list_sets()
    up = st.file_uploader("เพิ่มชุด prompt จากไฟล์ zip (ที่ได้จาก Claude)", type=["zip"], key="set_zip")
    if up is not None and st.session_state.get("set_zip_done") != up.file_id:
        try:
            name, n = comfy.import_zip(up.getvalue(), up.name)
            st.session_state["set_zip_done"] = up.file_id
            st.success(f"เพิ่มชุด {name} แล้ว ({n} ภาพ)")
            sets = comfy.list_sets()
        except Exception as e:  # noqa: BLE001
            st.error(f"เพิ่มไม่ได้: {e}")

    if not sets:
        st.info("ยังไม่มีชุด prompt — ขอ Claude ทำชุดใหม่ แล้วอัปโหลด zip ด้านบน")
    else:
        pick = st.selectbox("เลือกชุด", sets)
        files = sorted((comfy.SETS_DIR / pick).glob("*.txt"))
        st.caption(" · ".join(f.stem for f in files))
        b1, b2 = st.columns(2)
        if b1.button(f"🚀 ส่ง {len(files)} ภาพเข้า ComfyUI", type="primary", disabled=not online,
                     use_container_width=True):
            try:
                n = comfy.queue_set(pick)
                st.success(f"ส่งเข้าคิวแล้ว {n} ภาพ (สุ่ม seed ใหม่ทุกครั้ง กดซ้ำได้ภาพใหม่)")
            except Exception as e:  # noqa: BLE001
                st.error(f"ส่งไม่ได้: {__import__('ai').api_error(e)}")
        if b2.button("📥 ดึงภาพที่เสร็จเข้า Inbox", disabled=not online, use_container_width=True):
            try:
                got, pending = comfy.fetch_done(images.inbox_dir())
                st.success(f"ดึงมา {got} ภาพ" + (f" — ยังรออีก {pending} ภาพ" if pending else ""))
                st.cache_data.clear()
            except Exception as e:  # noqa: BLE001
                st.error(f"ดึงไม่ได้: {e}")

    jobs = comfy.load_jobs()
    if jobs:
        label = {"queued": "⏳ รอ", "done": "✅ เข้า Inbox แล้ว", "error": "❌ error"}
        st.dataframe(pd.DataFrame([{"ชุด": j["set"], "ภาพ": j["scene"], "สถานะ": label.get(j["status"], j["status"]),
                                    "ส่งเมื่อ": j["queued_at"].replace("T", " ")} for j in reversed(jobs[-30:])]),
                     hide_index=True, use_container_width=True)
        recent = [f for j in reversed(jobs) for f in j["files"]][:12]
        shown = [f for f in recent if (images.inbox_dir() / f).exists()]
        if shown:
            st.markdown("**ภาพใหม่ใน Inbox** — ไม่ชอบภาพไหนกด 🗑️ ย้ายไป rejected")
            cols = st.columns(4)
            for i, f in enumerate(shown):
                with cols[i % 4]:
                    st.image(str(images.inbox_dir() / f), use_container_width=True)
                    if st.button("🗑️", key=f"rej_{f}"):
                        images._move(images.inbox_dir() / f, images.rejected_dir())
                        st.rerun()

# ---------- ภาพรวม ----------
with tab_home:
    measured = autopost.measured(autopost.load_log())
    upcoming = df[df["เวลาโพสต์"] > now] if not df.empty else df
    week = df[(df["เวลาโพสต์"] <= now) & (df["เวลาโพสต์"] > now - timedelta(days=7))] if not df.empty else df

    c1, c2, c3, c4 = st.columns(4)
    try:
        c1.metric("รูปรอใน Inbox", len(inbox()) if images.ready() else "—")
    except Exception as e:  # noqa: BLE001
        c1.metric("รูปรอใน Inbox", "—")
        st.error(f"อ่านรูปใน Inbox ไม่ได้: {e}")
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
        plan = timing.next_window(now, autopost.POSTS_PER_DAY, measured, days=autopost.SCHEDULE_DAYS)
        st.dataframe(pd.DataFrame(
            [{"เวลา": f"{dt:%a %d %b %H:%M}",
              "ที่มา": {"default": "ช่วงพีคทั่วไป", "learned": "จากยอดจริง", "explore": "ลองเวลาใหม่"}[w]}
             for dt, w in plan]), hide_index=True, use_container_width=True)
        st.caption(f"เรียนรู้จากโพสต์ที่ยอดนิ่งแล้ว {len(measured)} โพสต์ "
                   f"(เริ่มใช้ข้อมูลจริงเมื่อครบ {timing.MIN_POSTS_TO_LEARN})")

# ---------- ทดลองแคปชัน ----------
with tab_try:
    st.write("ให้ AI เขียนแคปชันจากรูปใน Inbox ตามสไตล์ในแท็บ 🎨 — ไม่โพสต์ ไม่ย้ายไฟล์")
    have = [p for p, k in (("claude", "ANTHROPIC_API_KEY"), ("grok", "XAI_API_KEY")) if os.getenv(k)]
    use = st.radio("ใช้ AI", have or [ai_provider()], format_func=ai_name, horizontal=True,
                   index=(have.index(ai_provider()) if ai_provider() in have else 0),
                   help="ลองเทียบสองเจ้ากับรูปเดียวกันได้ ส่วนที่ใช้โพสต์จริงตั้งในแท็บ ⚙️ ตั้งค่า")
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
                key = f"cap_{use}_{f['id']}"
                if st.button(f"✍️ เขียนแคปชัน ({ai_name(use)})", key=f"btn_{use}_{f['id']}",
                             use_container_width=True):
                    import ai
                    with st.spinner(f"{ai_name(use)} กำลังเขียน…"):
                        try:
                            st.session_state[key] = ai.caption_image(img, use=use)
                        except Exception as e:  # noqa: BLE001
                            st.session_state[key] = e
                res = st.session_state.get(key)
                if isinstance(res, Exception):
                    st.error(str(res))
                elif res is not None and res.skip:
                    st.error(f"🚫 ห้ามโพสต์ภาพนี้: {res.skip_reason}")
                elif res is not None:
                    disclosure = f"\n\n{autopost.AI_DISCLOSURE}" if autopost.AI_DISCLOSURE else ""
                    st.text_area("แคปชัน", res.caption + disclosure, height=150, key=f"ta_{use}_{f['id']}")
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
    style_path = ROOT / "style.local.md"
    default_style = ROOT / "style.md"
    st.write("AI อ่านไฟล์นี้ทุกครั้งก่อนเขียนแคปชัน แก้แล้วลองที่แท็บ ✍️ ทดลองแคปชัน ได้ทันที")
    src_path = style_path if style_path.exists() else default_style
    text = st.text_area("style", src_path.read_text(encoding="utf-8") if src_path.exists() else "",
                        height=480, label_visibility="collapsed")
    c_save, c_reset = st.columns([1, 4])
    if c_save.button("💾 บันทึกสไตล์", type="primary"):
        style_path.write_text(text, encoding="utf-8")  # เก็บแยกไฟล์ จะได้ไม่ชนกับตอนดึงอัปเดต
        for k in [k for k in st.session_state if k.startswith("cap_")]:
            del st.session_state[k]
        st.success("บันทึกแล้ว")
    if style_path.exists() and c_reset.button("↩️ กลับไปใช้สไตล์เริ่มต้น"):
        style_path.unlink()
        for k in [k for k in st.session_state if k.startswith("cap_")]:
            del st.session_state[k]
        st.rerun()

# ---------- insights ----------
with tab_insights:
    ins = autopost.INSIGHTS_PATH
    if ins.exists():
        st.markdown(ins.read_text(encoding="utf-8"))
    else:
        st.info(f"ยังไม่มีรายงาน — ต้องมีโพสต์ที่ยอดนิ่งแล้วอย่างน้อย {autopost.MIN_POSTS_TO_ANALYZE} โพสต์ "
                "แล้วกด 🧠 วิเคราะห์ความชอบ")

# ---------- ตั้งค่า ----------
ENV_PATH = ROOT / ".env"


ALLOW_EMPTY = {"AI_DISCLOSURE", "WATERMARK_TEXT", "WATERMARK_LOGO"}


def save_env(values: dict[str, str]) -> None:
    """เขียนค่าลง .env (ค่าว่าง = คงค่าเดิม ยกเว้นคีย์ใน ALLOW_EMPTY) แล้วโหลดใหม่"""
    from dotenv import set_key

    ENV_PATH.touch(exist_ok=True)
    for k, v in values.items():
        v = v.strip()
        if v or k in ALLOW_EMPTY:
            set_key(str(ENV_PATH), k, v, quote_mode="never")
            os.environ[k] = v
    import importlib
    importlib.reload(autopost)
    st.cache_data.clear()


def folder_id(text: str) -> str:
    """รับได้ทั้ง ID และลิงก์โฟลเดอร์ Google Drive"""
    text = text.strip()
    if "/folders/" in text:
        text = text.split("/folders/")[1]
    return text.split("?")[0].split("/")[0]


def is_set(k: str) -> bool:
    return bool(os.getenv(k))


with tab_setup:
    st.write("กรอกครั้งเดียว ระบบเก็บไว้ในไฟล์ `.env` บนเครื่องคุณ (ไม่ขึ้น GitHub) "
             "ช่องคีย์ที่ตั้งไว้แล้วเว้นว่างได้ จะใช้ค่าเดิม")
    if msg := st.session_state.pop("setup_msg", None):
        st.success(msg)

    # 1) AI
    key_name = {"claude": "ANTHROPIC_API_KEY", "grok": "XAI_API_KEY"}
    ai_ok = is_set(key_name[ai_provider()])
    with st.expander(("✅ " if ai_ok else "❌ ") + f"1. AI ที่ใช้เขียนแคปชัน — ตอนนี้ใช้ {ai_name()}",
                     expanded=not ai_ok):
        pick = st.radio("ใช้ AI เจ้าไหนตอนโพสต์จริง", ["claude", "grok"], format_func=ai_name,
                        index=["claude", "grok"].index(ai_provider()), horizontal=True)
        if pick != ai_provider():
            save_env({"AI_PROVIDER": pick})
            st.session_state["setup_msg"] = f"เปลี่ยนไปใช้ {ai_name(pick)} แล้ว"
            st.rerun()
        st.caption("ใส่คีย์ได้ทั้งสองเจ้า แล้วลองเทียบแคปชันในแท็บ ✍️ ทดลองแคปชัน")

        c_claude, c_grok = st.columns(2)
        with c_claude:
            st.markdown(("✅ " if is_set("ANTHROPIC_API_KEY") else "") + "**Claude** — สร้างคีย์ที่ "
                        "https://console.anthropic.com → API Keys")
            with st.form("f_claude"):
                key = st.text_input("ANTHROPIC_API_KEY", type="password",
                                    placeholder="ตั้งไว้แล้ว — เว้นว่างเพื่อใช้ค่าเดิม" if is_set("ANTHROPIC_API_KEY") else "sk-ant-…")
                c1, c2 = st.columns(2)
                save, test = c1.form_submit_button("💾 บันทึก", type="primary"), c2.form_submit_button("🧪 ทดสอบ")
            if save:
                save_env({"ANTHROPIC_API_KEY": key})
                st.session_state["setup_msg"] = "บันทึกคีย์ Claude แล้ว"
                st.rerun()
            if test:
                try:
                    import anthropic
                    anthropic.Anthropic().models.retrieve(os.getenv("CLAUDE_MODEL", "claude-opus-5-5"))
                    st.success("เชื่อมต่อ Claude ได้ ✅")
                except Exception as e:  # noqa: BLE001
                    st.error(f"เชื่อมต่อไม่ได้: {__import__('ai').api_error(e)}")
        with c_grok:
            st.markdown(("✅ " if is_set("XAI_API_KEY") else "") + "**Grok** — สร้างคีย์ที่ "
                        "https://console.x.ai → API Keys")
            with st.form("f_grok"):
                gkey = st.text_input("XAI_API_KEY", type="password",
                                     placeholder="ตั้งไว้แล้ว — เว้นว่างเพื่อใช้ค่าเดิม" if is_set("XAI_API_KEY") else "xai-…")
                gmodel = st.text_input("ชื่อรุ่น (ต้องเป็นรุ่นที่ดูรูปได้ ดูชื่อใน console.x.ai → Models)",
                                       os.getenv("GROK_MODEL", "grok-4"))
                c1, c2 = st.columns(2)
                gsave, gtest = c1.form_submit_button("💾 บันทึก", type="primary"), c2.form_submit_button("🧪 ทดสอบ")
            if gsave:
                save_env({"XAI_API_KEY": gkey, "GROK_MODEL": gmodel})
                st.session_state["setup_msg"] = "บันทึกคีย์ Grok แล้ว"
                st.rerun()
            if gtest:
                try:
                    import ai
                    m = ai.grok_client().models.retrieve(ai.grok_model())
                    st.success(f"เชื่อมต่อ Grok ได้ ✅ (รุ่น {m.id})")
                except Exception as e:  # noqa: BLE001
                    st.error(f"เชื่อมต่อไม่ได้: {__import__('ai').api_error(e)}")

    # 2) Facebook
    with st.expander(("✅ " if is_set("FB_PAGE_TOKEN") and is_set("FB_PAGE_ID") else "❌ ") + "2. Facebook Page",
                     expanded=not (is_set("FB_PAGE_TOKEN") and is_set("FB_PAGE_ID"))):
        st.markdown(
            "1. ไปที่ https://developers.facebook.com → **My Apps** → สร้างแอป → ตอนเลือก use case ให้เลือก "
            "**Manage everything on your Page** (ถ้าสร้างแอปไว้แล้ว: **Use cases → Add use case**) "
            "แล้วกด **Customize** ให้แน่ใจว่ามีสิทธิ์ `pages_manage_posts` และ `pages_read_engagement` "
            "จากนั้นเปิด **App settings → Basic** คัดลอก **App ID** และ **App Secret**\n"
            "2. เปิด [Graph API Explorer](https://developers.facebook.com/tools/explorer/) เลือกแอปของคุณ "
            "เพิ่มสิทธิ์ `pages_show_list` `pages_manage_posts` `pages_read_engagement` `pages_read_user_content` "
            "แล้วกด **Generate Access Token** → คัดลอก token\n"
            "3. วางด้านล่าง ระบบจะแปลงเป็น token ที่ไม่หมดอายุและหาเพจให้เอง")
        with st.form("f_fb"):
            c1, c2 = st.columns(2)
            app_id = c1.text_input("App ID")
            app_secret = c2.text_input("App Secret", type="password", help="ใช้ครั้งเดียวตอนแปลง token ไม่ได้บันทึกไว้")
            short = st.text_input("User Access Token จาก Graph API Explorer", type="password")
            find = st.form_submit_button("🔎 หาเพจของฉัน", type="primary")
        if find:
            import facebook
            try:
                st.session_state["fb_pages"] = facebook.long_lived_pages(app_id.strip(), app_secret.strip(), short.strip())
            except Exception as e:  # noqa: BLE001
                st.error(f"ไม่สำเร็จ: {e}")
        pages = st.session_state.get("fb_pages")
        if pages == []:
            st.warning("ไม่พบเพจ — ตอน Generate Access Token ต้องเลือกให้สิทธิ์กับเพจด้วย")
        elif pages:
            choice = st.selectbox("เลือกเพจ", pages, format_func=lambda p: f"{p['name']} ({p['id']})")
            if st.button("💾 ใช้เพจนี้", type="primary"):
                save_env({"FB_PAGE_ID": choice["id"], "FB_PAGE_TOKEN": choice["access_token"]})
                del st.session_state["fb_pages"]
                st.session_state["setup_msg"] = f"เชื่อมเพจ {choice['name']} แล้ว"
                st.rerun()
        if is_set("FB_PAGE_TOKEN") and is_set("FB_PAGE_ID") and st.button("🧪 ทดสอบเพจ"):
            import facebook
            try:
                st.success(f"เชื่อมต่อเพจ **{facebook.page_name(os.environ['FB_PAGE_ID'], os.environ['FB_PAGE_TOKEN'])}** ได้ ✅")
            except Exception as e:  # noqa: BLE001
                st.error(f"เชื่อมต่อไม่ได้: {__import__('ai').api_error(e)}")

    # 3) ที่เก็บรูป
    src = images.source()
    with st.expander(("✅ " if images.ready() else "❌ ") + "3. ที่เก็บรูป — "
                     + ("โฟลเดอร์ในเครื่อง" if src == "local" else "Google Drive"), expanded=not images.ready()):
        new_src = st.radio("หยิบรูปจาก", ["local", "drive"], index=["local", "drive"].index(src), horizontal=True,
                           format_func=lambda x: {"local": "📁 โฟลเดอร์ในเครื่อง", "drive": "☁️ Google Drive"}[x])
        if new_src != src:
            save_env({"IMAGE_SOURCE": new_src})
            st.session_state["setup_msg"] = "เปลี่ยนที่เก็บรูปแล้ว"
            st.rerun()
        if src == "local":
            st.markdown("ใส่รูปที่จะโพสต์ไว้ในโฟลเดอร์ **Inbox** ระบบจะหยิบรูปเก่าสุดก่อน "
                        "ตั้งเวลาโพสต์แล้วย้ายรูปไปโฟลเดอร์ **Archive** (รองรับ .jpg .png .webp)")
            c1, c2 = st.columns(2)
            c1.metric("รูปใน Inbox", len(images.list_inbox(10_000)))
            c1.code(str(images.inbox_dir()), language=None)
            if c1.button("📂 เปิดโฟลเดอร์ Inbox"):
                open_folder(images.inbox_dir())
            arch = images.archive_dir()
            c2.metric("รูปใน Archive", len([f for f in arch.iterdir() if f.is_file()]) if arch.exists() else 0)
            c2.code(str(arch), language=None)
            if c2.button("📂 เปิดโฟลเดอร์ Archive"):
                open_folder(arch)
            with st.form("f_local"):
                st.caption("อยากใช้โฟลเดอร์อื่น? วาง path ของโฟลเดอร์ (เช่น C:\\Users\\me\\Pictures\\fb-inbox) "
                           "เว้นว่างเพื่อใช้ค่าเดิม")
                li = st.text_input("โฟลเดอร์ Inbox")
                la = st.text_input("โฟลเดอร์ Archive")
                if st.form_submit_button("💾 บันทึกโฟลเดอร์", type="primary"):
                    save_env({"LOCAL_INBOX_DIR": li.strip().strip('"'), "LOCAL_ARCHIVE_DIR": la.strip().strip('"')})
                    st.session_state["setup_msg"] = "บันทึกโฟลเดอร์แล้ว"
                    st.rerun()
        else:
            secret_ok = (ROOT / os.getenv("GOOGLE_CLIENT_SECRET_FILE", "client_secret.json")).exists()
            token_ok = (ROOT / os.getenv("GOOGLE_TOKEN_FILE", "token.json")).exists()
            folders_ok = is_set("DRIVE_INBOX_FOLDER_ID") and is_set("DRIVE_ARCHIVE_FOLDER_ID")
            st.caption("ต้องตั้งค่า Google Cloud และ Publish app ก่อน ถ้ายุ่งยากให้ใช้โฟลเดอร์ในเครื่องแทน")
            st.markdown("**ก. โฟลเดอร์** — สร้างโฟลเดอร์ Inbox กับ Archive ใน Drive แล้ววางลิงก์โฟลเดอร์ (หรือ ID)")
            with st.form("f_folders"):
                inbox_in = st.text_input("ลิงก์โฟลเดอร์ Inbox", value=os.getenv("DRIVE_INBOX_FOLDER_ID", ""))
                archive_in = st.text_input("ลิงก์โฟลเดอร์ Archive", value=os.getenv("DRIVE_ARCHIVE_FOLDER_ID", ""))
                if st.form_submit_button("💾 บันทึกโฟลเดอร์", type="primary"):
                    save_env({"DRIVE_INBOX_FOLDER_ID": folder_id(inbox_in),
                              "DRIVE_ARCHIVE_FOLDER_ID": folder_id(archive_in)})
                    st.session_state["setup_msg"] = "บันทึกโฟลเดอร์แล้ว"
                    st.rerun()

            st.markdown(("✅ " if secret_ok else "") + "**ข. ไฟล์ client_secret.json**")
            with st.popover("วิธีเอาไฟล์นี้"):
                st.markdown(
                    "1. https://console.cloud.google.com → สร้างโปรเจกต์\n"
                    "2. **APIs & Services → Library** → เปิด **Google Drive API**\n"
                    "3. **OAuth consent screen** → External → ใส่อีเมลตัวเอง → **Publish app** "
                    "(ถ้าไม่ publish ต้องล็อกอินใหม่ทุก 7 วัน)\n"
                    "4. **Credentials → Create Credentials → OAuth client ID → Desktop app** → Download JSON")
            up = st.file_uploader("อัปโหลดไฟล์ JSON ที่ดาวน์โหลดมา", type="json", label_visibility="collapsed")
            if up is not None:
                import json
                try:
                    data = json.loads(up.getvalue())
                    if "installed" not in data:
                        st.error("ไฟล์นี้ไม่ใช่ OAuth client แบบ Desktop app — สร้างใหม่โดยเลือกประเภท Desktop app")
                    else:
                        (ROOT / "client_secret.json").write_bytes(up.getvalue())
                        st.success("บันทึก client_secret.json แล้ว")
                        secret_ok = True
                except json.JSONDecodeError:
                    st.error("อ่านไฟล์ไม่ได้ — ต้องเป็นไฟล์ JSON ที่ดาวน์โหลดจาก Google Cloud")

            st.markdown(("✅ " if token_ok else "") + "**ค. ล็อกอิน Google**")
            st.caption("เบราว์เซอร์จะเปิดแท็บใหม่ให้ล็อกอิน ถ้าเจอคำเตือนว่าแอปยังไม่ผ่านการตรวจสอบ "
                       "ให้กด Advanced → Continue (เป็นแอปของคุณเอง)")
            if st.button("🔑 ล็อกอิน Google Drive", disabled=not secret_ok,
                         help=None if secret_ok else "อัปโหลด client_secret.json ก่อน"):
                run("drive-login")
                st.rerun()
            if token_ok and folders_ok and st.button("🧪 ทดสอบ Drive"):
                try:
                    import drive
                    st.success(f"เชื่อมต่อ Drive ได้ ✅ — มีรูปใน Inbox {len(drive.list_inbox_images(100))} รูป")
                except Exception as e:  # noqa: BLE001
                    st.error(f"เชื่อมต่อไม่ได้: {__import__('ai').api_error(e)}")

    # 4) ตัวเลือกอื่น
    with st.expander("4. ตัวเลือกอื่น"):
        with st.form("f_opts"):
            ppd = st.number_input("จำนวนโพสต์ต่อวัน", 1, 10, autopost.POSTS_PER_DAY)
            langs = ["English", "ไทย"]
            cur = os.getenv("POST_LANGUAGE", "English")
            lang = st.selectbox("ภาษาแคปชัน", langs, index=langs.index(cur) if cur in langs else 0)
            days = st.number_input("ตั้งโพสต์ล่วงหน้ากี่วัน", 1, 28, autopost.SCHEDULE_DAYS,
                                   help="กดตั้งเวลาโพสต์ครั้งเดียว ได้โพสต์ครบหลายวัน เช่น 7 = เปิดโปรแกรมกดสัปดาห์ละครั้ง")
            disc = st.text_input("ป้ายบอกว่าเป็นภาพ AI ท้ายโพสต์", autopost.AI_DISCLOSURE,
                                 help="Meta กำหนดให้บอกว่าภาพสมจริงสร้างด้วย AI — ไม่แนะนำให้ลบ")
            if st.form_submit_button("💾 บันทึก", type="primary"):
                save_env({"POSTS_PER_DAY": str(ppd), "SCHEDULE_DAYS": str(days), "AI_DISCLOSURE": disc,
                          "POST_LANGUAGE": lang})
                st.session_state["setup_msg"] = "บันทึกตัวเลือกแล้ว"
                st.rerun()

    # 5) ลายน้ำ
    import watermark
    wm = watermark.settings()
    with st.expander("5. ลายน้ำ" + (" ✅" if watermark.enabled(wm) else " (ปิดอยู่)")):
        st.caption("ใส่ข้อความหรือโลโก้ลงภาพตอนโพสต์ — ภาพต้นฉบับในโฟลเดอร์ไม่ถูกแก้")
        logo_path = ROOT / "watermark_logo.png"
        with st.form("f_wm"):
            wtext = st.text_input("ข้อความลายน้ำ (เว้นว่าง = ไม่ใส่)", wm["text"], placeholder="@yourpage")
            up = st.file_uploader("หรืออัปโหลดโลโก้ .png พื้นใส (ถ้ามีโลโก้ จะใช้แทนข้อความ)", type=["png"])
            c1, c2 = st.columns(2)
            wpos = c1.selectbox("ตำแหน่ง", watermark.POSITIONS, index=watermark.POSITIONS.index(wm["position"]),
                                format_func=lambda p: {"bottom-right": "ขวาล่าง", "bottom-left": "ซ้ายล่าง",
                                                       "bottom-center": "กลางล่าง", "top-right": "ขวาบน",
                                                       "top-left": "ซ้ายบน", "center": "กลางภาพ"}[p])
            wop = c2.slider("ความทึบ (%)", 10, 100, int(wm["opacity"] * 100))
            wsize = st.slider("ขนาด (% ของความกว้างภาพ)", 2, 40, int(round(wm["size"] * 100)),
                              help="ข้อความประมาณ 3-5, โลโก้ประมาณ 10-20")
            b1, b2 = st.columns(2)
            wsave = b1.form_submit_button("💾 บันทึก", type="primary")
            woff = b2.form_submit_button("🚫 ปิดลายน้ำ")
        if wsave:
            vals = {"WATERMARK_TEXT": wtext, "WATERMARK_POSITION": wpos,
                    "WATERMARK_OPACITY": str(wop), "WATERMARK_SIZE": str(wsize)}
            if up is not None:
                logo_path.write_bytes(up.getvalue())
                vals["WATERMARK_LOGO"] = logo_path.name
            save_env(vals)
            st.session_state["setup_msg"] = "บันทึกลายน้ำแล้ว"
            st.rerun()
        if woff:
            logo_path.unlink(missing_ok=True)
            save_env({"WATERMARK_TEXT": "", "WATERMARK_LOGO": ""})
            st.session_state["setup_msg"] = "ปิดลายน้ำแล้ว"
            st.rerun()
        if wm["logo"]:
            st.caption(f"ใช้โลโก้: {Path(wm['logo']).name}")
        if watermark.enabled(wm):
            import images as _images
            sample = _images.list_inbox(1) if _images.ready() else []
            if sample:
                try:
                    st.image(watermark.apply(_images.read(sample[0]["id"]), wm),
                             caption=f"ตัวอย่างกับ {sample[0]['name']}", width=360)
                except Exception as e:  # noqa: BLE001
                    st.warning(f"ทำตัวอย่างไม่ได้: {e}")
            else:
                st.caption("ใส่รูปใน Inbox สักรูปเพื่อดูตัวอย่าง")

    st.caption("ถ้าจะให้ GitHub Actions รันเองทุกวันด้วย ต้องใส่ค่าเดียวกันใน GitHub → Settings → Secrets (ดู README.md)")
