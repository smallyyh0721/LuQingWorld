# AIGirl Connector Integration Guide

> **Complete Guide for Discord & LINE Integration**

This guide provides step-by-step instructions for connecting your AIGirl backend to Discord and LINE messaging platforms.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Prerequisites](#2-prerequisites)
3. [Environment Configuration](#3-environment-configuration)
4. [Discord Setup](#4-discord-setup)
5. [LINE Setup](#5-line-setup)
6. [Deployment](#6-deployment)
7. [Testing](#7-testing)
8. [Troubleshooting](#8-troubleshooting)
9. [Security Best Practices](#9-security-best-practices)
10. [API Reference](#10-api-reference)

---

## 1. Architecture Overview

### 1.1 Canonical Message Flow

The AIGirl connector layer normalizes messages from different platforms into a unified format:

```
┌─────────────────┐     ┌──────────────────────────┐     ┌────────────────────┐
│  Discord/LINE   │────▶│  Webhook Endpoint        │────▶│  Signature Verify  │
│  Platform       │     │  /api/v1/connectors/...   │     │  (HMAC-SHA256)     │
└─────────────────┘     └──────────────────────────┘     └─────────┬──────────┘
                                                                   │
                                                                   ▼
┌─────────────────┐     ┌──────────────────────────┐     ┌────────────────────┐
│  Outbound       │◀────│  ConnectorService        │◀────│  CanonicalInbound  │
│  Response       │     │  (handle_inbound)        │     │  Message           │
└─────────────────┘     └──────────────────────────┘     └────────────────────┘
                                   │
                                   ▼
                        ┌──────────────────────────┐
                        │  ChatService             │
                        │  (process_message)       │
                        └──────────────────────────┘
```

### 1.2 Data Models

**CanonicalInboundMessage:**
| Field | Type | Description |
|-------|------|-------------|
| `platform` | Enum | `discord` or `line` |
| `external_user_id` | string | Platform-specific user ID |
| `message` | string | User's message text |
| `persona_id` | string | AI persona to use (e.g., `luqing`) |
| `external_user_name` | string? | Display name (optional) |
| `reply_token` | string? | LINE reply token (optional) |

**CanonicalOutboundMessage:**
| Field | Type | Description |
|-------|------|-------------|
| `platform` | Enum | `discord` or `line` |
| `local_user_id` | string | Internal user ID (hashed) |
| `persona_id` | string | AI persona used |
| `content` | string | AI response text |
| `image_url` | string? | Generated image URL (optional) |
| `relationship_stage` | string? | Current relationship stage |
| `affection` | float | Current affection score |

### 1.3 User Mapping

External platform users are automatically mapped to internal users:

```
External: Discord user "123456789"
    ↓
Internal: "ch_discord_a1b2c3d4e5f6" (SHA1 hash prefix)
    ↓
Stored in: channel_user_bindings table
```

---

## 2. Prerequisites

### 2.1 System Requirements

- AIGirl backend running and accessible
- Public URL (for webhook reception)
- Discord account (for bot creation)
- LINE account (for LINE Developers)

### 2.2 Required Tools

- `curl` or Postman (for testing)
- `ngrok` (for local development) - optional
- Discord Developer Portal access
- LINE Developers Console access

---

## 3. Environment Configuration

### 3.1 Update `.env` File

Add these configuration variables to your `.env` file:

```env
# ===================================================================
# CONNECTOR INTEGRATION SETTINGS
# ===================================================================

# Enable connector webhooks (required for Discord/LINE)
CONNECTORS_ENABLED=true

# IMPORTANT: Disable test user restriction for connector mode
# When true, only users with user_id="test" can access the API
# Must be false for connector users to work
ENFORCE_TEST_USER_ONLY=false

# ===================================================================
# DISCORD CONFIGURATION
# ===================================================================

# Discord Bot Token (from Discord Developer Portal > Bot > Token)
DISCORD_BOT_TOKEN=your_discord_bot_token_here

# Discord Signing Secret (for webhook signature verification)
# Can use Application ID or a custom secret
DISCORD_SIGNING_SECRET=your_discord_signing_secret_here

# ===================================================================
# LINE CONFIGURATION
# ===================================================================

# LINE Channel Secret (from LINE Developers Console > Channel settings)
LINE_CHANNEL_SECRET=your_line_channel_secret_here

# LINE Channel Access Token (from LINE Developers Console > Messaging API)
LINE_CHANNEL_ACCESS_TOKEN=your_line_channel_access_token_here
```

### 3.2 Configuration Validation

The application will show warnings at startup if:
- `CONNECTORS_ENABLED=true` but `DISCORD_SIGNING_SECRET` is empty
- `CONNECTORS_ENABLED=true` but `LINE_CHANNEL_SECRET` is empty

---

## 4. Discord Setup

### 4.1 Create Discord Application

1. **Navigate to Discord Developer Portal**
   - URL: https://discord.com/developers/applications
   - Log in with your Discord account

2. **Create New Application**
   - Click **"New Application"** button
   - Enter application name (e.g., "AIGirl Bot")
   - Click **"Create"**

3. **Note Application Details**
   - Copy **Application ID** (you'll need this later)
   - This can serve as your `DISCORD_SIGNING_SECRET`

### 4.2 Create Bot User

1. **Navigate to Bot Settings**
   - In left sidebar, click **"Bot"**

2. **Add Bot**
   - Click **"Add Bot"** button
   - Confirm by clicking **"Yes, do it!"**

3. **Configure Bot Token**
   - Under **"Build-A-Bot"** section
   - Click **"Reset Token"** to generate a new token
   - ⚠️ **Copy the token immediately** - it won't be shown again
   - This is your `DISCORD_BOT_TOKEN`

4. **Enable Privileged Intents**
   - Toggle **"MESSAGE CONTENT INTENT"** to ON
   - Toggle **"SERVER MEMBERS INTENT"** to ON (optional, recommended)
   - Click **"Save Changes"**

### 4.3 Set Up Webhook Endpoint

**Option A: Using Discord Interactions (HTTP Webhooks)**

1. Go to **"General Information"** in your application
2. Find **"Interactions Endpoint URL"**
3. Enter your webhook URL:
   ```
   https://your-domain.com/api/v1/connectors/discord/webhook
   ```
4. Discord will verify the endpoint

**Option B: Using Gateway Bot (Recommended for Full Functionality)**

Create a separate bot service that connects via Discord Gateway:

```python
# example/discord_gateway_bot.py
import discord
import httpx
import os

class AIGirlDiscordBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.aigirl_base_url = os.getenv("AIGIRL_BASE_URL", "http://localhost:8000")
    
    async def on_message(self, message):
        # Ignore bot messages
        if message.author.bot:
            return
        
        # Forward to AIGirl webhook
        async with httpx.AsyncClient() as client:
            payload = {
                "platform": "discord",
                "external_user_id": str(message.author.id),
                "message": message.content,
                "persona_id": "luqing",  # or make this configurable
                "external_user_name": message.author.name
            }
            
            # Use the debug send endpoint for gateway bot
            response = await client.post(
                f"{self.aigirl_base_url}/api/v1/connectors/discord/send",
                json=payload
            )
            
            if response.status_code == 200:
                data = response.json()
                reply = data.get("outbound", {}).get("content", "")
                if reply:
                    await message.channel.send(reply)

# Run the bot
bot = AIGirlDiscordBot()
bot.run(os.getenv("DISCORD_BOT_TOKEN"))
```

### 4.4 Invite Bot to Server

1. **Generate Invite URL**
   - Go to **"OAuth2"** → **"URL Generator"**
   
2. **Select Scopes**
   - ✅ `bot`
   - ✅ `applications.commands`

3. **Select Bot Permissions**
   - ✅ `Send Messages`
   - ✅ `Send Messages in Threads`
   - ✅ `Read Message History`
   - ✅ `View Channels`

4. **Copy and Use Invite URL**
   - Copy the generated URL at bottom
   - Open in browser
   - Select your server
   - Click **"Authorize"**

### 4.5 Discord Webhook Signature

The Discord webhook endpoint verifies signatures using HMAC-SHA256:

```
Signature = HMAC-SHA256(secret, timestamp + "." + body)
Headers:
  X-Signature: <hex_digest>
  X-Signature-Timestamp: <unix_timestamp>
```

---

## 5. LINE Setup

### 5.1 Create LINE Developers Account

1. **Navigate to LINE Developers Console**
   - URL: https://developers.line.biz/
   - Log in with your LINE account

2. **Create Provider** (if not exists)
   - Click **"Create"** on the Providers card
   - Enter provider name (e.g., your company/project name)
   - Click **"Create"**

### 5.2 Create Messaging API Channel

1. **Create Channel**
   - Select your provider
   - Click **"Create a Messaging API channel"**

2. **Fill Channel Information**
   - **Channel name**: e.g., "AI Girlfriend"
   - **Channel description**: Brief description of your bot
   - **Category**: Select appropriate category
   - **Subcategory**: Select appropriate subcategory
   - **Email address**: Your contact email

3. **Confirm and Create**
   - Review the information
   - Click **"Confirm"**
   - Agree to terms
   - Click **"Create"**

### 5.3 Configure Webhook

1. **Navigate to Messaging API Settings**
   - Select your channel
   - Click **"Messaging API"** tab

2. **Set Webhook URL**
   ```
   https://your-domain.com/api/v1/connectors/line/webhook
   ```

3. **Enable Webhook**
   - Toggle **"Use webhook"** to ON
   - Click **"Verify"** to test connectivity
   - Green checkmark indicates success

4. **Disable Auto-Reply**
   - Set **"Auto-reply messages"** to Disabled
   - Set **"Greeting messages"** to Disabled
   - (AIGirl handles all responses)

### 5.4 Get Channel Credentials

1. **Get Channel Secret**
   - In **"Basic settings"** tab
   - Find **"Channel secret"**
   - Click copy icon
   - This is your `LINE_CHANNEL_SECRET`

2. **Get Channel Access Token**
   - In **"Messaging API"** tab
   - Find **"Channel access token"**
   - Click **"Issue"** if not already generated
   - Copy the token
   - This is your `LINE_CHANNEL_ACCESS_TOKEN`

### 5.5 LINE Webhook Signature

The LINE webhook endpoint verifies signatures using HMAC-SHA256 Base64:

```
Signature = Base64(HMAC-SHA256(secret, raw_body))
Header:
  X-Line-Signature: <base64_digest>
```

### 5.6 LINE Payload Format

LINE sends webhook events in this format:

```json
{
  "destination": "U...deadbeef...",
  "events": [
    {
      "type": "message",
      "replyToken": "nHuyWiB7yP5Zw52FIkcQobQuGDXCTA",
      "source": {
        "type": "user",
        "userId": "U4af4980629..."
      },
      "message": {
        "id": "325708",
        "type": "text",
        "text": "Hello, AIGirl!"
      }
    }
  ]
}
```

---

## 6. Deployment

### 6.1 Local Development with ngrok

For local testing, use ngrok to expose your local server:

```bash
# Start AIGirl server
python run.py

# In another terminal, start ngrok
ngrok http 8000
```

ngrok output will show:
```
Forwarding  https://abc123.ngrok.io -> http://localhost:8000
```

Use the ngrok URL for your webhook configuration:
- Discord: `https://abc123.ngrok.io/api/v1/connectors/discord/webhook`
- LINE: `https://abc123.ngrok.io/api/v1/connectors/line/webhook`

### 6.2 Docker Deployment

```bash
# Build and run
docker compose up --build

# Check logs
docker compose logs -f
```

Ensure your server has:
- Public IP or domain
- SSL certificate (required for LINE)
- Port 8000 accessible (or configure reverse proxy)

### 6.3 Production Deployment Checklist

- [ ] Set `APP_ENV=prod`
- [ ] Set `ENFORCE_TEST_USER_ONLY=false`
- [ ] Set `PUBLIC_BASE_URL` to your actual domain
- [ ] Configure SSL/HTTPS
- [ ] Set up reverse proxy (nginx/caddy)
- [ ] Configure firewall rules
- [ ] Set up logging and monitoring
- [ ] Rotate all secrets before production

---

## 7. Testing

### 7.1 Health Check

First, verify your AIGirl server is running:

```bash
curl http://localhost:8000/api/v1/health
```

Expected response:
```json
{"status": "healthy"}
```

### 7.2 Test Discord Connector (Debug Endpoint)

The debug endpoint bypasses signature verification for testing:

```bash
curl -X POST http://localhost:8000/api/v1/connectors/discord/send \
  -H "Content-Type: application/json" \
  -d '{
    "platform": "discord",
    "external_user_id": "test_user_12345",
    "message": "Hello, how are you?",
    "persona_id": "luqing",
    "external_user_name": "TestUser"
  }'
```

Expected response:
```json
{
  "ok": true,
  "outbound": {
    "platform": "discord",
    "local_user_id": "ch_discord_a1b2c3d4e5f6",
    "persona_id": "luqing",
    "content": "AI response text here...",
    "image_url": null,
    "relationship_stage": "stranger",
    "affection": 0.0,
    "created_at": "2024-01-15T10:30:00.000000"
  }
}
```

### 7.3 Test LINE Connector (Debug Endpoint)

```bash
curl -X POST http://localhost:8000/api/v1/connectors/line/send \
  -H "Content-Type: application/json" \
  -d '{
    "platform": "line",
    "external_user_id": "U1234567890abcdef",
    "message": "Hello!",
    "persona_id": "luqing",
    "external_user_name": "LINEUser"
  }'
```

### 7.4 Test Discord Webhook (With Signature)

```python
# test_discord_webhook.py
import hmac
import hashlib
import time
import httpx
import json

def test_discord_webhook():
    secret = "your_discord_signing_secret"
    body = json.dumps({
        "content": "Hello from webhook!",
        "author": {"id": "123456789", "username": "WebhookTester"}
    })
    timestamp = str(int(time.time()))
    
    # Generate signature
    signed = f"{timestamp}.{body}".encode()
    signature = hmac.new(
        secret.encode(),
        signed,
        hashlib.sha256
    ).hexdigest()
    
    # Send request
    response = httpx.post(
        "http://localhost:8000/api/v1/connectors/discord/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature,
            "X-Signature-Timestamp": timestamp
        }
    )
    
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")

if __name__ == "__main__":
    test_discord_webhook()
```

### 7.5 Test LINE Webhook (With Signature)

```python
# test_line_webhook.py
import hmac
import hashlib
import base64
import httpx
import json

def test_line_webhook():
    secret = "your_line_channel_secret"
    body = json.dumps({
        "destination": "Utest",
        "events": [{
            "type": "message",
            "replyToken": "test_token",
            "source": {"userId": "U1234567890"},
            "message": {"type": "text", "text": "Hello from LINE!"}
        }]
    })
    
    # Generate signature
    digest = hmac.new(
        secret.encode(),
        body.encode(),
        hashlib.sha256
    ).digest()
    signature = base64.b64encode(digest).decode()
    
    # Send request
    response = httpx.post(
        "http://localhost:8000/api/v1/connectors/line/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Line-Signature": signature
        }
    )
    
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")

if __name__ == "__main__":
    test_line_webhook()
```

---

## 8. Troubleshooting

### 8.1 Common Issues

#### Error: "Connectors are disabled by CONNECTORS_ENABLED=false"

**Solution:**
```env
CONNECTORS_ENABLED=true
```

#### Error: "ENFORCE_TEST_USER_ONLY=true blocks connector users"

**Solution:**
```env
ENFORCE_TEST_USER_ONLY=false
```

#### Error: "Invalid Discord signature"

**Causes & Solutions:**
1. **Wrong signing secret** - Verify `DISCORD_SIGNING_SECRET` matches your Discord app
2. **Missing headers** - Ensure both `X-Signature` and `X-Signature-Timestamp` are sent
3. **Incorrect signature format** - Signature should be HMAC-SHA256 hex digest of `timestamp.body`

#### Error: "Invalid LINE signature"

**Causes & Solutions:**
1. **Wrong channel secret** - Verify `LINE_CHANNEL_SECRET` is correct
2. **Body mismatch** - Use raw body bytes for signature calculation, not re-serialized JSON
3. **Incorrect encoding** - Signature should be Base64-encoded

#### Error: "Persona 'xxx' not found"

**Solution:**
- Check available personas in `data/personas/` directory
- Use valid `persona_id` (default: `luqing`)

### 8.2 Debugging Tips

1. **Enable Debug Logging**
   ```env
   APP_DEBUG=true
   LOG_LEVEL=DEBUG
   ```

2. **Check Server Logs**
   ```bash
   # Docker
   docker compose logs -f aigirl
   
   # Local
   python run.py  # Logs appear in console
   ```

3. **Verify Database**
   ```bash
   sqlite3 data/app.db
   sqlite> SELECT * FROM channel_user_bindings;
   sqlite> SELECT * FROM users WHERE user_id LIKE 'ch_%';
   ```

4. **Test Without Signature**
   - Use the debug endpoint `/api/v1/connectors/{platform}/send`
   - This bypasses signature verification

### 8.3 Webhook Not Receiving Events

**Discord:**
- Verify bot has required permissions
- Check if bot is in the server
- Test with direct message to bot

**LINE:**
- Verify webhook URL is accessible
- Check LINE Developers Console for error logs
- Ensure webhook is enabled

---

## 9. Security Best Practices

### 9.1 Secret Management

1. **Never Commit Secrets**
   - Add `.env` to `.gitignore`
   - Use environment variables in production

2. **Rotate Secrets Regularly**
   - Discord: Reset bot token periodically
   - LINE: Re-issue channel access token

3. **Use Strong Secrets**
   - Minimum 32 characters
   - Mix of alphanumeric and special characters

### 9.2 Network Security

1. **HTTPS Required**
   - LINE requires HTTPS for webhooks
   - Use SSL certificates (Let's Encrypt recommended)

2. **Rate Limiting**
   - Implement rate limiting on webhook endpoints
   - Discord/LINE may retry on failure

3. **IP Whitelisting** (Optional)
   - Discord webhook IPs: https://discord.com/developers/docs/topics/webhooks
   - LINE Messaging API IPs: Check LINE documentation

### 9.3 Input Validation

The connector layer validates:
- Signature authenticity
- Required fields presence
- Message content type (text only for LINE)

### 9.4 User Privacy

1. **User IDs are Hashed**
   - External IDs are hashed before storage
   - Format: `ch_{platform}_{sha1_prefix}`

2. **Data Retention**
   - Implement data retention policies
   - Regular cleanup of old sessions/messages

---

## 10. API Reference

### 10.1 Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/connectors/discord/webhook` | Discord webhook receiver |
| POST | `/api/v1/connectors/line/webhook` | LINE webhook receiver |
| POST | `/api/v1/connectors/{platform}/send` | Debug send endpoint |

### 10.2 Discord Webhook Request

**Headers:**
```
Content-Type: application/json
X-Signature: <hmac_sha256_hex>
X-Signature-Timestamp: <unix_timestamp>
```

**Payload (Gateway Bot Style):**
```json
{
  "content": "User message",
  "author": {
    "id": "123456789",
    "username": "UserName"
  },
  "persona_id": "luqing"
}
```

**Payload (Simplified):**
```json
{
  "external_user_id": "123456789",
  "message": "User message",
  "persona_id": "luqing",
  "external_user_name": "UserName"
}
```

### 10.3 LINE Webhook Request

**Headers:**
```
Content-Type: application/json
X-Line-Signature: <base64_hmac_sha256>
```

**Payload:**
```json
{
  "destination": "U...",
  "events": [
    {
      "type": "message",
      "replyToken": "nHuyWiB7...",
      "source": {
        "type": "user",
        "userId": "U4af4980629..."
      },
      "message": {
        "id": "325708",
        "type": "text",
        "text": "User message"
      },
      "persona_id": "luqing"
    }
  ]
}
```

### 10.4 Debug Send Request

**Request:**
```json
{
  "platform": "discord",
  "external_user_id": "user_123",
  "message": "Hello!",
  "persona_id": "luqing",
  "external_user_name": "TestUser"
}
```

**Response:**
```json
{
  "ok": true,
  "outbound": {
    "platform": "discord",
    "local_user_id": "ch_discord_a1b2c3d4e5f6",
    "persona_id": "luqing",
    "content": "AI response...",
    "image_url": null,
    "relationship_stage": "stranger",
    "affection": 0.0,
    "created_at": "2024-01-15T10:30:00"
  }
}
```

---

## Appendix A: Environment Variables Summary

| Variable | Required | Description |
|----------|----------|-------------|
| `CONNECTORS_ENABLED` | Yes | Enable/disable connector endpoints |
| `ENFORCE_TEST_USER_ONLY` | Yes | Must be `false` for connectors |
| `DISCORD_BOT_TOKEN` | Discord | Bot token from Developer Portal |
| `DISCORD_SIGNING_SECRET` | Discord | Secret for signature verification |
| `LINE_CHANNEL_SECRET` | LINE | Channel secret from Developers Console |
| `LINE_CHANNEL_ACCESS_TOKEN` | LINE | Access token for Messaging API |

---

## Appendix B: Quick Reference Commands

```bash
# Start server
python run.py

# Start with Docker
docker compose up --build

# Test health
curl http://localhost:8000/api/v1/health

# Test Discord connector
curl -X POST http://localhost:8000/api/v1/connectors/discord/send \
  -H "Content-Type: application/json" \
  -d '{"platform":"discord","external_user_id":"test","message":"Hi","persona_id":"luqing"}'

# Test LINE connector
curl -X POST http://localhost:8000/api/v1/connectors/line/send \
  -H "Content-Type: application/json" \
  -d '{"platform":"line","external_user_id":"test","message":"Hi","persona_id":"luqing"}'

# View logs
docker compose logs -f
```

---

## Appendix C: Useful Links

- **Discord Developer Portal**: https://discord.com/developers/applications
- **Discord API Documentation**: https://discord.com/developers/docs
- **LINE Developers Console**: https://developers.line.biz/
- **LINE Messaging API Documentation**: https://developers.line.biz/en/docs/messaging-api/
- **ngrok**: https://ngrok.com/

---

*Last Updated: March 2024*
*Version: 1.0.0*