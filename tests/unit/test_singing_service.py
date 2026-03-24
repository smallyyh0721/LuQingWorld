from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.models.models import SessionModel, UserModel
from app.services.chat_service import ChatService
from app.services.singing_service import SingingService


class TestSingingService:
    def test_detect_singing_intent_for_chinese_queries(self):
        service = SingingService()
        assert service.detect_singing_intent("你会唱歌吗")
        assert service.detect_singing_intent("给我唱一首歌")
        assert service.detect_singing_intent("哼两句")

    def test_detect_singing_intent_for_english_queries(self):
        service = SingingService()
        assert service.detect_singing_intent("sing for me")
        assert service.detect_singing_intent("can you sing a song")

    def test_does_not_misclassify_speech_request(self):
        service = SingingService()
        assert not service.detect_singing_intent("念给我听")

    @pytest.mark.asyncio
    async def test_process_message_rejects_singing_without_llm_or_audio(self, test_db):
        chat_service = ChatService()
        user = UserModel(user_id="sing_user", name="SingUser")
        test_db.add(user)
        test_db.commit()

        session = SessionModel(
            user_id="sing_user",
            persona_id="luqing",
            affection=40.0,
            relationship_stage="Friend",
            status="active",
            message_count=0,
        )
        test_db.add(session)
        test_db.commit()

        chat_service.llm_engine.classify_message = AsyncMock(side_effect=AssertionError("moderation should not run"))
        chat_service.llm_engine.generate_response = AsyncMock(side_effect=AssertionError("llm should not run"))

        response = await chat_service.process_message(
            db=test_db,
            user_id="sing_user",
            persona_id="luqing",
            user_message="给我唱一首小星星",
        )

        assert "做不到" in response.content or "不会" in response.content
        assert "小星星" not in response.content
        assert response.audio_url is None
