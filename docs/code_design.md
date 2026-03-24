# Project Eve Code Design (Current + Queue-First)

## 1. System Overview

Project Eve is a FastAPI + SQLite backend with:

- REST APIs for session/chat/memory/persona/config/connectors
- WebSocket chat endpoint (`/ws/chat/{session_id}`)
- Two web surfaces:
  - `/app`: React/Vite end-user app
  - `/debug`: built-in debug page (`app/web`)
- Scheduler-driven background jobs (memory decay, neglect checks, proactive stories)

Core runtime modules:

- API: `app/api/routes/*`, `app/api/websocket.py`
- Services: `app/services/*`
- Persistence: `app/models/models.py`, `app/database.py`
- Config: `app/core/config.py`

---

## 2. Runtime Architecture

### 2.1 Layering

1. **Client Layer**
   - Browser `/app` (React)
   - Browser `/debug` (vanilla JS)
   - Connector webhooks (Discord/LINE)

2. **API Layer**
   - `POST /api/v1/chat/submit` (async queue submit)
   - `GET /api/v1/chat/tasks/{task_id}` (task status/result)
   - `POST /api/v1/chat` (legacy blocking compatibility)
   - `GET /api/v1/session/{session_id}/updates` (AI message delivery stream via polling)
   - Connector endpoints under `/api/v1/connectors/*`

3. **Service Layer**
   - `ChatQueueService`: queue orchestration, worker, retries, task status
   - `ChatService`: single-turn generation, moderation, affection/session updates, persistence
   - `LLMEngine`: GLM-first with Minimax fallback, scenario/moderation/affection analysis
   - `ImageProvider` family: static/liblib/hybrid
   - `SchedulerService`: periodic automation
   - `ConnectorService`: external platform mapping + queue bridging

4. **Data Layer**
   - SQLite (WAL mode, retrying session wrapper)
   - SQLAlchemy models

### 2.2 Main Data Models

- `users`
- `sessions`
- `messages`
- `memories`
- `message_review_events`
- `persona_base_images`
- `channel_user_bindings`
- `chat_tasks` (new queue table)

---

## 3. Queue Architecture

### 3.1 Queue Table (`chat_tasks`)

Fields:

- `id`, `session_id`, `user_id`, `persona_id`
- `task_type` (`user_message`, `proactive_story`, `followup_response`)
- `payload_json`
- `status` (`pending`, `running`, `done`, `failed`)
- `priority`, `source`
- `attempt_count`
- `scheduled_at`, `started_at`, `completed_at`, `created_at`
- `error`
- `ai_message_id`
- `responded_message_ids` (JSON array string)
- `result_json` (serialized `ChatResponse`)

### 3.2 Processing Model

- **Durability**: DB-backed queue (survives Docker restart)
- **Concurrency**: one active worker per `session_id` (global lock map in-process)
- **Scheduling**:
  - Candidate selection: all due `pending` tasks for session
  - LLM-based chooser (`LLMEngine.choose_queue_task`) tries to pick next task
  - Fallback: deterministic FIFO by `(priority, created_at, id)`
- **Retries**:
  - Transient errors (`LLMProviderError`, `ImageProviderError`, DB operational lock issues) are retried
  - Exponential backoff (capped)
  - Terminal failure -> `status=failed`

### 3.3 Task Lifecycle

1. Client submits task
2. Task persisted as `pending`
3. Session worker claims task -> `running`
4. `ChatService` executes atomically (message persistence + affection/session updates)
5. Task stored as:
   - `done` + `result_json` + `ai_message_id`
   - or `failed` + `error`

---

## 4. API Surface

### 4.1 Queue-first Endpoints

- `POST /api/v1/chat/submit`
  - Input: `user_id`, `persona_id`, `message`, optional `source`, `priority`
  - Output: `task_id`, `session_id`, `status`, `queued_at`

- `GET /api/v1/chat/tasks/{task_id}`
  - Output: task status, attempts, optional error, optional final `ChatResponse`

- `GET /api/v1/chat/queue/{session_id}/stats`
  - Output: queue counters (`pending/running/done/failed`)

### 4.2 Compatibility Endpoint

- `POST /api/v1/chat`
  - Internally implemented as `submit + wait`
  - Existing clients continue receiving `ChatResponse`

### 4.3 Delivery Channel

- `GET /api/v1/session/{session_id}/updates?since_id=...`
  - Primary async delivery of AI messages to `/app` and `/debug`

---

## 5. Updated Flow Diagrams

### 5.1 Async User Message

```text
Client -> POST /chat/submit
API -> insert chat_tasks(pending)
API -> return task receipt immediately

Worker(session lock):
  claim pending task -> running
  run ChatService.process_message
  persist AI message + session updates
  update chat_tasks(done, result_json, ai_message_id)

Client polling:
  GET /chat/tasks/{task_id} (status)
  GET /session/{session_id}/updates (new AI message content)
```

### 5.2 Legacy Blocking (`POST /chat`)

```text
POST /chat -> enqueue task
         -> wait until done/failed/timeout
         -> return ChatResponse (compat mode)
```

### 5.3 Connector Flow

```text
Discord/LINE webhook
 -> ConnectorService user binding/session ensure
 -> enqueue user_message task (source=connector_*)
 -> bounded wait for completion
 -> return outbound payload for platform adapter
```

---

## 6. Scheduler + Queue Integration

Existing scheduler jobs remain, with queue integration added:

- proactive story dispatch now enqueues `proactive_story` tasks
- follow-up queueing can enqueue `followup_response` tasks for unresolved items

This keeps all generation paths (API/UI/websocket/connectors/scheduler) on one queue execution model.

---

## 7. Notes on State Consistency

- `ChatService` remains the single source of truth for affection/stage/session mutation.
- Queue worker commits one task at a time per session, avoiding state races.
- `message_review_events` supports unanswered/answered correlation and `responded_message_ids` emission in queue results.

