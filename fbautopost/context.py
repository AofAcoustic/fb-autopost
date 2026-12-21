"""Composition root: builds the objects the app needs and hands them to workflows / UI."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .ai import CaptionProvider, make_provider
from .config import Settings, get_settings
from .db import Database
from .facebook import FacebookClient, PageClient
from .imaging.filters import FilterStore
from .library import Library
from .models import Page
from .repo import Repository


@dataclass
class AppContext:
    settings: Settings
    db: Database
    repo: Repository
    filters: FilterStore
    # factories are injectable so tests can replace Facebook / AI with fakes
    fb_factory: Callable[[Page], PageClient] | None = None
    ai_factory: Callable[[str], CaptionProvider] | None = None
    _libraries: dict = field(default_factory=dict, repr=False)

    def facebook(self, page: Page) -> PageClient:
        if self.fb_factory:
            return self.fb_factory(page)
        return FacebookClient(page.fb_page_id, page.fb_token, self.settings.graph_version)

    def ai(self, provider: str) -> CaptionProvider:
        if self.ai_factory:
            return self.ai_factory(provider)
        return make_provider(provider, self.settings)

    def library(self, page: Page) -> Library:
        return Library(self.settings.paths.page_dir(page.id), page.settings.folders)

    def now(self):
        return self.repo.now()


def build(settings: Settings | None = None, **factories) -> AppContext:
    settings = settings or get_settings()
    paths = settings.paths
    db = Database(paths.db)
    return AppContext(settings=settings, db=db, repo=Repository(db, paths, settings.tz),
                      filters=FilterStore(paths.filters), **factories)
