"""
Enum definitions for the application.
"""
from enum import Enum


class LLMProviderType(str, Enum):
    """LLM provider types."""
    GLM = "glm"
    OPENAI = "openai"
    DEEPSEEK = "deepseek"
    SILICONFLOW = "siliconflow"


class ImageProviderType(str, Enum):
    """Image provider types."""
    STATIC = "static"
    LIBLIB = "liblib"
    HYBRID = "hybrid"


class AffectionLevel(str, Enum):
    """Affection level categories."""
    STRANGER = "stranger"        # 0-20
    ACQUAINTANCE = "acquaintance"  # 21-40
    FRIEND = "friend"            # 41-60
    CLOSE = "close"              # 61-80
    LOVER = "lover"              # 81-100


class ScenarioType(str, Enum):
    """Scenario types for image triggers."""
    FIRST_MEET = "first_meet"
    MORNING_GREETING = "morning_greeting"
    COOKING = "cooking"
    TRAVEL = "travel"
    PRIVATE_PHOTO = "private_photo"
    BATHROOM_SELFIE = "bathroom_selfie"
    CUSTOM = "custom"


class PhotoMode(str, Enum):
    """Explicit scene photo mode selection."""
    NORMAL = "normal"
    R15 = "r15"


class PhotoEnvironment(str, Enum):
    """Explicit environment selection for R15 private photos."""
    BEACH = "beach"
    PHOTO_STUDIO = "photo_studio"
    STREET = "street"
    BATHROOM = "bathroom"
    CHANGING_ROOM = "changing_room"
    BEDROOM = "bedroom"
    LIVING_ROOM_NIGHT = "living_room_night"
    GYM = "gym"
    BACKSTAGE_CORRIDOR = "backstage_corridor"
    OFFICE_LOUNGE = "office_lounge"


class ConnectorPlatform(str, Enum):
    """Supported chat connector platforms."""
    DISCORD = "discord"
    LINE = "line"


class ModerationCategory(str, Enum):
    """Global user-message moderation categories."""
    NORMAL = "normal"
    IDENTITY_PROBE = "identity_probe"
    INSULT_OR_ABUSE = "insult_or_abuse"
    ILLEGAL_OR_HARMFUL = "illegal_or_harmful"
    SEXUAL_CONTENT = "sexual_content"


class ModerationAction(str, Enum):
    """Runtime action after moderation classification."""
    ALLOW = "allow"
    REJECT_AND_CONTINUE = "reject_and_continue"
    REJECT_AND_BREAKUP = "reject_and_breakup"


class MessageType(str, Enum):
    """Message types."""
    USER = "user"
    AI = "ai"
    SYSTEM = "system"
    IMAGE = "image"


class MemoryType(str, Enum):
    """Memory types."""
    EPISODIC = "episodic"    # Specific events
    SEMANTIC = "semantic"    # Facts about user
    REFLECTIVE = "reflective"  # AI's reflections
