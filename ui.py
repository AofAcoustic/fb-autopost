"""หน้าควบคุม fb-autopost   เปิดด้วย:  streamlit run ui.py"""

from __future__ import annotations

import io
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

import profiles  # noqa: I001  (ต้องมาก่อน: โหลด .env)
import autopost
import filters
import images
import timing

ROOT = Path(__file__).parent
BAR = "#E0457B"  # สีเดียวทั้งหน้า (ตรงกับธีม): กราฟทุกอันมีชุดข้อมูลเดียว
TIME_COL = {"เวลาโพสต์": st.column_config.DatetimeColumn("เวลาโพสต์", format="ddd D MMM HH:mm")}

st.set_page_config(page_title="fb-autopost", page_icon="📸", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 2.2rem; max-width: 1280px;}
.hero {display:flex; align-items:center; gap:16px; padding:18px 22px; margin-bottom:6px; border-radius:18px;
       background: linear-gradient(120deg, #FFE3EC 0%, #FFF4E8 55%, #EAF2FF 100%); border:1px solid #F6D6E1;}
.hero .logo {font-size:2.3rem; line-height:1;}
.hero h1 {font-size:1.7rem; margin:0; padding:0; color:#2B2230;}
.hero p {margin:2px 0 0; color:#7A6470; font-size:.95rem;}
[data-testid="stMetric"] {background:#FFFFFF; border:1px solid #F1DCE4; border-radius:16px; padding:14px 18px;
                          box-shadow:0 1px 3px rgba(224,69,123,.06);}
[data-testid="stMetricLabel"] p {color:#7A6470;}
[data-testid="stImage"] img {border-radius:12px;}
[data-testid="stVerticalBlockBorderWrapper"] {background:#FFFFFF; box-shadow:0 1px 3px rgba(43,34,48,.05);}
.stTabs [data-baseweb="tab-list"] {gap:4px; border-bottom:1px solid #F1DCE4;}
.stTabs [data-baseweb="tab"] {padding:10px 14px; border-radius:12px 12px 0 0;}
.stTabs [aria-selected="true"] {background:#FCEFF4;}
[data-testid="stSidebar"] h2 {font-size:1.15rem;}
</style>
<div class="hero"><div class="logo">📸</div><div><h1>fb-autopost</h1>
<p>หลายเพจ · อัปโหลดภาพ · ใส่ลายน้ำ/ฟิลเตอร์ · ให้ AI เขียนแคปชัน · ตั้งเวลาโพสต์ช่วงที่คนดูเยอะที่สุด</p></div></div>
""", unsafe_allow_html=True)

# ---------- โปรไฟล์เพจ ----------
if "migrated" not in st.session_state:
    st.session_state["migrated"] = profiles.migrate_legacy()  # ของเดิมแบบเพจเดียว -> โปรไฟล์แรก
SLUGS = profiles.all_slugs()
if not SLUGS:
    st.subheader("👋 เริ่มจากสร้างโปรไฟล์เพจแรก")
    st.write("แต่ละเพจมีโปรไฟล์ของตัวเอง: โฟลเดอร์ภาพ, ลายน้ำ, สไตล์แคปชัน, จำนวนโพสต์/วัน, AI ที่ใช้ และสถิติแยกกัน "
             "ส่วน API key ของ Claude/Grok ใส่ครั้งเดียวใช้ได้ทุกเพจ")
    with st.form("f_first"):
        first = st.text_input("ชื่อเพจ (ตั้งเองได้ ใช้แสดงในโปรแกรม)", placeholder="เช่น Sunny Girls")
        if st.form_submit_button("สร้างโปรไฟล์", type="primary", icon=":material/add:"):
            st.session_state["profile"] = profiles.create(first)
            st.rerun()
    st.stop()
if st.session_state.get("profile") not in SLUGS:
    st.session_state["profile"] = profiles.last_used() or SLUGS[0]
PROFILE = st.session_state["profile"]
if profiles.last_used() != PROFILE:
    profiles.remember(PROFILE)  # เปิดโปรแกรมครั้งหน้าเจอเพจล่าสุด
profiles.activate(PROFILE)
PAGE_NAME = profiles.display_name(PROFILE)
PAGE_DIR = profiles.folder(PROFILE)


# ---------- helpers ----------
CMD_NAMES = {"daily": "รันประจำวัน", "schedule": "ตั้งเวลาโพสต์", "collect": "ดึงยอด",
             "analyze": "วิเคราะห์ความชอบ", "drive-login": "ล็อกอิน Google Drive"}


def run(*args: str, all_pages: bool = False) -> None:
    """รันคำสั่งของ autopost.py กับเพจที่เลือก (หรือทุกเพจ) แล้วแสดงผล"""
    who = "ทุกเพจ" if all_pages else PAGE_NAME
    label = f"{CMD_NAMES.get(args[0], args[0])}{' (ทดลอง)' if '--dry-run' in args else ''} — {who}"
    target = ["--all"] if all_pages else ["--profile", PROFILE]
    env = {k: v for k, v in os.environ.items() if k not in profiles.PROFILE_KEYS and k not in profiles.PATH_KEYS}
    env["PYTHONIOENCODING"] = "utf-8"
    with st.status(f"กำลังรัน: {label}", expanded=True) as s:
        p = subprocess.run([sys.executable, "autopost.py", *args, *target], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        st.code((p.stdout + p.stderr).strip() or "(ไม่มีข้อความ)", language=None)
        s.update(label=f"{label} — {'สำเร็จ' if p.returncode == 0 else 'มีข้อผิดพลาด'}",
                 state="complete" if p.returncode == 0 else "error", expanded=p.returncode != 0)
    st.cache_data.clear()


def posts_df() -> pd.DataFrame:
    rows = []
    for r in autopost.this_page(autopost.load_log()):
        s = r.get("stats") or {}
        rows.append({
            "_key": autopost.record_key(r),
            "เวลาโพสต์": datetime.fromisoformat(r["publish_at_local"]),
            "ไฟล์": r.get("filename", ""),
            "แคปชัน": r.get("caption", ""),
            "reactions": s.get("reactions"),
            "comments": s.get("comments"),
            "shares": s.get("shares"),
            "engagement": r.get("engagement"),
            "ช่วงเวลา": r.get("slot_reason", ""),
            "ล้างแล้ว": bool(r.get("cleared")),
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
def inbox(profile: str, limit: int = 50) -> list[dict]:
    return images.list_inbox(limit)  # profile อยู่ในคีย์แคช: แต่ละเพจแคชแยกกัน


@st.cache_data(show_spinner=False)
def image_bytes(profile: str, file_id: str) -> bytes:
    return images.read(file_id)


def save_page(values: dict[str, str]) -> None:
    """บันทึกค่าของเพจที่เลือกอยู่ (profiles/<เพจ>/profile.env)"""
    profiles.save(PROFILE, values)
    st.cache_data.clear()


def save_global(values: dict[str, str]) -> None:
    """บันทึกค่าที่ใช้ร่วมกันทุกเพจ (.env หลัก)"""
    profiles.save_global(values)
    st.cache_data.clear()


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


def ai_style_path() -> Path:
    import ai
    return ai.style_path()


def setup_status() -> dict[str, bool]:
    return {
        f"คีย์ AI ({ai_name()})": bool(os.getenv("XAI_API_KEY" if ai_provider() == "grok" else "ANTHROPIC_API_KEY")),
        "Facebook Page ID (FB_PAGE_ID)": bool(os.getenv("FB_PAGE_ID")),
        "Facebook Page token (FB_PAGE_TOKEN)": bool(os.getenv("FB_PAGE_TOKEN")),
        "ที่เก็บรูป": images.ready(),
    }


# ---------- sidebar ----------
def setup_ready() -> bool:
    return all(setup_status().values())


@st.dialog("➕ เพิ่มเพจ")
def add_page_dialog() -> None:
    with st.form("f_new_page", border=False):
        new_name = st.text_input("ชื่อเพจใหม่", placeholder="เช่น Beach Babes")
        copy = st.selectbox("คัดลอกสไตล์และการตั้งค่าจาก", [None] + SLUGS,
                            format_func=lambda x: "— เริ่มใหม่ —" if x is None else profiles.display_name(x),
                            help="คัดลอกสไตล์แคปชัน ลายน้ำ จำนวนโพสต์/วัน และ AI ที่ใช้ (ไม่คัดลอกเพจ Facebook และภาพ)")
        if st.form_submit_button("สร้าง", type="primary", icon=":material/add:"):
            st.session_state["profile"] = profiles.create(new_name, copy_from=copy)
            st.session_state["setup_msg"] = (f"สร้างเพจ {new_name.strip() or 'เพจใหม่'} แล้ว — "
                                             "เชื่อม Facebook ที่แท็บ ⚙️ ตั้งค่าเพจ")
            st.rerun()
    st.caption("มีหลายเพจใน Facebook? เพิ่มทีเดียวทุกเพจได้ที่แท็บ 🔑 ตั้งค่ารวม → 2. Facebook")


with st.sidebar:
    st.header("📄 เพจ")
    pick_profile = st.selectbox("เลือกเพจที่จะจัดการ", SLUGS, index=SLUGS.index(PROFILE),
                                format_func=profiles.display_name, label_visibility="collapsed")
    if pick_profile != PROFILE:
        st.session_state["profile"] = pick_profile
        for k in [k for k in st.session_state if k.startswith(("cap_", "ta_", "limit_")) or k == "flt_sample"]:
            del st.session_state[k]
        st.rerun()
    if st.button("เพิ่มเพจ", icon=":material/add:", use_container_width=True):
        add_page_dialog()

    ready = setup_ready()
    if not ready:
        st.warning("เพจนี้ตั้งค่ายังไม่ครบ — ดูแท็บ ⚙️ ตั้งค่าเพจ")
    st.divider()
    st.header("🎛️ สั่งงาน")
    dry = st.toggle("ทดลองเท่านั้น (ไม่โพสต์ ไม่ย้ายไฟล์)", value=True,
                    help="ปิดสวิตช์นี้เมื่อพร้อมโพสต์จริง · โหมดทดลองยังเรียก AI เขียนแคปชัน (เสียค่า AI)")
    st.caption(":orange-badge[โหมดทดลอง]" if dry else ":green-badge[โพสต์จริง]")
    dry_arg = ["--dry-run"] if dry else []
    st.markdown(f"**เพจนี้: {PAGE_NAME}**")
    if st.button("ตั้งเวลาโพสต์", icon=":material/event_upcoming:", type="primary", use_container_width=True,
                 disabled=not ready, help="หยิบภาพจากคิวของเพจนี้ ให้ AI เขียนแคปชัน แล้วตั้งเวลาบน Facebook"):
        run("schedule", *dry_arg)
    c1, c2 = st.columns(2)
    if c1.button("ดึงยอด", icon=":material/monitoring:", use_container_width=True, disabled=not ready):
        run("collect")
    if c2.button("วิเคราะห์", icon=":material/psychology:", use_container_width=True, disabled=not ready,
                 help="ให้ AI สรุปว่าคนดูเพจนี้ชอบภาพแบบไหน"):
        run("analyze")
    if len(SLUGS) > 1:
        st.markdown("**ทุกเพจ**")
        if st.button(f"รันประจำวันทุกเพจ ({len(SLUGS)})", icon=":material/play_arrow:", use_container_width=True,
                     help="ทีละเพจ: ดึงยอด + วิเคราะห์ (ถ้าถึงรอบ) + ตั้งเวลาโพสต์ · เพจที่ตั้งค่าไม่ครบจะขึ้น error แล้วข้ามไป"):
            run("daily", *dry_arg, all_pages=True)
    else:
        if st.button("รันประจำวัน", icon=":material/play_arrow:", use_container_width=True, disabled=not ready,
                     help="ดึงยอด + วิเคราะห์ (ถ้าถึงรอบ) + ตั้งเวลาโพสต์"):
            run("daily", *dry_arg)

tab_all, tab_home, tab_img, tab_stats, tab_cap, tab_setup, tab_global = st.tabs(
    ["🗂️ ทุกเพจ", "🏠 ภาพรวม", "🖼️ ภาพและคิว", "📈 โพสต์และผล", "✍️ แคปชัน", "⚙️ ตั้งค่าเพจ", "🔑 ตั้งค่ารวม"])

if moved := st.session_state.pop("migrated", None):
    st.success(f"ย้ายการตั้งค่าเดิม ภาพ และประวัติโพสต์ เข้าโปรไฟล์ '{profiles.display_name(moved)}' แล้ว "
               f"(โฟลเดอร์ {profiles.folder(moved)}) — เปลี่ยนชื่อได้ที่ ⚙️ ตั้งค่าเพจ")
    st.session_state["migrated"] = None

df = posts_df()
now = autopost.now()

# ---------- จัดการภาพ ----------
@st.cache_data(show_spinner=False, max_entries=500)
def thumb(path: str, mtime: float, size: int = 420) -> bytes:
    """ภาพย่อ (แคชตามเวลาแก้ไฟล์) จะได้ไม่ต้องส่งไฟล์เต็มไปที่เบราว์เซอร์"""
    import io

    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((size, size * 2))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def show_thumb(f: Path) -> None:
    try:
        st.image(thumb(str(f), f.stat().st_mtime), use_container_width=True)
    except Exception:  # noqa: BLE001
        st.caption("เปิดภาพไม่ได้")


def gallery(files: list[Path], key: str, actions, per_row: int = 5, page: int = 20,
            label=lambda i, f: f.name) -> None:
    """แสดงภาพเป็นการ์ด actions(i, f, cols) วาดปุ่มของแต่ละการ์ด"""
    if not files:
        st.caption("ยังไม่มีภาพ")
        return
    limit = st.session_state.get(f"limit_{key}", page)
    for start in range(0, min(len(files), limit), per_row):
        cols = st.columns(per_row)
        for j, f in enumerate(files[start:start + per_row]):
            i = start + j
            with cols[j].container(border=True):
                show_thumb(f)
                st.markdown(label(i, f))
                actions(i, f)
    if len(files) > limit:
        if st.button(f"แสดงเพิ่ม ({len(files) - limit} ภาพ)", key=f"more_{key}", icon=":material/expand_more:"):
            st.session_state[f"limit_{key}"] = limit + page
            st.rerun()


def _b64(img: Image.Image) -> str:
    import base64
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def compare_view(before: Image.Image, after: Image.Image, mode: str, height: int, label: str) -> None:
    """ภาพตัวอย่างฟิลเตอร์ 3 แบบ: ภาพใหญ่ / ซ้าย-ขวา / สไลด์เทียบ"""
    import html as _html
    import streamlit.components.v1 as components

    b, a, lab = _b64(before), _b64(after), _html.escape(label)
    css = """<style>
    body{margin:0;font-family:'Prompt',sans-serif;color:#555}
    .wrap{display:flex;justify-content:center;gap:10px;height:%dpx}
    .pane{position:relative;display:flex;flex-direction:column;align-items:center;min-width:0}
    .pane img{max-height:calc(%dpx - 26px);max-width:100%%;border-radius:12px;display:block}
    .cap{font-size:13px;margin-top:6px}
    .cmp{position:relative;display:inline-block;max-height:calc(%dpx - 26px);user-select:none;touch-action:none}
    .cmp img{display:block;max-height:calc(%dpx - 26px);max-width:100%%;border-radius:12px}
    .cmp .top{position:absolute;inset:0;width:100%%;height:100%%;clip-path:inset(0 0 0 50%%)}
    .bar{position:absolute;top:0;bottom:0;left:50%%;width:3px;background:#fff;box-shadow:0 0 6px #0008;transform:translateX(-50%%);pointer-events:none}
    .knob{position:absolute;top:50%%;left:50%%;width:38px;height:38px;border-radius:50%%;background:#E0457B;color:#fff;
          transform:translate(-50%%,-50%%);display:flex;align-items:center;justify-content:center;font-size:16px;
          box-shadow:0 2px 8px #0006;pointer-events:none}
    .tag{position:absolute;top:10px;padding:3px 10px;border-radius:99px;background:#0007;color:#fff;font-size:12px;pointer-events:none}
    .hold{cursor:pointer}
    </style>""" % ((height,) * 4)
    if mode == "side":
        body = (f'<div class="wrap"><div class="pane"><img src="{b}"><div class="cap">ต้นฉบับ</div></div>'
                f'<div class="pane"><img src="{a}"><div class="cap">{lab}</div></div></div>')
    elif mode == "slide":
        body = f"""<div class="wrap"><div class="pane"><div class="cmp" id="c">
          <img src="{b}" draggable="false"><img class="top" id="t" src="{a}" draggable="false">
          <div class="bar" id="bar"></div><div class="knob" id="k">⇆</div>
          <div class="tag" style="left:10px">ต้นฉบับ</div><div class="tag" style="right:10px">{lab}</div></div>
          <div class="cap">ลากเส้นกลางภาพไปซ้าย-ขวาเพื่อเทียบ</div></div></div>
        <script>
        const c=document.getElementById('c'),t=document.getElementById('t'),bar=document.getElementById('bar'),k=document.getElementById('k');
        let drag=false;
        function set(x){{const r=c.getBoundingClientRect();let p=Math.min(100,Math.max(0,(x-r.left)/r.width*100));
          t.style.clipPath='inset(0 0 0 '+p+'%)';bar.style.left=p+'%';k.style.left=p+'%';}}
        c.addEventListener('pointerdown',e=>{{e.preventDefault();drag=true;c.setPointerCapture(e.pointerId);set(e.clientX)}});
        c.addEventListener('pointermove',e=>{{if(drag)set(e.clientX)}});
        ['pointerup','pointercancel'].forEach(n=>c.addEventListener(n,()=>drag=false));
        c.addEventListener('dragstart',e=>e.preventDefault());
        </script>"""
    else:  # ภาพใหญ่: กดค้างเพื่อดูต้นฉบับ
        body = f"""<div class="wrap"><div class="pane"><div class="cmp hold" id="c">
          <img id="i" src="{a}" draggable="false"><div class="tag" style="left:10px" id="g">{lab}</div></div>
          <div class="cap">กดค้างที่ภาพเพื่อดูต้นฉบับ</div></div></div>
        <script>
        const c=document.getElementById('c'),i=document.getElementById('i'),g=document.getElementById('g');
        const show=o=>{{i.src=o?"{b}":"{a}";g.textContent=o?"ต้นฉบับ":"{lab}"}};
        c.addEventListener('pointerdown',()=>show(1));['pointerup','pointerleave'].forEach(e=>c.addEventListener(e,()=>show(0)));
        </script>"""
    components.html(css + body, height=height + 10)


def flash(msg: str, kind: str = "success") -> None:
    st.session_state["img_msg"] = (kind, msg)
    st.cache_data.clear()
    st.rerun()


with tab_img:
    import watermark

    if m := st.session_state.pop("img_msg", None):
        getattr(st, m[0])(m[1])
    wm = watermark.settings()
    wm_on = watermark.enabled(wm)
    local = images.source() == "local"

    if not local:
        st.info("หน้านี้ใช้กับภาพในเครื่อง — เพจนี้ตั้งให้ใช้ Google Drive อยู่ (เปลี่ยนได้ที่ ⚙️ ตั้งค่าเพจ)")
    else:
        queue_files = images.inbox_files()
        metas = {f: watermark.read_meta(f) for f in queue_files}
        marked = {f for f in queue_files if metas[f]["wm"]}
        log_all = autopost.load_log()
        upcoming_posts = sorted((r for r in autopost.active(log_all)
                                 if datetime.fromisoformat(r["publish_at_local"]) > autopost.now()),
                                key=lambda r: r["publish_at_local"])
        rejected = images.folder_files(images.rejected_dir())

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("⏳ รอโพสต์", len(queue_files))
        m2.metric("💧 ใส่ลายน้ำแล้ว", f"{len(marked)}/{len(queue_files)}" if queue_files else "0")
        m3.metric("🗓️ ตั้งเวลาแล้ว", len(upcoming_posts))
        m4.metric("🚫 ไม่ผ่าน / เอาออก", len(rejected))

        up_col, act_col = st.columns([3, 2], gap="large")
        with up_col.container(border=True):
            st.markdown("#### 📤 อัปโหลดภาพ")
            n_up = st.session_state.get("up_n", 0)
            ups = st.file_uploader("ลากภาพมาวาง หรือกดเลือก (เลือกได้หลายภาพ)", type=["jpg", "jpeg", "png", "webp"],
                                   accept_multiple_files=True, key=f"uploader_{n_up}", label_visibility="collapsed")
            auto_wm = st.checkbox("ใส่ลายน้ำทันที", value=wm_on, disabled=not wm_on,
                                  help="ต้นฉบับจะถูกย้ายไปเก็บในโฟลเดอร์ originals ของเพจนี้" if wm_on
                                  else "ตั้งลายน้ำก่อน (ด้านล่าง)")
            if st.button(f"เพิ่ม {len(ups)} ภาพเข้าคิว" if ups else "เพิ่มเข้าคิว", type="primary",
                         icon=":material/add_photo_alternate:", disabled=not ups, use_container_width=True):
                saved, errs = 0, []
                for u in ups:
                    try:
                        p = images.save_upload(u.name, u.getvalue())
                        if auto_wm and wm_on:
                            images.bake_watermark(p, wm)
                        saved += 1
                    except Exception as e:  # noqa: BLE001
                        errs.append(f"{u.name}: {e}")
                st.session_state["up_n"] = n_up + 1  # ล้างช่องอัปโหลด
                flash(f"เพิ่ม {saved} ภาพเข้าคิวแล้ว" + (" พร้อมลายน้ำ" if auto_wm and wm_on else "")
                      + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""), "warning" if errs else "success")

        with act_col.container(border=True):
            st.markdown("#### ⚡ จัดการทั้งคิว")
            todo = [f for f in queue_files if f not in marked]
            if st.button(f"ใส่ลายน้ำ {len(todo)} ภาพที่ยังไม่มี", icon=":material/water_drop:",
                         use_container_width=True, disabled=not (todo and wm_on)):
                bar_ = st.progress(0.0)
                done, errs = 0, []
                for i, f in enumerate(todo, 1):
                    try:
                        done += bool(images.bake_watermark(f, wm))
                    except Exception as e:  # noqa: BLE001
                        errs.append(f"{f.name}: {e}")
                    bar_.progress(i / len(todo))
                flash(f"ใส่ลายน้ำแล้ว {done} ภาพ — ต้นฉบับอยู่ในโฟลเดอร์ originals"
                      + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""))
            edited = [f for f in queue_files if metas[f]["orig"]]
            if st.button("เอาต้นฉบับกลับ (ถอดฟิลเตอร์/ลายน้ำ)", icon=":material/undo:", use_container_width=True,
                         disabled=not edited, help="ใช้ตอนอยากเปลี่ยนลายน้ำ หรือเลิกใช้ฟิลเตอร์: ได้ภาพต้นฉบับกลับมาในคิว"):
                n, kept = images.restore_originals()
                flash(f"เอาต้นฉบับกลับเข้าคิวแล้ว {n} ภาพ"
                      + (f" (อีก {kept} ภาพโพสต์ไปแล้ว ต้นฉบับยังเก็บไว้)" if kept else ""))
            if st.button("ตั้งเวลาโพสต์ภาพในคิว" + (" (ทดลอง)" if dry else ""), type="primary",
                         icon=":material/event_upcoming:", use_container_width=True, disabled=not (ready and queue_files),
                         help="ใช้ปุ่มสลับ 'ทดลองเท่านั้น' ที่แถบซ้าย เพื่อเลือกระหว่างทดลองกับโพสต์จริง"):
                run("schedule", *(["--dry-run"] if dry else []))
            if st.button("เปิดโฟลเดอร์ภาพ", icon=":material/folder_open:", use_container_width=True):
                open_folder(images.inbox_dir().parent)

        with st.expander("💧 ตั้งค่าลายน้ำ" + (" — เปิดอยู่" if wm_on else " — ปิดอยู่"), expanded=not wm_on):
            left, right = st.columns([3, 2], gap="large")
            with left:
                logo_path = PAGE_DIR / "watermark_logo.png"
                with st.form("f_wm", border=False):
                    wtext = st.text_input("ข้อความลายน้ำ (เว้นว่าง = ไม่ใส่)", wm["text"], placeholder="@yourpage")
                    up = st.file_uploader("หรืออัปโหลดโลโก้ .png พื้นใส (ถ้ามีโลโก้ จะใช้แทนข้อความ)", type=["png"])
                    c1, c2 = st.columns(2)
                    wpos = c1.selectbox("ตำแหน่ง", watermark.POSITIONS,
                                        index=watermark.POSITIONS.index(wm["position"]),
                                        format_func=lambda p: {"bottom-right": "ขวาล่าง", "bottom-left": "ซ้ายล่าง",
                                                               "bottom-center": "กลางล่าง", "top-right": "ขวาบน",
                                                               "top-left": "ซ้ายบน", "center": "กลางภาพ"}[p])
                    wop = c2.slider("ความทึบ (%)", 10, 100, int(wm["opacity"] * 100))
                    wsize = st.slider("ขนาด (% ของความกว้างภาพ)", 2, 40, int(round(wm["size"] * 100)),
                                      help="ข้อความประมาณ 3-5, โลโก้ประมาณ 10-20")
                    b1, b2 = st.columns(2)
                    wsave = b1.form_submit_button("บันทึก", type="primary", icon=":material/save:",
                                                  use_container_width=True)
                    woff = b2.form_submit_button("ปิดลายน้ำ", icon=":material/block:", use_container_width=True)
                if wsave:
                    vals = {"WATERMARK_TEXT": wtext, "WATERMARK_POSITION": wpos,
                            "WATERMARK_OPACITY": str(wop), "WATERMARK_SIZE": str(wsize)}
                    if up is not None:
                        logo_path.write_bytes(up.getvalue())
                        vals["WATERMARK_LOGO"] = logo_path.name
                    save_page(vals)
                    flash("บันทึกลายน้ำแล้ว — ภาพที่ใส่ไปแล้วจะไม่เปลี่ยน ถ้าอยากเปลี่ยนให้กด 'เอาต้นฉบับกลับ' แล้วใส่ใหม่")
                if woff:
                    logo_path.unlink(missing_ok=True)
                    save_page({"WATERMARK_TEXT": "", "WATERMARK_LOGO": ""})
                    flash("ปิดลายน้ำแล้ว")
                if wm["logo"]:
                    st.caption(f"ใช้โลโก้: {Path(wm['logo']).name}")
            with right:
                sample = next((f for f in queue_files if f not in marked), None)
                if not wm_on:
                    st.info("ใส่ข้อความหรือโลโก้แล้วกดบันทึก จะเห็นตัวอย่างตรงนี้")
                elif sample:
                    try:
                        st.image(watermark.apply(thumb(str(sample), sample.stat().st_mtime, 900), wm),
                                 caption=f"ตัวอย่าง: {sample.name}", use_container_width=True)
                    except Exception as e:  # noqa: BLE001
                        st.warning(f"ทำตัวอย่างไม่ได้: {e}")
                else:
                    st.caption("อัปโหลดภาพสักภาพเพื่อดูตัวอย่าง")

        # ---- ฟิลเตอร์ ----

        presets = filters.all_presets()
        flat = {f"{g} · {n}": p for g, items in presets.items() for n, p in items.items()}
        NONE = "— ไม่ใช้พรีเซ็ต (ปรับเอง) —"

        def load_preset() -> None:
            p = flat.get(st.session_state["flt_preset"], filters.DEFAULT)
            for k in list(filters.CONTROLS) + ["strength"]:
                st.session_state[f"flt_{k}"] = float(p[k]) if k == "exposure" else int(p[k])

        if "flt_strength" not in st.session_state:
            st.session_state["flt_preset"] = NONE
            load_preset()
        if st.session_state.get("flt_pending") in flat:  # เพิ่งนำเข้า/บันทึก: เลือกพรีเซ็ตนั้นให้เลย
            st.session_state["flt_preset"] = st.session_state.pop("flt_pending")
            load_preset()

        with st.expander("🎨 ฟิลเตอร์ภาพ", expanded=st.session_state.get("flt_open", False)):
            if not queue_files:
                st.caption("อัปโหลดภาพเข้าคิวก่อน แล้วค่อยเลือกฟิลเตอร์")
            else:
                ctl, prev = st.columns([1, 2], gap="large")
                with ctl:
                    st.selectbox("พรีเซ็ต", [NONE] + list(flat), key="flt_preset", on_change=load_preset,
                                 help="เลือกแล้วปรับค่าต่อได้ ค่าที่ปรับจะใช้กับภาพตอนกดปุ่มด้านล่าง")
                    strength = st.slider("ความเข้มของฟิลเตอร์ (%)", 0, 200, key="flt_strength",
                                         help="100% = ตามพรีเซ็ต · ต่ำกว่า = อ่อนลง · สูงกว่า (ถึง 200%) = เข้มกว่าพรีเซ็ต")
                    params = {}
                    for grp in ("แสง", "สี", "เอฟเฟกต์"):
                        st.markdown(f"**{grp}**")
                        for k, (label, lo, hi, g) in filters.CONTROLS.items():
                            if g != grp:
                                continue
                            if k == "exposure":
                                params[k] = st.slider(label, float(lo), float(hi), step=0.05, key=f"flt_{k}")
                            else:
                                params[k] = st.slider(label, int(lo), int(hi), key=f"flt_{k}")
                    params["strength"] = strength
                    base_p = flat.get(st.session_state["flt_preset"], filters.DEFAULT)
                    params |= {k: base_p[k] for k in ("bw", "tone", "lut")}  # ขาวดำ/โทนสี/LUT มาจากพรีเซ็ต
                    fname = (st.session_state["flt_preset"].split(" · ", 1)[-1]
                             if st.session_state["flt_preset"] != NONE else "ปรับเอง")
                    if any(params[k] != base_p[k] for k in filters.CONTROLS) and fname != "ปรับเอง":
                        fname += " (ปรับ)"
                    if strength != 100:
                        fname += f" {strength}%"
                with prev:
                    pick = st.selectbox("ภาพตัวอย่าง", queue_files, format_func=lambda f: f.name, key="flt_sample")
                    base, _, _ = images._source_of(pick)
                    v1, v2 = st.columns([3, 2])
                    with v1:
                        pv_mode = st.segmented_control(
                            "แบบแสดงภาพ", ["big", "side", "slide"], key="flt_view", default="slide",
                            format_func={"big": "🖼️ ภาพใหญ่", "side": "◧ ซ้าย-ขวา", "slide": "⇆ สไลด์เทียบ"}.get)
                    with v2:
                        pv_h = st.select_slider("ความสูงภาพ", [600, 750, 900, 1100, 1300], value=900, key="flt_h",
                                                format_func=lambda h: f"{h}px")
                    small = ImageOps.exif_transpose(Image.open(io.BytesIO(base))).convert("RGB")
                    small.thumbnail((1600, pv_h * 2))  # คมพอสำหรับจอความละเอียดสูง
                    compare_view(small, filters.render(small, params), pv_mode or "slide", pv_h, fname)
                    st.caption("ฟิลเตอร์แต่งจากต้นฉบับเสมอ เปลี่ยนกี่ครั้งคุณภาพก็ไม่ลดสะสม · "
                               "ภาพที่มีลายน้ำ ระบบจะใส่ลายน้ำให้ใหม่ทับฟิลเตอร์")
                    a1, a2 = st.columns(2)
                    if a1.button("ใช้กับภาพนี้", type="primary", icon=":material/check:", use_container_width=True):
                        st.session_state["flt_open"] = True
                        images.apply_filter(pick, params, fname, wm)
                        flash(f"ใส่ฟิลเตอร์ {fname} ให้ {pick.name} แล้ว")
                    if a2.button(f"ใช้กับทุกภาพในคิว ({len(queue_files)})", icon=":material/done_all:",
                                 use_container_width=True):
                        st.session_state["flt_open"] = True
                        bar_ = st.progress(0.0, text="กำลังใส่ฟิลเตอร์…")
                        errs = []
                        for i, f in enumerate(queue_files, 1):
                            try:
                                images.apply_filter(f, params, fname, wm)
                            except Exception as e:  # noqa: BLE001
                                errs.append(f"{f.name}: {e}")
                            bar_.progress(i / len(queue_files), text=f"กำลังใส่ฟิลเตอร์… {i}/{len(queue_files)}")
                        flash(f"ใส่ฟิลเตอร์ {fname} ให้ {len(queue_files) - len(errs)} ภาพแล้ว"
                              + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""))
                    with st.popover("บันทึก / จัดการพรีเซ็ต", icon=":material/bookmark_add:", use_container_width=True):
                        new_name = st.text_input("ชื่อพรีเซ็ตใหม่", placeholder="เช่น Soft Milk ของฉัน")
                        if st.button("บันทึกค่าปัจจุบันเป็นพรีเซ็ต", disabled=not new_name.strip()):
                            st.session_state["flt_open"] = True
                            filters.save_my_preset(new_name, params)
                            st.session_state["flt_pending"] = f"ของฉัน · {new_name.strip()}"
                            flash(f"บันทึกพรีเซ็ต {new_name.strip()} แล้ว (อยู่ในหมวด 'ของฉัน')")
                        mine = filters.load_my_presets()
                        if mine:
                            gone = st.selectbox("ลบพรีเซ็ตของฉัน", list(mine))
                            if st.button("ลบ", icon=":material/delete:"):
                                st.session_state["flt_open"] = True
                                filters.delete_my_preset(gone)
                                flash(f"ลบพรีเซ็ต {gone} แล้ว")
                    st.markdown("**📥 นำเข้าฟิลเตอร์**")
                    ups_f = st.file_uploader(
                        "นำเข้าฟิลเตอร์", type=filters.IMPORT_TYPES, accept_multiple_files=True,
                        key=f"flt_up_{st.session_state.get('flt_up_n', 0)}", label_visibility="collapsed",
                        help=".xmp / .dng / .lrtemplate = พรีเซ็ตแบบ Lightroom (LightCraft, Lightroom, VSCO ฯลฯ ส่งออกได้) · "
                             ".cube = LUT (Photoshop, DaVinci, CapCut) · .json = พรีเซ็ตที่ส่งออกจากหน้านี้")
                    if ups_f and st.button(f"นำเข้า {len(ups_f)} ไฟล์", icon=":material/download:", type="primary"):
                        st.session_state["flt_open"] = True
                        got, bad = [], []
                        for u in ups_f:
                            try:
                                got += filters.import_filter(u.name, u.getvalue())
                            except Exception as e:  # noqa: BLE001
                                bad.append(f"{u.name}: {e}")
                        st.session_state["flt_up_n"] = st.session_state.get("flt_up_n", 0) + 1
                        if got:
                            st.session_state["flt_pending"] = got[0]
                        flash((f"นำเข้าแล้ว: {', '.join(got)}" if got else "นำเข้าไม่สำเร็จ")
                              + (" | อ่านไม่ได้: " + "; ".join(bad) if bad else ""),
                              "success" if got and not bad else "warning" if got else "error")
                    if filters.load_my_presets():
                        st.download_button("ส่งออกพรีเซ็ตของฉัน (.json)", filters.export_my_presets(),
                                           file_name="my_presets.json", mime="application/json",
                                           icon=":material/upload:")

        view = st.segmented_control(
            "ดูภาพ", ["⏳ รอโพสต์", "🗓️ ตั้งเวลาแล้ว", "🚫 ไม่ผ่าน / เอาออก", "🗂️ ต้นฉบับ"],
            default="⏳ รอโพสต์", key="img_view", label_visibility="collapsed") or "⏳ รอโพสต์"

        if view.startswith("⏳"):
            st.caption("เรียงตามลำดับที่จะถูกโพสต์ · ⬆️ = ให้โพสต์ก่อน · 💧 = ใส่ลายน้ำภาพนี้ · 🗑️ = เอาออกจากคิว (ย้ายไปไม่ผ่าน)")

            def inbox_actions(i: int, f: Path) -> None:
                c1, c2, c3 = st.columns(3)
                if c1.button("", key=f"front_{f.name}", icon=":material/vertical_align_top:", help="โพสต์ภาพนี้ก่อน",
                             disabled=i == 0, use_container_width=True):
                    images.move_to_front(f)
                    flash(f"{f.name} จะถูกโพสต์ก่อน")
                if c2.button("", key=f"wm_{f.name}", icon=":material/water_drop:", help="ใส่ลายน้ำภาพนี้",
                             disabled=f in marked or not wm_on, use_container_width=True):
                    images.bake_watermark(f, wm)
                    flash(f"ใส่ลายน้ำ {f.name} แล้ว")
                if c3.button("", key=f"rm_{f.name}", icon=":material/delete:", help="เอาออกจากคิว",
                             use_container_width=True):
                    images.remove_from_inbox(f)
                    flash(f"เอา {f.name} ออกจากคิวแล้ว (อยู่ในหมวดไม่ผ่าน / เอาออก)")

            gallery(queue_files, "queue_files", inbox_actions,
                    label=lambda i, f: f"**#{i + 1}** · {'💧 ' if f in marked else ''}"
                                       f"{'🎨 ' + metas[f]['filter'] + ' · ' if metas[f]['filter'] else ''}`{f.name}`")

        elif view.startswith("🗓️"):
            arch = images.archive_dir()
            by_name = {(r.get("archived_as") or r["filename"]): r for r in upcoming_posts}
            files = [arch / n for n in by_name if (arch / n).exists()]
            missing = len(upcoming_posts) - len(files)
            st.caption("ภาพที่ตั้งเวลาไว้บน Facebook แล้ว เรียงตามเวลาโพสต์ · 🗑️ = ยกเลิกโพสต์นี้บน Facebook แล้วเอาภาพกลับเข้าคิว"
                       + (f" · ไม่เจอไฟล์ภาพ {missing} โพสต์ (ดู/ลบได้ที่แท็บ 📈 โพสต์และผล)" if missing else ""))

            def sched_label(i: int, f: Path) -> str:
                r = by_name[f.name]
                t = datetime.fromisoformat(r["publish_at_local"])
                return f"**{t:%a %d %b · %H:%M}**  \n{((r.get('caption') or '').splitlines() or [''])[0][:60]}"

            def sched_actions(i: int, f: Path) -> None:
                r = by_name[f.name]
                with st.popover("ยกเลิกโพสต์", icon=":material/delete:", use_container_width=True):
                    st.caption("ลบโพสต์ที่ตั้งเวลาไว้บน Facebook แล้วเอาภาพกลับเข้าคิว")
                    if st.button("ยืนยันยกเลิก", key=f"del_{autopost.record_key(r)}", type="primary"):
                        n, errs = autopost.delete_posts([autopost.record_key(r)], back_to_queue=True)
                        flash(f"ยกเลิกโพสต์แล้ว — {f.name} กลับเข้าคิว" if n else f"ลบไม่สำเร็จ: {'; '.join(errs)}",
                              "success" if n else "error")

            gallery(files, "sched", sched_actions, label=sched_label)

        elif view.startswith("🚫"):
            st.caption("ภาพที่ AI ไม่ให้โพสต์ หรือที่คุณเอาออกจากคิว · ↩️ = กลับเข้าคิว")

            def rej_actions(i: int, f: Path) -> None:
                if st.button("กลับเข้าคิว", key=f"back_{f.name}", icon=":material/undo:", use_container_width=True):
                    images.back_to_inbox(f)
                    flash(f"{f.name} กลับเข้าคิวแล้ว")

            gallery(rejected, "rej", rej_actions)

        else:
            st.caption("ต้นฉบับก่อนใส่ลายน้ำ (ไม่ถูกลบ) · ถ้าอยากเปลี่ยนลายน้ำ ใช้ปุ่ม 'เอาต้นฉบับกลับ' ด้านบน")
            if st.button("เปิดโฟลเดอร์ต้นฉบับ", icon=":material/folder_open:"):
                open_folder(images.originals_dir())
            gallery(images.folder_files(images.originals_dir()), "orig", lambda i, f: None)

# ---------- ทุกเพจ ----------
def page_summary(slug: str) -> dict:
    """สรุปของแต่ละเพจ (สลับไปอ่านค่าของเพจนั้นชั่วคราว แล้วกลับมาเพจที่เลือกอยู่)"""
    profiles.activate(slug)
    try:
        log = autopost.load_log()
        mine = autopost.active(log)
        t = autopost.now()
        upcoming_t = sorted(datetime.fromisoformat(r["publish_at_local"]) for r in mine
                            if datetime.fromisoformat(r["publish_at_local"]) > t)
        week = [r for r in autopost.this_page(log)
                if t - timedelta(days=7) < datetime.fromisoformat(r["publish_at_local"]) <= t]
        eng = [r["engagement"] for r in week if r.get("engagement") is not None]
        try:
            queue_n = len(images.list_inbox(10_000)) if images.ready() else None
        except Exception:  # noqa: BLE001
            queue_n = None
        return {"slug": slug, "name": profiles.display_name(slug), "ok": all(setup_status().values()),
                "status": setup_status(), "ai": ai_name(), "ppd": autopost.posts_per_day(),
                "queue": queue_n, "upcoming": len(upcoming_t), "next": upcoming_t[0] if upcoming_t else None,
                "week": len(week), "eng": sum(eng) / len(eng) if eng else None,
                "days_left": (queue_n // autopost.posts_per_day()) if queue_n is not None else None}
    finally:
        profiles.activate(PROFILE)


with tab_all:
    st.caption("ภาพรวมทุกเพจ · กด 'จัดการเพจนี้' เพื่อสลับไปเพจนั้น · ปุ่มรันทุกเพจอยู่ที่แถบซ้าย")
    rows = [page_summary(s_) for s_ in SLUGS]
    for start in range(0, len(rows), 3):
        cols = st.columns(3)
        for col, r in zip(cols, rows[start:start + 3]):
            with col.container(border=True):
                head = f"### {'✅' if r['ok'] else '⚠️'} {r['name']}"
                st.markdown(head + ("  :violet-badge[กำลังจัดการ]" if r["slug"] == PROFILE else ""))
                if not r["ok"]:
                    st.caption("ยังไม่ครบ: " + ", ".join(k for k, v in r["status"].items() if not v))
                m1, m2 = st.columns(2)
                m1.metric("รอในคิว", "—" if r["queue"] is None else r["queue"],
                          help="ภาพในคิวพอโพสต์ได้อีกกี่วัน: " + ("—" if r["days_left"] is None else f"{r['days_left']} วัน"))
                m2.metric("ตั้งเวลาแล้ว", r["upcoming"])
                m3, m4 = st.columns(2)
                m3.metric("โพสต์ 7 วัน", r["week"])
                m4.metric("engagement เฉลี่ย", "—" if r["eng"] is None else f"{r['eng']:.0f}")
                st.caption(f"{r['ai']} · {r['ppd']} โพสต์/วัน · โพสต์ถัดไป: "
                           + (f"{r['next']:%a %d %b %H:%M}" if r["next"] else "—")
                           + (" · ⚠️ ภาพใกล้หมด" if r["days_left"] is not None and r["days_left"] < 1 else ""))
                if r["slug"] != PROFILE and st.button("จัดการเพจนี้", key=f"go_{r['slug']}",
                                                      icon=":material/arrow_forward:", use_container_width=True):
                    st.session_state["profile"] = r["slug"]
                    st.rerun()

# ---------- ภาพรวม ----------
with tab_home:
    measured = autopost.measured(autopost.load_log())
    upcoming = df[(df["เวลาโพสต์"] > now) & ~df["ล้างแล้ว"]] if not df.empty else df
    week = df[(df["เวลาโพสต์"] <= now) & (df["เวลาโพสต์"] > now - timedelta(days=7))] if not df.empty else df

    c1, c2, c3, c4 = st.columns(4)
    try:
        c1.metric("รูปรอในคิว", len(inbox(PROFILE)) if images.ready() else "—")
    except Exception as e:  # noqa: BLE001
        c1.metric("รูปรอในคิว", "—")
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
        plan = timing.next_window(now, autopost.posts_per_day(), measured, days=autopost.schedule_days())
        st.dataframe(pd.DataFrame(
            [{"เวลา": f"{dt:%a %d %b %H:%M}",
              "ที่มา": {"default": "ช่วงพีคทั่วไป", "learned": "จากยอดจริง", "explore": "ลองเวลาใหม่"}[w]}
             for dt, w in plan]), hide_index=True, use_container_width=True)
        st.caption(f"เรียนรู้จากโพสต์ที่ยอดนิ่งแล้ว {len(measured)} โพสต์ "
                   f"(เริ่มใช้ข้อมูลจริงเมื่อครบ {timing.MIN_POSTS_TO_LEARN})")

# ---------- ผลโพสต์ ----------
with tab_stats:
    if m := st.session_state.pop("post_msg", None):
        getattr(st, m[0])(m[1])
    st.subheader("🗂️ โพสต์ของเพจนี้")
    mine = df[~df["ล้างแล้ว"] | (df["เวลาโพสต์"] > now)] if not df.empty else df
    if mine.empty:
        st.info("ยังไม่มีโพสต์ที่ตั้งเวลาหรือโพสต์ไปแล้ว")
    else:
        table = (mine.assign(เลือก=False,
                             สถานะ=mine["เวลาโพสต์"].map(lambda t: "🗓️ ตั้งเวลาไว้" if t > now else "✅ โพสต์แล้ว"))
                 .sort_values("เวลาโพสต์", ascending=False)
                 [["เลือก", "สถานะ", "เวลาโพสต์", "ไฟล์", "แคปชัน", "reactions", "comments", "_key"]])
        edited = st.data_editor(
            table, hide_index=True, use_container_width=True, key=f"posts_{PROFILE}",
            disabled=[c for c in table.columns if c != "เลือก"],
            column_config=TIME_COL | {"_key": None, "เลือก": st.column_config.CheckboxColumn("เลือก", width="small"),
                                      "แคปชัน": st.column_config.TextColumn("แคปชัน", width="large")})
        chosen = edited.loc[edited["เลือก"], "_key"].tolist()
        d1, d2, d3 = st.columns([2, 2, 3])
        back = d1.checkbox("เอาภาพกลับเข้าคิว", value=True, help="ภาพจะถูกตั้งโพสต์ใหม่ได้ในรอบถัดไป")
        sure = d2.checkbox(f"ยืนยันลบ {len(chosen)} โพสต์", key=f"del_sure_{len(chosen)}", disabled=not chosen)
        if d3.button(f"ลบโพสต์ที่เลือกบน Facebook ({len(chosen)})", icon=":material/delete_forever:",
                     type="primary", disabled=not (chosen and sure), use_container_width=True):
            with st.spinner("กำลังลบบน Facebook…"):
                n, errs = autopost.delete_posts(chosen, back_to_queue=back)
            st.session_state["post_msg"] = (
                ("success" if not errs else "warning"),
                f"ลบแล้ว {n} โพสต์" + (" ภาพกลับเข้าคิวแล้ว" if back and n else "")
                + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""))
            st.cache_data.clear()
            st.rerun()
        st.caption("ลบแล้วโพสต์จะหายจาก Facebook จริง (ทั้งที่โพสต์แล้วและที่ตั้งเวลาไว้) ยอดของโพสต์นั้นจะไม่ถูกใช้เรียนรู้อีก")

    n_active = len(autopost.active(autopost.load_log()))
    with st.expander(f"🧹 ล้างประวัติโดยไม่ลบโพสต์ ({n_active})"):
        st.caption("ใช้เมื่อแก้ภาพแล้วอยากลงใหม่ — ระบบจะลืมว่าภาพไหนเคยโพสต์และช่วงเวลาไหนถูกจองไว้ของเพจนี้ "
                   "แต่ไม่ลบโพสต์บน Facebook ยอดไลก์/คอมเมนต์เดิมยังเก็บไว้ใช้เรียนรู้")
        sure_c = st.checkbox("เข้าใจแล้ว ล้างเลย", key=f"clear_sure_{n_active}")
        if st.button("ล้างประวัติ", icon=":material/delete_sweep:", disabled=not (sure_c and n_active)):
            n, upcoming_n = autopost.clear_history()
            st.session_state["post_msg"] = ("success", f"ล้างแล้ว {n} โพสต์ — ย้ายภาพกลับคิวแล้วกดตั้งเวลาโพสต์ได้เลย"
                                            + (f" (ยังมี {upcoming_n} โพสต์ตั้งเวลาค้างบน Facebook — ลบด้วยตารางด้านบนได้)"
                                               if upcoming_n else ""))
            st.cache_data.clear()
            st.rerun()

    st.divider()
    st.subheader("📊 ผลโพสต์")
    done = df[df["engagement"].notna()] if not df.empty else df
    if done.empty:
        st.info("ยังไม่มียอดของโพสต์ — กด ดึงยอด ที่แถบซ้าย หลังโพสต์ขึ้นแล้ว")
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

# ---------- แคปชัน ----------
with tab_cap:
    cap_view = st.segmented_control(
        "แคปชัน", ["🎨 สไตล์ของเพจ", "✍️ ทดลองเขียน", "🧠 สิ่งที่คนดูชอบ"], default="🎨 สไตล์ของเพจ",
        key="cap_view", label_visibility="collapsed") or "🎨 สไตล์ของเพจ"

    if cap_view.startswith("🎨"):
        style_file = ai_style_path()
        st.write(f"AI อ่านสไตล์นี้ทุกครั้งก่อนเขียนแคปชันของเพจ **{PAGE_NAME}** "
                 "(แต่ละเพจมีสไตล์ของตัวเอง) แก้แล้วลองที่ ✍️ ทดลองเขียน ได้ทันที")
        text = st.text_area("style", style_file.read_text(encoding="utf-8") if style_file.exists() else "",
                            height=480, label_visibility="collapsed", key=f"style_{PROFILE}")
        c_save, c_reset = st.columns([1, 3])
        if c_save.button("บันทึกสไตล์", type="primary", icon=":material/save:"):
            style_file.parent.mkdir(parents=True, exist_ok=True)
            style_file.write_text(text, encoding="utf-8")
            for k in [k for k in st.session_state if k.startswith("cap_") and k != "cap_view"]:
                del st.session_state[k]
            st.success("บันทึกแล้ว")
        if c_reset.button("ใช้สไตล์เริ่มต้นของโปรแกรม", icon=":material/restart_alt:"):
            style_file.write_text((ROOT / "style.md").read_text(encoding="utf-8"), encoding="utf-8")
            st.session_state.pop(f"style_{PROFILE}", None)
            st.rerun()

    elif cap_view.startswith("✍️"):
        st.write("ให้ AI เขียนแคปชันจากรูปในคิวของเพจนี้ ตามสไตล์ของเพจ — ไม่โพสต์ ไม่ย้ายไฟล์ (เสียค่า AI ครั้งละภาพ)")
        have = [p for p, k in (("claude", "ANTHROPIC_API_KEY"), ("grok", "XAI_API_KEY")) if os.getenv(k)]
        use = st.radio("ใช้ AI", have or [ai_provider()], format_func=ai_name, horizontal=True,
                       index=(have.index(ai_provider()) if ai_provider() in have else 0),
                       help="ลองเทียบสองเจ้ากับรูปเดียวกันได้ ส่วนที่ใช้โพสต์จริงของเพจนี้ตั้งในแท็บ ⚙️ ตั้งค่าเพจ")
        if not ready:
            st.info("ตั้งค่าให้ครบก่อน (แท็บ ⚙️ ตั้งค่าเพจ)")
        else:
            files = inbox(PROFILE)
            if not files:
                st.info("ไม่มีรูปในคิวของเพจนี้ — อัปโหลดที่แท็บ 🖼️ ภาพและคิว")
            n = st.slider("จำนวนรูปที่แสดง", 1, 12, min(4, len(files))) if len(files) > 1 else len(files)
            cols = st.columns(4)
            for i, f in enumerate(files[:n]):
                with cols[i % 4]:
                    img = image_bytes(PROFILE, f["id"])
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
                        st.text_area("แคปชัน", autopost.with_disclosure(res.caption), height=150, key=f"ta_{use}_{f['id']}")
                        st.caption(" · ".join(v for v in res.tags.model_dump().values()))

    else:
        ins = autopost.insights_path()
        if ins.exists():
            st.markdown(ins.read_text(encoding="utf-8"))
        else:
            st.info(f"ยังไม่มีรายงานของเพจนี้ — ต้องมีโพสต์ที่ยอดนิ่งแล้วอย่างน้อย {autopost.MIN_POSTS_TO_ANALYZE} โพสต์ "
                    "แล้วกด วิเคราะห์ ที่แถบซ้าย")

# ---------- ตั้งค่า ----------
def folder_id(text: str) -> str:
    """รับได้ทั้ง ID และลิงก์โฟลเดอร์ Google Drive"""
    text = text.strip()
    if "/folders/" in text:
        text = text.split("/folders/")[1]
    return text.split("?")[0].split("/")[0]


def is_set(k: str) -> bool:
    return bool(os.getenv(k))


def fb_fetch_form(form_key: str) -> None:
    """ฟอร์มแปลง token -> รายชื่อเพจทั้งหมดที่ดูแล (เก็บใน session_state['fb_pages'])"""
    with st.popover("วิธีเอา App ID / token"):
        st.markdown(
            "1. https://developers.facebook.com → **My Apps** → สร้างแอป → use case **Manage everything on your Page** "
            "ให้มีสิทธิ์ `pages_manage_posts` และ `pages_read_engagement` → **App settings → Basic** คัดลอก **App ID** และ **App Secret**\n"
            "2. [Graph API Explorer](https://developers.facebook.com/tools/explorer/) → เลือกแอป → เพิ่มสิทธิ์ `pages_show_list` "
            "`pages_manage_posts` `pages_read_engagement` `pages_read_user_content` → **Generate Access Token** "
            "(ตอนเลือกเพจ ติ๊กให้ครบทุกเพจที่จะใช้) → คัดลอก token\n"
            "3. **สำคัญ:** สลับแอปเป็นโหมด **Live** ไม่อย่างนั้นโพสต์จะเห็นแค่คุณคนเดียว")
    with st.form(form_key):
        c1, c2 = st.columns(2)
        app_id = c1.text_input("App ID", os.getenv("FB_APP_ID", ""))
        app_secret = c2.text_input("App Secret", type="password", help="ใช้ครั้งเดียวตอนแปลง token ไม่ได้บันทึกไว้")
        short = st.text_input("User Access Token จาก Graph API Explorer", type="password")
        find = st.form_submit_button("หาเพจของฉัน", type="primary", icon=":material/search:")
    if find:
        import facebook
        try:
            st.session_state["fb_pages"] = facebook.long_lived_pages(app_id.strip(), app_secret.strip(), short.strip())
            if app_id.strip():
                save_global({"FB_APP_ID": app_id.strip()})
        except Exception as e:  # noqa: BLE001
            st.error(f"ไม่สำเร็จ: {e}")


def page_ids() -> dict[str, str]:
    """Page ID -> โปรไฟล์ ที่เชื่อมไว้แล้ว"""
    return {profiles.read(s_).get("FB_PAGE_ID", ""): s_ for s_ in SLUGS if profiles.read(s_).get("FB_PAGE_ID")}


with tab_setup:
    st.caption(f"การตั้งค่าของเพจ **{PAGE_NAME}** เท่านั้น — เก็บใน `{PAGE_DIR / 'profile.env'}` (ไม่ขึ้น GitHub) "
               "· API key ของ AI อยู่ที่แท็บ 🔑 ตั้งค่ารวม")
    if msg := st.session_state.pop("setup_msg", None):
        st.success(msg)
    vals = profiles.read(PROFILE)

    # 1) ชื่อ
    with st.expander("1. ชื่อเพจในโปรแกรม", expanded=False):
        with st.form("f_name"):
            nm = st.text_input("ชื่อ", PAGE_NAME)
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                save_page({"PROFILE_NAME": nm})
                st.session_state["setup_msg"] = "เปลี่ยนชื่อแล้ว"
                st.rerun()

    # 2) Facebook
    fb_ok = is_set("FB_PAGE_TOKEN") and is_set("FB_PAGE_ID")
    with st.expander(("✅ " if fb_ok else "❌ ") + "2. เพจ Facebook" + (f" — ID {os.getenv('FB_PAGE_ID')}" if fb_ok else ""),
                     expanded=not fb_ok):
        pages = st.session_state.get("fb_pages")
        if not pages:
            st.caption("ถ้าเคยกด 'หาเพจของฉัน' ในแท็บ 🔑 ตั้งค่ารวมแล้ว รายชื่อเพจจะขึ้นตรงนี้ให้เลือกเลย")
            fb_fetch_form("f_fb_page")
        if pages == []:
            st.warning("ไม่พบเพจ — ตอน Generate Access Token ต้องเลือกให้สิทธิ์กับเพจด้วย")
        elif pages:
            taken = page_ids()
            choice = st.selectbox("เลือกเพจ Facebook สำหรับโปรไฟล์นี้", pages,
                                  format_func=lambda p_: f"{p_['name']} ({p_['id']})"
                                  + (f" — ใช้กับ {profiles.display_name(taken[p_['id']])} อยู่"
                                     if p_["id"] in taken and taken[p_["id"]] != PROFILE else ""))
            if st.button("ใช้เพจนี้", type="primary", icon=":material/link:"):
                upd = {"FB_PAGE_ID": choice["id"], "FB_PAGE_TOKEN": choice["access_token"]}
                if PAGE_NAME in ("เพจใหม่", "เพจหลัก") or PAGE_NAME.startswith("page"):
                    upd["PROFILE_NAME"] = choice["name"]
                save_page(upd)
                st.session_state["setup_msg"] = f"เชื่อมเพจ {choice['name']} แล้ว"
                st.rerun()
        if fb_ok and st.button("ทดสอบเพจ", icon=":material/science:"):
            import facebook
            try:
                st.success(f"เชื่อมต่อเพจ **{facebook.page_name(os.environ['FB_PAGE_ID'], os.environ['FB_PAGE_TOKEN'])}** ได้ ✅")
            except Exception as e:  # noqa: BLE001
                st.error(f"เชื่อมต่อไม่ได้: {__import__('ai').api_error(e)}")

    # 3) AI และแคปชัน
    with st.expander(f"3. AI และแคปชัน — ใช้ {ai_name()}"):
        with st.form("f_ai_page"):
            pick = st.radio("AI ที่ใช้เขียนแคปชันของเพจนี้", ["claude", "grok"], format_func=ai_name,
                            index=["claude", "grok"].index(ai_provider()), horizontal=True)
            langs = ["English", "ไทย"]
            cur = os.getenv("POST_LANGUAGE", "English")
            lang = st.selectbox("ภาษาแคปชัน", langs, index=langs.index(cur) if cur in langs else 0)
            disc = st.text_input("ป้ายบอกว่าเป็นภาพ AI ท้ายโพสต์", autopost.disclosure(),
                                 help="Meta กำหนดให้บอกว่าภาพสมจริงสร้างด้วย AI — ไม่แนะนำให้ลบ")
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                save_page({"AI_PROVIDER": pick, "POST_LANGUAGE": lang, "AI_DISCLOSURE": disc})
                st.session_state["setup_msg"] = "บันทึกแล้ว"
                st.rerun()
        key_name = {"claude": "ANTHROPIC_API_KEY", "grok": "XAI_API_KEY"}[ai_provider()]
        if not is_set(key_name):
            st.warning(f"ยังไม่ได้ใส่คีย์ {ai_name()} — ใส่ที่แท็บ 🔑 ตั้งค่ารวม")
        st.caption("สไตล์แคปชันของเพจนี้แก้ที่แท็บ ✍️ แคปชัน")

    # 4) การโพสต์
    with st.expander(f"4. การโพสต์ — {autopost.posts_per_day()} โพสต์/วัน, ตั้งล่วงหน้า {autopost.schedule_days()} วัน"):
        with st.form("f_post_opts"):
            ppd = st.number_input("จำนวนโพสต์ต่อวัน", 1, 10, autopost.posts_per_day())
            days = st.number_input("ตั้งโพสต์ล่วงหน้ากี่วัน", 1, 28, autopost.schedule_days(),
                                   help="กดตั้งเวลาโพสต์ครั้งเดียว ได้โพสต์ครบหลายวัน เช่น 7 = เปิดโปรแกรมกดสัปดาห์ละครั้ง")
            if st.form_submit_button("บันทึก", type="primary", icon=":material/save:"):
                save_page({"POSTS_PER_DAY": str(ppd), "SCHEDULE_DAYS": str(days)})
                st.session_state["setup_msg"] = "บันทึกแล้ว"
                st.rerun()
        st.caption("เวลาโพสต์ระบบเลือกให้เอง จากยอดจริงของเพจนี้ (ดูได้ที่แท็บ 🏠 ภาพรวม) · ลายน้ำตั้งที่แท็บ 🖼️ ภาพและคิว")

    # 5) ที่เก็บรูป
    src = images.source()
    with st.expander(("✅ " if images.ready() else "❌ ") + "5. ที่เก็บรูป — "
                     + ("โฟลเดอร์ในเครื่อง" if src == "local" else "Google Drive"), expanded=not images.ready()):
        new_src = st.radio("หยิบรูปจาก", ["local", "drive"], index=["local", "drive"].index(src), horizontal=True,
                           format_func=lambda x: {"local": "📁 โฟลเดอร์ในเครื่อง (แนะนำ)", "drive": "☁️ Google Drive"}[x])
        if new_src != src:
            save_page({"IMAGE_SOURCE": new_src})
            st.session_state["setup_msg"] = "เปลี่ยนที่เก็บรูปแล้ว"
            st.rerun()
        if src == "local":
            st.markdown("อัปโหลดภาพที่แท็บ 🖼️ ภาพและคิว หรือก๊อปไฟล์ใส่โฟลเดอร์ **inbox** ของเพจนี้ได้โดยตรง")
            c1, c2 = st.columns(2)
            c1.code(str(images.inbox_dir()), language=None)
            if c1.button("เปิดโฟลเดอร์ inbox", icon=":material/folder_open:"):
                open_folder(images.inbox_dir())
            c2.code(str(images.archive_dir()), language=None)
            if c2.button("เปิดโฟลเดอร์ archive", icon=":material/folder_open:"):
                open_folder(images.archive_dir())
            with st.form("f_local"):
                st.caption("อยากใช้โฟลเดอร์อื่น? วาง path (เช่น C:\\Users\\me\\Pictures\\pageA) เว้นว่าง = ใช้ค่าเดิม")
                li = st.text_input("โฟลเดอร์ inbox")
                la = st.text_input("โฟลเดอร์ archive")
                if st.form_submit_button("บันทึกโฟลเดอร์", type="primary", icon=":material/save:"):
                    save_page({"LOCAL_INBOX_DIR": li.strip().strip('"'), "LOCAL_ARCHIVE_DIR": la.strip().strip('"')})
                    st.session_state["setup_msg"] = "บันทึกโฟลเดอร์แล้ว"
                    st.rerun()
        else:
            st.caption("ต้องตั้งค่า Google (client_secret + ล็อกอิน) ที่แท็บ 🔑 ตั้งค่ารวม ก่อน · แต่ละเพจใช้โฟลเดอร์ Drive ของตัวเอง")
            with st.form("f_folders"):
                inbox_in = st.text_input("ลิงก์โฟลเดอร์ Inbox ใน Drive", value=os.getenv("DRIVE_INBOX_FOLDER_ID", ""))
                archive_in = st.text_input("ลิงก์โฟลเดอร์ Archive ใน Drive", value=os.getenv("DRIVE_ARCHIVE_FOLDER_ID", ""))
                if st.form_submit_button("บันทึกโฟลเดอร์", type="primary", icon=":material/save:"):
                    save_page({"DRIVE_INBOX_FOLDER_ID": folder_id(inbox_in),
                               "DRIVE_ARCHIVE_FOLDER_ID": folder_id(archive_in)})
                    st.session_state["setup_msg"] = "บันทึกโฟลเดอร์แล้ว"
                    st.rerun()

    # 6) ลบโปรไฟล์
    with st.expander("🗑️ ลบโปรไฟล์เพจนี้"):
        st.caption("ไม่ลบโพสต์บน Facebook · ไฟล์ทั้งหมดของโปรไฟล์ (ภาพ ประวัติ สไตล์) จะถูกย้ายไปเก็บที่ "
                   f"`{profiles.TRASH_DIR}` เอากลับได้โดยย้ายโฟลเดอร์กลับมาที่ profiles")
        sure_d = st.checkbox(f"ยืนยันลบโปรไฟล์ {PAGE_NAME}", key=f"rm_sure_{PROFILE}")
        if st.button("ลบโปรไฟล์", icon=":material/delete:", disabled=not sure_d):
            dest = profiles.remove(PROFILE)
            st.session_state.pop("profile", None)
            st.session_state["setup_msg"] = f"ลบโปรไฟล์ {PAGE_NAME} แล้ว (เก็บไว้ที่ {dest})"
            st.rerun()

with tab_global:
    st.caption("ค่าที่ใช้ร่วมกันทุกเพจ — เก็บใน `.env` ที่โฟลเดอร์โปรแกรม (ไม่ขึ้น GitHub) ช่องคีย์ที่ตั้งไว้แล้วเว้นว่างได้")
    if msg := st.session_state.pop("global_msg", None):
        st.success(msg)

    # 1) AI keys
    with st.expander(("✅ " if is_set("ANTHROPIC_API_KEY") or is_set("XAI_API_KEY") else "❌ ") + "1. API key ของ AI",
                     expanded=not (is_set("ANTHROPIC_API_KEY") or is_set("XAI_API_KEY"))):
        st.caption("ใส่ได้ทั้งสองเจ้า แต่ละเพจเลือกเองว่าจะใช้เจ้าไหน (⚙️ ตั้งค่าเพจ → 3) · เปิดโปรแกรมทิ้งไว้ไม่เสียเงิน "
                   "เสียเฉพาะตอนเขียนแคปชัน/วิเคราะห์")
        c_claude, c_grok = st.columns(2)
        with c_claude:
            st.markdown(("✅ " if is_set("ANTHROPIC_API_KEY") else "") + "**Claude** — สร้างคีย์ที่ "
                        "https://console.anthropic.com → API Keys")
            with st.form("f_claude"):
                key = st.text_input("ANTHROPIC_API_KEY", type="password",
                                    placeholder="ตั้งไว้แล้ว — เว้นว่างเพื่อใช้ค่าเดิม" if is_set("ANTHROPIC_API_KEY") else "sk-ant-…")
                c1, c2 = st.columns(2)
                save, test = c1.form_submit_button("บันทึก", type="primary"), c2.form_submit_button("ทดสอบ")
            if save:
                save_global({"ANTHROPIC_API_KEY": key})
                st.session_state["global_msg"] = "บันทึกคีย์ Claude แล้ว"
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
                gsave, gtest = c1.form_submit_button("บันทึก", type="primary"), c2.form_submit_button("ทดสอบ")
            if gsave:
                save_global({"XAI_API_KEY": gkey, "GROK_MODEL": gmodel})
                st.session_state["global_msg"] = "บันทึกคีย์ Grok แล้ว"
                st.rerun()
            if gtest:
                try:
                    import ai
                    m = ai.grok_client().models.retrieve(ai.grok_model())
                    st.success(f"เชื่อมต่อ Grok ได้ ✅ (รุ่น {m.id})")
                except Exception as e:  # noqa: BLE001
                    st.error(f"เชื่อมต่อไม่ได้: {__import__('ai').api_error(e)}")

    # 2) Facebook หลายเพจ
    with st.expander("2. Facebook — เพิ่มหลายเพจทีเดียว / ต่ออายุ token", expanded=False):
        st.caption("กรอกครั้งเดียว ได้รายชื่อทุกเพจที่คุณดูแล แล้วสร้างโปรไฟล์ให้ทุกเพจที่เลือก "
                   "หรืออัปเดต token ให้เพจที่มีโปรไฟล์อยู่แล้ว (ใช้ตอน token เสีย/เปลี่ยนสิทธิ์)")
        fb_fetch_form("f_fb_all")
        pages = st.session_state.get("fb_pages")
        if pages == []:
            st.warning("ไม่พบเพจ — ตอน Generate Access Token ต้องเลือกให้สิทธิ์กับเพจด้วย")
        elif pages:
            taken = page_ids()
            new_pages = [p_ for p_ in pages if p_["id"] not in taken]
            old_pages = [p_ for p_ in pages if p_["id"] in taken]
            if new_pages:
                sel = st.multiselect("สร้างโปรไฟล์ให้เพจเหล่านี้", new_pages, default=new_pages,
                                     format_func=lambda p_: f"{p_['name']} ({p_['id']})")
                copy_g = st.selectbox("คัดลอกสไตล์และการตั้งค่าจาก", [None] + SLUGS, key="copy_g",
                                      format_func=lambda x: "— เริ่มใหม่ —" if x is None else profiles.display_name(x))
                if st.button(f"สร้าง {len(sel)} โปรไฟล์", type="primary", icon=":material/library_add:", disabled=not sel):
                    for p_ in sel:
                        profiles.create(p_["name"], copy_from=copy_g,
                                        values={"FB_PAGE_ID": p_["id"], "FB_PAGE_TOKEN": p_["access_token"]})
                    st.session_state["global_msg"] = f"สร้างโปรไฟล์แล้ว {len(sel)} เพจ — เลือกเพจที่แถบซ้าย"
                    st.rerun()
            if old_pages:
                st.caption("เพจที่มีโปรไฟล์อยู่แล้ว: " + ", ".join(p_["name"] for p_ in old_pages))
                if st.button(f"อัปเดต token ให้ {len(old_pages)} เพจนี้", icon=":material/key:"):
                    for p_ in old_pages:
                        profiles.save(taken[p_["id"]], {"FB_PAGE_TOKEN": p_["access_token"]})
                    profiles.activate(PROFILE)
                    st.session_state["global_msg"] = f"อัปเดต token แล้ว {len(old_pages)} เพจ"
                    st.rerun()

    # 3) Google Drive
    with st.expander("3. Google Drive (ถ้ามีเพจที่ใช้ภาพจาก Drive)"):
        secret_ok = (ROOT / os.getenv("GOOGLE_CLIENT_SECRET_FILE", "client_secret.json")).exists()
        token_ok = (ROOT / os.getenv("GOOGLE_TOKEN_FILE", "token.json")).exists()
        st.markdown(("✅ " if secret_ok else "") + "**ก. ไฟล์ client_secret.json**")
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
        st.markdown(("✅ " if token_ok else "") + "**ข. ล็อกอิน Google** (ใช้บัญชีเดียวกันทุกเพจ)")
        if st.button("ล็อกอิน Google Drive", icon=":material/login:", disabled=not secret_ok,
                     help=None if secret_ok else "อัปโหลด client_secret.json ก่อน"):
            run("drive-login")
            st.rerun()

    # 4) อัปเดตโปรแกรม
    with st.expander("4. อัปเดตโปรแกรม"):
        if st.button("ดึงเวอร์ชันล่าสุดจาก GitHub", icon=":material/sync:"):
            with st.status("git pull", expanded=True):
                p_ = subprocess.run(["git", "pull", "--ff-only"], cwd=ROOT, capture_output=True, text=True)
                st.code((p_.stdout + p_.stderr).strip(), language=None)
            st.caption("อัปเดตแล้ว ปิดแล้วเปิดโปรแกรมใหม่ (start.bat) เพื่อใช้เวอร์ชันใหม่")
