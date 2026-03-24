# Project Eve / AI Girlfriend Backend

FastAPI + SQLite based companion backend with relationship mechanics, image generation, connector webhooks, and dual web surfaces (`/app` user UI + `/debug` dev UI).

## Quick Start (5 minutes)

### 1) Clone and configure

```bash
git clone <your-repo-url>
cd AIGirl
cp env.demo .env
# fill at least GLM_API_KEY in .env
```

### 2) Run with Docker Compose

```bash
docker compose up --build
```

Open:

- User app: `http://localhost:8000/app`
- Debug app: `http://localhost:8000/debug`
- OpenAPI: `http://localhost:8000/docs`
- Health: `http://localhost:8000/api/v1/health`

### 3) Smoke-check deployment

```bash
python scripts/self_check.py --base-url http://127.0.0.1:8000 --user test --persona luqing
```

## Environment Profiles

- `env.demo`: low-dependency profile (static image provider, scheduler off).
- `env.full`: full profile (GLM + Liblib + R15 + connector-ready settings).

Recommended for non-local deployments:

- Set `ENFORCE_TEST_USER_ONLY=false`
- Set `APP_ENV=demo` or `APP_ENV=prod`
- Set `PUBLIC_BASE_URL` to your actual domain
- Set `APP_DEFAULT_USER_ID=xiaowang` (default `/app` user; isolated from `test`)

## Web UI

- `/app`: user-facing React/Vite frontend (built bundle served from `frontend/dist`).
- `/debug`: existing built-in debug UI (scenario testing, R15 controls, image debug fields).

Build frontend locally:

```bash
npm --prefix frontend install
npm --prefix frontend run build
```

## Connector APIs (v1)

- `POST /api/v1/connectors/discord/webhook`
- `POST /api/v1/connectors/line/webhook`
- `POST /api/v1/connectors/{platform}/send` (internal debug path)

Current behavior:

- Unified canonical flow: `InboundEvent -> ChatService -> OutboundMessage`
- Platform user mapping persisted in `channel_user_bindings`
- Signature checks enabled for Discord/LINE webhook endpoints

Required env vars for connectors:

- `CONNECTORS_ENABLED=true`
- `DISCORD_SIGNING_SECRET`
- `LINE_CHANNEL_SECRET`

## Core API

- `POST /api/v1/session/init`
- `GET /api/v1/session/{session_id}`
- `GET /api/v1/session/{session_id}/updates`
- `POST /api/v1/chat`
- `POST /api/v1/chat/selfie`
- `GET /api/v1/chat/history/{session_id}`

## Local Development

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\activate
# macOS/Linux
# source .venv/bin/activate

pip install -r requirements-dev.txt
cp .env.example .env
python run.py
```

## Testing

```bash
pytest tests/unit -q
```

## GitHub Publishing Checklist

1. Confirm no secrets in repo (`.env` must not be committed).
2. Rotate any previously exposed keys.
3. (If needed) clean git history with `git filter-repo`/BFG.
4. Push default branch `main`.

Basic publish commands:

```bash
git init
git add .
git commit -m "chore: initial public release"
git branch -M main
git remote add origin <your-github-repo-url>
git push -u origin main
```

## Security Notes

- Keep `ENFORCE_TEST_USER_ONLY=true` only for local debug.
- Configure strict CORS in production.
- Never store provider keys in committed files.

## License

MIT License. See `LICENSE`.
