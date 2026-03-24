"""Integration tests for test-user API guard."""

from fastapi.testclient import TestClient

from app.core.config import settings


def test_api_rejects_non_test_user_when_guard_enabled():
    from app.main import app

    original_enforce = settings.ENFORCE_TEST_USER_ONLY
    original_test_user = settings.TEST_USER_ID
    settings.ENFORCE_TEST_USER_ONLY = True
    settings.TEST_USER_ID = "test"

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/session/init",
                json={"user_id": "someone_else", "persona_id": "natsuki"},
            )
            assert response.status_code == 403
    finally:
        settings.ENFORCE_TEST_USER_ONLY = original_enforce
        settings.TEST_USER_ID = original_test_user


def test_api_allows_app_default_user_when_guard_enabled():
    from app.main import app

    original_enforce = settings.ENFORCE_TEST_USER_ONLY
    original_test_user = settings.TEST_USER_ID
    original_app_user = settings.APP_DEFAULT_USER_ID
    settings.ENFORCE_TEST_USER_ONLY = True
    settings.TEST_USER_ID = "test"
    settings.APP_DEFAULT_USER_ID = "xiaowang"

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/session/init",
                json={"user_id": "xiaowang", "persona_id": "luqing"},
            )
            assert response.status_code == 200
    finally:
        settings.ENFORCE_TEST_USER_ONLY = original_enforce
        settings.TEST_USER_ID = original_test_user
        settings.APP_DEFAULT_USER_ID = original_app_user
