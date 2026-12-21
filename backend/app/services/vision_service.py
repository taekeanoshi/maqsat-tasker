"""Calories from a meal photo: Claude (cheap Haiku model) when ANTHROPIC_API_KEY is set, else the free Gemini API.
The photo is never stored."""
import base64
import json
import logging
from dataclasses import dataclass
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.database.models import AiUsage
from app.services.health_service import today_of

log = logging.getLogger(__name__)
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_IMAGE_BYTES = 3_500_000
PROMPT = (
    "Ты нутрициолог. На фото еда или напиток. Определи блюдо и оцени порцию на тарелке по размеру и объёму. "
    "Дай приблизительную калорийность всей порции в ккал и БЖУ в граммах. Название — по-русски, коротко "
    "(до 6 слов). Если на фото нет еды, поставь is_food=false и kcal=0. {hint}")
SCHEMA = {"type": "OBJECT", "properties": {
    "is_food": {"type": "BOOLEAN"}, "dish": {"type": "STRING"}, "kcal": {"type": "INTEGER"},
    "protein_g": {"type": "INTEGER"}, "fat_g": {"type": "INTEGER"}, "carbs_g": {"type": "INTEGER"}},
    "required": ["is_food", "dish", "kcal"]}


class FoodAINotConfigured(AppError):
    user_message = "Распознавание еды пока не подключено. Можно добавить блюдо вручную."


class FoodAIBusy(AppError):
    user_message = "ИИ сейчас занят или бесплатный лимит исчерпан. Попробуйте через минуту или добавьте вручную."


class FoodAIFailed(AppError):
    user_message = "Не удалось распознать фото. Попробуйте другое или добавьте блюдо вручную."


class NotFood(AppError):
    user_message = "Не вижу на фото еды 🙂 Попробуйте снять блюдо ближе и при хорошем свете."


@dataclass
class FoodEstimate:
    title: str
    kcal: int
    protein: int | None
    fat: int | None
    carbs: int | None


CLAUDE_SCHEMA = {"type": "object", "additionalProperties": False,
                 "properties": {"is_food": {"type": "boolean"}, "dish": {"type": "string"}, "kcal": {"type": "integer"},
                                "protein_g": {"type": "integer"}, "fat_g": {"type": "integer"},
                                "carbs_g": {"type": "integer"}},
                 "required": ["is_food", "dish", "kcal", "protein_g", "fat_g", "carbs_g"]}


def enabled() -> bool:
    s = get_settings()
    return bool(s.anthropic_api_key or s.gemini_api_key)


async def _analyze_claude(image: bytes, mime: str, hint_text: str, session_factory) -> FoodEstimate:
    from app.services import ai_service
    if session_factory is None:
        from app.database.session import SessionLocal as session_factory
    mime = mime if mime in ("image/jpeg", "image/png", "image/webp", "image/gif") else "image/jpeg"
    content = [{"type": "image", "source": {"type": "base64", "media_type": mime,
                                            "data": base64.b64encode(image).decode()}},
               {"type": "text", "text": PROMPT.format(hint=hint_text)}]
    try:
        resp, _ = await ai_service.create(session_factory, kind="fast", system="Отвечай только JSON по схеме.",
                                          messages=[{"role": "user", "content": content}], max_tokens=2000,
                                          output_format={"type": "json_schema", "schema": CLAUDE_SCHEMA})
    except (ai_service.AIBusy, ai_service.AIBudgetExhausted) as e:
        raise FoodAIBusy(e.user_message) from e
    except ai_service.AINotConfigured as e:
        raise FoodAINotConfigured() from e
    if resp.stop_reason == "refusal":
        raise FoodAIFailed()
    return parse_estimate(ai_service.text_of(resp))


def parse_estimate(raw: str) -> FoodEstimate:
    try:
        data = json.loads(raw)
        if not data.get("is_food", True):
            raise NotFood()
        kcal = int(data["kcal"])
        title = " ".join(str(data.get("dish") or "").split())[:120] or "Блюдо"
    except (ValueError, KeyError, TypeError) as e:
        raise FoodAIFailed() from e
    if not 1 <= kcal <= 5000:
        raise FoodAIFailed()

    def opt(k):
        v = data.get(k)
        return int(v) if isinstance(v, (int, float)) and 0 <= v < 1000 else None
    return FoodEstimate(title, kcal, opt("protein_g"), opt("fat_g"), opt("carbs_g"))


async def analyze_food(image: bytes, mime: str = "image/jpeg", hint: str = "",
                       client: httpx.AsyncClient | None = None, session_factory=None) -> FoodEstimate:
    s = get_settings()
    if not (s.anthropic_api_key or s.gemini_api_key):
        raise FoodAINotConfigured()
    if len(image) > MAX_IMAGE_BYTES:
        raise FoodAIFailed("Фото слишком большое. Пришлите фото поменьше.")
    hint_text = f"Подсказка от пользователя: {hint.strip()[:200]}." if hint.strip() else ""
    if s.anthropic_api_key:
        return await _analyze_claude(image, mime, hint_text, session_factory)
    body = {"contents": [{"parts": [{"text": PROMPT.format(hint=hint_text)},
                                    {"inline_data": {"mime_type": mime, "data": base64.b64encode(image).decode()}}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA,
                                 "temperature": 0.2}}
    own = client is None
    client = client or httpx.AsyncClient(timeout=25)
    try:
        r = await client.post(API.format(model=s.gemini_model), json=body,
                              headers={"x-goog-api-key": s.gemini_api_key})
    except httpx.HTTPError as e:
        log.warning("food AI network error: %s", type(e).__name__)
        raise FoodAIBusy() from e
    finally:
        if own:
            await client.aclose()
    if r.status_code in (429, 503):
        raise FoodAIBusy()
    if r.status_code != 200:
        log.warning("food AI HTTP %s: %s", r.status_code, r.text[:200])  # the key is in a header, never in logs
        raise FoodAIFailed()
    try:
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as e:
        raise FoodAIFailed() from e
    return parse_estimate(text)


async def take_quota(session: AsyncSession, user_id, tz: str) -> None:
    """Counts one analysis for today; raises when the daily per-user limit is reached."""
    limit = get_settings().food_ai_daily_limit
    day = today_of(tz)
    row = await session.get(AiUsage, (user_id, day))
    if row is None:
        row = AiUsage(user_id=user_id, for_date=day, n=0)
        session.add(row)
    if row.n >= limit:
        raise FoodAIBusy(f"На сегодня лимит {limit} фото исчерпан. Блюдо можно добавить вручную, "
                         "а завтра снова пользоваться ИИ.")
    row.n += 1
    await session.flush()


async def refund_quota(session: AsyncSession, user_id, tz: str) -> None:
    row = await session.get(AiUsage, (user_id, today_of(tz)))
    if row is not None and row.n > 0:
        row.n -= 1
        await session.flush()
