from fastapi import APIRouter, HTTPException, Request, status

from operad_studio.api.schemas import RuntimeSettings
from operad_studio.api.settings_store import SettingsStore

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=RuntimeSettings)
def get_runtime_settings(request: Request) -> RuntimeSettings:
    store: SettingsStore = request.app.state.settings_store
    return store.load()


@router.put("/settings", response_model=RuntimeSettings)
def update_runtime_settings(
    settings: RuntimeSettings,
    request: Request,
) -> RuntimeSettings:
    store: SettingsStore = request.app.state.settings_store
    try:
        store.save(settings)
    except OSError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save settings. Check that the app config directory is writable.",
        ) from error
    return settings
