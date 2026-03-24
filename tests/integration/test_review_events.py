"""
Integration tests for chat review events.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def test_review_events_persist_and_unanswered_query():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "review_event_user", "persona_id": "natsuki"},
        )
        assert init.status_code == 200
        session_id = init.json()["id"]

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
             patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario:
            mock_gen.return_value = "generic reply"
            mock_aff.return_value = 0.1
            mock_scenario.return_value = None

            chat = client.post(
                "/api/v1/chat",
                json={
                    "user_id": "review_event_user",
                    "persona_id": "natsuki",
                    "message": "message one",
                },
            )

        assert chat.status_code == 200
        chat_data = chat.json()
        assert isinstance(chat_data.get("user_message_id"), int)
        assert isinstance(chat_data.get("ai_message_id"), int)
        assert isinstance(chat_data.get("responded_message_ids"), list)

        write = client.post(
            "/api/v1/chat/review-events",
            json={
                "events": [
                    {
                        "session_id": session_id,
                        "persona_id": "natsuki",
                        "user_message_id": chat_data["user_message_id"],
                        "ai_message_id": chat_data["ai_message_id"],
                        "status": "unanswered",
                        "reason": "ignored",
                        "score": 0.1,
                    }
                ]
            },
        )
        assert write.status_code == 200
        assert write.json()["created"] == 1

        unanswered = client.get(f"/api/v1/chat/unanswered/{session_id}")
        assert unanswered.status_code == 200
        payload = unanswered.json()
        assert payload
        assert payload[0]["status"] == "unanswered"
        assert payload[0]["reason"] == "ignored"
        assert payload[0]["user_message_id"] == chat_data["user_message_id"]
