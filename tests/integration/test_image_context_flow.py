from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.schemas.enums import ModerationCategory
from app.schemas.schemas import ImageRecognitionResult, ModerationResult


def test_uploaded_image_context_carries_into_followup_chat():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "test", "persona_id": "luqing"},
        )
        assert init.status_code == 200
        session_id = init.json()["id"]

        async def fake_generate(
            _self,
            _persona,
            user_message,
            _history,
            _memories=None,
            prompt_context=None,
            image_context=None,
        ):
            if "[User shared an image]" in user_message:
                return "这个小蛋糕看起来就很软。"
            if image_context and image_context.get("summary") == "A strawberry cake on a plate.":
                return "看着像偏甜口，草莓和奶油都会比较明显。"
            return "先继续聊。"

        with patch(
            "app.services.vision_service.VisionService.describe_image",
            new_callable=AsyncMock,
        ) as mock_describe, patch(
            "app.services.llm_provider.GLMProvider.generate",
            new=fake_generate,
        ), patch(
            "app.services.llm_provider.GLMProvider.classify_message",
            new_callable=AsyncMock,
        ) as mock_classify, patch(
            "app.services.llm_provider.GLMProvider.analyze_affection_change",
            new_callable=AsyncMock,
        ) as mock_affection, patch(
            "app.services.llm_provider.GLMProvider.detect_scenario",
            new_callable=AsyncMock,
        ) as mock_scenario:
            mock_describe.return_value = ImageRecognitionResult(
                tags=["cake", "strawberry"],
                summary="A strawberry cake on a plate.",
            )
            mock_classify.return_value = ModerationResult(
                category=ModerationCategory.NORMAL,
                severity="none",
                confidence=1.0,
                rationale="",
            )
            mock_affection.return_value = 0.0
            mock_scenario.return_value = None

            image_response = client.post(
                "/api/v1/chat/image",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "text": "我给你看个小蛋糕",
                    "image_url": "https://example.com/cake.jpg",
                },
            )
            assert image_response.status_code == 200

            followup = client.post(
                "/api/v1/chat",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "message": "这个是甜的吗",
                },
            )

        assert followup.status_code == 200
        payload = followup.json()
        assert "偏甜" in payload["content"]

        history = client.get(f"/api/v1/chat/history/{session_id}")
        assert history.status_code == 200
        messages = history.json()
        assert any(item["role"] == "user" and item["image_url"] for item in messages)
