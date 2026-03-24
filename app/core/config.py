"""
Application configuration settings.
"""
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore"  # Ignore extra env vars like system DEBUG
    )
    
    # LLM Configuration
    APP_ENV: str = "dev"  # dev | demo | prod
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    APP_DEFAULT_USER_ID: str = "xiaowang"
    LLM_PROVIDER: str = "glm"
    GLM_API_KEY: str = ""
    GLM_BASE_URL: str = "https://open.bigmodel.cn/api/paas/v4/"
    GLM_MODEL: str = "glm-4.7"
    MINIMAX_API_KEY: str = ""
    MINIMAX_BASE_URL: str = "https://api.minimax.chat/v1"
    MINIMAX_MODEL: str = "MiniMax-Text-01"
    GLM_VISION_MODEL: str = "glm-4.1v-thinking-flash"
    MINIMAX_VISION_MODEL: str = "MiniMax-Text-01"
    GLM_TTS_MODEL: str = "tts-1"
    MINIMAX_TTS_MODEL: str = "speech-01-hd"
    LLM_FALLBACK_FAILURE_THRESHOLD: int = 3
    ENFORCE_TEST_USER_ONLY: bool = True
    TEST_USER_ID: str = "test"
    
    # Image Configuration
    IMAGE_PROVIDER: str = "hybrid"  # static | liblib | hybrid
    LIBLIB_ACCESS_KEY: Optional[str] = None
    LIBLIB_SECRET_KEY: Optional[str] = None
    LIBLIB_BASE_URL: str = "https://openapi.liblibai.cloud"
    LIBLIB_TEXT2IMG_PATH: str = "/api/generate/webui/text2img"
    LIBLIB_STATUS_PATH: str = "/api/generate/webui/status"
    LIBLIB_TEMPLATE_UUID: str = "e10adc3949ba59abbe56e057f20f883e"
    LIBLIB_CHECKPOINT_ID: Optional[str] = None
    LIBLIB_R15_TEMPLATE_UUID: Optional[str] = None
    LIBLIB_R15_CHECKPOINT_ID: Optional[str] = None
    LIBLIB_R15_FALLBACK_TEMPLATE_UUID: Optional[str] = None
    LIBLIB_R15_FALLBACK_CHECKPOINT_ID: Optional[str] = None
    LIBLIB_POLL_INTERVAL_SECONDS: int = 3
    LIBLIB_POLL_TIMEOUT_SECONDS: int = 120
    LIBLIB_TIMEOUT_SECONDS: int = 30
    
    # Database
    DATABASE_URL: str = "sqlite:///./data/app.db"
    
    # Scheduler
    SCHEDULER_ENABLED: bool = True
    MEMORY_DECAY_INTERVAL_HOURS: int = 24
    MEMORY_CONSOLIDATION_INTERVAL_MINUTES: int = 10
    NEGLECT_CHECK_INTERVAL_HOURS: int = 1
    
    # App Settings - use APP_DEBUG to avoid conflict with system DEBUG
    APP_DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    # Connector integrations
    CONNECTORS_ENABLED: bool = False
    DISCORD_BOT_TOKEN: Optional[str] = None
    DISCORD_SIGNING_SECRET: Optional[str] = None
    LINE_CHANNEL_SECRET: Optional[str] = None
    LINE_CHANNEL_ACCESS_TOKEN: Optional[str] = None
    
    # Paths
    PERSONAS_PATH: str = "data/personas"
    IMAGES_PATH: str = "data/images"
    LUQING_VARIANTS_PATH: str = "data/persona_variants"
    UPLOADS_PATH: str = "data/uploads"
    AUDIO_PATH: str = "data/audio"
    MAX_UPLOAD_MB: int = 10
    TTS_TRIGGER_PROBABILITY: float = 0.05
    AUDIO_FILE_TTL_HOURS: int = 24
    SINGING_ENABLED: bool = False
    SINGING_PROVIDER: Optional[str] = None

    # Proactive story cadence
    PROACTIVE_INTERVAL_MINUTES: int = 7

    @field_validator("LLM_PROVIDER")
    @classmethod
    def validate_llm_provider(cls, value: str) -> str:
        """Project Eve runtime enforces GLM as the only LLM backend."""
        normalized = value.lower().strip()
        if normalized != "glm":
            raise ValueError("LLM_PROVIDER must be 'glm'")
        return normalized

    @field_validator("APP_ENV")
    @classmethod
    def validate_app_env(cls, value: str) -> str:
        normalized = value.lower().strip()
        if normalized not in {"dev", "demo", "prod"}:
            raise ValueError("APP_ENV must be one of: dev, demo, prod")
        return normalized

    @field_validator("IMAGE_PROVIDER")
    @classmethod
    def validate_image_provider(cls, value: str) -> str:
        """Supported image provider modes."""
        normalized = value.lower().strip()
        if normalized not in {"static", "liblib", "hybrid"}:
            raise ValueError("IMAGE_PROVIDER must be one of: static, liblib, hybrid")
        return normalized
    
    @property
    def DEBUG(self) -> bool:
        """Alias for APP_DEBUG."""
        return self.APP_DEBUG

    def startup_warnings(self) -> List[str]:
        """Return non-blocking startup warnings for potentially risky config gaps."""
        warnings: List[str] = []
        if self.APP_ENV in {"demo", "prod"} and self.ENFORCE_TEST_USER_ONLY:
            warnings.append(
                "ENFORCE_TEST_USER_ONLY=true blocks non-test users; set it to false for demo/prod deployments."
            )
        if self.IMAGE_PROVIDER in {"liblib", "hybrid"}:
            if not (self.LIBLIB_R15_TEMPLATE_UUID or "").strip():
                warnings.append(
                    "LIBLIB_R15_TEMPLATE_UUID is not set; R15 private photo uses default template. Dedicated R15 template is strongly recommended."
                )
            if not (self.LIBLIB_R15_CHECKPOINT_ID or "").strip():
                warnings.append(
                    "LIBLIB_R15_CHECKPOINT_ID is not set; R15 private photo uses default checkpoint. Dedicated R15 checkpoint is strongly recommended."
                )
            if not (
                (self.LIBLIB_R15_FALLBACK_TEMPLATE_UUID or "").strip()
                or (self.LIBLIB_R15_FALLBACK_CHECKPOINT_ID or "").strip()
            ):
                warnings.append(
                    "LIBLIB_R15_FALLBACK_TEMPLATE_UUID / LIBLIB_R15_FALLBACK_CHECKPOINT_ID are not set; blocked R15 retries cannot switch to a backup model profile."
                )
        if self.CONNECTORS_ENABLED:
            if not (self.DISCORD_SIGNING_SECRET or "").strip():
                warnings.append(
                    "CONNECTORS_ENABLED=true but DISCORD_SIGNING_SECRET is empty; Discord webhook verification will fail."
                )
            if not (self.LINE_CHANNEL_SECRET or "").strip():
                warnings.append(
                    "CONNECTORS_ENABLED=true but LINE_CHANNEL_SECRET is empty; LINE webhook verification will fail."
                )
        return warnings


# Global settings instance
settings = Settings()
