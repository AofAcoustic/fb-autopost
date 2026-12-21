from datetime import timedelta

from conftest import jpeg

from fbautopost import worker, workflows
from fbautopost.facebook import FacebookError
from fbautopost.imaging.meta import read_meta
from fbautopost.models import NewPost, Stats


def queue(ctx, page, n):
    lib = ctx.library(page)
    return [lib.save_upload(f"img{i}.png" if i % 2 else f"img{i}.jpg", jpeg((i * 20, 100, 100))) for i in range(n)]


def test_with_disclosure():
    assert workflows.with_disclosure("Hi\n#a #b", "#AI #b") == "Hi\n#a #b #AI"
    assert workflows.with_disclosure("Hi there", "#AI") == "Hi there\n\n#AI"
    assert workflows.with_disclosure("Hi", "") == "Hi"


def test_schedule_fills_slots_and_archives(ctx, page, fb, fake_ai):
    queue(ctx, page, 8)
    r = workflows.schedule(ctx, page.id)
    assert r.status == "ok", r.text
    posts = ctx.repo.active_posts(page.id)
    n = len(posts)
    assert 1 <= n <= 2 * page.settings.posts_per_day and r.data["done"] == n
    lib = ctx.library(page)
    assert len(lib.queue()) == 8 - n and len(lib.files("archive")) == n
    assert all(p.archived_as for p in posts)
    assert all("#AIart" in p.caption for p in posts)
    # second run: nothing open, no AI cost
    calls = fake_ai.calls
    r2 = workflows.schedule(ctx, page.id)
    assert r2.status == "skipped" and fake_ai.calls == calls
    runs = ctx.repo.runs(page.id)
    assert [x.kind for x in runs[:2]] == ["schedule", "schedule"]


def test_schedule_rejects_unsafe_and_dry_run(ctx, page, fb, fake_ai):
    queue(ctx, page, 6)
    fake_ai.skip_names = {1}
    r = workflows.schedule(ctx, page.id, dry_run=True)
    assert fb.scheduled == {} and len(ctx.library(page).queue()) == 6  # dry run moves nothing
    fake_ai.calls = 0
    r = workflows.schedule(ctx, page.id)
    assert r.data["rejected"] == 1 and len(ctx.library(page).files("rejected")) == 1


def test_schedule_stops_on_fatal_error(ctx, page, fb, fake_ai):
    queue(ctx, page, 6)
    fb.schedule_error = FacebookError("bad token", 190)
    r = workflows.schedule(ctx, page.id)
    assert r.status == "error" and fake_ai.calls == 1
    assert len(ctx.library(page).queue()) == 6


def test_schedule_missing_scope_costs_nothing(ctx, page, fb, fake_ai):
    queue(ctx, page, 3)
    fb.scopes_missing = {"pages_manage_posts"}
    r = workflows.schedule(ctx, page.id)
    assert r.status == "error" and fake_ai.calls == 0


def test_schedule_watermarks(ctx, page, fb):
    s = page.settings.model_copy(deep=True)
    s.watermark.text = "@mypage"
    ctx.repo.save_settings(page.id, s)
    queue(ctx, page, 2)
    workflows.schedule(ctx, page.id)
    sent = next(iter(fb.scheduled.values()))
    assert read_meta(sent["image"]).wm and sent["filename"].endswith(".jpg")


def test_busy_lock(ctx, page):
    ctx.repo.acquire(f"page:{page.id}", "someone-else", 600)
    try:
        workflows.schedule(ctx, page.id)
        raise AssertionError("expected Busy")
    except workflows.Busy:
        pass


def test_delete_posts_back_to_queue(ctx, page, fb):
    queue(ctx, page, 3)
    workflows.schedule(ctx, page.id)
    posts = ctx.repo.active_posts(page.id)
    before = len(ctx.library(page).queue())
    fb.fail_delete = {posts[0].fb_post_id}
    r = workflows.delete_posts(ctx, page.id, [p.id for p in posts])
    assert r.data["done"] == len(posts) - 1 and r.status == "warning"
    assert len(ctx.repo.active_posts(page.id)) == 1
    assert len(ctx.library(page).queue()) == before + len(posts) - 1


def test_collect_reconcile_analyze(ctx, page, fb, fake_ai):
    now = ctx.now()
    for i in range(12):
        ctx.repo.add_post(NewPost(page_id=page.id, image_name=f"{i}.jpg", image_key=f"{i}.jpg:1",
                                  fb_photo_id=f"ph{i}", fb_post_id=f"po{i}", scheduled_at=now - timedelta(days=2, hours=1 + i)))
    fb.gone = {"po0"}
    r = workflows.collect(ctx, page.id)
    assert r.ok and "11" in r.summary
    assert len(ctx.repo.posts(page.id)) == 11
    assert workflows.analysis_due(ctx, ctx.repo.require_page(page.id))
    r = workflows.analyze(ctx, page.id)
    assert r.status == "ok", r.text
    page = ctx.repo.require_page(page.id)
    assert "analysis of 11 posts" in page.insights and page.insights_at is not None
    assert not workflows.analysis_due(ctx, page)


def test_analyze_needs_data(ctx, page):
    assert workflows.analyze(ctx, page.id).status == "skipped"


def test_clear_history_frees_images(ctx, page):
    queue(ctx, page, 2)
    workflows.schedule(ctx, page.id)
    r = workflows.clear_history(ctx, page.id)
    assert r.data["cleared"] >= 1 and r.data["upcoming"] >= 1 and r.status == "warning"


def test_worker_tick_only_automated_pages(ctx, page, fb):
    other = ctx.repo.create_page("Other", fb_page_id="222", fb_token="t2")
    queue(ctx, page, 3)
    queue(ctx, other, 3)
    assert worker.tick(ctx) == []
    s = page.settings.model_copy(deep=True)
    s.automation.enabled = True
    ctx.repo.save_settings(page.id, s)
    reports = worker.tick(ctx)
    assert {r.kind for r in reports} == {"collect", "schedule"}
    assert all(r.page_id == page.id for r in reports)
    assert worker.tick(ctx) == []  # nothing due right after
    assert all(r.trigger == "auto" for r in ctx.repo.runs(page.id))


def test_stats_snapshot_is_used_for_engagement(ctx, page):
    p = ctx.repo.add_post(NewPost(page_id=page.id, image_name="a", image_key="a", scheduled_at=ctx.now()))
    ctx.repo.save_stats(p.id, Stats(reactions=1))
    assert ctx.repo.post(p.id).engagement == 1


def test_same_process_cannot_schedule_twice_at_once(ctx, page, fake_ai):
    """The UI and the worker live in one process; the page lock must still separate their runs."""
    queue(ctx, page, 3)
    original, seen = fake_ai.caption, []

    def nested(image, c):
        try:
            workflows.schedule(ctx, page.id)
        except workflows.Busy:
            seen.append("busy")
        return original(image, c)

    fake_ai.caption = nested
    workflows.schedule(ctx, page.id)
    assert seen and set(seen) == {"busy"}
    assert len(ctx.repo.active_posts(page.id)) <= 3


def test_preview_does_not_postpone_automation(ctx, page):
    workflows.schedule(ctx, page.id, dry_run=True)
    assert worker.due(ctx, page.id, "schedule")


def test_worker_thread_starts_and_stops(ctx):
    w = worker.Worker(ctx, tick_s=1)
    w.start()
    assert w.is_alive()
    w.stop()
    w.join(5)
    assert not w.is_alive() and ctx.repo.lock_holder("worker") is None
