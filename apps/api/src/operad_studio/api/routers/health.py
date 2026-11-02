from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text

from operad_studio import __version__
from operad_studio.api.config import get_settings
from operad_studio.api.db import SessionDep
from operad_studio.api.schemas import Health

router = APIRouter(tags=["health"])


@router.get("/health", response_model=Health)
def health(session: SessionDep) -> Health:
    try:
        session.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - only exercised on a broken database
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database unavailable",
        ) from exc

    settings = get_settings()
    return Health(
        status="ok",
        env=settings.app_env,
        version=__version__,
        database="ok",
    )
