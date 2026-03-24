"""Integration tests for empty LLM response handling."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import MessageModel, SessionModel
from app.schemas.enums import ModerationCategory
from app.schemas.schemas import ModerationResult


def test_chat_returns_502_and_does_not_persist_empty_ai_message():
    from app.main import app
    from app.services.llm_provider import LLMProviderError

    user_id = "empty_response_user"

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": "natsuki"},
        )
        assert init.status_code == 200
        session_id = init.json()["id"]

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
            mock_gen.side_effect = LLMProviderError(
                "GLM generate returned empty content after retries"
            )
            mock_classify.return_value = ModerationResult(
                category=ModerationCategory.NORMAL,
                severity="none",
                confidence=1.0,
                rationale="",
            )

            response = client.post(
                "/api/v1/chat",
                json={
                    "user_id": user_id,
                    "persona_id": "natsuki",
                    "message": "hello",
                },
            )

        assert response.status_code == 502

        db = SessionLocal()
        try:
            session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
            ai_messages = (
                db.query(MessageModel)
                .filter(MessageModel.session_id == session.id, MessageModel.role == "ai")
                .all()
            )
            assert ai_messages == []
        finally:
            db.close()
