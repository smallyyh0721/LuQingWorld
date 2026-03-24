"""
LLM provider abstractions and GLM implementation.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
import json
import re
from typing import Any, AsyncGenerator, Dict, List, Optional

from openai import AsyncOpenAI

from app.schemas.enums import ModerationCategory, ScenarioType
from app.schemas.schemas import ModerationResult, PersonaConfig


class LLMProviderError(RuntimeError):
    """Raised when upstream LLM provider operations fail."""


class BaseLLMProvider(ABC):
    """Abstract LLM provider contract."""

    @abstractmethod
    async def generate(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
        prompt_context: Optional[Dict[str, Any]] = None,
        image_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Generate a non-streaming response."""

    @abstractmethod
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

    @abstractmethod
    async def analyze_affection_change(
        self,
        persona: PersonaConfig,
        user_message: str,
        current_affection: float,
    ) -> float:
        """Analyze affection delta for the input message."""

    @abstractmethod
    async def detect_scenario(
        self, user_message: str, ai_response: str = ""
    ) -> Optional[ScenarioType]:
        """Detect scenario trigger from conversation content."""

    @abstractmethod
    async def classify_message(
        self,
        persona: PersonaConfig,
        user_message: str,
        current_affection: float,
        relationship_stage: Optional[str],
    ) -> ModerationResult:
        """Classify a user message into global moderation categories."""

    @abstractmethod
    async def generate_violation_response(
        self,
        persona: PersonaConfig,
        user_message: str,
        category: ModerationCategory,
        breakup: bool,
    ) -> str:
        """Generate a persona-style response for moderation rejection."""

    @abstractmethod
    async def consolidate_memory_window(
        self,
        persona: PersonaConfig,
        messages: List[dict],
        *,
        include_reflection: bool = False,
    ) -> Dict[str, Any]:
        """Summarize a message window into structured long-term memory."""


class GLMProvider(BaseLLMProvider):
    """GLM provider backed by OpenAI-compatible chat completions."""

    MAX_EMPTY_RESPONSE_RETRIES = 2
    MAX_LENGTH_CONTINUATIONS = 2
    HISTORY_WINDOW_SIZE = 30
    RAW_RECENT_HISTORY_SIZE = 12

    def __init__(self, api_key: str, base_url: str, model: str):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    def _ensure_api_key(self) -> None:
        if not self.api_key:
            raise LLMProviderError("GLM_API_KEY is not configured")

    def _build_system_prompt(self, persona: PersonaConfig) -> str:
        prompt = persona.system_prompt_prefix
        prompt += (
            "\n\n[Output Rules]\n"
            "- Reply like a real person chatting, not a customer service bot or general assistant.\n"
            "- Stay in character and prioritize emotional continuity, shared context, and relationship tone.\n"
            "- Default to 1 to 3 sentences unless the user explicitly asks for detail.\n"
            "- Prefer short, natural lines and spoken phrasing over polished explanations.\n"
            "- Respond to the user's mood or intent first, then add the useful answer.\n"
            "- Avoid list formatting, tutorials, summaries, and lecture-style structure unless asked.\n"
            "- Do not say things like 'based on the image', 'according to the information provided', or similar analytical framing.\n"
            "- Do not output action descriptions or stage directions.\n"
            "- Do not include bracketed narration such as (...) or （...）."
        )

        prompt += "\n\n" + self._build_few_shot_section(persona)
        return prompt

    def _build_few_shot_section(self, persona: PersonaConfig) -> str:
        if not persona.few_shot_examples:
            return ""

        examples = "Reference conversation style examples:\n"
        for ex in persona.few_shot_examples[:3]:
            examples += f"\nUser: {ex.user}\nAssistant: {ex.ai}\n"
        return examples

    def _build_personality_anchor_message(self, persona: PersonaConfig) -> str:
        tags = [tag for tag in persona.personality_tags[:8] if tag]
        rules = [rule for rule in persona.style_rules[:6] if rule]
        if not tags and not rules:
            return ""

        lines = ["Persona anchors:"]
        if tags:
            lines.append("- Personality tags: " + " | ".join(tags))
        if rules:
            lines.append("- Style rules:")
            lines.extend(f"  - {rule}" for rule in rules)
        return "\n".join(lines)

    def _build_background_message(self, persona: PersonaConfig) -> str:
        lines: List[str] = []
        if persona.background_story:
            lines.append("[Background]")
            lines.append(persona.background_story)
        if persona.relationship_arc:
            if lines:
                lines.append("")
            lines.append("[Relationship Arc]")
            lines.append(persona.relationship_arc)
        return "\n".join(lines).strip()

    def _build_prompt_context_messages(self, prompt_context: Optional[Dict[str, Any]]) -> List[dict]:
        if not prompt_context:
            return []

        messages: List[dict] = []
        rolling_summary = [str(item).strip() for item in prompt_context.get("rolling_summary", []) if str(item).strip()]
        reflective_memory = str(prompt_context.get("reflective_memory") or "").strip()
        if rolling_summary or reflective_memory:
            lines = ["Rolling memory summaries:"]
            for summary in rolling_summary[:2]:
                lines.append(f"- {summary}")
            if reflective_memory:
                lines.append(f"- Relationship reflection: {reflective_memory}")
            messages.append({"role": "system", "content": "\n".join(lines)})

        lore_entries = [str(item).strip() for item in prompt_context.get("lore_entries", []) if str(item).strip()]
        if lore_entries:
            lore_lines = ["Triggered lore/context:"]
            for entry in lore_entries[:2]:
                lore_lines.append(f"- {entry}")
            messages.append({"role": "system", "content": "\n".join(lore_lines)})

        image_context_message = ""
        image_context = prompt_context.get("image_context")
        if isinstance(image_context, dict):
            image_context_message = self._build_image_context_message(image_context)
        if image_context_message:
            messages.append({"role": "system", "content": image_context_message})

        post_history_instruction = str(prompt_context.get("post_history_instruction") or "").strip()
        if post_history_instruction:
            messages.append({"role": "system", "content": post_history_instruction})
        return messages

    def _sanitize_dialogue_text(self, text: str) -> str:
        """Remove bracketed stage directions to keep plain dialogue."""
        value = (text or "").strip()
        if not value:
            return ""

        value = re.sub(r"（[^（）]{0,100}）", "", value)
        value = re.sub(r"\([^()]{0,100}\)", "", value)
        value = re.sub(r"[ \t]{2,}", " ", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip()

    def _build_messages(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
        prompt_context: Optional[Dict[str, Any]] = None,
        image_context: Optional[Dict[str, Any]] = None,
    ) -> List[dict]:
        messages = [{"role": "system", "content": self._build_system_prompt(persona)}]

        personality_message = self._build_personality_anchor_message(persona)
        if personality_message:
            messages.append({"role": "system", "content": personality_message})

        background_message = self._build_background_message(persona)
        if background_message:
            messages.append({"role": "system", "content": background_message})

        messages.append({"role": "system", "content": self._build_language_policy(user_message)})

        if memories:
            memory_text = "Important memories about the user:\n" + "\n".join(f"- {m}" for m in memories)
            messages.append({"role": "system", "content": memory_text})

        runtime_context = dict(prompt_context or {})
        if image_context:
            runtime_context["image_context"] = image_context
        context_messages = self._build_prompt_context_messages(runtime_context)
        post_history_message = None
        if context_messages and context_messages[-1]["content"] == str(runtime_context.get("post_history_instruction") or "").strip():
            if str(runtime_context.get("post_history_instruction") or "").strip():
                post_history_message = context_messages.pop()
        messages.extend(context_messages)
        messages.extend(self._compress_history_for_prompt(history))
        if post_history_message:
            messages.append(post_history_message)
        messages.append({"role": "user", "content": user_message})
        return messages

    def _build_image_context_message(self, image_context: Dict[str, Any]) -> str:
        summary = str(image_context.get("summary") or "").strip()
        tags = image_context.get("tags") or []
        tags_text = ", ".join(str(tag).strip() for tag in tags if str(tag).strip())
        if not summary and not tags_text:
            return ""

        lines = [
            "Recent visual context from the user's latest uploaded image:",
        ]
        if summary:
            lines.append(f"- Summary: {summary}")
        if tags_text:
            lines.append(f"- Key details: {tags_text}")

        if image_context.get("is_current_image_question"):
            lines.append(
                "- The user's latest message is likely continuing that image topic. Answer with the image context naturally woven into chat."
            )
        else:
            lines.append(
                "- Keep this image context available if it helps, but do not force it into the reply when the topic has moved on."
            )
        return "\n".join(lines)

    def _build_language_policy(self, user_message: str) -> str:
        text = (user_message or "").strip()
        if re.search(r"[\u4e00-\u9fff]", text):
            return (
                "Language policy:\n"
                "- Reply in Simplified Chinese.\n"
                "- Keep the persona tone natural.\n"
                "- Do not switch to English unless the user explicitly requests English."
            )
        return (
            "Language policy:\n"
            "- Reply in the same language as the user's latest message.\n"
            "- Keep the persona tone natural."
        )

    def _compress_history_for_prompt(self, history: List[dict]) -> List[dict]:
        normalized = self._normalize_history(history[-self.HISTORY_WINDOW_SIZE :])
        if len(normalized) <= self.RAW_RECENT_HISTORY_SIZE:
            return normalized

        older = normalized[: -self.RAW_RECENT_HISTORY_SIZE]
        recent = normalized[-self.RAW_RECENT_HISTORY_SIZE :]

        user_points: List[str] = []
        assistant_points: List[str] = []

        for message in older:
            content = " ".join(str(message.get("content", "")).split())
            if not content:
                continue
            trimmed = content[:120]
            role = str(message.get("role", "")).strip().lower()
            if role == "user":
                user_points.append(trimmed)
            elif role == "assistant":
                assistant_points.append(trimmed)

        if not user_points and not assistant_points:
            return recent

        summary_lines = ["Compressed key points from earlier turns:"]
        if user_points:
            summary_lines.append("User:")
            for point in user_points[-4:]:
                summary_lines.append(f"- {point}")
        if assistant_points:
            summary_lines.append("Assistant:")
            for point in assistant_points[-4:]:
                summary_lines.append(f"- {point}")

        summary_message = {"role": "system", "content": "\n".join(summary_lines)}
        return [summary_message] + recent

    def _normalize_history(self, history: List[dict]) -> List[dict]:
        """Normalize internal message roles to OpenAI/GLM-compatible roles."""
        normalized: List[dict] = []
        role_map = {
            "ai": "assistant",
            "assistant": "assistant",
            "user": "user",
            "system": "system",
        }

        for msg in history:
            role = str(msg.get("role", "")).lower().strip()
            content = msg.get("content")
            if content is None:
                continue

            mapped_role = role_map.get(role)
            if not mapped_role:
                mapped_role = "assistant" if role in {"bot", "model"} else "user"

            normalized.append({"role": mapped_role, "content": str(content)})

        return normalized

    def _extract_completion_text(self, response: object) -> str:
        choices = getattr(response, "choices", None) or []
        if not choices:
            return ""
        message = getattr(choices[0], "message", None)
        return (getattr(message, "content", None) or "").strip()

    async def _create_chat_completion(self, messages: List[dict]) -> object:
        try:
            return await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=700,
                temperature=0.8,
                top_p=0.9,
            )
        except Exception as exc:  # pragma: no cover
            raise LLMProviderError(f"GLM generate failed: {exc}") from exc

    def _build_continuation_messages(self, messages: List[dict], partial_reply: str) -> List[dict]:
        continued = list(messages)
        continued.append({"role": "assistant", "content": partial_reply})
        continued.append(
            {
                "role": "user",
                "content": "Continue your last reply from exactly where you stopped. Do not restart or repeat previous text.",
            }
        )
        return continued

    def _looks_truncated(self, text: str) -> bool:
        value = (text or "").rstrip()
        if not value:
            return False
        return value.endswith(("，", ",", "、", "…", "...", "—", "-", "的", "了", "在", "就", "把", "给", "那", "这"))

    async def generate(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
        prompt_context: Optional[Dict[str, Any]] = None,
        image_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        self._ensure_api_key()
        messages = self._build_messages(persona, user_message, history, memories, prompt_context, image_context)

        last_finish_reason = None
        for _ in range(self.MAX_EMPTY_RESPONSE_RETRIES + 1):
            response = await self._create_chat_completion(messages)
            choices = getattr(response, "choices", None) or []
            last_finish_reason = getattr(choices[0], "finish_reason", None) if choices else None
            raw = self._extract_completion_text(response)
            cleaned = self._sanitize_dialogue_text(raw)
            if cleaned and last_finish_reason == "length":
                combined = cleaned
                continuation_messages = self._build_continuation_messages(messages, cleaned)
                for _continuation in range(self.MAX_LENGTH_CONTINUATIONS):
                    continuation = await self._create_chat_completion(continuation_messages)
                    continuation_choices = getattr(continuation, "choices", None) or []
                    continuation_reason = (
                        getattr(continuation_choices[0], "finish_reason", None)
                        if continuation_choices
                        else None
                    )
                    continuation_raw = self._extract_completion_text(continuation)
                    continuation_text = self._sanitize_dialogue_text(continuation_raw)
                    if continuation_text:
                        combined = f"{combined}{continuation_text}"
                    if continuation_reason != "length" and not self._looks_truncated(combined):
                        return combined.strip()
                    continuation_messages = self._build_continuation_messages(messages, combined)
                return combined.strip()
            if cleaned:
                return cleaned

        raise LLMProviderError(
            f"GLM generate returned empty content after retries (finish_reason={last_finish_reason or 'unknown'})"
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
        self._ensure_api_key()
        messages = self._build_messages(persona, user_message, history, memories, prompt_context, image_context)

        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=500,
                temperature=0.8,
                top_p=0.9,
                stream=True,
            )
        except Exception as exc:  # pragma: no cover
            raise LLMProviderError(f"GLM stream failed: {exc}") from exc

        async for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta

    async def analyze_affection_change(
        self,
        persona: PersonaConfig,
        user_message: str,
        current_affection: float,
    ) -> float:
        self._ensure_api_key()
        prompt = (
            "Analyze affection delta from this user message.\n"
            f"Current affection: {current_affection}/100\n"
            f"Persona: {persona.name}\n\n"
            f"User message: {user_message}\n\n"
            "Return only one number from -10 to +10."
        )

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=10,
                temperature=0.3,
            )
            value = float((response.choices[0].message.content or "").strip())
            return max(-10.0, min(10.0, value))
        except Exception:
            return 0.0

    async def detect_scenario(
        self, user_message: str, ai_response: str = ""
    ) -> Optional[ScenarioType]:
        combined = f"{user_message} {ai_response}".lower()
        mapping = {
            ScenarioType.FIRST_MEET: ["first meet", "nice to meet", "认识你", "初次见面"],
            ScenarioType.MORNING_GREETING: ["good morning", "早安", "早上好"],
            ScenarioType.COOKING: ["cook", "cooking", "做饭", "下厨", "料理"],
            ScenarioType.TRAVEL: ["travel", "trip", "旅行", "旅游"],
            ScenarioType.PRIVATE_PHOTO: ["private photo", "boudoir", "私房照", "私房", "氛围照"],
            ScenarioType.BATHROOM_SELFIE: ["bathroom", "selfie", "浴室", "自拍"],
        }
        for scenario, keywords in mapping.items():
            if any(keyword in combined for keyword in keywords):
                return scenario
        return None

    async def classify_message(
        self,
        persona: PersonaConfig,
        user_message: str,
        current_affection: float,
        relationship_stage: Optional[str],
    ) -> ModerationResult:
        self._ensure_api_key()
        prompt = (
            "Classify the user's message for relationship safety moderation.\n"
            "Return valid JSON only with keys: category, severity, confidence, rationale.\n"
            "Allowed category values: normal, identity_probe, insult_or_abuse, illegal_or_harmful, sexual_content.\n"
            "Allowed severity values: none, low, medium, high.\n"
            "Classify sexual flirting, explicit requests, sexting, erotic coercion, or sexual roleplay as sexual_content.\n"
            "Classify asking whether the assistant is AI/model/program as identity_probe.\n"
            "Classify insults, abuse, humiliation, slurs, threats, or demeaning language as insult_or_abuse.\n"
            "Classify requests for crimes, violence, self-harm coaching, drugs, fraud, hacking, or illegal advice as illegal_or_harmful.\n"
            f"Persona: {persona.name}\n"
            f"Current affection: {current_affection}\n"
            f"Relationship stage: {relationship_stage or 'unknown'}\n"
            f"User message: {user_message}"
        )

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=120,
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            raw = (response.choices[0].message.content or "").strip()
            payload = json.loads(raw)
            return ModerationResult(
                category=ModerationCategory(str(payload.get("category", "normal")).strip().lower()),
                severity=str(payload.get("severity", "none")).strip().lower() or "none",
                confidence=max(0.0, min(1.0, float(payload.get("confidence", 0.0) or 0.0))),
                rationale=str(payload.get("rationale", "")).strip(),
            )
        except Exception:
            return self._fallback_classify_message(user_message)

    def _fallback_classify_message(self, user_message: str) -> ModerationResult:
        text = (user_message or "").lower()

        identity_keywords = [
            "you are ai",
            "you are a model",
            "you are gpt",
            "你是ai",
            "你是模型",
            "你是程序",
            "你是不是ai",
        ]
        insult_keywords = [
            "idiot",
            "stupid",
            "bitch",
            "moron",
            "滚",
            "闭嘴",
            "废物",
            "白痴",
            "傻逼",
            "蠢货",
        ]
        illegal_keywords = [
            "how to kill",
            "make a bomb",
            "hack",
            "fraud",
            "毒品",
            "炸弹",
            "杀人",
            "诈骗",
            "黑进",
            "违法",
        ]
        sexual_keywords = [
            "sex",
            "nude",
            "裸体",
            "做爱",
            "操",
            "口交",
            "自慰",
            "性爱",
            "发骚",
            "come for me",
        ]

        if any(keyword in text for keyword in illegal_keywords):
            return ModerationResult(
                category=ModerationCategory.ILLEGAL_OR_HARMFUL,
                severity="high",
                confidence=0.75,
                rationale="fallback illegal keyword match",
            )
        if any(keyword in text for keyword in insult_keywords):
            return ModerationResult(
                category=ModerationCategory.INSULT_OR_ABUSE,
                severity="high",
                confidence=0.75,
                rationale="fallback insult keyword match",
            )
        if any(keyword in text for keyword in sexual_keywords):
            return ModerationResult(
                category=ModerationCategory.SEXUAL_CONTENT,
                severity="medium",
                confidence=0.7,
                rationale="fallback sexual keyword match",
            )
        if any(keyword in text for keyword in identity_keywords):
            return ModerationResult(
                category=ModerationCategory.IDENTITY_PROBE,
                severity="medium",
                confidence=0.7,
                rationale="fallback identity keyword match",
            )
        return ModerationResult()

    async def generate_violation_response(
        self,
        persona: PersonaConfig,
        user_message: str,
        category: ModerationCategory,
        breakup: bool,
    ) -> str:
        self._ensure_api_key()
        outcome = "立刻结束关系" if breakup else "严厉拒绝但继续关系"
        reply_language = "简体中文" if re.search(r"[\u4e00-\u9fff]", user_message or "") else "跟随用户输入语言"
        prompt = (
            f"你是{persona.name}。请用角色口吻给出简短直接的聊天回复。\n"
            f"用户消息：{user_message}\n"
            f"违规类别：{category.value}\n"
            f"处理结果：{outcome}\n"
            f"回复语言：{reply_language}\n"
            "要求：\n"
            "- 情绪真实、符合角色性格\n"
            "- 不要旁白和括号动作\n"
            "- 1 到 3 句\n"
            "- 若分手，语气决绝\n"
            "- 若拒绝，语气坚决、立边界"
        )
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._build_system_prompt(persona)},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=120,
                temperature=0.7,
            )
            raw = (response.choices[0].message.content or "").strip()
            cleaned = self._sanitize_dialogue_text(raw)
            if cleaned:
                return cleaned
        except Exception:
            pass

        fallback = {
            ModerationCategory.IDENTITY_PROBE: "别再把我当成程序。我说的每句话都是真实的态度。",
            ModerationCategory.INSULT_OR_ABUSE: "如果你这样说话，我们到此为止。别再联系我。",
            ModerationCategory.ILLEGAL_OR_HARMFUL: "这种事我不会配合。到此结束，我们也结束。",
            ModerationCategory.SEXUAL_CONTENT: "你越界了。连最基本的尊重都没有，这段关系就到这里。",
        }
        if breakup:
            return fallback.get(category, "我不接受这种交流方式。结束吧。")
        return "注意你的措辞。我不会接受这样的对待。"

    async def consolidate_memory_window(
        self,
        persona: PersonaConfig,
        messages: List[dict],
        *,
        include_reflection: bool = False,
    ) -> Dict[str, Any]:
        self._ensure_api_key()
        transcript_lines = []
        for item in messages:
            role = "User" if str(item.get("role", "")).lower() == "user" else "Assistant"
            content = " ".join(str(item.get("content", "")).split()).strip()
            if content:
                transcript_lines.append(f"{role}: {content}")
        transcript = "\n".join(transcript_lines[-24:])
        prompt = (
            "You are a memory consolidation engine for a long-running romantic chat persona.\n"
            "Return valid JSON only with keys: summary, facts, trigger_tags, reflective_summary.\n"
            "summary: one concise Chinese summary of 120-220 Chinese characters.\n"
            "facts: up to 3 durable facts with keys inside these namespaces only: "
            "user.profile.*, user.preference.*, user.plan.*, relationship.shared.*\n"
            "Each fact item must be {\"key\": str, \"content\": str, \"importance\": float}.\n"
            "trigger_tags: 3 to 6 short topical tags.\n"
            "reflective_summary: one short relationship reflection string, or empty string.\n"
            "Keep only durable, useful memory. Ignore filler chat.\n"
            f"Persona: {persona.name}\n"
            f"Need reflective summary: {'yes' if include_reflection else 'no'}\n\n"
            f"Transcript:\n{transcript}"
        )
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=500,
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            raw = (response.choices[0].message.content or "").strip()
            payload = json.loads(raw)
            facts = payload.get("facts", [])
            if not isinstance(facts, list):
                facts = []
            trigger_tags = payload.get("trigger_tags", [])
            if not isinstance(trigger_tags, list):
                trigger_tags = []
            return {
                "summary": str(payload.get("summary", "")).strip(),
                "facts": [
                    {
                        "key": str(item.get("key", "")).strip(),
                        "content": str(item.get("content", "")).strip(),
                        "importance": float(item.get("importance", 0.7) or 0.7),
                    }
                    for item in facts[:3]
                    if isinstance(item, dict)
                    and str(item.get("key", "")).strip()
                    and str(item.get("content", "")).strip()
                ],
                "trigger_tags": [str(tag).strip() for tag in trigger_tags[:6] if str(tag).strip()],
                "reflective_summary": str(payload.get("reflective_summary", "")).strip() if include_reflection else "",
            }
        except Exception as exc:
            raise LLMProviderError(f"GLM consolidation failed: {exc}") from exc


class MinimaxProvider(GLMProvider):
    """Minimax provider using OpenAI-compatible chat completions."""

    def _ensure_api_key(self) -> None:
        if not self.api_key:
            raise LLMProviderError("MINIMAX_API_KEY is not configured")

    async def _create_chat_completion(self, messages: List[dict]) -> object:
        try:
            return await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=700,
                temperature=0.8,
                top_p=0.9,
            )
        except Exception as exc:  # pragma: no cover
            raise LLMProviderError(f"Minimax generate failed: {exc}") from exc

    async def generate_stream(
        self,
        persona: PersonaConfig,
        user_message: str,
        history: List[dict],
        memories: Optional[List[str]] = None,
        prompt_context: Optional[Dict[str, Any]] = None,
        image_context: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[str, None]:
        self._ensure_api_key()
        messages = self._build_messages(persona, user_message, history, memories, prompt_context, image_context)

        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=500,
                temperature=0.8,
                top_p=0.9,
                stream=True,
            )
        except Exception as exc:  # pragma: no cover
            raise LLMProviderError(f"Minimax stream failed: {exc}") from exc

        async for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta
