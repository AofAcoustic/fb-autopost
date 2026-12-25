"""fb-autopost control panel.   Run:  streamlit run app.py   (or start.bat / start.command)"""
import streamlit as st

from fbautopost.ui import components, sidebar, state
from fbautopost.ui.views import activity, captions, library, overview, page_settings, posts, system

st.set_page_config(page_title="FB AutoPose", page_icon="📸", layout="wide")
components.style()
components.lightbox()
state.run_migration()
state.worker()
page = sidebar.render()


def per_page(view):
    return lambda: view.render(page)


P = st.Page
state.NAV.update({
    "overview": P(overview.render, title="ภาพรวม", icon=":material/dashboard:", default=True),
    "library": P(per_page(library), title="คลังภาพ", icon=":material/photo_library:", url_path="library"),
    "posts": P(per_page(posts), title="โพสต์และผล", icon=":material/insights:", url_path="posts"),
    "captions": P(per_page(captions), title="แคปชัน", icon=":material/edit_note:", url_path="captions"),
    "page": P(per_page(page_settings), title="ตั้งค่าเพจ", icon=":material/tune:", url_path="page"),
    "system": P(system.render, title="ตั้งค่าระบบ", icon=":material/settings:", url_path="system"),
    "activity": P(activity.render, title="บันทึกการทำงาน", icon=":material/history:", url_path="activity"),
})
n = state.NAV
st.navigation({
    "": [n["overview"]],
    "เพจนี้": [n["library"], n["posts"], n["captions"], n["page"]],
    "ระบบ": [n["system"], n["activity"]],
}).run()
