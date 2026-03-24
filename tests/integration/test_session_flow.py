"""
Integration tests for session flow.
"""
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.schemas.enums import ModerationCategory
from app.schemas.schemas import ModerationResult


class TestSessionFlow:
    """Integration tests for complete session flow."""

    @pytest.fixture
    def client(self):
        """Create test client."""
        from app.main import app

        with TestClient(app) as client:
            yield client

    def test_health_check(self, client):
        """Test health endpoint."""
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["llm_provider"] == "glm"

    def test_get_personas(self, client):
        """Test getting all personas."""
        response = client.get("/api/v1/personas")
        assert response.status_code == 200
        personas = response.json()
        assert len(personas) >= 5
        persona_ids = [p["persona_id"] for p in personas]
        assert "natsuki" in persona_ids

    def test_get_single_persona(self, client):
        """Test getting a single persona."""
        response = client.get("/api/v1/personas/natsuki")
        assert response.status_code == 200
        persona = response.json()
        assert persona["persona_id"] == "natsuki"
        assert persona["name"]
        assert persona["background_story"]
        assert persona["relationship_arc"]

    def test_session_init_and_flow(self, client):
        """Test complete session flow: init -> chat -> history."""
        user_id = f"test_user_flow_{uuid4().hex[:8]}"

        init_response = client.post(
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": "natsuki"},
        )
        assert init_response.status_code == 200
        session = init_response.json()
        assert session["persona_id"] == "natsuki"
        assert session["affection"] == 30.0
        session_id = session["id"]

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_affection, \
             patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
            mock_gen.return_value = "你好，我在。"
            mock_affection.return_value = 1.0
            mock_classify.return_value = ModerationResult(
                category=ModerationCategory.NORMAL,
                severity="none",
                confidence=1.0,
                rationale="",
            )

            chat_response = client.post(
                "/api/v1/chat",
                json={"user_id": user_id, "persona_id": "natsuki", "message": "你好"},
            )

        assert chat_response.status_code == 200
        chat_data = chat_response.json()
        assert "content" in chat_data
        assert "current_affection" in chat_data

        history_response = client.get(f"/api/v1/chat/history/{session_id}")
        assert history_response.status_code == 200
        history = history_response.json()
        assert len(history) >= 2

    def test_session_not_found(self, client):
        """Test chat without active session."""
        response = client.post(
            "/api/v1/chat",
            json={
                "user_id": "nonexistent_user",
                "persona_id": "natsuki",
                "message": "Hello",
            },
        )
        assert response.status_code == 404

    def test_debug_update_session_state(self, client):
        """Test debug endpoint can override affection and relationship."""
        user_id = f"test_user_debug_{uuid4().hex[:8]}"
        init_response = client.post(
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": "natsuki"},
        )
        assert init_response.status_code == 200

        update_response = client.post(
            "/api/v1/session/debug/state",
            json={
                "user_id": user_id,
                "persona_id": "natsuki",
                "affection": 88,
                "relationship_stage": "Girlfriend",
            },
        )
        assert update_response.status_code == 200
        data = update_response.json()
        assert data["affection"] == 88
        assert data["relationship_stage"] == "Girlfriend"

    def test_debug_update_session_state_rejects_invalid_stage(self, client):
        """Test debug endpoint validates relationship stage."""
        user_id = f"test_user_debug_invalid_{uuid4().hex[:8]}"
        init_response = client.post(
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": "natsuki"},
        )
        assert init_response.status_code == 200

        bad_response = client.post(
            "/api/v1/session/debug/state",
            json={
                "user_id": user_id,
                "persona_id": "natsuki",
                "relationship_stage": "INVALID_STAGE",
            },
        )
        assert bad_response.status_code == 400
