"""AI providers: look at an image and write a caption + descriptive tags, and analyse what the
audience likes. Claude (Anthropic) and Grok (xAI, OpenAI-compatible API) are interchangeable
behind :class:`CaptionProvider`."""
from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass
from typing import Protocol

from PIL import Image
from pydantic import BaseModel, Field

from .config import ROOT, Settings
from .models import PROVIDERS, Post

DEFAULT_STYLE_FILE = ROOT / "style.md"
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
XAI_BASE_URL = "https://api.x.ai/v1"


def default_style() -> str:
    return DEFAULT_STYLE_FILE.read_text(encoding="utf-8").strip() if DEFAULT_STYLE_FILE.is_file() else ""


def image_for_model(image: bytes, max_side: int = 1568) -> tuple[str, str]:
    """Downscale to what vision models read anyway. Returns (media_type, base64)."""
    img = Image.open(io.BytesIO(image))
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    return "image/jpeg", base64.standard_b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- caption result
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



# ---------------------------------------------------------------- prompts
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


CAPTION_ASK = "เขียนแคปชันและติดแท็กให้ภาพนี้"


@dataclass
class CaptionContext:
    style: str = ""
    insights: str = ""
    language: str = "English"

    def system_prompt(self) -> str:
        return CAPTION_SYSTEM.format(
            style=self.style.strip() or default_style() or "playful, sweet, short",
            insights=self.insights.strip() or "(ยังไม่มีข้อมูล)",
            lang=self.language or "English",
        )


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


def analysis_rows(posts: list[Post]) -> str:
    rows = [{
        "posted_at": p.scheduled_at.isoformat(),
        "tags": p.tags,
        "caption": p.caption[:300],
        "reactions": p.stats.reactions,
        "comments": p.stats.comments,
        "shares": p.stats.shares,
        "engagement": p.stats.engagement,
        "top_comments": [c[:200] for c in p.stats.top_comments],
    } for p in posts if p.stats]
    return json.dumps(rows, ensure_ascii=False)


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


def parse_caption(content: str, who: str) -> CaptionResult:
    text = content.strip()
    if text.startswith("```"):  # ตัด ```json ... ``` ออก
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    try:
        return CaptionResult.model_validate_json(text[start:end + 1])
    except ValueError as e:
        raise AIError(f"{who} ตอบกลับมาในรูปแบบที่อ่านไม่ได้: {content[:200]}") from e


class CaptionProvider(Protocol):
    name: str

    def caption(self, image: bytes, ctx: CaptionContext) -> CaptionResult: ...
    def analyze(self, posts: list[Post]) -> str: ...


class AIError(RuntimeError):
    pass


class ClaudeProvider:
    name = "claude"

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise AIError("ยังไม่ได้ใส่ ANTHROPIC_API_KEY (ตั้งค่าระบบ)")
        import anthropic
        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def caption(self, image: bytes, ctx: CaptionContext) -> CaptionResult:
        anthropic = self._anthropic
        try:
            return self._caption(image, ctx, FALLBACK)
        except anthropic.BadRequestError as first:
            try:  # some accounts cannot use fallbacks yet: retry without
                return self._caption(image, ctx, {})
            except anthropic.APIStatusError as e:
                raise AIError(f"Claude error: {api_error(e)} (ครั้งแรก: {api_error(first)})") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Claude error: {api_error(e)}") from e

    def _caption(self, image: bytes, ctx: CaptionContext, extra: dict) -> CaptionResult:
        media_type, data = image_for_model(image)
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=4000,
            system=ctx.system_prompt(),
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
                {"type": "text", "text": CAPTION_ASK},
            ]}],
            output_format=CaptionResult,
            output_config={"effort": "low"},
            **extra,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise AIError(f"Claude ไม่เขียนแคปชันให้ภาพนี้ (stop_reason={response.stop_reason})")
        return response.parsed_output

    def analyze(self, posts: list[Post]) -> str:
        anthropic = self._anthropic
        kwargs = dict(model=self.model, max_tokens=32000, system=ANALYZE_SYSTEM,
                      messages=[{"role": "user", "content": analysis_rows(posts)}],
                      output_config={"effort": "high"})
        try:
            try:
                with self.client.beta.messages.stream(**kwargs, **FALLBACK) as stream:
                    response = stream.get_final_message()
            except anthropic.BadRequestError:
                with self.client.beta.messages.stream(**kwargs) as stream:
                    response = stream.get_final_message()
        except anthropic.APIStatusError as e:
            raise AIError(f"Claude error: {api_error(e)}") from e
        if response.stop_reason == "refusal":
            raise AIError("Claude ไม่วิเคราะห์ข้อมูลชุดนี้")
        return "".join(b.text for b in response.content if b.type == "text").strip()


class GrokProvider:
    name = "grok"

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise AIError("ยังไม่ได้ใส่ XAI_API_KEY (ตั้งค่าระบบ)")
        import openai
        self._openai = openai
        self.client = openai.OpenAI(api_key=api_key, base_url=XAI_BASE_URL)
        self.model = model

    def caption(self, image: bytes, ctx: CaptionContext) -> CaptionResult:
        openai = self._openai
        media_type, data = image_for_model(image)
        messages = [
            {"role": "system", "content": ctx.system_prompt()},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{data}"}},
                {"type": "text", "text": CAPTION_ASK},
            ]},
        ]
        try:
            response = self.client.chat.completions.create(
                model=self.model, messages=messages,
                response_format={"type": "json_schema", "json_schema": {
                    "name": "caption_result", "strict": True, "schema": caption_schema()}},
            )
        except openai.BadRequestError as first:
            # some models do not support response_format: ask for JSON in the prompt instead
            messages[1]["content"][1]["text"] = (
                CAPTION_ASK + "\nตอบเป็น JSON อย่างเดียวตาม schema นี้ ห้ามมีข้อความอื่น:\n"
                + json.dumps(caption_schema(), ensure_ascii=False))
            try:
                response = self.client.chat.completions.create(model=self.model, messages=messages)
            except openai.APIStatusError as e:
                raise AIError(f"Grok error: {api_error(e)} (ครั้งแรก: {api_error(first)})") from e
        except openai.APIStatusError as e:
            raise AIError(f"Grok error: {api_error(e)}") from e
        return parse_caption(response.choices[0].message.content or "", "Grok")

    def analyze(self, posts: list[Post]) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": ANALYZE_SYSTEM},
                          {"role": "user", "content": analysis_rows(posts)}],
            )
        except self._openai.APIStatusError as e:
            raise AIError(f"Grok error: {api_error(e)}") from e
        return (response.choices[0].message.content or "").strip()


def make_provider(name: str, settings: Settings) -> CaptionProvider:
    if name not in PROVIDERS:
        raise AIError(f"ไม่รู้จัก AI: {name}")
    if name == "grok":
        return GrokProvider(settings.xai_api_key, settings.grok_model)
    return ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
