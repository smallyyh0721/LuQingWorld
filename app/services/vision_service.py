"""Vision understanding service with GLM primary and MiniMax fallback."""
from __future__ import annotations

import json
from typing import List, Optional

from app.core.config import settings
from app.schemas.schemas import ImageRecognitionResult
from app.services.llm_provider import LLMProviderError
from openai import AsyncOpenAI


class VisionService:
    """Image understanding wrapper with fallback."""

    def __init__(self):
        self.glm_client = AsyncOpenAI(
            api_key=settings.GLM_API_KEY,
            base_url=settings.GLM_BASE_URL,
        )
        self.minimax_client = AsyncOpenAI(
            api_key=settings.MINIMAX_API_KEY,
            base_url=settings.MINIMAX_BASE_URL,
        )

    async def describe_image(self, *, image_url: Optional[str] = None, image_b64: Optional[str] = None) -> ImageRecognitionResult:
        """Describe image as tags + concise summary."""
        if not image_url and not image_b64:
            raise LLMProviderError("No image provided for recognition")

        prompt = (
            "Analyze the image and return JSON only: "
            "{\"tags\": [\"tag1\", \"tag2\"], \"summary\": \"one short sentence\"}. "
            "Tags should be concrete objects/scenes."
        )
        try:
            payload = await self._vision_chat(
                client=self.glm_client,
                model=settings.GLM_VISION_MODEL,
                prompt=prompt,
                image_url=image_url,
                image_b64=image_b64,
            )
            return self._parse_result(payload)
        except Exception:
            if settings.MINIMAX_API_KEY:
                try:
                    payload = await self._vision_chat(
                        client=self.minimax_client,
                        model=settings.MINIMAX_VISION_MODEL,
                        prompt=prompt,
                        image_url=image_url,
                        image_b64=image_b64,
                    )
                    return self._parse_result(payload)
                except Exception:
                    pass
        return ImageRecognitionResult(tags=["unknown"], summary="I can see an image but cannot parse details now.")

    async def describe_image_for_question(
        self,
        *,
        question: str,
        image_url: Optional[str] = None,
        image_b64: Optional[str] = None,
    ) -> ImageRecognitionResult:
        """Describe image with extra focus on the user's latest question."""
        if not image_url and not image_b64:
            raise LLMProviderError("No image provided for recognition")

        prompt = (
            "Analyze the image with emphasis on the user's question and return JSON only: "
            "{\"tags\": [\"tag1\", \"tag2\"], \"summary\": \"one short sentence\"}. "
            f"User question: {question}"
        )
        try:
            payload = await self._vision_chat(
                client=self.glm_client,
                model=settings.GLM_VISION_MODEL,
                prompt=prompt,
                image_url=image_url,
                image_b64=image_b64,
            )
            return self._parse_result(payload)
        except Exception:
            if settings.MINIMAX_API_KEY:
                try:
                    payload = await self._vision_chat(
                        client=self.minimax_client,
                        model=settings.MINIMAX_VISION_MODEL,
                        prompt=prompt,
                        image_url=image_url,
                        image_b64=image_b64,
                    )
                    return self._parse_result(payload)
                except Exception:
                    pass
        return await self.describe_image(image_url=image_url, image_b64=image_b64)

    async def answer_about_image(
        self,
        *,
        question: str,
        image_summary: str,
        tags: List[str],
    ) -> str:
        """Answer user question with known visual context."""
        tags_text = ", ".join(tags[:12])
        prompt = (
            "You are replying in a natural private chat.\n"
            f"Image summary: {image_summary}\n"
            f"Image tags: {tags_text}\n"
            f"User question: {question}\n"
            "Reply in 1 to 3 sentences, natural and warm, no markdown, no analytic framing."
        )
        try:
            response = await self.glm_client.chat.completions.create(
                model=settings.GLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=180,
                temperature=0.6,
            )
            text = (response.choices[0].message.content or "").strip()
            if text:
                return text
        except Exception:
            pass
        if settings.MINIMAX_API_KEY:
            try:
                response = await self.minimax_client.chat.completions.create(
                    model=settings.MINIMAX_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=180,
                    temperature=0.6,
                )
                text = (response.choices[0].message.content or "").strip()
                if text:
                    return text
            except Exception:
                pass
        return "这张图里有相关内容，我是根据图像场景来回答你的。"

    async def _vision_chat(
        self,
        *,
        client: AsyncOpenAI,
        model: str,
        prompt: str,
        image_url: Optional[str],
        image_b64: Optional[str],
    ) -> str:
        image_part = None
        if image_url:
            image_part = {"type": "image_url", "image_url": {"url": image_url}}
        elif image_b64:
            image_part = {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}

        response = await client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        image_part,
                    ],
                }
            ],
            max_tokens=220,
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        return (response.choices[0].message.content or "").strip()

    def _parse_result(self, payload: str) -> ImageRecognitionResult:
        try:
            parsed = json.loads(payload)
        except Exception:
            return ImageRecognitionResult(tags=["unknown"], summary=payload[:160] or "unparsed vision output")
        tags = parsed.get("tags") if isinstance(parsed, dict) else None
        summary = parsed.get("summary") if isinstance(parsed, dict) else None
        if not isinstance(tags, list):
            tags = []
        clean_tags = [str(tag).strip() for tag in tags if str(tag).strip()][:20]
        clean_summary = str(summary or "").strip()
        if not clean_summary:
            clean_summary = "Image content recognized."
        return ImageRecognitionResult(tags=clean_tags, summary=clean_summary)
