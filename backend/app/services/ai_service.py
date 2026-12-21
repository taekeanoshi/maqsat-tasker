"""Claude (Anthropic API) with a monthly dollar budget.

Every call is priced from `response.usage` and added to `ai_spend` (one row per month). Model choice:
- "smart" (AI_MODEL_SMART, Sonnet) for chat requests, reports and files while the month's spend is below
  AI_BUDGET_SOFT_USD;
- "fast" (AI_MODEL_FAST, Haiku) for cheap jobs (food photos) and for everything after the soft limit;
- nothing after AI_BUDGET_HARD_USD: callers get AIBudgetExhausted and fall back to plain answers.
"""
import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from sqlalchemy import select
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutils import utcnow
from app.database.models import AiSpend

log = logging.getLogger(__name__)

# $ per 1M tokens: input, output, cache read, cache write (5 min). Unknown models are priced as Opus (safe side).
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-sonnet-5": (2.00, 10.00, 0.20, 2.50),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
}
DEFAULT_PRICE = (5.00, 25.00, 0.50, 6.25)
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AINotConfigured(AppError):
    user_message = "ИИ не подключён: администратору нужно добавить ANTHROPIC_API_KEY."


class AIBudgetExhausted(AppError):
    user_message = "Месячный бюджет ИИ исчерпан. ИИ снова заработает 1-го числа следующего месяца."


class AIBusy(AppError):
    user_message = "ИИ сейчас недоступен. Попробуйте через минуту."


@dataclass
class Spend:
    month: str
    usd: float
    calls: int


def enabled() -> bool:
    return bool(get_settings().anthropic_api_key)


def month_key(now: datetime | None = None) -> str:
    return (now or utcnow()).strftime("%Y-%m")


def price_of(model: str, usage) -> float:
    inp, out, cread, cwrite = PRICES.get(model, DEFAULT_PRICE)
    g = lambda k: getattr(usage, k, None) or 0  # noqa: E731
    return (g("input_tokens") * inp + g("output_tokens") * out + g("cache_read_input_tokens") * cread
            + g("cache_creation_input_tokens") * cwrite) / 1_000_000


async def get_spend(session_factory, now: datetime | None = None) -> Spend:
    async with session_factory() as s:
        row = await s.get(AiSpend, month_key(now))
        return Spend(month_key(now), float(row.usd) if row else 0.0, row.calls if row else 0)


async def record(session_factory, model: str, usage, now: datetime | None = None) -> float:
    """Adds the cost of one response to this month's row (own transaction: kept even if the caller fails)."""
    cost = price_of(model, usage)
    key = month_key(now)
    async with session_factory() as s:
        row = await s.get(AiSpend, key, with_for_update=True)
        if row is None:
            row = AiSpend(month=key, usd=Decimal("0"), calls=0, input_tokens=0, output_tokens=0)
            s.add(row)
        row.usd = Decimal(str(row.usd or 0)) + Decimal(f"{cost:.6f}")
        row.calls = (row.calls or 0) + 1
        row.input_tokens = (row.input_tokens or 0) + (getattr(usage, "input_tokens", 0) or 0)
        row.output_tokens = (row.output_tokens or 0) + (getattr(usage, "output_tokens", 0) or 0)
        await s.commit()
    return cost


async def pick_model(session_factory, kind: str = "smart") -> str:
    s = get_settings()
    if not s.anthropic_api_key:
        raise AINotConfigured()
    spend = (await get_spend(session_factory)).usd
    if spend >= s.ai_budget_hard_usd:
        raise AIBudgetExhausted()
    if kind == "fast" or spend >= s.ai_budget_soft_usd:
        return s.ai_model_fast
    return s.ai_model_smart


_client = None


def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.AsyncAnthropic(api_key=get_settings().anthropic_api_key, timeout=50.0, max_retries=1)
    return _client


async def create(session_factory, *, kind: str = "smart", system: str, messages: list, tools: list | None = None,
                 max_tokens: int = 8000, effort: str = "low", output_format: dict | None = None,
                 model: str | None = None):
    """One Messages API call with budget check and cost accounting. Returns (response, model_used)."""
    import anthropic
    model = model or await pick_model(session_factory, kind)
    kwargs = dict(model=model, max_tokens=max_tokens, system=system, messages=messages,
                  output_config={"effort": effort, **({"format": output_format} if output_format else {})},
                  cache_control={"type": "ephemeral"})
    if tools:
        kwargs["tools"] = tools
    if model.startswith("claude-sonnet-5-5"):  # a refusal is retried server-side on a suitable model
        kwargs.update(betas=[FALLBACK_BETA], fallbacks="default")
    try:
        resp = await client().beta.messages.create(**kwargs)
    except anthropic.RateLimitError as e:
        raise AIBusy() from e
    except anthropic.AuthenticationError as e:
        log.error("Anthropic key rejected")
        raise AINotConfigured() from e
    except anthropic.APIStatusError as e:
        log.warning("Anthropic HTTP %s: %s", e.status_code, str(e)[:200])
        raise AIBusy() from e
    except anthropic.APIConnectionError as e:
        log.warning("Anthropic connection error: %s", type(e).__name__)
        raise AIBusy() from e
    used = getattr(resp, "model", None) or model
    await record(session_factory, used, resp.usage)
    return resp, used


def text_of(resp) -> str:
    return "\n".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()


async def simple_text(session_factory, system: str, prompt: str, kind: str = "smart", max_tokens: int = 4000) -> str | None:
    """Plain question -> text. None when AI is off, over budget or failed (callers have a plain fallback)."""
    if not enabled():
        return None
    try:
        resp, _ = await create(session_factory, kind=kind, system=system,
                               messages=[{"role": "user", "content": prompt}], max_tokens=max_tokens)
    except AppError as e:
        log.info("AI skipped: %s", type(e).__name__)
        return None
    if resp.stop_reason == "refusal":
        return None
    return text_of(resp) or None


async def budget_text(session_factory) -> str:
    s = get_settings()
    sp = await get_spend(session_factory)
    mode = ("⛔ остановлен до 1-го числа" if sp.usd >= s.ai_budget_hard_usd else
            f"эконом ({s.ai_model_fast})" if sp.usd >= s.ai_budget_soft_usd else f"полный ({s.ai_model_smart})")
    return (f"🤖 Бюджет ИИ за {sp.month}\n"
            f"Потрачено: ${sp.usd:.2f} из ${s.ai_budget_hard_usd:.0f} (запросов: {sp.calls})\n"
            f"После ${s.ai_budget_soft_usd:.0f} бот переходит на дешёвую модель.\n"
            f"Режим сейчас: {mode}")
