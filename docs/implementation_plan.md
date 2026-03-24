# Implementation Plan

## Overview

Build a local Python FastAPI backend for AI girlfriend (Project Eve) with GLM-5 LLM integration, LiblibAI+static hybrid image support, and memory/affection systems - testable locally before Docker deployment.

This implementation creates an extensible AI companion system with provider-pattern architecture for LLM and image services, persona-driven behavior through JSON configuration, and a complete game mechanics system including affection tracking, memory with forgetting curve, and cold violence/neglect detection. The system is designed for local development first, with Docker packaging as a final stage.

---

## [Types]

Core type definitions for the entire system including enums, Pydantic schemas, and database models.

### Enums (app/schemas/enums.py)
- `LLMProviderType`: GLM, OPENAI, DEEPSEEK, SILICONFLOW
- `ImageProviderType`: STATIC, LIBLIB, HYBRID
- `AffectionLevel`: STRANGER (0-20), ACQUAINTANCE (21-40), FRIEND (41-60), CLOSE (61-80), LOVER (81-100)
- `ScenarioType`: FIRST_MEET, MORNING_GREETING, COOKING, TRAVEL, BATHROOM_SELFIE, CUSTOM
- `MessageType`: USER, AI, SYSTEM, IMAGE
- `MemoryType`: EPISODIC, SEMANTIC, REFLECTIVE

### Pydantic Schemas (app/schemas/schemas.py)
- `ChatMessage`: content, message_type, timestamp
- `ChatRequest`: user_id, persona_id, message, context_messages
- `ChatResponse`: content, message_type, affection_change, current_affection, scenario_triggered, image_url
- `StreamChunk`: delta, is_final, affection_change, image_url, current_affection
- `PersonaInitRequest`: user_id, persona_id, user_name
- `MemoryFragment`: id, user_id, persona_id, content, memory_type, importance, decay_rate, timestamps
- `PersonaConfig`: persona_id, name, system_prompt_prefix, few_shot_examples, visual_core, mechanics

### SQLAlchemy Models (app/models/models.py)
- `UserModel`: id, user_id, name, created_at, last_active
- `SessionModel`: id, user_id, persona_id, affection, status, last_interaction, message_count
- `MessageModel`: id, session_id, role, content, image_url, affection_before, affection_after
- `MemoryModel`: id, user_id, persona_id, content, memory_type, importance, decay_rate, retention_score

---

## [Files]

Complete file structure for the project with all new files to be created.

### New Files to Create

**Documentation (docs/)**
- `docs/code_design.md` - Technical architecture and API design ✓
- `docs/implementation_plan.md` - This implementation guide ✓
- `docs/testing.md` - Test strategy and guidelines

**Configuration (root)**
- `.env` - Environment variables with GLM API key (gitignored)
- `.env.example` - Template for environment variables
- `requirements.txt` - Python dependencies
- `pytest.ini` - Pytest configuration
- `run.py` - Local development entry point

**Application Code (app/)**
- `app/__init__.py` - Package init
- `app/main.py` - FastAPI application entry point
- `app/database.py` - Database connection and session management

**API Layer (app/api/)**
- `app/api/__init__.py` - Package init
- `app/api/routes/__init__.py` - Routes package init
- `app/api/routes/session.py` - Session management endpoints
- `app/api/routes/chat.py` - Chat endpoints (REST)
- `app/api/routes/persona.py` - Persona listing endpoints
- `app/api/routes/memory.py` - Memory management endpoints
- `app/api/routes/health.py` - Health check endpoint
- `app/api/websocket.py` - WebSocket chat handler

**Core Configuration (app/core/)**
- `app/core/__init__.py` - Package init
- `app/core/config.py` - Settings and configuration loading
- `app/core/prompts.py` - System prompt templates

**Data Models (app/models/)**
- `app/models/__init__.py` - Package init
- `app/models/models.py` - SQLAlchemy model definitions

**Pydantic Schemas (app/schemas/)**
- `app/schemas/__init__.py` - Package init
- `app/schemas/enums.py` - Enum definitions
- `app/schemas/schemas.py` - Pydantic model definitions

**Service Layer (app/services/)**
- `app/services/__init__.py` - Package init
- `app/services/llm_provider.py` - LLM provider interface and GLM implementation
- `app/services/image_provider.py` - Image provider interface and static implementation
- `app/services/memory_manager.py` - Memory consolidation and forgetting curve
- `app/services/affection_engine.py` - Affection calculation and thresholds
- `app/services/persona_manager.py` - Persona loading and caching
- `app/services/scheduler.py` - APScheduler for background tasks
- `app/services/chat_service.py` - Main chat orchestration service

**Data Files (data/)**
- `data/personas/natsuki.json` - Tsundere character (primary test)
- `data/personas/yuki.json` - Gentle/healing character
- `data/personas/reika.json` - Cool mature character
- `data/personas/hana.json` - Energetic/cheerful character
- `data/personas/mia.json` - Yandere/obsessive character
- `data/images/natsuki/base.png` - Base reference image
- `data/images/natsuki/first_meet.png` - First meeting scenario
- `data/images/natsuki/morning_greeting.png` - Morning greeting scenario
- `data/images/natsuki/cooking.png` - Cooking scenario
- `data/images/natsuki/travel.png` - Travel scenario
- `data/images/natsuki/bathroom_selfie.png` - Bathroom selfie scenario

**Tests (tests/)**
- `tests/__init__.py` - Package init
- `tests/conftest.py` - Pytest fixtures
- `tests/unit/__init__.py` - Unit tests package
- `tests/unit/test_persona_manager.py` - Persona loading tests
- `tests/unit/test_memory_manager.py` - Memory algorithm tests
- `tests/unit/test_affection_engine.py` - Affection calculation tests
- `tests/unit/test_llm_provider.py` - LLM provider tests (mocked)
- `tests/integration/__init__.py` - Integration tests package
- `tests/integration/test_session_flow.py` - Session lifecycle tests
- `tests/integration/test_chat_flow.py` - Chat flow tests
- `tests/integration/test_memory_integration.py` - Memory with DB tests
- `tests/e2e/__init__.py` - E2E tests package
- `tests/e2e/test_natsuki_conversation.py` - Full conversation test
- `tests/e2e/test_scenario_triggers.py` - Scenario detection tests

---

## [Functions]

Key functions to be implemented across the service layer.

### New Functions

**app/services/llm_provider.py**
- `BaseLLMProvider.generate()` - Abstract: generate complete response
- `BaseLLMProvider.generate_stream()` - Abstract: stream response chunks
- `BaseLLMProvider.extract_memory()` - Abstract: extract memory from conversation
- `BaseLLMProvider.detect_scenario()` - Abstract: detect scenario trigger
- `GLMProvider.__init__(api_key, base_url)` - Initialize GLM client
- `GLMProvider.generate()` - Call GLM-5 API for complete response
- `GLMProvider.generate_stream()` - Stream from GLM-5 API
- `GLMProvider._build_system_prompt(persona, memories)` - Construct full prompt
- `GLMProvider._format_messages(messages)` - Format chat history for API

**app/services/image_provider.py**
- `BaseImageProvider.get_image()` - Abstract: get/generate image
- `BaseImageProvider.get_base_image()` - Abstract: get reference image
- `StaticImageProvider.get_image()` - Return static image path
- `StaticImageProvider.get_base_image()` - Return base image path
- `StaticImageProvider._get_scenario_filename(scenario)` - Map scenario to filename

**app/services/memory_manager.py**
- `MemoryManager.calculate_retention(memory)` - Apply forgetting curve formula
- `MemoryManager.get_relevant_memories()` - Retrieve memories above threshold
- `MemoryManager.consolidate_memories()` - Create new memory entry
- `MemoryManager.decay_memories()` - Batch decay all memories
- `MemoryManager.reinforce_memory()` - Increase memory stability on access

**app/services/affection_engine.py**
- `AffectionEngine.calculate_change()` - Calculate affection delta
- `AffectionEngine.get_affection_level()` - Get current level category
- `AffectionEngine.check_thresholds()` - Check warning/breakup thresholds
- `AffectionEngine._analyze_sentiment(message)` - Basic sentiment analysis

**app/services/persona_manager.py**
- `PersonaManager.load_persona(persona_id)` - Load persona from JSON
- `PersonaManager.get_all_personas()` - List available personas
- `PersonaManager.reload_persona(persona_id)` - Force reload from file
- `PersonaManager.validate_persona(data)` - Validate persona schema

**app/services/chat_service.py**
- `ChatService.process_message()` - Main message processing
- `ChatService.stream_response()` - Stream response via WebSocket
- `ChatService._prepare_context()` - Build conversation context
- `ChatService._handle_scenario()` - Handle scenario triggers
- `ChatService._update_session()` - Update session state

**app/services/scheduler.py**
- `SchedulerService.start()` - Start background scheduler
- `SchedulerService.stop()` - Stop scheduler
- `SchedulerService._job_decay_memories()` - Memory decay job
- `SchedulerService._job_check_neglect()` - Neglect check job
- `SchedulerService._job_consolidate_memories()` - Memory consolidation job

**app/api/websocket.py**
- `websocket_chat()` - WebSocket endpoint handler
- `_send_chunk()` - Send stream chunk
- `_send_complete()` - Send completion message
- `_send_image()` - Send image message

---

## [Classes]

Main classes implementing the service layer.

### New Classes

**app/services/llm_provider.py**
- `BaseLLMProvider` (ABC) - Abstract base for LLM providers
  - Methods: generate, generate_stream, extract_memory, detect_scenario
- `GLMProvider` (extends BaseLLMProvider)
  - Fields: api_key, base_url, model, client
  - Methods: all abstract methods implemented for GLM-5

**app/services/image_provider.py**
- `BaseImageProvider` (ABC) - Abstract base for image providers
  - Methods: get_image, get_base_image
- `StaticImageProvider` (extends BaseImageProvider)
  - Fields: image_base_path, scenario_map
  - Methods: get_image, get_base_image

**app/services/memory_manager.py**
- `MemoryManager`
  - Fields: db (session)
  - Methods: calculate_retention, get_relevant_memories, consolidate_memories, decay_memories, reinforce_memory

**app/services/affection_engine.py**
- `AffectionEngine`
  - Fields: session, POSITIVE_MODIFIERS, NEGATIVE_MODIFIERS
  - Methods: calculate_change, get_affection_level, check_thresholds, _analyze_sentiment

**app/services/persona_manager.py**
- `PersonaManager`
  - Fields: personas_path, _cache
  - Methods: load_persona, get_all_personas, reload_persona, validate_persona

**app/services/chat_service.py**
- `ChatService`
  - Fields: llm_provider, image_provider, memory_manager, persona_manager, db
  - Methods: process_message, stream_response, _prepare_context, _handle_scenario, _update_session

**app/services/scheduler.py**
- `SchedulerService`
  - Fields: scheduler, db, config
  - Methods: start, stop, _job_decay_memories, _job_check_neglect, _job_consolidate_memories

**app/core/config.py**
- `Settings` (BaseSettings)
  - Fields: LLM_PROVIDER, GLM_API_KEY, GLM_BASE_URL, GLM_MODEL, IMAGE_PROVIDER, DATABASE_URL, DEBUG, etc.

---

## [Dependencies]

Python packages required for the project.

### requirements.txt
```
# Web Framework
fastapi>=0.104.0
uvicorn[standard]>=0.24.0

# Database
sqlalchemy>=2.0.0

# Validation
pydantic>=2.0.0
pydantic-settings>=2.0.0

# Environment
python-dotenv>=1.0.0

# HTTP Client (for API calls)
httpx>=0.25.0

# Scheduler
apscheduler>=3.10.0

# WebSocket
websockets>=12.0

# Testing
pytest>=7.4.0
pytest-asyncio>=0.21.0
pytest-cov>=4.1.0
httpx>=0.25.0  # For TestClient

# Type hints
types-python-dateutil>=2.8.0
```

### Install Command
```bash
pip install -r requirements.txt
```

---

## [Testing]

Comprehensive testing strategy with unit, integration, and E2E tests.

### Test Structure

**Unit Tests (tests/unit/)**
- Test individual functions in isolation
- Mock external dependencies (LLM API, database)
- Focus on algorithms (forgetting curve, affection calculation)
- Target: >80% code coverage

**Integration Tests (tests/integration/)**
- Test component interactions
- Use in-memory SQLite database
- Test API endpoints with TestClient
- Test WebSocket connections

**E2E Tests (tests/e2e/)**
- Full conversation flows with Natsuki
- Scenario trigger detection
- Memory persistence across sessions
- Uses mocked LLM responses

### Test Commands
```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=html

# Run specific test type
pytest tests/unit/
pytest tests/integration/
pytest tests/e2e/

# Run with verbose output
pytest -v
```

### Key Test Cases

**Unit Tests**
- `test_persona_manager_load`: Verify persona JSON loading
- `test_memory_retention_calculation`: Test forgetting curve formula
- `test_affection_level_categorization`: Test level boundaries
- `test_affection_change_calculation`: Test sentiment modifiers
- `test_scenario_detection`: Test scenario trigger logic

**Integration Tests**
- `test_session_lifecycle`: Create, update, end session
- `test_message_persistence`: Save and retrieve messages
- `test_memory_consolidation`: Convert messages to memories
- `test_chat_endpoint`: REST API chat flow

**E2E Tests**
- `test_full_conversation_with_natsuki`: Multi-turn conversation
- `test_scenario_image_trigger`: Image sent on scenario
- `test_affection_progression`: Affection changes over conversation
- `test_cold_violence_warning`: Neglect detection

---

## [Implementation Order]

Sequential implementation steps to ensure successful integration.

### Phase 1: Project Setup (Day 1)

1. Create project directory structure
   - Create `docs/`, `app/`, `tests/`, `data/` folders
   - Create `__init__.py` files for all packages

2. Create configuration files
   - Create `.env` with GLM API key
   - Create `.env.example` template
   - Create `requirements.txt`
   - Create `pytest.ini`

3. Create base application skeleton
   - Create `app/main.py` with basic FastAPI app
   - Create `app/core/config.py` with Settings
   - Create `run.py` entry point

4. Verify setup
   - Run `pip install -r requirements.txt`
   - Run `python run.py` and verify server starts
   - Access `http://localhost:8000/docs` to see Swagger UI

### Phase 2: Data Models (Day 2)

5. Create schema definitions
   - Create `app/schemas/enums.py`
   - Create `app/schemas/schemas.py`

6. Create database models
   - Create `app/database.py` with engine and session
   - Create `app/models/models.py` with all tables

7. Create persona JSON files
   - Create `data/personas/natsuki.json` (primary)
   - Create `data/personas/yuki.json`
   - Create `data/personas/reika.json`
   - Create `data/personas/hana.json`
   - Create `data/personas/mia.json`

8. Verify database
   - Run app and verify `data/app.db` is created
   - Check tables with SQLite browser

### Phase 3: Core Services (Day 3)

9. Create persona manager
   - Create `app/services/persona_manager.py`
   - Implement JSON loading and caching

10. Create memory manager
    - Create `app/services/memory_manager.py`
    - Implement forgetting curve algorithm

11. Create affection engine
    - Create `app/services/affection_engine.py`
    - Implement calculation logic

12. Create static image provider
    - Create `app/services/image_provider.py`
    - Implement static image serving

### Phase 4: LLM Integration (Day 4)

13. Create LLM provider interface
    - Create `app/services/llm_provider.py`
    - Define abstract base class

14. Implement GLM provider
    - Implement `GLMProvider` class
    - Add API call logic with httpx
    - Implement streaming support

15. Test LLM integration
    - Create manual test script
    - Verify GLM-5 responses

### Phase 5: API Layer (Day 5)

16. Create REST API routes
    - Create `app/api/routes/health.py`
    - Create `app/api/routes/session.py`
    - Create `app/api/routes/chat.py`
    - Create `app/api/routes/persona.py`
    - Create `app/api/routes/memory.py`

17. Create WebSocket handler
    - Create `app/api/websocket.py`
    - Implement streaming chat

18. Create chat service
    - Create `app/services/chat_service.py`
    - Orchestrate all services

19. Wire up main.py
    - Register all routes
    - Add CORS middleware
    - Add static file serving

### Phase 6: Background Tasks (Day 6)

20. Create scheduler service
    - Create `app/services/scheduler.py`
    - Add memory decay job
    - Add neglect check job

21. Integrate scheduler
    - Start scheduler on app startup
    - Stop on shutdown

### Phase 7: Testing (Day 7)

22. Create test fixtures
    - Create `tests/conftest.py`
    - Create database fixtures
    - Create mock fixtures

23. Write unit tests
    - Test persona manager
    - Test memory manager
    - Test affection engine
    - Test LLM provider (mocked)

24. Write integration tests
    - Test session flow
    - Test chat flow
    - Test memory integration

25. Write E2E tests
    - Test full conversation
    - Test scenario triggers

### Phase 8: Image Setup (Day 8)

26. Download test images
    - Download Natsuki-style images for all scenarios
    - Place in `data/images/natsuki/`

27. Verify image serving
    - Test static file routes
    - Verify image access via API

### Phase 9: Documentation & Polish (Day 9)

28. Create testing documentation
    - Create `docs/testing.md`

29. Final verification
    - Run all tests: `pytest`
    - Manual testing with Swagger UI
    - Test WebSocket with simple client

30. Code cleanup
    - Add docstrings
    - Remove debug code
    - Final code review
