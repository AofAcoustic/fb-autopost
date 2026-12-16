"""ใส่ลายน้ำ (ข้อความหรือโลโก้) ลงภาพก่อนโพสต์

ตั้งค่าใน .env (หรือในหน้า UI → ตั้งค่า → 5. ลายน้ำ):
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


def is_marked(image: bytes) -> bool:
    """ภาพนี้ใส่ลายน้ำจากโปรแกรมนี้ไปแล้วหรือยัง"""
    try:
        return MARK in (Image.open(io.BytesIO(image)).info.get("comment") or b"")
    except Exception:  # noqa: BLE001
        return False


def original_name(image: bytes) -> str | None:
    """ชื่อไฟล์ต้นฉบับที่บันทึกไว้ในภาพที่ใส่ลายน้ำแล้ว"""
    try:
        comment = Image.open(io.BytesIO(image)).info.get("comment") or b""
    except Exception:  # noqa: BLE001
        return None
    if not comment.startswith(MARK + b"|"):
        return None
    return comment[len(MARK) + 1:].decode("utf-8", "replace") or None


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
    buf = io.BytesIO()
    # คุณภาพสูง + เก็บสีเต็ม (4:4:4) ไม่ลดรายละเอียดสีตรงขอบ เช่น ปาก ชุดสีจัด
    img.convert("RGB").save(buf, format="JPEG", quality=JPEG_QUALITY, subsampling=0, optimize=True,
                            icc_profile=icc, comment=MARK + (b"|" + source_name.encode() if source_name else b""))
    return buf.getvalue()
