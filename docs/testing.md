# Testing Guide

## Overview

This document outlines the comprehensive testing strategy for Project Eve, including unit tests, integration tests, and end-to-end (E2E) tests. The testing framework uses pytest with async support.

---

## Test Architecture

```
tests/
├── __init__.py
├── conftest.py              # Shared fixtures
├── unit/                    # Unit tests (isolated components)
│   ├── __init__.py
│   ├── test_persona_manager.py
│   ├── test_memory_manager.py
│   ├── test_affection_engine.py
│   └── test_llm_provider.py
├── integration/             # Integration tests (component interactions)
│   ├── __init__.py
│   ├── test_session_flow.py
│   ├── test_chat_flow.py
│   └── test_memory_integration.py
└── e2e/                     # End-to-end tests (full flows)
    ├── __init__.py
    ├── test_api_e2e.py      # Tier-1 in-process deterministic E2E
    └── test_live_smoke.py   # Tier-2 optional live smoke E2E
```

---

## Test Categories

### 1. Unit Tests

**Purpose**: Test individual functions and classes in isolation.

**Characteristics**:
- Mock all external dependencies (database, API calls)
- Fast execution (<1s per test)
- Focus on algorithm correctness
- Target: >80% code coverage

**What to Test**:
- Persona loading and validation
- Forgetting curve calculations
- Affection level categorization
- Sentiment analysis logic
- Prompt building logic
- Image path mapping

### 2. Integration Tests

**Purpose**: Test interactions between multiple components.

**Characteristics**:
- Use in-memory SQLite database
- Test database operations
- Test API endpoints with TestClient
- May use mocked LLM responses

**What to Test**:
- Session lifecycle (create, update, delete)
- Message persistence
- Memory consolidation with database
- Chat endpoint responses
- WebSocket connection handling

### 3. End-to-End Tests

**Purpose**: Test complete user flows from start to finish.

**Characteristics**:
- Tier-1: In-process ASGI app, deterministic, mock external APIs (GLM/Liblib)
- Tier-2: Optional live smoke against running server + real keys
- Test realistic scenarios
- Longer execution time

**What to Test**:
- Full conversation with Natsuki
- Scenario image triggers
- Affection progression over multiple messages
- Memory persistence across sessions
- Cold violence warning triggers

---

## Test Fixtures

### conftest.py

```python
import pytest
import asyncio
from typing import AsyncGenerator, Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.models import UserModel, SessionModel, MessageModel, MemoryModel
from app.services.persona_manager import PersonaManager
from app.services.memory_manager import MemoryManager
from app.services.affection_engine import AffectionEngine
from app.schemas.schemas import PersonaConfig


# ============ Sync Fixtures ============

@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="function")
def db_session():
    """Create in-memory SQLite database for testing."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()
    
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def sample_user(db_session):
    """Create sample user for testing."""
    user = UserModel(user_id="test_user_001", name="TestUser")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def sample_session(db_session, sample_user):
    """Create sample session for testing."""
    session = SessionModel(
        user_id=sample_user.user_id,
        persona_id="natsuki",
        affection=30.0,
        status="active"
    )
    db_session.add(session)
    db_session.commit()
    db_session.refresh(session)
    return session


# ============ Persona Fixtures ============

@pytest.fixture
def natsuki_persona() -> PersonaConfig:
    """Sample Natsuki persona for testing."""
    return PersonaConfig(
        persona_id="natsuki",
        name="夏希 (Natsuki)",
        system_prompt_prefix="你是夏希，一个傲娇女孩。",
        few_shot_examples=[
            {"user": "你好", "ai": "哈？你来啦……我才没有在等你呢！"}
        ],
        visual_core={
            "base_prompt": "1girl, short black hair",
            "wardrobe": ["white shirt", "black jacket"]
        },
        mechanics={
            "affection_start": 30,
            "neglect_threshold": {
                "warning_hours": 72,
                "breakup_hours": 168,
                "breakup_msg": "再见。"
            },
            "taboos": []
        }
    )


@pytest.fixture
def persona_manager(tmp_path) -> PersonaManager:
    """Persona manager with temp directory."""
    personas_dir = tmp_path / "personas"
    personas_dir.mkdir()
    return PersonaManager(personas_path=str(personas_dir))


# ============ Service Fixtures ============

@pytest.fixture
def memory_manager(db_session) -> MemoryManager:
    """Memory manager with test database."""
    return MemoryManager(db_session)


@pytest.fixture
def affection_engine(sample_session) -> AffectionEngine:
    """Affection engine with sample session."""
    return AffectionEngine(sample_session)


# ============ Mock Fixtures ============

@pytest.fixture
def mock_glm_response():
    """Mock GLM API response."""
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "哈？你以为你夸我两句我就会开心吗？笨蛋……（小声）谢谢啦。"
                }
            }
        ]
    }


@pytest.fixture
def mock_glm_streaming():
    """Mock GLM streaming response chunks."""
    return [
        {"choices": [{"delta": {"content": "哈？"}}]},
        {"choices": [{"delta": {"content": "你以为"}}]},
        {"choices": [{"delta": {"content": "你夸我"}}]},
        {"choices": [{"delta": {"content": "两句我就会开心吗？"}}]},
        {"choices": [{"delta": {"content": "笨蛋……"}}]},
        {"choices": [{"delta": {"content": "（小声）谢谢啦。"}, "finish_reason": "stop"}]},
    ]


# ============ Test Client Fixtures ============

@pytest.fixture
async def app():
    """Create test FastAPI application."""
    from app.main import create_app
    test_app = create_app()
    yield test_app


@pytest.fixture
async def client(app):
    """Create async test client."""
    from httpx import AsyncClient
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac
```

---

## Unit Test Examples

### test_persona_manager.py

```python
import pytest
import json
from pathlib import Path

from app.services.persona_manager import PersonaManager
from app.schemas.schemas import PersonaConfig


class TestPersonaManager:
    """Unit tests for PersonaManager."""
    
    def test_load_persona_success(self, persona_manager, natsuki_persona, tmp_path):
        """Test successful persona loading."""
        # Create persona file
        persona_file = tmp_path / "personas" / "natsuki.json"
        persona_file.write_text(json.dumps(natsuki_persona.model_dump(), ensure_ascii=False))
        
        # Load persona
        loaded = persona_manager.load_persona("natsuki")
        
        assert loaded is not None
        assert loaded.persona_id == "natsuki"
        assert loaded.name == "夏希 (Natsuki)"
    
    def test_load_persona_not_found(self, persona_manager):
        """Test loading non-existent persona."""
        loaded = persona_manager.load_persona("nonexistent")
        assert loaded is None
    
    def test_persona_caching(self, persona_manager, natsuki_persona, tmp_path):
        """Test persona caching mechanism."""
        persona_file = tmp_path / "personas" / "natsuki.json"
        persona_file.write_text(json.dumps(natsuki_persona.model_dump(), ensure_ascii=False))
        
        # Load twice
        first = persona_manager.load_persona("natsuki")
        second = persona_manager.load_persona("natsuki")
        
        # Should return same cached instance
        assert first is second
    
    def test_reload_persona(self, persona_manager, natsuki_persona, tmp_path):
        """Test force reload persona."""
        persona_file = tmp_path / "personas" / "natsuki.json"
        persona_file.write_text(json.dumps(natsuki_persona.model_dump(), ensure_ascii=False))
        
        first = persona_manager.load_persona("natsuki")
        
        # Modify file
        modified = natsuki_persona.model_dump()
        modified["name"] = "Modified Name"
        persona_file.write_text(json.dumps(modified, ensure_ascii=False))
        
        # Reload
        reloaded = persona_manager.reload_persona("natsuki")
        
        assert reloaded.name == "Modified Name"
```

### test_memory_manager.py

```python
import pytest
from datetime import datetime, timedelta

from app.services.memory_manager import MemoryManager
from app.schemas.enums import MemoryType


class TestMemoryManager:
    """Unit tests for MemoryManager."""
    
    def test_calculate_retention_fresh(self, memory_manager, db_session, sample_user):
        """Test retention calculation for fresh memory."""
        memory = MemoryModel(
            user_id=sample_user.user_id,
            persona_id="natsuki",
            content="User likes cats",
            memory_type="semantic",
            importance=0.8,
            decay_rate=0.1,
            last_accessed=datetime.now()
        )
        db_session.add(memory)
        db_session.commit()
        
        retention = memory_manager.calculate_retention(memory)
        
        # Fresh memory should have high retention
        assert retention > 0.99
    
    def test_calculate_retention_decayed(self, memory_manager, db_session, sample_user):
        """Test retention calculation for old memory."""
        memory = MemoryModel(
            user_id=sample_user.user_id,
            persona_id="natsuki",
            content="User likes cats",
            memory_type="semantic",
            importance=0.8,
            decay_rate=0.1,
            last_accessed=datetime.now() - timedelta(hours=10)
        )
        db_session.add(memory)
        db_session.commit()
        
        retention = memory_manager.calculate_retention(memory)
        
        # After 10 hours with decay_rate=0.1 (stability=10)
        # R = e^(-10/10) = e^(-1) ≈ 0.368
        assert 0.3 < retention < 0.4
    
    def test_forgetting_curve_formula(self, memory_manager):
        """Test the forgetting curve formula R = e^(-t/S)."""
        import math
        
        # Test various time/stability combinations
        test_cases = [
            (0, 10, 1.0),      # t=0: perfect retention
            (10, 10, math.exp(-1)),  # t=S: R ≈ 0.368
            (20, 10, math.exp(-2)),  # t=2S: R ≈ 0.135
        ]
        
        for hours, stability, expected in test_cases:
            decay_rate = 1 / stability
            retention = math.exp(-hours * decay_rate)
            assert abs(retention - expected) < 0.01
```

### test_affection_engine.py

```python
import pytest

from app.services.affection_engine import AffectionEngine


class TestAffectionEngine:
    """Unit tests for AffectionEngine."""
    
    def test_get_affection_level_stranger(self, affection_engine):
        """Test stranger level (0-20)."""
        affection_engine.session.affection = 15
        assert affection_engine.get_affection_level() == "stranger"
    
    def test_get_affection_level_acquaintance(self, affection_engine):
        """Test acquaintance level (21-40)."""
        affection_engine.session.affection = 35
        assert affection_engine.get_affection_level() == "acquaintance"
    
    def test_get_affection_level_friend(self, affection_engine):
        """Test friend level (41-60)."""
        affection_engine.session.affection = 50
        assert affection_engine.get_affection_level() == "friend"
    
    def test_get_affection_level_close(self, affection_engine):
        """Test close level (61-80)."""
        affection_engine.session.affection = 70
        assert affection_engine.get_affection_level() == "close"
    
    def test_get_affection_level_lover(self, affection_engine):
        """Test lover level (81-100)."""
        affection_engine.session.affection = 90
        assert affection_engine.get_affection_level() == "lover"
    
    def test_calculate_change_positive(self, affection_engine):
        """Test positive affection change."""
        change = affection_engine.calculate_change(
            message="你今天真漂亮",
            sentiment=0.5,
            is_taboo=False
        )
        assert change > 0
    
    def test_calculate_change_negative(self, affection_engine):
        """Test negative affection change."""
        change = affection_engine.calculate_change(
            message="你很烦",
            sentiment=-0.5,
            is_taboo=False
        )
        assert change < 0
    
    def test_calculate_change_taboo(self, affection_engine):
        """Test taboo penalty."""
        change = affection_engine.calculate_change(
            message="some message",
            sentiment=0.0,
            is_taboo=True,
            taboo_penalty=-15.0
        )
        assert change <= -15.0
```

---

## Integration Test Examples

### test_session_flow.py

```python
import pytest
from httpx import AsyncClient

from app.main import create_app


@pytest.fixture
async def client():
    app = create_app()
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


class TestSessionFlow:
    """Integration tests for session management."""
    
    @pytest.mark.asyncio
    async def test_create_session(self, client: AsyncClient):
        """Test session creation."""
        response = await client.post(
            "/api/v1/session/init",
            json={
                "user_id": "test_user",
                "persona_id": "natsuki",
                "user_name": "TestUser"
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["persona_id"] == "natsuki"
        assert data["affection"] == 30  # Default starting affection
    
    @pytest.mark.asyncio
    async def test_get_session(self, client: AsyncClient):
        """Test getting session info."""
        # Create session first
        create_resp = await client.post(
            "/api/v1/session/init",
            json={"user_id": "test_user", "persona_id": "natsuki"}
        )
        session_id = create_resp.json()["id"]
        
        # Get session
        response = await client.get(f"/api/v1/session/{session_id}")
        
        assert response.status_code == 200
        assert response.json()["persona_id"] == "natsuki"
    
    @pytest.mark.asyncio
    async def test_end_session(self, client: AsyncClient):
        """Test ending a session."""
        # Create session
        create_resp = await client.post(
            "/api/v1/session/init",
            json={"user_id": "test_user", "persona_id": "natsuki"}
        )
        session_id = create_resp.json()["id"]
        
        # End session
        response = await client.delete(f"/api/v1/session/{session_id}")
        
        assert response.status_code == 200
        
        # Verify session is ended
        get_resp = await client.get(f"/api/v1/session/{session_id}")
        assert get_resp.json()["status"] == "ended"
```

---

## E2E Test Examples

### test_natsuki_conversation.py

```python
import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, patch

from app.main import create_app


class TestNatsukiConversation:
    """End-to-end tests for full conversation with Natsuki."""
    
    @pytest.fixture
    async def client(self):
        app = create_app()
        async with AsyncClient(app=app, base_url="http://test") as ac:
            yield ac
    
    @pytest.mark.asyncio
    async def test_full_conversation_flow(self, client: AsyncClient, mock_glm_response):
        """Test complete conversation flow with Natsuki."""
        
        # 1. Initialize session
        with patch("app.services.llm_provider.GLMProvider.generate") as mock_gen:
            mock_gen.return_value = "哈？你来啦……我才没有在等你呢！"
            
            init_resp = await client.post(
                "/api/v1/session/init",
                json={"user_id": "e2e_user", "persona_id": "natsuki"}
            )
        
        assert init_resp.status_code == 200
        session_id = init_resp.json()["id"]
        
        # 2. Send greeting
        with patch("app.services.llm_provider.GLMProvider.generate") as mock_gen:
            mock_gen.return_value = "哈？你以为你夸我两句我就会开心吗？笨蛋……（小声）谢谢啦。"
            
            chat_resp = await client.post(
                "/api/v1/chat",
                json={
                    "user_id": "e2e_user",
                    "persona_id": "natsuki",
                    "message": "你今天好美"
                }
            )
        
        assert chat_resp.status_code == 200
        chat_data = chat_resp.json()
        assert "笨蛋" in chat_data["content"] or "谢谢" in chat_data["content"]
        
        # 3. Verify affection increased
        assert chat_data["affection_change"] > 0
        
        # 4. Get chat history
        history_resp = await client.get(f"/api/v1/chat/history/{session_id}")
        assert history_resp.status_code == 200
        messages = history_resp.json()
        assert len(messages) >= 2  # At least user message and AI response
    
    @pytest.mark.asyncio
    async def test_affection_progression(self, client: AsyncClient):
        """Test affection changes over multiple messages."""
        
        # Initialize
        init_resp = await client.post(
            "/api/v1/session/init",
            json={"user_id": "affection_test_user", "persona_id": "natsuki"}
        )
        initial_affection = init_resp.json()["affection"]
        
        # Send multiple positive messages
        positive_messages = [
            "你今天看起来很开心",
            "我很喜欢和你聊天",
            "你真可爱"
        ]
        
        current_affection = initial_affection
        for msg in positive_messages:
            with patch("app.services.llm_provider.GLMProvider.generate") as mock_gen:
                mock_gen.return_value = "嗯……谢谢。"
                
                resp = await client.post(
                    "/api/v1/chat",
                    json={
                        "user_id": "affection_test_user",
                        "persona_id": "natsuki",
                        "message": msg
                    }
                )
            
            new_affection = resp.json()["current_affection"]
            assert new_affection >= current_affection  # Should increase
            current_affection = new_affection
        
        # Final affection should be higher than initial
        assert current_affection > initial_affection
```

---

## Running Tests

### Run All Tests
```bash
pytest
```

### Run with Coverage
```bash
pytest --cov=app --cov-report=html --cov-report=term
```

### Run Specific Test Categories
```bash
# Unit tests only
pytest tests/unit/

# Integration tests only
pytest tests/integration/

# E2E tests only
pytest tests/e2e/
```

### Run Specific Test File
```bash
pytest tests/unit/test_affection_engine.py
```

### Run with Verbose Output
```bash
pytest -v
```

### Run with Print Statements
```bash
pytest -s
```

---

## Test Configuration

### pytest.ini

```ini
[pytest]
testpaths = tests
python_files = test_*.py
python_classes = Test*
python_functions = test_*
asyncio_mode = auto
addopts = -v --tb=short
filterwarnings =
    ignore::DeprecationWarning
markers =
    unit: Unit tests
    integration: Integration tests
    e2e: End-to-end tests
    slow: Slow running tests
```

---

## Best Practices

1. **Isolation**: Each test should be independent and not rely on other tests
2. **Mocking**: Mock external services (LLM API) to ensure consistent test results
3. **Fixtures**: Use fixtures for common setup to reduce code duplication
4. **Naming**: Use descriptive test names that explain what is being tested
5. **Assertions**: Use specific assertions with clear error messages
6. **Coverage**: Aim for >80% code coverage on core services
7. **Speed**: Keep unit tests fast; mark slow tests with `@pytest.mark.slow`

---

## CI/CD Integration

For future CI/CD pipeline:

```yaml
# .github/workflows/test.yml
name: Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-python@v4
        with:
          python-version: '3.10'
      - run: pip install -r requirements.txt
      - run: pytest --cov=app --cov-report=xml
      - uses: codecov/codecov-action@v3

---

## R15 blocked_100052 Quick Probe

Use one run per R15 preset (10 presets x 1 request) and aggregate blocked ratio:

```bash
python scripts/r15_blocked_probe.py --persona hana --user test
```
