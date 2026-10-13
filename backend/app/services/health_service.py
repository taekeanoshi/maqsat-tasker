"""Health tab: water by glasses and calories from meals. Everything is per user, days follow the default timezone."""
from datetime import date, datetime, timedelta
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import InvalidInput
from app.core.timeutils import get_zone, utcnow
from app.database.models import HealthSettings, Meal, WaterLog

GOALS_ML = (1500, 2000, 2500)   # the three presets of the water goal
GLASS_ML = 250                  # -> 6 / 8 / 10 glasses
MAX_GLASSES_PER_DAY = 40


def today_of(tz: str, now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(get_zone(tz)).date()


def glasses_goal(settings: HealthSettings) -> int:
    return max(1, round(settings.water_goal_ml / (settings.glass_ml or GLASS_ML)))


class HealthService:
    @staticmethod
    async def settings(session: AsyncSession, user_id) -> HealthSettings:
        row = await session.get(HealthSettings, user_id)
        if row is None:
            row = HealthSettings(user_id=user_id, water_goal_ml=2000, glass_ml=GLASS_ML)
            session.add(row)
            await session.flush()
        return row

    @classmethod
    async def set_goal(cls, session, user_id, water_goal_ml: int | None = None, kcal_goal: int | None = None,
                       clear_kcal: bool = False) -> HealthSettings:
        row = await cls.settings(session, user_id)
        if water_goal_ml is not None:
            if water_goal_ml not in GOALS_ML:
                raise InvalidInput("Цель по воде: 1,5 л, 2 л или 2,5 л.")
            row.water_goal_ml = water_goal_ml
        if clear_kcal:
            row.kcal_goal = None
        elif kcal_goal is not None:
            if not 800 <= kcal_goal <= 6000:
                raise InvalidInput("Цель по калориям должна быть от 800 до 6000.")
            row.kcal_goal = kcal_goal
        await session.flush()
        return row

    @classmethod
    async def water_ml(cls, session, user_id, day: date) -> int:
        return (await session.execute(select(func.coalesce(func.sum(WaterLog.ml), 0)).where(
            WaterLog.user_id == user_id, WaterLog.for_date == day))).scalar_one()

    @classmethod
    async def add_glass(cls, session, user_id, tz: str, delta: int = 1, now: datetime | None = None) -> int:
        """+1 adds a glass, -1 removes the latest one of today. Returns today's ml."""
        now = now or utcnow()
        day = today_of(tz, now)
        st = await cls.settings(session, user_id)
        total = await cls.water_ml(session, user_id, day)
        if delta > 0:
            if total >= MAX_GLASSES_PER_DAY * st.glass_ml:
                raise InvalidInput("Больше 40 стаканов в день — это уже перебор 🙂")
            session.add(WaterLog(user_id=user_id, ml=st.glass_ml, for_date=day, logged_at=now))
        else:
            last = (await session.execute(select(WaterLog).where(
                WaterLog.user_id == user_id, WaterLog.for_date == day)
                .order_by(WaterLog.logged_at.desc()).limit(1))).scalar_one_or_none()
            if last is not None:
                await session.delete(last)
        await session.flush()
        return await cls.water_ml(session, user_id, day)

    @classmethod
    async def water_history(cls, session, user_id, tz: str, days: int = 7, now: datetime | None = None):
        today = today_of(tz, now)
        start = today - timedelta(days=days - 1)
        rows = dict((await session.execute(
            select(WaterLog.for_date, func.sum(WaterLog.ml)).where(
                WaterLog.user_id == user_id, WaterLog.for_date >= start).group_by(WaterLog.for_date))).all())
        return [(start + timedelta(days=i), int(rows.get(start + timedelta(days=i), 0))) for i in range(days)]

    # --- meals ---------------------------------------------------------------------------------------------
    @staticmethod
    async def add_meal(session, user_id, tz: str, title: str, kcal: int, protein=None, fat=None, carbs=None,
                       source: str = "MANUAL", now: datetime | None = None) -> Meal:
        title = " ".join((title or "").split())[:120]
        if not title:
            raise InvalidInput("Напишите, что это за блюдо.")
        if not 0 < kcal <= 5000:
            raise InvalidInput("Калории должны быть от 1 до 5000.")
        now = now or utcnow()
        meal = Meal(user_id=user_id, title=title, kcal=int(kcal), protein=protein, fat=fat, carbs=carbs,
                    source=source, for_date=today_of(tz, now), eaten_at=now)
        session.add(meal)
        await session.flush()
        return meal

    @staticmethod
    async def meals(session, user_id, day: date) -> list[Meal]:
        return list((await session.execute(select(Meal).where(Meal.user_id == user_id, Meal.for_date == day)
                                           .order_by(Meal.eaten_at))).scalars())

    @staticmethod
    async def delete_meal(session, user_id, meal_id) -> None:
        res = await session.execute(delete(Meal).where(Meal.id == meal_id, Meal.user_id == user_id))
        if res.rowcount == 0:
            from app.core.errors import NotFound
            raise NotFound()

    @classmethod
    async def kcal_history(cls, session, user_id, tz: str, days: int = 7, now: datetime | None = None):
        today = today_of(tz, now)
        start = today - timedelta(days=days - 1)
        rows = dict((await session.execute(
            select(Meal.for_date, func.sum(Meal.kcal)).where(Meal.user_id == user_id, Meal.for_date >= start)
            .group_by(Meal.for_date))).all())
        return [(start + timedelta(days=i), int(rows.get(start + timedelta(days=i), 0))) for i in range(days)]
