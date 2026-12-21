"""Domain models shared by every layer."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Provider = Literal["claude", "grok"]
PROVIDERS: dict[str, str] = {"claude": "Claude (Anthropic)", "grok": "Grok (xAI)"}

POSITIONS = ["bottom-right", "bottom-left", "bottom-center", "top-right", "top-left", "center"]
FOLDERS = ("inbox", "archive", "rejected", "originals")


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=True)


class WatermarkSettings(_Model):
    text: str = ""
    use_logo: bool = False                 # use the page's watermark_logo.png instead of text
    position: str = "bottom-right"
    opacity: int = Field(60, ge=10, le=100)  # percent
    size: int = Field(4, ge=2, le=40)        # percent of image width

    @field_validator("position")
    @classmethod
    def _position(cls, v: str) -> str:
        return v if v in POSITIONS else "bottom-right"


class AutomationSettings(_Model):
    enabled: bool = False   # background worker schedules / collects / analyzes this page


class PageSettings(_Model):
    ai_provider: Provider = "claude"
    language: str = "English"
    disclosure: str = "#AIart #AIgenerated"
    posts_per_day: int = Field(5, ge=1, le=24)
    schedule_days: int = Field(1, ge=1, le=28)   # Facebook allows scheduling up to 30 days ahead
    watermark: WatermarkSettings = Field(default_factory=WatermarkSettings)
    automation: AutomationSettings = Field(default_factory=AutomationSettings)
    folders: dict[str, str] = Field(default_factory=dict)  # optional custom paths per folder kind

    @field_validator("folders")
    @classmethod
    def _folders(cls, v: dict[str, str]) -> dict[str, str]:
        return {k: s.strip() for k, s in v.items() if k in FOLDERS and s and s.strip()}


class Page(_Model):
    id: str
    name: str
    fb_page_id: str = ""
    fb_token: str = ""
    settings: PageSettings = Field(default_factory=PageSettings)
    style: str = ""
    insights: str = ""
    insights_at: datetime | None = None
    position: int = 0
    created_at: datetime

    @property
    def connected(self) -> bool:
        return bool(self.fb_page_id and self.fb_token)


class Stats(_Model):
    reactions: int = 0
    comments: int = 0
    shares: int = 0
    top_comments: list[str] = Field(default_factory=list)

    @property
    def engagement(self) -> int:
        return self.reactions + 2 * self.comments + 3 * self.shares


class Post(_Model):
    id: int
    page_id: str
    image_name: str
    image_key: str
    archived_as: str | None = None
    fb_photo_id: str | None = None
    fb_post_id: str | None = None
    scheduled_at: datetime
    slot_reason: str = ""
    caption: str = ""
    tags: dict = Field(default_factory=dict)
    cleared_at: datetime | None = None
    created_at: datetime
    stats: Stats | None = None
    stats_at: datetime | None = None

    @property
    def engagement(self) -> int | None:
        return self.stats.engagement if self.stats else None

    @property
    def fb_ids(self) -> list[str]:
        return list(dict.fromkeys(i for i in (self.fb_post_id, self.fb_photo_id) if i))

    @property
    def stats_object(self) -> tuple[str | None, bool]:
        """Graph object to read stats from and whether it is a post (posts expose shares)."""
        return (self.fb_post_id, True) if self.fb_post_id else (self.fb_photo_id, False)


class NewPost(_Model):
    page_id: str
    image_name: str
    image_key: str
    fb_photo_id: str | None = None
    fb_post_id: str | None = None
    scheduled_at: datetime
    slot_reason: str = ""
    caption: str = ""
    tags: dict = Field(default_factory=dict)


RunStatus = Literal["running", "ok", "warning", "error", "skipped"]


class Run(_Model):
    id: int
    page_id: str | None
    kind: str
    trigger: str
    started_at: datetime
    finished_at: datetime | None = None
    status: RunStatus = "running"
    summary: str = ""
    lines: list[str] = Field(default_factory=list)
