"""AI (Claude หรือ Grok): ดูรูปแล้วเขียนแคปชัน + ติดแท็ก และวิเคราะห์ว่าคนดูชอบอะไร

เลือกเจ้าด้วย AI_PROVIDER=claude|grok ใน .env"""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path

import anthropic
from PIL import Image
from pydantic import BaseModel, Field

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
ROOT = Path(__file__).parent
STYLE_PATH = ROOT / "style.md"              # สไตล์เริ่มต้น (มากับโค้ด)
STYLE_LOCAL_PATH = ROOT / "style.local.md"  # สไตล์ที่ผู้ใช้แก้เอง (แบบเพจเดียว) ใช้ก่อนถ้ามี


def style_path() -> Path:
    """ไฟล์สไตล์ของเพจที่เลือกอยู่ (โปรไฟล์) หรือ style.local.md แบบเดิม"""
    p = os.getenv("STYLE_FILE")
    return Path(p) if p else STYLE_LOCAL_PATH


def insights_path() -> Path:
    return Path(os.getenv("INSIGHTS_FILE") or "insights.md")
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

XAI_BASE_URL = "https://api.x.ai/v1"
PROVIDERS = {"claude": "Claude (Anthropic)", "grok": "Grok (xAI)"}

_client: anthropic.Anthropic | None = None


def provider() -> str:
    p = os.getenv("AI_PROVIDER", "claude").strip().lower()
    return p if p in PROVIDERS else "claude"


def grok_model() -> str:
    return os.getenv("GROK_MODEL", "grok-4").strip()


def grok_client():
    from openai import OpenAI
    return OpenAI(api_key=os.environ["XAI_API_KEY"], base_url=XAI_BASE_URL)


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def image_for_claude(image: bytes, max_side: int = 1568) -> tuple[str, str]:
    """ย่อรูปให้พอดีกับที่ Claude อ่าน แล้วคืน (media_type, base64)"""
    img = Image.open(io.BytesIO(image))
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    return "image/jpeg", base64.standard_b64encode(buf.getvalue()).decode()


# ---------- แคปชัน + แท็ก ----------
class ImageTags(BaseModel):
    outfit: str = Field(description="ชุด/สไตล์การแต่งกาย สั้นๆ เช่น ชุดว่ายน้ำ, เดรสสั้น, ชุดทำงาน")
    setting: str = Field(description="ฉาก/สถานที่ เช่น ชายหาด, คาเฟ่, ห้องนอน, สตูดิโอ")
    mood: str = Field(description="อารมณ์ของภาพ เช่น สดใส, ยั่วนิดๆ, ลุคคูล, น่ารัก")
    shot: str = Field(description="มุมกล้อง/ระยะ เช่น ครึ่งตัว, เต็มตัว, ใกล้หน้า, เซลฟี่")
    hair: str = Field(description="ทรงผม/สีผม")
    colors: str = Field(description="โทนสีหลักของภาพ")
    look: str = Field(description="ลุคโดยรวม เช่น สาวไทย, สาวเกาหลี, ลุคฝรั่ง, ลุคคุณหนู")


class CaptionResult(BaseModel):
    skip: bool = Field(description="true ถ้าภาพนี้ห้ามโพสต์ตามกฎด้านล่าง")
    skip_reason: str = Field(description="เหตุผลที่ห้ามโพสต์ สั้นๆ (ว่างถ้าโพสต์ได้)")
    caption: str = Field(description="ข้อความโพสต์ที่พร้อมโพสต์ ไม่รวมแฮชแท็กบอกว่าเป็น AI (ว่างถ้า skip)")
    tags: ImageTags


CAPTION_SYSTEM = """คุณเป็นแอดมินเพจ Facebook ที่ลงภาพสาวสวยซึ่งสร้างด้วย AI แนวเซ็กซี่นิดๆ
ดูภาพแล้วเขียนแคปชันที่เข้ากับภาพ และติดแท็กลักษณะของภาพไว้ใช้วิเคราะห์ภายหลัง

<style_guide>
{style}
</style_guide>

<what_audience_likes>
{insights}
</what_audience_likes>

กฎที่ต้องทำตามเสมอ (กฎของ Facebook — ถ้าผิด เพจโดนลดการมองเห็นหรือโดนแบน):
- เซ็กซี่ได้แค่ระดับขี้เล่น หยอดเบาๆ ห้ามมีคำลามก ห้ามสื่อถึงเพศสัมพันธ์ ห้ามชวนทักไปคุยเรื่องทางเพศหรือขายเนื้อหา
- ห้าม engagement bait เช่น "like if...", "share this", "type 1 if..." (Facebook ลดการมองเห็นโพสต์แบบนี้)
- ห้ามปิดท้ายด้วยคำถาม ถ้า style guide ไม่ได้สั่งให้มี
- ห้ามอ้างว่าเป็นคนจริง ห้ามใส่ชื่อ อายุ หรือที่อยู่ของ "นางแบบ"
- แคปชันและแฮชแท็กต้องเป็นภาษา {lang} เท่านั้น (แท็กลักษณะภาพ tags เขียนเป็นภาษาไทยได้)

ภาพที่ห้ามโพสต์ (ให้ skip = true และบอกเหตุผล ไม่ต้องเขียนแคปชัน):
- คนในภาพดูอาจอายุต่ำกว่า 18 ปี หรือมีบริบทนักเรียน/เด็ก เช่น ชุดนักเรียน ห้องเรียน กระเป๋านักเรียน ของเล่นเด็ก
- เปลือย เห็นหัวนม อวัยวะเพศ หรือก้น หรือท่าทางที่สื่อถึงเพศสัมพันธ์
- หน้าเหมือนคนดังหรือคนจริงที่รู้จัก
ถ้าโพสต์ได้ ให้ skip = false และ skip_reason เป็นข้อความว่าง
ห้ามเขียนแคปชันที่ชวนให้นึกถึงนักเรียน เด็ก หรือวัยเรียน แม้ภาพจะโพสต์ได้"""


CAPTION_ASK = "เขียนแคปชันและติดแท็กให้ภาพนี้"


def caption_system() -> str:
    return CAPTION_SYSTEM.format(
        style=_read(style_path()) or _read(STYLE_PATH) or "playful, sweet, short",
        insights=_read(insights_path()) or "(ยังไม่มีข้อมูล)",
        lang=os.getenv("POST_LANGUAGE", "English"),
    )


def caption_image(image: bytes, use: str | None = None) -> CaptionResult:
    """use: "claude" หรือ "grok" (ไม่ใส่ = ตาม AI_PROVIDER)"""
    return (_grok_caption if (use or provider()) == "grok" else _claude_caption)(image)


def api_error(e: Exception) -> str:
    """ข้อความ error ที่บอกสาเหตุจากเซิร์ฟเวอร์ (SDK บางรุ่นตัด body ทิ้ง)"""
    resp = getattr(e, "response", None)
    body = ""
    if resp is not None:
        try:
            body = resp.text
        except Exception:  # noqa: BLE001
            body = ""
    msg = str(e)
    return f"{msg} — {body[:600]}" if body and body[:50] not in msg else msg


def caption_schema() -> dict:
    """JSON schema แบบแบน (ไม่มี $ref) ใช้ได้กับ API ส่วนใหญ่"""
    def obj(model) -> dict:
        props = {}
        for name, field in model.model_fields.items():
            if isinstance(field.annotation, type) and issubclass(field.annotation, BaseModel):
                props[name] = obj(field.annotation)
            elif field.annotation is bool:
                props[name] = {"type": "boolean", "description": field.description or name}
            else:
                props[name] = {"type": "string", "description": field.description or name}
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    return obj(CaptionResult)


def _parse_caption(content: str, who: str) -> CaptionResult:
    text = content.strip()
    if text.startswith("```"):  # ตัด ```json ... ``` ออก
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    try:
        return CaptionResult.model_validate_json(text[start:end + 1])
    except ValueError as e:
        raise RuntimeError(f"{who} ตอบกลับมาในรูปแบบที่อ่านไม่ได้: {content[:200]}") from e


def _grok_caption(image: bytes) -> CaptionResult:
    import openai

    media_type, data = image_for_claude(image)
    messages = [
        {"role": "system", "content": caption_system()},
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{data}"}},
            {"type": "text", "text": CAPTION_ASK},
        ]},
    ]
    try:
        response = grok_client().chat.completions.create(
            model=grok_model(),
            messages=messages,
            response_format={"type": "json_schema", "json_schema": {
                "name": "caption_result", "strict": True, "schema": caption_schema()}},
        )
    except openai.BadRequestError as first:
        # บางรุ่นไม่รองรับ response_format -> ขอ JSON ผ่านคำสั่งแทน
        messages[1]["content"][1]["text"] = (
            CAPTION_ASK + "\nตอบเป็น JSON อย่างเดียวตาม schema นี้ ห้ามมีข้อความอื่น:\n"
            + json.dumps(caption_schema(), ensure_ascii=False))
        try:
            response = grok_client().chat.completions.create(model=grok_model(), messages=messages)
        except openai.APIStatusError as e:
            raise RuntimeError(f"Grok error: {api_error(e)} (ครั้งแรก: {api_error(first)})") from e
    except openai.APIStatusError as e:
        raise RuntimeError(f"Grok error: {api_error(e)}") from e
    return _parse_caption(response.choices[0].message.content or "", "Grok")


def _claude_caption(image: bytes) -> CaptionResult:
    try:
        return _claude_caption_call(image, FALLBACK)
    except anthropic.BadRequestError as first:
        try:  # บางบัญชียังใช้ fallbacks ไม่ได้ -> ลองใหม่แบบไม่มี
            return _claude_caption_call(image, {})
        except anthropic.APIStatusError as e:
            raise RuntimeError(f"Claude error: {api_error(e)} (ครั้งแรก: {api_error(first)})") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude error: {api_error(e)}") from e


def _claude_caption_call(image: bytes, extra: dict) -> CaptionResult:
    media_type, data = image_for_claude(image)
    system = caption_system()
    response = client().beta.messages.parse(
        model=MODEL,
        max_tokens=4000,
        system=system,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
                {"type": "text", "text": CAPTION_ASK},
            ],
        }],
        output_format=CaptionResult,
        output_config={"effort": "low"},
        **extra,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError(f"Claude ไม่เขียนแคปชันให้ภาพนี้ (stop_reason={response.stop_reason})")
    return response.parsed_output


# ---------- วิเคราะห์ความชอบของคนดู ----------
ANALYZE_SYSTEM = """คุณเป็นนักวิเคราะห์โซเชียลมีเดียของเพจ Facebook ที่ลงภาพสาวสวยจาก AI แนวเซ็กซี่นิดๆ
คุณจะได้ข้อมูลโพสต์ที่ผ่านมา: เวลาโพสต์ แท็กลักษณะภาพ แคปชัน ยอด reaction คอมเมนต์ แชร์ และคอมเมนต์เด่น
engagement = reactions + 2×comments + 3×shares

เขียนรายงานภาษาไทยเป็น Markdown สั้น กระชับ อิงตัวเลขจริง มีหัวข้อดังนี้:
## สรุปสั้น
## ภาพแบบไหนได้ผลดี / ไม่ดี  (ชุด ฉาก อารมณ์ มุมกล้อง ลุค สี — บอกค่าเฉลี่ย engagement และจำนวนโพสต์ที่ใช้เทียบ)
## คนดูพูดถึงอะไรในคอมเมนต์
## แคปชันแบบไหนได้คอมเมนต์เยอะ
## ไอเดียภาพที่ควรสร้างรอบถัดไป  (5-8 ไอเดีย บอกชุด ฉาก มุมกล้อง อารมณ์)
## ข้อควรระวัง

กฎ:
- ถ้าข้อมูลกลุ่มไหนน้อยกว่า 3 โพสต์ ให้บอกว่ายังสรุปไม่ได้ อย่าฟันธง
- ไอเดียภาพต้องอยู่ในกฎของ Facebook: ไม่โป๊ ไม่เปลือย ไม่สื่อเพศ ตัวละครต้องเป็นผู้ใหญ่ชัดเจน และไม่เลียนแบบคนจริง
- ไม่ต้องวิเคราะห์ช่วงเวลาโพสต์ (ระบบคำนวณแยกแล้ว)"""


def analyze(records: list[dict], use: str | None = None) -> str:
    rows = [{
        "posted_at": r["publish_at_local"],
        "tags": r.get("tags"),
        "caption": r.get("caption", "")[:300],
        "reactions": r["stats"]["reactions"],
        "comments": r["stats"]["comments"],
        "shares": r["stats"]["shares"],
        "engagement": r["engagement"],
        "top_comments": [c[:200] for c in r["stats"].get("top_comments", [])],
    } for r in records]
    payload = json.dumps(rows, ensure_ascii=False)
    if (use or provider()) == "grok":
        response = grok_client().chat.completions.create(
            model=grok_model(),
            messages=[{"role": "system", "content": ANALYZE_SYSTEM},
                      {"role": "user", "content": payload}],
        )
        return (response.choices[0].message.content or "").strip()
    with client().beta.messages.stream(
        model=MODEL,
        max_tokens=32000,
        system=ANALYZE_SYSTEM,
        messages=[{"role": "user", "content": payload}],
        output_config={"effort": "high"},
        **FALLBACK,
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude ไม่วิเคราะห์ข้อมูลชุดนี้")
    return "".join(b.text for b in response.content if b.type == "text").strip()
