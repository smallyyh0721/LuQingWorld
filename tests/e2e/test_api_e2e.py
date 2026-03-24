"""
Tier-1 deterministic E2E tests (in-process ASGI app).
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.mark.e2e
class TestAPIE2E:
    """End-to-end API tests running in-process."""

    @pytest.mark.asyncio
    async def test_health_endpoint(self, async_test_client):
        response = await async_test_client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["llm_provider"] == "glm"

    @pytest.mark.asyncio
    async def test_personas_endpoint(self, async_test_client):
        response = await async_test_client.get("/api/v1/personas")
        assert response.status_code == 200
        personas = response.json()
        assert len(personas) >= 5

    @pytest.mark.asyncio
    async def test_full_conversation_flow(self, async_test_client):
        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff:
            mock_gen.return_value = "哼，今天也算你有点眼光。"
            mock_aff.return_value = 1.5

            init_response = await async_test_client.post(
                "/api/v1/session/init",
                json={"user_id": "e2e_test_user", "persona_id": "natsuki"},
            )
            assert init_response.status_code == 200
            session = init_response.json()
            session_id = session["id"]

            for msg in ["你好", "今天天气怎么样？", "我喜欢你"]:
                chat_response = await async_test_client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "e2e_test_user",
                        "persona_id": "natsuki",
                        "message": msg,
                    },
                )
                assert chat_response.status_code == 200
                data = chat_response.json()
                assert "content" in data

            history_response = await async_test_client.get(f"/api/v1/chat/history/{session_id}")
            assert history_response.status_code == 200
            history = history_response.json()
            assert len(history) >= 6


@pytest.mark.e2e
class TestWebSocketE2E:
    """In-process websocket E2E streaming tests."""

    def test_websocket_chat_streaming(self):
        from app.main import app

        async def fake_stream(self, persona, user_message, history, memories=None):
            for part in ["你", "好", "呀"]:
                yield part

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "ws_e2e_user", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.services.llm_provider.GLMProvider.generate_stream", new=fake_stream), \
                 patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff:
                mock_aff.return_value = 0.5

                with client.websocket_connect("/ws/chat/test_session") as websocket:
                    websocket.send_json(
                        {
                            "user_id": "ws_e2e_user",
                            "persona_id": "natsuki",
                            "message": "你好",
                        }
                    )

                    chunks = []
                    final_payload = None
                    for _ in range(10):
                        payload = websocket.receive_json()
                        if payload.get("is_final"):
                            final_payload = payload
                            break
                        chunks.append(payload.get("delta", ""))

                    assert "".join(chunks) == "你好呀"
                    assert final_payload is not None
                    assert final_payload["is_final"] is True
                    assert final_payload["affection_change"] == 0.5
