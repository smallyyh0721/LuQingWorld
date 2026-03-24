from __future__ import annotations

import base64
import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.connectors import CanonicalOutboundMessage
from app.schemas.enums import ConnectorPlatform


def _discord_signature(secret: str, timestamp: str, body: bytes) -> str:
    content = f"{timestamp}.{body.decode('utf-8')}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), content, hashlib.sha256).hexdigest()


def _line_signature(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


class TestConnectorRoutes:
    def test_discord_webhook_accepts_valid_signature(self, monkeypatch):
        monkeypatch.setattr("app.core.config.settings.CONNECTORS_ENABLED", True)
        monkeypatch.setattr("app.core.config.settings.ENFORCE_TEST_USER_ONLY", False)
        monkeypatch.setattr("app.core.config.settings.DISCORD_SIGNING_SECRET", "discord-secret")

        outbound = CanonicalOutboundMessage(
            platform=ConnectorPlatform.DISCORD,
            local_user_id="ch_discord_abc123",
            persona_id="luqing",
            content="hello from eve",
            affection=50.0,
        )
        payload = {
            "external_user_id": "discord_user_1",
            "persona_id": "luqing",
            "message": "hi",
        }
        body = json.dumps(payload).encode("utf-8")
        ts = "1710000000"
        sig = _discord_signature("discord-secret", ts, body)

        with patch("app.api.routes.connectors.connector_service.handle_inbound", new_callable=AsyncMock) as mock_handle:
            mock_handle.return_value = outbound
            with TestClient(app) as client:
                response = client.post(
                    "/api/v1/connectors/discord/webhook",
                    data=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Signature": sig,
                        "X-Signature-Timestamp": ts,
                    },
                )

        assert response.status_code == 200
        assert response.json()["reply"]["content"] == "hello from eve"

    def test_line_webhook_accepts_valid_signature(self, monkeypatch):
        monkeypatch.setattr("app.core.config.settings.CONNECTORS_ENABLED", True)
        monkeypatch.setattr("app.core.config.settings.ENFORCE_TEST_USER_ONLY", False)
        monkeypatch.setattr("app.core.config.settings.LINE_CHANNEL_SECRET", "line-secret")

        outbound = CanonicalOutboundMessage(
            platform=ConnectorPlatform.LINE,
            local_user_id="ch_line_abc123",
            persona_id="luqing",
            content="line reply",
            affection=48.0,
        )
        payload = {
            "events": [
                {
                    "type": "message",
                    "replyToken": "token-1",
                    "source": {"userId": "line-user-1"},
                    "message": {"type": "text", "text": "hello"},
                    "persona_id": "luqing",
                }
            ]
        }
        body = json.dumps(payload).encode("utf-8")
        sig = _line_signature("line-secret", body)

        with patch("app.api.routes.connectors.connector_service.handle_inbound", new_callable=AsyncMock) as mock_handle:
            mock_handle.return_value = outbound
            with TestClient(app) as client:
                response = client.post(
                    "/api/v1/connectors/line/webhook",
                    data=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Line-Signature": sig,
                    },
                )

        assert response.status_code == 200
        assert response.json()["count"] == 1
        assert response.json()["replies"][0]["reply"]["content"] == "line reply"

    def test_connector_send_rejects_platform_mismatch(self, monkeypatch):
        monkeypatch.setattr("app.core.config.settings.CONNECTORS_ENABLED", True)
        monkeypatch.setattr("app.core.config.settings.ENFORCE_TEST_USER_ONLY", False)

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/connectors/discord/send",
                json={
                    "platform": "line",
                    "external_user_id": "x",
                    "persona_id": "luqing",
                    "message": "hello",
                },
            )

        assert response.status_code == 400
