"""
Health check endpoint.
"""
from fastapi import APIRouter
from app.schemas.schemas import HealthResponse
from app.core.config import settings

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        version="1.0.0",
        llm_provider=settings.LLM_PROVIDER,
        image_provider=settings.IMAGE_PROVIDER
    )