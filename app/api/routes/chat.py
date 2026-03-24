"""
Chat endpoints.
"""
import asyncio
from datetime import datetime
import secrets
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, func
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.models.models import ImageEventModel, MessageModel, MessageReviewEventModel, SessionModel
from app.schemas.schemas import (
    ChatRequest,
    ChatResponse,
    ChatSubmitRequest,
    ChatTaskReceipt,
    ChatTaskStatusResponse,
    ProactiveStoryRequest,
    ReviewEventBatchRequest,
    ScenePhotoRequest,
    VoicePreviewRequest,
)
from app.services.chat_service import ChatService
from app.services.chat_queue_service import ChatQueueService
from app.services.image_provider import ImageProviderError
from app.services.llm_provider import LLMProviderError
from app.services.tts_service import TTSService
from app.api.user_guard import enforce_test_user

router = APIRouter()
chat_service = ChatService()
queue_service = ChatQueueService(chat_service=chat_service)
tts_service = TTSService()


def _ensure_upload_dir() -> Path:
    path = Path(settings.UPLOADS_PATH)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _persist_upload_file_payload(*, filename: str, content_type: str, payload: bytes) -> str:
    allowed_types = {"image/jpeg", "image/png", "image/webp"}
    if content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Only jpeg/png/webp are supported")

    max_bytes = int(settings.MAX_UPLOAD_MB) * 1024 * 1024
    if len(payload) > max_bytes:
        raise HTTPException(status_code=400, detail=f"File exceeds {settings.MAX_UPLOAD_MB}MB limit")

    suffix = Path(filename or "upload.jpg").suffix or ".jpg"
    filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(6)}{suffix}"
    target = _ensure_upload_dir() / filename
    target.write_bytes(payload)
    return f"/static/uploads/{filename}"


@router.post("", response_model=ChatResponse)
async def send_message(request: ChatRequest, db: Session = Depends(get_db)):
    """Backward-compatible blocking endpoint over queue submit+wait."""
    enforce_test_user(request.user_id)
    try:
        task = await queue_service.enqueue_user_message(
            db=db,
            user_id=request.user_id,
            persona_id=request.persona_id,
            message=request.message,
            source="legacy_chat",
        )
        status = await queue_service.wait_for_task(db, task.id)
        if status.status == "done" and status.result:
            return status.result
        detail = status.error or "chat task failed"
        raise HTTPException(status_code=502, detail=detail)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (LLMProviderError, ImageProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/submit", response_model=ChatTaskReceipt)
async def submit_message(request: ChatSubmitRequest, db: Session = Depends(get_db)):
    """Async queue-first message submission."""
    enforce_test_user(request.user_id)
    try:
        task = await queue_service.enqueue_user_message(
            db=db,
            user_id=request.user_id,
            persona_id=request.persona_id,
            message=request.message,
            source=request.source,
            priority=request.priority,
        )
        return ChatTaskReceipt(
            task_id=int(task.id),
            session_id=int(task.session_id),
            status=task.status,
            queued_at=task.created_at or datetime.now(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (LLMProviderError, ImageProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/image", response_model=ChatResponse)
async def chat_with_image(
    request: Request,
    db: Session = Depends(get_db),
):
    """Accept user image (upload or URL), recognize and continue dialogue."""
    user_id = ""
    persona_id = ""
    text = None
    image_url = None
    file_payload = None
    file_content_type = ""
    file_name = "upload.jpg"

    if request.headers.get("content-type", "").lower().startswith("application/json"):
        body = await request.json()
        user_id = str(body.get("user_id") or "")
        persona_id = str(body.get("persona_id") or "")
        text = body.get("text")
        image_url = body.get("image_url")
    else:
        try:
            form = await request.form()
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail="multipart parsing unavailable; install python-multipart or use JSON with image_url",
            ) from exc
        user_id = str(form.get("user_id") or "")
        persona_id = str(form.get("persona_id") or "")
        text = form.get("text")
        image_url = form.get("image_url")
        upload = form.get("file")
        if upload is not None:
            file_payload = await upload.read()
            file_content_type = str(getattr(upload, "content_type", "") or "")
            file_name = str(getattr(upload, "filename", "upload.jpg") or "upload.jpg")

    if not user_id or not persona_id:
        raise HTTPException(status_code=400, detail="user_id and persona_id are required")
    enforce_test_user(user_id)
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
        raise HTTPException(status_code=404, detail="No active session found")

    resolved_image_url = (str(image_url).strip() if image_url else "") or None
    if file_payload is not None:
        resolved_image_url = await _persist_upload_file_payload(
            filename=file_name,
            content_type=file_content_type,
            payload=file_payload,
        )
    if not resolved_image_url:
        raise HTTPException(status_code=400, detail="Provide either image_url or file")

    try:
        return await chat_service.process_user_image(
            db=db,
            user_id=user_id,
            persona_id=persona_id,
            image_url=resolved_image_url,
            user_text=text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (LLMProviderError, ImageProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/voice-preview")
async def voice_preview(request: VoicePreviewRequest):
    """Debug helper to synthesize arbitrary text to audio."""
    enforce_test_user(request.user_id)
    audio_url = await tts_service.synthesize(
        text=request.text,
        voice_profile=request.voice_profile,
    )
    if not audio_url:
        raise HTTPException(status_code=502, detail="TTS generation failed")
    return {"audio_url": audio_url}


@router.get("/tasks/{task_id}", response_model=ChatTaskStatusResponse)
async def get_task_status(task_id: int, db: Session = Depends(get_db)):
    """Get task processing status/result."""
    status = queue_service.get_task_status(db, task_id)
    if not status:
        raise HTTPException(status_code=404, detail="Task not found")
    return status


@router.get("/queue/{session_id}/stats")
async def get_queue_stats(session_id: int, db: Session = Depends(get_db)):
    """Queue debug stats for the session."""
    return queue_service.get_queue_stats(db, session_id=session_id)


@router.get("/history/{session_id}")
async def get_chat_history(session_id: int, limit: int = 50, db: Session = Depends(get_db)):
    """Get chat history for a session."""
    messages = (
        db.query(MessageModel)
        .filter(MessageModel.session_id == session_id)
        .order_by(MessageModel.created_at.desc())
        .limit(limit)
        .all()
    )

    message_ids = [m.id for m in messages]
    image_event_map = {}
    if message_ids:
        image_events = db.query(ImageEventModel).filter(ImageEventModel.message_id.in_(message_ids)).all()
        for event in image_events:
            image_event_map[int(event.message_id)] = int(event.id)

    return [
        {
            "role": m.role,
            "content": m.content,
            "image_url": chat_service.sanitize_image_url(m.image_url),
            "audio_url": m.audio_url,
            "image_analysis_ref": image_event_map.get(int(m.id)),
            "created_at": m.created_at,
            "message_id": m.id,
            "affection_after": m.affection_after,
        }
        for m in reversed(messages)
    ]


@router.post("/selfie", response_model=ChatResponse)
async def send_selfie(request: ScenePhotoRequest, db: Session = Depends(get_db)):
    """Proactively send a scene image without relying on text trigger."""
    enforce_test_user(request.user_id)
    session = (
        db.query(SessionModel)
        .filter(
            SessionModel.user_id == request.user_id,
            SessionModel.persona_id == request.persona_id,
            SessionModel.status == "active",
        )
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="No active session found")

    try:
        return await chat_service.send_scene_photo(
            db=db,
            user_id=request.user_id,
            persona_id=request.persona_id,
            scenario=request.scenario,
            note=request.note,
            photo_mode=request.photo_mode,
            environment=request.environment,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (LLMProviderError, ImageProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (LLMProviderError, ImageProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/review-events")
async def create_review_events(request: ReviewEventBatchRequest, db: Session = Depends(get_db)):
    """Persist review events generated by front-end correlation."""
    allowed_status = {"answered", "unanswered"}
    allowed_reason = {"matched", "forgotten", "not_answered", "ignored", "expired"}

    pending_rows = []
    for event in request.events:
        if event.status not in allowed_status:
            raise HTTPException(status_code=400, detail=f"Invalid status: {event.status}")
        if event.reason not in allowed_reason:
            raise HTTPException(status_code=400, detail=f"Invalid reason: {event.reason}")

        pending_rows.append(
            {
                "session_id": event.session_id,
                "persona_id": event.persona_id,
                "user_message_id": event.user_message_id,
                "ai_message_id": event.ai_message_id,
                "status": event.status,
                "reason": event.reason,
                "score": event.score,
            }
        )

    for attempt in range(3):
        try:
            for payload in pending_rows:
                db.add(MessageReviewEventModel(**payload))
            db.commit()
            return {"created": len(pending_rows)}
        except OperationalError as exc:
            db.rollback()
            if "database is locked" not in str(exc).lower() or attempt == 2:
                raise HTTPException(status_code=503, detail="review-events persistence failed") from exc
            await asyncio.sleep(0.15 * (attempt + 1))

    return {"created": 0}


@router.post("/proactive", response_model=ChatResponse)
async def send_proactive_story(request: ProactiveStoryRequest, db: Session = Depends(get_db)):
    """Queue-backed proactive story generation with blocking response."""
    enforce_test_user(request.user_id)
    try:
        task = await queue_service.enqueue_proactive_story(
            db=db,
            user_id=request.user_id,
            persona_id=request.persona_id,
            note=request.note,
            source="proactive_api",
        )
        status = await queue_service.wait_for_task(db, task.id)
        if status.status == "done" and status.result:
            return status.result
        raise HTTPException(status_code=502, detail=status.error or "proactive task failed")
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (LLMProviderError, ImageProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/unanswered/{session_id}")
async def get_unanswered_messages(
    session_id: int,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """Get latest unanswered state for user messages within a session."""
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
            MessageReviewEventModel,
            MessageModel.content.label("user_message_content"),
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
        .order_by(MessageReviewEventModel.created_at.desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "session_id": item.MessageReviewEventModel.session_id,
            "persona_id": item.MessageReviewEventModel.persona_id,
            "user_message_id": item.MessageReviewEventModel.user_message_id,
            "user_message": item.user_message_content,
            "ai_message_id": item.MessageReviewEventModel.ai_message_id,
            "status": item.MessageReviewEventModel.status,
            "reason": item.MessageReviewEventModel.reason,
            "score": item.MessageReviewEventModel.score,
            "created_at": item.MessageReviewEventModel.created_at,
        }
        for item in rows
    ]
