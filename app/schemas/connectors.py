"""Schemas for connector adapters and canonical message flow."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.enums import ConnectorPlatform


class CanonicalInboundMessage(BaseModel):
    """Canonical message shape consumed by connector service."""

    platform: ConnectorPlatform
    external_user_id: str
    message: str
    persona_id: str
    external_user_name: Optional[str] = None
    reply_token: Optional[str] = None


class CanonicalOutboundMessage(BaseModel):
    """Canonical outbound message shape returned by connector service."""

    platform: ConnectorPlatform
    local_user_id: str
    persona_id: str
    content: str
    image_url: Optional[str] = None
    relationship_stage: Optional[str] = None
    affection: float = 0.0
    created_at: datetime = Field(default_factory=datetime.now)


class ConnectorSendRequest(BaseModel):
    """Internal debug endpoint for sending a canonical message through connector stack."""

    platform: ConnectorPlatform
    external_user_id: str
    message: str
    persona_id: str
    external_user_name: Optional[str] = None
