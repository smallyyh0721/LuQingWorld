"""Placeholder singing capability service.

This service only detects singing requests and centralizes future capability
expansion. It does not generate songs in the current product stage.
"""
from __future__ import annotations

import re
from typing import Optional

from app.core.config import settings
from app.schemas.schemas import PersonaConfig


class SingingService:
    """Detect singing intent and provide current-stage rejection behavior."""

    def __init__(self) -> None:
        self.enabled = bool(settings.SINGING_ENABLED)
        self.provider = (settings.SINGING_PROVIDER or "").strip() or None

    def can_handle_singing_request(self) -> bool:
        return self.enabled and bool(self.provider)

    def detect_singing_intent(self, user_message: str) -> bool:
        text = (user_message or "").strip().lower()
        if not text:
            return False

        phrase_markers = (
            "会唱歌",
            "唱歌",
            "唱一首",
            "唱首",
            "给我唱",
            "给你唱",
            "唱一下",
            "哼两句",
            "哼一段",
            "来段副歌",
            "生日歌",
            "sing for me",
            "sing a song",
            "can you sing",
            "sing me",
        )
        if any(marker in text for marker in phrase_markers):
            return True

        return bool(re.search(r"\bsing\b", text))

    def build_rejection_reply(self, *, persona: Optional[PersonaConfig], user_message: str) -> str:
        is_zh = bool(re.search(r"[\u4e00-\u9fff]", user_message or ""))
        name = (persona.name if persona else "").strip()
        if is_zh:
            if name:
                return f"唱歌这件事我现在还真做不到，不想拿几句歌词糊弄你。要是你愿意，我可以陪你聊歌，或者念一小段话给你听。"
            return "唱歌这件事我现在还真做不到，不想拿几句歌词糊弄你。要是你愿意，我可以陪你聊歌，或者念一小段话给你听。"
        return (
            "I can't actually sing right now, and I don't want to fake it with typed lyrics. "
            "If you want, I can still talk music with you or read a short line out loud."
        )
