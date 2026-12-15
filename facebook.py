"""Facebook Graph API: ตั้งเวลาโพสต์รูป และดึงยอดไลก์ คอมเมนต์ แชร์"""

from __future__ import annotations

import os

import requests

GRAPH = f"https://graph.facebook.com/{os.getenv('FB_GRAPH_VERSION', 'v24.0')}"


def _check(r: requests.Response) -> dict:
    body = r.json()
    if r.status_code != 200 or "error" in body:
        raise RuntimeError(body.get("error", {}).get("message", r.text))
    return body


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
