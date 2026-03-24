"""Unit tests for GLM provider."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.schemas.enums import ScenarioType
from app.services.llm_provider import GLMProvider, LLMProviderError


class TestGLMProvider:
    """Unit tests for GLMProvider."""

    @pytest.mark.asyncio
    async def test_generate_calls_chat_completions(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        response = MagicMock()
        response.choices = [MagicMock()]
        response.choices[0].message.content = "测试回复"
        provider.client.chat.completions.create = AsyncMock(return_value=response)

        result = await provider.generate(sample_persona_config, "你好", [])

        assert result == "测试回复"
        provider.client.chat.completions.create.assert_awaited_once()
        kwargs = provider.client.chat.completions.create.await_args.kwargs
        assert kwargs["model"] == "glm-5"
        assert kwargs["messages"][-1]["content"] == "你好"

    @pytest.mark.asyncio
    async def test_generate_stream_yields_chunks(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")

        async def fake_stream():
            for text in ["你", "好"]:
                chunk = MagicMock()
                chunk.choices = [MagicMock()]
                chunk.choices[0].delta.content = text
                yield chunk

        provider.client.chat.completions.create = AsyncMock(return_value=fake_stream())

        chunks = []
        async for chunk in provider.generate_stream(sample_persona_config, "hi", []):
            chunks.append(chunk)

        assert "".join(chunks) == "你好"

    @pytest.mark.asyncio
    async def test_generate_missing_api_key_raises(self, sample_persona_config):
        provider = GLMProvider(api_key="", base_url="https://example.com", model="glm-5")

        with pytest.raises(LLMProviderError):
            await provider.generate(sample_persona_config, "hello", [])

    @pytest.mark.asyncio
    async def test_generate_network_error_mapped(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        provider.client.chat.completions.create = AsyncMock(side_effect=RuntimeError("boom"))

        with pytest.raises(LLMProviderError):
            await provider.generate(sample_persona_config, "hello", [])

    @pytest.mark.asyncio
    async def test_detect_scenario_keywords(self):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")

        scenario = await provider.detect_scenario("我们去旅行吧")
        assert scenario == ScenarioType.TRAVEL

        scenario_private = await provider.detect_scenario("发一张私房照")
        assert scenario_private == ScenarioType.PRIVATE_PHOTO

    def test_build_messages_normalizes_internal_ai_role(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        history = [
            {"role": "user", "content": "你好"},
            {"role": "ai", "content": "你好呀"},
        ]

        messages = provider._build_messages(sample_persona_config, "继续聊", history)

        assert messages[-2]["role"] == "assistant"
        assert messages[-2]["content"] == "你好呀"

    def test_build_messages_compresses_older_history(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        history = []
        for idx in range(30):
            role = "user" if idx % 2 == 0 else "ai"
            history.append({"role": role, "content": f"history message {idx}"})

        messages = provider._build_messages(sample_persona_config, "latest input", history)

        # system prompt + language system + summary system + 12 recent turns + final user input
        assert any(
            msg["role"] == "system" and "Compressed key points from earlier turns" in msg["content"]
            for msg in messages
        )
        assert len(messages) == 16

    def test_build_messages_adds_chinese_language_policy(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        messages = provider._build_messages(sample_persona_config, "你今天怎么样", [])

        assert messages[1]["role"] == "system"
        assert "Reply in Simplified Chinese" in messages[1]["content"]

    def test_build_messages_adds_recent_image_context(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")

        messages = provider._build_messages(
            sample_persona_config,
            "这个是甜的吗",
            [],
            image_context={
                "summary": "A small strawberry cake on a plate.",
                "tags": ["cake", "strawberry", "dessert"],
                "is_current_image_question": True,
            },
        )

        assert any(
            msg["role"] == "system" and "Recent visual context from the user's latest uploaded image" in msg["content"]
            for msg in messages
        )
        assert any(
            msg["role"] == "system" and "Answer with the image context naturally woven into chat" in msg["content"]
            for msg in messages
        )

    def test_build_messages_places_post_history_instruction_last_before_user(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        persona = sample_persona_config.model_copy(
            update={
                "personality_tags": ["温柔", "会接话"],
                "style_rules": ["默认短句", "不要助手腔"],
                "post_history_instruction": "保持角色口吻，不要变成助手。",
            }
        )
        history = [{"role": "user", "content": "你好"}]

        messages = provider._build_messages(
            persona,
            "继续聊",
            history,
            memories=["住在静安区"],
            prompt_context={
                "rolling_summary": ["最近聊过加班和回家路上。"],
                "lore_entries": ["提到加班时先关心情绪。"],
                "post_history_instruction": persona.post_history_instruction,
            },
        )

        assert messages[-2]["role"] == "system"
        assert messages[-2]["content"] == "保持角色口吻，不要变成助手。"
        assert messages[-1]["role"] == "user"

    def test_build_messages_adds_lore_only_when_triggered(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        base_messages = provider._build_messages(sample_persona_config, "继续聊", [])
        lore_messages = provider._build_messages(
            sample_persona_config,
            "静安区加班",
            [],
            prompt_context={"lore_entries": ["提到静安区和加班时先关心疲惫感。"]},
        )

        assert not any("Triggered lore/context" in msg["content"] for msg in base_messages if msg["role"] == "system")
        assert any("Triggered lore/context" in msg["content"] for msg in lore_messages if msg["role"] == "system")

    def test_build_system_prompt_adds_human_chat_rules(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")

        prompt = provider._build_system_prompt(sample_persona_config)

        assert "not a customer service bot" in prompt
        assert "Default to 1 to 3 sentences" in prompt

    @pytest.mark.asyncio
    async def test_generate_strips_parenthetical_stage_directions(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        response = MagicMock()
        response.choices = [MagicMock()]
        response.choices[0].message.content = "我刚到家。（把脸埋进抱枕里）你呢？"
        provider.client.chat.completions.create = AsyncMock(return_value=response)

        result = await provider.generate(sample_persona_config, "你在干嘛", [])
        assert "（把脸埋进抱枕里）" not in result
        assert result == "我刚到家。你呢？"

    @pytest.mark.asyncio
    async def test_generate_retries_when_provider_returns_empty_content(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        first = MagicMock()
        first.choices = [MagicMock()]
        first.choices[0].message.content = ""
        first.choices[0].finish_reason = "length"

        second = MagicMock()
        second.choices = [MagicMock()]
        second.choices[0].message.content = "Hello there"
        second.choices[0].finish_reason = "stop"

        provider.client.chat.completions.create = AsyncMock(side_effect=[first, second])

        result = await provider.generate(sample_persona_config, "你好", [])

        assert result == "Hello there"
        assert provider.client.chat.completions.create.await_count == 2

    @pytest.mark.asyncio
    async def test_generate_raises_when_provider_keeps_returning_empty_content(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        empty = MagicMock()
        empty.choices = [MagicMock()]
        empty.choices[0].message.content = ""
        empty.choices[0].finish_reason = "length"

        provider.client.chat.completions.create = AsyncMock(side_effect=[empty, empty, empty])

        with pytest.raises(LLMProviderError, match="empty content after retries"):
            await provider.generate(sample_persona_config, "你好", [])

    @pytest.mark.asyncio
    async def test_generate_continues_when_response_hits_length_limit(self, sample_persona_config):
        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        first = MagicMock()
        first.choices = [MagicMock()]
        first.choices[0].message.content = "哎呀，不好意思呀，刚才好像没说完呢。我正在给窗台上的多肉植物浇水，就在给那几"
        first.choices[0].finish_reason = "length"

        second = MagicMock()
        second.choices = [MagicMock()]
        second.choices[0].message.content = "盆小家伙挪位置，怕它们晒伤啦。你现在在做什么呢？"
        second.choices[0].finish_reason = "stop"

        provider.client.chat.completions.create = AsyncMock(side_effect=[first, second])

        result = await provider.generate(sample_persona_config, "你在干嘛", [])

        assert "就在给那几盆小家伙挪位置" in result
        assert result.endswith("你现在在做什么呢？")

    @pytest.mark.asyncio
    async def test_generate_violation_response_fallback_is_chinese(self, sample_persona_config):
        from app.schemas.enums import ModerationCategory

        provider = GLMProvider(api_key="test-key", base_url="https://example.com", model="glm-5")
        provider.client.chat.completions.create = AsyncMock(side_effect=RuntimeError("upstream down"))

        text = await provider.generate_violation_response(
            persona=sample_persona_config,
            user_message="你个废物",
            category=ModerationCategory.INSULT_OR_ABUSE,
            breakup=True,
        )
        assert "到此为止" in text
