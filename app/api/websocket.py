"""
WebSocket streaming chat endpoint.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.database import SessionLocal
from app.services.chat_service import ChatService
from app.services.chat_queue_service import ChatQueueService
from app.services.image_provider import ImageProviderError
from app.services.llm_provider import LLMProviderError
from app.api.user_guard import enforce_test_user

router = APIRouter()
chat_service = ChatService()
queue_service = ChatQueueService(chat_service=chat_service)


@router.websocket("/chat/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for streaming chat."""
    await websocket.accept()
    db = SessionLocal()

    try:
        while True:
            raw = await websocket.receive_text()
            message = json.loads(raw)

            user_id = message.get("user_id")
            persona_id = message.get("persona_id")
            user_message = message.get("message") or message.get("content")

            if not user_id or not persona_id or not user_message:
                await websocket.send_json(
                    {
                        "delta": "Invalid websocket payload",
                        "is_final": True,
                    }
                )
                continue
            try:
                enforce_test_user(str(user_id))
            except HTTPException as exc:
                await websocket.send_json(
                    {
                        "delta": "",
                        "is_final": True,
                        "error": str(exc.detail),
                    }
                )
                continue

            task = await queue_service.enqueue_user_message(
                db=db,
                user_id=str(user_id),
                persona_id=str(persona_id),
                message=str(user_message),
                source="websocket",
                priority=100,
            )
            await websocket.send_json(
                {
                    "delta": "",
                    "is_final": False,
                    "task_id": task.id,
                    "status": "queued",
                }
            )
            status = await queue_service.wait_for_task(db, int(task.id), timeout_seconds=60.0)
            if status.status == "done" and status.result:
                result = status.result
                await websocket.send_json(
                    {
                        "delta": result.content,
                        "is_final": True,
                        "affection_change": result.affection_change,
                        "image_url": result.image_url,
                        "audio_url": result.audio_url,
                        "current_affection": result.current_affection,
                        "relationship_stage": result.relationship_stage,
                        "stage_changed": result.stage_changed,
                        "low_affection_streak": result.low_affection_streak,
                        "session_status": result.session_status,
                        "user_message_id": result.user_message_id,
                        "ai_message_id": result.ai_message_id,
                    }
                )
            else:
                await websocket.send_json(
                    {
                        "delta": "",
                        "is_final": True,
                        "error": status.error or "task failed",
                    }
                )

    except WebSocketDisconnect:
        print(f"WebSocket disconnected for session {session_id}")
    except (LLMProviderError, ImageProviderError) as exc:
        await websocket.send_json(
            {
                "delta": "",
                "is_final": True,
                "error": str(exc),
            }
        )
    finally:
        db.close()
