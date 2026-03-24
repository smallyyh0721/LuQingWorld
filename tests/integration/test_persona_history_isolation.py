"""
Integration tests for persona-specific history isolation.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def test_history_isolation_between_personas():
    from app.main import app

    user_id = "history_isolation_user"

    with TestClient(app) as client:
        init_n = client.post(
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": "natsuki"},
        )
        assert init_n.status_code == 200
        natsuki_session = init_n.json()["id"]

        init_h = client.post(
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": "hana"},
        )
        assert init_h.status_code == 200
        hana_session = init_h.json()["id"]

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff:
            mock_gen.side_effect = [
                "Natsuki reply 1",
                "Hana reply 1",
            ]
            mock_aff.return_value = 1.0

            send_n = client.post(
                "/api/v1/chat",
                json={"user_id": user_id, "persona_id": "natsuki", "message": "n-msg"},
            )
            assert send_n.status_code == 200

            send_h = client.post(
                "/api/v1/chat",
                json={"user_id": user_id, "persona_id": "hana", "message": "h-msg"},
            )
            assert send_h.status_code == 200

        hist_n = client.get(f"/api/v1/chat/history/{natsuki_session}")
        hist_h = client.get(f"/api/v1/chat/history/{hana_session}")

        assert hist_n.status_code == 200
        assert hist_h.status_code == 200

        n_text = " | ".join(item["content"] for item in hist_n.json())
        h_text = " | ".join(item["content"] for item in hist_h.json())

        assert "n-msg" in n_text
        assert "Natsuki reply 1" in n_text
        assert "h-msg" not in n_text
        assert "Hana reply 1" not in n_text

        assert "h-msg" in h_text
        assert "Hana reply 1" in h_text
        assert "n-msg" not in h_text
        assert "Natsuki reply 1" not in h_text
