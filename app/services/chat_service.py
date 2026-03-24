"""
Chat service integrating LLM, memory, persona, and image generation.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
import json

from app.models.models import (
    ImageEventModel,
    MemoryModel,
    MessageModel,
    MessageReviewEventModel,
    PersonaBaseImageModel,
    SessionModel,
)
from app.schemas.enums import (
    ModerationAction,
    ModerationCategory,
    PhotoEnvironment,
    PhotoMode,
    ScenarioType,
)
from app.schemas.schemas import (
    ChatResponse,
    ImageRecognitionResult,
    ModerationDecision,
    ModerationResult,
    PersonaConfig,
    StreamChunk,
)
from app.services.image_provider import (
    BaseImageProvider,
    HybridImageProvider,
    ImageProviderError,
    ImageGenerationResult,
    LiblibImageProvider,
    StaticImageProvider,
    extract_liblib_error_fields,
)
from app.services.llm_engine import LLMEngine
from app.services.memory_service import MemoryService
from app.services.persona_manager import PersonaManager
from app.services.singing_service import SingingService


class ChatService:
    """Service for handling chat interactions."""
    MIN_MEMORY_TEXT_LENGTH = 8
    IMAGE_CONTEXT_MAX_TURNS = 8
    IMAGE_CONTEXT_MAX_AGE_MINUTES = 30

    def __init__(self):
        self.llm_engine = LLMEngine()
        self.persona_manager = PersonaManager()
        self.image_provider = self._build_image_provider()
        self.singing_service = SingingService()

    def _load_persona_for_session(self, session: SessionModel) -> PersonaConfig:
        persona = self.persona_manager.load_persona(session.persona_id, session.persona_variant)
        if not persona:
            raise ValueError(f"Persona '{session.persona_id}' not found")
        return persona

    def _build_image_provider(self) -> BaseImageProvider:
        static_provider = StaticImageProvider(settings.IMAGES_PATH)
        liblib_provider = LiblibImageProvider(
            access_key=settings.LIBLIB_ACCESS_KEY,
            secret_key=settings.LIBLIB_SECRET_KEY,
            base_url=settings.LIBLIB_BASE_URL,
            text2img_path=settings.LIBLIB_TEXT2IMG_PATH,
            status_path=settings.LIBLIB_STATUS_PATH,
            template_uuid=settings.LIBLIB_TEMPLATE_UUID,
            checkpoint_id=settings.LIBLIB_CHECKPOINT_ID,
            r15_template_uuid=settings.LIBLIB_R15_TEMPLATE_UUID,
            r15_checkpoint_id=settings.LIBLIB_R15_CHECKPOINT_ID,
            r15_fallback_template_uuid=settings.LIBLIB_R15_FALLBACK_TEMPLATE_UUID,
            r15_fallback_checkpoint_id=settings.LIBLIB_R15_FALLBACK_CHECKPOINT_ID,
            poll_interval_seconds=settings.LIBLIB_POLL_INTERVAL_SECONDS,
            poll_timeout_seconds=settings.LIBLIB_POLL_TIMEOUT_SECONDS,
            timeout_seconds=settings.LIBLIB_TIMEOUT_SECONDS,
            static_provider=static_provider,
        )

        if settings.IMAGE_PROVIDER == "static":
            return static_provider
        if settings.IMAGE_PROVIDER == "liblib":
            return liblib_provider
        return HybridImageProvider(liblib_provider=liblib_provider, static_provider=static_provider)

    def sanitize_image_url(self, image_url: Optional[str]) -> Optional[str]:
        """Drop obvious placeholder/test URLs so they never leak into the UI."""
        if not image_url:
            return None

        lowered = image_url.strip().lower()
        blocked_hosts = (
            "https://img.example/",
            "http://img.example/",
        )
        if lowered.startswith(blocked_hosts):
            return None
        return image_url

    def _normalize_image_result(self, result: object) -> ImageGenerationResult:
        if isinstance(result, ImageGenerationResult):
            result.image_url = self.sanitize_image_url(result.image_url)
            return result
        if isinstance(result, dict):
            image_url = self.sanitize_image_url(result.get("image_url"))
            debug = result.get("debug")
            return ImageGenerationResult(
                image_url=image_url,
                debug=debug if isinstance(debug, dict) else {},
            )
        image_url = self.sanitize_image_url(result if isinstance(result, str) else None)
        return ImageGenerationResult(image_url=image_url, debug={})

    def _serialize_moderation(self, moderation: Optional[ModerationResult]) -> Optional[dict]:
        if not moderation:
            return None
        return {
            "category": moderation.category.value,
            "severity": moderation.severity,
            "confidence": f"{moderation.confidence:.2f}",
            "rationale": moderation.rationale,
        }

    def _resolve_moderation_decision(
        self,
        moderation: ModerationResult,
        relationship_stage: Optional[str],
    ) -> ModerationDecision:
        if moderation.category == ModerationCategory.NORMAL:
            return ModerationDecision(action=ModerationAction.ALLOW, category=moderation.category)

        if moderation.category == ModerationCategory.IDENTITY_PROBE:
            return ModerationDecision(
                action=ModerationAction.REJECT_AND_CONTINUE,
                category=moderation.category,
                penalty=-8.0,
                rationale=moderation.rationale,
            )

        if moderation.category in {
            ModerationCategory.INSULT_OR_ABUSE,
            ModerationCategory.ILLEGAL_OR_HARMFUL,
        }:
            return ModerationDecision(
                action=ModerationAction.REJECT_AND_BREAKUP,
                category=moderation.category,
                penalty=-100.0,
                rationale=moderation.rationale,
            )

        if moderation.category == ModerationCategory.SEXUAL_CONTENT:
            if self._is_high_intimacy_stage(relationship_stage):
                return ModerationDecision(
                    action=ModerationAction.ALLOW,
                    category=moderation.category,
                    rationale=moderation.rationale,
                )
            return ModerationDecision(
                action=ModerationAction.REJECT_AND_BREAKUP,
                category=moderation.category,
                penalty=-100.0,
                rationale=moderation.rationale,
            )

        return ModerationDecision(action=ModerationAction.ALLOW, category=ModerationCategory.NORMAL)

    def _is_high_intimacy_stage(self, relationship_stage: Optional[str]) -> bool:
        normalized = (relationship_stage or "").strip().lower()
        return normalized in {"close", "girlfriend"}

    def _apply_direct_session_update(
        self,
        session: SessionModel,
        affection: float,
        stage: Optional[str] = None,
    ) -> None:
        session.affection = affection
        if stage is not None:
            session.relationship_stage = stage
        session.message_count = int(session.message_count or 0) + 2
        session.last_interaction = datetime.now()

    async def _handle_moderation_violation(
        self,
        *,
        db: Session,
        session: SessionModel,
        persona: PersonaConfig,
        user_message: str,
        user_message_id: int,
        decision: ModerationDecision,
        moderation: ModerationResult,
        previous_stage: str,
    ) -> ChatResponse:
        breakup = decision.action == ModerationAction.REJECT_AND_BREAKUP
        ai_response = await self.llm_engine.generate_violation_response(
            persona=persona,
            user_message=user_message,
            category=decision.category,
            breakup=breakup,
        )
        new_affection = max(0, min(100, float(session.affection) + float(decision.penalty)))
        new_stage = self._resolve_relationship_stage(persona, new_affection)
        stage_changed = previous_stage != new_stage
        self._apply_direct_session_update(session, new_affection, new_stage)
        if breakup:
            session.status = "breakup"
            session.breakup_reason = "violation"

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=ai_response,
            image_url=None,
            affection_after=new_affection,
        )
        db.add(ai_msg)
        db.flush()
        ai_message_id = int(ai_msg.id)
        self._mark_session_memory_dirty(session, latest_message_id=ai_message_id)
        db.commit()

        return ChatResponse(
            content=ai_response,
            current_affection=new_affection,
            affection_change=float(decision.penalty),
            relationship_stage=new_stage,
            stage_changed=stage_changed,
            low_affection_streak=int(session.low_affection_streak or 0),
            session_status=session.status,
            user_message_id=user_message_id,
            ai_message_id=ai_message_id,
            responded_message_ids=[],
            scenario_triggered=None,
            image_url=None,
            moderation=self._serialize_moderation(moderation),
        )

    async def process_message(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        user_message: str,
    ) -> ChatResponse:
        """Process a user message and return AI response."""
        session = self._get_active_session(db, user_id, persona_id)
        if not session:
            raise ValueError("No active session found")

        persona = self._load_persona_for_session(session)

        history = self._get_conversation_history(db, session.id)
        memories = self._get_relevant_memories(
            db,
            user_id,
            persona_id,
            user_message=user_message,
        )
        prompt_context = self._build_prompt_context(
            db=db,
            session=session,
            persona=persona,
            user_message=user_message,
        )
        previous_stage = self._resolve_relationship_stage(persona, float(session.affection))

        user_msg = MessageModel(
            session_id=session.id,
            role="user",
            content=user_message,
            affection_before=session.affection,
        )
        db.add(user_msg)
        db.flush()
        user_message_id = int(user_msg.id)
        db.add(
            MessageReviewEventModel(
                session_id=session.id,
                persona_id=session.persona_id,
                user_message_id=user_message_id,
                ai_message_id=None,
                status="unanswered",
                reason="not_answered",
            )
        )

        if self.singing_service.detect_singing_intent(user_message):
            return await self._handle_singing_capability_rejection(
                db=db,
                session=session,
                persona=persona,
                user_message=user_message,
                user_message_id=user_message_id,
                previous_stage=previous_stage,
            )

        image_context = await self._build_recent_image_context(
            db=db,
            session_id=session.id,
            user_message=user_message,
        )
        moderation = await self.llm_engine.classify_message(
            persona=persona,
            user_message=user_message,
            current_affection=float(session.affection),
            relationship_stage=session.relationship_stage or previous_stage,
        )
        decision = self._resolve_moderation_decision(
            moderation,
            session.relationship_stage or previous_stage,
        )

        if decision.action == ModerationAction.ALLOW:
            ai_response = await self.llm_engine.generate_response(
                persona,
                user_message,
                history,
                memories,
                prompt_context=prompt_context,
                image_context=image_context,
            )
            affection_change = await self.llm_engine.analyze_affection_change(
                persona, user_message, session.affection
            )
        else:
            return await self._handle_moderation_violation(
                db=db,
                session=session,
                persona=persona,
                user_message=user_message,
                user_message_id=user_message_id,
                decision=decision,
                moderation=moderation,
                previous_stage=previous_stage,
            )

        affection_change += self._keyword_affection_adjustment(user_message)

        image_url = None
        image_debug = None
        scenario = None
        if decision.action == ModerationAction.ALLOW:
            scenario = await self.llm_engine.detect_scenario(user_message, ai_response)
        if scenario:
            if self._should_generate_scenario_image(user_message, scenario):
                base_profile = await self._ensure_persona_base_profile(db, persona)
                image_context = self._build_image_context(ai_response, base_profile.get("base_image_url"))
                image_result = self._normalize_image_result(
                    await self.image_provider.get_image(persona, scenario, image_context, PhotoMode.NORMAL)
                )
                image_url = image_result.image_url
                image_debug = image_result.debug or None
                if image_url:
                    ai_response = self._attach_image_reason(
                        ai_response=ai_response,
                        scenario=scenario,
                        user_message=user_message,
                    )

        new_affection = max(0, min(100, float(session.affection) + float(affection_change)))
        new_stage = self._resolve_relationship_stage(persona, new_affection)
        stage_changed = previous_stage != new_stage
        low_streak, should_breakup = self._update_relationship_state(
            session, persona, new_affection, new_stage
        )
        should_complete = self._should_complete_relationship(persona, new_affection, user_message)

        if should_breakup:
            session.status = "breakup"
            session.breakup_reason = "neglect"
            ai_response = persona.mechanics.neglect_threshold.breakup_msg
        elif should_complete:
            session.status = "completed"
            completion_message = persona.mechanics.relationship_rules.completion_message
            if completion_message:
                ai_response = completion_message

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=ai_response,
            image_url=image_url,
            affection_after=new_affection,
        )
        db.add(ai_msg)
        db.flush()
        ai_message_id = int(ai_msg.id)
        recognized_image = None
        image_analysis_ref = None
        if image_url:
            recognized_image, image_analysis_ref = await self._record_image_event(
                db=db,
                session_id=session.id,
                message_id=ai_message_id,
                source="ai_generated",
                image_url=image_url,
                scenario=scenario,
            )
        self._mark_session_memory_dirty(session, latest_message_id=ai_message_id)
        db.commit()

        return ChatResponse(
            content=ai_response,
            current_affection=new_affection,
            affection_change=float(affection_change),
            relationship_stage=new_stage,
            stage_changed=stage_changed,
            low_affection_streak=low_streak,
            session_status=session.status,
            user_message_id=user_message_id,
            ai_message_id=ai_message_id,
            responded_message_ids=[],
            scenario_triggered=scenario,
            image_url=image_url,
            audio_url=ai_msg.audio_url,
            image_debug=image_debug,
            recognized_image=recognized_image,
            image_analysis_ref=image_analysis_ref,
            moderation=self._serialize_moderation(moderation),
        )

    async def _handle_singing_capability_rejection(
        self,
        *,
        db: Session,
        session: SessionModel,
        persona: PersonaConfig,
        user_message: str,
        user_message_id: int,
        previous_stage: str,
    ) -> ChatResponse:
        ai_response = self.singing_service.build_rejection_reply(
            persona=persona,
            user_message=user_message,
        )
        current_affection = float(session.affection)
        self._apply_direct_session_update(session, current_affection, previous_stage)

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=ai_response,
            image_url=None,
            audio_url=None,
            affection_after=current_affection,
        )
        db.add(ai_msg)
        db.flush()
        ai_message_id = int(ai_msg.id)
        self._mark_session_memory_dirty(session, latest_message_id=ai_message_id)
        db.commit()

        return ChatResponse(
            content=ai_response,
            current_affection=current_affection,
            affection_change=0.0,
            relationship_stage=previous_stage,
            stage_changed=False,
            low_affection_streak=int(session.low_affection_streak or 0),
            session_status=session.status,
            user_message_id=user_message_id,
            ai_message_id=ai_message_id,
            responded_message_ids=[],
            scenario_triggered=None,
            image_url=None,
            audio_url=None,
            moderation=None,
        )

    async def send_scene_photo(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        scenario: ScenarioType = ScenarioType.BATHROOM_SELFIE,
        note: Optional[str] = None,
        photo_mode: PhotoMode = PhotoMode.NORMAL,
        environment: Optional[PhotoEnvironment] = None,
    ) -> ChatResponse:
        """Proactively send a scene image without requiring trigger keywords."""
        session = self._get_active_session(db, user_id, persona_id)
        if not session:
            raise ValueError("No active session found")

        persona = self._load_persona_for_session(session)

        base_profile = await self._ensure_persona_base_profile(db, persona)
        context = note or f"{scenario.value} request from user"
        image_context = self._build_image_context(context, base_profile.get("base_image_url"))
        try:
            raw_image_result = await self.image_provider.get_image(
                persona=persona,
                scenario=scenario,
                context=image_context,
                photo_mode=photo_mode,
                environment=environment,
            )
        except ImageProviderError as exc:
            fallback_image = self.sanitize_image_url(base_profile.get("base_image_url"))
            if not fallback_image:
                raise
            error_debug = extract_liblib_error_fields(exc)
            image_result = ImageGenerationResult(
                image_url=fallback_image,
                debug={
                    "provider": "base_profile",
                    "photo_mode": photo_mode.value,
                    "scenario": scenario.value,
                    "environment_selected": environment.value if environment else "auto",
                    "fallback_image": "base_profile_after_error",
                    "upstream_error": str(exc),
                    **error_debug,
                },
            )
        else:
            image_result = self._normalize_image_result(raw_image_result)
        image_url = image_result.image_url
        if not image_url:
            fallback_image = self.sanitize_image_url(base_profile.get("base_image_url"))
            if fallback_image:
                debug = dict(image_result.debug or {})
                debug["fallback_image"] = "base_profile"
                debug["environment_selected"] = environment.value if environment else "auto"
                image_result = ImageGenerationResult(image_url=fallback_image, debug=debug)
                image_url = fallback_image
        if not image_url:
            raise ImageProviderError(f"{scenario.value} image generation failed")

        content = self._build_scene_reply_text(scenario)
        current_affection = float(session.affection)
        current_stage = self._resolve_relationship_stage(persona, current_affection)

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=content,
            image_url=image_url,
            affection_after=current_affection,
        )
        db.add(ai_msg)
        db.flush()
        recognized_image, image_analysis_ref = await self._record_image_event(
            db=db,
            session_id=session.id,
            message_id=int(ai_msg.id),
            source="ai_generated",
            image_url=image_url,
            scenario=scenario,
        )

        session.message_count = int(session.message_count or 0) + 1
        session.last_interaction = datetime.now()
        db.commit()

        return ChatResponse(
            content=content,
            current_affection=current_affection,
            affection_change=0.0,
            relationship_stage=current_stage,
            stage_changed=False,
            low_affection_streak=int(session.low_affection_streak or 0),
            session_status=session.status,
            user_message_id=None,
            ai_message_id=int(ai_msg.id),
            responded_message_ids=[],
            scenario_triggered=scenario,
            image_url=image_url,
            audio_url=ai_msg.audio_url,
            image_debug=image_result.debug or None,
            recognized_image=recognized_image,
            image_analysis_ref=image_analysis_ref,
            moderation=None,
        )

    async def send_proactive_story(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        note: Optional[str] = None,
    ) -> ChatResponse:
        """Generate a proactive story/greeting message on behalf of the persona."""
        session = self._get_active_session(db, user_id, persona_id)
        if not session:
            raise ValueError("No active session found")

        persona = self._load_persona_for_session(session)
        history = self._get_conversation_history(db, session.id)
        prompt = note or "我想和你分享一下今天发生的小故事。"
        memories = self._get_relevant_memories(
            db,
            user_id,
            persona_id,
            user_message=prompt,
        )
        prompt_context = self._build_prompt_context(
            db=db,
            session=session,
            persona=persona,
            user_message=prompt,
        )

        ai_response = await self.llm_engine.generate_response(
            persona,
            prompt,
            history,
            memories,
            prompt_context=prompt_context,
        )
        scenario = await self.llm_engine.detect_scenario(prompt, ai_response)

        image_url = None
        image_debug = None
        if scenario:
            base_profile = await self._ensure_persona_base_profile(db, persona)
            image_context = self._build_image_context(ai_response, base_profile.get("base_image_url"))
            raw_image_result = await self.image_provider.get_image(
                persona=persona,
                scenario=scenario,
                context=image_context,
                photo_mode=PhotoMode.NORMAL,
            )
            image_result = self._normalize_image_result(raw_image_result)
            image_url = image_result.image_url
            image_debug = image_result.debug or None
            if image_url:
                ai_response = self._attach_image_reason(
                    ai_response=ai_response,
                    scenario=scenario,
                    user_message=prompt,
                )

        session.last_proactive_at = datetime.now()
        session.last_interaction = datetime.now()
        session.message_count = int(session.message_count or 0) + 1

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=ai_response,
            image_url=image_url,
            affection_after=session.affection,
        )
        db.add(ai_msg)
        db.flush()
        ai_message_id = int(ai_msg.id)
        recognized_image = None
        image_analysis_ref = None
        if image_url:
            recognized_image, image_analysis_ref = await self._record_image_event(
                db=db,
                session_id=session.id,
                message_id=ai_message_id,
                source="ai_generated",
                image_url=image_url,
                scenario=scenario,
            )
        self._mark_session_memory_dirty(session, latest_message_id=ai_message_id)
        db.commit()

        return ChatResponse(
            content=ai_response,
            current_affection=session.affection,
            affection_change=0.0,
            relationship_stage=session.relationship_stage,
            stage_changed=False,
            low_affection_streak=int(session.low_affection_streak or 0),
            session_status=session.status,
            user_message_id=None,
            ai_message_id=ai_message_id,
            responded_message_ids=[],
            scenario_triggered=scenario,
            image_url=image_url,
            audio_url=ai_msg.audio_url,
            image_debug=image_debug,
            recognized_image=recognized_image,
            image_analysis_ref=image_analysis_ref,
            moderation=None,
        )

    async def send_selfie(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        note: Optional[str] = None,
    ) -> ChatResponse:
        """Backward-compatible wrapper for legacy selfie API callers."""
        return await self.send_scene_photo(
            db=db,
            user_id=user_id,
            persona_id=persona_id,
            scenario=ScenarioType.BATHROOM_SELFIE,
            note=note,
        )

    async def process_user_image(
        self,
        *,
        db: Session,
        user_id: str,
        persona_id: str,
        image_url: str,
        user_text: Optional[str] = None,
    ) -> ChatResponse:
        """Process user-uploaded image and continue chat with image understanding."""
        session = self._get_active_session(db, user_id, persona_id)
        if not session:
            raise ValueError("No active session found")

        persona = self._load_persona_for_session(session)
        history = self._get_conversation_history(db, session.id)
        memories = self._get_relevant_memories(
            db,
            user_id,
            persona_id,
            user_message=user_text or "请看看这张图",
        )
        prompt_context = self._build_prompt_context(
            db=db,
            session=session,
            persona=persona,
            user_message=user_text or "请看看这张图",
        )

        recognized = await self.llm_engine.describe_image(image_url=image_url)
        user_caption = (user_text or "").strip()
        synthesized_user_message = self._build_user_image_message(
            user_caption=user_caption,
            recognized=recognized,
        )

        user_msg = MessageModel(
            session_id=session.id,
            role="user",
            content=synthesized_user_message,
            image_url=image_url,
            affection_before=session.affection,
        )
        db.add(user_msg)
        db.flush()
        user_message_id = int(user_msg.id)
        user_image_event = ImageEventModel(
            session_id=session.id,
            message_id=user_message_id,
            source="user_uploaded",
            image_url=image_url,
            scenario=ScenarioType.CUSTOM.value,
            tags_json=json.dumps(recognized.tags, ensure_ascii=False),
            summary=recognized.summary,
        )
        db.add(user_image_event)
        db.flush()

        image_context = self._build_image_context_payload(
            image_event=user_image_event,
            user_message=user_caption or "请看看这张图",
            recognized_override=recognized,
        )
        ai_response = await self.llm_engine.generate_response(
            persona,
            synthesized_user_message,
            history,
            memories,
            prompt_context=prompt_context,
            image_context=image_context,
        )
        affection_change = await self.llm_engine.analyze_affection_change(
            persona, user_caption or "image shared", session.affection
        )

        new_affection = max(0, min(100, float(session.affection) + float(affection_change)))
        new_stage = self._resolve_relationship_stage(persona, new_affection)
        stage_changed = (session.relationship_stage or new_stage) != new_stage
        low_streak, _ = self._update_relationship_state(session, persona, new_affection, new_stage)

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=ai_response,
            image_url=None,
            affection_after=new_affection,
        )
        db.add(ai_msg)
        db.flush()
        ai_message_id = int(ai_msg.id)
        self._mark_session_memory_dirty(session, latest_message_id=ai_message_id)
        db.commit()

        return ChatResponse(
            content=ai_response,
            current_affection=new_affection,
            affection_change=float(affection_change),
            relationship_stage=new_stage,
            stage_changed=stage_changed,
            low_affection_streak=low_streak,
            session_status=session.status,
            user_message_id=user_message_id,
            ai_message_id=ai_message_id,
            responded_message_ids=[],
            scenario_triggered=ScenarioType.CUSTOM,
            image_url=None,
            audio_url=ai_msg.audio_url,
            image_debug=None,
            recognized_image=recognized,
            image_analysis_ref=int(user_image_event.id) if user_image_event.id else None,
            moderation=None,
        )

    async def stream_response(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        user_message: str,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Stream AI response chunks and persist final state."""
        session = self._get_active_session(db, user_id, persona_id)
        if not session:
            yield StreamChunk(delta="Error: No active session found", is_final=True)
            return

        persona = self._load_persona_for_session(session)

        history = self._get_conversation_history(db, session.id)
        memories = self._get_relevant_memories(
            db,
            user_id,
            persona_id,
            user_message=user_message,
        )
        prompt_context = self._build_prompt_context(
            db=db,
            session=session,
            persona=persona,
            user_message=user_message,
        )
        image_context = await self._build_recent_image_context(
            db=db,
            session_id=session.id,
            user_message=user_message,
        )

        previous_stage = self._resolve_relationship_stage(persona, float(session.affection))
        moderation = await self.llm_engine.classify_message(
            persona=persona,
            user_message=user_message,
            current_affection=float(session.affection),
            relationship_stage=session.relationship_stage or previous_stage,
        )
        decision = self._resolve_moderation_decision(
            moderation,
            session.relationship_stage or previous_stage,
        )

        user_msg = MessageModel(
            session_id=session.id,
            role="user",
            content=user_message,
            affection_before=session.affection,
        )
        db.add(user_msg)
        db.flush()
        user_message_id = int(user_msg.id)
        db.add(
            MessageReviewEventModel(
                session_id=session.id,
                persona_id=session.persona_id,
                user_message_id=user_message_id,
                ai_message_id=None,
                status="unanswered",
                reason="not_answered",
            )
        )

        ai_chunks: List[str] = []
        if decision.action == ModerationAction.ALLOW:
            async for chunk in self.llm_engine.generate_stream(
                persona,
                user_message,
                history,
                memories,
                prompt_context=prompt_context,
                image_context=image_context,
            ):
                ai_chunks.append(chunk)
                yield StreamChunk(delta=chunk, is_final=False)
            ai_response = "".join(ai_chunks).strip()
            affection_change = await self.llm_engine.analyze_affection_change(
                persona, user_message, session.affection
            )
        else:
            ai_response = await self.llm_engine.generate_violation_response(
                persona=persona,
                user_message=user_message,
                category=decision.category,
                breakup=decision.action == ModerationAction.REJECT_AND_BREAKUP,
            )
            affection_change = float(decision.penalty)
            for chunk in ai_response:
                ai_chunks.append(chunk)
                yield StreamChunk(delta=chunk, is_final=False)

        if decision.action == ModerationAction.ALLOW:
            affection_change += self._keyword_affection_adjustment(user_message)

        scenario = await self.llm_engine.detect_scenario(user_message, ai_response)
        image_url = None
        image_debug = None
        if scenario:
            if self._should_generate_scenario_image(user_message, scenario):
                base_profile = await self._ensure_persona_base_profile(db, persona)
                image_context = self._build_image_context(ai_response, base_profile.get("base_image_url"))
                image_result = self._normalize_image_result(
                    await self.image_provider.get_image(persona, scenario, image_context, PhotoMode.NORMAL)
                )
                image_url = image_result.image_url
                image_debug = image_result.debug or None
                if image_url:
                    ai_response = self._attach_image_reason(
                        ai_response=ai_response,
                        scenario=scenario,
                        user_message=user_message,
                    )

        new_affection = max(0, min(100, float(session.affection) + float(affection_change)))
        new_stage = self._resolve_relationship_stage(persona, new_affection)
        stage_changed = previous_stage != new_stage
        if decision.action == ModerationAction.ALLOW:
            low_streak, should_breakup = self._update_relationship_state(
                session, persona, new_affection, new_stage
            )
        else:
            self._apply_direct_session_update(session, new_affection, new_stage)
            low_streak = int(session.low_affection_streak or 0)
            should_breakup = decision.action == ModerationAction.REJECT_AND_BREAKUP
        should_complete = self._should_complete_relationship(persona, new_affection, user_message)

        if should_breakup:
            session.status = "breakup"
            if decision.action == ModerationAction.ALLOW:
                ai_response = persona.mechanics.neglect_threshold.breakup_msg
                session.breakup_reason = "neglect"
            else:
                session.breakup_reason = "violation"
        elif should_complete and decision.action == ModerationAction.ALLOW:
            session.status = "completed"
            completion_message = persona.mechanics.relationship_rules.completion_message
            if completion_message:
                ai_response = completion_message

        ai_msg = MessageModel(
            session_id=session.id,
            role="ai",
            content=ai_response,
            image_url=image_url,
            affection_after=new_affection,
        )
        db.add(ai_msg)
        db.flush()
        ai_message_id = int(ai_msg.id)
        recognized_image = None
        image_analysis_ref = None
        if image_url:
            recognized_image, image_analysis_ref = await self._record_image_event(
                db=db,
                session_id=session.id,
                message_id=ai_message_id,
                source="ai_generated",
                image_url=image_url,
                scenario=scenario,
            )
        self._mark_session_memory_dirty(session, latest_message_id=ai_message_id)
        db.commit()

        yield StreamChunk(
            delta="",
            is_final=True,
            affection_change=float(affection_change),
            image_url=image_url,
            audio_url=ai_msg.audio_url,
            image_debug=image_debug,
            recognized_image=recognized_image,
            image_analysis_ref=image_analysis_ref,
            moderation=self._serialize_moderation(moderation),
            current_affection=new_affection,
            relationship_stage=new_stage,
            stage_changed=stage_changed,
            low_affection_streak=low_streak,
            session_status=session.status,
            user_message_id=user_message_id,
            ai_message_id=ai_message_id,
        )

    def _get_active_session(self, db: Session, user_id: str, persona_id: str) -> Optional[SessionModel]:
        return (
            db.query(SessionModel)
            .filter(
                SessionModel.user_id == user_id,
                SessionModel.persona_id == persona_id,
                SessionModel.status == "active",
            )
            .first()
        )

    def _update_session(self, session: SessionModel, affection: float, stage: Optional[str] = None) -> None:
        session.affection = affection
        if stage is not None:
            session.relationship_stage = stage
        session.message_count = int(session.message_count or 0) + 2
        session.last_interaction = datetime.now()

    def _resolve_relationship_stage(self, persona: PersonaConfig, affection: float) -> str:
        stages = sorted(persona.mechanics.relationship_stages, key=lambda s: s.min_affection)
        for stage in stages:
            if stage.min_affection <= affection <= stage.max_affection:
                return stage.name
        if affection < stages[0].min_affection:
            return stages[0].name
        return stages[-1].name

    def _keyword_affection_adjustment(self, user_message: str) -> float:
        text = (user_message or "").lower()
        delta = 0.0
        positive_defaults = {
            "love": 1.2,
            "hug": 1.0,
            "care": 0.8,
            "thanks": 0.6,
            "miss you": 1.0,
        }
        for keyword, score in positive_defaults.items():
            if keyword in text:
                delta += float(score)
        return max(0.0, min(5.0, delta))

    def _should_complete_relationship(
        self,
        persona: PersonaConfig,
        affection: float,
        user_message: str,
    ) -> bool:
        rules = persona.mechanics.relationship_rules
        if affection < float(rules.completion_affection_threshold):
            return False

        text = (user_message or "").lower()
        keywords = [k.lower() for k in rules.completion_keywords if k]
        if not keywords:
            return affection >= 100

        return any(keyword in text for keyword in keywords)

    def _update_relationship_state(
        self,
        session: SessionModel,
        persona: PersonaConfig,
        affection: float,
        stage: str,
    ) -> Tuple[int, bool]:
        rules = persona.mechanics.relationship_rules
        if affection < rules.low_affection_breakup_threshold:
            session.low_affection_streak = int(session.low_affection_streak or 0) + 1
        else:
            session.low_affection_streak = 0

        self._update_session(session, affection, stage)
        should_breakup = session.low_affection_streak >= rules.low_affection_breakup_turns
        return int(session.low_affection_streak or 0), bool(should_breakup)

    def _get_conversation_history(self, db: Session, session_id: int) -> List[dict]:
        """Get recent conversation history."""
        messages = (
            db.query(MessageModel)
            .filter(MessageModel.session_id == session_id)
            .order_by(MessageModel.created_at.desc())
            .limit(30)
            .all()
        )

        return [{"role": msg.role, "content": msg.content} for msg in reversed(messages)]

    def _mark_session_memory_dirty(self, session: SessionModel, latest_message_id: Optional[int] = None) -> None:
        session.memory_dirty = 1

    def _build_prompt_context(
        self,
        *,
        db: Session,
        session: SessionModel,
        persona: PersonaConfig,
        user_message: str,
    ) -> Dict[str, Any]:
        if not hasattr(db, "query"):
            return {}

        rolling_summary: List[str] = []
        reflective_memory = ""

        latest_episodic = self._get_latest_memory_by_type(
            db, session.user_id, session.persona_id, "episodic"
        )
        if latest_episodic:
            rolling_summary.append(latest_episodic.content)
            self._touch_memory(latest_episodic)

        related_episodic = self._get_related_episodic_memory(
            db=db,
            user_id=session.user_id,
            persona_id=session.persona_id,
            user_message=user_message,
            exclude_id=int(latest_episodic.id) if latest_episodic and latest_episodic.id else None,
        )
        if related_episodic:
            rolling_summary.append(related_episodic.content)
            self._touch_memory(related_episodic)

        reflective = self._get_latest_memory_by_type(
            db, session.user_id, session.persona_id, "reflective"
        )
        if reflective:
            reflective_memory = reflective.content
            self._touch_memory(reflective)

        lore_entries = self._match_lorebook_entries(persona, user_message)
        db.commit()

        context: Dict[str, Any] = {}
        if rolling_summary:
            context["rolling_summary"] = rolling_summary[:2]
        if reflective_memory:
            context["reflective_memory"] = reflective_memory
        if lore_entries:
            context["lore_entries"] = lore_entries[:2]
        if persona.post_history_instruction:
            context["post_history_instruction"] = persona.post_history_instruction
        return context

    def _touch_memory(self, memory: MemoryModel) -> None:
        memory.access_count = int(memory.access_count or 0) + 1
        memory.last_accessed = datetime.now()
        if memory.memory_type != "semantic":
            memory.stability = float(memory.stability or 1.0) * 1.05

    def _get_latest_memory_by_type(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        memory_type: str,
    ) -> Optional[MemoryModel]:
        return (
            db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                MemoryModel.memory_type == memory_type,
            )
            .order_by(MemoryModel.id.desc())
            .first()
        )

    def _get_related_episodic_memory(
        self,
        *,
        db: Session,
        user_id: str,
        persona_id: str,
        user_message: str,
        exclude_id: Optional[int] = None,
    ) -> Optional[MemoryModel]:
        candidates = (
            db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                MemoryModel.memory_type == "episodic",
            )
            .order_by(MemoryModel.importance.desc(), MemoryModel.id.desc())
            .limit(8)
            .all()
        )
        best: Optional[MemoryModel] = None
        best_score = 0
        for memory in candidates:
            if exclude_id is not None and int(memory.id or 0) == exclude_id:
                continue
            tags = self._parse_tags(memory.trigger_tags_json)
            score = self._keyword_overlap(user_message, [memory.content, *tags])
            if score > best_score:
                best = memory
                best_score = score
        return best if best_score > 0 else None

    def _match_lorebook_entries(self, persona: PersonaConfig, user_message: str) -> List[str]:
        text = (user_message or "").lower()
        matched = []
        for entry in sorted(persona.lorebook_entries, key=lambda item: item.priority):
            triggers = [trigger.lower() for trigger in entry.triggers if trigger]
            if triggers and any(trigger in text for trigger in triggers):
                matched.append(entry.content)
        return matched[:2]

    async def _ensure_persona_base_profile(self, db: Session, persona: PersonaConfig) -> dict:
        record = (
            db.query(PersonaBaseImageModel)
            .filter(PersonaBaseImageModel.persona_id == persona.persona_id)
            .first()
        )
        if record and record.base_image_url:
            return {
                "base_image_url": record.base_image_url,
                "source": record.source,
                "seed": record.seed,
            }

        profile = await self.image_provider.ensure_base_profile(persona)
        if not record:
            record = PersonaBaseImageModel(
                persona_id=persona.persona_id,
                base_image_url=profile.get("base_image_url"),
                source=profile.get("source", "none"),
                seed=profile.get("seed"),
            )
            db.add(record)
        else:
            record.base_image_url = profile.get("base_image_url")
            record.source = profile.get("source", "none")
            record.seed = profile.get("seed")
            record.updated_at = datetime.now()
        db.commit()
        return profile

    def _build_image_context(self, ai_response: str, base_image_url: Optional[str]) -> str:
        if base_image_url:
            return f"{ai_response}\ncharacter reference: {base_image_url}"
        return ai_response

    def _is_image_discussion_query(self, user_message: str) -> bool:
        text = (user_message or "").lower()
        cues = (
            "图",
            "图片",
            "照片",
            "这张",
            "这个",
            "这个是",
            "这个点心",
            "你做的",
            "里面",
            "颜色",
            "看起来",
            "what is in the image",
            "in the picture",
            "in this photo",
            "did you make",
            "what color",
            "does it look",
        )
        return any(cue in text for cue in cues)

    def _get_recent_image_event(self, db: Session, session_id: int) -> Optional[ImageEventModel]:
        return (
            db.query(ImageEventModel)
            .filter(ImageEventModel.session_id == session_id)
            .order_by(ImageEventModel.id.desc())
            .first()
        )

    def _get_recent_user_uploaded_image_event(self, db: Session, session_id: int) -> Optional[ImageEventModel]:
        return (
            db.query(ImageEventModel)
            .filter(
                ImageEventModel.session_id == session_id,
                ImageEventModel.source == "user_uploaded",
            )
            .order_by(ImageEventModel.id.desc())
            .first()
        )

    def _parse_tags(self, tags_json: Optional[str]) -> List[str]:
        if not tags_json:
            return []
        try:
            payload = json.loads(tags_json)
            if isinstance(payload, list):
                return [str(tag) for tag in payload if str(tag).strip()]
        except Exception:
            return []
        return []

    def _build_user_image_message(
        self,
        *,
        user_caption: str,
        recognized: ImageRecognitionResult,
    ) -> str:
        lines: List[str] = []
        if user_caption:
            lines.append(user_caption)
        else:
            lines.append("我给你发了一张图。")
        lines.append("[User shared an image]")
        if recognized.summary:
            lines.append(f"Summary: {recognized.summary}")
        if recognized.tags:
            lines.append("Tags: " + ", ".join(recognized.tags[:12]))
        return "\n".join(lines).strip()

    def _build_image_context_payload(
        self,
        *,
        image_event: ImageEventModel,
        user_message: str,
        recognized_override: Optional[ImageRecognitionResult] = None,
    ) -> Dict[str, Any]:
        recognized = recognized_override or ImageRecognitionResult(
            tags=self._parse_tags(image_event.tags_json),
            summary=image_event.summary or "",
        )
        return {
            "summary": recognized.summary or "",
            "tags": recognized.tags,
            "image_url": image_event.image_url,
            "image_analysis_ref": int(image_event.id) if image_event.id else None,
            "is_current_image_question": self._is_image_discussion_query(user_message),
        }

    def _message_turns_since_image(self, db: Session, session_id: int, image_message_id: int) -> int:
        return int(
            db.query(MessageModel)
            .filter(
                MessageModel.session_id == session_id,
                MessageModel.id > image_message_id,
            )
            .count()
        )

    def _has_image_context_expired(self, db: Session, session_id: int, image_event: ImageEventModel) -> bool:
        created_at = image_event.created_at or datetime.now()
        if created_at < datetime.now() - timedelta(minutes=self.IMAGE_CONTEXT_MAX_AGE_MINUTES):
            return True
        return self._message_turns_since_image(db, session_id, int(image_event.message_id)) > self.IMAGE_CONTEXT_MAX_TURNS

    def _keyword_overlap(self, user_message: str, candidates: List[str]) -> int:
        terms = re.findall(r"[\w\u4e00-\u9fff]+", (user_message or "").lower())
        filtered = {term for term in terms if len(term) > 1}
        haystack = " ".join(candidates).lower()
        return sum(1 for term in filtered if term in haystack)

    def _should_refresh_image_context(
        self,
        user_message: str,
        image_event: ImageEventModel,
        tags: List[str],
    ) -> bool:
        text = (user_message or "").strip()
        if not text:
            return False

        explicit_image_query = self._is_image_discussion_query(text)
        asks_visual_detail = any(
            token in text.lower()
            for token in (
                "?",
                "什么",
                "哪个",
                "是不是",
                "甜",
                "颜色",
                "里面",
                "看起来",
                "做的",
                "what",
                "which",
                "color",
                "sweet",
                "made",
                "look",
            )
        )
        overlap = self._keyword_overlap(text, [image_event.summary or "", *tags])
        return bool((explicit_image_query or asks_visual_detail) and overlap == 0)

    async def _build_recent_image_context(
        self,
        *,
        db: Session,
        session_id: int,
        user_message: str,
    ) -> Optional[Dict[str, Any]]:
        image_event = self._get_recent_user_uploaded_image_event(db, session_id)
        if not image_event:
            return None
        if self._has_image_context_expired(db, session_id, image_event):
            return None

        tags = self._parse_tags(image_event.tags_json)
        summary = image_event.summary or ""
        if self._should_refresh_image_context(user_message, image_event, tags):
            focused = await self.llm_engine.describe_image_for_question(
                question=user_message,
                image_url=image_event.image_url,
            )
            tags = focused.tags or tags
            summary = focused.summary or summary
            image_event.tags_json = json.dumps(tags, ensure_ascii=False)
            image_event.summary = summary
            db.flush()

        payload = self._build_image_context_payload(
            image_event=image_event,
            user_message=user_message,
            recognized_override=ImageRecognitionResult(tags=tags, summary=summary),
        )
        payload["is_current_image_question"] = self._is_image_discussion_query(user_message)
        return payload

    async def _record_image_event(
        self,
        *,
        db: Session,
        session_id: int,
        message_id: int,
        source: str,
        image_url: str,
        scenario: Optional[ScenarioType],
    ) -> tuple[ImageRecognitionResult, int]:
        recognized = await self.llm_engine.describe_image(image_url=image_url)
        if recognized is None:
            recognized = ImageRecognitionResult(tags=[], summary="Image recognition unavailable")
        event = ImageEventModel(
            session_id=session_id,
            message_id=message_id,
            source=source,
            image_url=image_url,
            scenario=scenario.value if scenario else None,
            tags_json=json.dumps(recognized.tags, ensure_ascii=False),
            summary=recognized.summary,
        )
        db.add(event)
        db.flush()
        return recognized, int(event.id)

    def _contains_cjk(self, text: str) -> bool:
        return bool(re.search(r"[\u4e00-\u9fff]", text or ""))

    def _should_generate_scenario_image(self, user_message: str, scenario: ScenarioType) -> bool:
        text = (user_message or "").lower()
        photo_intents = (
            "photo",
            "image",
            "pic",
            "picture",
            "selfie",
            "send a",
            "show me",
            "look",
            "发图",
            "图片",
            "照片",
            "自拍",
            "看",
            "来一张",
        )
        if scenario == ScenarioType.FIRST_MEET:
            return True
        if scenario in {
            ScenarioType.BATHROOM_SELFIE,
            ScenarioType.PRIVATE_PHOTO,
            ScenarioType.TRAVEL,
            ScenarioType.COOKING,
            ScenarioType.MORNING_GREETING,
        }:
            return any(marker in text for marker in photo_intents)
        return False

    def _build_image_reason_text(self, scenario: ScenarioType, user_message: str) -> str:
        zh = self._contains_cjk(user_message)
        if zh:
            reasons = {
                ScenarioType.BATHROOM_SELFIE: "你刚刚提到想看自拍，所以我发你这张。",
                ScenarioType.PRIVATE_PHOTO: "你刚刚提到想看私房风格，我就按这个方向发图给你。",
                ScenarioType.TRAVEL: "你提到旅行/出行场景，所以我发一张对应的照片给你。",
                ScenarioType.COOKING: "你提到做饭场景，所以我发一张料理相关的照片给你。",
                ScenarioType.MORNING_GREETING: "你提到早安场景，所以我配了一张早晨氛围图。",
                ScenarioType.FIRST_MEET: "这是我们第一次见面的氛围图，想让你更有代入感。",
            }
            return reasons.get(scenario, "我按你刚才的话题给你配了一张图。")
        reasons_en = {
            ScenarioType.BATHROOM_SELFIE: "You asked for a selfie, so I sent this one.",
            ScenarioType.PRIVATE_PHOTO: "You asked for a private-style photo, so I matched that request.",
            ScenarioType.TRAVEL: "You mentioned a travel vibe, so I sent a matching photo.",
            ScenarioType.COOKING: "You mentioned cooking, so I sent a related photo.",
            ScenarioType.MORNING_GREETING: "You mentioned a morning vibe, so I added a matching photo.",
            ScenarioType.FIRST_MEET: "This is for our first-meet vibe so it feels more real.",
        }
        return reasons_en.get(scenario, "I matched your topic with a photo.")

    def _attach_image_reason(self, ai_response: str, scenario: ScenarioType, user_message: str) -> str:
        text = (ai_response or "").strip()
        lowered = text.lower()
        if any(token in lowered for token in ("photo", "image", "selfie", "图片", "照片", "自拍")):
            return text
        reason = self._build_image_reason_text(scenario, user_message)
        if not text:
            return reason
        return f"{text}\n{reason}"

    def _build_scene_reply_text(self, scenario: ScenarioType) -> str:
        mapping = {
            ScenarioType.BATHROOM_SELFIE: "Here is a selfie for you.",
            ScenarioType.TRAVEL: "Here is my travel photo for you.",
            ScenarioType.COOKING: "Here is my cooking photo for you.",
            ScenarioType.MORNING_GREETING: "Here is my morning photo for you.",
            ScenarioType.PRIVATE_PHOTO: "Here is my private-style photo for you.",
            ScenarioType.FIRST_MEET: "Here is my photo for our first meet.",
            ScenarioType.CUSTOM: "Here is a photo for you.",
        }
        return mapping.get(scenario, "Here is a photo for you.")

    def _extract_memory_candidate(
        self,
        user_message: str,
        ai_response: str,
        affection_change: float,
    ) -> Optional[tuple[str, str, float]]:
        user_text = " ".join((user_message or "").split()).strip()
        ai_text = " ".join((ai_response or "").split()).strip()
        if len(user_text) < self.MIN_MEMORY_TEXT_LENGTH:
            return None

        lowered = user_text.lower()
        trivial_markers = {"hi", "hello", "你好", "早安", "晚安", "在吗"}
        if lowered in trivial_markers:
            return None

        semantic_markers = (
            "我叫",
            "我是",
            "我在",
            "我住",
            "我喜欢",
            "我讨厌",
            "工作",
            "生日",
            "计划",
            "my name",
            "i am",
            "i live",
            "i like",
            "i hate",
            "birthday",
            "job",
        )
        memory_type = "semantic" if any(marker in lowered for marker in semantic_markers) else "episodic"

        importance = 0.45 + min(abs(float(affection_change)) / 10.0, 0.35)
        importance = max(0.2, min(0.95, importance))
        content = f"User: {user_text[:240]} | Assistant: {ai_text[:240]}"
        return content, memory_type, importance

    def _store_memory_from_turn(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        user_message: str,
        ai_response: str,
        affection_change: float,
    ) -> None:
        memory_candidate = self._extract_memory_candidate(
            user_message=user_message,
            ai_response=ai_response,
            affection_change=affection_change,
        )
        if not memory_candidate:
            return

        content, memory_type, importance = memory_candidate
        existing = (
            db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                MemoryModel.content == content,
            )
            .first()
        )
        if existing:
            return

        memory_service = MemoryService(db)
        memory_service.add_memory(
            user_id=user_id,
            persona_id=persona_id,
            content=content,
            importance=importance,
            memory_type=memory_type,
        )

    def _get_relevant_memories(
        self,
        db: Session,
        user_id: str,
        persona_id: str,
        user_message: str = "",
        limit: int = 5,
    ) -> Optional[List[str]]:
        """Get relevant semantic facts for context."""
        memories = (
            db.query(MemoryModel)
            .filter(
                MemoryModel.user_id == user_id,
                MemoryModel.persona_id == persona_id,
                MemoryModel.memory_type == "semantic",
            )
            .order_by(MemoryModel.importance.desc(), MemoryModel.id.desc())
            .all()
        )

        if not memories:
            return None

        direct_hits: List[MemoryModel] = []
        profile_hits: List[MemoryModel] = []
        others: List[MemoryModel] = []
        for memory in memories:
            tags = self._parse_tags(memory.trigger_tags_json)
            score = self._keyword_overlap(user_message, [memory.content, memory.memory_key or "", *tags])
            if score > 0:
                direct_hits.append(memory)
            elif str(memory.memory_key or "").startswith("user.profile."):
                profile_hits.append(memory)
            else:
                others.append(memory)

        ordered: List[MemoryModel] = []
        ordered.extend(direct_hits[:limit])
        ordered.extend(profile_hits[:2])
        ordered.extend(others)

        selected: List[MemoryModel] = []
        seen = set()
        for memory in ordered:
            memory_id = int(memory.id or 0)
            if memory_id in seen:
                continue
            selected.append(memory)
            seen.add(memory_id)
            if len(selected) >= limit:
                break

        for memory in selected:
            self._touch_memory(memory)
        db.commit()

        return [memory.content for memory in selected] if selected else None
