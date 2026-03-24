import os

import pytest

from app.database import SessionLocal
from app.models.models import MessageModel
from app.schemas.schemas import ChatResponse


os.environ.setdefault("SCHEDULER_ENABLED", "false")


class DummyChatService:
    def __init__(self):
        self.counter = 0
        self.proactive_counter = 0

    async def process_message(self, *args, **kwargs):
        self.counter += 1
        return ChatResponse(
            content=f"Auto reply {self.counter}",
            current_affection=40 + self.counter,
            affection_change=0.5,
            relationship_stage="Friend",
            stage_changed=False,
            low_affection_streak=0,
            session_status="active",
            user_message_id=self.counter,
            ai_message_id=self.counter,
            responded_message_ids=[],
            scenario_triggered=None,
            image_url=None,
        )

    async def send_scene_photo(self, *args, **kwargs):
        self.counter += 1
        return ChatResponse(
            content="Scene photo sent",
            current_affection=40,
            affection_change=0.0,
            relationship_stage="Friend",
            stage_changed=False,
            low_affection_streak=0,
            session_status="active",
            user_message_id=None,
            ai_message_id=self.counter,
            responded_message_ids=[],
            scenario_triggered=None,
            image_url="https://example.com/photo.jpg",
        )

    async def send_proactive_story(self, *args, **kwargs):
        self.proactive_counter += 1
        return ChatResponse(
            content=f"Proactive story {self.proactive_counter}",
            current_affection=45,
            affection_change=0.0,
            relationship_stage="Friend",
            stage_changed=False,
            low_affection_streak=0,
            session_status="active",
            user_message_id=None,
            ai_message_id=100 + self.proactive_counter,
            responded_message_ids=[],
            scenario_triggered=None,
            image_url=None,
        )

    def sanitize_image_url(self, url):
        return url


def test_proactive_flow(test_client, monkeypatch):
    from app.api.routes import chat as chat_routes

    stub_service = DummyChatService()
    monkeypatch.setattr(chat_routes, "chat_service", stub_service)

    init_resp = test_client.post(
        "/api/v1/session/init",
        json={"user_id": "integration_user", "persona_id": "luqing", "user_name": "integration_user"},
    )
    assert init_resp.status_code == 200
    data = init_resp.json()
    assert data["persona_variant"] in {"hana", "mia", "natsuki", "reika", "yuki"}
    session_id = data["id"]

    for i in range(50):
        chat_resp = test_client.post(
            "/api/v1/chat",
            json={
                "user_id": "integration_user",
                "persona_id": "luqing",
                "message": f"Loop message {i}",
            },
        )
        assert chat_resp.status_code == 200
        payload = chat_resp.json()
        assert payload["current_affection"] == 40 + stub_service.counter

    proactive_resp = test_client.post(
        "/api/v1/chat/proactive",
        json={"user_id": "integration_user", "persona_id": "luqing"},
    )
    assert proactive_resp.status_code == 200

    db = SessionLocal()
    db.add(
        MessageModel(
            session_id=session_id,
            role="ai",
            content="Proactive update test",
            image_url=None,
            affection_after=45,
        )
    )
    db.commit()
    db.close()

    updates_resp = test_client.get(f"/api/v1/session/{session_id}/updates")
    assert updates_resp.status_code == 200
    updates = updates_resp.json()
    assert updates
    assert updates[0]["message_id"] is not None
