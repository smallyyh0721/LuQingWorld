"""
Image provider abstractions and implementations.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from hashlib import sha1
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import httpx

from app.schemas.enums import PhotoEnvironment, PhotoMode, ScenarioType
from app.schemas.schemas import PersonaConfig


logger = logging.getLogger(__name__)


class ImageProviderError(RuntimeError):
    """Raised when upstream image provider operations fail."""


class LiblibAPIError(ImageProviderError):
    """Raised when Liblib API returns structured failure metadata."""

    def __init__(
        self,
        message: str,
        *,
        code: Optional[object] = None,
        msg: Optional[str] = None,
        generate_status: Optional[object] = None,
        stage: Optional[str] = None,
    ):
        super().__init__(message)
        self.code = str(code) if code not in (None, "") else None
        self.msg = str(msg).strip() if isinstance(msg, str) and msg.strip() else None
        self.generate_status = (
            str(generate_status) if generate_status not in (None, "") else None
        )
        self.stage = str(stage).strip() if isinstance(stage, str) and stage.strip() else None


def extract_liblib_error_fields(exc: Exception) -> Dict[str, str]:
    """Extract best-effort Liblib diagnostics from provider exceptions."""
    fields: Dict[str, str] = {}

    if isinstance(exc, LiblibAPIError):
        if exc.code:
            fields["liblib_code"] = exc.code
        if exc.msg:
            fields["liblib_msg"] = exc.msg
        if exc.generate_status:
            fields["liblib_status"] = exc.generate_status
        if exc.stage:
            fields["liblib_stage"] = exc.stage
        return fields

    message = str(exc)
    if not message:
        return fields

    code_match = re.search(r"code\s*[=:]\s*(\d+)", message, flags=re.IGNORECASE)
    status_match = re.search(r"status\s*[=:]\s*(\d+)", message, flags=re.IGNORECASE)
    if code_match:
        fields["liblib_code"] = code_match.group(1)
    if status_match:
        fields["liblib_status"] = status_match.group(1)

    chinese_msg_match = re.search(r"(提示词中包含敏感内容[^,;\n]*)", message)
    if chinese_msg_match:
        fields["liblib_msg"] = chinese_msg_match.group(1).strip()
    else:
        submit_status_msg_match = re.search(
            r"Liblib\s+(?:submit|status)\s+failed[^:]*:\s*([^\n]+)",
            message,
            flags=re.IGNORECASE,
        )
        generation_msg_match = re.search(
            r"Liblib\s+generation\s+ended\s+with\s+status\s*=\s*\d+\s*:\s*([^\n]+)",
            message,
            flags=re.IGNORECASE,
        )
        extracted = (
            (submit_status_msg_match.group(1).strip() if submit_status_msg_match else "")
            or (generation_msg_match.group(1).strip() if generation_msg_match else "")
        )
        if extracted:
            fields["liblib_msg"] = extracted

    if "submit" in message.lower():
        fields["liblib_stage"] = "submit"
    elif "status" in message.lower():
        fields["liblib_stage"] = "status"
    return fields


@dataclass
class ImageGenerationResult:
    """Normalized image generation output."""

    image_url: Optional[str]
    debug: Dict[str, str] = field(default_factory=dict)


class BaseImageProvider(ABC):
    """Abstract image provider contract."""

    @abstractmethod
    async def get_image(
        self,
        persona: PersonaConfig,
        scenario: ScenarioType,
        context: Optional[str] = None,
        photo_mode: PhotoMode = PhotoMode.NORMAL,
        environment: Optional[PhotoEnvironment] = None,
    ) -> ImageGenerationResult:
        """Get or generate image URL/path for the scenario."""

    @abstractmethod
    async def get_base_image(self, persona_id: str) -> Optional[str]:
        """Get a persona base image URL/path."""

    @abstractmethod
    async def ensure_base_profile(self, persona: PersonaConfig) -> Dict[str, Any]:
        """Ensure baseline profile exists and return metadata."""


class StaticImageProvider(BaseImageProvider):
    """Returns local static image assets mapped by scenario."""

    def __init__(self, image_base_path: str = "data/images"):
        self.image_base_path = image_base_path
        self.scenario_map = {
            ScenarioType.FIRST_MEET: "first_meet.png",
            ScenarioType.MORNING_GREETING: "morning_greeting.png",
            ScenarioType.COOKING: "cooking.png",
            ScenarioType.TRAVEL: "travel.png",
            ScenarioType.PRIVATE_PHOTO: "private_photo.png",
            ScenarioType.BATHROOM_SELFIE: "bathroom_selfie.png",
            ScenarioType.CUSTOM: "custom.png",
        }

    def _static_url(self, persona_id: str, filename: str) -> str:
        return f"/static/images/{persona_id}/{filename}"

    async def get_image(
        self,
        persona: PersonaConfig,
        scenario: ScenarioType,
        context: Optional[str] = None,
        photo_mode: PhotoMode = PhotoMode.NORMAL,
        environment: Optional[PhotoEnvironment] = None,
    ) -> ImageGenerationResult:
        filename = self.scenario_map.get(scenario)
        if not filename:
            return ImageGenerationResult(
                image_url=None,
                debug={
                    "provider": "static",
                    "photo_mode": photo_mode.value,
                    "scenario": scenario.value,
                    "environment_selected": environment.value if environment else "auto",
                },
            )

        path = os.path.join(self.image_base_path, persona.persona_id, filename)
        if os.path.exists(path):
            return ImageGenerationResult(
                image_url=self._static_url(persona.persona_id, filename),
                debug={
                    "provider": "static",
                    "photo_mode": photo_mode.value,
                    "scenario": scenario.value,
                    "environment_selected": environment.value if environment else "auto",
                    "template_uuid": "static",
                    "checkpoint_id": "static",
                },
            )
        base_image = await self.get_base_image(persona.persona_id)
        if base_image:
            return ImageGenerationResult(
                image_url=base_image,
                debug={
                    "provider": "static",
                    "photo_mode": photo_mode.value,
                    "scenario": scenario.value,
                    "environment_selected": environment.value if environment else "auto",
                    "template_uuid": "static-base",
                    "checkpoint_id": "static-base",
                    "fallback_image": "base_profile",
                },
            )
        return ImageGenerationResult(
            image_url=None,
            debug={
                "provider": "static",
                "photo_mode": photo_mode.value,
                "scenario": scenario.value,
                "environment_selected": environment.value if environment else "auto",
            },
        )

    async def get_base_image(self, persona_id: str) -> Optional[str]:
        for filename in ("base.png", "base.jpg", "base.jpeg", "base.webp"):
            path = os.path.join(self.image_base_path, persona_id, filename)
            if os.path.exists(path):
                return self._static_url(persona_id, filename)
        return None

    async def ensure_base_profile(self, persona: PersonaConfig) -> Dict[str, Any]:
        base_image = await self.get_base_image(persona.persona_id)
        return {
            "base_image_url": base_image,
            "source": "static" if base_image else "none",
            "seed": None,
        }


class LiblibImageProvider(BaseImageProvider):
    """LiblibAI image provider using signed AccessKey/SecretKey requests."""

    def __init__(
        self,
        *,
        access_key: Optional[str],
        secret_key: Optional[str],
        base_url: str,
        text2img_path: str,
        status_path: str,
        template_uuid: str,
        checkpoint_id: Optional[str] = None,
        r15_template_uuid: Optional[str] = None,
        r15_checkpoint_id: Optional[str] = None,
        r15_fallback_template_uuid: Optional[str] = None,
        r15_fallback_checkpoint_id: Optional[str] = None,
        poll_interval_seconds: int = 3,
        poll_timeout_seconds: int = 120,
        timeout_seconds: int = 30,
        static_provider: Optional[StaticImageProvider] = None,
    ):
        self.access_key = access_key or ""
        self.secret_key = secret_key or ""
        self.base_url = base_url.rstrip("/")
        self.text2img_path = text2img_path
        self.status_path = status_path
        self.template_uuid = template_uuid
        self.checkpoint_id = (checkpoint_id or "").strip() or None
        self.r15_template_uuid = (r15_template_uuid or "").strip() or None
        self.r15_checkpoint_id = (r15_checkpoint_id or "").strip() or None
        self.r15_fallback_template_uuid = (
            (r15_fallback_template_uuid or "").strip() or None
        )
        self.r15_fallback_checkpoint_id = (
            (r15_fallback_checkpoint_id or "").strip() or None
        )
        self.poll_interval_seconds = max(1, poll_interval_seconds)
        self.poll_timeout_seconds = max(10, poll_timeout_seconds)
        self.timeout_seconds = timeout_seconds
        self.static_provider = static_provider or StaticImageProvider()
        if not self.r15_template_uuid:
            logger.warning(
                "LIBLIB_R15_TEMPLATE_UUID not configured. R15 private photo will fallback to default template."
            )
        if not self.r15_checkpoint_id:
            logger.warning(
                "LIBLIB_R15_CHECKPOINT_ID not configured. R15 private photo will fallback to default checkpoint."
            )
        if not (self.r15_fallback_template_uuid or self.r15_fallback_checkpoint_id):
            logger.warning(
                "LIBLIB_R15_FALLBACK_TEMPLATE_UUID / LIBLIB_R15_FALLBACK_CHECKPOINT_ID not configured. blocked_100052 retries cannot switch to a backup R15 model profile."
            )

    def _is_r15_private_mode(self, scenario: ScenarioType, photo_mode: PhotoMode) -> bool:
        return scenario == ScenarioType.PRIVATE_PHOTO and photo_mode == PhotoMode.R15

    def _is_blocked_100052(self, exc: Exception) -> bool:
        return extract_liblib_error_fields(exc).get("liblib_code") == "100052"

    def _is_retryable_upstream_error(self, exc: Exception) -> bool:
        fields = extract_liblib_error_fields(exc)
        code = fields.get("liblib_code")
        if code in {"200000"}:
            return True

        message = str(exc).lower()
        retry_markers = (
            "internal service error",
            "内部服务错误",
            "timeout",
            "timed out",
            "service unavailable",
            "temporarily unavailable",
        )
        return any(marker in message for marker in retry_markers)

    def _format_r15_attempt_label(self, prompt_profile: str, model_profile: str) -> str:
        if model_profile == "r15_primary":
            return prompt_profile
        return f"{prompt_profile}@{model_profile}"

    def _build_r15_attempt_plan(self) -> list[tuple[str, str]]:
        plan: list[tuple[str, str]] = [
            ("r15_strong", "r15_primary"),
            ("r15_soft", "r15_primary"),
        ]
        if self.r15_fallback_template_uuid or self.r15_fallback_checkpoint_id:
            plan.extend(
                [
                    ("r15_soft", "r15_fallback"),
                    ("private_normal", "r15_fallback"),
                ]
            )
        plan.append(("private_normal", "default"))
        return plan

    def _adultize_base_prompt(self, base_prompt: str) -> str:
        text = base_prompt or ""
        text = re.sub(r"\b1girl\b", "1woman", text, flags=re.IGNORECASE)
        text = re.sub(r"\b\d{1,2}\s*years old\b", "adult", text, flags=re.IGNORECASE)

        risky_fragments = (
            "youthful appearance",
            "teen",
            "teenage",
            "schoolgirl",
            "school girl",
            "student look",
            "young-looking",
            "young looking",
            "loli",
        )
        for fragment in risky_fragments:
            text = re.sub(re.escape(fragment), "", text, flags=re.IGNORECASE)

        cleaned_parts = [part.strip() for part in text.split(",") if part.strip()]
        core = ", ".join(cleaned_parts)
        if "adult woman" in core.lower():
            return core
        if core:
            return f"adult woman, mature appearance, {core}"
        return "adult woman, mature appearance"

    def _sanitize_r15_context(self, context: Optional[str]) -> Optional[str]:
        if not context:
            return None

        replacements = [
            (r"\bboyfriend[\s_-]*shirt\b", "off-shoulder knit top"),
            (r"\boffice[\s_-]*lady(?:\s+cosplay)?\b", "chic office-inspired fashion"),
            (r"\bsailor[\s_-]*uniform(?:\s+cosplay)?\b", "nautical-inspired fashion"),
            (r"\bmaid(?:\s+cosplay)?\b", "vintage apron-inspired fashion"),
            (r"\bcheerleader(?:[\s_-]*inspired)?\b", "sporty stage"),
            (r"\blingerie\b", "silky layered top"),
            (r"\bwet shirt\b", "soft textured shirt"),
            (r"\bsports bra\b", "fitted athletic top"),
            (r"\bmicro skirt\b", "short skirt"),
            (r"\bstudent\b", "adult"),
            (r"\bteen(age)?\b", "adult"),
            (r"百褶裙", "pleated mini skirt"),
            (r"背心", "fitted vest"),
            (r"露背装", "backless dress"),
            (r"超短裤", "micro shorts"),
            (r"热裤", "hot pants"),
            (r"比基尼", "bikini with sheer cover-up"),
            (r"演出服", "stage performance costume"),
            (r"舞蹈服", "dance costume"),
            (r"拉丁服", "latin dance costume"),
            (r"趴着", "prone pose"),
            (r"伸腿", "leg stretch pose"),
            (r"抬腿", "raised-leg pose"),
            (r"做瑜伽", "yoga stretch pose"),
            (r"托腮", "chin-on-hand pose"),
            (r"下蹲", "low squat pose"),
            (r"\b2girls\b", "solo portrait"),
            (r"\btwo girls\b", "solo portrait"),
            (r"\btwo women\b", "solo portrait"),
            (r"\bmultiple women\b", "solo portrait"),
            (r"\bgroup selfie\b", "solo portrait"),
            (r"\bgroup photo\b", "solo portrait"),
            (r"\bduo portrait\b", "solo portrait"),
            (r"\bwith (?:a )?(?:boyfriend|girlfriend|partner|friend|friends|bestie)\b", "solo"),
        ]
        blocked_terms = (
            "nude",
            "nudity",
            "nipples",
            "areola",
            "genitals",
            "explicit sex act",
            "schoolgirl",
        )

        normalized_lines = []
        for raw_line in context.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.lower().startswith("character reference:"):
                normalized_lines.append(line)
                continue

            updated = re.sub(r"[_-]+", " ", line)
            for pattern, replacement in replacements:
                updated = re.sub(pattern, replacement, updated, flags=re.IGNORECASE)
            for term in blocked_terms:
                updated = re.sub(rf"\b{re.escape(term)}\b", "", updated, flags=re.IGNORECASE)
            updated = re.sub(r"\s+", " ", updated).strip(" ,")
            if updated:
                normalized_lines.append(updated)

        sanitized = "\n".join(normalized_lines).strip()
        return sanitized[:300] if sanitized else None

    def _require_credentials(self) -> None:
        if not self.access_key or not self.secret_key:
            raise ImageProviderError("LIBLIB_ACCESS_KEY and LIBLIB_SECRET_KEY are required")

    def _generate_signature(self, uri: str) -> tuple[str, str, str]:
        timestamp = str(int(time.time() * 1000))
        signature_nonce = uuid.uuid4().hex
        content = "&".join((uri, timestamp, signature_nonce))
        digest = hmac.new(self.secret_key.encode(), content.encode(), sha1).digest()
        signature = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        return signature, timestamp, signature_nonce

    def _build_signed_url(self, uri: str) -> str:
        signature, timestamp, nonce = self._generate_signature(uri)
        params = {
            "AccessKey": self.access_key,
            "Signature": signature,
            "Timestamp": timestamp,
            "SignatureNonce": nonce,
        }
        return f"{self.base_url}{uri}?{urlencode(params)}"

    def _resolve_generation_profile(
        self,
        scenario: ScenarioType,
        photo_mode: PhotoMode,
        model_profile: str = "auto",
    ) -> Dict[str, str]:
        template_uuid = self.template_uuid
        checkpoint_id = self.checkpoint_id or ""
        template_source = "default"
        checkpoint_source = "default"
        resolved_model_profile = "default"

        if not self._is_r15_private_mode(scenario, photo_mode):
            return {
                "template_uuid": template_uuid,
                "checkpoint_id": checkpoint_id,
                "template_source": template_source,
                "checkpoint_source": checkpoint_source,
                "model_profile": resolved_model_profile,
            }

        requested_model_profile = model_profile if model_profile != "auto" else "r15_primary"

        if requested_model_profile == "default":
            checkpoint_source = "default" if self.checkpoint_id else "unset"
            return {
                "template_uuid": template_uuid,
                "checkpoint_id": checkpoint_id,
                "template_source": template_source,
                "checkpoint_source": checkpoint_source,
                "model_profile": "default",
            }

        if requested_model_profile == "r15_fallback":
            if self.r15_fallback_template_uuid:
                template_uuid = self.r15_fallback_template_uuid
                template_source = "r15-fallback"
            elif self.r15_template_uuid:
                template_uuid = self.r15_template_uuid
                template_source = "fallback-r15"
            else:
                template_source = "fallback-default"

            if self.r15_fallback_checkpoint_id:
                checkpoint_id = self.r15_fallback_checkpoint_id
                checkpoint_source = "r15-fallback"
            elif self.r15_checkpoint_id:
                checkpoint_id = self.r15_checkpoint_id
                checkpoint_source = "fallback-r15"
            else:
                checkpoint_source = "fallback-default" if self.checkpoint_id else "unset"

            if self.r15_fallback_template_uuid or self.r15_fallback_checkpoint_id:
                resolved_model_profile = "r15_fallback"
            elif self.r15_template_uuid or self.r15_checkpoint_id:
                resolved_model_profile = "r15_primary"
        else:
            if self.r15_template_uuid:
                template_uuid = self.r15_template_uuid
                template_source = "r15"
            else:
                template_source = "fallback-default"

            if self.r15_checkpoint_id:
                checkpoint_id = self.r15_checkpoint_id
                checkpoint_source = "r15"
            else:
                checkpoint_source = "fallback-default" if self.checkpoint_id else "unset"

            if self.r15_template_uuid or self.r15_checkpoint_id:
                resolved_model_profile = "r15_primary"

        return {
            "template_uuid": template_uuid,
            "checkpoint_id": checkpoint_id,
            "template_source": template_source,
            "checkpoint_source": checkpoint_source,
            "model_profile": resolved_model_profile,
        }

    def _build_payload(
        self,
        persona: PersonaConfig,
        scenario: ScenarioType,
        context: Optional[str],
        photo_mode: PhotoMode,
        environment: Optional[PhotoEnvironment] = None,
        prompt_profile: str = "default",
        model_profile: str = "auto",
        seed_salt: str = "",
    ) -> Dict[str, Any]:
        raw_context = context
        normalized_context = context
        base_prompt = persona.visual_core.base_prompt
        preset = None
        environment_value = "neutral"
        environment_source = "default-neutral"
        if self._is_r15_private_mode(scenario, photo_mode):
            preset = self._detect_r15_preset(raw_context)
            environment_value, environment_source = self._resolve_r15_environment(
                environment=environment,
                preset=preset,
            )
            normalized_context = self._sanitize_r15_context(context)
            base_prompt = self._adultize_base_prompt(base_prompt)

        wardrobe = ", ".join(persona.visual_core.wardrobe[:2]) if persona.visual_core.wardrobe else ""
        prompt_parts = [base_prompt]
        prompt_parts.append(f"scenario: {scenario.value.replace('_', ' ')}")
        scenario_hint = self._scenario_prompt_hint(scenario)
        if scenario_hint:
            prompt_parts.append(scenario_hint)
        mode_hint = self._mode_prompt_hint(
            scenario,
            photo_mode,
            prompt_profile,
            context=raw_context,
            environment=environment_value,
        )
        if mode_hint:
            prompt_parts.append(mode_hint)
        if wardrobe:
            prompt_parts.append(f"outfit: {wardrobe}")
        if normalized_context:
            prompt_parts.append(normalized_context[:300])

        profile = self._resolve_generation_profile(
            scenario,
            photo_mode,
            model_profile=model_profile,
        )
        seed_value = self._seed_for_request(
            persona_id=persona.persona_id,
            scenario=scenario,
            photo_mode=photo_mode,
            context=normalized_context,
            seed_salt=seed_salt,
        )
        params: Dict[str, Any] = {
            "prompt": ", ".join(part for part in prompt_parts if part),
            "negativePrompt": self._negative_prompt_for_mode(scenario, photo_mode, prompt_profile),
            "sampler": 15,
            "steps": 20,
            "cfgScale": 7,
            "width": 768,
            "height": 1024,
            "imgCount": 1,
            "randnSource": 0,
            "seed": seed_value,
            "restoreFaces": 0,
        }
        if scenario == ScenarioType.PRIVATE_PHOTO and photo_mode == PhotoMode.R15:
            params["steps"] = 24
            params["cfgScale"] = 7.5
            params["width"] = 832
            params["height"] = 1216
        if profile["checkpoint_id"]:
            params["checkPointId"] = profile["checkpoint_id"]

        debug = {
            "provider": "liblib",
            "scenario": scenario.value,
            "photo_mode": photo_mode.value,
            "preset": preset or "none",
            "environment_selected": environment_value,
            "environment_source": environment_source,
            "template_uuid": profile["template_uuid"],
            "checkpoint_id": profile["checkpoint_id"] or "unset",
            "template_source": profile["template_source"],
            "checkpoint_source": profile["checkpoint_source"],
            "model_profile": profile["model_profile"],
            "seed": str(seed_value),
            "prompt_profile": prompt_profile,
            "prompt": params["prompt"],
            "negative_prompt": params["negativePrompt"],
        }

        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Liblib image request persona=%s scenario=%s photo_mode=%s profile=%s template=%s checkpoint=%s seed=%s prompt=%s negative_prompt=%s",
                persona.persona_id,
                scenario.value,
                photo_mode.value,
                prompt_profile,
                profile["template_uuid"],
                profile["checkpoint_id"] or "unset",
                seed_value,
                params["prompt"],
                params["negativePrompt"],
            )
            if self._is_r15_private_mode(scenario, photo_mode):
                event_payload = {
                    "event": "r15_prompt_payload",
                    "persona_id": persona.persona_id,
                    "scenario": scenario.value,
                    "photo_mode": photo_mode.value,
                    "prompt_profile": prompt_profile,
                    "model_profile": profile["model_profile"],
                    "template_uuid": profile["template_uuid"],
                    "checkpoint_id": profile["checkpoint_id"] or "unset",
                    "seed": str(seed_value),
                    "preset": preset or "none",
                    "environment": environment_value,
                    "environment_source": environment_source,
                    "prompt": params["prompt"],
                    "negative_prompt": params["negativePrompt"],
                    "context_preview": (normalized_context or "")[:220],
                }
                logger.debug("r15_prompt_payload %s", json.dumps(event_payload, ensure_ascii=False))

        return {
            "templateUuid": profile["template_uuid"],
            "generateParams": params,
            "_debug": debug,
        }

    def _scenario_prompt_hint(self, scenario: ScenarioType) -> str:
        mapping = {
            ScenarioType.TRAVEL: "outdoor travel photo, scenic background, candid vacation mood",
            ScenarioType.COOKING: "kitchen scene, cooking process, warm indoor light, food details",
            ScenarioType.MORNING_GREETING: "morning sunlight, home setting, fresh daily vibe",
            ScenarioType.PRIVATE_PHOTO: "private portrait photography, stylish outfit, cinematic lighting, fashion editorial mood",
            ScenarioType.BATHROOM_SELFIE: "mirror selfie framing, natural phone camera perspective",
            ScenarioType.FIRST_MEET: "clean portrait, direct eye contact, first impression mood",
            ScenarioType.CUSTOM: "natural portrait photo style",
        }
        return mapping.get(scenario, "")

    def _mode_prompt_hint(
        self,
        scenario: ScenarioType,
        photo_mode: PhotoMode,
        prompt_profile: str = "default",
        context: Optional[str] = None,
        environment: str = "neutral",
    ) -> str:
        if not self._is_r15_private_mode(scenario, photo_mode):
            return ""

        realism_prefix = (
            "1girl, solo, adult woman, single subject, one woman only, photorealistic, masterpiece, ultra-detailed, realistic skin texture, professional lighting"
        )
        style_hint = self._r15_style_hint_from_context(context)
        environment_hint = self._r15_environment_hint(environment)

        if prompt_profile == "r15_soft":
            return (
                f"{realism_prefix}, fashion portrait, white blouse, pleated skirt, black pantyhose, high heels, "
                "natural walking pose, umbrella in hand, soft eye contact, full body framing, "
                f"clean composition, fully clothed, {environment_hint}, {style_hint}"
            )
        if prompt_profile == "private_normal":
            return (
                f"{realism_prefix}, lifestyle portrait, cardigan jacket, pleated skirt, black pantyhose, "
                f"standing pose, calm expression, fully clothed, {environment_hint}, {style_hint}"
            )
        return (
            f"{realism_prefix}, editorial portrait, tailored jacket, pleated skirt, black pantyhose, high heels, "
            "contrapposto pose, direct eye contact, dynamic angle, long legs emphasis, "
            f"fully clothed, {environment_hint}, {style_hint}"
        )

    def _r15_style_hint_from_context(self, context: Optional[str]) -> str:
        style_specs = {
            "boyfriend_shirt": (
                "oversized boyfriend-style shirt over fitted tank top, "
                "pleated mini skirt, relaxed bed-edge pose, chin-on-hand pose, tasteful styling"
            ),
            "office_lady": (
                "office-lady cosplay styling, fitted vest, pencil skirt, "
                "subtle backless dress layering, low squat pose or one-leg raise pose, clean fashion editorial framing"
            ),
            "sailor_uniform": (
                "sailor-inspired cosplay, pleated mini skirt, cropped vest detail, "
                "leg stretch pose, side-angle full body composition"
            ),
            "maid_cosplay": (
                "maid cosplay with lace apron and backless ribbon detail, "
                "hot pants under apron styling, slight kneel or low squat pose, playful but non-explicit mood"
            ),
            "cheerleader": (
                "cheerleader-inspired stagewear, performance costume, short shorts, "
                "raised leg warm-up pose, energetic expression, action freeze frame"
            ),
            "lingerie_robe": (
                "silky robe over dance costume layers, fitted camisole, "
                "prone sofa pose with leg extension, cinematic shadow contrast, no explicit nudity"
            ),
            "gym_after": (
                "post-workout styling, athletic vest, hot pants, dancewear accents, "
                "yoga stretch pose, realistic sweat sheen, non-explicit framing"
            ),
            "wet_shirt": (
                "soft textured shirt with backlit translucency, "
                "micro shorts, raised-leg pose, tasteful wet-look fashion editorial"
            ),
            "stockings_heels": (
                "tailored jacket, pleated mini skirt, black stockings and heels, "
                "long-leg emphasis, crossed-leg seated pose, direct eye contact"
            ),
            "late_night_sofa": (
                "stage performance costume mixed with casual cardigan, "
                "short shorts, prone sofa pose, chin-on-hand pose, intimate but non-explicit mood"
            ),
            "beach_bikini": (
                "bikini with sheer cover-up, high-waist hot pants option, "
                "leg stretch pose, dance-like posture, non-explicit swimwear editorial"
            ),
            "latin_dance": (
                "latin dance costume, performance costume, fringed dancewear, "
                "raised leg and torso twist pose, dynamic movement capture"
            ),
            "yoga_room": (
                "fitted vest and short yoga shorts, "
                "yoga stretch pose, extended leg line, calm breathing expression"
            ),
        }

        style_aliases = {
            "home": "boyfriend_shirt",
            "night": "late_night_sofa",
            "cafe": "office_lady",
            "swimwear": "beach_bikini",
            "bikini": "beach_bikini",
            "latin": "latin_dance",
            "dance": "latin_dance",
            "yoga": "yoga_room",
        }

        default_hint = (
            "cosplay fashion styling, pleated mini skirt or fitted vest or backless dress, "
            "short shorts or hot pants layering, dance costume or stage costume accents, "
            "prone pose or leg stretch pose or raised-leg pose or yoga pose or chin-on-hand pose or low squat pose, "
            "tasteful non-explicit composition"
        )

        if not context:
            return default_hint

        normalized = context.lower().replace("-", "_")
        for key, canonical in style_aliases.items():
            if key in normalized:
                return style_specs.get(canonical, default_hint)
        for key, prompt in style_specs.items():
            if key in normalized:
                return prompt
        return default_hint

    def _detect_r15_preset(self, context: Optional[str]) -> Optional[str]:
        if not context:
            return None
        normalized = context.lower().replace("-", "_")
        candidates = (
            "boyfriend_shirt",
            "office_lady",
            "sailor_uniform",
            "maid_cosplay",
            "cheerleader",
            "lingerie_robe",
            "gym_after",
            "wet_shirt",
            "stockings_heels",
            "late_night_sofa",
            "beach_bikini",
            "latin_dance",
            "yoga_room",
        )
        for candidate in candidates:
            if candidate in normalized:
                return candidate
        return None

    def _resolve_r15_environment(
        self,
        *,
        environment: Optional[PhotoEnvironment],
        preset: Optional[str],
    ) -> tuple[str, str]:
        preset_default = {
            "boyfriend_shirt": PhotoEnvironment.BEDROOM.value,
            "office_lady": PhotoEnvironment.OFFICE_LOUNGE.value,
            "sailor_uniform": PhotoEnvironment.PHOTO_STUDIO.value,
            "maid_cosplay": PhotoEnvironment.LIVING_ROOM_NIGHT.value,
            "cheerleader": PhotoEnvironment.GYM.value,
            "lingerie_robe": PhotoEnvironment.BEDROOM.value,
            "gym_after": PhotoEnvironment.GYM.value,
            "wet_shirt": PhotoEnvironment.BATHROOM.value,
            "stockings_heels": PhotoEnvironment.LIVING_ROOM_NIGHT.value,
            "late_night_sofa": PhotoEnvironment.LIVING_ROOM_NIGHT.value,
            "beach_bikini": PhotoEnvironment.BEACH.value,
            "latin_dance": PhotoEnvironment.BACKSTAGE_CORRIDOR.value,
            "yoga_room": PhotoEnvironment.PHOTO_STUDIO.value,
        }

        if environment:
            return environment.value, "explicit"
        if preset and preset in preset_default:
            return preset_default[preset], "preset-default"
        return "neutral", "default-neutral"

    def _r15_environment_hint(self, environment: str) -> str:
        mapping = {
            PhotoEnvironment.BEACH.value: (
                "sunlit beach background, sea horizon, soft wind motion, natural daylight skin tone, long-lens candid framing"
            ),
            PhotoEnvironment.PHOTO_STUDIO.value: (
                "professional photo studio set, seamless backdrop, controlled key and rim lighting, editorial camera framing"
            ),
            PhotoEnvironment.STREET.value: (
                "urban street fashion scene, city bokeh lights, handheld candid perspective, realistic public-space depth"
            ),
            PhotoEnvironment.BATHROOM.value: (
                "bathroom mirror scene, ceramic reflections, humid ambience, close-to-mid framing with natural phone-camera perspective"
            ),
            PhotoEnvironment.CHANGING_ROOM.value: (
                "changing-room mirror setup, curtain partitions, warm practical lights, full-body outfit-focused composition"
            ),
            PhotoEnvironment.BEDROOM.value: (
                "bedroom setting, soft fabric textures, bedside practical lights, intimate but non-explicit editorial composition"
            ),
            PhotoEnvironment.LIVING_ROOM_NIGHT.value: (
                "night living-room scene, city-light bokeh through windows, tungsten practical lights, cinematic contrast"
            ),
            PhotoEnvironment.GYM.value: (
                "gym or training hall scene, sports-floor texture, directional overhead light, dynamic athletic framing"
            ),
            PhotoEnvironment.BACKSTAGE_CORRIDOR.value: (
                "backstage corridor, theater practical lights, performance-ready mood, movement-oriented fashion framing"
            ),
            PhotoEnvironment.OFFICE_LOUNGE.value: (
                "modern office lounge, glass and metal textures, clean mixed lighting, sophisticated business-fashion framing"
            ),
            "neutral": (
                "fashion editorial environment, balanced cinematic lighting, realistic depth of field, clean single-subject composition"
            ),
        }
        return mapping.get(environment, mapping["neutral"])

    def _negative_prompt_for_mode(
        self,
        scenario: ScenarioType,
        photo_mode: PhotoMode,
        prompt_profile: str = "default",
    ) -> str:
        common = (
            "(worst quality:2), (low quality:2), (normal quality:2), lowres, watermark, ugly, blurry, jpeg artifacts, distorted, overexposed, underexposed, "
            "bad hands, extra fingers, deformed anatomy, duplicate body, bad face, plastic skin, waxy skin, logo, text, signature"
        )
        if self._is_r15_private_mode(scenario, photo_mode):
            return (
                f"{common}, poorly drawn legs, poorly drawn feet, poorly drawn eyes, poor skin detail, noisy skin, bad pores, "
                "monochrome, grayscale, 2girls, multiple women, multiple people, group photo, extra person, duplicate person, twin, mirrored body, overlapping bodies, fused bodies, "
                "explicit sexual framing, pornographic composition, overly revealing exposure, wardrobe malfunction, transparent underwear"
            )
        return common

    def _seed_for_persona(self, persona_id: str) -> int:
        digest = hashlib.sha1(persona_id.encode("utf-8")).hexdigest()
        return int(digest[:8], 16) % 2147483647

    def _seed_for_request(
        self,
        *,
        persona_id: str,
        scenario: ScenarioType,
        photo_mode: PhotoMode,
        context: Optional[str],
        seed_salt: str = "",
    ) -> int:
        # Keep deterministic behavior for base profile, but diversify request seeds
        # by scenario/mode/style context so different presets don't collapse to one output.
        content = "|".join(
            [
                persona_id,
                scenario.value,
                photo_mode.value,
                (context or "")[:200],
                seed_salt,
            ]
        )
        digest = hashlib.sha1(content.encode("utf-8")).hexdigest()
        value = int(digest[:8], 16) % 2147483647
        return value or self._seed_for_persona(persona_id)

    def _build_base_payload(self, persona: PersonaConfig) -> Dict[str, Any]:
        seed_value = self._seed_for_persona(persona.persona_id)
        prompt = (
            f"{persona.visual_core.base_prompt}, portrait, natural light, consistent face, high detail"
        )
        params: Dict[str, Any] = {
            "prompt": prompt,
            "negativePrompt": "ugly, blurry, low quality, distorted",
            "sampler": 15,
            "steps": 25,
            "cfgScale": 7,
            "width": 768,
            "height": 1024,
            "imgCount": 1,
            "randnSource": 0,
            "seed": seed_value,
            "restoreFaces": 0,
        }
        if self.checkpoint_id:
            params["checkPointId"] = self.checkpoint_id

        return {
            "templateUuid": self.template_uuid,
            "generateParams": params,
        }

    async def _submit_generation(self, client: httpx.AsyncClient, payload: Dict[str, Any]) -> str:
        url = self._build_signed_url(self.text2img_path)
        response = await client.post(url, json=payload, headers={"Content-Type": "application/json"})
        response.raise_for_status()
        body = response.json()

        if not isinstance(body, dict):
            raise LiblibAPIError("Liblib submit failed: invalid response", stage="submit")

        code = body.get("code")
        if code != 0:
            msg = str(body.get("msg") or "").strip() or "unknown error"
            raise LiblibAPIError(
                f"Liblib submit failed (code={code}): {msg}",
                code=code,
                msg=msg,
                stage="submit",
            )

        data = body.get("data") or {}
        generate_uuid = data.get("generateUuid")
        if not generate_uuid:
            raise LiblibAPIError("Liblib submit returned no generateUuid", stage="submit")
        return str(generate_uuid)

    async def _query_status(self, client: httpx.AsyncClient, generate_uuid: str) -> Dict[str, Any]:
        url = self._build_signed_url(self.status_path)
        response = await client.post(
            url,
            json={"generateUuid": generate_uuid},
            headers={"Content-Type": "application/json"},
        )
        response.raise_for_status()
        body = response.json()

        if not isinstance(body, dict):
            raise LiblibAPIError("Liblib status failed: invalid response", stage="status")

        code = body.get("code")
        if code != 0:
            msg = str(body.get("msg") or "").strip() or "unknown error"
            raise LiblibAPIError(
                f"Liblib status failed (code={code}): {msg}",
                code=code,
                msg=msg,
                stage="status",
            )
        return body

    def _extract_image_url(self, payload: Dict[str, Any]) -> Optional[str]:
        data = payload.get("data")
        if isinstance(data, dict):
            images = data.get("images")
            if isinstance(images, list) and images:
                first = images[0]
                if isinstance(first, dict):
                    url = first.get("imageUrl") or first.get("image_url") or first.get("url")
                    if isinstance(url, str) and url:
                        return url
        return None

    def _extract_status_failure_message(self, payload: Dict[str, Any]) -> str:
        data = payload.get("data")
        if not isinstance(data, dict):
            return str(payload.get("msg") or "").strip()

        detail_keys = (
            "msg",
            "message",
            "reason",
            "failReason",
            "error",
            "errorMsg",
            "errorMessage",
        )
        for key in detail_keys:
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()

        root_msg = payload.get("msg")
        if isinstance(root_msg, str) and root_msg.strip():
            return root_msg.strip()
        return ""

    async def _wait_for_result(self, client: httpx.AsyncClient, generate_uuid: str) -> str:
        deadline = time.monotonic() + self.poll_timeout_seconds

        while time.monotonic() < deadline:
            body = await self._query_status(client, generate_uuid)
            data = body.get("data") or {}
            status = int(data.get("generateStatus", 0))

            if status == 5:
                image_url = self._extract_image_url(body)
                if image_url:
                    return image_url
                raise LiblibAPIError(
                    "Liblib completed but returned no image URL",
                    generate_status=status,
                    stage="status",
                )
            if status in (3, 4):
                reason = self._extract_status_failure_message(body) or "generation failed"
                raise LiblibAPIError(
                    f"Liblib generation ended with status={status}: {reason}",
                    generate_status=status,
                    msg=reason,
                    stage="status",
                )

            await asyncio.sleep(self.poll_interval_seconds)

        raise LiblibAPIError("Liblib generation timeout", stage="status")

    async def _execute_generation_attempt(
        self,
        *,
        persona: PersonaConfig,
        scenario: ScenarioType,
        context: Optional[str],
        photo_mode: PhotoMode,
        environment: Optional[PhotoEnvironment],
        prompt_profile: str,
        model_profile: str,
        attempt_number: int,
        seed_salt: str,
    ) -> ImageGenerationResult:
        payload = self._build_payload(
            persona=persona,
            scenario=scenario,
            context=context,
            photo_mode=photo_mode,
            environment=environment,
            prompt_profile=prompt_profile,
            model_profile=model_profile,
            seed_salt=seed_salt,
        )
        debug = dict(payload.pop("_debug", {}))
        debug["attempt"] = str(attempt_number)

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            generate_uuid = await self._submit_generation(client, payload)
            image_url = await self._wait_for_result(client, generate_uuid)
            debug["generate_uuid"] = generate_uuid
            return ImageGenerationResult(image_url=image_url, debug=debug)

    async def get_image(
        self,
        persona: PersonaConfig,
        scenario: ScenarioType,
        context: Optional[str] = None,
        photo_mode: PhotoMode = PhotoMode.NORMAL,
        environment: Optional[PhotoEnvironment] = None,
    ) -> ImageGenerationResult:
        self._require_credentials()
        if self._is_r15_private_mode(scenario, photo_mode):
            attempt_plan = self._build_r15_attempt_plan()
            failed_attempts: list[str] = []
            blocked_attempts: list[str] = []
            last_retry_error_fields: Dict[str, str] = {}
            last_error: Optional[Exception] = None

            for attempt, (prompt_profile, model_profile) in enumerate(attempt_plan, start=1):
                attempt_label = self._format_r15_attempt_label(prompt_profile, model_profile)
                try:
                    result = await self._execute_generation_attempt(
                        persona=persona,
                        scenario=scenario,
                        context=context,
                        photo_mode=photo_mode,
                        environment=environment,
                        prompt_profile=prompt_profile,
                        model_profile=model_profile,
                        attempt_number=attempt,
                        seed_salt=f"profile:{prompt_profile}:model:{model_profile}:attempt:{attempt}",
                    )
                    result.debug["final_profile"] = prompt_profile
                    result.debug["final_model_profile"] = result.debug.get(
                        "model_profile", model_profile
                    )
                    if failed_attempts:
                        result.debug["retry_profile"] = " -> ".join(
                            [*failed_attempts, attempt_label]
                        )
                        if last_retry_error_fields.get("liblib_code"):
                            result.debug["liblib_code"] = last_retry_error_fields["liblib_code"]
                        if last_retry_error_fields.get("liblib_msg"):
                            result.debug["liblib_msg"] = last_retry_error_fields["liblib_msg"]
                    logger.info(
                        "r15_generation outcome=success persona=%s profile=%s model_profile=%s blocked_count=%s failed_count=%s",
                        persona.persona_id,
                        prompt_profile,
                        model_profile,
                        len(blocked_attempts),
                        len(failed_attempts),
                    )
                    return result
                except ImageProviderError as exc:
                    last_error = exc
                    error_fields = extract_liblib_error_fields(exc)
                    failed_attempts.append(attempt_label)
                    if self._is_blocked_100052(exc):
                        blocked_attempts.append(attempt_label)
                        if "liblib_code" not in error_fields:
                            error_fields["liblib_code"] = "100052"
                        if "liblib_msg" not in error_fields:
                            error_fields["liblib_msg"] = "提示词中包含敏感内容，请修改"
                        last_retry_error_fields = error_fields
                        logger.info(
                            "r15_generation outcome=blocked_100052 persona=%s profile=%s model_profile=%s msg=%s",
                            persona.persona_id,
                            prompt_profile,
                            model_profile,
                            error_fields.get("liblib_msg", str(exc)),
                        )
                        continue

                    if self._is_retryable_upstream_error(exc):
                        last_retry_error_fields = error_fields
                        logger.warning(
                            "r15_generation outcome=retryable_upstream persona=%s profile=%s model_profile=%s error=%s",
                            persona.persona_id,
                            prompt_profile,
                            model_profile,
                            exc,
                        )
                        continue

                    logger.warning(
                        "r15_generation outcome=upstream_error persona=%s profile=%s model_profile=%s error=%s",
                        persona.persona_id,
                        prompt_profile,
                        model_profile,
                        exc,
                    )
                    break
                except Exception as exc:  # pragma: no cover - network-side failure surface
                    last_error = exc
                    failed_attempts.append(attempt_label)
                    if self._is_retryable_upstream_error(exc):
                        last_retry_error_fields = extract_liblib_error_fields(exc)
                        logger.warning(
                            "r15_generation outcome=retryable_upstream persona=%s profile=%s model_profile=%s error=%s",
                            persona.persona_id,
                            prompt_profile,
                            model_profile,
                            exc,
                        )
                        continue
                    logger.warning(
                        "r15_generation outcome=upstream_error persona=%s profile=%s model_profile=%s error=%s",
                        persona.persona_id,
                        prompt_profile,
                        model_profile,
                        exc,
                    )
                    break

            detail = str(last_error) if last_error else "unknown error"
            if failed_attempts:
                chain = " -> ".join(failed_attempts)
                raise ImageProviderError(
                    f"Liblib image generation failed after R15 profile fallback [{chain}]: {detail}"
                ) from (last_error if isinstance(last_error, Exception) else None)
            raise ImageProviderError(
                f"Liblib image generation failed during R15 profile fallback: {detail}"
            ) from (last_error if isinstance(last_error, Exception) else None)

        max_attempts = 2
        last_error: Optional[Exception] = None
        for attempt in range(max_attempts):
            try:
                result = await self._execute_generation_attempt(
                    persona=persona,
                    scenario=scenario,
                    context=context,
                    photo_mode=photo_mode,
                    environment=environment,
                    prompt_profile="default",
                    model_profile="default",
                    attempt_number=attempt + 1,
                    seed_salt=f"attempt:{attempt}",
                )
                result.debug["final_profile"] = "default"
                return result
            except ImageProviderError as exc:
                last_error = exc
            except Exception as exc:  # pragma: no cover - network-side failure surface
                last_error = exc

        if isinstance(last_error, ImageProviderError):
            raise ImageProviderError(
                f"Liblib image generation failed after {max_attempts} attempts: {last_error}"
            ) from last_error
        raise ImageProviderError(
            f"Liblib image generation failed after {max_attempts} attempts: {last_error}"
        ) from (last_error if isinstance(last_error, Exception) else None)

    async def get_base_image(self, persona_id: str) -> Optional[str]:
        return await self.static_provider.get_base_image(persona_id)

    async def ensure_base_profile(self, persona: PersonaConfig) -> Dict[str, Any]:
        static_base = await self.static_provider.get_base_image(persona.persona_id)
        if static_base:
            return {
                "base_image_url": static_base,
                "source": "static",
                "seed": self._seed_for_persona(persona.persona_id),
            }

        self._require_credentials()
        payload = self._build_base_payload(persona)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                generate_uuid = await self._submit_generation(client, payload)
                image_url = await self._wait_for_result(client, generate_uuid)
            return {
                "base_image_url": image_url,
                "source": "liblib",
                "seed": self._seed_for_persona(persona.persona_id),
            }
        except ImageProviderError:
            raise
        except Exception as exc:  # pragma: no cover
            raise ImageProviderError(f"Liblib base profile generation failed: {exc}") from exc


class HybridImageProvider(BaseImageProvider):
    """Try Liblib first, then fallback to static assets on failures."""

    def __init__(self, liblib_provider: LiblibImageProvider, static_provider: StaticImageProvider):
        self.liblib_provider = liblib_provider
        self.static_provider = static_provider

    async def get_image(
        self,
        persona: PersonaConfig,
        scenario: ScenarioType,
        context: Optional[str] = None,
        photo_mode: PhotoMode = PhotoMode.NORMAL,
        environment: Optional[PhotoEnvironment] = None,
    ) -> ImageGenerationResult:
        original_error: Optional[ImageProviderError] = None
        try:
            result = await self.liblib_provider.get_image(
                persona,
                scenario,
                context,
                photo_mode,
                environment,
            )
            if result.image_url:
                return result
            original_error = ImageProviderError(
                f"Liblib returned no image for persona={persona.persona_id} scenario={scenario.value} photo_mode={photo_mode.value}"
            )
        except ImageProviderError as exc:
            original_error = exc
            logger.warning(
                "Liblib generation failed for persona=%s scenario=%s photo_mode=%s error=%s, falling back to static assets",
                persona.persona_id,
                scenario.value,
                photo_mode.value,
                exc,
            )
        static_result = await self.static_provider.get_image(
            persona,
            scenario,
            context,
            photo_mode,
            environment,
        )
        if static_result.image_url:
            if original_error:
                static_debug = dict(static_result.debug or {})
                static_debug["upstream_error"] = str(original_error)
                static_debug.update(extract_liblib_error_fields(original_error))
                static_result.debug = static_debug
            return static_result
        if original_error:
            raise original_error
        raise ImageProviderError(
            f"No image available for persona={persona.persona_id} scenario={scenario.value} photo_mode={photo_mode.value}"
        )

    async def get_base_image(self, persona_id: str) -> Optional[str]:
        return await self.static_provider.get_base_image(persona_id)

    async def ensure_base_profile(self, persona: PersonaConfig) -> Dict[str, Any]:
        try:
            return await self.liblib_provider.ensure_base_profile(persona)
        except ImageProviderError:
            return await self.static_provider.ensure_base_profile(persona)

