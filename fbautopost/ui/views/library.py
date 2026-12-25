"""Image library: upload, queue order, watermark, filters, scheduled and rejected images."""
from __future__ import annotations

import io
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps

from ... import workflows
from ...imaging import filters
from ...imaging.meta import read_meta
from ...models import POSITIONS, Page
from .. import components as ui
from .. import state

POSITION_NAMES = {"bottom-right": "ขวาล่าง", "bottom-left": "ซ้ายล่าง", "bottom-center": "กลางล่าง",
                  "top-right": "ขวาบน", "top-left": "ซ้ายบน", "center": "กลางภาพ"}
NONE = "— ไม่ใช้พรีเซ็ต (ปรับเอง) —"
VIEWS = ["⏳ รอโพสต์", "🗓️ ตั้งเวลาแล้ว", "🚫 เอาออก", "🗂️ ต้นฉบับ"]


def render(page: Page | None) -> None:
    ui.hero("🖼️", "คลังภาพ", "อัปโหลด · เรียงคิว · ใส่ลายน้ำ · แต่งฟิลเตอร์ · ดูภาพที่ตั้งเวลาไว้")
    state.show_flash()
    if not ui.need_page(page):
        return
    ctx = state.app()
    lib = ctx.library(page)
    wm = lib.watermarker(page.settings.watermark)
    queue = lib.queue()
    metas = {f: read_meta(f) for f in queue}
    marked = {f for f in queue if metas[f].wm}
    now = ctx.now()
    upcoming = [p for p in ctx.repo.active_posts(page.id) if p.scheduled_at > now]
    rejected = lib.files("rejected")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("⏳ รอโพสต์", len(queue), help=f"พอโพสต์ได้อีก {len(queue) / page.settings.posts_per_day:.1f} วัน")
    m2.metric("💧 ใส่ลายน้ำแล้ว", f"{len(marked)}/{len(queue)}" if queue else "0")
    m3.metric("🗓️ ตั้งเวลาแล้ว", len(upcoming))
    m4.metric("🚫 เอาออก", len(rejected))

    _upload_and_bulk(page, lib, wm, queue, marked, metas)
    _watermark_settings(page, lib, wm, queue, marked)
    _filters(lib, wm, queue)

    view = st.segmented_control("ดูภาพ", VIEWS, default=VIEWS[0], key="img_view",
                                label_visibility="collapsed") or VIEWS[0]
    if view == VIEWS[0]:
        _queue_view(lib, wm, queue, marked, metas)
    elif view == VIEWS[1]:
        _scheduled_view(page, lib, upcoming)
    elif view == VIEWS[2]:
        st.caption("ภาพที่ AI ไม่ให้โพสต์ หรือที่คุณเอาออกจากคิว · ↩️ = กลับเข้าคิว")

        def rej_actions(i: int, f: Path) -> None:
            if st.button("กลับเข้าคิว", key=f"back_{f.name}", icon=":material/undo:", width="stretch"):
                lib.back_to_inbox(f)
                state.done(f"{f.name} กลับเข้าคิวแล้ว")

        ui.gallery(rejected, "rej", rej_actions)
    else:
        st.caption("ต้นฉบับก่อนใส่ลายน้ำ/ฟิลเตอร์ (ไม่ถูกลบ) · อยากเปลี่ยนลายน้ำ ใช้ปุ่ม 'เอาต้นฉบับกลับ' ด้านบน")
        if st.button("เปิดโฟลเดอร์ต้นฉบับ", icon=":material/folder_open:"):
            ui.open_folder(lib.originals)
        ui.gallery(lib.files("originals"), "orig")


def _upload_and_bulk(page, lib, wm, queue, marked, metas) -> None:
    ctx = state.app()
    up_col, act_col = st.columns([3, 2], gap="large")
    with up_col.container(border=True):
        st.markdown("#### 📤 อัปโหลดภาพ")
        n_up = st.session_state.get("up_n", 0)
        ups = st.file_uploader("ลากภาพมาวาง หรือกดเลือก (เลือกได้หลายภาพ)", type=["jpg", "jpeg", "png", "webp"],
                               accept_multiple_files=True, key=f"uploader_{n_up}", label_visibility="collapsed")
        auto_wm = st.checkbox("ใส่ลายน้ำทันที", value=wm.enabled, disabled=not wm.enabled,
                              help="ต้นฉบับจะถูกเก็บในโฟลเดอร์ originals ของเพจนี้" if wm.enabled
                              else "ตั้งลายน้ำก่อน (ด้านล่าง)")
        if st.button(f"เพิ่ม {len(ups)} ภาพเข้าคิว" if ups else "เพิ่มเข้าคิว", type="primary",
                     icon=":material/add_photo_alternate:", disabled=not ups, width="stretch"):
            saved, errs = 0, []
            for u in ups:
                try:
                    p = lib.save_upload(u.name, u.getvalue())
                    if auto_wm and wm.enabled:
                        lib.bake_watermark(p, wm)
                    saved += 1
                except Exception as e:  # noqa: BLE001
                    errs.append(f"{u.name}: {e}")
            st.session_state["up_n"] = n_up + 1  # clears the uploader
            state.done(f"เพิ่ม {saved} ภาพเข้าคิวแล้ว" + (" พร้อมลายน้ำ" if auto_wm and wm.enabled else "")
                       + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""), "warning" if errs else "success")

    with act_col.container(border=True):
        st.markdown("#### ⚡ จัดการทั้งคิว")
        todo = [f for f in queue if f not in marked]
        if st.button(f"ใส่ลายน้ำ {len(todo)} ภาพที่ยังไม่มี", icon=":material/water_drop:",
                     width="stretch", disabled=not (todo and wm.enabled)):
            bar = st.progress(0.0)
            done, errs = 0, []
            for i, f in enumerate(todo, 1):
                try:
                    done += bool(lib.bake_watermark(f, wm))
                except Exception as e:  # noqa: BLE001
                    errs.append(f"{f.name}: {e}")
                bar.progress(i / len(todo))
            state.done(f"ใส่ลายน้ำแล้ว {done} ภาพ — ต้นฉบับอยู่ในโฟลเดอร์ originals"
                       + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""))
        edited = [f for f in queue if metas[f].orig]
        if st.button("เอาต้นฉบับกลับ (ถอดฟิลเตอร์/ลายน้ำ)", icon=":material/undo:", width="stretch",
                     disabled=not edited, help="ใช้ตอนอยากเปลี่ยนลายน้ำ หรือเลิกใช้ฟิลเตอร์"):
            n, kept = lib.restore_originals()
            state.done(f"เอาต้นฉบับกลับเข้าคิวแล้ว {n} ภาพ"
                       + (f" (อีก {kept} ภาพโพสต์ไปแล้ว ต้นฉบับยังเก็บไว้)" if kept else ""))
        dry = st.session_state.get("dry_run", True)
        if st.button("ตั้งเวลาโพสต์ภาพในคิว" + (" (ทดลอง)" if dry else ""), type="primary",
                     icon=":material/event_upcoming:", width="stretch",
                     disabled=not queue or (not page.connected and not dry),
                     help="สลับ 'ทดลองเท่านั้น' ที่แถบซ้าย เพื่อเลือกระหว่างทดลองกับโพสต์จริง"):
            state.run_action(lambda: workflows.schedule(ctx, page.id, dry_run=dry), "กำลังตั้งเวลาโพสต์…")
        if st.button("เปิดโฟลเดอร์ภาพ", icon=":material/folder_open:", width="stretch"):
            ui.open_folder(lib.inbox.parent)


def _watermark_settings(page, lib, wm, queue, marked) -> None:
    ctx = state.app()
    s = page.settings.watermark
    with st.expander("💧 ตั้งค่าลายน้ำ" + (" — เปิดอยู่" if wm.enabled else " — ปิดอยู่"), expanded=False):
        left, right = st.columns([3, 2], gap="large")
        with left:
            with st.form(f"f_wm_{page.id}", border=False):
                text = st.text_input("ข้อความลายน้ำ (เว้นว่าง = ไม่ใส่)", s.text, placeholder="@yourpage")
                use_logo = st.checkbox("ใช้โลโก้แทนข้อความ", s.use_logo and lib.logo.is_file())
                up = st.file_uploader("อัปโหลดโลโก้ .png พื้นใส", type=["png"])
                c1, c2 = st.columns(2)
                pos = c1.selectbox("ตำแหน่ง", POSITIONS, index=POSITIONS.index(s.position),
                                   format_func=POSITION_NAMES.get)
                opacity = c2.slider("ความทึบ (%)", 10, 100, s.opacity)
                size = st.slider("ขนาด (% ของความกว้างภาพ)", 2, 40, s.size, help="ข้อความประมาณ 3-5, โลโก้ประมาณ 10-20")
                b1, b2 = st.columns(2)
                save = b1.form_submit_button("บันทึก", type="primary", icon=":material/save:", width="stretch")
                off = b2.form_submit_button("ปิดลายน้ำ", icon=":material/block:", width="stretch")
            if save or off:
                settings = page.settings.model_copy(deep=True)
                if off:
                    settings.watermark.text, settings.watermark.use_logo = "", False
                else:
                    if up is not None:
                        lib.logo.write_bytes(up.getvalue())
                        use_logo = True
                    settings.watermark = settings.watermark.model_copy(update=dict(
                        text=text.strip(), use_logo=use_logo, position=pos, opacity=opacity, size=size))
                ctx.repo.save_settings(page.id, settings)
                state.done("ปิดลายน้ำแล้ว" if off else
                           "บันทึกลายน้ำแล้ว — ภาพที่ใส่ไปแล้วไม่เปลี่ยน ถ้าอยากเปลี่ยนให้กด 'เอาต้นฉบับกลับ' แล้วใส่ใหม่")
            if lib.logo.is_file():
                st.caption(f"โลโก้ของเพจนี้: {lib.logo.name}" + (" (ใช้อยู่)" if wm.logo else " (ไม่ได้ใช้)"))
        with right:
            sample = next((f for f in queue if f not in marked), None)
            if not wm.enabled:
                st.info("ใส่ข้อความหรือโลโก้แล้วกดบันทึก จะเห็นตัวอย่างตรงนี้")
            elif sample:
                try:
                    st.image(wm.apply(ui.thumb(str(sample), sample.stat().st_mtime)),
                             caption=f"ตัวอย่าง: {sample.name}", width="stretch")
                except Exception as e:  # noqa: BLE001
                    st.warning(f"ทำตัวอย่างไม่ได้: {e}")
            else:
                st.caption("อัปโหลดภาพสักภาพเพื่อดูตัวอย่าง")


def _filters(lib, wm, queue) -> None:
    store = state.app().filters
    presets = store.all_presets()
    flat = {f"{g} · {n}": p for g, items in presets.items() for n, p in items.items()}

    def load_preset() -> None:
        p = flat.get(st.session_state["flt_preset"], filters.DEFAULT)
        for k in list(filters.CONTROLS) + ["strength"]:
            st.session_state[f"flt_{k}"] = float(p[k]) if k == "exposure" else int(p[k])

    if "flt_strength" not in st.session_state or st.session_state.get("flt_preset") not in [NONE, *flat]:
        st.session_state["flt_preset"] = NONE
        load_preset()
    if st.session_state.get("flt_pending") in flat:  # just imported/saved: select it
        st.session_state["flt_preset"] = st.session_state.pop("flt_pending")
        load_preset()

    def keep_open(msg: str, kind: str = "success") -> None:
        st.session_state["flt_open"] = True
        state.done(msg, kind)

    with st.expander("🎨 ฟิลเตอร์ภาพ", expanded=st.session_state.get("flt_open", False)):
        if not queue:
            st.caption("อัปโหลดภาพเข้าคิวก่อน แล้วค่อยเลือกฟิลเตอร์")
            return
        ctl, prev = st.columns([1, 2], gap="large")
        with ctl:
            st.selectbox("พรีเซ็ต", [NONE] + list(flat), key="flt_preset", on_change=load_preset,
                         help="เลือกแล้วปรับค่าต่อได้ ค่าที่ปรับจะใช้กับภาพตอนกดปุ่มด้านล่าง")
            strength = st.slider("ความเข้มของฟิลเตอร์ (%)", 0, 200, key="flt_strength",
                                 help="100% = ตามพรีเซ็ต · ต่ำกว่า = อ่อนลง · สูงกว่า (ถึง 200%) = เข้มกว่าพรีเซ็ต")
            params: dict = {}
            for grp in ("แสง", "สี", "เอฟเฟกต์"):
                st.markdown(f"**{grp}**")
                for k, (label, lo, hi, g) in filters.CONTROLS.items():
                    if g == grp:
                        params[k] = (st.slider(label, float(lo), float(hi), step=0.05, key=f"flt_{k}") if k == "exposure"
                                     else st.slider(label, int(lo), int(hi), key=f"flt_{k}"))
            params["strength"] = strength
            base_p = flat.get(st.session_state["flt_preset"], filters.DEFAULT)
            params |= {k: base_p[k] for k in ("bw", "tone", "lut")}  # these come from the preset only
            fname = st.session_state["flt_preset"].split(" · ", 1)[-1] if st.session_state["flt_preset"] != NONE else "ปรับเอง"
            if any(params[k] != base_p[k] for k in filters.CONTROLS) and fname != "ปรับเอง":
                fname += " (ปรับ)"
            if strength != 100:
                fname += f" {strength}%"
        with prev:
            names = [f.name for f in queue]
            if st.session_state.get("flt_sample") not in names:
                st.session_state["flt_sample"] = names[0]
            pick_name = st.selectbox("ภาพตัวอย่าง", names, key="flt_sample")
            pick = queue[names.index(pick_name)]
            base, _, _ = lib._source_of(pick)
            v1, v2 = st.columns([3, 2])
            mode = v1.segmented_control("แบบแสดงภาพ", ["big", "side", "slide"], key="flt_view", default="slide",
                                        format_func={"big": "🖼️ ภาพใหญ่", "side": "◧ ซ้าย-ขวา", "slide": "⇆ สไลด์เทียบ"}.get)
            height = v2.select_slider("ความสูงภาพ", [600, 750, 900, 1100, 1300], value=900, key="flt_h",
                                      format_func=lambda h: f"{h}px")
            small = ImageOps.exif_transpose(Image.open(io.BytesIO(base))).convert("RGB")
            small.thumbnail((2048, height * 2), Image.LANCZOS)  # sharp enough for high-DPI screens
            ui.compare_view(small, filters.render(small, params, store.lut_dir), mode or "slide", height, fname)
            st.caption("ฟิลเตอร์แต่งจากต้นฉบับเสมอ เปลี่ยนกี่ครั้งคุณภาพก็ไม่ลดสะสม · "
                       "ภาพที่มีลายน้ำ ระบบจะใส่ลายน้ำให้ใหม่ทับฟิลเตอร์")
            a1, a2 = st.columns(2)
            if a1.button("ใช้กับภาพนี้", type="primary", icon=":material/check:", width="stretch"):
                lib.apply_filter(pick, params, fname, wm, store.lut_dir)
                keep_open(f"ใส่ฟิลเตอร์ {fname} ให้ {pick.name} แล้ว")
            if a2.button(f"ใช้กับทุกภาพในคิว ({len(queue)})", icon=":material/done_all:", width="stretch"):
                bar = st.progress(0.0, text="กำลังใส่ฟิลเตอร์…")
                errs = []
                for i, f in enumerate(queue, 1):
                    try:
                        lib.apply_filter(f, params, fname, wm, store.lut_dir)
                    except Exception as e:  # noqa: BLE001
                        errs.append(f"{f.name}: {e}")
                    bar.progress(i / len(queue), text=f"กำลังใส่ฟิลเตอร์… {i}/{len(queue)}")
                keep_open(f"ใส่ฟิลเตอร์ {fname} ให้ {len(queue) - len(errs)} ภาพแล้ว"
                          + (" | ไม่สำเร็จ: " + "; ".join(errs[:5]) if errs else ""))
            with st.popover("บันทึก / จัดการพรีเซ็ต", icon=":material/bookmark_add:", width="stretch"):
                new_name = st.text_input("ชื่อพรีเซ็ตใหม่", placeholder="เช่น Soft Milk ของฉัน")
                if st.button("บันทึกค่าปัจจุบันเป็นพรีเซ็ต", disabled=not new_name.strip()):
                    saved = store.save_preset(new_name, params)
                    st.session_state["flt_pending"] = f"ของฉัน · {saved}"
                    keep_open(f"บันทึกพรีเซ็ต {saved} แล้ว (อยู่ในหมวด 'ของฉัน')")
                mine = store.my_presets()
                if mine:
                    gone = st.selectbox("ลบพรีเซ็ตของฉัน", list(mine))
                    if st.button("ลบ", icon=":material/delete:"):
                        store.delete_preset(gone)
                        keep_open(f"ลบพรีเซ็ต {gone} แล้ว")
            st.markdown("**📥 นำเข้าฟิลเตอร์**")
            ups = st.file_uploader(
                "นำเข้าฟิลเตอร์", type=filters.IMPORT_TYPES, accept_multiple_files=True,
                key=f"flt_up_{st.session_state.get('flt_up_n', 0)}", label_visibility="collapsed",
                help=".xmp / .dng / .lrtemplate = พรีเซ็ตแบบ Lightroom (LightCraft, Lightroom, VSCO ฯลฯ) · "
                     ".cube = LUT (Photoshop, DaVinci, CapCut) · .json = พรีเซ็ตที่ส่งออกจากหน้านี้")
            if ups and st.button(f"นำเข้า {len(ups)} ไฟล์", icon=":material/download:", type="primary"):
                got, bad = [], []
                for u in ups:
                    try:
                        got += store.import_file(u.name, u.getvalue())
                    except Exception as e:  # noqa: BLE001
                        bad.append(f"{u.name}: {e}")
                st.session_state["flt_up_n"] = st.session_state.get("flt_up_n", 0) + 1
                if got:
                    st.session_state["flt_pending"] = got[0]
                keep_open((f"นำเข้าแล้ว: {', '.join(got)}" if got else "นำเข้าไม่สำเร็จ")
                          + (" | อ่านไม่ได้: " + "; ".join(bad) if bad else ""),
                          "success" if got and not bad else "warning" if got else "error")
            if store.my_presets():
                st.download_button("ส่งออกพรีเซ็ตของฉัน (.json)", store.export(), file_name="my_presets.json",
                                   mime="application/json", icon=":material/upload:")


def _queue_view(lib, wm, queue, marked, metas) -> None:
    st.caption("เรียงตามลำดับที่จะถูกโพสต์ · ⬆️ = ให้โพสต์ก่อน · 💧 = ใส่ลายน้ำภาพนี้ · 🗑️ = เอาออกจากคิว")

    def actions(i: int, f: Path) -> None:
        c1, c2, c3 = st.columns(3)
        if c1.button("", key=f"front_{f.name}", icon=":material/vertical_align_top:", help="โพสต์ภาพนี้ก่อน",
                     disabled=i == 0, width="stretch"):
            lib.move_to_front(f)
            state.done(f"{f.name} จะถูกโพสต์ก่อน")
        if c2.button("", key=f"wm_{f.name}", icon=":material/water_drop:", help="ใส่ลายน้ำภาพนี้",
                     disabled=f in marked or not wm.enabled, width="stretch"):
            lib.bake_watermark(f, wm)
            state.done(f"ใส่ลายน้ำ {f.name} แล้ว")
        if c3.button("", key=f"rm_{f.name}", icon=":material/delete:", help="เอาออกจากคิว", width="stretch"):
            lib.reject(f)
            state.done(f"เอา {f.name} ออกจากคิวแล้ว (อยู่ในหมวด เอาออก)")

    ui.gallery(queue, "queue", actions,
               label=lambda i, f: f"**#{i + 1}** · {'💧 ' if f in marked else ''}"
                                  f"{'🎨 ' + metas[f].filter + ' · ' if metas[f].filter else ''}`{f.name}`")


def _scheduled_view(page, lib, upcoming) -> None:
    ctx = state.app()
    by_file = {(p.archived_as or p.image_name): p for p in upcoming}
    files = [lib.archive / n for n in by_file if (lib.archive / n).exists()]
    missing = len(upcoming) - len(files)
    st.caption("ภาพที่ตั้งเวลาไว้บน Facebook แล้ว เรียงตามเวลาโพสต์ · 🗑️ = ยกเลิกโพสต์นี้แล้วเอาภาพกลับเข้าคิว"
               + (f" · ไม่เจอไฟล์ภาพ {missing} โพสต์ (ดู/ลบได้ที่หน้า โพสต์และผล)" if missing else ""))

    def label(i: int, f: Path) -> str:
        p = by_file[f.name]
        return f"**{p.scheduled_at:%a %d %b · %H:%M}**  \n{(p.caption.splitlines() or [''])[0][:60]}"

    def actions(i: int, f: Path) -> None:
        p = by_file[f.name]
        with st.popover("ยกเลิกโพสต์", icon=":material/delete:", width="stretch"):
            st.caption("ลบโพสต์ที่ตั้งเวลาไว้บน Facebook แล้วเอาภาพกลับเข้าคิว")
            if st.button("ยืนยันยกเลิก", key=f"del_{p.id}", type="primary"):
                state.run_action(lambda: workflows.delete_posts(ctx, page.id, [p.id]), "กำลังลบบน Facebook…")

    ui.gallery(files, "sched", actions, label=label)
