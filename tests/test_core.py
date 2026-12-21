from datetime import date, datetime, timedelta

import pytest

from fbautopost import timing
from fbautopost.db import SCHEMA_VERSION, Database
from fbautopost.models import NewPost, PageSettings, Stats


def test_schema_version(ctx):
    assert ctx.db.version == SCHEMA_VERSION
    Database(ctx.db.path)  # re-open is a no-op
    assert ctx.db.version == SCHEMA_VERSION


def test_page_crud(ctx):
    a = ctx.repo.create_page("My Page")
    b = ctx.repo.create_page("My Page")
    thai = ctx.repo.create_page("เพจไทย")
    assert (a.id, b.id) == ("my-page", "my-page-2")
    assert thai.id == "page"
    s = a.settings.model_copy(update={"posts_per_day": 3})
    a = ctx.repo.save_settings(a.id, s)
    assert ctx.repo.require_page(a.id).settings.posts_per_day == 3
    ctx.repo.update_page(a.id, name="Renamed", style="x")
    assert ctx.repo.require_page(a.id).name == "Renamed"
    trash = ctx.repo.delete_page(a.id)
    assert ctx.repo.page(a.id) is None and trash.exists()
    with pytest.raises(KeyError):
        ctx.repo.update_page("nope", name="x")


def test_settings_validation():
    with pytest.raises(ValueError):
        PageSettings(posts_per_day=0)
    s = PageSettings.model_validate({"watermark": {"position": "weird"}, "folders": {"inbox": " ", "x": "/a"}})
    assert s.watermark.position == "bottom-right" and s.folders == {}


def test_posts_and_stats(ctx, page):
    now = ctx.now()
    p = ctx.repo.add_post(NewPost(page_id=page.id, image_name="a.jpg", image_key="a.jpg:1",
                                  scheduled_at=now - timedelta(days=3), tags={"mood": "ไทย"}))
    assert ctx.repo.measured_posts(page.id, now) == []
    ctx.repo.save_stats(p.id, Stats(reactions=5, comments=1, shares=1))
    ctx.repo.save_stats(p.id, Stats(reactions=7, comments=1, shares=1))
    got = ctx.repo.post(p.id)
    assert got.engagement == 7 + 2 + 3 and got.tags == {"mood": "ไทย"}
    assert len(ctx.repo.stats_history(p.id)) == 2
    assert got.scheduled_at.tzinfo is not None
    assert ctx.repo.clear_history(page.id) == (1, 0)
    assert ctx.repo.active_posts(page.id) == []
    assert len(ctx.repo.measured_posts(page.id, now)) == 1  # cleared posts still teach


def test_locks(ctx):
    assert ctx.repo.acquire("x", "a", 60)
    assert not ctx.repo.acquire("x", "b", 60)
    assert ctx.repo.acquire("x", "a", 60)
    ctx.repo.release("x", "a")
    assert ctx.repo.acquire("x", "b", 60)
    assert ctx.repo.acquire("y", "b", -1) and ctx.repo.acquire("y", "c", 60)  # expired lease


def test_timing_defaults_and_learning():
    d = date(2026, 1, 5)
    assert [s for s, _ in timing.plan_slots(d, 3, [])] == ["12:00", "20:00", "22:00"]
    assert timing.plan_slots(d, 5, []) == timing.plan_slots(d, 5, [])
    base = datetime(2026, 1, 5, 9)
    samples = [(base + timedelta(days=i % 7, hours=h), 100 if h == 9 else 10)
               for i in range(4) for h in (0, 3, 6, 9, 12)]
    slots = timing.plan_slots(date(2026, 2, 1), 2, samples)
    hours = sorted(int(s[:2]) for s, _ in slots)
    assert 18 in hours  # 9 + 9 = 18:00 has the best engagement
    for a, b in zip(hours, hours[1:]):
        assert b - a >= timing.MIN_GAP_HOURS
