"""Connector orchestration service for external chat channels."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models.models import ChannelUserBindingModel, SessionModel, UserModel
from app.schemas.connectors import CanonicalInboundMessage, CanonicalOutboundMessage
from app.services.chat_service import ChatService
from app.services.chat_queue_service import ChatQueueService
from app.services.persona_manager import PersonaManager


class ConnectorService:
    """Normalize platform events and bridge them into existing chat flow."""

    def __init__(
        self,
        *,
        chat_service: Optional[ChatService] = None,
        queue_service: Optional[ChatQueueService] = None,
        persona_manager: Optional[PersonaManager] = None,
    ):
        self.chat_service = chat_service or ChatService()
        self.queue_service = queue_service or ChatQueueService(chat_service=self.chat_service)
        self.persona_manager = persona_manager or PersonaManager()

    def _build_local_user_id(self, platform: str, external_user_id: str) -> str:
        digest = hashlib.sha1(f"{platform}:{external_user_id}".encode("utf-8")).hexdigest()[:12]
        return f"ch_{platform}_{digest}"

    def _resolve_relationship_stage(self, persona, affection: float) -> str:
        stages = sorted(persona.mechanics.relationship_stages, key=lambda s: s.min_affection)
        for stage in stages:
            if stage.min_affection <= affection <= stage.max_affection:
                return stage.name
        if affection < stages[0].min_affection:
            return stages[0].name
        return stages[-1].name

    def _get_or_create_binding(
        self,
        db: Session,
        *,
        platform: str,
        external_user_id: str,
        external_user_name: Optional[str],
    ) -> ChannelUserBindingModel:
        binding = (
            db.query(ChannelUserBindingModel)
            .filter(
                ChannelUserBindingModel.platform == platform,
                ChannelUserBindingModel.external_user_id == external_user_id,
            )
            .first()
        )
        if binding:
            binding.last_seen_at = datetime.now()
            if external_user_name and external_user_name != binding.display_name:
                binding.display_name = external_user_name
            db.commit()
            return binding

        local_user_id = self._build_local_user_id(platform, external_user_id)
        binding = ChannelUserBindingModel(
            platform=platform,
            external_user_id=external_user_id,
            local_user_id=local_user_id,
            display_name=external_user_name,
            created_at=datetime.now(),
            last_seen_at=datetime.now(),
        )
        db.add(binding)
        db.commit()
        db.refresh(binding)
        return binding

    def _ensure_active_session(
        self,
        db: Session,
        *,
        local_user_id: str,
        display_name: Optional[str],
        persona_id: str,
    ) -> None:
        persona = self.persona_manager.load_persona(persona_id)
        if not persona:
            raise ValueError(f"Persona '{persona_id}' not found")

        user = db.query(UserModel).filter(UserModel.user_id == local_user_id).first()
        if not user:
            user = UserModel(
                user_id=local_user_id,
                name=display_name or local_user_id,
                created_at=datetime.now(),
                last_active=datetime.now(),
            )
            db.add(user)
            db.commit()
        else:
            user.last_active = datetime.now()
            if display_name:
                user.name = display_name
            db.commit()

        active_session = (
            db.query(SessionModel)
            .filter(
                SessionModel.user_id == local_user_id,
                SessionModel.persona_id == persona_id,
                SessionModel.status == "active",
            )
            .first()
        )
        if active_session:
            return

        initial_affection = float(persona.mechanics.affection_start)
        session = SessionModel(
            user_id=local_user_id,
            persona_id=persona_id,
            affection=initial_affection,
            relationship_stage=self._resolve_relationship_stage(persona, initial_affection),
            low_affection_streak=0,
            status="active",
            breakup_reason=None,
            last_interaction=datetime.now(),
            message_count=0,
        )
        db.add(session)
        db.commit()

    async def handle_inbound(self, db: Session, inbound: CanonicalInboundMessage) -> CanonicalOutboundMessage:
        """Process canonical inbound message through existing chat orchestration."""
        binding = self._get_or_create_binding(
            db,
            platform=inbound.platform.value,
            external_user_id=inbound.external_user_id,
            external_user_name=inbound.external_user_name,
        )
        self._ensure_active_session(
            db,
            local_user_id=binding.local_user_id,
            display_name=inbound.external_user_name,
            persona_id=inbound.persona_id,
        )

        task = await self.queue_service.enqueue_user_message(
            db=db,
            user_id=binding.local_user_id,
            persona_id=inbound.persona_id,
            message=inbound.message,
            source=f"connector_{inbound.platform.value}",
            priority=90,
        )
        status = await self.queue_service.wait_for_task(db, task.id, timeout_seconds=45.0)
        if status.status != "done" or not status.result:
            raise RuntimeError(status.error or "connector queue task failed")
        response = status.result
        return CanonicalOutboundMessage(
            platform=inbound.platform,
            local_user_id=binding.local_user_id,
            persona_id=inbound.persona_id,
            content=response.content,
            image_url=response.image_url,
            relationship_stage=response.relationship_stage,
            affection=float(response.current_affection),
        )
