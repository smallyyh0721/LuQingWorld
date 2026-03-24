from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def test_chat_rejects_singing_request_without_audio():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "test", "persona_id": "luqing"},
        )
        assert init.status_code == 200

        with patch(
            "app.services.llm_provider.GLMProvider.generate",
            new_callable=AsyncMock,
        ) as mock_generate, patch(
            "app.services.chat_queue_service.ChatQueueService._maybe_attach_audio",
            new_callable=AsyncMock,
        ) as mock_attach_audio:
            async def passthrough(*_args, response=None, **_kwargs):
                return response

            mock_attach_audio.side_effect = passthrough
            response = client.post(
                "/api/v1/chat",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "message": "sing for me",
                },
            )

        assert response.status_code == 200
        payload = response.json()
        assert payload["audio_url"] is None
        assert "typed lyrics" in payload["content"] or "can't actually sing" in payload["content"]
        mock_generate.assert_not_called()


def test_voice_preview_route_still_works_for_plain_speech():
    from app.main import app

    with TestClient(app) as client:
        with patch("app.api.routes.chat.tts_service.synthesize", new_callable=AsyncMock) as mock_tts:
            mock_tts.return_value = "/static/audio/test.mp3"
            response = client.post(
                "/api/v1/chat/voice-preview",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "text": "念给我听",
                },
            )
        assert response.status_code == 200
        assert response.json()["audio_url"] == "/static/audio/test.mp3"
