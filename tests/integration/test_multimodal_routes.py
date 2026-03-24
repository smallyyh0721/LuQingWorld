"""Integration tests for multimodal chat routes."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def test_chat_image_route_accepts_upload_and_returns_response():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "test", "persona_id": "luqing"},
        )
        assert init.status_code == 200

        with patch("app.api.routes.chat.chat_service.process_user_image", new_callable=AsyncMock) as mock_process:
            from app.schemas.schemas import ChatResponse, ImageRecognitionResult

            mock_process.return_value = ChatResponse(
                content="我看到了你发的点心图片，看起来是手工甜点。",
                current_affection=30.0,
                affection_change=0.5,
                relationship_stage="Stranger",
                user_message_id=1,
                ai_message_id=2,
                recognized_image=ImageRecognitionResult(tags=["dessert", "cake"], summary="A dessert on a plate."),
            )
            response = client.post(
                "/api/v1/chat/image",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "text": "这个点心是你做的吗",
                    "image_url": "https://example.com/dessert.jpg",
                },
            )

        assert response.status_code == 200
        payload = response.json()
        assert "点心" in payload["content"]
        assert payload["recognized_image"]["summary"] == "A dessert on a plate."


def test_voice_preview_route_returns_audio_url():
    from app.main import app

    with TestClient(app) as client:
        with patch("app.api.routes.chat.tts_service.synthesize", new_callable=AsyncMock) as mock_tts:
            mock_tts.return_value = "/static/audio/test.mp3"
            response = client.post(
                "/api/v1/chat/voice-preview",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "text": "你好，今天过得怎么样？",
                },
            )
        assert response.status_code == 200
        assert response.json()["audio_url"] == "/static/audio/test.mp3"
