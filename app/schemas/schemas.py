"""
Pydantic schemas for request/response validation.
"""
from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.enums import (
    MemoryType,
    MessageType,
    ModerationAction,
    ModerationCategory,
    PhotoEnvironment,
    PhotoMode,
    ScenarioType,
)


# ============ Request/Response Schemas ============

class ChatMessage(BaseModel):
    """Single chat message."""
    content: str
    message_type: MessageType = MessageType.USER
    timestamp: datetime = Field(default_factory=datetime.now)


class ChatRequest(BaseModel):
    """Chat request from user."""
    user_id: str
    persona_id: str
    message: str
    context_messages: Optional[int] = 15


class ChatSubmitRequest(BaseModel):
    """Async chat submit request that returns a task receipt."""
    user_id: str
    persona_id: str
    message: str
    source: str = "app"
    priority: int = 100


class ImageRecognitionResult(BaseModel):
    """Structured image understanding output."""
    tags: List[str] = Field(default_factory=list)
    summary: str = ""


class ScenePhotoRequest(BaseModel):
    """Request to proactively send a scene photo image."""
    user_id: str
    persona_id: str
    note: Optional[str] = None
    scenario: ScenarioType = ScenarioType.BATHROOM_SELFIE
    photo_mode: PhotoMode = PhotoMode.NORMAL
    environment: Optional[PhotoEnvironment] = None


class SelfieRequest(ScenePhotoRequest):
    """Backward-compatible alias for legacy selfie request clients."""


class ProactiveStoryRequest(BaseModel):
    """Request to trigger a proactive story/greeting."""
    user_id: str
    persona_id: str
    note: Optional[str] = None


class VoicePreviewRequest(BaseModel):
    """Request to synthesize preview voice for debug/testing."""
    user_id: str
    persona_id: str
    text: str
    voice_profile: Optional[str] = None


class ChatResponse(BaseModel):
    """Chat response from AI."""
    content: str
    message_type: MessageType = MessageType.AI
    affection_change: float = 0.0
    current_affection: float
    relationship_stage: Optional[str] = None
    stage_changed: bool = False
    low_affection_streak: int = 0
    session_status: Optional[str] = None
    user_message_id: Optional[int] = None
    ai_message_id: Optional[int] = None
    responded_message_ids: List[int] = Field(default_factory=list)
    scenario_triggered: Optional[ScenarioType] = None
    image_url: Optional[str] = None
    audio_url: Optional[str] = None
    image_debug: Optional[Dict[str, str]] = None
    recognized_image: Optional[ImageRecognitionResult] = None
    image_analysis_ref: Optional[int] = None
    moderation: Optional[Dict[str, str]] = None
    timestamp: datetime = Field(default_factory=datetime.now)


class ChatTaskReceipt(BaseModel):
    """Task receipt for async chat submission."""
    task_id: int
    session_id: int
    status: str
    queued_at: datetime


class ChatTaskStatusResponse(BaseModel):
    """Task status and optional result payload."""
    task_id: int
    session_id: int
    status: str
    task_type: str
    source: str
    attempt_count: int
    error: Optional[str] = None
    ai_message_id: Optional[int] = None
    responded_message_ids: List[int] = Field(default_factory=list)
    result: Optional[ChatResponse] = None
    scheduled_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class StreamChunk(BaseModel):
    """WebSocket streaming chunk."""
    delta: str
    is_final: bool = False
    affection_change: Optional[float] = None
    image_url: Optional[str] = None
    audio_url: Optional[str] = None
    current_affection: Optional[float] = None
    relationship_stage: Optional[str] = None
    image_debug: Optional[Dict[str, str]] = None
    moderation: Optional[Dict[str, str]] = None
    stage_changed: Optional[bool] = None
    low_affection_streak: Optional[int] = None
    session_status: Optional[str] = None
    user_message_id: Optional[int] = None
    ai_message_id: Optional[int] = None


class PersonaInitRequest(BaseModel):
    """Initialize a new persona session."""
    user_id: str
    persona_id: str
    user_name: Optional[str] = "User"
    persona_variant: Optional[str] = None


class AffectionUpdate(BaseModel):
    """Affection update event."""
    user_id: str
    persona_id: str
    change: float
    reason: str
    new_value: float


# ============ Memory Schemas ============

class MemoryFragment(BaseModel):
    """A single memory entry."""
    id: Optional[int] = None
    user_id: str
    persona_id: str
    content: str
    memory_type: MemoryType
    memory_key: Optional[str] = None
    trigger_tags: List[str] = Field(default_factory=list)
    meta: Dict[str, object] = Field(default_factory=dict)
    importance: float = Field(ge=0.0, le=1.0)
    decay_rate: float = 0.1
    created_at: datetime = Field(default_factory=datetime.now)
    last_accessed: datetime = Field(default_factory=datetime.now)
    access_count: int = 0


class MemoryConsolidationRequest(BaseModel):
    """Request to consolidate recent messages into memory."""
    user_id: str
    persona_id: str
    message_count: int = 10
    force: bool = False


# ============ Persona Schemas ============

class FewShotExample(BaseModel):
    """Few-shot example for persona training."""
    user: str
    ai: str


class LorebookEntry(BaseModel):
    """Keyword-triggered lore/context snippet."""
    id: str
    triggers: List[str] = Field(default_factory=list)
    content: str
    priority: int = 100


class VisualCore(BaseModel):
    """Visual appearance configuration."""
    base_prompt: str
    wardrobe: List[str]


class NeglectThreshold(BaseModel):
    """Cold violence thresholds."""
    warning_hours: int = 72
    breakup_hours: int = 168
    breakup_msg: str


class TabooRule(BaseModel):
    """Taboo trigger rule."""
    trigger: str
    penalty: float
    reaction: str


class RelationshipStage(BaseModel):
    """Relationship stage definition driven by persona config."""
    key: str
    name: str
    min_affection: int = Field(ge=0, le=100)
    max_affection: int = Field(ge=0, le=100)
    description: Optional[str] = None


class RelationshipRules(BaseModel):
    """Rules controlling stage movement and endings."""
    low_affection_breakup_threshold: int = Field(default=10, ge=0, le=100)
    low_affection_breakup_turns: int = Field(default=3, ge=1, le=20)
    completion_affection_threshold: int = Field(default=100, ge=0, le=100)
    completion_keywords: List[str] = Field(default_factory=list)
    completion_message: Optional[str] = None
    positive_keywords: Dict[str, float] = Field(default_factory=dict)
    negative_keywords: Dict[str, float] = Field(default_factory=dict)


class PersonaMechanics(BaseModel):
    """Game mechanics configuration."""
    affection_start: int = 30
    neglect_threshold: NeglectThreshold
    taboos: List[TabooRule] = []
    relationship_stages: List[RelationshipStage] = Field(
        default_factory=lambda: [
            RelationshipStage(key="stranger", name="Stranger", min_affection=0, max_affection=20),
            RelationshipStage(key="acquaintance", name="Acquaintance", min_affection=21, max_affection=40),
            RelationshipStage(key="friend", name="Friend", min_affection=41, max_affection=60),
            RelationshipStage(key="close", name="Close", min_affection=61, max_affection=80),
            RelationshipStage(key="girlfriend", name="Girlfriend", min_affection=81, max_affection=100),
        ]
    )
    relationship_rules: RelationshipRules = Field(default_factory=RelationshipRules)


class PersonaConfig(BaseModel):
    """Complete persona configuration."""
    persona_id: str
    name: str
    system_prompt_prefix: str
    few_shot_examples: List[FewShotExample]
    visual_core: VisualCore
    mechanics: PersonaMechanics
    personality_traits: Optional[Dict[str, float]] = None
    personality_tags: List[str] = Field(default_factory=list)
    style_rules: List[str] = Field(default_factory=list)
    post_history_instruction: Optional[str] = None
    lorebook_entries: List[LorebookEntry] = Field(default_factory=list)
    background_story: Optional[str] = None
    relationship_arc: Optional[str] = None


# ============ Session Schemas ============

class SessionInfo(BaseModel):
    """Session information response."""
    id: int
    user_id: str
    persona_id: str
    affection: float
    relationship_stage: Optional[str] = None
    low_affection_streak: int = 0
    status: str
    message_count: int
    persona_variant: Optional[str] = None
    last_proactive_at: Optional[datetime] = None
    created_at: datetime
    last_interaction: datetime


class SessionCreateResponse(BaseModel):
    """Response for session creation."""
    id: int
    user_id: str
    persona_id: str
    affection: float
    relationship_stage: Optional[str] = None
    status: str
    persona_variant: Optional[str] = None
    last_proactive_at: Optional[datetime] = None


class SessionDebugStateRequest(BaseModel):
    """Debug-only request to override active session state for testing."""
    user_id: str
    persona_id: str
    affection: Optional[float] = Field(default=None, ge=0, le=100)
    relationship_stage: Optional[str] = None


# ============ Health Check ============

class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str
    llm_provider: str
    image_provider: str


class ConfigResponse(BaseModel):
    """Runtime flags exposed to clients."""
    app_env: str = "dev"
    app_default_user_id: str = "xiaowang"
    enforce_test_user_only: bool
    test_user_id: str


class ReviewEventCreate(BaseModel):
    """Single review event written by front-end correlation pass."""
    session_id: int
    persona_id: str
    user_message_id: int
    ai_message_id: Optional[int] = None
    status: str
    reason: str
    score: Optional[float] = None


class ReviewEventBatchRequest(BaseModel):
    """Batch request to persist review events."""
    events: List[ReviewEventCreate]


class ModerationResult(BaseModel):
    """Structured moderation result for a user message."""
    category: ModerationCategory = ModerationCategory.NORMAL
    severity: str = "none"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    rationale: str = ""


class ModerationDecision(BaseModel):
    """Resolved runtime action from moderation result."""
    action: ModerationAction
    category: ModerationCategory
    penalty: float = 0.0
    rationale: str = ""
