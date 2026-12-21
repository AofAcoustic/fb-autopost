import json
import os

from conftest import jpeg
from PIL import Image

from fbautopost import migrate
from fbautopost.imaging import filters
from fbautopost.imaging.meta import read_meta
from fbautopost.models import WatermarkSettings


def test_queue_order_and_moves(ctx, page):
    lib = ctx.library(page)
    a = lib.save_upload("a.jpg", jpeg())
    b = lib.save_upload("../evil/a.jpg", jpeg((1, 2, 3)))
    os.utime(a, (1000, 1000)); os.utime(b, (2000, 2000))
    assert b.name == "a_1.jpg" and b.parent == lib.inbox
    lib.move_to_front(b)
    assert [f.name for f in lib.queue()] == ["a_1.jpg", "a.jpg"]
    r = lib.reject(a)
    back = lib.back_to_inbox(r)
    assert back.parent == lib.inbox and lib.queue()[-1] == back


def test_watermark_filter_restore_cycle(ctx, page):
    lib = ctx.library(page)
    src = lib.save_upload("p.png", jpeg(size=(400, 300)))
    wm = lib.watermarker(WatermarkSettings(text="@me"))
    marked = lib.bake_watermark(src, wm)
    assert marked.suffix == ".jpg" and read_meta(marked).wm
    assert lib.bake_watermark(marked, wm) is None
    params = filters.DEFAULT | {"contrast": 30}
    out = lib.apply_filter(marked, params, "Test", wm)
    m = read_meta(out)
    assert m.wm and m.filter == "Test" and (lib.originals / m.orig).is_file()
    assert len(lib.files("originals")) == 1  # never stacks originals
    restored, left = lib.restore_originals()
    assert restored == 1 and left == 0 and lib.queue()[0].suffix == ".png"


def test_filter_store_import(ctx):
    store = ctx.filters
    xmp = b'<x:xmpmeta><rdf:Description crs:Exposure2012="+0.50" crs:Contrast2012="20" crs:Name="Mine"/></x:xmpmeta>'
    assert store.import_file("look.xmp", xmp) == ["ของฉัน · Mine"]
    assert store.my_presets()["Mine"]["exposure"] == 0.5
    cube = "LUT_3D_SIZE 2\n" + "\n".join(f"{r} {g} {b}" for b in (0, 1) for g in (0, 1) for r in (0, 1))
    assert store.import_file("id.cube", cube.encode()) == ["LUT · id"]
    img = Image.new("RGB", (8, 8), (100, 150, 200))
    out = filters.render(img, filters.DEFAULT | {"lut": "id.cube"}, store.lut_dir)
    assert abs(out.getpixel((0, 0))[0] - 100) <= 2
    assert "LUT" in store.all_presets()


def _legacy_profiles(root):
    p = root / "profiles" / "girls"
    (p / "images" / "inbox").mkdir(parents=True)
    (p / "images" / "archive").mkdir(parents=True)
    (p / "images" / "inbox" / "q.jpg").write_bytes(jpeg())
    (p / "images" / "archive" / "done.jpg").write_bytes(jpeg())
    (p / "profile.env").write_text("PROFILE_NAME=Girls Page\nFB_PAGE_ID=555\nFB_PAGE_TOKEN=abc\n"
                                   "POSTS_PER_DAY=4\nWATERMARK_TEXT=@girls\nWATERMARK_LOGO=watermark_logo.png\n"
                                   "AI_PROVIDER=grok\nAI_DISCLOSURE=\n", encoding="utf-8")
    Image.new("RGBA", (20, 20)).save(p / "watermark_logo.png")
    (p / "style.md").write_text("cute style", encoding="utf-8")
    (p / "insights.md").write_text("they like beach", encoding="utf-8")
    (p / "posts.json").write_text(json.dumps([
        {"page_id": "555", "drive_file_id": "local:done.jpg:123", "filename": "done.jpg", "photo_id": "ph1",
         "post_id": "po1", "publish_at_local": "2026-01-01T20:05:00+07:00", "slot_reason": "default",
         "caption": "hi", "tags": {"mood": "x"}, "stats": {"reactions": 3, "comments": 1, "shares": 0,
         "top_comments": ["wow"]}, "engagement": 5, "archived_as": "done.jpg", "cleared": True,
         "cleared_at": "2026-01-02T10:00:00+07:00"}]), encoding="utf-8")


def test_migrate_profiles(ctx, tmp_path):
    root = tmp_path / "proj"
    _legacy_profiles(root)
    env = root / ".env"
    env.write_text("ANTHROPIC_API_KEY=k\n")
    assert migrate.needed(ctx, root, env)
    lines = migrate.run(ctx, root, env)
    assert lines and not migrate.needed(ctx, root, env)
    page = ctx.repo.require_page("girls")
    assert (page.name, page.fb_page_id, page.fb_token) == ("Girls Page", "555", "abc")
    s = page.settings
    assert (s.posts_per_day, s.ai_provider, s.disclosure, s.watermark.use_logo, s.watermark.size) == (4, "grok", "", True, 15)
    assert page.style == "cute style" and page.insights == "they like beach"
    lib = ctx.library(page)
    assert [f.name for f in lib.queue()] == ["q.jpg"] and lib.logo.is_file()
    [post] = ctx.repo.posts(page.id)
    assert post.image_key == "done.jpg:123" and post.cleared_at and post.engagement == 5
    assert post.stats.top_comments == ["wow"]
    assert not (root / "profiles").exists()
    assert migrate.run(ctx, root, env) == []


def test_migrate_single_page(ctx, tmp_path):
    root = tmp_path / "proj"
    (root / "images" / "inbox").mkdir(parents=True)
    (root / "images" / "inbox" / "x.jpg").write_bytes(jpeg())
    outside = tmp_path / "mypics"
    outside.mkdir()
    env = root / ".env"
    env.write_text(f"ANTHROPIC_API_KEY=k\nFB_PAGE_ID=9\nFB_PAGE_TOKEN=t\nLOCAL_ARCHIVE_DIR={outside}\n")
    (root / "style.local.md").write_text("mine", encoding="utf-8")
    migrate.run(ctx, root, env)
    page = ctx.repo.require_page("page1")
    assert page.name == "เพจหลัก" and page.style == "mine" and page.fb_page_id == "9"
    assert page.settings.folders == {"archive": str(outside)}
    assert [f.name for f in ctx.library(page).queue()] == ["x.jpg"]
    text = env.read_text()
    assert "FB_PAGE_ID" not in text and "ANTHROPIC_API_KEY=k" in text
    assert not (root / "style.local.md").exists()


def test_migration_resumes_after_interruption(ctx, tmp_path, monkeypatch):
    root = tmp_path / "proj"
    _legacy_profiles(root)
    env = root / ".env"
    env.write_text("")
    real = migrate._import_posts
    monkeypatch.setattr(migrate, "_import_posts", lambda *a: (_ for _ in ()).throw(RuntimeError("power cut")))
    try:
        migrate.run(ctx, root, env)
    except RuntimeError:
        pass
    monkeypatch.setattr(migrate, "_import_posts", real)
    assert migrate.needed(ctx, root, env)
    migrate.run(ctx, root, env)
    assert len(ctx.repo.posts("girls")) == 1 and len(ctx.library(ctx.repo.require_page("girls")).queue()) == 1
    assert not migrate.needed(ctx, root, env)
