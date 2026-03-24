"""Persistent async chat queue service."""
from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import and_, func
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.core.config import settings
from app.models.models import ChatTaskModel, MessageModel, MessageReviewEventModel, SessionModel
from app.schemas.schemas import ChatResponse, ChatTaskStatusResponse
from app.services.chat_service import ChatService
from app.services.image_provider import ImageProviderError
from app.services.llm_engine import LLMEngine
from app.services.llm_provider import LLMProviderError
from app.services.singing_service import SingingService
from app.services.tts_service import TTSService


class ChatQueueService:
    """Queue orchestration for non-blocking chat."""

    MAX_ATTEMPTS = 4
    WAIT_POLL_INTERVAL_SECONDS = 0.2
    MAX_WAIT_SECONDS = 90.0
    _GLOBAL_WORKERS: Dict[int, asyncio.Task] = {}
    _GLOBAL_LOCKS: Dict[int, asyncio.Lock] = {}
    _GLOBAL_GUARD: Optional[asyncio.Lock] = None

    def __init__(self, chat_service: Optional[ChatService] = None):
        self.chat_service = chat_service or ChatService()
        self.llm_engine = LLMEngine()
        self.tts_service = TTSService()
        self.singing_service = SingingService()
        if ChatQueueService._GLOBAL_GUARD is None:
            ChatQueueService._GLOBAL_GUARD = asyncio.Lock()

    async def enqueue_user_message(
        self,
        db: Session,
        *,
        user_id: str,
        persona_id: str,
        message: str,
        source: str = "app",
        priority: int = 100,
    ) -> ChatTaskModel:
        session = self._require_active_session(db, user_id=user_id, persona_id=persona_id)
        task = ChatTaskModel(
            session_id=session.id,
            user_id=user_id,
            persona_id=persona_id,
            task_type="user_message",
            payload_json=json.dumps({"message": message}, ensure_ascii=False),
            status="pending",
            priority=int(priority),
            source=source,
            attempt_count=0,
            scheduled_at=datetime.now(),
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        await self._ensure_session_worker(session.id)
        return task

    async def enqueue_proactive_story(
        self,
        db: Session,
        *,
        user_id: str,
        persona_id: str,
        note: Optional[str] = None,
        source: str = "proactive",
        priority: int = 150,
    ) -> ChatTaskModel:
        session = self._require_active_session(db, user_id=user_id, persona_id=persona_id)
        task = ChatTaskModel(
            session_id=session.id,
            user_id=user_id,
            persona_id=persona_id,
            task_type="proactive_story",
            payload_json=json.dumps({"note": note or ""}, ensure_ascii=False),
            status="pending",
            priority=int(priority),
            source=source,
            attempt_count=0,
            scheduled_at=datetime.now(),
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        await self._ensure_session_worker(session.id)
        return task

    async def enqueue_followup_response(
        self,
        db: Session,
        *,
        user_id: str,
        persona_id: str,
        message: str,
        source: str = "followup",
        priority: int = 120,
    ) -> ChatTaskModel:
        session = self._require_active_session(db, user_id=user_id, persona_id=persona_id)
        existing = (
            db.query(ChatTaskModel)
            .filter(
                ChatTaskModel.session_id == session.id,
                ChatTaskModel.task_type == "followup_response",
                ChatTaskModel.source == source,
                ChatTaskModel.status.in_(["pending", "running"]),
            )
            .order_by(ChatTaskModel.created_at.desc())
            .first()
        )
        if existing:
            await self._ensure_session_worker(session.id)
            return existing

        task = ChatTaskModel(
            session_id=session.id,
            user_id=user_id,
            persona_id=persona_id,
            task_type="followup_response",
            payload_json=json.dumps({"message": message}, ensure_ascii=False),
            status="pending",
            priority=int(priority),
            source=source,
            attempt_count=0,
            scheduled_at=datetime.now(),
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        await self._ensure_session_worker(session.id)
        return task

    def get_task_status(self, db: Session, task_id: int) -> Optional[ChatTaskStatusResponse]:
        task = db.query(ChatTaskModel).filter(ChatTaskModel.id == task_id).first()
        if not task:
            return None
        result = self._load_chat_response(task.result_json)
        return ChatTaskStatusResponse(
            task_id=task.id,
            session_id=task.session_id,
            status=task.status,
            task_type=task.task_type,
            source=task.source,
            attempt_count=task.attempt_count,
            error=task.error,
            ai_message_id=task.ai_message_id,
            responded_message_ids=self._parse_int_list(task.responded_message_ids),
            result=result,
            scheduled_at=task.scheduled_at,
            started_at=task.started_at,
            completed_at=task.completed_at,
            created_at=task.created_at,
        )

    async def wait_for_task(self, db: Session, task_id: int, timeout_seconds: float = MAX_WAIT_SECONDS) -> ChatTaskStatusResponse:
        deadline = datetime.now() + timedelta(seconds=max(0.5, timeout_seconds))
        while datetime.now() < deadline:
            status = self.get_task_status(db, task_id)
            if not status:
                raise ValueError(f"Task {task_id} not found")
            if status.status in {"done", "failed"}:
                return status
            await asyncio.sleep(self.WAIT_POLL_INTERVAL_SECONDS)
            db.expire_all()
        raise TimeoutError(f"Task {task_id} wait timed out")

    def get_queue_stats(self, db: Session, session_id: int) -> dict:
        rows = (
            db.query(ChatTaskModel.status, func.count(ChatTaskModel.id))
            .filter(ChatTaskModel.session_id == session_id)
            .group_by(ChatTaskModel.status)
            .all()
        )
        counts = {status: count for status, count in rows}
        return {
            "session_id": session_id,
            "pending": int(counts.get("pending", 0)),
            "running": int(counts.get("running", 0)),
            "done": int(counts.get("done", 0)),
            "failed": int(counts.get("failed", 0)),
        }

    async def _ensure_session_worker(self, session_id: int) -> None:
        guard = ChatQueueService._GLOBAL_GUARD
        if guard is None:
            ChatQueueService._GLOBAL_GUARD = asyncio.Lock()
            guard = ChatQueueService._GLOBAL_GUARD
        async with guard:
            current = ChatQueueService._GLOBAL_WORKERS.get(session_id)
            if current and not current.done():
                return
            loop = asyncio.get_running_loop()
            task = loop.create_task(self._run_session_worker(session_id))
            ChatQueueService._GLOBAL_WORKERS[session_id] = task

    async def _run_session_worker(self, session_id: int) -> None:
        lock = ChatQueueService._GLOBAL_LOCKS.setdefault(session_id, asyncio.Lock())
        async with lock:
            while True:
                task_id = await self._claim_next_task_id(session_id)
                if not task_id:
                    break
                await self._process_task(task_id)

        guard = ChatQueueService._GLOBAL_GUARD
        if guard is None:
            return
        async with guard:
            current = ChatQueueService._GLOBAL_WORKERS.get(session_id)
            if current is asyncio.current_task():
                ChatQueueService._GLOBAL_WORKERS.pop(session_id, None)

    async def _claim_next_task_id(self, session_id: int) -> Optional[int]:
        db = SessionLocal()
        try:
            candidates = (
                db.query(ChatTaskModel)
                .filter(
                    ChatTaskModel.session_id == session_id,
                    ChatTaskModel.status == "pending",
                    ChatTaskModel.scheduled_at <= datetime.now(),
                )
                .order_by(ChatTaskModel.priority.asc(), ChatTaskModel.created_at.asc())
                .limit(20)
                .all()
            )
            if not candidates:
                return None

            chosen = await self._choose_task_with_llm(db, session_id, candidates)
            chosen.status = "running"
            chosen.started_at = datetime.now()
            chosen.attempt_count = int(chosen.attempt_count or 0) + 1
            db.commit()
            return int(chosen.id)
        finally:
            db.close()

    async def _choose_task_with_llm(
        self,
        db: Session,
        session_id: int,
        candidates: List[ChatTaskModel],
    ) -> ChatTaskModel:
        if len(candidates) == 1:
            return candidates[0]

        latest_unanswered = self._fetch_unanswered_messages(db, session_id, limit=8)
        prompt_candidates = []
        for item in candidates:
            payload = self._parse_payload(item.payload_json)
            prompt_candidates.append(
                {
                    "id": int(item.id),
                    "task_type": item.task_type,
                    "priority": int(item.priority),
                    "created_at": item.created_at.isoformat() if item.created_at else "",
                    "message_preview": str(payload.get("message") or payload.get("note") or "")[:120],
                }
            )
        chosen_task_id = await self.llm_engine.choose_queue_task(
            candidates=prompt_candidates,
            unanswered_messages=latest_unanswered,
        )
        if chosen_task_id is not None:
            for task in candidates:
                if int(task.id) == int(chosen_task_id):
                    return task

        return sorted(candidates, key=lambda t: (int(t.priority), t.created_at, int(t.id)))[0]

    async def _process_task(self, task_id: int) -> None:
        db = SessionLocal()
        try:
            task = db.query(ChatTaskModel).filter(ChatTaskModel.id == task_id).first()
            if not task or task.status != "running":
                return

            payload = self._parse_payload(task.payload_json)
            response: Optional[ChatResponse] = None
            if task.task_type in {"user_message", "followup_response"}:
                user_message = str(payload.get("message") or "").strip()
                response = await self.chat_service.process_message(
                    db=db,
                    user_id=task.user_id,
                    persona_id=task.persona_id,
                    user_message=user_message,
                )
                responded_ids = self._mark_unanswered_as_answered(
                    db=db,
                    session_id=task.session_id,
                    persona_id=task.persona_id,
                    ai_message_id=response.ai_message_id,
                    current_user_message_id=response.user_message_id,
                )
                response.responded_message_ids = responded_ids
            elif task.task_type == "proactive_story":
                response = await self.chat_service.send_proactive_story(
                    db=db,
                    user_id=task.user_id,
                    persona_id=task.persona_id,
                    note=str(payload.get("note") or "").strip() or None,
                )
            else:
                raise ValueError(f"Unsupported task_type: {task.task_type}")

            response = await self._maybe_attach_audio(db=db, task=task, response=response)

            task.status = "done"
            task.completed_at = datetime.now()
            task.error = None
            task.ai_message_id = response.ai_message_id if response else None
            task.responded_message_ids = json.dumps(response.responded_message_ids if response else [])
            task.result_json = json.dumps(response.model_dump(mode="json"), ensure_ascii=False) if response else None
            db.commit()
        except (LLMProviderError, ImageProviderError, OperationalError) as exc:
            self._schedule_retry_or_fail(db, task_id, str(exc))
        except Exception as exc:  # pragma: no cover
            self._schedule_retry_or_fail(db, task_id, str(exc), retry=False)
        finally:
            db.close()

    async def _maybe_attach_audio(
        self,
        *,
        db: Session,
        task: ChatTaskModel,
        response: ChatResponse,
    ) -> ChatResponse:
        if not response.ai_message_id:
            return response
        payload = self._parse_payload(task.payload_json)
        original_message = str(payload.get("message") or "")
        if self.singing_service.detect_singing_intent(original_message):
            return response
        probability = max(0.0, min(1.0, float(settings.TTS_TRIGGER_PROBABILITY)))
        if random.random() > probability:
            return response
        audio_url = await self.tts_service.synthesize(text=response.content)
        if not audio_url:
            return response
        message = db.query(MessageModel).filter(MessageModel.id == int(response.ai_message_id)).first()
        if message:
            message.audio_url = audio_url
        response.audio_url = audio_url
        return response

    def _schedule_retry_or_fail(self, db: Session, task_id: int, error: str, retry: bool = True) -> None:
        task = db.query(ChatTaskModel).filter(ChatTaskModel.id == task_id).first()
        if not task:
            return
        attempts = int(task.attempt_count or 0)
        if retry and attempts < self.MAX_ATTEMPTS:
            backoff_seconds = min(30, 2 ** max(0, attempts - 1))
            task.status = "pending"
            task.scheduled_at = datetime.now() + timedelta(seconds=backoff_seconds)
            task.error = error[:1500]
            task.started_at = None
            db.commit()
            return

        task.status = "failed"
        task.error = error[:1500]
        task.completed_at = datetime.now()
        db.commit()

    def _require_active_session(self, db: Session, *, user_id: str, persona_id: str) -> SessionModel:
        session = (
            db.query(SessionModel)
            .filter(
                SessionModel.user_id == user_id,
                SessionModel.persona_id == persona_id,
                SessionModel.status == "active",
            )
            .first()
        )
        if not session:
            raise ValueError("No active session found")
        return session

    def _fetch_unanswered_messages(self, db: Session, session_id: int, limit: int = 8) -> List[dict]:
        latest_subquery = (
            db.query(
                MessageReviewEventModel.user_message_id.label("user_message_id"),
                func.max(MessageReviewEventModel.id).label("latest_id"),
            )
            .filter(MessageReviewEventModel.session_id == session_id)
            .group_by(MessageReviewEventModel.user_message_id)
            .subquery()
        )
        rows = (
            db.query(
                MessageReviewEventModel.user_message_id,
                MessageModel.content,
                MessageReviewEventModel.created_at,
            )
            .join(
                latest_subquery,
                and_(
                    MessageReviewEventModel.id == latest_subquery.c.latest_id,
                    MessageReviewEventModel.user_message_id == latest_subquery.c.user_message_id,
                ),
            )
            .join(MessageModel, MessageModel.id == MessageReviewEventModel.user_message_id)
            .filter(
                MessageReviewEventModel.session_id == session_id,
                MessageReviewEventModel.status == "unanswered",
            )
            .order_by(MessageReviewEventModel.created_at.asc())
            .limit(limit)
            .all()
        )
        return [
            {
                "user_message_id": int(row.user_message_id),
                "content": row.content or "",
                "created_at": row.created_at.isoformat() if row.created_at else "",
            }
            for row in rows
        ]

    def _mark_unanswered_as_answered(
        self,
        *,
        db: Session,
        session_id: int,
        persona_id: str,
        ai_message_id: Optional[int],
        current_user_message_id: Optional[int],
    ) -> List[int]:
        if not ai_message_id:
            return []

        latest_subquery = (
            db.query(
                MessageReviewEventModel.user_message_id.label("user_message_id"),
                func.max(MessageReviewEventModel.id).label("latest_id"),
            )
            .filter(MessageReviewEventModel.session_id == session_id)
            .group_by(MessageReviewEventModel.user_message_id)
            .subquery()
        )
        rows = (
            db.query(MessageReviewEventModel.user_message_id)
            .join(
                latest_subquery,
                and_(
                    MessageReviewEventModel.id == latest_subquery.c.latest_id,
                    MessageReviewEventModel.user_message_id == latest_subquery.c.user_message_id,
                ),
            )
            .filter(
                MessageReviewEventModel.session_id == session_id,
                MessageReviewEventModel.status == "unanswered",
            )
            .all()
        )
        resolved_ids = [int(row.user_message_id) for row in rows]
        if current_user_message_id:
            resolved_ids = [rid for rid in resolved_ids if rid != int(current_user_message_id)]

        for user_message_id in resolved_ids:
            db.add(
                MessageReviewEventModel(
                    session_id=session_id,
                    persona_id=persona_id,
                    user_message_id=user_message_id,
                    ai_message_id=ai_message_id,
                    status="answered",
                    reason="matched",
                    score=1.0,
                )
            )

        if current_user_message_id:
            db.add(
                MessageReviewEventModel(
                    session_id=session_id,
                    persona_id=persona_id,
                    user_message_id=int(current_user_message_id),
                    ai_message_id=ai_message_id,
                    status="answered",
                    reason="matched",
                    score=1.0,
                )
            )
        return resolved_ids

    def _parse_payload(self, payload_json: Optional[str]) -> dict:
        try:
            payload = json.loads(payload_json or "{}")
            if isinstance(payload, dict):
                return payload
        except Exception:
            pass
        return {}

    def _parse_int_list(self, value: Optional[str]) -> List[int]:
        if not value:
            return []
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [int(v) for v in parsed if isinstance(v, (int, float, str)) and str(v).strip().isdigit()]
        except Exception:
            return []
        return []

    def _load_chat_response(self, value: Optional[str]) -> Optional[ChatResponse]:
        if not value:
            return None
        try:
            payload = json.loads(value)
            return ChatResponse(**payload)
        except Exception:
            return None
