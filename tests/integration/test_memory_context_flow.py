from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import MessageModel, SessionModel
from app.schemas.enums import ModerationCategory
from app.schemas.schemas import ModerationResult


def test_memory_consolidation_endpoint_and_prompt_retrieval():
    from app.main import app

    with TestClient(app) as client:
        init = client.post(
            "/api/v1/session/init",
            json={"user_id": "test", "persona_id": "luqing"},
        )
        assert init.status_code == 200

        db = SessionLocal()
        try:
            session = (
                db.query(SessionModel)
                .filter(
                    SessionModel.user_id == "test",
                    SessionModel.persona_id == "luqing",
                )
                .order_by(SessionModel.id.desc())
                .first()
            )
            assert session is not None
            for idx in range(12):
                role = "user" if idx % 2 == 0 else "ai"
                content = "我叫小明，我住在静安区，最近一直在加班。" if idx == 0 else f"历史消息 {idx}"
                db.add(
                    MessageModel(
                        session_id=session.id,
                        role=role,
                        content=content,
                    )
                )
            session.memory_dirty = 1
            db.commit()
        finally:
            db.close()

        with patch(
            "app.services.llm_engine.LLMEngine.consolidate_memory_window",
            new_callable=AsyncMock,
        ) as mock_consolidate:
            mock_consolidate.return_value = {
                "summary": "最近用户提到自己住在静安区，工作状态偏忙，连续加班让整段对话更需要被理解和安抚。",
                "facts": [
                    {"key": "user.profile.name", "content": "名字是小明", "importance": 0.9},
                    {"key": "user.profile.location", "content": "住在静安区", "importance": 0.8},
                ],
                "trigger_tags": ["静安区", "加班", "下班晚"],
                "reflective_summary": "",
            }
            consolidate = client.post(
                "/api/v1/memories/consolidate",
                json={"user_id": "test", "persona_id": "luqing", "force": True},
            )

        assert consolidate.status_code == 200
        payload = consolidate.json()
        assert payload["status"] == "ok"
        assert payload["semantic_count"] == 2
        assert payload["episodic_created"] == 1

        memories = client.get("/api/v1/memories/test/luqing")
        assert memories.status_code == 200
        items = memories.json()
        assert any(item["memory_key"] == "user.profile.location" for item in items)

        with patch("app.services.llm_provider.GLMProvider.generate", new_callable=AsyncMock) as mock_gen, \
             patch("app.services.llm_provider.GLMProvider.analyze_affection_change", new_callable=AsyncMock) as mock_aff, \
             patch("app.services.llm_provider.GLMProvider.detect_scenario", new_callable=AsyncMock) as mock_scenario, \
             patch("app.services.llm_provider.GLMProvider.classify_message", new_callable=AsyncMock) as mock_classify:
            mock_gen.return_value = "我知道，你最近真的挺累的。"
            mock_aff.return_value = 0.0
            mock_scenario.return_value = None
            mock_classify.return_value = ModerationResult(
                category=ModerationCategory.NORMAL,
                severity="none",
                confidence=1.0,
                rationale="",
            )

            response = client.post(
                "/api/v1/chat",
                json={
                    "user_id": "test",
                    "persona_id": "luqing",
                    "message": "静安区加班真的好累",
                },
            )

        assert response.status_code == 200
        args = mock_gen.await_args.args
        kwargs = mock_gen.await_args.kwargs
        memory_arg = next(
            (
                value
                for value in args
                if isinstance(value, list) and value and all(isinstance(item, str) for item in value)
            ),
            [],
        )
        prompt_context = next((value for value in args if isinstance(value, dict) and "post_history_instruction" in value), {})
        assert any("静安区" in item for item in memory_arg)
        assert "静安区" in " ".join(prompt_context.get("rolling_summary", []))
        assert prompt_context["lore_entries"]
        assert prompt_context["post_history_instruction"]
