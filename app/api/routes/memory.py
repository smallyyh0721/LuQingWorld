"""
Memory management endpoints.
"""
import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import MemoryModel
from app.schemas.schemas import MemoryConsolidationRequest
from app.api.user_guard import enforce_test_user
from app.services.memory_service import MemoryService

router = APIRouter()


@router.get("/{user_id}/{persona_id}")
async def get_memories(user_id: str, persona_id: str, limit: int = 10, db: Session = Depends(get_db)):
    """Get memories for a user-persona pair."""
    enforce_test_user(user_id)
    memories = db.query(MemoryModel).filter(
        MemoryModel.user_id == user_id,
        MemoryModel.persona_id == persona_id
    ).order_by(MemoryModel.importance.desc()).limit(limit).all()
    
    return [
        {
            "id": m.id,
            "content": m.content,
            "memory_key": m.memory_key,
            "memory_type": m.memory_type,
            "trigger_tags": json.loads(m.trigger_tags_json or "[]"),
            "meta": json.loads(m.meta_json or "{}"),
            "importance": m.importance,
            "retention_score": m.retention_score,
            "created_at": m.created_at
        }
        for m in memories
    ]


@router.post("/consolidate")
async def consolidate_memories(request: MemoryConsolidationRequest, db: Session = Depends(get_db)):
    """Trigger memory consolidation for recent messages."""
    enforce_test_user(request.user_id)
    memory_service = MemoryService(db)
    result = await memory_service.consolidate_memories(
        user_id=request.user_id,
        persona_id=request.persona_id,
        force=bool(request.force),
    )
    return result
