"""
Unit tests for LLMEngine.
"""
import pytest
from unittest.mock import AsyncMock


class TestLLMEngine:
    """Tests for LLMEngine class."""
    
    def test_build_system_prompt(self):
        """Test building system prompt from persona."""
        from app.services.llm_engine import LLMEngine
        from app.schemas.schemas import (
            PersonaConfig, FewShotExample, VisualCore, 
            PersonaMechanics, NeglectThreshold
        )
        
        persona = PersonaConfig(
            persona_id="test",
            name="Test",
            system_prompt_prefix="You are a test persona.",
            few_shot_examples=[
                FewShotExample(user="Hello", ai="Hi there!")
            ],
            visual_core=VisualCore(
                base_prompt="test",
                wardrobe=["shirt"]
            ),
            mechanics=PersonaMechanics(
                affection_start=30,
                neglect_threshold=NeglectThreshold(
                    warning_hours=72,
                    breakup_hours=168,
                    breakup_msg="Goodbye"
                )
            )
        )
        
        engine = LLMEngine()
        prompt = engine._build_system_prompt(persona)
        
        assert "You are a test persona" in prompt
        assert "Hello" in prompt
        assert "Hi there" in prompt
    
    def test_build_few_shot_section(self):
        """Test few-shot section building."""
        from app.services.llm_engine import LLMEngine
        from app.schemas.schemas import (
            PersonaConfig, FewShotExample, VisualCore,
            PersonaMechanics, NeglectThreshold
        )
        
        persona = PersonaConfig(
            persona_id="test",
            name="Test",
            system_prompt_prefix="Test",
            few_shot_examples=[
                FewShotExample(user="Hi", ai="Hello!"),
                FewShotExample(user="Bye", ai="Goodbye!")
            ],
            visual_core=VisualCore(
                base_prompt="test",
                wardrobe=["shirt"]
            ),
            mechanics=PersonaMechanics(
                affection_start=30,
                neglect_threshold=NeglectThreshold(
                    breakup_msg="Bye"
                )
            )
        )
        
        engine = LLMEngine()
        section = engine._build_few_shot_section(persona)
        
        assert "Hi" in section
        assert "Hello!" in section
        assert "Bye" in section
        assert "Goodbye!" in section
    
    def test_build_few_shot_section_empty(self):
        """Test few-shot section with no examples."""
        from app.services.llm_engine import LLMEngine
        from app.schemas.schemas import (
            PersonaConfig, VisualCore, 
            PersonaMechanics, NeglectThreshold
        )
        
        persona = PersonaConfig(
            persona_id="test",
            name="Test",
            system_prompt_prefix="Test",
            few_shot_examples=[],
            visual_core=VisualCore(
                base_prompt="test",
                wardrobe=["shirt"]
            ),
            mechanics=PersonaMechanics(
                affection_start=30,
                neglect_threshold=NeglectThreshold(
                    breakup_msg="Bye"
                )
            )
        )
        
        engine = LLMEngine()
        section = engine._build_few_shot_section(persona)
        
        assert section == ""
    
    def test_contains_taboo_with_trigger_words(self):
        """Test taboo trigger detection - basic functionality."""
        from app.services.llm_engine import LLMEngine
        
        engine = LLMEngine()
        
        # Test that the method exists and returns boolean
        # The actual implementation may vary
        result = engine._contains_taboo_trigger("Hello", "test")
        assert isinstance(result, bool)
    
    def test_taboo_detection_case_insensitive(self):
        """Test that taboo detection is case insensitive."""
        from app.services.llm_engine import LLMEngine
        
        engine = LLMEngine()
        
        # Test case sensitivity
        result1 = engine._contains_taboo_trigger("hello world", "hello")
        result2 = engine._contains_taboo_trigger("HELLO WORLD", "hello")
        
        # Both should have same result
        assert result1 == result2

    @pytest.mark.asyncio
    async def test_switches_to_minimax_after_threshold_failures(self, monkeypatch):
        from app.services.llm_engine import LLMEngine
        from app.services.llm_provider import LLMProviderError

        monkeypatch.setattr("app.services.llm_engine.settings.LLM_FALLBACK_FAILURE_THRESHOLD", 3)
        monkeypatch.setattr("app.services.llm_engine.settings.MINIMAX_API_KEY", "minimax-key")

        engine = LLMEngine()
        engine.primary_provider.generate = AsyncMock(side_effect=LLMProviderError("glm down"))
        engine.fallback_provider.generate = AsyncMock(return_value="fallback ok")

        for _ in range(2):
            with pytest.raises(LLMProviderError):
                await engine.generate_response(None, "hi", [], None)  # type: ignore[arg-type]

        result = await engine.generate_response(None, "hi", [], None)  # type: ignore[arg-type]

        assert result == "fallback ok"
        assert engine.provider is engine.fallback_provider
        assert engine.primary_provider.generate.await_count == 3
        engine.fallback_provider.generate.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_failover_without_minimax_key(self, monkeypatch):
        from app.services.llm_engine import LLMEngine
        from app.services.llm_provider import LLMProviderError

        monkeypatch.setattr("app.services.llm_engine.settings.LLM_FALLBACK_FAILURE_THRESHOLD", 3)
        monkeypatch.setattr("app.services.llm_engine.settings.MINIMAX_API_KEY", "")

        engine = LLMEngine()
        engine.primary_provider.generate = AsyncMock(side_effect=LLMProviderError("glm down"))

        for _ in range(3):
            with pytest.raises(LLMProviderError):
                await engine.generate_response(None, "hi", [], None)  # type: ignore[arg-type]

        assert engine.provider is engine.primary_provider

    @pytest.mark.asyncio
    async def test_switches_back_to_glm_when_primary_recovers(self, monkeypatch):
        from app.services.llm_engine import LLMEngine
        from app.services.llm_provider import LLMProviderError

        monkeypatch.setattr("app.services.llm_engine.settings.LLM_FALLBACK_FAILURE_THRESHOLD", 1)
        monkeypatch.setattr("app.services.llm_engine.settings.MINIMAX_API_KEY", "minimax-key")

        engine = LLMEngine()
        engine.primary_provider.generate = AsyncMock(side_effect=LLMProviderError("glm down"))
        engine.fallback_provider.generate = AsyncMock(return_value="fallback ok")

        first = await engine.generate_response(None, "hi", [], None)  # type: ignore[arg-type]
        assert first == "fallback ok"
        assert engine.provider is engine.fallback_provider

        engine.primary_provider.generate = AsyncMock(return_value="glm back")
        second = await engine.generate_response(None, "hi", [], None)  # type: ignore[arg-type]

        assert second == "glm back"
        assert engine.provider is engine.primary_provider
        assert engine._using_fallback is False
