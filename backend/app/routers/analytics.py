"""Authenticated analytics integrations."""
from fastapi import APIRouter, Depends

from app.deps import get_current_user
from app.models import User
from app.powerbi import create_embed_config

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/powerbi/embed")
async def get_powerbi_embed_config(user: User = Depends(get_current_user)):
    """Return a short-lived report token scoped to the current student."""
    return await create_embed_config(user)
