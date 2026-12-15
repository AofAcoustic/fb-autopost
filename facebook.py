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
