"""Text-to-speech service with GLM primary and MiniMax fallback."""
from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from app.core.config import settings
from openai import AsyncOpenAI

logger = logging.getLogger(__name__)


class TTSService:
    """Generate spoken audio files for AI responses.

    This service is for speech/reading only and is not used for singing.
    """

    def __init__(self):
        self.audio_dir = Path(settings.AUDIO_PATH)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.glm_client = AsyncOpenAI(api_key=settings.GLM_API_KEY, base_url=settings.GLM_BASE_URL)
        self.minimax_client = AsyncOpenAI(
            api_key=settings.MINIMAX_API_KEY,
            base_url=settings.MINIMAX_BASE_URL,
        )

    async def synthesize(self, *, text: str, voice_profile: Optional[str] = None) -> Optional[str]:
        content = (text or "").strip()
        if not content:
            return None
        self.cleanup_expired_files()

        filename = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:10]}.mp3"
        output_path = self.audio_dir / filename
        voice = (voice_profile or "alloy").strip() or "alloy"

        if await self._try_speech_create(self.glm_client, settings.GLM_TTS_MODEL, voice, content, output_path):
            return f"/static/audio/{filename}"
        if settings.MINIMAX_API_KEY:
            if await self._try_speech_create(self.minimax_client, settings.MINIMAX_TTS_MODEL, voice, content, output_path):
                return f"/static/audio/{filename}"
        return None

    async def _try_speech_create(
        self,
        client: AsyncOpenAI,
        model: str,
        voice: str,
        text: str,
        output_path: Path,
    ) -> bool:
        try:
            response = await client.audio.speech.create(
                model=model,
                voice=voice,
                input=text[:1600],
                response_format="mp3",
            )
            audio_bytes = response.read()
            if not audio_bytes:
                logger.warning("TTS response returned empty audio bytes (model=%s, voice=%s)", model, voice)
                return False
            output_path.write_bytes(audio_bytes)
            logger.info("TTS audio generated successfully: %s (%d bytes)", output_path.name, len(audio_bytes))
            return True
        except Exception as e:
            logger.error("TTS generation failed (model=%s, voice=%s): %s", model, voice, e)
            return False

    def cleanup_expired_files(self) -> None:
        ttl_hours = max(1, int(settings.AUDIO_FILE_TTL_HOURS))
        deadline = datetime.utcnow() - timedelta(hours=ttl_hours)
        for item in self.audio_dir.glob("*.mp3"):
            try:
                mtime = datetime.utcfromtimestamp(os.path.getmtime(item))
                if mtime < deadline:
                    item.unlink(missing_ok=True)
            except Exception:
                continue
