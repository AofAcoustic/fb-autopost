"""ใส่ลายน้ำ (ข้อความหรือโลโก้) ลงภาพก่อนโพสต์

ตั้งค่าใน .env (หรือในหน้า UI → 🖼️ จัดการภาพ → ตั้งค่าลายน้ำ):
  WATERMARK_TEXT      ข้อความ เช่น @mypage  (ว่าง + ไม่มีโลโก้ = ไม่ใส่ลายน้ำ)
  WATERMARK_LOGO      path ไฟล์โลโก้ .png (พื้นใส) ถ้ามี จะใช้โลโก้แทนข้อความ
  WATERMARK_POSITION  bottom-right | bottom-left | bottom-center | top-right | top-left | center
  WATERMARK_OPACITY   ความทึบ 10-100 (%)
  WATERMARK_SIZE      ขนาดเทียบกับความกว้างภาพ 2-40 (%)
"""
from __future__ import annotations

import io
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).parent
MARK = b"fb-autopost:watermarked"  # เก็บใน comment ของ JPEG กันใส่ลายน้ำซ้ำ
JPEG_QUALITY = 97
POSITIONS = ["bottom-right", "bottom-left", "bottom-center", "top-right", "top-left", "center"]
FONT_CANDIDATES = [
    "arialbd.ttf", "Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf",
]


def settings() -> dict:
    def num(key: str, default: float, lo: float, hi: float) -> float:
        try:
            return min(hi, max(lo, float(os.getenv(key, default))))
        except ValueError:
            return default

    logo = os.getenv("WATERMARK_LOGO", "").strip().strip('"')
    if logo and not Path(logo).is_absolute():
        logo = str(ROOT / logo)
    pos = os.getenv("WATERMARK_POSITION", "bottom-right").strip()
    return {
        "text": os.getenv("WATERMARK_TEXT", "").strip(),
        "logo": logo if logo and Path(logo).is_file() else "",
        "position": pos if pos in POSITIONS else "bottom-right",
        "opacity": num("WATERMARK_OPACITY", 60, 10, 100) / 100,
        "size": num("WATERMARK_SIZE", 4 if not logo else 15, 2, 40) / 100,
    }


def enabled(cfg: dict | None = None) -> bool:
    cfg = cfg or settings()
    return bool(cfg["text"] or cfg["logo"])


def _font(px: int) -> ImageFont.FreeTypeFont:
    custom = os.getenv("WATERMARK_FONT", "").strip().strip('"')
    for name in ([custom] if custom else []) + FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default(px)


def _text_mark(text: str, width: int, size: float, opacity: float) -> Image.Image:
    px = max(12, int(width * size))
    font = _font(px)
    stroke = max(1, px // 14)
    left, top, right, bottom = font.getbbox(text, stroke_width=stroke)
    mark = Image.new("RGBA", (right - left + 2 * stroke, bottom - top + 2 * stroke), (0, 0, 0, 0))
    ImageDraw.Draw(mark).text(
        (stroke - left, stroke - top), text, font=font,
        fill=(255, 255, 255, int(255 * opacity)),
        stroke_width=stroke, stroke_fill=(0, 0, 0, int(160 * opacity)),
    )
    return mark


def _logo_mark(path: str, width: int, size: float, opacity: float) -> Image.Image:
    logo = Image.open(path).convert("RGBA")
    w = max(16, int(width * size))
    logo = logo.resize((w, max(1, round(logo.height * w / logo.width))), Image.LANCZOS)
    alpha = logo.getchannel("A").point(lambda a: int(a * opacity))
    logo.putalpha(alpha)
    return logo


META = b"fb-autopost:v2"  # comment ของ JPEG: บอกว่าแต่ง/ใส่ลายน้ำแล้ว และต้นฉบับชื่ออะไร


def read_meta(image: bytes | Path) -> dict:
    """{"wm": ใส่ลายน้ำแล้วไหม, "filter": ชื่อฟิลเตอร์ หรือ "", "orig": ชื่อไฟล์ต้นฉบับใน originals หรือ ""}"""
    meta = {"wm": False, "filter": "", "orig": ""}
    try:
        with Image.open(image if isinstance(image, Path) else io.BytesIO(image)) as im:  # อ่านแค่ส่วนหัวไฟล์
            c = im.info.get("comment") or b""
    except Exception:  # noqa: BLE001
        return meta
    if isinstance(c, str):
        c = c.encode()
    if c.startswith(MARK):  # รูปแบบเดิม: fb-autopost:watermarked|<orig>
        meta["wm"] = True
        meta["orig"] = c[len(MARK) + 1:].decode("utf-8", "replace") if c.startswith(MARK + b"|") else ""
    elif c.startswith(META + b"|"):
        for part in c[len(META) + 1:].decode("utf-8", "replace").split("|"):
            k, _, v = part.partition("=")
            if k == "orig":  # อยู่ท้ายสุดเสมอ
                meta["orig"] = c.decode("utf-8", "replace").split("|orig=", 1)[1]
                break
            if k == "wm":
                meta["wm"] = v == "1"
            elif k == "filter":
                meta["filter"] = v
    return meta


def encode_meta(meta: dict) -> bytes:
    f = (meta.get("filter") or "").replace("|", "/")
    return META + f"|wm={int(bool(meta.get('wm')))}|filter={f}|orig={meta.get('orig') or ''}".encode()


def save_jpeg(img: Image.Image, meta: dict, icc: bytes | None = None) -> bytes:
    """บันทึก JPEG คุณภาพสูง (สีเต็ม 4:4:4) พร้อม meta และโปรไฟล์สีเดิม"""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=JPEG_QUALITY, subsampling=0, optimize=True,
                            icc_profile=icc, comment=encode_meta(meta))
    return buf.getvalue()


def is_marked(image: bytes | Path) -> bool:
    """ภาพนี้ใส่ลายน้ำจากโปรแกรมนี้ไปแล้วหรือยัง"""
    return read_meta(image)["wm"]


def original_name(image: bytes) -> str | None:
    """ชื่อไฟล์ต้นฉบับ (ใน originals) ของภาพที่แต่ง/ใส่ลายน้ำแล้ว"""
    return read_meta(image)["orig"] or None


def apply(image: bytes, cfg: dict | None = None, source_name: str | None = None) -> bytes:
    """คืนภาพ JPEG ที่ใส่ลายน้ำแล้ว (ถ้าไม่ได้ตั้งลายน้ำ หรือภาพมีลายน้ำแล้ว คืนภาพเดิม)"""
    cfg = cfg or settings()
    if not enabled(cfg) or is_marked(image):
        return image
    src = Image.open(io.BytesIO(image))
    icc = src.info.get("icc_profile")  # เก็บโปรไฟล์สีเดิม สีจะได้ไม่เพี้ยน
    img = ImageOps.exif_transpose(src).convert("RGBA")
    W, H = img.size
    if cfg["logo"]:
        mark = _logo_mark(cfg["logo"], W, cfg["size"], cfg["opacity"])
    else:
        mark = _text_mark(cfg["text"], W, cfg["size"], cfg["opacity"])
    pad = int(min(W, H) * 0.03)
    pos = cfg["position"]
    x = {"left": pad, "right": W - mark.width - pad}.get(pos.split("-")[-1], (W - mark.width) // 2)
    y = pad if pos.startswith("top") else (H - mark.height) // 2 if pos == "center" else H - mark.height - pad
    img.alpha_composite(mark, (max(0, x), max(0, y)))
    meta = read_meta(image)
    meta.update(wm=True, orig=source_name or meta["orig"])
    return save_jpeg(img, meta, icc)
