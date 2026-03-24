"""Integration tests for queue-first chat APIs."""
from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.schemas.enums import ModerationCategory
from app.schemas.schemas import ModerationResult


def _wait_task_done(client: TestClient, task_id: int, timeout_seconds: float = 5.0) -> dict:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        response = client.get(f"/api/v1/chat/tasks/{task_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in {"done", "failed"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} did not finish in time")


def test_submit_queue_accepts_multiple_messages_and_completes():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "test", "persona_id": "luqing"},
        )
        assert init.status_code == 200
        session_id = init.json()["id"]

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
             patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
             patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
            mock_gen.side_effect = ["reply one", "reply two"]
            mock_aff.return_value = 1.0
            mock_scenario.return_value = None
            mock_classify.return_value = ModerationResult(
                category=ModerationCategory.NORMAL,
                severity="none",
                confidence=1.0,
                rationale="ok",
            )

            r1 = client.post(
                "/api/v1/chat/submit",
                json={"user_id": "test", "persona_id": "luqing", "message": "m1"},
            )
            r2 = client.post(
                "/api/v1/chat/submit",
                json={"user_id": "test", "persona_id": "luqing", "message": "m2"},
            )
            assert r1.status_code == 200
            assert r2.status_code == 200
            task_id_1 = r1.json()["task_id"]
            task_id_2 = r2.json()["task_id"]
            assert task_id_1 != task_id_2

            status_1 = _wait_task_done(client, task_id_1)
            status_2 = _wait_task_done(client, task_id_2)
            assert status_1["status"] == "done"
            assert status_2["status"] == "done"

        history = client.get(f"/api/v1/chat/history/{session_id}")
        assert history.status_code == 200
        entries = history.json()
        users = [m for m in entries if m["role"] == "user"]
        ais = [m for m in entries if m["role"] == "ai"]
        assert len(users) >= 2
        assert len(ais) >= 2

        stats = client.get(f"/api/v1/chat/queue/{session_id}/stats")
        assert stats.status_code == 200
        payload = stats.json()
        assert payload["session_id"] == session_id
        assert payload["done"] >= 2


def test_legacy_chat_endpoint_still_returns_chat_response():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "test", "persona_id": "luqing"},
        )
        assert init.status_code == 200

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
             patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
             patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
            mock_gen.return_value = "legacy reply"
            mock_aff.return_value = 0.5
            mock_scenario.return_value = None
            mock_classify.return_value = ModerationResult(
                category=ModerationCategory.NORMAL,
                severity="none",
                confidence=1.0,
                rationale="ok",
            )
            response = client.post(
                "/api/v1/chat",
                json={"user_id": "test", "persona_id": "luqing", "message": "hello"},
            )

        assert response.status_code == 200
        payload = response.json()
        assert payload["content"] == "legacy reply"
        assert "current_affection" in payload
