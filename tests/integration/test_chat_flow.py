"""
Integration tests for chat flow with image trigger behavior.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.schemas.enums import ModerationCategory, ScenarioType
from app.database import SessionLocal
from app.models.models import PersonaBaseImageModel
from app.schemas.schemas import ModerationResult


class TestChatFlow:
    """Integration tests for chat endpoint orchestration."""

    def test_chat_returns_image_when_scenario_triggered(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "chat_flow_user", "persona_id": "natsuki"},
            )
            assert init.status_code == 200
            session_id = init.json()["id"]

            with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
                 patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
                 patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
                 patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_gen.return_value = "那我们一起做饭吧。"
                mock_aff.return_value = 2.0
                mock_scenario.return_value = ScenarioType.COOKING
                mock_classify.return_value = ModerationResult(category=ModerationCategory.NORMAL, severity="none", confidence=1.0, rationale="")
                mock_image.return_value = "/static/images/natsuki/cooking.png"

                response = client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "chat_flow_user",
                        "persona_id": "natsuki",
                        "message": "想看你做饭",
                    },
                )

            assert response.status_code == 200
            data = response.json()
            assert data["scenario_triggered"] == "cooking"
            assert data["image_url"] == "/static/images/natsuki/cooking.png"

            history = client.get(f"/api/v1/chat/history/{session_id}")
            assert history.status_code == 200
            ai_messages = [m for m in history.json() if m["role"] == "ai"]
            assert ai_messages
            assert ai_messages[-1]["image_url"] == "/static/images/natsuki/cooking.png"

    def test_chat_triggers_selfie_image_and_persists_base_profile(self):
        from app.main import app

        db = SessionLocal()
        try:
            db.query(PersonaBaseImageModel).filter(
                PersonaBaseImageModel.persona_id == "natsuki"
            ).delete()
            db.commit()
        finally:
            db.close()

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
                 patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
                 patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
                 patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify, \
                 patch("app.api.routes.chat.chat_service.image_provider.ensure_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_gen.return_value = "selfie ready"
                mock_aff.return_value = 1.0
                mock_scenario.return_value = ScenarioType.BATHROOM_SELFIE
                mock_classify.return_value = ModerationResult(category=ModerationCategory.NORMAL, severity="none", confidence=1.0, rationale="")
                mock_base.return_value = {
                    "base_image_url": "https://img.example/base.png",
                    "source": "liblib",
                    "seed": 12345,
                }
                mock_image.return_value = "/static/images/natsuki/test_selfie.png"

                response = client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "test",
                        "persona_id": "natsuki",
                        "message": "send me a selfie",
                    },
                )

            assert response.status_code == 200
            data = response.json()
            assert data["scenario_triggered"] == "bathroom_selfie"
            assert data["image_url"] == "/static/images/natsuki/test_selfie.png"

            db = SessionLocal()
            try:
                profile = (
                    db.query(PersonaBaseImageModel)
                    .filter(PersonaBaseImageModel.persona_id == "natsuki")
                    .first()
                )
                assert profile is not None
                assert profile.base_image_url == "https://img.example/base.png"
            finally:
                db.close()

    def test_proactive_selfie_api_returns_image(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200
            session_id = init.json()["id"]

            with patch("app.api.routes.chat.chat_service.image_provider.ensure_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_base.return_value = {
                    "base_image_url": "https://img.example/base.png",
                    "source": "liblib",
                    "seed": 12345,
                }
                mock_image.return_value = "/static/images/natsuki/test_proactive_selfie.png"

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={"user_id": "test", "persona_id": "natsuki"},
                )

            assert response.status_code == 200
            data = response.json()
            assert data["scenario_triggered"] == "bathroom_selfie"
            assert data["image_url"] == "/static/images/natsuki/test_proactive_selfie.png"

            history = client.get(f"/api/v1/chat/history/{session_id}")
            assert history.status_code == 200
            ai_messages = [m for m in history.json() if m["role"] == "ai"]
            assert ai_messages
            assert ai_messages[-1]["image_url"] == "/static/images/natsuki/test_proactive_selfie.png"

    def test_proactive_scene_api_supports_travel(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200
            session_id = init.json()["id"]

            with patch("app.api.routes.chat.chat_service.image_provider.ensure_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_base.return_value = {
                    "base_image_url": "https://img.example/base.png",
                    "source": "liblib",
                    "seed": 12345,
                }
                mock_image.return_value = "/static/images/natsuki/test_travel.png"

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={"user_id": "test", "persona_id": "natsuki", "scenario": "travel"},
                )

            assert response.status_code == 200
            data = response.json()
            assert data["scenario_triggered"] == "travel"
            assert data["image_url"] == "/static/images/natsuki/test_travel.png"
            assert "travel photo" in data["content"].lower()

            history = client.get(f"/api/v1/chat/history/{session_id}")
            assert history.status_code == 200
            ai_messages = [m for m in history.json() if m["role"] == "ai"]
            assert ai_messages
            assert ai_messages[-1]["image_url"] == "/static/images/natsuki/test_travel.png"

    def test_proactive_scene_api_supports_private_photo(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.api.routes.chat.chat_service.image_provider.ensure_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_base.return_value = {
                    "base_image_url": "https://img.example/base.png",
                    "source": "liblib",
                    "seed": 12345,
                }
                mock_image.return_value = "/static/images/natsuki/test_private.png"

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={"user_id": "test", "persona_id": "natsuki", "scenario": "private_photo"},
                )

            assert response.status_code == 200
            data = response.json()
            assert data["scenario_triggered"] == "private_photo"
            assert data["image_url"] == "/static/images/natsuki/test_private.png"

    def test_proactive_scene_api_supports_r15_mode(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.api.routes.chat.chat_service.image_provider.ensure_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_base.return_value = {
                    "base_image_url": "https://img.example/base.png",
                    "source": "liblib",
                    "seed": 12345,
                }
                mock_image.return_value = {
                    "image_url": "/static/images/natsuki/test_r15.png",
                    "debug": {
                        "photo_mode": "r15",
                        "template_uuid": "r15-template",
                        "checkpoint_id": "r15-ckpt",
                    },
                }

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={
                        "user_id": "test",
                        "persona_id": "natsuki",
                        "scenario": "private_photo",
                        "photo_mode": "r15",
                    },
                )

            assert response.status_code == 200
            data = response.json()
            assert data["scenario_triggered"] == "private_photo"
            assert data["image_url"] == "/static/images/natsuki/test_r15.png"
            assert data["image_debug"]["photo_mode"] == "r15"

    def test_proactive_scene_api_falls_back_to_base_profile_image(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.api.routes.chat.chat_service._ensure_persona_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                mock_base.return_value = {
                    "base_image_url": "/static/images/natsuki/base.png",
                    "source": "static",
                    "seed": 12345,
                }
                mock_image.return_value = {
                    "image_url": None,
                    "debug": {"provider": "liblib", "photo_mode": "r15"},
                }

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={
                        "user_id": "test",
                        "persona_id": "natsuki",
                        "scenario": "private_photo",
                        "photo_mode": "r15",
                    },
                )

            assert response.status_code == 200
            data = response.json()
            assert data["image_url"] == "/static/images/natsuki/base.png"
            assert data["image_debug"]["fallback_image"] == "base_profile"

    def test_proactive_scene_api_falls_back_to_base_profile_after_provider_error(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.api.routes.chat.chat_service._ensure_persona_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                from app.services.image_provider import ImageProviderError

                mock_base.return_value = {
                    "base_image_url": "https://cdn.example.com/natsuki-base.png",
                    "source": "liblib",
                    "seed": 12345,
                }
                mock_image.side_effect = ImageProviderError(
                    "Liblib submit failed (code=100052): 提示词中包含敏感内容，请修改"
                )

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={
                        "user_id": "test",
                        "persona_id": "natsuki",
                        "scenario": "private_photo",
                        "photo_mode": "r15",
                    },
                )

            assert response.status_code == 200
            data = response.json()
            assert data["image_url"] == "https://cdn.example.com/natsuki-base.png"
            assert data["image_debug"]["fallback_image"] == "base_profile_after_error"
            assert data["image_debug"]["liblib_code"] == "100052"
            assert data["image_debug"]["liblib_msg"] == "提示词中包含敏感内容，请修改"

    def test_proactive_scene_api_returns_502_with_upstream_code_when_no_fallback_image(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "test", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.api.routes.chat.chat_service._ensure_persona_base_profile", new_callable=AsyncMock) as mock_base, \
                 patch("app.api.routes.chat.chat_service.image_provider.get_image", new_callable=AsyncMock) as mock_image:
                from app.services.image_provider import ImageProviderError

                mock_base.return_value = {
                    "base_image_url": None,
                    "source": "none",
                    "seed": None,
                }
                mock_image.side_effect = ImageProviderError(
                    "Liblib submit failed (code=100052): 提示词中包含敏感内容，请修改"
                )

                response = client.post(
                    "/api/v1/chat/selfie",
                    json={
                        "user_id": "test",
                        "persona_id": "natsuki",
                        "scenario": "private_photo",
                        "photo_mode": "r15",
                    },
                )

            assert response.status_code == 502
            payload = response.json()
            assert "code=100052" in payload["detail"]
            assert "提示词中包含敏感内容" in payload["detail"]
