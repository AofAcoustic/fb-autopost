"""ฟิลเตอร์ภาพ: พรีเซ็ตสำเร็จรูป + ปรับแสง/สีเอง + ไฟล์ LUT (.cube)

ค่าทุกตัวเป็นตัวเลข -100..100 (exposure เป็น EV -2..2) ค่า 0 = ไม่เปลี่ยน
LUT วางไว้ที่ luts/<ชื่อ>.cube (อัปโหลดได้ในหน้า UI)
พรีเซ็ตที่ผู้ใช้บันทึกเอง เก็บใน data/my_presets.json
"""
from __future__ import annotations

import io
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).parent
LUT_DIR = ROOT / "luts"
MY_PRESETS = ROOT / "data" / "my_presets.json"

# ค่าที่ปรับได้: ชื่อ -> (ชื่อไทย, ต่ำสุด, สูงสุด, หมวด)
CONTROLS = {
    "exposure": ("Exposure (EV)", -2.0, 2.0, "แสง"),
    "contrast": ("Contrast", -100, 100, "แสง"),
    "highlights": ("Highlights", -100, 100, "แสง"),
    "shadows": ("Shadows", -100, 100, "แสง"),
    "whites": ("Whites", -100, 100, "แสง"),
    "blacks": ("Blacks", -100, 100, "แสง"),
    "temperature": ("อุณหภูมิสี (เย็น ↔ อุ่น)", -100, 100, "สี"),
    "tint": ("Tint (เขียว ↔ ชมพู)", -100, 100, "สี"),
    "saturation": ("ความสด", -100, 100, "สี"),
    "fade": ("ฟิล์มจาง (Fade)", 0, 100, "เอฟเฟกต์"),
    "grain": ("เกรนฟิล์ม", 0, 100, "เอฟเฟกต์"),
    "vignette": ("ขอบมืด (Vignette)", -100, 100, "เอฟเฟกต์"),
}
DEFAULT = {k: 0 for k in CONTROLS} | {"exposure": 0.0, "bw": 0, "tone": "", "lut": "", "strength": 100}

# พรีเซ็ต: หมวด -> ชื่อ -> ค่าที่ต่างจาก 0
# tone = "สีเงา,สีไฮไลต์,ปริมาณ" (สี hex) ใช้ทำ split toning
BUILTIN = {
    "สำหรับเพจ": {
        "Soft Milk": dict(exposure=0.1, contrast=-18, highlights=-35, shadows=25, blacks=12, temperature=6,
                          saturation=-18, fade=22, grain=8, tone="#8A7F86,#FFF1E6,18"),
        "Beach Overcast": dict(exposure=0.15, contrast=-12, highlights=-40, shadows=20, temperature=-6, tint=4,
                               saturation=-22, fade=18, grain=10, tone="#6F8790,#FFF4EC,14"),
        "Raw Flash": dict(contrast=18, highlights=-10, blacks=-10, temperature=4, saturation=-8, grain=22,
                          vignette=-18),
    },
    "Film": {
        "Faded Matte": dict(contrast=-20, shadows=10, blacks=18, saturation=-15, fade=35, grain=12),
        "Warm Film": dict(contrast=8, highlights=-15, temperature=22, saturation=-6, fade=15, grain=18,
                          tone="#3E2F2A,#FFD9A8,20"),
        "Muted Film": dict(contrast=-8, highlights=-20, saturation=-35, fade=20, grain=14,
                           tone="#4A5552,#F2E6D8,12"),
    },
    "Color": {
        "Warm Glow": dict(exposure=0.1, highlights=-10, shadows=10, temperature=25, saturation=8),
        "Cool Morning": dict(exposure=0.1, contrast=-6, temperature=-22, tint=-4, saturation=-5),
        "Teal & Orange": dict(contrast=15, saturation=10, tone="#1F6F78,#FFB066,35"),
        "Vivid Pop": dict(contrast=20, shadows=8, saturation=35, vignette=-10),
        "Soft Pastel": dict(exposure=0.2, contrast=-25, highlights=-20, shadows=20, saturation=-20, fade=15,
                            tone="#9AA7C7,#FFE3EC,20"),
    },
    "Portrait": {
        "Soft Skin": dict(exposure=0.1, contrast=-12, highlights=-25, shadows=18, temperature=6, tint=5,
                          saturation=-8),
        "Bright & Airy": dict(exposure=0.35, contrast=-15, highlights=-30, shadows=30, whites=10, saturation=-10,
                              temperature=-4),
        "Moody Portrait": dict(exposure=-0.15, contrast=18, highlights=-25, shadows=-10, blacks=-12,
                               saturation=-25, vignette=-30, tone="#253038,#E8C9A8,18"),
        "Golden Glow": dict(exposure=0.1, highlights=-15, shadows=12, temperature=30, tint=6, saturation=5,
                            tone="#5A3A2A,#FFC77A,22"),
    },
    "Style": {
        "Moody": dict(exposure=-0.2, contrast=15, highlights=-30, blacks=-15, saturation=-30, vignette=-35),
        "Cinematic": dict(contrast=20, highlights=-20, shadows=-5, saturation=-12, vignette=-20,
                          tone="#18454F,#F2A65A,30"),
    },
    "B&W": {
        "High Contrast B&W": dict(bw=1, contrast=40, blacks=-20, whites=15, grain=15),
        "Soft B&W": dict(bw=1, contrast=-15, highlights=-20, shadows=20, fade=12),
        "Sepia Tone": dict(bw=1, contrast=-5, fade=10, tone="#3B2A1E,#F3D9B1,70"),
        "Selenium Tone": dict(bw=1, contrast=10, tone="#3A3046,#EDE7F1,45"),
    },
}


def all_presets() -> dict[str, dict[str, dict]]:
    """พรีเซ็ตทั้งหมด: ของฉัน + LUT + สำเร็จรูป (ค่าที่ไม่ได้ระบุ = 0)"""
    groups: dict[str, dict[str, dict]] = {}
    mine = load_my_presets()
    if mine:
        groups["ของฉัน"] = mine
    luts = sorted(LUT_DIR.glob("*.cube")) if LUT_DIR.exists() else []
    if luts:
        groups["LUT"] = {f.stem: {"lut": f.name} for f in luts}
    groups.update(BUILTIN)
    return {g: {n: DEFAULT | v for n, v in items.items()} for g, items in groups.items()}


def load_my_presets() -> dict[str, dict]:
    try:
        return json.loads(MY_PRESETS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_my_preset(name: str, params: dict) -> None:
    mine = load_my_presets()
    mine[name.strip() or "พรีเซ็ตของฉัน"] = {k: v for k, v in params.items() if v != DEFAULT.get(k)}
    MY_PRESETS.parent.mkdir(parents=True, exist_ok=True)
    MY_PRESETS.write_text(json.dumps(mine, ensure_ascii=False, indent=1), encoding="utf-8")


def delete_my_preset(name: str) -> None:
    mine = load_my_presets()
    mine.pop(name, None)
    MY_PRESETS.write_text(json.dumps(mine, ensure_ascii=False, indent=1), encoding="utf-8")


def save_lut(name: str, data: bytes) -> str:
    """บันทึกไฟล์ .cube (ตรวจว่าอ่านได้ก่อน) คืนชื่อพรีเซ็ต"""
    _parse_cube(data.decode("utf-8", "replace"))  # error ถ้าไฟล์เสีย
    LUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = "".join(c for c in Path(name).stem if c.isalnum() or c in " -_()&").strip() or "lut"
    (LUT_DIR / f"{stem}.cube").write_bytes(data)
    _load_lut.cache_clear()
    return stem


def _parse_cube(text: str) -> tuple[int, list[float]]:
    size, table, dmin, dmax = 0, [], [0.0] * 3, [1.0] * 3
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key = line.split()[0].upper()
        if key == "LUT_3D_SIZE":
            size = int(line.split()[1])
        elif key == "DOMAIN_MIN":
            dmin = [float(x) for x in line.split()[1:4]]
        elif key == "DOMAIN_MAX":
            dmax = [float(x) for x in line.split()[1:4]]
        elif key in ("TITLE", "LUT_1D_SIZE", "LUT_1D_INPUT_RANGE", "LUT_3D_INPUT_RANGE"):
            if key == "LUT_1D_SIZE":
                raise ValueError("รองรับเฉพาะ LUT แบบ 3D (.cube ที่มี LUT_3D_SIZE)")
        else:
            r, g, b = (float(x) for x in line.split()[:3])
            table += [(r - dmin[0]) / (dmax[0] - dmin[0]), (g - dmin[1]) / (dmax[1] - dmin[1]),
                      (b - dmin[2]) / (dmax[2] - dmin[2])]
    if not size or len(table) != size ** 3 * 3:
        raise ValueError("ไฟล์ .cube ไม่ถูกต้อง (ไม่พบ LUT_3D_SIZE หรือจำนวนค่าไม่ครบ)")
    return size, table


@lru_cache(maxsize=16)
def _load_lut(name: str) -> ImageFilter.Color3DLUT:
    size, table = _parse_cube((LUT_DIR / name).read_text(encoding="utf-8", errors="replace"))
    return ImageFilter.Color3DLUT(size, table)  # .cube เรียง R เร็วสุด ตรงกับ Pillow


def _hex(c: str) -> np.ndarray:
    c = c.strip().lstrip("#")
    return np.array([int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)


def _smooth(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _luma(a: np.ndarray) -> np.ndarray:
    return (a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722)[..., None]


# ---- นำเข้าฟิลเตอร์จากไฟล์ ----
# Lightroom / LightCraft / แอปที่ส่งออกพรีเซ็ตแบบ Adobe (.xmp, .dng, .lrtemplate) ใช้ชื่อค่าแบบนี้
_ADOBE = {
    "exposure2012": "exposure", "exposure": "exposure",
    "contrast2012": "contrast", "highlights2012": "highlights", "shadows2012": "shadows",
    "whites2012": "whites", "blacks2012": "blacks",
    "incrementaltemperature": "temperature", "incrementaltint": "tint",
    "saturation": "saturation", "grainamount": "grain", "postcropvignetteamount": "vignette",
}
IMPORT_TYPES = ["xmp", "dng", "lrtemplate", "cube", "json"]


def _clean_name(name: str, fallback: str = "ฟิลเตอร์นำเข้า") -> str:
    return "".join(c for c in name if c.isalnum() or c in " -_()&.+").strip()[:60] or fallback


def _tone_hex(hue: float, sat: float) -> str:
    import colorsys
    r, g, b = colorsys.hls_to_rgb((hue % 360) / 360, 0.5, min(1.0, sat / 100))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def parse_adobe(text: str) -> tuple[str, dict]:
    """อ่านพรีเซ็ตแบบ Adobe (XMP attribute, XMP element หรือ lrtemplate) คืน (ชื่อ, ค่า)"""
    import re
    raw: dict[str, str] = {}
    for k, v in re.findall(r'crs:(\w+)\s*=\s*"([^"]*)"', text):  # <rdf:Description crs:X="1">
        raw.setdefault(k.lower(), v)
    for k, v in re.findall(r"<crs:(\w+)>([^<]*)</crs:\1>", text):  # <crs:X>1</crs:X>
        raw.setdefault(k.lower(), v)
    for k, v in re.findall(r"\b([A-Z]\w+)\s*=\s*\"?([-+]?[\w.]+)\"?\s*,", text):  # lrtemplate (Lua)
        raw.setdefault(k.lower(), v)

    def num(k: str) -> float | None:
        try:
            return float(raw[k])
        except (KeyError, ValueError):
            return None

    params: dict = {}
    for src, dst in _ADOBE.items():
        v = num(src)
        if v is not None and dst not in params:
            params[dst] = v
    if "temperature" not in params and num("temperature") is not None:  # ค่าเป็นเคลวิน (ไฟล์ RAW)
        params["temperature"] = (num("temperature") - 5500) / 40
    if "tint" not in params and num("tint") is not None:
        params["tint"] = num("tint")
    if num("vibrance"):
        params["saturation"] = params.get("saturation", 0) + num("vibrance") * 0.5
    if raw.get("converttograyscale", "").lower() == "true":
        params["bw"] = 1
    sh_s, hi_s = num("splittoningshadowsaturation") or 0, num("splittoninghighlightsaturation") or 0
    if sh_s or hi_s:
        params["tone"] = (f"{_tone_hex(num('splittoningshadowhue') or 0, sh_s)},"
                          f"{_tone_hex(num('splittoninghighlighthue') or 0, hi_s)},{round(max(sh_s, hi_s))}")
    for k in list(params):
        if k in CONTROLS:
            _, lo, hi, _ = CONTROLS[k]
            v = min(hi, max(lo, params[k]))
            params[k] = round(v, 2) if k == "exposure" else int(round(v))
    name = ""
    m = re.search(r"<crs:Name>.*?<rdf:li[^>]*>([^<]+)</rdf:li>", text, re.S) or \
        re.search(r'crs:Name="([^"]+)"', text) or re.search(r'\btitle\s*=\s*"([^"]+)"', text)
    if m:
        name = m.group(1)
    return name, params


def import_filter(filename: str, data: bytes) -> list[str]:
    """นำเข้าไฟล์ฟิลเตอร์ คืนชื่อพรีเซ็ตที่ได้ ("หมวด · ชื่อ") — error ถ้าอ่านไม่ได้"""
    ext = Path(filename).suffix.lower().lstrip(".")
    stem = _clean_name(Path(filename).stem)
    if ext == "cube":
        return [f"LUT · {save_lut(filename, data)}"]
    if ext == "json":
        obj = json.loads(data.decode("utf-8-sig"))
        if not isinstance(obj, dict):
            raise ValueError("ไฟล์ JSON ต้องเป็น {ชื่อ: ค่า} หรือ {ค่า}")
        known = set(DEFAULT)
        lower = {str(k).lower(): v for k, v in obj.items()}
        presets = {stem: lower} if known & set(lower) else obj  # ไฟล์เดียว หรือ หลายพรีเซ็ต
        out = []
        for n, vals in presets.items():
            if not isinstance(vals, dict):
                continue
            clean = {}
            for k, v in vals.items():
                k = str(k).lower()
                if k in CONTROLS:
                    _, lo, hi, _ = CONTROLS[k]
                    v = min(hi, max(lo, float(v)))
                    clean[k] = round(v, 2) if k == "exposure" else int(round(v))
                elif k in ("bw", "strength"):
                    clean[k] = int(v)
                elif k in ("tone", "lut"):
                    clean[k] = str(v)
            n = _clean_name(str(n), stem)
            save_my_preset(n, DEFAULT | clean)
            out.append(f"ของฉัน · {n}")
        if not out:
            raise ValueError("ไม่พบค่าฟิลเตอร์ในไฟล์ JSON")
        return out
    if ext in ("xmp", "dng", "lrtemplate"):
        text = data.decode("utf-8", "ignore")
        if ext == "dng":  # พรีเซ็ตแบบ DNG ฝัง XMP ไว้ในไฟล์ภาพ
            a, b = text.find("<x:xmpmeta"), text.find("</x:xmpmeta>")
            if a < 0 or b < 0:
                raise ValueError("ไม่พบข้อมูลพรีเซ็ต (XMP) ในไฟล์ DNG นี้")
            text = text[a:b]
        name, params = parse_adobe(text)
        if not params:
            raise ValueError("ไม่พบค่าแสง/สีที่รองรับในไฟล์นี้")
        n = _clean_name(name, stem)
        save_my_preset(n, DEFAULT | params)
        return [f"ของฉัน · {n}"]
    raise ValueError(f"ยังไม่รองรับไฟล์ .{ext} (รองรับ {', '.join('.' + t for t in IMPORT_TYPES)})")


def export_my_presets() -> bytes:
    return json.dumps(load_my_presets(), ensure_ascii=False, indent=1).encode("utf-8")


def is_identity(p: dict) -> bool:
    p = DEFAULT | p
    return all(p[k] == DEFAULT[k] for k in DEFAULT if k != "strength") or not p.get("strength")


def render(img: Image.Image, params: dict) -> Image.Image:
    """ใส่ฟิลเตอร์ให้ภาพ (PIL) คืนภาพใหม่ขนาดเท่าเดิม"""
    p = DEFAULT | params
    src = img.convert("RGB")
    if is_identity(p):
        return src
    a = np.asarray(src, dtype=np.float32) / 255
    h, w = a.shape[:2]

    if p["exposure"]:
        a = a * 2 ** float(p["exposure"])
    if p["temperature"] or p["tint"]:
        t, ti = p["temperature"] / 100, p["tint"] / 100
        a = a * np.array([1 + 0.12 * t, 1 - 0.10 * ti, 1 - 0.12 * t], dtype=np.float32)
    L = _luma(np.clip(a, 0, 1))
    if p["highlights"]:
        a = a + p["highlights"] / 100 * 0.25 * _smooth(0.45, 1.0, L)
    if p["shadows"]:
        a = a + p["shadows"] / 100 * 0.25 * (1 - _smooth(0.0, 0.5, L))
    if p["whites"]:
        a = a + p["whites"] / 100 * 0.15 * _smooth(0.7, 1.0, L)
    if p["blacks"]:
        a = a + p["blacks"] / 100 * 0.12 * (1 - _smooth(0.0, 0.3, L))
    if p["contrast"]:
        k = 1 + p["contrast"] / 100 * (0.6 if p["contrast"] > 0 else 0.5)
        a = (a - 0.5) * k + 0.5
    a = np.clip(a, 0, 1)
    if p["saturation"] and not p["bw"]:
        L = _luma(a)
        a = np.clip(L + (a - L) * (1 + p["saturation"] / 100), 0, 1)
    if p["bw"]:
        a = np.repeat(_luma(a), 3, axis=2)
    if p["tone"]:
        sh, hi, amt = p["tone"].split(",")
        amt = float(amt) / 100
        L = _luma(a)
        sh_c, hi_c = _hex(sh), _hex(hi)
        # ผสมแบบ soft light: เงาไปทางสีเงา ไฮไลต์ไปทางสีไฮไลต์
        target = (1 - L) * sh_c + L * hi_c
        if p["bw"]:  # ขาวดำ: ไล่สีตามความสว่างไปเลย (sepia/selenium ชัดขึ้น)
            toned = target * (L / np.maximum(_luma(target), 1e-3))
        else:
            toned = np.where(target < 0.5, 2 * a * target + a * a * (1 - 2 * target),
                             2 * a * (1 - target) + np.sqrt(a) * (2 * target - 1))
        a = np.clip(a + (toned - a) * amt, 0, 1)
    out = Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
    if p["lut"] and (LUT_DIR / p["lut"]).is_file():
        out = out.filter(_load_lut(p["lut"]))
    a = np.asarray(out, dtype=np.float32) / 255
    if p["fade"]:
        f = p["fade"] / 100
        a = a * (1 - 0.18 * f) + 0.09 * f
    if p["vignette"]:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / np.sqrt(2)
        m = _smooth(0.45, 1.0, r)[..., None] * (p["vignette"] / 100) * 0.6
        a = a * (1 + m) if p["vignette"] < 0 else a + (1 - a) * m
    if p["grain"]:
        rng = np.random.default_rng(1234)
        noise = rng.normal(0, 1, (h, w, 1)).astype(np.float32)
        a = a + noise * (p["grain"] / 100) * 0.07 * (1 - np.abs(_luma(a) - 0.5))
    a = np.clip(a, 0, 1)
    result = Image.fromarray((a * 255 + 0.5).astype(np.uint8))
    s = max(0.0, float(p["strength"]) / 100)
    # 100% = ตามพรีเซ็ต, ต่ำกว่า = จางลง, สูงกว่า (ถึง 200%) = เข้มกว่าพรีเซ็ต
    return result if s == 1 else Image.blend(src, result, s)


def render_bytes(image: bytes, params: dict) -> tuple[Image.Image, bytes | None]:
    """เปิดไฟล์ หมุนตาม EXIF แล้วใส่ฟิลเตอร์ คืน (ภาพ, โปรไฟล์สีเดิม)"""
    src = Image.open(io.BytesIO(image))
    icc = src.info.get("icc_profile")
    return render(ImageOps.exif_transpose(src), params), icc
