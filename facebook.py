"""Facebook Graph API: ตั้งเวลาโพสต์รูป และดึงยอดไลก์ คอมเมนต์ แชร์"""

from __future__ import annotations

import os

import requests

GRAPH = f"https://graph.facebook.com/{os.getenv('FB_GRAPH_VERSION', 'v24.0')}"


# error ที่ทุกโพสต์จะเจอเหมือนกัน (token/สิทธิ์ของแอป) -> หยุดทั้งรอบ ไม่ต้องลองรูปต่อไป
FATAL_CODES = {10, 102, 190, 200}
NEEDED_SCOPES = {"pages_manage_posts", "pages_read_engagement"}


class FacebookError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code

    @property
    def fatal(self) -> bool:
        return self.code in FATAL_CODES


def _check(r: requests.Response) -> dict:
    try:
        body = r.json()
    except ValueError:
        raise FacebookError(r.text[:300]) from None
    if r.status_code != 200 or "error" in body:
        err = body.get("error", {})
        raise FacebookError(err.get("message", r.text), err.get("code"))
    return body


def missing_scopes() -> set[str] | None:
    """สิทธิ์ที่ token ยังไม่มี (None = เช็กไม่ได้)"""
    token = os.environ["FB_PAGE_TOKEN"]
    try:
        r = requests.get(f"{GRAPH}/debug_token",
                         params={"input_token": token, "access_token": token}, timeout=30)
        scopes = set(_check(r).get("data", {}).get("scopes", []))
    except Exception:  # noqa: BLE001
        return None
    return NEEDED_SCOPES - scopes


def schedule_photo(image: bytes, filename: str, caption: str, publish_at: int) -> dict:
    """อัปโหลดรูปและให้ Facebook โพสต์เองตามเวลา (unix time, ต้องอยู่ข้างหน้า 10 นาที - 30 วัน)"""
    r = requests.post(
        f"{GRAPH}/{os.environ['FB_PAGE_ID']}/photos",
        data={
            "caption": caption,
            "published": "false",
            "scheduled_publish_time": str(publish_at),
            "access_token": os.environ["FB_PAGE_TOKEN"],
        },
        files={"source": (filename, image)},
        timeout=120,
    )
    return _check(r)  # {"id": photo_id, "post_id": ...}


def exists(object_id: str) -> bool | None:
    """โพสต์/รูปนี้ยังอยู่บน Facebook ไหม (None = เช็กไม่ได้ เช่น เน็ตหรือ token มีปัญหา)"""
    try:
        r = requests.get(f"{GRAPH}/{object_id}", params={"fields": "id",
                         "access_token": os.environ["FB_PAGE_TOKEN"]}, timeout=30)
        body = r.json()
    except (requests.RequestException, ValueError, KeyError):
        return None
    if r.status_code == 200 and "error" not in body:
        return True
    err = body.get("error", {})
    # code 100 + subcode 33 = object ไม่มีแล้ว (ถูกลบ)
    if err.get("code") == 100 and (err.get("error_subcode") == 33 or "does not exist" in err.get("message", "")):
        return False
    return None


def delete(object_id: str) -> bool:
    """ลบโพสต์/รูปบนเพจ (รวมโพสต์ที่ตั้งเวลาไว้) คืน True ถ้าลบแล้วหรือไม่มีอยู่แล้ว"""
    r = requests.delete(f"{GRAPH}/{object_id}",
                        params={"access_token": os.environ["FB_PAGE_TOKEN"]}, timeout=30)
    try:
        _check(r)
        return True
    except FacebookError:
        if exists(object_id) is False:  # ถูกลบไปก่อนแล้ว
            return True
        raise


def get_stats(object_id: str, is_post: bool = True, comment_limit: int = 25) -> dict:
    """ยอด reaction / comment / share และข้อความคอมเมนต์ (shares มีเฉพาะ object ที่เป็นโพสต์)"""
    fields = (
        "reactions.summary(total_count).limit(0),"
        f"comments.summary(total_count).limit({comment_limit}){{message,like_count}}"
    )
    if is_post:
        fields += ",shares"
    r = requests.get(
        f"{GRAPH}/{object_id}",
        params={"fields": fields, "access_token": os.environ["FB_PAGE_TOKEN"]},
        timeout=60,
    )
    body = _check(r)
    comments = body.get("comments", {})
    return {
        "reactions": body.get("reactions", {}).get("summary", {}).get("total_count", 0),
        "comments": comments.get("summary", {}).get("total_count", 0),
        "shares": body.get("shares", {}).get("count", 0),
        "top_comments": [
            c["message"] for c in sorted(
                comments.get("data", []), key=lambda c: c.get("like_count", 0), reverse=True
            ) if c.get("message")
        ][:5],
    }


def long_lived_pages(app_id: str, app_secret: str, short_user_token: str) -> list[dict]:
    """แปลง user token อายุสั้นเป็นแบบอายุยาว แล้วคืนรายการเพจ [{id, name, access_token}]
    Page token ที่ได้จาก user token อายุยาวจะไม่หมดอายุตามเวลา"""
    r = requests.get(f"{GRAPH}/oauth/access_token", params={
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_user_token,
    }, timeout=60)
    long_token = _check(r)["access_token"]
    r = requests.get(f"{GRAPH}/me/accounts", params={
        "fields": "id,name,access_token,tasks", "access_token": long_token, "limit": 100,
    }, timeout=60)
    return _check(r).get("data", [])


def page_name(page_id: str, token: str) -> str:
    r = requests.get(f"{GRAPH}/{page_id}", params={"fields": "name", "access_token": token}, timeout=30)
    return _check(r)["name"]
