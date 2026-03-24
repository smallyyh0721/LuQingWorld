"""Post-deploy smoke checker for core API flow."""
from __future__ import annotations

import argparse
import sys
from typing import Any, Dict

import httpx


def _request_json(client: httpx.Client, method: str, path: str, **kwargs) -> Dict[str, Any]:
    response = client.request(method, path, **kwargs)
    try:
        payload = response.json()
    except Exception:
        payload = {"raw": response.text}
    if response.status_code >= 400:
        raise RuntimeError(f"{method} {path} failed with {response.status_code}: {payload}")
    return payload


def run(base_url: str, user_id: str, persona_id: str, message: str) -> None:
    with httpx.Client(base_url=base_url, timeout=15.0) as client:
        health = _request_json(client, "GET", "/api/v1/health")
        print("[ok] health:", health.get("status"), health.get("llm_provider"), health.get("image_provider"))

        session = _request_json(
            client,
            "POST",
            "/api/v1/session/init",
            json={"user_id": user_id, "persona_id": persona_id},
        )
        session_id = session.get("id")
        print("[ok] session/init:", session_id)

        chat = _request_json(
            client,
            "POST",
            "/api/v1/chat",
            json={
                "user_id": user_id,
                "persona_id": persona_id,
                "message": message,
            },
        )
        print("[ok] chat:", (chat.get("content") or "")[:80])
        if chat.get("image_url"):
            print("[ok] image:", chat["image_url"])

        history = _request_json(client, "GET", f"/api/v1/chat/history/{session_id}")
        print("[ok] history messages:", len(history))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run smoke checks against Project Eve API")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--user", default="test")
    parser.add_argument("--persona", default="luqing")
    parser.add_argument("--message", default="你好，今天过得怎么样？")
    args = parser.parse_args()

    try:
        run(args.base_url.rstrip("/"), args.user, args.persona, args.message)
    except Exception as exc:
        print(f"[fail] {exc}")
        return 1
    print("[done] all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
