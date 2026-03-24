import pytest

from app.models.models import ImageEventModel, MessageModel, SessionModel, UserModel
from app.schemas.enums import ModerationAction, ModerationCategory
from app.schemas.schemas import ImageRecognitionResult, ModerationResult
from app.services.chat_service import ChatService


class TestChatService:
    def test_sanitize_image_url_rejects_placeholder_domain(self):
        service = ChatService()
        assert service.sanitize_image_url("https://img.example/private.png") is None

    def test_sanitize_image_url_keeps_real_url(self):
        service = ChatService()
        url = "https://liblibai-tmp-image.liblib.cloud/img/abc.png"
        assert service.sanitize_image_url(url) == url

    def test_identity_probe_rejects_without_breakup(self):
        service = ChatService()
        decision = service._resolve_moderation_decision(
            ModerationResult(
                category=ModerationCategory.IDENTITY_PROBE,
                severity="medium",
                confidence=0.9,
                rationale="identity probing",
            ),
            "Friend",
        )
        assert decision.action == ModerationAction.REJECT_AND_CONTINUE

    def test_sexual_content_requires_high_intimacy(self):
        service = ChatService()
        low = service._resolve_moderation_decision(
            ModerationResult(
                category=ModerationCategory.SEXUAL_CONTENT,
                severity="high",
                confidence=0.9,
                rationale="sexual content",
            ),
            "Friend",
        )
        high = service._resolve_moderation_decision(
            ModerationResult(
                category=ModerationCategory.SEXUAL_CONTENT,
                severity="high",
                confidence=0.9,
                rationale="sexual content",
            ),
            "Close",
        )
        assert low.action == ModerationAction.REJECT_AND_BREAKUP
        assert high.action == ModerationAction.ALLOW

    def test_extract_memory_candidate_for_semantic_message(self):
        service = ChatService()
        candidate = service._extract_memory_candidate(
            user_message="我叫小明，我在上海工作。",
            ai_response="记住了，你在上海工作。",
            affection_change=1.8,
        )
        assert candidate is not None
        content, memory_type, importance = candidate
        assert "User:" in content
        assert memory_type == "semantic"
        assert 0.2 <= importance <= 0.95

    @pytest.mark.asyncio
    async def test_send_proactive_story_uses_chinese_default_prompt(self):
        service = ChatService()
        session = SessionModel(
            id=1,
            user_id="test",
            persona_id="luqing",
            affection=50,
            relationship_stage="Friend",
            status="active",
            message_count=0,
        )

        class DummyDb:
            def add(self, obj, *_args, **_kwargs):
                if getattr(obj, "id", None) is None:
                    obj.id = 1
                return None

            def flush(self):
                return None

            def commit(self):
                return None

        db = DummyDb()
        service._get_active_session = lambda *_args, **_kwargs: session
        service._load_persona_for_session = lambda *_args, **_kwargs: object()
        service._get_conversation_history = lambda *_args, **_kwargs: []
        service._get_relevant_memories = lambda *_args, **_kwargs: None

        captured = {}

        async def fake_generate_response(
            _persona,
            prompt,
            _history,
            _memories,
            prompt_context=None,
            image_context=None,
        ):
            captured["prompt"] = prompt
            captured["prompt_context"] = prompt_context
            captured["image_context"] = image_context
            return "好的，我来讲。"

        async def fake_detect_scenario(_prompt, _response):
            return None

        service.llm_engine.generate_response = fake_generate_response
        service.llm_engine.detect_scenario = fake_detect_scenario

        response = await service.send_proactive_story(db=db, user_id="test", persona_id="luqing", note=None)

        assert captured["prompt"] == "我想和你分享一下今天发生的小故事。"
        assert captured["prompt_context"] == {}
        assert captured["image_context"] is None
        assert response.content == "好的，我来讲。"

    @pytest.mark.asyncio
    async def test_process_message_injects_recent_user_image_context(self, test_db):
        service = ChatService()
        user = UserModel(user_id="image_user", name="ImageUser")
        test_db.add(user)
        test_db.commit()

        session = SessionModel(
            user_id="image_user",
            persona_id="luqing",
            affection=40.0,
            relationship_stage="Friend",
            status="active",
            message_count=0,
        )
        test_db.add(session)
        test_db.commit()
        test_db.refresh(session)

        message = MessageModel(
            session_id=session.id,
            role="user",
            content="我给你发张图",
        )
        test_db.add(message)
        test_db.flush()
        image_event = ImageEventModel(
            session_id=session.id,
            message_id=message.id,
            source="user_uploaded",
            image_url="https://example.com/cake.jpg",
            scenario="custom",
            tags_json='["cake", "dessert"]',
            summary="A small cake on a plate.",
        )
        test_db.add(image_event)
        test_db.commit()

        captured = {}

        async def fake_classify_message(**_kwargs):
            return ModerationResult()

        async def fake_generate_response(
            _persona,
            prompt,
            _history,
            _memories,
            prompt_context=None,
            image_context=None,
        ):
            captured["prompt"] = prompt
            captured["prompt_context"] = prompt_context
            captured["image_context"] = image_context
            return "看起来挺甜的。"

        async def fake_affection(*_args, **_kwargs):
            return 0.0

        async def fake_detect_scenario(*_args, **_kwargs):
            return None

        async def fake_describe_image_for_question(**_kwargs):
            return ImageRecognitionResult(
                tags=["cake", "dessert"],
                summary="A small cake on a plate.",
            )

        service.llm_engine.classify_message = fake_classify_message
        service.llm_engine.generate_response = fake_generate_response
        service.llm_engine.analyze_affection_change = fake_affection
        service.llm_engine.detect_scenario = fake_detect_scenario
        service.llm_engine.describe_image_for_question = fake_describe_image_for_question

        response = await service.process_message(
            db=test_db,
            user_id="image_user",
            persona_id="luqing",
            user_message="这个是甜的吗",
        )

        assert response.content == "看起来挺甜的。"
        assert "post_history_instruction" in captured["prompt_context"]
        assert captured["image_context"] is not None
        assert captured["image_context"]["summary"] == "A small cake on a plate."
        assert "cake" in captured["image_context"]["tags"]

    @pytest.mark.asyncio
    async def test_build_recent_image_context_refreshes_when_needed(self, test_db):
        service = ChatService()
        user = UserModel(user_id="refresh_user", name="RefreshUser")
        test_db.add(user)
        test_db.commit()

        session = SessionModel(
            user_id="refresh_user",
            persona_id="luqing",
            affection=40.0,
            relationship_stage="Friend",
            status="active",
            message_count=0,
        )
        test_db.add(session)
        test_db.commit()
        test_db.refresh(session)

        message = MessageModel(
            session_id=session.id,
            role="user",
            content="我给你发张图",
        )
        test_db.add(message)
        test_db.flush()
        image_event = ImageEventModel(
            session_id=session.id,
            message_id=message.id,
            source="user_uploaded",
            image_url="https://example.com/dessert.jpg",
            scenario="custom",
            tags_json='["dessert"]',
            summary="A dessert.",
        )
        test_db.add(image_event)
        test_db.commit()

        async def fake_describe_image_for_question(**_kwargs):
            return ImageRecognitionResult(
                tags=["dessert", "strawberry", "cream"],
                summary="A strawberry dessert with cream.",
            )

        service.llm_engine.describe_image_for_question = fake_describe_image_for_question

        context = await service._build_recent_image_context(
            db=test_db,
            session_id=session.id,
            user_message="这个颜色是什么",
        )

        assert context is not None
        assert context["summary"] == "A strawberry dessert with cream."
        refreshed = test_db.query(ImageEventModel).filter(ImageEventModel.id == image_event.id).first()
        assert refreshed.summary == "A strawberry dessert with cream."
