"""Text or logo watermark."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..config import get_settings
from ..models import WatermarkSettings
from .meta import read_meta, save_jpeg

FONT_CANDIDATES = [
    "arialbd.ttf", "Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf",
]


class Watermarker:
    """Applies one page's watermark settings. ``logo`` is the page's logo file (may not exist)."""

    def __init__(self, settings: WatermarkSettings, logo: Path | None = None):
        self.s = settings
        self.logo = logo if (settings.use_logo and logo and logo.is_file()) else None

    @property
    def enabled(self) -> bool:
        return bool(self.logo or self.s.text.strip())

    def apply(self, image: bytes, source_name: str | None = None) -> bytes:
        """Watermarked JPEG; returns the input unchanged when disabled or already watermarked."""
        if not self.enabled:
            return image
        meta = read_meta(image)
        if meta.wm:
            return image
        src = Image.open(io.BytesIO(image))
        icc = src.info.get("icc_profile")  # keep the colour profile so colours do not shift
        img = ImageOps.exif_transpose(src).convert("RGBA")
        W, H = img.size
        size, opacity = self.s.size / 100, self.s.opacity / 100
        mark = _logo_mark(self.logo, W, size, opacity) if self.logo else _text_mark(self.s.text.strip(), W, size, opacity)
        pad = int(min(W, H) * 0.03)
        pos = self.s.position
        x = {"left": pad, "right": W - mark.width - pad}.get(pos.split("-")[-1], (W - mark.width) // 2)
        y = pad if pos.startswith("top") else (H - mark.height) // 2 if pos == "center" else H - mark.height - pad
        img.alpha_composite(mark, (max(0, x), max(0, y)))
        meta.wm = True
        meta.orig = source_name or meta.orig
        return save_jpeg(img, meta, icc)


def _font(px: int) -> ImageFont.FreeTypeFont:
    custom = get_settings().get("WATERMARK_FONT").strip().strip('"')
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


def _logo_mark(path: Path, width: int, size: float, opacity: float) -> Image.Image:
    logo = Image.open(path).convert("RGBA")
    w = max(16, int(width * size))
    logo = logo.resize((w, max(1, round(logo.height * w / logo.width))), Image.LANCZOS)
    logo.putalpha(logo.getchannel("A").point(lambda a: int(a * opacity)))
    return logo
