from fastapi import APIRouter, Depends
from app.api.auth import current_user
from app.database.models import User
from app.schemas.task import MeOut

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeOut)
async def me(user: User = Depends(current_user)):
    return user
