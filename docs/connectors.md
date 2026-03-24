# Connectors (Discord / LINE / OpenClaw-ready)

This project exposes a connector layer so channel integrations can reuse core chat orchestration.

## Canonical Flow

`InboundEvent -> CanonicalInboundMessage -> ChatService -> CanonicalOutboundMessage`

- Inbound parsing and signature verification happen in route adapters.
- Session/user mapping is persisted in `channel_user_bindings`.
- Business logic remains in `ChatService`.

## Endpoints

- `POST /api/v1/connectors/discord/webhook`
- `POST /api/v1/connectors/line/webhook`
- `POST /api/v1/connectors/{platform}/send` (debug/internal)

## Signature Verification

- Discord webhook: `X-Signature` with `X-Signature-Timestamp`, HMAC-SHA256 over `timestamp.body`.
- LINE webhook: `X-Line-Signature`, HMAC-SHA256 Base64 over raw body.

## Environment Variables

```env
CONNECTORS_ENABLED=true
ENFORCE_TEST_USER_ONLY=false

DISCORD_SIGNING_SECRET=...
LINE_CHANNEL_SECRET=...
```

## OpenClaw Adapter Strategy

If OpenClaw provides webhook/API callbacks, implement it as a third adapter that only:

1. verifies inbound authenticity,
2. maps payload -> `CanonicalInboundMessage`,
3. maps `CanonicalOutboundMessage` back to channel response format.

No changes are required in `ChatService` for this extension.
