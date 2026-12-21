"""Background automation for pages with automation enabled.

Runs inside the UI process (started once per process) or standalone with
``python -m fbautopost worker``. A lease in the database guarantees only one worker is active
even if several are started; per-page locks keep it from colliding with manual runs.

Cadence per page:
* schedule — every hour (only open slots cost AI calls, so this is cheap when nothing to do)
* collect  — every 6 hours (also forgets posts deleted on Facebook)
* analyze  — weekly once there are enough measured posts
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import timedelta

from . import workflows
from .context import AppContext

log = logging.getLogger("fbautopost.worker")

TICK_S = 60
LEASE = "worker"
LEASE_TTL_S = 150   # short, so a restarted app takes over within ~2 minutes
EVERY = {"collect": timedelta(hours=6), "schedule": timedelta(hours=1)}
RETRY_AFTER_ERROR = timedelta(minutes=30)


def due(ctx: AppContext, page_id: str, kind: str) -> bool:
    last = ctx.repo.last_run(page_id, kind)
    if last is None:
        return True
    gap = RETRY_AFTER_ERROR if last.status == "error" else EVERY[kind]
    return ctx.now() - last.started_at >= min(gap, EVERY[kind])


def tick(ctx: AppContext, renew: Callable[[], bool] = lambda: True) -> list[workflows.Report]:
    """One pass over every automated page. Returns the reports of what ran.
    ``renew`` keeps the worker lease alive between pages; False = another worker took over."""
    reports: list[workflows.Report] = []
    for page in ctx.repo.pages():
        if not renew():
            break
        if not page.settings.automation.enabled or not page.connected:
            continue
        try:
            if due(ctx, page.id, "collect"):
                reports.append(workflows.collect(ctx, page.id, trigger="auto"))
                page = ctx.repo.require_page(page.id)
                if (workflows.analysis_due(ctx, page)
                        and len(workflows.measured(ctx, page)) >= workflows.MIN_POSTS_TO_ANALYZE
                        and (ctx.repo.last_run(page.id, "analyze") is None
                             or ctx.now() - ctx.repo.last_run(page.id, "analyze").started_at >= timedelta(days=1))):
                    reports.append(workflows.analyze(ctx, page.id, trigger="auto"))
            if due(ctx, page.id, "schedule"):
                reports.append(workflows.schedule(ctx, page.id, trigger="auto"))
        except workflows.Busy:
            continue  # a manual run is in progress; try next tick
        except Exception:  # noqa: BLE001 - one page must never stop the others
            log.exception("worker failed on page %s", page.id)
    return reports


class Worker(threading.Thread):
    def __init__(self, ctx: AppContext, tick_s: int = TICK_S):
        super().__init__(name="fbautopost-worker", daemon=True)
        self.ctx, self.tick_s = ctx, tick_s
        self._quit = threading.Event()
        self.last_tick: float | None = None
        self.active = False   # holds the lease (another process may be the active worker)

    def stop(self) -> None:
        self._quit.set()

    def _renew(self) -> bool:
        self.active = self.ctx.repo.acquire(LEASE, workflows.OWNER, LEASE_TTL_S)
        return self.active

    def run(self) -> None:
        self.ctx.repo.fail_stale_runs()
        while not self._quit.is_set():
            try:
                if self._renew():
                    self.ctx.repo.set_meta("worker_heartbeat", str(int(time.time())))
                    tick(self.ctx, self._renew)
                    self.ctx.repo.prune_runs()
                self.last_tick = time.time()
            except Exception:  # noqa: BLE001
                log.exception("worker tick failed")
            self._quit.wait(self.tick_s)
        if self.active:
            self.ctx.repo.release(LEASE, workflows.OWNER)


def heartbeat_age(ctx: AppContext) -> float | None:
    """Seconds since any worker last ran (None = never)."""
    ts = ctx.repo.get_meta("worker_heartbeat")
    return time.time() - int(ts) if ts else None
