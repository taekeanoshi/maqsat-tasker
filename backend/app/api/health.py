"""Mini App API for the Health tab (inside "Personal"): water by glasses, meals and calories."""
import base64
import binascii
from uuid import UUID
from fastapi import APIRouter, Depends, Response
from app.api.auth import current_user, get_session
from app.core.config import get_settings
from app.core.errors import InvalidInput, NotFound
from app.database.models import User
from app.schemas.features import (DayValue, HealthOut, HealthSettingsPatch, MealCreate, MealOut, MealPatch,
                                  MealPhoto, WaterDelta)
from app.services import vision_service
from app.services.health_service import HealthService, glasses_goal, today_of

router = APIRouter(prefix="/health", tags=["health"])


def _tz() -> str:
    return get_settings().default_timezone


async def build_health(session, user_id) -> HealthOut:
    day = today_of(_tz())
    st = await HealthService.settings(session, user_id)
    ml = await HealthService.water_ml(session, user_id, day)
    meals = await HealthService.meals(session, user_id, day)
    return HealthOut(
        water_goal_ml=st.water_goal_ml, glass_ml=st.glass_ml, glasses_goal=glasses_goal(st),
        glasses_done=ml // st.glass_ml, water_ml=ml, kcal_goal=st.kcal_goal,
        kcal_today=sum(m.kcal for m in meals), protein_today=sum(m.protein or 0 for m in meals),
        fat_today=sum(m.fat or 0 for m in meals), carbs_today=sum(m.carbs or 0 for m in meals),
        meals=[MealOut.model_validate(m) for m in meals],
        water_week=[DayValue(date=d.isoformat(), value=v)
                    for d, v in await HealthService.water_history(session, user_id, _tz())],
        kcal_week=[DayValue(date=d.isoformat(), value=v)
                   for d, v in await HealthService.kcal_history(session, user_id, _tz())],
        ai_enabled=vision_service.enabled())


@router.get("", response_model=HealthOut)
async def get_health(user: User = Depends(current_user), session=Depends(get_session)):
    out = await build_health(session, user.id)
    await session.commit()  # settings row may have just been created
    return out


@router.patch("/settings", response_model=HealthOut)
async def patch_settings(body: HealthSettingsPatch, user: User = Depends(current_user),
                         session=Depends(get_session)):
    await HealthService.set_goal(session, user.id, body.water_goal_ml,
                                 body.kcal_goal or None, clear_kcal=body.kcal_goal == 0)
    out = await build_health(session, user.id)
    await session.commit()
    return out


@router.post("/water", response_model=HealthOut)
async def post_water(body: WaterDelta, user: User = Depends(current_user), session=Depends(get_session)):
    await HealthService.add_glass(session, user.id, _tz(), body.delta)
    out = await build_health(session, user.id)
    await session.commit()
    return out


@router.post("/meals", response_model=HealthOut, status_code=201)
async def add_meal(body: MealCreate, user: User = Depends(current_user), session=Depends(get_session)):
    await HealthService.add_meal(session, user.id, _tz(), body.title, body.kcal, body.protein, body.fat, body.carbs)
    out = await build_health(session, user.id)
    await session.commit()
    return out


@router.post("/meals/photo", response_model=HealthOut, status_code=201)
async def add_meal_photo(body: MealPhoto, user: User = Depends(current_user), session=Depends(get_session)):
    try:
        image = base64.b64decode(body.image_b64, validate=True)
    except (binascii.Error, ValueError):
        raise InvalidInput("Не удалось прочитать фото.")
    if not vision_service.enabled():
        raise vision_service.FoodAINotConfigured()
    await vision_service.take_quota(session, user.id, _tz())
    await session.commit()  # the attempt counts even if the slow call below fails
    try:
        est = await vision_service.analyze_food(image, body.mime, body.hint)
    except Exception:
        await vision_service.refund_quota(session, user.id, _tz())  # the user did not get a result
        await session.commit()
        raise
    await HealthService.add_meal(session, user.id, _tz(), est.title, est.kcal, est.protein, est.fat, est.carbs,
                                 source="PHOTO")
    out = await build_health(session, user.id)
    await session.commit()
    return out


@router.patch("/meals/{meal_id}", response_model=HealthOut)
async def patch_meal(meal_id: UUID, body: MealPatch, user: User = Depends(current_user),
                     session=Depends(get_session)):
    from app.database.models import Meal
    meal = await session.get(Meal, meal_id)
    if meal is None or meal.user_id != user.id:
        raise NotFound()
    if body.title is not None:
        meal.title = " ".join(body.title.split())
    if body.kcal is not None:
        meal.kcal = body.kcal
    out = await build_health(session, user.id)
    await session.commit()
    return out


@router.delete("/meals/{meal_id}", response_model=HealthOut)
async def delete_meal(meal_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    await HealthService.delete_meal(session, user.id, meal_id)
    out = await build_health(session, user.id)
    await session.commit()
    return out
