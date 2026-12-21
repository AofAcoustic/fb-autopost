"""Process-wide objects and per-session state for the UI."""
from __future__ import annotations

import threading
from collections.abc import Callable

import streamlit as st

from .. import migrate, workflows
from ..context import AppContext, build
from ..models import Page
from ..worker import Worker

NAV: dict = {}  # url_path -> st.Page, filled by app.py (for st.switch_page)


_migration_lock = threading.Lock()  # two browser tabs may open at the same time


@st.cache_resource
def app() -> AppContext:
    return build()


@st.cache_resource
def worker() -> Worker:
    """Started once per process; it only acts on pages whose automation is switched on."""
    w = Worker(app())
    w.start()
    return w


def run_migration() -> None:
    ctx = app()
    with _migration_lock:
        lines = migrate.run(ctx) if migrate.needed(ctx) else []
    if lines:
        flash("ย้ายข้อมูลจากเวอร์ชันเดิมเข้าระบบใหม่แล้ว:\n\n" + "\n".join(f"- {line}" for line in lines))


# ---------------------------------------------------------------- current page
def pages() -> list[Page]:
    return app().repo.pages()


def current_page() -> Page | None:
    ctx, all_pages = app(), pages()
    if not all_pages:
        return None
    ids = [p.id for p in all_pages]
    pid = st.session_state.get("page_id")
    if pid not in ids:
        pid = ctx.repo.get_meta("last_page")
        pid = pid if pid in ids else ids[0]
        st.session_state["page_id"] = pid
    return next(p for p in all_pages if p.id == pid)


def select_page(page_id: str) -> None:
    if st.session_state.get("page_id") != page_id:
        # widgets keyed per page keep their own state; drop transient per-page bits
        for k in [k for k in st.session_state if k.startswith(("cap_", "limit_", "flt_sample"))]:
            del st.session_state[k]
    st.session_state["page_id"] = page_id
    app().repo.set_meta("last_page", page_id)


# ---------------------------------------------------------------- messages
def flash(msg: str, kind: str = "success") -> None:
    """Show a message after the next rerun."""
    st.session_state.setdefault("_flash", []).append((kind, msg))


def show_flash() -> None:
    for kind, msg in st.session_state.pop("_flash", []):
        getattr(st, kind)(msg)
    report = st.session_state.pop("_report", None)
    if report is not None:
        show_report(report)


def show_report(r: workflows.Report) -> None:
    kind = {"ok": "success", "warning": "warning", "error": "error", "skipped": "info"}.get(r.status, "info")
    title = {"schedule": "ตั้งเวลาโพสต์", "preview": "ทดลอง (ยังไม่ได้โพสต์)", "collect": "ดึงยอด", "analyze": "วิเคราะห์", "delete": "ลบโพสต์",
             "clear": "ล้างประวัติ"}.get(r.kind, r.kind)
    getattr(st, kind)(f"**{title}:** {r.summary or r.status}")
    if r.lines:
        with st.expander("รายละเอียด", expanded=r.status == "error"):
            st.code("\n".join(r.lines), language=None, wrap_lines=True)


def run_action(fn: Callable[[], workflows.Report | list[workflows.Report]], spinner: str) -> None:
    """Run a workflow, keep its report for display after the rerun."""
    try:
        with st.spinner(spinner):
            res = fn()
    except workflows.Busy as e:
        flash(str(e), "warning")
    else:
        reports = res if isinstance(res, list) else [res]
        for r in reports[:-1]:
            flash(f"{r.kind}: {r.summary}", "info" if r.ok else "error")
        st.session_state["_report"] = reports[-1]
    st.cache_data.clear()
    st.rerun()


def done(msg: str, kind: str = "success") -> None:
    flash(msg, kind)
    st.cache_data.clear()
    st.rerun()
