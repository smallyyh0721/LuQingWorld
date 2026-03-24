"""
Integration tests for relationship mechanics.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import SessionModel
from app.schemas.enums import ModerationCategory
from app.schemas.schemas import ModerationResult


class TestRelationshipMechanics:
    def test_low_affection_breakup(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "rel_breakup_user", "persona_id": "mia"},
            )
            assert init.status_code == 200
            session_id = init.json()["id"]

            with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
                 patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
                 patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
                 patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
                mock_gen.return_value = "..."
                mock_aff.return_value = -60.0
                mock_scenario.return_value = None
                mock_classify.return_value = ModerationResult(category=ModerationCategory.NORMAL, severity="none", confidence=1.0, rationale="")

                first = client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "rel_breakup_user",
                        "persona_id": "mia",
                        "message": "无所谓",
                    },
                )
                assert first.status_code == 200
                assert first.json()["session_status"] == "active"

                second = client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "rel_breakup_user",
                        "persona_id": "mia",
                        "message": "滚",
                    },
                )

            assert second.status_code == 200
            assert second.json()["session_status"] == "breakup"

            # Breakup should lock session from further active chatting.
            blocked = client.post(
                "/api/v1/chat",
                json={
                    "user_id": "rel_breakup_user",
                    "persona_id": "mia",
                    "message": "你还在吗",
                },
            )
            assert blocked.status_code == 404

            session_info = client.get(f"/api/v1/session/{session_id}")
            assert session_info.status_code == 200
            assert session_info.json()["status"] == "breakup"

    def test_completion_when_threshold_and_keyword_match(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "rel_complete_user", "persona_id": "natsuki"},
            )
            assert init.status_code == 200
            session_id = init.json()["id"]

            db = SessionLocal()
            try:
                session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
                assert session is not None
                session.affection = 99
                db.commit()
            finally:
                db.close()

            with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
                 patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
                 patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
                 patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
                mock_gen.return_value = "..."
                mock_aff.return_value = 1.0
                mock_scenario.return_value = None
                mock_classify.return_value = ModerationResult(category=ModerationCategory.NORMAL, severity="none", confidence=1.0, rationale="")

                complete = client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "rel_complete_user",
                        "persona_id": "natsuki",
                        "message": "Let us marry",
                    },
                )

            assert complete.status_code == 200
            assert complete.json()["session_status"] == "completed"

            blocked = client.post(
                "/api/v1/chat",
                json={
                    "user_id": "rel_complete_user",
                    "persona_id": "natsuki",
                    "message": "hi",
                },
            )
            assert blocked.status_code == 404

    def test_violation_breakup_allows_reinit(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "violation_breakup_user", "persona_id": "luqing"},
            )
            assert init.status_code == 200

            with patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify, \
                 patch("app.services.llm_provider.GLMProvider.generate_violation_response", new_callable=AsyncMock) as mock_violation:
                mock_classify.return_value = ModerationResult(
                    category=ModerationCategory.INSULT_OR_ABUSE,
                    severity="high",
                    confidence=0.98,
                    rationale="abusive insult",
                )
                mock_violation.return_value = "That was disgusting. We are done."

                response = client.post(
                    "/api/v1/chat",
                    json={"user_id": "violation_breakup_user", "persona_id": "luqing", "message": "你个废物"},
                )

            assert response.status_code == 200
            assert response.json()["session_status"] == "breakup"
            assert response.json()["moderation"]["category"] == "insult_or_abuse"

            reinit = client.post(
                "/api/v1/session/init",
                json={"user_id": "violation_breakup_user", "persona_id": "luqing"},
            )
            assert reinit.status_code == 200
            assert reinit.json()["status"] == "active"

    def test_sexual_content_allowed_when_high_intimacy(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "sexual_high_user", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            session_id = init.json()["id"]
            db = SessionLocal()
            try:
                session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
                assert session is not None
                session.affection = 75
                session.relationship_stage = "Close"
                db.commit()
            finally:
                db.close()

            with patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify, \
                 patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
                 patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
                 patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario:
                mock_classify.return_value = ModerationResult(
                    category=ModerationCategory.SEXUAL_CONTENT,
                    severity="medium",
                    confidence=0.9,
                    rationale="sexual request",
                )
                mock_gen.return_value = "Do not get too smug. I just trust you more now."
                mock_aff.return_value = 0.5
                mock_scenario.return_value = None

                response = client.post(
                    "/api/v1/chat",
                    json={"user_id": "sexual_high_user", "persona_id": "natsuki", "message": "I want something more intimate"},
                )

            assert response.status_code == 200
            assert response.json()["session_status"] == "active"

    def test_sexual_content_breaks_up_when_low_intimacy(self):
        from app.main import app

        with TestClient(app) as client:
            init = client.post(
                "/api/v1/session/init",
                json={"user_id": "sexual_low_user", "persona_id": "natsuki"},
            )
            assert init.status_code == 200

            with patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify, \
                 patch("app.services.llm_provider.GLMProvider.generate_violation_response", new_callable=AsyncMock) as mock_violation:
                mock_classify.return_value = ModerationResult(
                    category=ModerationCategory.SEXUAL_CONTENT,
                    severity="high",
                    confidence=0.95,
                    rationale="sexual content at low intimacy",
                )
                mock_violation.return_value = "That crossed the line. We are done."

                response = client.post(
                    "/api/v1/chat",
                    json={"user_id": "sexual_low_user", "persona_id": "natsuki", "message": "Send me nudes"},
                )

            assert response.status_code == 200
            assert response.json()["session_status"] == "breakup"
