"""
FastAPI application entry point.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from pathlib import Path
import os

from app.core.config import settings
from app.database import init_db
from app.api.routes import chat, config, connectors, health, memory, persona, session, web
from app.api import websocket
from app.services.scheduler import scheduler_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup
    init_db()
    
    # Create data directories if they don't exist
    os.makedirs("data", exist_ok=True)
    os.makedirs("data/images", exist_ok=True)
    os.makedirs("data/uploads", exist_ok=True)
    os.makedirs("data/audio", exist_ok=True)
    os.makedirs("data/personas", exist_ok=True)
    
    # Start background scheduler
    scheduler_service.start()
    
    print("Project Eve API started")
    print(f"   App Env: {settings.APP_ENV}")
    print(f"   LLM Provider: {settings.LLM_PROVIDER}")
    print(f"   Image Provider: {settings.IMAGE_PROVIDER}")
    print(f"   Connectors Enabled: {settings.CONNECTORS_ENABLED}")
    for warning in settings.startup_warnings():
        print(f"WARNING: {warning}")
    
    yield
    
    # Shutdown
    scheduler_service.stop()
    print("Project Eve API shutting down")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Project Eve API",
        description="AI Girlfriend Backend API",
        version="1.0.0",
        lifespan=lifespan
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Static files for images
    if os.path.exists("data/images"):
        app.mount("/static/images", StaticFiles(directory="data/images"), name="images")
    if os.path.exists("data/uploads"):
        app.mount("/static/uploads", StaticFiles(directory="data/uploads"), name="uploads")
    if os.path.exists("data/audio"):
        app.mount("/static/audio", StaticFiles(directory="data/audio"), name="audio")

    web_assets_dir = Path(__file__).resolve().parent / "web"
    if web_assets_dir.exists():
        app.mount("/web-assets", StaticFiles(directory=str(web_assets_dir)), name="web-assets")

    frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/app-assets", StaticFiles(directory=str(frontend_dist)), name="app-assets")
    
    # Include routers
    app.include_router(web.router, tags=["Web"])
    app.include_router(health.router, prefix="/api/v1", tags=["Health"])
    app.include_router(session.router, prefix="/api/v1/session", tags=["Session"])
    app.include_router(chat.router, prefix="/api/v1/chat", tags=["Chat"])
    app.include_router(connectors.router, prefix="/api/v1/connectors", tags=["Connectors"])
    app.include_router(persona.router, prefix="/api/v1/personas", tags=["Persona"])
    app.include_router(memory.router, prefix="/api/v1/memories", tags=["Memory"])
    app.include_router(websocket.router, prefix="/ws", tags=["WebSocket"])
    app.include_router(config.router, prefix="/api/v1/config", tags=["Config"])
    
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG
    )
