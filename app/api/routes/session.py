"""
Session management endpoints.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import ImageEventModel, MessageModel, SessionModel, UserModel
from app.schemas.schemas import (
    PersonaInitRequest,
    SessionInfo,
    SessionCreateResponse,
    SessionDebugStateRequest,
)
from app.services.persona_manager import PersonaManager
from app.api.user_guard import enforce_test_user

router = APIRouter()
persona_manager = PersonaManager()


def _sanitize_image_url(image_url: Optional[str]) -> Optional[str]:
    if not image_url:
        return None
    lowered = str(image_url).strip().lower()
    blocked_hosts = ("https://img.example/", "http://img.example/")
    if any(lowered.startswith(host) for host in blocked_hosts):
        return None
    return image_url


def _resolve_variant_choice(requested_variant: Optional[str]) -> Optional[str]:
    if requested_variant and persona_manager.has_variant(requested_variant):
        return requested_variant
    return persona_manager.pick_random_variant()

def _resolve_relationship_stage(persona, affection: float) -> str:
    stages = sorted(persona.mechanics.relationship_stages, key=lambda s: s.min_affection)
    for stage in stages:
        if stage.min_affection <= affection <= stage.max_affection:
            return stage.name
    if affection < stages[0].min_affection:
        return stages[0].name
    return stages[-1].name


@router.post("/init", response_model=SessionCreateResponse)
async def init_session(request: PersonaInitRequest, db: Session = Depends(get_db)):
    """Initialize a new session with a persona."""
    enforce_test_user(request.user_id)
    # Check if persona exists
    persona = persona_manager.load_persona(request.persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail=f"Persona '{request.persona_id}' not found")

    variant_id = _resolve_variant_choice(request.persona_variant)
    
    # Get or create user
    user = db.query(UserModel).filter(UserModel.user_id == request.user_id).first()
    if not user:
        user = UserModel(user_id=request.user_id, name=request.user_name)
        db.add(user)
        db.commit()
        db.refresh(user)
    
    # Check for existing active session
    existing = db.query(SessionModel).filter(
        SessionModel.user_id == request.user_id,
        SessionModel.persona_id == request.persona_id,
        SessionModel.status == "active"
    ).first()
    
    if existing:
        if not existing.relationship_stage:
            existing.relationship_stage = _resolve_relationship_stage(persona, float(existing.affection))

        if existing.persona_variant is None and variant_id:
            existing.persona_variant = variant_id
            db.commit()

        return SessionCreateResponse(
            id=existing.id,
            user_id=existing.user_id,
            persona_id=existing.persona_id,
            affection=existing.affection,
            relationship_stage=existing.relationship_stage,
            status=existing.status,
            persona_variant=existing.persona_variant,
            last_proactive_at=existing.last_proactive_at,
        )

    # Create new session
    initial_affection = float(persona.mechanics.affection_start)
    session = SessionModel(
        user_id=request.user_id,
        persona_id=request.persona_id,
        affection=initial_affection,
        relationship_stage=_resolve_relationship_stage(persona, initial_affection),
        low_affection_streak=0,
        status="active",
        breakup_reason=None,
        persona_variant=variant_id,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    
    return SessionCreateResponse(
        id=session.id,
        user_id=session.user_id,
        persona_id=session.persona_id,
        affection=session.affection,
        relationship_stage=session.relationship_stage,
        status=session.status,
        persona_variant=session.persona_variant,
        last_proactive_at=session.last_proactive_at,
    )


@router.get("/{session_id}", response_model=SessionInfo)
async def get_session(session_id: int, db: Session = Depends(get_db)):
    """Get session information."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return SessionInfo(
        id=session.id,
        user_id=session.user_id,
        persona_id=session.persona_id,
        affection=session.affection,
        relationship_stage=session.relationship_stage,
        low_affection_streak=int(session.low_affection_streak or 0),
        status=session.status,
        message_count=session.message_count,
        persona_variant=session.persona_variant,
        last_proactive_at=session.last_proactive_at,
        created_at=session.created_at,
        last_interaction=session.last_interaction
    )


@router.get("/{session_id}/updates")
async def get_session_updates(
    session_id: int,
    since_id: Optional[int] = None,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """Return AI messages created after `since_id` for a session."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    query = (
        db.query(MessageModel)
        .filter(
            MessageModel.session_id == session_id,
            MessageModel.role == "ai",
        )
        .order_by(MessageModel.id.asc())
    )
    if since_id:
        query = query.filter(MessageModel.id > since_id)

    rows = query.limit(limit).all()
    message_ids = [row.id for row in rows]
    image_event_map = {}
    if message_ids:
        image_events = (
            db.query(ImageEventModel)
            .filter(ImageEventModel.message_id.in_(message_ids))
            .all()
        )
        for event in image_events:
            image_event_map[int(event.message_id)] = int(event.id)

    return [
        {
            "message_id": row.id,
            "content": row.content,
            "image_url": _sanitize_image_url(row.image_url),
            "audio_url": row.audio_url,
            "image_analysis_ref": image_event_map.get(int(row.id)),
            "created_at": row.created_at,
            "affection_after": row.affection_after,
        }
        for row in rows
    ]


@router.delete("/{session_id}")
async def end_session(session_id: int, db: Session = Depends(get_db)):
    """End a session."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    session.status = "ended"
    db.commit()
    
    return {"message": "Session ended", "session_id": session_id}


@router.post("/debug/state", response_model=SessionInfo)
async def debug_update_session_state(request: SessionDebugStateRequest, db: Session = Depends(get_db)):
    """Debug-only endpoint: override active session relationship/affection values."""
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

    persona = persona_manager.load_persona(request.persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail=f"Persona '{request.persona_id}' not found")

    stage_names = {stage.name for stage in persona.mechanics.relationship_stages}
    if request.relationship_stage and request.relationship_stage not in stage_names:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid relationship_stage '{request.relationship_stage}'",
        )

    if request.affection is not None:
        session.affection = float(max(0.0, min(100.0, request.affection)))

    if request.relationship_stage:
        session.relationship_stage = request.relationship_stage
    elif request.affection is not None:
        session.relationship_stage = _resolve_relationship_stage(persona, float(session.affection))

    session.last_interaction = datetime.now()
    db.commit()
    db.refresh(session)

    return SessionInfo(
        id=session.id,
        user_id=session.user_id,
        persona_id=session.persona_id,
        affection=session.affection,
        relationship_stage=session.relationship_stage,
        low_affection_streak=int(session.low_affection_streak or 0),
        status=session.status,
        message_count=int(session.message_count or 0),
        persona_variant=session.persona_variant,
        last_proactive_at=session.last_proactive_at,
        created_at=session.created_at,
        last_interaction=session.last_interaction,
    )
