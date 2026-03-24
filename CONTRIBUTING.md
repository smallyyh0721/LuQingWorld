# Contributing

Thanks for your interest in contributing.

## Development Setup

1. Create virtual env and install dependencies:

   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .\.venv\Scripts\activate
   pip install -r requirements-dev.txt
   ```

2. Prepare config:

   ```bash
   cp .env.example .env
   ```

3. Run app:

   ```bash
   python run.py
   ```

## Pull Request Checklist

- Keep changes scoped and include tests for behavior changes.
- Run tests locally:

  ```bash
  pytest
  ```

- Update docs (`README.md` / `docs/`) if API, env vars, or user flow changes.
- Never commit secrets (`.env`, API keys, private tokens).

## Commit & Review

- Use clear commit titles in present tense.
- Explain user impact and rollback strategy for risky changes.
- For connector changes, include webhook sample payloads in PR description.
