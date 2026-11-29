from fastapi import APIRouter, Depends

from clinic_api.config import Settings, get_settings
from clinic_api.db import get_engine
from clinic_api.seed import reset_and_seed

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/reset")
def reset(settings: Settings = Depends(get_settings)) -> dict[str, int]:
    """Reseed demo data and delete stored audio."""
    return reset_and_seed(get_engine(), settings)
