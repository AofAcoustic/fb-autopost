"""Application-wide configuration.

Two kinds of configuration exist:

* **Global settings** (this module) — shared by every page: AI API keys, model names,
  timezone, Facebook Graph version and App ID. Stored in ``.env`` at the project root.
* **Page settings** (:class:`fbautopost.models.PageSettings`) — stored per page in the database.

All files the app writes live under the data directory (``data/`` by default, override with
``FBAP_DATA_DIR``), which keeps the code checkout clean and makes backups a single folder copy.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

# Keys that may be edited from the UI. Anything else in .env is left untouched.
GLOBAL_KEYS = ("ANTHROPIC_API_KEY", "XAI_API_KEY", "CLAUDE_MODEL", "GROK_MODEL", "TIMEZONE",
               "FB_GRAPH_VERSION", "FB_APP_ID")
SECRET_KEYS = {"ANTHROPIC_API_KEY", "XAI_API_KEY"}


@dataclass(frozen=True)
class Paths:
    """Every location on disk the application uses."""

    data: Path

    @property
    def db(self) -> Path:
        return self.data / "app.db"

    @property
    def pages(self) -> Path:
        return self.data / "pages"

    @property
    def filters(self) -> Path:
        return self.data / "filters"

    @property
    def luts(self) -> Path:
        return self.filters / "luts"

    @property
    def logs(self) -> Path:
        return self.data / "logs"

    @property
    def trash(self) -> Path:
        return self.data / "trash"

    def page_dir(self, page_id: str) -> Path:
        return self.pages / page_id

    def ensure(self) -> Paths:
        for d in (self.data, self.pages, self.filters, self.luts, self.logs):
            d.mkdir(parents=True, exist_ok=True)
        return self


class Settings:
    """Global settings read from ``.env`` (environment variables take precedence)."""

    def __init__(self, env_file: Path = ENV_FILE, data_dir: Path | None = None):
        self.env_file = env_file
        self._file = {k: v or "" for k, v in dotenv_values(env_file).items()} if env_file.is_file() else {}
        self._data_dir = data_dir

    def get(self, key: str, default: str = "") -> str:
        return (os.environ.get(key) or self._file.get(key) or default).strip()

    # --- typed accessors ---
    @property
    def anthropic_api_key(self) -> str:
        return self.get("ANTHROPIC_API_KEY")

    @property
    def xai_api_key(self) -> str:
        return self.get("XAI_API_KEY")

    @property
    def claude_model(self) -> str:
        return self.get("CLAUDE_MODEL", "claude-opus-5-5")

    @property
    def grok_model(self) -> str:
        return self.get("GROK_MODEL", "grok-4")

    @property
    def graph_version(self) -> str:
        return self.get("FB_GRAPH_VERSION", "v24.0")

    @property
    def fb_app_id(self) -> str:
        return self.get("FB_APP_ID")

    @cached_property
    def tz(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.get("TIMEZONE", "Asia/Bangkok"))
        except Exception:  # noqa: BLE001 - bad value in .env should not crash the app
            return ZoneInfo("Asia/Bangkok")

    @cached_property
    def paths(self) -> Paths:
        raw = self._data_dir or Path(os.path.expanduser(self.get("FBAP_DATA_DIR") or str(ROOT / "data")))
        return Paths(raw if raw.is_absolute() else ROOT / raw).ensure()

    def has_key(self, provider: str) -> bool:
        return bool(self.anthropic_api_key if provider == "claude" else self.xai_api_key)

    def save(self, values: dict[str, str]) -> None:
        """Persist non-empty values for known keys to ``.env`` (empty = keep current value)."""
        self.env_file.touch(exist_ok=True)
        for key, value in values.items():
            if key not in GLOBAL_KEYS:
                raise KeyError(f"unknown setting {key}")
            value = (value or "").strip()
            if value:
                set_key(str(self.env_file), key, value, quote_mode="never")
                self._file[key] = value
                os.environ.pop(key, None)  # the file is now the source of truth
        self.__dict__.pop("tz", None)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(settings: Settings | None = None) -> Settings:
    """Replace the process-wide settings (tests, or after editing .env)."""
    global _settings
    _settings = settings or Settings()
    return _settings
