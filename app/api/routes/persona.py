"""
Persona listing endpoints.
"""
from fastapi import APIRouter, HTTPException
from typing import List, Dict
from datetime import datetime
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import PersonaBaseImageModel
from app.services.image_provider import ImageProviderError, LiblibImageProvider, StaticImageProvider, HybridImageProvider
from app.services.persona_manager import PersonaManager
from app.core.config import settings
from fastapi import Depends

router = APIRouter()
persona_manager = PersonaManager()


def _build_image_provider():
    static_provider = StaticImageProvider(settings.IMAGES_PATH)
    liblib_provider = LiblibImageProvider(
        access_key=settings.LIBLIB_ACCESS_KEY,
        secret_key=settings.LIBLIB_SECRET_KEY,
        base_url=settings.LIBLIB_BASE_URL,
        text2img_path=settings.LIBLIB_TEXT2IMG_PATH,
        status_path=settings.LIBLIB_STATUS_PATH,
        template_uuid=settings.LIBLIB_TEMPLATE_UUID,
        checkpoint_id=settings.LIBLIB_CHECKPOINT_ID,
        r15_template_uuid=settings.LIBLIB_R15_TEMPLATE_UUID,
        r15_checkpoint_id=settings.LIBLIB_R15_CHECKPOINT_ID,
        r15_fallback_template_uuid=settings.LIBLIB_R15_FALLBACK_TEMPLATE_UUID,
        r15_fallback_checkpoint_id=settings.LIBLIB_R15_FALLBACK_CHECKPOINT_ID,
        poll_interval_seconds=settings.LIBLIB_POLL_INTERVAL_SECONDS,
        poll_timeout_seconds=settings.LIBLIB_POLL_TIMEOUT_SECONDS,
        timeout_seconds=settings.LIBLIB_TIMEOUT_SECONDS,
        static_provider=static_provider,
    )
    if settings.IMAGE_PROVIDER == "static":
        return static_provider
    if settings.IMAGE_PROVIDER == "liblib":
        return liblib_provider
    return HybridImageProvider(liblib_provider=liblib_provider, static_provider=static_provider)


@router.get("")
async def list_personas() -> List[Dict]:
    """List all available personas."""
    personas = persona_manager.get_all_personas()
    return [
        {
            "persona_id": p.persona_id,
            "name": p.name,
            "personality_traits": p.personality_traits
        }
        for p in personas
    ]


@router.get("/{persona_id}")
async def get_persona(persona_id: str) -> Dict:
    """Get persona details."""
    persona = persona_manager.load_persona(persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail=f"Persona '{persona_id}' not found")
    
    return {
        "persona_id": persona.persona_id,
        "name": persona.name,
        "background_story": persona.background_story,
        "relationship_arc": persona.relationship_arc,
        "visual_core": {
            "base_prompt": persona.visual_core.base_prompt,
            "wardrobe": persona.visual_core.wardrobe
        },
        "personality_traits": persona.personality_traits,
        "mechanics": {
            "affection_start": persona.mechanics.affection_start,
            "relationship_stages": [
                {
                    "key": stage.key,
                    "name": stage.name,
                    "min_affection": stage.min_affection,
                    "max_affection": stage.max_affection,
                    "description": stage.description,
                }
                for stage in persona.mechanics.relationship_stages
            ],
            "neglect_threshold": {
                "warning_hours": persona.mechanics.neglect_threshold.warning_hours,
                "breakup_hours": persona.mechanics.neglect_threshold.breakup_hours
            }
        }
    }


@router.get("/{persona_id}/base-image")
async def get_persona_base_image(persona_id: str, db: Session = Depends(get_db)) -> Dict:
    """Get persisted baseline image profile for a persona."""
    record = (
        db.query(PersonaBaseImageModel)
        .filter(PersonaBaseImageModel.persona_id == persona_id)
        .first()
    )
    if not record:
        return {"persona_id": persona_id, "base_image_url": None, "source": "none", "seed": None}
    return {
        "persona_id": persona_id,
        "base_image_url": record.base_image_url,
        "source": record.source,
        "seed": record.seed,
        "updated_at": record.updated_at,
    }


@router.post("/{persona_id}/base-image/create")
async def create_persona_base_image(persona_id: str, db: Session = Depends(get_db)) -> Dict:
    """Create baseline image profile for a persona, persisted for later selfie generation."""
    persona = persona_manager.load_persona(persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail=f"Persona '{persona_id}' not found")

    provider = _build_image_provider()
    try:
        profile = await provider.ensure_base_profile(persona)
    except ImageProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    record = (
        db.query(PersonaBaseImageModel)
        .filter(PersonaBaseImageModel.persona_id == persona_id)
        .first()
    )
    if not record:
        record = PersonaBaseImageModel(
            persona_id=persona_id,
            base_image_url=profile.get("base_image_url"),
            source=profile.get("source", "none"),
            seed=profile.get("seed"),
        )
        db.add(record)
    else:
        record.base_image_url = profile.get("base_image_url")
        record.source = profile.get("source", "none")
        record.seed = profile.get("seed")
        record.updated_at = datetime.now()
    db.commit()

    return {
        "persona_id": persona_id,
        "base_image_url": record.base_image_url,
        "source": record.source,
        "seed": record.seed,
        "updated_at": record.updated_at,
    }
