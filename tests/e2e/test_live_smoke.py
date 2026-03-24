"""
Tier-2 live smoke E2E tests.

These tests are opt-in and require:
- Running backend server on localhost:8000
- Valid external API keys (GLM, Liblib if image generation is enabled)
"""
from __future__ import annotations

import os

import httpx
import pytest


pytestmark = pytest.mark.e2e_live

BASE_URL = os.getenv("E2E_LIVE_BASE_URL", "http://localhost:8000")


def _require_live_mode():
    if os.getenv("RUN_LIVE_E2E", "0") != "1":
        pytest.skip("Set RUN_LIVE_E2E=1 to run live smoke E2E tests")


def test_live_health_smoke():
    _require_live_mode()
    response = httpx.get(f"{BASE_URL}/api/v1/health", timeout=20.0)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["llm_provider"] == "glm"


def test_live_text_roundtrip_smoke():
    _require_live_mode()

    init = httpx.post(
        f"{BASE_URL}/api/v1/session/init",
        json={"user_id": "live_smoke_user", "persona_id": "natsuki"},
        timeout=30.0,
    )
    assert init.status_code == 200

    chat = httpx.post(
        f"{BASE_URL}/api/v1/chat",
        json={
            "user_id": "live_smoke_user",
            "persona_id": "natsuki",
            "message": "你好，今天想聊聊天。",
        },
        timeout=60.0,
    )
    assert chat.status_code == 200
    body = chat.json()
    assert body["content"]
