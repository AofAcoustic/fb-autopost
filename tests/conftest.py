"""Shared fixtures: an isolated data directory plus fake Facebook and AI clients."""
from __future__ import annotations

import io
import itertools

import pytest
from PIL import Image

from fbautopost.ai import CaptionResult, ImageTags
from fbautopost.config import Settings
from fbautopost.context import build
from fbautopost.facebook import FacebookError
from fbautopost.models import Stats


def jpeg(color=(200, 120, 140), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


class FakeFacebook:
    def __init__(self):
        self.ids = itertools.count(1000)
        self.scheduled: dict[str, dict] = {}
        self.deleted: list[str] = []
        self.gone: set[str] = set()
        self.fail_delete: set[str] = set()
        self.schedule_error: FacebookError | None = None
        self.scopes_missing: set[str] = set()
        self.stats = Stats(reactions=10, comments=2, shares=1, top_comments=["so cute"])

    def missing_scopes(self):
        return self.scopes_missing

    def schedule_photo(self, image, filename, caption, publish_at):
        if self.schedule_error:
            raise self.schedule_error
        n = next(self.ids)
        rec = {"id": f"photo{n}", "post_id": f"page_post{n}"}
        self.scheduled[rec["id"]] = {"filename": filename, "caption": caption, "at": publish_at, "image": image}
        return rec

    def exists(self, object_id):
        return object_id not in self.gone

    def delete(self, object_id):
        if object_id in self.fail_delete:
            raise FacebookError("nope", 100)
        self.deleted.append(object_id)
        self.gone.add(object_id)
        return True

    def get_stats(self, object_id, is_post=True):
        return self.stats


class FakeAI:
    name = "fake"

    def __init__(self):
        self.calls = 0
        self.skip_names: set[int] = set()   # call numbers (1-based) to reject

    def caption(self, image, ctx):
        self.calls += 1
        skip = self.calls in self.skip_names
        return CaptionResult(skip=skip, skip_reason="unsafe" if skip else "",
                             caption="" if skip else "Sunny vibes ☀️\n#beach #sun",
                             tags=ImageTags(outfit="dress", setting="beach", mood="sweet", shot="full",
                                            hair="long", colors="warm", look="asian"))

    def analyze(self, posts):
        return f"analysis of {len(posts)} posts"


@pytest.fixture
def fb():
    return FakeFacebook()


@pytest.fixture
def fake_ai():
    return FakeAI()


@pytest.fixture
def ctx(tmp_path, fb, fake_ai, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("TIMEZONE=Asia/Bangkok\n")
    for k in ("ANTHROPIC_API_KEY", "XAI_API_KEY", "FBAP_DATA_DIR", "TIMEZONE"):
        monkeypatch.delenv(k, raising=False)
    settings = Settings(env_file=env, data_dir=tmp_path / "data")
    return build(settings, fb_factory=lambda page: fb, ai_factory=lambda name: fake_ai)


@pytest.fixture
def page(ctx):
    return ctx.repo.create_page("Test Page", fb_page_id="111", fb_token="tok")
