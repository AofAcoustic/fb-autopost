"""ส่งชุด prompt ไป ComfyUI ในเครื่อง แล้วดึงภาพที่เสร็จเข้า Inbox

ชุด prompt อยู่ใน prompt_sets/<ชื่อชุด>/NN_ชื่อฉาก.txt (สร้างด้วย skill page-dna-prompts)
ที่อยู่ ComfyUI ตั้งได้ด้วย COMFYUI_URL (ค่าเริ่มต้น http://127.0.0.1:8188)
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
SETS_DIR = ROOT / "prompt_sets"
JOBS_PATH = ROOT / "data" / "comfy_jobs.json"
BUILDER = ROOT / "skills" / "page-dna-prompts" / "scripts" / "build_jobs.py"


def url() -> str:
    return os.getenv("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/")


def _get(path: str, timeout: int = 10) -> bytes:
    with urllib.request.urlopen(url() + path, timeout=timeout) as r:
        return r.read()


def ping() -> dict:
    """ข้อมูลเครื่อง ComfyUI (error ถ้าเชื่อมไม่ได้)"""
    return json.loads(_get("/system_stats"))


def _builder():
    spec = importlib.util.spec_from_file_location("build_jobs", BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def list_sets() -> list[str]:
    if not SETS_DIR.exists():
        return []
    return sorted(d.name for d in SETS_DIR.iterdir() if d.is_dir() and any(d.glob("*.txt")))


def import_zip(data: bytes, name: str) -> tuple[str, int]:
    """แตกไฟล์ zip ชุด prompt (เอาเฉพาะ .txt) ลง prompt_sets/<name>"""
    safe = "".join(c for c in Path(name).stem if c.isalnum() or c in "-_") or "set"
    dest = SETS_DIR / safe
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            base = Path(info.filename).name  # ทิ้ง path ใน zip กันไฟล์หลุดออกนอกโฟลเดอร์
            if base.endswith(".txt") and not base.startswith("."):
                (dest / base).write_bytes(z.read(info))
                n += 1
    if not n:
        if not any(dest.iterdir()):
            dest.rmdir()
        raise ValueError("ใน zip ไม่มีไฟล์ .txt")
    return safe, n


def load_jobs() -> list[dict]:
    return json.loads(JOBS_PATH.read_text(encoding="utf-8")) if JOBS_PATH.exists() else []


def save_jobs(jobs: list[dict]) -> None:
    JOBS_PATH.parent.mkdir(parents=True, exist_ok=True)
    JOBS_PATH.write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")


# (class_type, input) ที่เป็นชื่อไฟล์โมเดล/ตัวเลือก ต้องตรงกับที่ ComfyUI มีจริง
MODEL_INPUTS = [("UNETLoader", "unet_name"), ("CLIPLoader", "clip_name"), ("CLIPLoader", "type"),
                ("VAELoader", "vae_name"), ("LoraLoader", "lora_name")]
TH_NAME = {"unet_name": "โมเดลหลัก", "clip_name": "CLIP", "type": "ประเภท CLIP", "vae_name": "VAE", "lora_name": "LoRA"}


def _options(class_type: str, field: str) -> list[str] | None:
    try:
        info = json.loads(_get(f"/object_info/{class_type}"))[class_type]["input"]
    except Exception:  # noqa: BLE001 - เช็กไม่ได้ก็ปล่อยให้ ComfyUI ตัดสินเอง
        return None
    spec = {**info.get("required", {}), **info.get("optional", {})}.get(field)
    if not spec:
        return None
    if isinstance(spec[0], list):  # รูปแบบเก่า: [[ตัวเลือก...], {...}]
        return spec[0]
    if len(spec) > 1 and isinstance(spec[1], dict):  # รูปแบบใหม่: ["COMBO", {"options": [...]}]
        return spec[1].get("options")
    return None


def _norm(name: str) -> str:
    return name.replace("\\", "/").rsplit("/", 1)[-1].lower()


def fix_model_names(job: dict) -> list[str]:
    """แก้ชื่อไฟล์ใน job ให้ตรงกับใน ComfyUI (เช่น Krea2\\x กับ Krea2/x) คืนรายการที่หาไม่เจอ"""
    missing, cache = [], {}
    for node in job["prompt"].values():
        for cls, field in MODEL_INPUTS:
            if node["class_type"] != cls or field not in node["inputs"]:
                continue
            opts = cache.setdefault((cls, field), _options(cls, field))
            want = node["inputs"][field]
            if opts is None or want in opts:
                continue
            match = [o for o in opts if _norm(o) == _norm(want)]
            if match:
                node["inputs"][field] = match[0]
            else:
                hint = ", ".join(o for o in opts if "krea" in o.lower() or field == "type")[:300] or ", ".join(opts[:8])
                missing.append(f"{TH_NAME[field]} '{want}' ไม่มีใน ComfyUI (ที่มี: {hint})")
    return sorted(set(missing))


def queue_set(name: str) -> int:
    """สร้าง job ใหม่ (seed ใหม่) ทุกภาพในชุดแล้วส่งเข้าคิว ComfyUI คืนจำนวนที่ส่ง"""
    b = _builder()
    jobs = load_jobs()
    sent = 0
    built = b.build(SETS_DIR / name)
    missing = fix_model_names(built[0][1])
    if missing:
        raise RuntimeError("ไม่ได้ส่ง — " + " / ".join(missing)
                           + " → แก้ชื่อให้ตรงที่ skills/page-dna-prompts/scripts/config.json")
    for path, job in built:
        fix_model_names(job)
        pid = b.send(url(), job)
        jobs.append({"prompt_id": pid, "set": name, "scene": path.stem, "status": "queued",
                     "queued_at": datetime.now().isoformat(timespec="seconds"), "files": []})
        sent += 1
        save_jobs(jobs)
    return sent


def fetch_done(inbox: Path) -> tuple[int, int]:
    """ดึงภาพของ job ที่เสร็จแล้วเข้า inbox คืน (จำนวนภาพที่ดึง, job ที่ยังไม่เสร็จ)"""
    jobs = load_jobs()
    got, pending = 0, 0
    inbox.mkdir(parents=True, exist_ok=True)
    for j in jobs:
        if j["status"] not in ("queued", "running"):
            continue
        hist = json.loads(_get(f"/history/{j['prompt_id']}")).get(j["prompt_id"])
        if not hist:
            pending += 1
            continue
        if hist.get("status", {}).get("status_str") == "error":
            j["status"] = "error"
            continue
        for node in hist.get("outputs", {}).values():
            for img in node.get("images", []):
                if img.get("type") != "output":
                    continue
                q = urllib.parse.urlencode({k: img.get(k, "") for k in ("filename", "subfolder", "type")})
                data = _get(f"/view?{q}", timeout=120)
                out = inbox / f"{j['set']}_{Path(img['filename']).name}"
                out.write_bytes(data)
                j["files"].append(out.name)
                got += 1
        j["status"] = "done"
    save_jobs(jobs)
    return got, pending


def queue_size() -> int:
    q = json.loads(_get("/queue"))
    return len(q.get("queue_running", [])) + len(q.get("queue_pending", []))
