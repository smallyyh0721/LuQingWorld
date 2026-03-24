"""Connector webhook routes for Discord/LINE channel integrations."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.schemas.connectors import CanonicalInboundMessage, ConnectorSendRequest
from app.schemas.enums import ConnectorPlatform
from app.services.connector_service import ConnectorService
from app.services.persona_manager import PersonaManager

router = APIRouter()
connector_service = ConnectorService()
persona_manager = PersonaManager()


def _default_persona_id() -> str:
    personas = persona_manager.get_all_personas()
    if personas:
        return personas[0].persona_id
    return "luqing"


def _check_connector_enabled() -> None:
    if not settings.CONNECTORS_ENABLED:
        raise HTTPException(status_code=403, detail="Connectors are disabled by CONNECTORS_ENABLED=false")


def _require_non_test_user_mode() -> None:
    if settings.ENFORCE_TEST_USER_ONLY:
        raise HTTPException(
            status_code=400,
            detail="ENFORCE_TEST_USER_ONLY=true blocks connector users; set it to false for connector mode.",
        )


def _verify_discord_signature(secret: str, body: bytes, signature: str, timestamp: str) -> bool:
    if not secret or not signature or not timestamp:
        return False
    signed = f"{timestamp}.{body.decode('utf-8', errors='ignore')}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, signature)


def _verify_line_signature(secret: str, body: bytes, signature: str) -> bool:
    if not secret or not signature:
        return False
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, signature)


def _extract_discord_inbound(payload: Dict[str, Any]) -> CanonicalInboundMessage:
    # Supports canonical gateway payload and lightweight custom payload for local tests.
    if all(key in payload for key in ("external_user_id", "message")):
        return CanonicalInboundMessage(
            platform=ConnectorPlatform.DISCORD,
            external_user_id=str(payload["external_user_id"]),
            message=str(payload["message"]),
            persona_id=str(payload.get("persona_id") or _default_persona_id()),
            external_user_name=(str(payload.get("external_user_name")) if payload.get("external_user_name") else None),
        )

    content = str(payload.get("content") or "").strip()
    author = payload.get("author") or {}
    user_id = str(author.get("id") or payload.get("user_id") or "").strip()
    user_name = (author.get("username") or payload.get("username")) if isinstance(author, dict) else payload.get("username")
    persona_id = str(payload.get("persona_id") or _default_persona_id())
    if not user_id or not content:
        raise HTTPException(status_code=400, detail="Invalid Discord webhook payload: missing user/content")
    return CanonicalInboundMessage(
        platform=ConnectorPlatform.DISCORD,
        external_user_id=user_id,
        message=content,
        persona_id=persona_id,
        external_user_name=str(user_name) if user_name else None,
    )


def _extract_line_inbounds(payload: Dict[str, Any]) -> List[CanonicalInboundMessage]:
    events = payload.get("events") or []
    inbounds: List[CanonicalInboundMessage] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") != "message":
            continue
        message = event.get("message") or {}
        if message.get("type") != "text":
            continue
        source = event.get("source") or {}
        user_id = str(source.get("userId") or "").strip()
        text = str(message.get("text") or "").strip()
        if not user_id or not text:
            continue
        persona_id = str(event.get("persona_id") or payload.get("persona_id") or _default_persona_id())
        inbounds.append(
            CanonicalInboundMessage(
                platform=ConnectorPlatform.LINE,
                external_user_id=user_id,
                message=text,
                persona_id=persona_id,
                reply_token=str(event.get("replyToken") or ""),
            )
        )
    return inbounds


@router.post("/{platform}/send")
async def send_via_connector(
    platform: ConnectorPlatform,
    request: ConnectorSendRequest,
    db: Session = Depends(get_db),
):
    """Debug-only canonical send endpoint for connector development."""
    _check_connector_enabled()
    _require_non_test_user_mode()
    if platform != request.platform:
        raise HTTPException(status_code=400, detail="Path platform and payload platform mismatch")
    outbound = await connector_service.handle_inbound(
        db,
        CanonicalInboundMessage(
            platform=request.platform,
            external_user_id=request.external_user_id,
            message=request.message,
            persona_id=request.persona_id,
            external_user_name=request.external_user_name,
        ),
    )
    return {"ok": True, "outbound": outbound.model_dump()}


@router.post("/discord/webhook")
async def discord_webhook(request: Request, db: Session = Depends(get_db)):
    """Handle Discord webhook payload and process one inbound text message."""
    _check_connector_enabled()
    _require_non_test_user_mode()

    raw_body = await request.body()
    sig = request.headers.get("X-Signature", "")
    ts = request.headers.get("X-Signature-Timestamp", "")
    if not _verify_discord_signature(settings.DISCORD_SIGNING_SECRET or "", raw_body, sig, ts):
        raise HTTPException(status_code=401, detail="Invalid Discord signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {exc}") from exc

    inbound = _extract_discord_inbound(payload)
    outbound = await connector_service.handle_inbound(db, inbound)
    return {"ok": True, "platform": "discord", "reply": outbound.model_dump()}


@router.post("/line/webhook")
async def line_webhook(request: Request, db: Session = Depends(get_db)):
    """Handle LINE webhook events and return canonical replies for text messages."""
    _check_connector_enabled()
    _require_non_test_user_mode()

    raw_body = await request.body()
    signature = request.headers.get("X-Line-Signature", "")
    if not _verify_line_signature(settings.LINE_CHANNEL_SECRET or "", raw_body, signature):
        raise HTTPException(status_code=401, detail="Invalid LINE signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {exc}") from exc

    inbounds = _extract_line_inbounds(payload)
    replies = []
    for inbound in inbounds:
        outbound = await connector_service.handle_inbound(db, inbound)
        replies.append(
            {
                "reply_token": inbound.reply_token or "",
                "platform": "line",
                "reply": outbound.model_dump(),
            }
        )
    return {"ok": True, "count": len(replies), "replies": replies}
