"""LLM Engine service with GLM primary and optional Minimax fallback."""
from __future__ import annotations

import json
from typing import Any, AsyncGenerator, Dict, List, Optional

from app.core.config import settings
from app.schemas.enums import ModerationCategory, ScenarioType
from app.schemas.schemas import ImageRecognitionResult, ModerationResult, PersonaConfig
from app.services.llm_provider import GLMProvider, LLMProviderError, MinimaxProvider
from app.services.vision_service import VisionService


class LLMEngine:
    """LLM engine façade used by ChatService."""

    def __init__(self):
        if settings.LLM_PROVIDER != "glm":
            raise ValueError("LLM_PROVIDER must be 'glm'")

        self.primary_provider = GLMProvider(
            api_key=settings.GLM_API_KEY,
            base_url=settings.GLM_BASE_URL,
            model=settings.GLM_MODEL,
        )
        self.fallback_provider = MinimaxProvider(
            api_key=settings.MINIMAX_API_KEY,
            base_url=settings.MINIMAX_BASE_URL,
            model=settings.MINIMAX_MODEL,
        )
        self.provider = self.primary_provider
        self.model = settings.GLM_MODEL
        self.fallback_model = settings.MINIMAX_MODEL
        self.failure_threshold = max(1, int(settings.LLM_FALLBACK_FAILURE_THRESHOLD))
        self._primary_failures = 0
        self._using_fallback = False
        self.vision_service = VisionService()

    def _record_primary_failure(self) -> None:
        self._primary_failures += 1
        if self._primary_failures < self.failure_threshold:
            return
        if not self.fallback_provider.api_key:
            return
        self.provider = self.fallback_provider
        self.model = self.fallback_model
        self._using_fallback = True

    def _record_primary_success(self) -> None:
        self._primary_failures = 0
        self.provider = self.primary_provider
        self.model = settings.GLM_MODEL
        self._using_fallback = False

    async def _call_with_auto_recover(self, method_name: str, *args, **kwargs):
        if self._using_fallback:
            primary_method = getattr(self.primary_provider, method_name)
            try:
                result = await primary_method(*args, **kwargs)
                self._record_primary_success()
                return result
            except LLMProviderError:
                fallback_method = getattr(self.fallback_provider, method_name)
                return await fallback_method(*args, **kwargs)

        primary_method = getattr(self.primary_provider, method_name)
        try:
            result = await primary_method(*args, **kwargs)
            self._record_primary_success()
            return result
        except LLMProviderError:
            self._record_primary_failure()
            if not self._using_fallback:
                raise
            fallback_method = getattr(self.fallback_provider, method_name)
            return await fallback_method(*args, **kwargs)

    def _build_system_prompt(self, persona: PersonaConfig) -> str:
        """Build the complete system prompt for the persona."""
        prompt = persona.system_prompt_prefix
        prompt += "\n\n" + self._build_few_shot_section(persona)
        return prompt

    def _build_few_shot_section(self, persona: PersonaConfig) -> str:
        """Build few-shot examples section."""
        if not persona.few_shot_examples:
            return ""

        examples = "以下是一些对话示例，请参考这些风格：\n"
        for ex in persona.few_shot_examples:
            examples += f"\n用户：{ex.user}\n你：{ex.ai}\n"
        return examples

    def _build_messages(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
    ) -> List[dict]:
        """Build message list for LLM calls."""
        messages = [{"role": "system", "content": self._build_system_prompt(persona)}]

        if memories:
            memory_text = "关于用户的重要记忆：\n" + "\n".join(f"- {m}" for m in memories)
            messages.append({"role": "system", "content": memory_text})

        messages.extend(history[-15:])
        messages.append({"role": "user", "content": user_message})
        return messages

    async def generate_response(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
        prompt_context: Optional[Dict[str, Any]] = None,
        image_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Generate a non-streaming response."""
        return await self._call_with_auto_recover(
            "generate",
            persona,
            user_message,
            history,
            memories,
            prompt_context,
            image_context,
        )

    async def generate_stream(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
        prompt_context: Optional[Dict[str, Any]] = None,
        image_context: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[str, None]:
        """Generate a streaming response."""
        if self._using_fallback:
            try:
                async for chunk in self.primary_provider.generate_stream(
                    persona,
                    user_message,
                    history,
                    memories,
                    prompt_context,
                    image_context,
                ):
                    yield chunk
                self._record_primary_success()
                return
            except LLMProviderError:
                async for chunk in self.fallback_provider.generate_stream(
                    persona,
                    user_message,
                    history,
                    memories,
                    prompt_context,
                    image_context,
                ):
                    yield chunk
                return

        try:
            async for chunk in self.primary_provider.generate_stream(
                persona,
                user_message,
                history,
                memories,
                prompt_context,
                image_context,
            ):
                yield chunk
            self._record_primary_success()
        except LLMProviderError:
            self._record_primary_failure()
            if not self._using_fallback:
                raise
            async for chunk in self.fallback_provider.generate_stream(
                persona,
                user_message,
                history,
                memories,
                prompt_context,
                image_context,
            ):
                yield chunk

    async def consolidate_memory_window(
        self,
        persona: PersonaConfig,
        messages: List[dict],
        *,
        include_reflection: bool = False,
    ) -> Dict[str, Any]:
        """Use the cheapest available provider to summarize recent conversation into durable memory."""
        provider = self.fallback_provider if self.fallback_provider.api_key else self.primary_provider
        try:
            return await provider.consolidate_memory_window(
                persona=persona,
                messages=messages,
                include_reflection=include_reflection,
            )
        except LLMProviderError:
            if provider is self.fallback_provider and self.primary_provider.api_key:
                return await self.primary_provider.consolidate_memory_window(
                    persona=persona,
                    messages=messages,
                    include_reflection=include_reflection,
                )
            raise

    async def analyze_affection_change(
        self,
        persona: PersonaConfig,
        user_message: str,
        current_affection: float,
    ) -> float:
        """Analyze if the message should change affection level."""
        return await self._call_with_auto_recover(
            "analyze_affection_change",
            persona,
            user_message,
            current_affection,
        )

    async def detect_scenario(
        self, user_message: str, ai_response: str = ""
    ) -> Optional[ScenarioType]:
        """Detect image scenario trigger from conversation."""
        return await self._call_with_auto_recover("detect_scenario", user_message, ai_response)

    async def classify_message(
        self,
        persona: PersonaConfig,
        user_message: str,
        current_affection: float,
        relationship_stage: Optional[str],
    ) -> ModerationResult:
        """Classify the user message for moderation policy."""
        return await self._call_with_auto_recover(
            "classify_message",
            persona=persona,
            user_message=user_message,
            current_affection=current_affection,
            relationship_stage=relationship_stage,
        )

    async def choose_queue_task(
        self,
        *,
        candidates: List[dict],
        unanswered_messages: List[dict],
    ) -> Optional[int]:
        """Use LLM to select next queue task; return task id or None on fallback."""
        if not candidates:
            return None

        if not settings.GLM_API_KEY:
            return None

        prompt = (
            "You are a queue scheduler for a chat assistant.\n"
            "Select exactly one task id from candidates.\n"
            "Goal: maximize conversation coherence and responsiveness.\n"
            "Consider unresolved user questions and task priority/time.\n"
            "Return JSON only: {\"task_id\": <int>}.\n\n"
            f"Candidates: {json.dumps(candidates, ensure_ascii=False)}\n"
            f"Unanswered messages: {json.dumps(unanswered_messages, ensure_ascii=False)}\n"
        )
        try:
            response = await self.primary_provider.client.chat.completions.create(
                model=settings.GLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=40,
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            raw = (response.choices[0].message.content or "").strip()
            payload = json.loads(raw)
            task_id = payload.get("task_id")
            if isinstance(task_id, int):
                return task_id
            if isinstance(task_id, str) and task_id.isdigit():
                return int(task_id)
            return None
        except Exception:
            return None

    async def describe_image(
        self,
        *,
        image_url: Optional[str] = None,
        image_b64: Optional[str] = None,
    ) -> ImageRecognitionResult:
        """Recognize image with GLM vision first, MiniMax fallback."""
        return await self.vision_service.describe_image(image_url=image_url, image_b64=image_b64)

    async def describe_image_for_question(
        self,
        *,
        question: str,
        image_url: Optional[str] = None,
        image_b64: Optional[str] = None,
    ) -> ImageRecognitionResult:
        """Run a more focused recognition pass for the user's latest question."""
        return await self.vision_service.describe_image_for_question(
            question=question,
            image_url=image_url,
            image_b64=image_b64,
        )

    async def answer_about_image(
        self,
        *,
        question: str,
        image_summary: str,
        tags: List[str],
    ) -> str:
        """Answer question with visual context."""
        return await self.vision_service.answer_about_image(
            question=question,
            image_summary=image_summary,
            tags=tags,
        )

    async def generate_violation_response(
        self,
        persona: PersonaConfig,
        user_message: str,
        category: ModerationCategory,
        breakup: bool,
    ) -> str:
        """Generate persona-style rejection or breakup reply."""
        return await self._call_with_auto_recover(
            "generate_violation_response",
            persona=persona,
            user_message=user_message,
            category=category,
            breakup=breakup,
        )

    def _contains_taboo_trigger(self, message: str, trigger: str) -> bool:
        """Check if message contains taboo trigger."""
        message_lower = (message or "").lower()
        trigger_lower = (trigger or "").lower()

        # AI/program detection
        if "ai" in trigger_lower or "程序" in trigger_lower or "模型" in trigger_lower:
            ai_keywords = [
                "你是ai",
                "你是程序",
                "你是机器人",
                "artificial intelligence",
                "you are ai",
                "you are a model",
                "你是gpt",
                "你是语言模型",
            ]
            return any(keyword in message_lower for keyword in ai_keywords)

        # Insult detection
        if "侮辱" in trigger_lower or "辱骂" in trigger_lower:
            insult_keywords = ["笨蛋", "蠢", "滚", "死", "白痴", "废物", "idiot", "stupid"]
            return any(keyword in message_lower for keyword in insult_keywords)

        # Generic case-insensitive contains fallback.
        return bool(trigger_lower and trigger_lower in message_lower)
