"""JPEG helpers and the metadata the app stores in the JPEG comment.

The comment records whether an image is watermarked, which filter was applied and the name of
its untouched original (kept in the page's ``originals`` folder), so edits can always be redone
from the original without stacking quality loss.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

JPEG_QUALITY = 97
META = b"fb-autopost:v2"
LEGACY = b"fb-autopost:watermarked"   # v1 format: fb-autopost:watermarked|<orig>
FB_MAX_BYTES = 8 * 1024 * 1024
FB_MAX_SIDE = 2048                     # the largest size Facebook displays


@dataclass
class ImageMeta:
    wm: bool = False
    filter: str = ""
    orig: str = ""

    def encode(self) -> bytes:
        f = self.filter.replace("|", "/")
        return META + f"|wm={int(self.wm)}|filter={f}|orig={self.orig}".encode()


def read_meta(image: bytes | Path) -> ImageMeta:
    meta = ImageMeta()
    try:
        with Image.open(image if isinstance(image, Path) else io.BytesIO(image)) as im:  # header only
            c = im.info.get("comment") or b""
    except Exception:  # noqa: BLE001 - unreadable file = no metadata
        return meta
    if isinstance(c, str):
        c = c.encode()
    if c.startswith(LEGACY):
        meta.wm = True
        meta.orig = c[len(LEGACY) + 1:].decode("utf-8", "replace") if c.startswith(LEGACY + b"|") else ""
    elif c.startswith(META + b"|"):
        text = c.decode("utf-8", "replace")
        head, sep, orig = text.partition("|orig=")  # orig is always last and may contain "|"
        meta.orig = orig if sep else ""
        for part in head.split("|")[1:]:
            k, _, v = part.partition("=")
            if k == "wm":
                meta.wm = v == "1"
            elif k == "filter":
                meta.filter = v
    return meta


def save_jpeg(img: Image.Image, meta: ImageMeta, icc: bytes | None = None) -> bytes:
    """High quality JPEG (4:4:4 chroma), keeping the colour profile and writing the metadata."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=JPEG_QUALITY, subsampling=0, optimize=True,
                            icc_profile=icc, comment=meta.encode())
    return buf.getvalue()


def fit_for_facebook(image: bytes, name: str) -> tuple[bytes, str]:
    """Facebook rejects photos over ~8 MB: shrink those to 2048 px (what it displays anyway)."""
    if len(image) <= FB_MAX_BYTES:
        return image, name
    img = Image.open(io.BytesIO(image))
    icc = img.info.get("icc_profile")
    img.thumbnail((FB_MAX_SIDE, FB_MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92, subsampling=0, optimize=True, icc_profile=icc)
    return buf.getvalue(), Path(name).stem + ".jpg"
