"""
API user guard utilities.
"""
from fastapi import HTTPException

from app.core.config import settings


def enforce_test_user(user_id: str) -> None:
    """Reject requests that are not using the configured test user."""
    if not settings.ENFORCE_TEST_USER_ONLY:
        return
    allowed_users = {settings.TEST_USER_ID, settings.APP_DEFAULT_USER_ID}
    if user_id not in allowed_users:
        raise HTTPException(
            status_code=403,
            detail=f"user_id must be one of: {', '.join(sorted(allowed_users))}",
        )
