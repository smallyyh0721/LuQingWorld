"""
Unit tests for image providers.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.schemas.enums import PhotoEnvironment, PhotoMode, ScenarioType
from app.services.image_provider import (
    HybridImageProvider,
    ImageProviderError,
    LiblibAPIError,
    LiblibImageProvider,
    StaticImageProvider,
    extract_liblib_error_fields,
)


class TestImageProviders:
    """Unit tests for static/liblib/hybrid image providers."""

    @pytest.mark.asyncio
    async def test_static_provider_returns_path_when_file_exists(self, tmp_path, sample_persona_config):
        persona_dir = tmp_path / sample_persona_config.persona_id
        persona_dir.mkdir()
        (persona_dir / "cooking.png").write_bytes(b"fake")

        provider = StaticImageProvider(image_base_path=str(tmp_path))
        url = await provider.get_image(sample_persona_config, ScenarioType.COOKING)

        assert url.image_url == f"/static/images/{sample_persona_config.persona_id}/cooking.png"

    @pytest.mark.asyncio
    async def test_static_provider_returns_none_when_missing(self, tmp_path, sample_persona_config):
        provider = StaticImageProvider(image_base_path=str(tmp_path))
        url = await provider.get_image(sample_persona_config, ScenarioType.COOKING)
        assert url.image_url is None

    @pytest.mark.asyncio
    async def test_liblib_missing_api_key_raises(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="",
            secret_key="",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )

        with pytest.raises(ImageProviderError):
            await provider.get_image(sample_persona_config, ScenarioType.COOKING, "context")

    def test_liblib_extract_url_shapes(self):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )

        payload = {
            "data": {
                "images": [{"imageUrl": "https://img.example/a.png"}]
            }
        }
        assert provider._extract_image_url(payload) == "https://img.example/a.png"

    def test_liblib_build_signed_url(self):
        provider = LiblibImageProvider(
            access_key="AK",
            secret_key="SK",
            base_url="https://openapi.liblibai.cloud",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        provider._generate_signature = lambda uri: ("sig", "123", "nonce")  # type: ignore[assignment]
        url = provider._build_signed_url("/api/generate/webui/text2img")
        assert "AccessKey=AK" in url
        assert "Signature=sig" in url
        assert "Timestamp=123" in url
        assert "SignatureNonce=nonce" in url

    def test_extract_liblib_error_fields_parses_message_from_wrapped_error(self):
        exc = ImageProviderError(
            "Liblib image generation failed after R15 profile fallback [r15_strong]: "
            "Liblib submit failed (code=200000): 内部服务错误"
        )
        fields = extract_liblib_error_fields(exc)

        assert fields["liblib_code"] == "200000"
        assert fields["liblib_msg"] == "内部服务错误"
        assert fields["liblib_stage"] == "submit"

    def test_liblib_payload_includes_scenario_hint(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.TRAVEL,
            "user asked for travel photo",
            PhotoMode.NORMAL,
        )
        prompt = payload["generateParams"]["prompt"]
        assert "scenario: travel" in prompt
        assert "outdoor travel photo" in prompt

        private_payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "private style",
            PhotoMode.NORMAL,
        )
        private_prompt = private_payload["generateParams"]["prompt"]
        assert "scenario: private photo" in private_prompt
        assert "fashion editorial mood" in private_prompt

    def test_liblib_payload_includes_r15_profile(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
            checkpoint_id="base-ckpt",
            r15_template_uuid="r15-template",
            r15_checkpoint_id="r15-ckpt",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "late night request",
            PhotoMode.R15,
        )
        params = payload["generateParams"]
        prompt = params["prompt"]
        negative_prompt = params["negativePrompt"]
        debug = payload["_debug"]

        assert payload["templateUuid"] == "r15-template"
        assert params["checkPointId"] == "r15-ckpt"
        assert "adult woman" in prompt.lower()
        assert "fully clothed" in prompt.lower()
        assert "sailor uniform" not in prompt.lower()
        assert "19 years old" not in prompt.lower()
        assert "1girl" in prompt.lower()
        assert "solo" in prompt.lower()
        assert "single subject" in prompt.lower()
        assert "pleated skirt" in prompt.lower()
        assert "logo" in negative_prompt
        assert "2girls" in negative_prompt
        assert "overlapping bodies" in negative_prompt
        assert "explicit sexual framing" in negative_prompt
        assert debug["model_profile"] == "r15_primary"

    def test_liblib_sanitize_r15_context_handles_preset_tokens_and_multi_subject(self):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        context = "\n".join(
            [
                "boyfriend_shirt",
                "with boyfriend, two girls, group photo",
                "character reference: https://example.com/base.png",
            ]
        )
        sanitized = provider._sanitize_r15_context(context)

        assert sanitized is not None
        assert "off-shoulder knit top" in sanitized
        assert "solo portrait" in sanitized
        assert "boyfriend_shirt" not in sanitized
        assert "two girls" not in sanitized.lower()
        assert "group photo" not in sanitized.lower()
        assert "character reference: https://example.com/base.png" in sanitized

    def test_liblib_sanitize_r15_context_translates_chinese_style_and_pose_terms(self):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        context = "百褶裙 背心 露背装 超短裤 热裤 比基尼 演出服 舞蹈服 拉丁服 趴着 伸腿 抬腿 做瑜伽 托腮 下蹲"
        sanitized = provider._sanitize_r15_context(context)

        assert sanitized is not None
        assert "pleated mini skirt" in sanitized
        assert "fitted vest" in sanitized
        assert "backless dress" in sanitized
        assert "bikini with sheer cover-up" in sanitized
        assert "latin dance costume" in sanitized
        assert "prone pose" in sanitized
        assert "raised-leg pose" in sanitized
        assert "low squat pose" in sanitized

    def test_liblib_r15_falls_back_to_default_template_when_not_configured(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="base-template",
            checkpoint_id="base-ckpt",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "late night request",
            PhotoMode.R15,
        )
        debug = payload["_debug"]

        assert payload["templateUuid"] == "base-template"
        assert payload["generateParams"]["checkPointId"] == "base-ckpt"
        assert debug["template_source"] == "fallback-default"

    def test_liblib_request_seed_changes_with_context(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        payload_a = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "R15 style A",
            PhotoMode.R15,
        )
        payload_b = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "R15 style B",
            PhotoMode.R15,
        )

        seed_a = payload_a["generateParams"]["seed"]
        seed_b = payload_b["generateParams"]["seed"]
        assert seed_a != seed_b

    def test_liblib_r15_prompt_includes_style_hint_from_context(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "latin_dance",
            PhotoMode.R15,
        )
        prompt = payload["generateParams"]["prompt"].lower()

        assert "latin dance costume" in prompt
        assert "raised leg and torso twist pose" in prompt

    def test_liblib_r15_uses_explicit_environment_over_preset_default(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "office_lady",
            PhotoMode.R15,
            environment=PhotoEnvironment.STREET,
        )
        debug = payload["_debug"]
        prompt = payload["generateParams"]["prompt"].lower()

        assert debug["environment_selected"] == "street"
        assert debug["environment_source"] == "explicit"
        assert "urban street fashion scene" in prompt

    def test_liblib_r15_uses_preset_default_environment_when_not_specified(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "wet_shirt",
            PhotoMode.R15,
        )
        debug = payload["_debug"]
        prompt = payload["generateParams"]["prompt"].lower()

        assert debug["environment_selected"] == "bathroom"
        assert debug["environment_source"] == "preset-default"
        assert "bathroom mirror scene" in prompt

    def test_private_photo_prompt_removes_indoor_anchor(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        payload = provider._build_payload(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "latin_dance",
            PhotoMode.R15,
        )
        prompt = payload["generateParams"]["prompt"].lower()

        assert "private indoor portrait" not in prompt

    def test_liblib_r15_debug_log_contains_structured_prompt_payload(self, sample_persona_config, caplog):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        with caplog.at_level("DEBUG"):
            provider._build_payload(
                sample_persona_config,
                ScenarioType.PRIVATE_PHOTO,
                "latin_dance",
                PhotoMode.R15,
                environment=PhotoEnvironment.PHOTO_STUDIO,
            )

        message = " ".join(record.message for record in caplog.records if "r15_prompt_payload" in record.message)
        assert "r15_prompt_payload" in message
        assert '"environment": "photo_studio"' in message
        assert '"prompt"' in message
        assert '"negative_prompt"' in message

    @pytest.mark.asyncio
    async def test_hybrid_provider_falls_back_to_static(self, tmp_path, sample_persona_config):
        persona_dir = tmp_path / sample_persona_config.persona_id
        persona_dir.mkdir()
        (persona_dir / "travel.png").write_bytes(b"fake")

        static_provider = StaticImageProvider(image_base_path=str(tmp_path))
        liblib_provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        liblib_provider.get_image = AsyncMock(side_effect=ImageProviderError("fail"))

        provider = HybridImageProvider(liblib_provider=liblib_provider, static_provider=static_provider)
        url = await provider.get_image(sample_persona_config, ScenarioType.TRAVEL, "trip")

        assert url.image_url == f"/static/images/{sample_persona_config.persona_id}/travel.png"

    @pytest.mark.asyncio
    async def test_hybrid_provider_raises_original_error_when_static_fallback_missing(self, tmp_path, sample_persona_config):
        static_provider = StaticImageProvider(image_base_path=str(tmp_path))
        liblib_provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        liblib_provider.get_image = AsyncMock(side_effect=ImageProviderError("upstream fail"))

        provider = HybridImageProvider(liblib_provider=liblib_provider, static_provider=static_provider)

        with pytest.raises(ImageProviderError, match="upstream fail"):
            await provider.get_image(sample_persona_config, ScenarioType.PRIVATE_PHOTO, "r15 test", PhotoMode.R15)

    @pytest.mark.asyncio
    async def test_liblib_r15_degrades_profile_when_submit_blocked_100052(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )

        async def submit_side_effect(client, payload):
            prompt = payload["generateParams"]["prompt"].lower()
            if "editorial portrait" in prompt:
                raise LiblibAPIError(
                    "Liblib submit failed (code=100052): 提示词中包含敏感内容，请修改",
                    code=100052,
                    msg="提示词中包含敏感内容，请修改",
                    stage="submit",
                )
            return "uuid-ok"

        provider._submit_generation = AsyncMock(side_effect=submit_side_effect)  # type: ignore[method-assign]
        provider._wait_for_result = AsyncMock(return_value="https://img.example/success.png")  # type: ignore[method-assign]

        result = await provider.get_image(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "R15 preset test",
            PhotoMode.R15,
        )

        assert result.image_url == "https://img.example/success.png"
        assert result.debug["retry_profile"] == "r15_strong -> r15_soft"
        assert result.debug["final_profile"] == "r15_soft"
        assert result.debug["final_model_profile"] == "default"
        assert result.debug["liblib_code"] == "100052"
        assert result.debug["liblib_msg"] == "提示词中包含敏感内容，请修改"

    @pytest.mark.asyncio
    async def test_liblib_r15_retries_next_profile_when_submit_returns_200000(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
            r15_template_uuid="r15-template",
            r15_checkpoint_id="r15-ckpt",
        )

        async def submit_side_effect(client, payload):
            prompt = payload["generateParams"]["prompt"].lower()
            if "editorial portrait" in prompt:
                raise LiblibAPIError(
                    "Liblib submit failed (code=200000): 内部服务错误",
                    code=200000,
                    msg="内部服务错误",
                    stage="submit",
                )
            return "uuid-ok"

        provider._submit_generation = AsyncMock(side_effect=submit_side_effect)  # type: ignore[method-assign]
        provider._wait_for_result = AsyncMock(return_value="https://img.example/retry-success.png")  # type: ignore[method-assign]

        result = await provider.get_image(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "R15 retryable 200000 test",
            PhotoMode.R15,
        )

        assert result.image_url == "https://img.example/retry-success.png"
        assert result.debug["retry_profile"] == "r15_strong -> r15_soft"
        assert result.debug["final_profile"] == "r15_soft"
        assert result.debug["liblib_code"] == "200000"
        assert result.debug["liblib_msg"] == "内部服务错误"

    @pytest.mark.asyncio
    async def test_liblib_r15_switches_to_fallback_model_profile_after_blocked_100052(self, sample_persona_config):
        provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
            checkpoint_id="base-ckpt",
            r15_template_uuid="r15-template",
            r15_checkpoint_id="r15-ckpt",
            r15_fallback_template_uuid="r15-fallback-template",
            r15_fallback_checkpoint_id="r15-fallback-ckpt",
        )

        attempts: list[tuple[str, str]] = []

        async def submit_side_effect(client, payload):
            attempts.append(
                (
                    payload["templateUuid"],
                    str(payload["generateParams"].get("checkPointId") or ""),
                )
            )
            if len(attempts) <= 2:
                raise LiblibAPIError(
                    "Liblib submit failed (code=100052): 鎻愮ず璇嶄腑鍖呭惈鏁忔劅鍐呭锛岃淇敼",
                    code=100052,
                    msg="鎻愮ず璇嶄腑鍖呭惈鏁忔劅鍐呭锛岃淇敼",
                    stage="submit",
                )
            return "uuid-ok"

        provider._submit_generation = AsyncMock(side_effect=submit_side_effect)  # type: ignore[method-assign]
        provider._wait_for_result = AsyncMock(return_value="https://img.example/fallback-success.png")  # type: ignore[method-assign]

        result = await provider.get_image(
            sample_persona_config,
            ScenarioType.PRIVATE_PHOTO,
            "R15 fallback model test",
            PhotoMode.R15,
        )

        assert result.image_url == "https://img.example/fallback-success.png"
        assert len(attempts) == 3
        assert attempts[2] == ("r15-fallback-template", "r15-fallback-ckpt")
        assert result.debug["retry_profile"] == "r15_strong -> r15_soft -> r15_soft@r15_fallback"
        assert result.debug["final_profile"] == "r15_soft"
        assert result.debug["final_model_profile"] == "r15_fallback"

    @pytest.mark.asyncio
    async def test_hybrid_fallback_debug_preserves_upstream_liblib_code(self, tmp_path, sample_persona_config):
        persona_dir = tmp_path / sample_persona_config.persona_id
        persona_dir.mkdir()
        (persona_dir / "private_photo.png").write_bytes(b"fake")

        static_provider = StaticImageProvider(image_base_path=str(tmp_path))
        liblib_provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        liblib_provider.get_image = AsyncMock(
            side_effect=LiblibAPIError(
                "Liblib submit failed (code=100052): 提示词中包含敏感内容，请修改",
                code=100052,
                msg="提示词中包含敏感内容，请修改",
                stage="submit",
            )
        )

        provider = HybridImageProvider(liblib_provider=liblib_provider, static_provider=static_provider)
        result = await provider.get_image(sample_persona_config, ScenarioType.PRIVATE_PHOTO, "r15 test", PhotoMode.R15)

        assert result.image_url == f"/static/images/{sample_persona_config.persona_id}/private_photo.png"
        assert result.debug["liblib_code"] == "100052"
        assert result.debug["liblib_msg"] == "提示词中包含敏感内容，请修改"

    @pytest.mark.asyncio
    async def test_static_provider_returns_base_image_when_scenario_missing(self, tmp_path, sample_persona_config):
        persona_dir = tmp_path / sample_persona_config.persona_id
        persona_dir.mkdir()
        (persona_dir / "base.png").write_bytes(b"fake")

        provider = StaticImageProvider(image_base_path=str(tmp_path))
        result = await provider.get_image(sample_persona_config, ScenarioType.PRIVATE_PHOTO, photo_mode=PhotoMode.R15)

        assert result.image_url == f"/static/images/{sample_persona_config.persona_id}/base.png"

    @pytest.mark.asyncio
    async def test_static_provider_ensure_base_profile(self, tmp_path, sample_persona_config):
        persona_dir = tmp_path / sample_persona_config.persona_id
        persona_dir.mkdir()
        (persona_dir / "base.png").write_bytes(b"fake")

        provider = StaticImageProvider(image_base_path=str(tmp_path))
        profile = await provider.ensure_base_profile(sample_persona_config)

        assert profile["source"] == "static"
        assert profile["base_image_url"] == f"/static/images/{sample_persona_config.persona_id}/base.png"

    @pytest.mark.asyncio
    async def test_hybrid_provider_ensure_base_profile_fallback(self, tmp_path, sample_persona_config):
        persona_dir = tmp_path / sample_persona_config.persona_id
        persona_dir.mkdir()
        (persona_dir / "base.png").write_bytes(b"fake")

        static_provider = StaticImageProvider(image_base_path=str(tmp_path))
        liblib_provider = LiblibImageProvider(
            access_key="k",
            secret_key="s",
            base_url="https://example.com",
            text2img_path="/api/generate/webui/text2img",
            status_path="/api/generate/webui/status",
            template_uuid="template",
        )
        liblib_provider.ensure_base_profile = AsyncMock(side_effect=ImageProviderError("fail"))  # type: ignore[method-assign]

        provider = HybridImageProvider(liblib_provider=liblib_provider, static_provider=static_provider)
        profile = await provider.ensure_base_profile(sample_persona_config)

        assert profile["source"] == "static"
        assert profile["base_image_url"] == f"/static/images/{sample_persona_config.persona_id}/base.png"
