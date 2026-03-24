"""Configuration endpoints shared with the web client."""
from fastapi import APIRouter

from app.core.config import settings
from app.schemas.schemas import ConfigResponse

router = APIRouter()


@router.get("", response_model=ConfigResponse)
async def get_app_config() -> ConfigResponse:
    """Expose a few runtime flags the client cares about."""
    return ConfigResponse(
        app_env=settings.APP_ENV,
        app_default_user_id=settings.APP_DEFAULT_USER_ID,
        enforce_test_user_only=settings.ENFORCE_TEST_USER_ONLY,
        test_user_id=settings.TEST_USER_ID,
    )
