"""Command line interface: ``python -m fbautopost <command> [--page ID | --all]``.

Commands:
  pages                 list pages
  plan                  show the posting times the system would use
  schedule [--dry-run]  fill open slots with queued images
  collect               refresh likes / comments / shares
  analyze               write the audience report (insights)
  daily [--dry-run]     collect + analyze (weekly) + schedule
  clear-history         let posted images/slots be used again
  runs                  recent activity
  worker                run the background automation until stopped (Ctrl+C)
  migrate               import data from the previous version
"""
from __future__ import annotations

import argparse
import logging
import sys

from . import migrate, workflows
from .context import AppContext, build


def _pages(ctx: AppContext, a: argparse.Namespace) -> list[str]:
    ids = [p.id for p in ctx.repo.pages()]
    if a.all:
        return ids
    if a.page:
        if a.page not in ids:
            sys.exit(f"ไม่มีเพจ {a.page} (มี: {', '.join(ids) or '-'})")
        return [a.page]
    if len(ids) == 1:
        return ids
    sys.exit(f"ระบุ --page <id> หรือ --all (มี: {', '.join(ids) or '-'})")


def _print(report: workflows.Report) -> bool:
    icon = {"ok": "✅", "warning": "⚠️", "error": "❌", "skipped": "⏭️"}.get(report.status, "•")
    print(f"{icon} [{report.page_id}] {report.kind}: {report.summary}")
    for line in report.lines:
        print("   " + line.replace("\n", "\n   "))
    return report.ok


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m fbautopost", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["pages", "plan", "schedule", "collect", "analyze", "daily",
                                       "clear-history", "runs", "worker", "migrate"])
    p.add_argument("--page", help="page id (see `pages`)")
    p.add_argument("--all", action="store_true", help="every page")
    p.add_argument("--dry-run", action="store_true", help="show what would happen; post nothing")
    a = p.parse_args(argv)

    ctx = build()
    if a.command == "migrate":
        lines = migrate.run(ctx)
        print("\n".join(lines) if lines else "ไม่มีข้อมูลเดิมที่ต้องย้าย")
        return 0
    if migrate.needed(ctx):
        print("\n".join(migrate.run(ctx)))

    if a.command == "pages":
        for page in ctx.repo.pages():
            auto = "auto" if page.settings.automation.enabled else "manual"
            print(f"{page.id:20} {page.name:30} {'connected' if page.connected else 'not connected':14} {auto}")
        return 0
    if a.command == "runs":
        for r in ctx.repo.runs(a.page, limit=30):
            print(f"{r.started_at:%Y-%m-%d %H:%M} {r.page_id or '-':15} {r.kind:9} {r.status:8} {r.summary}")
        return 0
    if a.command == "worker":
        from .worker import Worker
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
        w = Worker(ctx)
        w.start()
        print("ตัวทำงานอัตโนมัติเริ่มแล้ว (Ctrl+C เพื่อหยุด)")
        try:
            while w.is_alive():
                w.join(1)
        except KeyboardInterrupt:
            w.stop()
            w.join(10)
        return 0

    ok = True
    for pid in _pages(ctx, a):
        page = ctx.repo.require_page(pid)
        if a.command == "plan":
            summary, slots, open_ = workflows.plan(ctx, page)
            print(f"## {page.name}\n{summary}\n")
            for dt, why in slots:
                mark = "ว่าง" if (dt, why) in open_ else "มีโพสต์แล้ว"
                print(f"{dt:%Y-%m-%d %H:%M}  ({why})  {mark}")
            continue
        try:
            if a.command == "schedule":
                reports = [workflows.schedule(ctx, pid, dry_run=a.dry_run, trigger="cli")]
            elif a.command == "collect":
                reports = [workflows.collect(ctx, pid, trigger="cli")]
            elif a.command == "analyze":
                reports = [workflows.analyze(ctx, pid, trigger="cli")]
            elif a.command == "daily":
                reports = workflows.daily(ctx, pid, dry_run=a.dry_run, trigger="cli")
            else:
                reports = [workflows.clear_history(ctx, pid)]
        except workflows.Busy as e:
            print(f"⏳ [{pid}] {e}")
            ok = False
            continue
        for r in reports:
            ok = _print(r) and ok
    return 0 if ok else 1
