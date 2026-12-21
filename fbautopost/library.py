"""A page's image library on disk.

Folders (per page, under ``data/pages/<id>/images`` unless overridden in the page settings):

* ``inbox``     — queue waiting to be posted, oldest modification time first
* ``archive``   — already scheduled/posted
* ``rejected``  — removed from the queue (by the user or by the AI safety check)
* ``originals`` — untouched originals of images that were watermarked or filtered
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from .imaging import filters
from .imaging.meta import ImageMeta, read_meta, save_jpeg
from .imaging.watermark import Watermarker
from .models import FOLDERS

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
LOGO_NAME = "watermark_logo.png"


def image_key(path: Path) -> str:
    """Identity of a queued file: re-uploading the same file under the same name is detected."""
    return f"{path.name}:{path.stat().st_size}"


def free_name(d: Path, stem: str, suffix: str) -> Path:
    dest, n = d / f"{stem}{suffix}", 1
    while dest.exists():
        dest = d / f"{stem}_{n}{suffix}"
        n += 1
    return dest


def move(src: Path, dest_dir: Path) -> Path:
    """Move without overwriting: a clashing name gets a numeric suffix."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = free_name(dest_dir, src.stem, src.suffix)
    shutil.move(str(src), str(dest))
    return dest


class Library:
    def __init__(self, page_dir: Path, overrides: dict[str, str] | None = None):
        self.page_dir = Path(page_dir)
        self.overrides = overrides or {}

    # ------------------------------------------------------------------ folders
    def dir(self, kind: str) -> Path:
        if kind not in FOLDERS:
            raise KeyError(kind)
        custom = self.overrides.get(kind)
        d = Path(os.path.expanduser(custom)) if custom else self.page_dir / "images" / kind
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def inbox(self) -> Path:
        return self.dir("inbox")

    @property
    def archive(self) -> Path:
        return self.dir("archive")

    @property
    def rejected(self) -> Path:
        return self.dir("rejected")

    @property
    def originals(self) -> Path:
        return self.dir("originals")

    @property
    def logo(self) -> Path:
        return self.page_dir / LOGO_NAME

    def files(self, kind: str) -> list[Path]:
        """Images in a folder in queue order (oldest modification time first)."""
        d = self.dir(kind)
        return sorted((f for f in d.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXT
                       and not f.name.startswith(".")), key=lambda f: f.stat().st_mtime)

    def queue(self) -> list[Path]:
        return self.files("inbox")

    def counts(self) -> dict[str, int]:
        return {k: len(self.files(k)) for k in FOLDERS}

    def watermarker(self, settings) -> Watermarker:
        return Watermarker(settings, self.logo)

    # ------------------------------------------------------------------ queue operations
    def save_upload(self, name: str, data: bytes) -> Path:
        """Add an uploaded file to the end of the queue."""
        p = Path(Path(name).name)  # drop any directory part sent by the browser
        if p.suffix.lower() not in IMAGE_EXT:
            raise ValueError(f"{p.name}: รองรับเฉพาะ {', '.join(sorted(IMAGE_EXT))}")
        dest = free_name(self.inbox, p.stem or "image", p.suffix.lower())
        dest.write_bytes(data)
        return dest

    def move_to_front(self, path: Path) -> None:
        files = self.queue()
        first = files[0].stat().st_mtime if files else path.stat().st_mtime
        t = min(first, path.stat().st_mtime) - 1
        os.utime(path, (t, t))

    def reject(self, path: Path) -> Path:
        """Take an image out of the queue (kept in rejected, never deleted)."""
        return move(path, self.rejected)

    def back_to_inbox(self, path: Path) -> Path:
        """Put an image back at the end of the queue."""
        dest = move(path, self.inbox)
        os.utime(dest, None)
        return dest

    def archive_file(self, path: Path) -> str:
        """Move a posted image to the archive; returns its name there."""
        return move(path, self.archive).name

    def restore_from_archive(self, archived_as: str | None) -> Path | None:
        if not archived_as:
            return None
        src = self.archive / archived_as
        return self.back_to_inbox(src) if src.is_file() else None

    # ------------------------------------------------------------------ edits (always from the original)
    def _source_of(self, path: Path) -> tuple[bytes, ImageMeta, str | None]:
        data = path.read_bytes()
        meta = read_meta(data)
        orig = self.originals / meta.orig if meta.orig else None
        if orig and orig.is_file():
            return orig.read_bytes(), meta, orig.name
        return data, meta, None

    def _replace(self, src: Path, out: bytes, original: Path | None) -> Path:
        """Write ``out`` in place of ``src`` (as .jpg), moving the original away if given.
        Keeps the queue position."""
        mtime = src.stat().st_mtime
        tmp = src.with_name(f".{src.stem}.tmp")
        tmp.write_bytes(out)  # finish writing before touching the source
        if original is not None:
            shutil.move(str(src), str(original))
            dest = free_name(src.parent, src.stem, ".jpg")
        elif src.suffix.lower() == ".jpg":
            dest = src
        else:
            src.unlink()
            dest = free_name(src.parent, src.stem, ".jpg")
        tmp.replace(dest)
        os.utime(dest, (mtime, mtime))
        return dest

    def bake_watermark(self, src: Path, wm: Watermarker) -> Path | None:
        """Watermark a queued image; the original goes to ``originals``. None if already marked."""
        data = src.read_bytes()
        meta = read_meta(data)
        if meta.wm or not wm.enabled:
            return None
        if meta.orig and (self.originals / meta.orig).is_file():  # filtered: original already kept
            return self._replace(src, wm.apply(data), None)
        original = free_name(self.originals, src.stem, src.suffix)
        return self._replace(src, wm.apply(data, source_name=original.name), original)

    def apply_filter(self, src: Path, params: dict, name: str, wm: Watermarker,
                     lut_dir: Path | None = None) -> Path:
        """Filter a queued image, rendering from its original every time. A watermarked image is
        re-watermarked on top so the mark itself is not tinted."""
        base, meta, orig_name = self._source_of(src)
        original = None if orig_name else free_name(self.originals, src.stem, src.suffix)
        img, icc = filters.render_bytes(base, params, lut_dir)
        new_meta = ImageMeta(wm=False, filter="" if filters.is_identity(params) else name,
                             orig=orig_name or original.name)
        out = save_jpeg(img, new_meta, icc)
        if meta.wm:
            out = wm.apply(out)
        return self._replace(src, out, original)

    def restore_originals(self) -> tuple[int, int]:
        """Swap edited queue images back to their originals.
        Returns (restored, originals left because their edited copy is no longer queued)."""
        restored = 0
        for f in self.queue():
            name = read_meta(f).orig
            if name and (self.originals / name).is_file():
                mtime = f.stat().st_mtime
                f.unlink()
                back = move(self.originals / name, self.inbox)
                os.utime(back, (mtime, mtime))
                restored += 1
        return restored, len(self.files("originals"))
