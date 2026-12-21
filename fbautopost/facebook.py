"""Facebook Graph API client (one instance per page token)."""
from __future__ import annotations

from typing import Protocol

import requests

from .models import Stats

# Errors every request would hit the same way (token / app permission): stop the whole run.
FATAL_CODES = {10, 102, 190, 200}
NEEDED_SCOPES = {"pages_manage_posts", "pages_read_engagement"}


class FacebookError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code

    @property
    def fatal(self) -> bool:
        return self.code in FATAL_CODES


class PageClient(Protocol):
    """What the workflows need from Facebook (lets tests use a fake)."""

    def missing_scopes(self) -> set[str] | None: ...
    def schedule_photo(self, image: bytes, filename: str, caption: str, publish_at: int) -> dict: ...
    def exists(self, object_id: str) -> bool | None: ...
    def delete(self, object_id: str) -> bool: ...
    def get_stats(self, object_id: str, is_post: bool = True) -> Stats: ...


def _check(r: requests.Response) -> dict:
    try:
        body = r.json()
    except ValueError:
        raise FacebookError(r.text[:300] or f"HTTP {r.status_code}") from None
    if r.status_code != 200 or "error" in body:
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise FacebookError(err.get("message", r.text[:300]), err.get("code"))
    return body


class FacebookClient:
    def __init__(self, page_id: str, token: str, version: str = "v24.0", session: requests.Session | None = None):
        if not page_id or not token:
            raise FacebookError("เพจนี้ยังไม่ได้เชื่อม Facebook (ไม่มี Page ID หรือ token)")
        self.page_id, self.token = page_id, token
        self.graph = f"https://graph.facebook.com/{version}"
        self.http = session or requests.Session()

    def _get(self, path: str, timeout: int = 30, **params) -> requests.Response:
        return self.http.get(f"{self.graph}/{path}", params={**params, "access_token": self.token}, timeout=timeout)

    def missing_scopes(self) -> set[str] | None:
        """Permissions the token lacks (None = could not check)."""
        try:
            body = _check(self.http.get(f"{self.graph}/debug_token",
                                        params={"input_token": self.token, "access_token": self.token}, timeout=30))
        except Exception:  # noqa: BLE001
            return None
        return NEEDED_SCOPES - set(body.get("data", {}).get("scopes", []))

    def schedule_photo(self, image: bytes, filename: str, caption: str, publish_at: int) -> dict:
        """Upload a photo that Facebook publishes itself at ``publish_at`` (unix time,
        10 minutes to 30 days ahead). Returns {"id": photo_id, "post_id": ...}."""
        r = self.http.post(
            f"{self.graph}/{self.page_id}/photos",
            data={"caption": caption, "published": "false", "scheduled_publish_time": str(publish_at),
                  "access_token": self.token},
            files={"source": (filename, image)},
            timeout=120,
        )
        return _check(r)

    def exists(self, object_id: str) -> bool | None:
        """Is the post/photo still on Facebook? None = could not tell (network, token...)."""
        try:
            r = self._get(object_id, fields="id")
            body = r.json()
        except (requests.RequestException, ValueError):
            return None
        if r.status_code == 200 and "error" not in body:
            return True
        err = body.get("error", {})
        # code 100 + subcode 33 = the object no longer exists
        if err.get("code") == 100 and (err.get("error_subcode") == 33 or "does not exist" in err.get("message", "")):
            return False
        return None

    def delete(self, object_id: str) -> bool:
        """Delete a published or scheduled post/photo. Already gone counts as success."""
        r = self.http.delete(f"{self.graph}/{object_id}", params={"access_token": self.token}, timeout=30)
        try:
            _check(r)
            return True
        except FacebookError:
            if self.exists(object_id) is False:
                return True
            raise

    def get_stats(self, object_id: str, is_post: bool = True, comment_limit: int = 25) -> Stats:
        """Reactions / comments / shares and the most liked comments (shares exist on posts only)."""
        fields = ("reactions.summary(total_count).limit(0),"
                  f"comments.summary(total_count).limit({comment_limit}){{message,like_count}}")
        if is_post:
            fields += ",shares"
        body = _check(self._get(object_id, timeout=60, fields=fields))
        comments = body.get("comments", {})
        top = sorted(comments.get("data", []), key=lambda c: c.get("like_count", 0), reverse=True)
        return Stats(
            reactions=body.get("reactions", {}).get("summary", {}).get("total_count", 0),
            comments=comments.get("summary", {}).get("total_count", 0),
            shares=body.get("shares", {}).get("count", 0),
            top_comments=[c["message"] for c in top if c.get("message")][:5],
        )

    def page_name(self) -> str:
        return _check(self._get(self.page_id, fields="name"))["name"]


def long_lived_pages(app_id: str, app_secret: str, short_user_token: str, version: str = "v24.0") -> list[dict]:
    """Exchange a short-lived user token for a long-lived one and list the user's pages
    [{id, name, access_token, tasks}]. Page tokens derived this way do not expire by time."""
    graph = f"https://graph.facebook.com/{version}"
    long_token = _check(requests.get(f"{graph}/oauth/access_token", params={
        "grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
        "fb_exchange_token": short_user_token}, timeout=60))["access_token"]
    return _check(requests.get(f"{graph}/me/accounts", params={
        "fields": "id,name,access_token,tasks", "access_token": long_token, "limit": 100}, timeout=60)).get("data", [])
