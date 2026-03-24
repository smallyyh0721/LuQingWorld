"""
Pytest configuration and shared fixtures for all tests.
"""
import pytest
import os
import sys
from typing import Generator, AsyncGenerator, Optional
from datetime import datetime, timedelta
from unittest.mock import MagicMock, AsyncMock, patch

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ENFORCE_TEST_USER_ONLY", "false")
os.environ.setdefault("SCHEDULER_ENABLED", "false")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.models import UserModel, SessionModel, MessageModel, MemoryModel
from app.schemas.schemas import PersonaConfig, FewShotExample, PersonaMechanics, VisualCore, NeglectThreshold, TabooRule
from app.services.persona_manager import PersonaManager


# ============================================================================
# Database Fixtures
# ============================================================================

@pytest.fixture
def test_db() -> Generator[Session, None, None]:
    """Create an in-memory SQLite database for testing."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def test_db_with_user(test_db: Session) -> Session:
    """Database with a pre-created test user."""
    user = UserModel(
        user_id="test_user_001",
        name="TestUser",
        created_at=datetime.now(),
        last_active=datetime.now()
    )
    test_db.add(user)
    test_db.commit()
    return test_db


@pytest.fixture
def test_db_with_session(test_db_with_user: Session) -> Session:
    """Database with a pre-created test user and active session."""
    db = test_db_with_user
    
    session = SessionModel(
        user_id="test_user_001",
        persona_id="natsuki",
        affection=50.0,
        status="active",
        last_interaction=datetime.now(),
        message_count=0
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    
    return db


# ============================================================================
# Model Fixtures
# ============================================================================

@pytest.fixture
def sample_user() -> UserModel:
    """Create a sample user model."""
    return UserModel(
        user_id="sample_user",
        name="SampleUser",
        created_at=datetime.now(),
        last_active=datetime.now()
    )


@pytest.fixture
def sample_session() -> SessionModel:
    """Create a sample session model."""
    return SessionModel(
        user_id="sample_user",
        persona_id="natsuki",
        affection=50.0,
        status="active",
        last_interaction=datetime.now(),
        message_count=10
    )


@pytest.fixture
def sample_message() -> MessageModel:
    """Create a sample message model."""
    return MessageModel(
        session_id=1,
        role="user",
        content="Hello, how are you?",
        created_at=datetime.now()
    )


@pytest.fixture
def sample_memory() -> MemoryModel:
    """Create a sample memory model."""
    return MemoryModel(
        user_id="sample_user",
        persona_id="natsuki",
        content="User likes playing video games",
        memory_type="semantic",
        importance=0.7,
        decay_rate=0.1,
        retention_score=1.0,
        created_at=datetime.now(),
        last_accessed=datetime.now(),
        access_count=0
    )


# ============================================================================
# Persona Fixtures
# ============================================================================

@pytest.fixture
def sample_persona_config() -> PersonaConfig:
    """Create a sample persona configuration for testing."""
    return PersonaConfig(
        persona_id="test_persona",
        name="Test Character",
        system_prompt_prefix="You are a test character. Never admit being an AI.",
        few_shot_examples=[
            FewShotExample(user="Hello!", ai="Hi there! Nice to meet you.")
        ],
        visual_core=VisualCore(
            base_prompt="1girl, 20 years old, test character",
            wardrobe=["white shirt", "blue jeans"]
        ),
        mechanics=PersonaMechanics(
            affection_start=30,
            neglect_threshold=NeglectThreshold(
                warning_hours=72,
                breakup_hours=168,
                breakup_msg="Goodbye."
            ),
            taboos=[
                TabooRule(
                    trigger="user mentions AI or program",
                    penalty=-15,
                    reaction="I'm not a program!"
                )
            ]
        )
    )


@pytest.fixture
def natsuki_persona() -> Optional[PersonaConfig]:
    """Load the actual Natsuki persona from JSON."""
    manager = PersonaManager()
    return manager.load_persona("natsuki")


# ============================================================================
# Mock Fixtures
# ============================================================================

@pytest.fixture
def mock_llm_response() -> str:
    """Sample LLM response for mocking."""
    return "哼，你终于来了。我还以为你不会来了呢……才、才不是在等你！"


@pytest.fixture
def mock_llm_client():
    """Mock AsyncOpenAI client for LLM testing."""
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "Test response"
    
    mock_client.chat = MagicMock()
    mock_client.chat.completions = MagicMock()
    mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
    
    return mock_client


@pytest.fixture
def mock_streaming_response():
    """Mock streaming response for LLM testing."""
    async def mock_stream():
        chunks = ["哼", "，", "你", "终于", "来了", "。"]
        for chunk in chunks:
            mock_chunk = MagicMock()
            mock_chunk.choices = [MagicMock()]
            mock_chunk.choices[0].delta.content = chunk
            yield mock_chunk
    
    return mock_stream()


# ============================================================================
# API Test Fixtures
# ============================================================================

@pytest.fixture
def test_client():
    """Create a test client for FastAPI testing."""
    from fastapi.testclient import TestClient
    from app.main import app
    
    with TestClient(app) as client:
        yield client


@pytest.fixture
async def async_test_client():
    """Create an async test client for FastAPI testing."""
    from httpx import AsyncClient, ASGITransport
    from app.main import app
    
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ============================================================================
# Helper Functions
# ============================================================================

@pytest.fixture
def create_test_messages(test_db: Session):
    """Factory fixture to create test messages."""
    def _create_messages(session_id: int, count: int, role: str = "user"):
        messages = []
        for i in range(count):
            msg = MessageModel(
                session_id=session_id,
                role=role if role != "alternating" else ("user" if i % 2 == 0 else "ai"),
                content=f"Test message {i}",
                created_at=datetime.now() - timedelta(minutes=count - i)
            )
            test_db.add(msg)
            messages.append(msg)
        test_db.commit()
        return messages
    return _create_messages


@pytest.fixture
def create_test_memories(test_db: Session):
    """Factory fixture to create test memories."""
    def _create_memories(user_id: str, persona_id: str, count: int):
        memories = []
        for i in range(count):
            memory = MemoryModel(
                user_id=user_id,
                persona_id=persona_id,
                content=f"Test memory {i}",
                memory_type="episodic",
                importance=0.5 + (i * 0.05),
                decay_rate=0.1,
                retention_score=1.0 - (i * 0.1),
                created_at=datetime.now() - timedelta(days=i),
                last_accessed=datetime.now() - timedelta(days=i),
                access_count=0
            )
            test_db.add(memory)
            memories.append(memory)
        test_db.commit()
        return memories
    return _create_memories


# ============================================================================
# Async Test Configuration
# ============================================================================

@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    import asyncio
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()
