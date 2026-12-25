"""Reusable widgets."""
from __future__ import annotations

import base64
import html
import io
import os
import subprocess
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

ACCENT = "#E0457B"

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1280px;}
.hero {display:flex; align-items:center; gap:16px; padding:16px 22px; margin-bottom:10px; border-radius:18px;
       background: linear-gradient(120deg, #FFE3EC 0%, #FFF4E8 55%, #EAF2FF 100%); border:1px solid #F6D6E1;}
.hero .logo {font-size:2.1rem; line-height:1;}
.hero h1 {font-size:1.55rem; margin:0; padding:0; color:#2B2230;}
.hero p {margin:2px 0 0; color:#7A6470; font-size:.93rem;}
[data-testid="stMetric"] {background:#FFFFFF; border:1px solid #F1DCE4; border-radius:16px; padding:14px 18px;
                          box-shadow:0 1px 3px rgba(224,69,123,.06);}
[data-testid="stMetricLabel"] p {color:#7A6470;}
[data-testid="stImage"] img {border-radius:12px;}
[data-testid="stVerticalBlockBorderWrapper"] {background:#FFFFFF; box-shadow:0 1px 3px rgba(43,34,48,.05);}
[data-testid="stSidebar"] h3 {font-size:1.05rem; margin-bottom:.2rem;}
</style>
"""


_lightbox = st.components.v2.component(
    "fb_lightbox", js=(Path(__file__).parent / "lightbox.js").read_text(encoding="utf-8"))


def style() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def lightbox() -> None:
    """Every picture in the app opens in a zoomable popup when clicked (see lightbox.js)."""
    _lightbox(key="fb_lightbox")


def hero(icon: str, title: str, subtitle: str) -> None:
    st.markdown(f'<div class="hero"><div class="logo">{icon}</div><div><h1>{html.escape(title)}</h1>'
                f'<p>{html.escape(subtitle)}</p></div></div>', unsafe_allow_html=True)


def need_page(page) -> bool:
    if page is None:
        st.info("ยังไม่มีเพจ — กด **เพิ่มเพจ** ที่แถบซ้าย หรือเพิ่มทีเดียวหลายเพจที่หน้า **ตั้งค่าระบบ**")
        return False
    return True


# ---------------------------------------------------------------- images
@st.cache_data(show_spinner=False, max_entries=200)
def thumb(path: str, mtime: float, size: int = 1440) -> bytes:
    """JPEG preview, cached by modification time. Large enough to stay sharp in fullscreen,
    which shows this same file; never enlarged beyond the source."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((size, size * 3 // 2), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, subsampling=0)
    return buf.getvalue()


def show_thumb(f: Path) -> None:
    try:
        st.image(thumb(str(f), f.stat().st_mtime), width="stretch")
    except Exception:  # noqa: BLE001
        st.caption("เปิดภาพไม่ได้")


def gallery(files: list[Path], key: str, actions=None, per_row: int = 4, page: int = 20,
            label=lambda i, f: f"`{f.name}`") -> None:
    """Cards with a thumbnail, a label and optional per-card buttons ``actions(i, f)``."""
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
                if actions:
                    actions(i, f)
    if len(files) > limit:
        if st.button(f"แสดงเพิ่ม ({len(files) - limit} ภาพ)", key=f"more_{key}", icon=":material/expand_more:"):
            st.session_state[f"limit_{key}"] = limit + page
            st.rerun()


def _b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95, subsampling=0)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def compare_view(before: Image.Image, after: Image.Image, mode: str, height: int, label: str) -> None:
    """Filter preview: big (hold to see the original), side by side, or a draggable slider."""
    b, a, lab = _b64(before), _b64(after), html.escape(label)
    css = """<style>
    body{margin:0;font-family:'Prompt',sans-serif;color:#555}
    .wrap{display:flex;justify-content:center;gap:10px;height:%dpx}
    .pane{position:relative;display:flex;flex-direction:column;align-items:center;min-width:0}
    .pane img{max-height:calc(%dpx - 34px);max-width:100%%;border-radius:12px;display:block}
    .cap{font-size:13px;margin-top:6px}
    .cmp{position:relative;display:inline-block;max-height:calc(%dpx - 34px);user-select:none;touch-action:none}
    .cmp img{display:block;max-height:calc(%dpx - 34px);max-width:100%%;border-radius:12px}
    .cmp .top{position:absolute;inset:0;width:100%%;height:100%%;clip-path:inset(0 0 0 50%%)}
    .bar{position:absolute;top:0;bottom:0;left:50%%;width:3px;background:#fff;box-shadow:0 0 6px #0008;transform:translateX(-50%%);pointer-events:none}
    .knob{position:absolute;top:50%%;left:50%%;width:38px;height:38px;border-radius:50%%;background:#E0457B;color:#fff;
          transform:translate(-50%%,-50%%);display:flex;align-items:center;justify-content:center;font-size:16px;
          box-shadow:0 2px 8px #0006;pointer-events:none}
    .tag{position:absolute;top:10px;padding:3px 10px;border-radius:99px;background:#0007;color:#fff;font-size:12px;pointer-events:none}
    .hold{cursor:pointer}
    .side img{cursor:zoom-in}
    .zoom{border:1px solid #E0457B;border-radius:99px;background:#fff;color:#E0457B;font:inherit;padding:1px 12px;
          margin-left:8px;cursor:pointer}
    .zoom:hover{background:#E0457B;color:#fff}
    </style>""" % ((height,) * 4)
    popup = "<script>const pop=s=>window.parent.postMessage({fbLightbox:s},'*');</script>"
    zoom = """<button class="zoom" onclick="pop(document.getElementById('%s').src)">🔍 %s</button>"""
    if mode == "side":
        body = (f'<div class="wrap side" onclick="if(event.target.tagName===\'IMG\')pop(event.target.src)"><div class="pane"><img src="{b}"><div class="cap">ต้นฉบับ · คลิกภาพเพื่อขยาย</div></div>'
                f'<div class="pane"><img src="{a}"><div class="cap">{lab}</div></div></div>')
    elif mode == "slide":
        body = f"""<div class="wrap"><div class="pane"><div class="cmp" id="c">
          <img id="o" src="{b}" draggable="false"><img class="top" id="t" src="{a}" draggable="false">
          <div class="bar" id="bar"></div><div class="knob" id="k">⇆</div>
          <div class="tag" style="left:10px">ต้นฉบับ</div><div class="tag" style="right:10px">{lab}</div></div>
          <div class="cap">ลากเส้นกลางภาพเพื่อเทียบ{zoom % ("o", "ต้นฉบับ")}{zoom % ("t", "ภาพที่แต่ง")}</div></div></div>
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
    else:
        body = f"""<div class="wrap"><div class="pane"><div class="cmp hold" id="c">
          <img id="i" src="{a}" draggable="false"><div class="tag" style="left:10px" id="g">{lab}</div></div>
          <div class="cap">กดค้างที่ภาพเพื่อดูต้นฉบับ{zoom % ("i", "ขยายภาพ")}</div></div></div>
        <script>
        const c=document.getElementById('c'),i=document.getElementById('i'),g=document.getElementById('g');
        const show=o=>{{i.src=o?"{b}":"{a}";g.textContent=o?"ต้นฉบับ":"{lab}"}};
        c.addEventListener('pointerdown',()=>show(1));['pointerup','pointerleave'].forEach(e=>c.addEventListener(e,()=>show(0)));
        </script>"""
    st.iframe(css + popup + body, height=height + 10)


# ---------------------------------------------------------------- misc
def bar(df: pd.DataFrame, x: str, y: str, x_title: str, y_title: str) -> alt.Chart:
    return (
        alt.Chart(df)
        .mark_bar(color=ACCENT, cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=18)
        .encode(
            x=alt.X(f"{x}:N", title=x_title, sort=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y(f"{y}:Q", title=y_title, axis=alt.Axis(grid=True, gridOpacity=0.3)),
            tooltip=[alt.Tooltip(f"{x}:N", title=x_title), alt.Tooltip(f"{y}:Q", title=y_title, format=".2f"),
                     alt.Tooltip("โพสต์:Q")],
        )
        .properties(height=280)
    )


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
    except Exception as e:  # noqa: BLE001
        st.warning(f"เปิดโฟลเดอร์ไม่ได้: {e} — path: {path}")


SLOT_REASON = {"default": "ช่วงพีคทั่วไป", "learned": "จากยอดจริง", "explore": "ลองเวลาใหม่"}
STATUS_ICON = {"ok": "✅", "warning": "⚠️", "error": "❌", "skipped": "⏭️", "running": "⏳"}
KIND_NAME = {"schedule": "ตั้งเวลาโพสต์", "preview": "ทดลองตั้งโพสต์", "collect": "ดึงยอด", "analyze": "วิเคราะห์", "delete": "ลบโพสต์",
             "clear": "ล้างประวัติ"}
TRIGGER_NAME = {"manual": "กดเอง", "auto": "อัตโนมัติ", "cli": "คำสั่ง"}
