"""Local GitHub webhook simulator for testing the multi-agent server end-to-end."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.config import settings


def sign_payload(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def build_sample_payload(kind: str) -> tuple[str, dict]:
    if kind == "issue":
        return "issues", {
            "action": "opened",
            "repository": {"full_name": "demo/calc"},
            "issue": {
                "number": 101,
                "title": "ZeroDivisionError when dividing by 0 in calc.py",
                "body": (
                    "Steps to reproduce:\n"
                    "1. Call divide(10, 0)\n"
                    "2. App crashes with ZeroDivisionError instead of raising ValueError.\n"
                ),
            },
        }
    if kind == "pr":
        return "pull_request", {
            "action": "opened",
            "repository": {"full_name": "demo/calc"},
            "pull_request": {
                "number": 102,
                "title": "Handle division by zero safely",
                "body": "Raises ValueError when denominator is 0 and adds unit tests.",
                "head": {"ref": "fix/div-zero"},
            },
        }
    return "issue_comment", {
        "action": "created",
        "repository": {"full_name": "demo/calc"},
        "issue": {
            "number": 102,
            "title": "Handle division by zero safely",
            "body": "Raises ValueError when denominator is 0.",
        },
        "comment": {"body": "/verify"},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate a signed GitHub webhook event.")
    parser.add_argument("--kind", choices=["issue", "pr", "verify"], default="issue")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    if not settings.github_webhook_secret:
        raise SystemExit("GITHUB_WEBHOOK_SECRET is empty in .env. Please set it first.")

    event_type, payload = build_sample_payload(args.kind)
    delivery_id = f"sim-{uuid.uuid4().hex[:10]}"
    body = json.dumps(payload).encode("utf-8")
    sig = sign_payload(body, settings.github_webhook_secret)

    headers = {
        "Content-Type": "application/json",
        "X-GitHub-Event": event_type,
        "X-GitHub-Delivery": delivery_id,
        "X-Hub-Signature-256": sig,
    }

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(f"{args.url}/webhook/github", content=body, headers=headers)
        print(f"Webhook response ({resp.status_code}): {resp.json()}")

        # Poll /traces briefly for background task completion
        for _ in range(20):
            time.sleep(1.0)
            traces_resp = client.get(f"{args.url}/traces?limit=10")
            traces = traces_resp.json().get("traces", [])
            match = next((t for t in traces if t["delivery_id"] == delivery_id), None)
            if match:
                print("\n=== Completed Multi-Agent Trace ===")
                print(json.dumps(match, indent=2))
                return
        print("Timed out waiting for background trace. Check server logs.")


if __name__ == "__main__":
    main()
