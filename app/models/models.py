"""
SQLAlchemy database models.
"""
from sqlalchemy import Column, Integer, String, Float, DateTime, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database import Base


class UserModel(Base):
    """User configuration and state."""
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, default="User")
    created_at = Column(DateTime, default=datetime.now)
    last_active = Column(DateTime, default=datetime.now)
    
    # Relationships
    sessions = relationship("SessionModel", back_populates="user")
    memories = relationship("MemoryModel", back_populates="user")


class SessionModel(Base):
    """Active session with a persona."""
    __tablename__ = "sessions"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.user_id"), nullable=False)
    persona_id = Column(String, nullable=False)
    persona_variant = Column(String, nullable=True)
    affection = Column(Float, default=30.0)
    relationship_stage = Column(String, nullable=True)
    low_affection_streak = Column(Integer, default=0)
    status = Column(String, default="active")  # active, warning, breakup, ending
    breakup_reason = Column(String, nullable=True)  # neglect, violation
    memory_cursor_message_id = Column(Integer, nullable=True)
    memory_dirty = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.now)
    last_interaction = Column(DateTime, default=datetime.now)
    last_proactive_at = Column(DateTime, nullable=True)
    message_count = Column(Integer, default=0)
    
    # Relationships
    user = relationship("UserModel", back_populates="sessions")
    messages = relationship("MessageModel", back_populates="session")


class MessageModel(Base):
    """Individual message in conversation."""
    __tablename__ = "messages"
    
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    role = Column(String, nullable=False)  # user, ai, system
    content = Column(Text, nullable=False)
    image_url = Column(String, nullable=True)
    audio_url = Column(String, nullable=True)
    affection_before = Column(Float, nullable=True)
    affection_after = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    
    # Relationships
    session = relationship("SessionModel", back_populates="messages")


class MemoryModel(Base):
    """Consolidated memory fragment."""
    __tablename__ = "memories"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.user_id"), nullable=False)
    persona_id = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    memory_type = Column(String, default="episodic")  # episodic, semantic, reflective
    memory_key = Column(String, nullable=True, index=True)
    trigger_tags_json = Column(Text, nullable=True, default="[]")
    meta_json = Column(Text, nullable=True, default="{}")
    importance = Column(Float, default=0.5)
    decay_rate = Column(Float, default=0.1)
    stability = Column(Float, default=1.0)  # For Ebbinghaus forgetting curve
    retention_score = Column(Float, default=1.0)
    created_at = Column(DateTime, default=datetime.now)
    last_accessed = Column(DateTime, default=datetime.now)
    access_count = Column(Integer, default=0)
    
    # Relationships
    user = relationship("UserModel", back_populates="memories")


class MessageReviewEventModel(Base):
    """Audit log for whether user messages were answered by AI."""
    __tablename__ = "message_review_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    persona_id = Column(String, nullable=False, index=True)
    user_message_id = Column(Integer, ForeignKey("messages.id"), nullable=False, index=True)
    ai_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True, index=True)
    status = Column(String, nullable=False, index=True)  # answered, unanswered
    reason = Column(String, nullable=False)  # forgotten, not_answered, ignored, expired
    score = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.now, index=True)


class PersonaBaseImageModel(Base):
    """Persistent baseline image profile per persona."""
    __tablename__ = "persona_base_images"

    id = Column(Integer, primary_key=True, index=True)
    persona_id = Column(String, unique=True, index=True, nullable=False)
    base_image_url = Column(String, nullable=True)
    source = Column(String, default="unknown")  # liblib, static, none
    seed = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now)


class ChannelUserBindingModel(Base):
    """Map connector platform users to local app users."""
    __tablename__ = "channel_user_bindings"
    __table_args__ = (
        UniqueConstraint("platform", "external_user_id", name="uq_channel_external_user"),
    )

    id = Column(Integer, primary_key=True, index=True)
    platform = Column(String, nullable=False, index=True)  # discord, line, openclaw...
    external_user_id = Column(String, nullable=False, index=True)
    local_user_id = Column(String, nullable=False, index=True)
    display_name = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    last_seen_at = Column(DateTime, default=datetime.now)


class ChatTaskModel(Base):
    """Persistent queue task for async chat processing."""
    __tablename__ = "chat_tasks"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    user_id = Column(String, nullable=False, index=True)
    persona_id = Column(String, nullable=False, index=True)
    task_type = Column(String, nullable=False, default="user_message", index=True)
    payload_json = Column(Text, nullable=False, default="{}")
    status = Column(String, nullable=False, default="pending", index=True)  # pending, running, done, failed
    priority = Column(Integer, nullable=False, default=100, index=True)
    source = Column(String, nullable=False, default="app", index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    scheduled_at = Column(DateTime, default=datetime.now, index=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)
    ai_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True, index=True)
    responded_message_ids = Column(Text, nullable=True, default="[]")
    result_json = Column(Text, nullable=True, default=None)
    created_at = Column(DateTime, default=datetime.now, index=True)


class ImageEventModel(Base):
    """Structured visual memory for generated/uploaded images."""
    __tablename__ = "image_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=False, index=True)
    source = Column(String, nullable=False, index=True)  # ai_generated | user_uploaded
    image_url = Column(String, nullable=False)
    scenario = Column(String, nullable=True, index=True)
    tags_json = Column(Text, nullable=True, default="[]")
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now, index=True)
