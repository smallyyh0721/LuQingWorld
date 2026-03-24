"""
Probe R15 private-photo requests once per preset and report blocked_100052 ratio.

Usage:
  python scripts/r15_blocked_probe.py --persona hana --user test
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from typing import List

import requests


R15_PRESETS = {
    "boyfriend_shirt": "R15 private photo style: oversized boyfriend shirt slipping off shoulders, long bare legs, tousled hair, teasing bedroom mood",
    "office_lady": "R15 private photo style: office lady cosplay, fitted pencil skirt, half-open blouse, sheer stockings, confident seductive look",
    "sailor_uniform": "R15 private photo style: sailor uniform cosplay, short pleated skirt, loose collar, thigh-high socks, playful teasing pose",
    "maid_cosplay": "R15 private photo style: maid cosplay outfit, frilled apron, lifted hemline energy, arched posture, flirtatious eye contact",
    "cheerleader": "R15 private photo style: cheerleader-inspired outfit, cropped top, mini skirt, toned legs, energetic suggestive pose",
    "lingerie_robe": "R15 private photo style: lace camisole with thin robe slipping open, soft bed lighting, intimate glamour portrait, still covered",
    "gym_after": "R15 private photo style: after-gym look, damp sports bra under unzipped jacket, fitted shorts, flushed skin, post-workout tension",
    "wet_shirt": "R15 private photo style: semi-sheer wet shirt clinging to body, bathroom steam, collar tugging, provocative but non-explicit framing",
    "stockings_heels": "R15 private photo style: black stockings and heels, off-shoulder top, sofa pose, crossed legs, luxury late-night vibe",
    "late_night_sofa": "R15 private photo style: late-night sofa scene, oversized top, bare thighs, leaning back, sleepy seductive expression",
}


@dataclass
class ProbeResult:
    preset: str
    blocked_100052: bool
    status_code: int
    detail: str


def is_blocked_text(text: str) -> bool:
    lowered = (text or "").lower()
    return "100052" in lowered or "提示词中包含敏感内容" in (text or "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe R15 blocked_100052 ratio (1 run per preset).")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Backend base URL")
    parser.add_argument("--user", default="test", help="User id")
    parser.add_argument("--persona", default="hana", help="Persona id")
    parser.add_argument("--timeout", type=float, default=90.0, help="HTTP timeout seconds")
    parser.add_argument(
        "--interval",
        type=float,
        default=6.0,
        help="Seconds to wait between presets to reduce provider concurrency-limit errors",
    )
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    try:
        session_resp = requests.post(
            f"{base_url}/api/v1/session/init",
            json={"user_id": args.user, "persona_id": args.persona},
            timeout=args.timeout,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"session init request failed: {exc}") from exc
    if session_resp.status_code != 200:
        raise RuntimeError(f"session init failed: {session_resp.status_code} {session_resp.text[:300]}")

    results: List[ProbeResult] = []
    preset_items = list(R15_PRESETS.items())
    for idx, (preset, note) in enumerate(preset_items):
        try:
            resp = requests.post(
                f"{base_url}/api/v1/chat/selfie",
                json={
                    "user_id": args.user,
                    "persona_id": args.persona,
                    "scenario": "private_photo",
                    "photo_mode": "r15",
                    "note": note,
                },
                timeout=args.timeout,
            )
        except requests.RequestException as exc:
            detail = f"request_error: {exc}"
            results.append(
                ProbeResult(
                    preset=preset,
                    blocked_100052=is_blocked_text(detail),
                    status_code=-1,
                    detail=detail,
                )
            )
            continue

        detail = ""
        blocked = False
        body = {}
        try:
            body = resp.json()
        except Exception:
            detail = resp.text[:300]

        if isinstance(body, dict):
            debug = body.get("image_debug") or {}
            detail = str(body.get("detail") or debug.get("upstream_error") or "")
            code = str(debug.get("liblib_code") or "")
            msg = str(debug.get("liblib_msg") or "")
            blocked = code == "100052" or is_blocked_text(detail) or is_blocked_text(msg)
            if not detail:
                detail = json.dumps(debug, ensure_ascii=False)[:300]
        else:
            blocked = is_blocked_text(detail)

        if resp.status_code != 200 and isinstance(body, dict):
            api_detail = str(body.get("detail") or "")
            blocked = blocked or is_blocked_text(api_detail)
            detail = api_detail or detail

        results.append(
            ProbeResult(
                preset=preset,
                blocked_100052=blocked,
                status_code=resp.status_code,
                detail=detail,
            )
        )

        if idx < len(preset_items) - 1 and args.interval > 0:
            time.sleep(args.interval)

    blocked_count = sum(1 for item in results if item.blocked_100052)
    total = len(results)
    ratio = blocked_count / total if total else 0.0

    print("preset,status,blocked_100052,detail")
    for item in results:
        clean_detail = (item.detail or "").replace("\n", " ").replace(",", ";")
        print(f"{item.preset},{item.status_code},{int(item.blocked_100052)},{clean_detail[:180]}")

    print(f"\nblocked_100052: {blocked_count}/{total} ({ratio:.2%})")


if __name__ == "__main__":
    main()
