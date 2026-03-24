# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Added

- Connector foundation for Discord and LINE:
  - `/api/v1/connectors/discord/webhook`
  - `/api/v1/connectors/line/webhook`
  - `/api/v1/connectors/{platform}/send`
- Canonical connector message schema and user binding model.
- React/Vite end-user web app scaffold served at `/app`.
- Existing debug UI exposed explicitly at `/debug`.
- Deployment smoke checker script: `scripts/self_check.py`.
- New environment templates: `env.demo`, `env.full`.
- Open-source metadata: LICENSE (MIT), CONTRIBUTING, SECURITY, CODE_OF_CONDUCT.

### Changed

- Config now supports `APP_ENV`, `PUBLIC_BASE_URL`, and connector credentials.
- Startup warnings now highlight demo/prod misconfiguration risks.
- Dockerfile builds and packages frontend assets.
