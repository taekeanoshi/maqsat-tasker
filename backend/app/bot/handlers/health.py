"""Health in the private chat: /water (glasses with buttons), /food (today's meals), a photo of a meal -> calories."""
import html
import re
import uuid
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.bot.handlers.common import app_button, args_of, handle_cb_errors, handle_errors
from app.core.config import get_settings
from app.core.errors import InvalidInput
from app.services import vision_service
from app.services.health_service import GOALS_ML, HealthService, glasses_goal, today_of

router = Router()
e = html.escape
PRIVATE_ONLY = "Здоровье работает в личном чате с ботом."


def _tz() -> str:
    return get_settings().default_timezone


def litres(ml: int) -> str:
    return f"{ml / 1000:g}".replace(".", ",") + " л"


async def render_water(session, user_id) -> tuple[str, InlineKeyboardMarkup]:
    st = await HealthService.settings(session, user_id)
    ml = await HealthService.water_ml(session, user_id, today_of(_tz()))
    goal, done = glasses_goal(st), ml // st.glass_ml
    cells = "💧" * min(done, goal) + "▫️" * max(goal - done, 0)
    extra = f" (+{done - goal} сверх цели)" if done > goal else ""
    text = (f"💧 <b>Вода сегодня</b>\n\n{cells}\n\n<b>{done} из {goal}</b> стаканов{extra}\n"
            f"{ml} мл из {st.water_goal_ml} мл")
    if done >= goal:
        text += "\n\n🎉 Норма выполнена!"
    rows = [[InlineKeyboardButton(text=f"➕ Стакан ({st.glass_ml} мл)", callback_data="wt:+"),
             InlineKeyboardButton(text="↩️ −1", callback_data="wt:-")],
            [InlineKeyboardButton(text=("✓ " if g == st.water_goal_ml else "") + litres(g),
                                  callback_data=f"wt:g:{g}") for g in GOALS_ML]]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("water"))
@handle_errors
async def water(message: Message, session, user, group):
    if group is not None:
        await message.answer(PRIVATE_ONLY)
        return
    text, markup = await render_water(session, user.id)
    await message.answer(text, reply_markup=markup, parse_mode="HTML")


@router.callback_query(F.data.startswith("wt:"))
@handle_cb_errors
async def water_cb(cb: CallbackQuery, session, user):
    action = cb.data[3:]
    if action == "+":
        await HealthService.add_glass(session, user.id, _tz(), 1)
    elif action == "-":
        await HealthService.add_glass(session, user.id, _tz(), -1)
    elif action.startswith("g:") and action[2:].isdigit():
        await HealthService.set_goal(session, user.id, int(action[2:]))
    text, markup = await render_water(session, user.id)
    await session.commit()
    try:
        await cb.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
    except Exception:
        pass  # "message is not modified" when nothing changed
    await cb.answer()


async def render_food(session, user_id) -> str:
    st = await HealthService.settings(session, user_id)
    meals = await HealthService.meals(session, user_id, today_of(_tz()))
    total = sum(m.kcal for m in meals)
    lines = ["🍽 <b>Еда сегодня</b>", ""]
    lines += [f"• {e(m.title)} — {m.kcal} ккал" for m in meals] or ["Пока ничего не записано."]
    lines += ["", f"Итого: <b>{total}</b>" + (f" из {st.kcal_goal}" if st.kcal_goal else "") + " ккал", "",
              "📸 Пришлите фото блюда — оценю калории.\n"
              "✍️ Или напишите: <code>/food борщ 320</code>"]
    return "\n".join(lines)


@router.message(Command("food"))
@handle_errors
async def food(message: Message, session, user, group):
    if group is not None:
        await message.answer(PRIVATE_ONLY)
        return
    arg = args_of(message)
    if arg:
        m = re.match(r"^(.+?)\s+(\d{1,4})\s*(?:ккал|kcal|кал)?$", arg, re.IGNORECASE)
        if not m:
            raise InvalidInput("Формат: /food борщ 320 — название и калории.")
        await HealthService.add_meal(session, user.id, _tz(), m.group(1), int(m.group(2)))
    await message.answer(await render_food(session, user.id), parse_mode="HTML",
                         reply_markup=app_button("Открыть «Здоровье»", True))


@router.message(F.photo, F.chat.type == "private")
@handle_errors
async def meal_photo(message: Message, session, user, session_factory):
    if not vision_service.enabled():
        await message.answer(vision_service.FoodAINotConfigured.user_message)
        return
    await vision_service.take_quota(session, user.id, _tz())
    await session.commit()
    wait = await message.answer("🔍 Смотрю на фото…")
    try:
        buf = await message.bot.download(message.photo[-1])
        est = await vision_service.analyze_food(buf.read(), "image/jpeg", message.caption or "",
                                                session_factory=session_factory)
    except Exception:
        await vision_service.refund_quota(session, user.id, _tz())
        await session.commit()
        try:
            await wait.delete()
        except Exception:
            pass
        raise
    meal = await HealthService.add_meal(session, user.id, _tz(), est.title, est.kcal, est.protein, est.fat,
                                        est.carbs, source="PHOTO")
    st = await HealthService.settings(session, user.id)
    total = sum(m.kcal for m in await HealthService.meals(session, user.id, today_of(_tz())))
    macros = " · ".join(f"{n} {v}" for n, v in (("Б", est.protein), ("Ж", est.fat), ("У", est.carbs))
                        if v is not None)
    text = (f"🍽 <b>{e(meal.title)}</b>\n≈ <b>{meal.kcal} ккал</b>" + (f"\n{macros} г" if macros else "") +
            f"\n\nСегодня: {total}" + (f" из {st.kcal_goal}" if st.kcal_goal else "") + " ккал\n"
            "<i>Оценка примерная: ИИ определяет порцию на глаз.</i>")
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Убрать", callback_data=f"ml:del:{meal.id}")]])
    await wait.edit_text(text, parse_mode="HTML", reply_markup=markup)


@router.callback_query(F.data.startswith("ml:del:"))
@handle_cb_errors
async def meal_delete(cb: CallbackQuery, session, user):
    await HealthService.delete_meal(session, user.id, uuid.UUID(cb.data[7:]))
    await cb.message.edit_text("🗑 Блюдо убрано из дневника.")
    await cb.answer()
