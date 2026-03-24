"""
Persona management service handling the Lu Qing base persona and its variants.
"""
import copy
import json
import os
import random
from typing import Dict, List, Optional

from app.core.config import settings
from app.schemas.schemas import (
    FewShotExample,
    LorebookEntry,
    NeglectThreshold,
    PersonaConfig,
    PersonaMechanics,
    RelationshipRules,
    RelationshipStage,
    TabooRule,
    VisualCore,
)


class PersonaManager:
    """Manages loading and caching persona configurations."""

    def __init__(self):
        self._cache: dict = {}
        self._personas_path = settings.PERSONAS_PATH
        self._variants_path = settings.LUQING_VARIANTS_PATH
        self._variants_registry: Optional[List[Dict]] = None
        self._variant_data_cache: Dict[str, Dict] = {}

    def _read_json(self, path: str) -> Optional[dict]:
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_persona_data(self, persona_id: str) -> Optional[dict]:
        persona_file = os.path.join(self._personas_path, f"{persona_id}.json")
        return self._read_json(persona_file)

    def _load_variants_registry(self) -> List[Dict]:
        if self._variants_registry is not None:
            return self._variants_registry
        registry_file = os.path.join(self._variants_path, "variants.json")
        data = self._read_json(registry_file) or {}
        self._variants_registry = data.get("variants", [])
        return self._variants_registry

    def _find_variant_entry(self, variant_id: str) -> Optional[Dict]:
        for entry in self._load_variants_registry():
            if entry.get("variant_id") == variant_id:
                return entry
        return None

    def has_variant(self, variant_id: str) -> bool:
        return bool(self._find_variant_entry(variant_id))

    def _load_variant_persona_data(self, variant_id: str) -> Optional[dict]:
        entry = self._find_variant_entry(variant_id)
        if not entry or not entry.get("file"):
            return None
        cache_key = f"variant:{variant_id}"
        if cache_key in self._variant_data_cache:
            return self._variant_data_cache[cache_key]
        variant_file = os.path.join(self._variants_path, entry["file"])
        data = self._read_json(variant_file)
        if data:
            self._variant_data_cache[cache_key] = data
        return data

    def _merge_persona_dict(self, base: dict, overrides: dict, enforce_persona_id: bool = False) -> dict:
        result = copy.deepcopy(base)
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(result.get(key), dict):
                result[key] = self._merge_persona_dict(result[key], value)
            else:
                result[key] = copy.deepcopy(value)
        if enforce_persona_id:
            result["persona_id"] = base.get("persona_id")
        return result

    def pick_random_variant(self) -> Optional[str]:
        variants = self._load_variants_registry()
        if not variants:
            return None
        return random.choice(variants).get("variant_id")

    def get_variants(self) -> List[Dict]:
        return list(self._load_variants_registry())

    def load_persona(self, persona_id: str, variant_id: Optional[str] = None) -> Optional[PersonaConfig]:
        """Load a persona configuration by ID, optionally merging a variant."""
        cache_key = f"{persona_id}:{variant_id or 'base'}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        data = self._load_persona_data(persona_id)
        if not data:
            return None

        if persona_id == "luqing" and variant_id:
            variant_data = self._load_variant_persona_data(variant_id)
            if variant_data:
                data = self._merge_persona_dict(data, variant_data, enforce_persona_id=True)

        persona = self._parse_persona(data)
        self._cache[cache_key] = persona
        return persona

    def _parse_persona(self, data: dict) -> PersonaConfig:
        """Parse raw JSON data into PersonaConfig."""
        default_relationship_stages = [
            RelationshipStage(key="stranger", name="Stranger", min_affection=0, max_affection=20),
            RelationshipStage(key="acquaintance", name="Acquaintance", min_affection=21, max_affection=40),
            RelationshipStage(key="friend", name="Friend", min_affection=41, max_affection=60),
            RelationshipStage(key="close", name="Close", min_affection=61, max_affection=80),
            RelationshipStage(key="girlfriend", name="Girlfriend", min_affection=81, max_affection=100),
        ]

        few_shots = [
            FewShotExample(user=ex["user"], ai=ex["ai"])
            for ex in data.get("few_shot_examples", [])
        ]

        visual_data = data.get("visual_core", {})
        visual_core = VisualCore(
            base_prompt=visual_data.get("base_prompt", ""),
            wardrobe=visual_data.get("wardrobe", []),
        )

        mechanics_data = data.get("mechanics", {})
        neglect_data = mechanics_data.get("neglect_threshold", {})
        neglect_threshold = NeglectThreshold(
            warning_hours=neglect_data.get("warning_hours", 72),
            breakup_hours=neglect_data.get("breakup_hours", 168),
            breakup_msg=neglect_data.get("breakup_msg", ""),
        )

        taboos = [
            TabooRule(
                trigger=t["trigger"],
                penalty=t["penalty"],
                reaction=t["reaction"],
            )
            for t in mechanics_data.get("taboos", [])
        ]

        relationship_stages = [
            RelationshipStage(
                key=s.get("key", f"stage_{i}"),
                name=s.get("name", s.get("key", f"stage_{i + 1}")),
                min_affection=s.get("min_affection", 0),
                max_affection=s.get("max_affection", 100),
                description=s.get("description"),
            )
            for i, s in enumerate(mechanics_data.get("relationship_stages", []))
        ]

        relationship_rules_data = mechanics_data.get("relationship_rules", {})
        relationship_rules = RelationshipRules(
            low_affection_breakup_threshold=relationship_rules_data.get(
                "low_affection_breakup_threshold", 10
            ),
            low_affection_breakup_turns=relationship_rules_data.get(
                "low_affection_breakup_turns", 3
            ),
            completion_affection_threshold=relationship_rules_data.get(
                "completion_affection_threshold", 100
            ),
            completion_keywords=relationship_rules_data.get("completion_keywords", []),
            completion_message=relationship_rules_data.get("completion_message"),
            positive_keywords=relationship_rules_data.get("positive_keywords", {}),
            negative_keywords=relationship_rules_data.get("negative_keywords", {}),
        )

        mechanics = PersonaMechanics(
            affection_start=mechanics_data.get("affection_start", 30),
            neglect_threshold=neglect_threshold,
            taboos=taboos,
            relationship_stages=relationship_stages or default_relationship_stages,
            relationship_rules=relationship_rules,
        )

        return PersonaConfig(
            persona_id=data["persona_id"],
            name=data["name"],
            system_prompt_prefix=data["system_prompt_prefix"],
            few_shot_examples=few_shots,
            visual_core=visual_core,
            mechanics=mechanics,
            personality_traits=data.get("personality_traits"),
            personality_tags=[str(tag) for tag in data.get("personality_tags", []) if str(tag).strip()],
            style_rules=[str(rule) for rule in data.get("style_rules", []) if str(rule).strip()],
            post_history_instruction=data.get("post_history_instruction"),
            lorebook_entries=[
                LorebookEntry(
                    id=str(entry.get("id", f"lore_{idx}")),
                    triggers=[str(trigger) for trigger in entry.get("triggers", []) if str(trigger).strip()],
                    content=str(entry.get("content", "")).strip(),
                    priority=int(entry.get("priority", 100)),
                )
                for idx, entry in enumerate(data.get("lorebook_entries", []))
                if str(entry.get("content", "")).strip()
            ],
            background_story=data.get("background_story"),
            relationship_arc=data.get("relationship_arc"),
        )

    def get_all_personas(self) -> List[PersonaConfig]:
        """Load all available personas (typically only Lu Qing)."""
        personas = []

        if not os.path.exists(self._personas_path):
            return personas

        for filename in os.listdir(self._personas_path):
            if filename.endswith(".json"):
                persona_id = filename[:-5]
                persona = self.load_persona(persona_id)
                if persona:
                    personas.append(persona)

        return personas
