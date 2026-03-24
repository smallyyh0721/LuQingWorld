"""
Unit tests for PersonaManager.
"""
from app.services.persona_manager import PersonaManager


class TestPersonaManager:
    """Tests for PersonaManager class."""

    def test_load_persona_luqing(self):
        """Test loading the Lu Qing persona."""
        manager = PersonaManager()
        persona = manager.load_persona("luqing")

        assert persona is not None
        assert persona.persona_id == "luqing"
        assert persona.name == "陆晴 (Qing Lu)"
        assert persona.background_story
        assert persona.relationship_arc
        assert persona.personality_tags
        assert persona.style_rules
        assert persona.post_history_instruction
        assert persona.lorebook_entries
        assert persona.mechanics.affection_start == 40
        assert len(persona.mechanics.relationship_stages) >= 5
        assert persona.mechanics.relationship_rules.completion_affection_threshold == 100

    def test_load_persona_invalid(self):
        """Test loading non-existent persona."""
        manager = PersonaManager()
        persona = manager.load_persona("invalid_persona")

        assert persona is None

    def test_get_all_personas(self):
        """Test getting all personas."""
        manager = PersonaManager()
        personas = manager.get_all_personas()

        assert len(personas) == 1
        assert personas[0].persona_id == "luqing"

    def test_load_variant_merges_data(self):
        """Loading Lu Qing with a variant should override variant fields."""
        manager = PersonaManager()
        persona = manager.load_persona("luqing", variant_id="mia")
        assert persona is not None
        assert persona.persona_id == "luqing"
        variant_data = manager._load_variant_persona_data("mia")
        assert persona.name == variant_data["name"]
        assert "21 years old" in persona.visual_core.base_prompt

    def test_variant_helpers(self):
        manager = PersonaManager()
        assert manager.has_variant("mia")
        variant = manager.pick_random_variant()
        assert variant in {"hana", "mia", "natsuki", "reika", "yuki"}
