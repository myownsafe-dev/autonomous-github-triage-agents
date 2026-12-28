import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.config import settings
from app.main import _seen_deliveries, app


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_health_endpoint():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_webhook_rejects_invalid_signature(monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "test-secret")
    client = TestClient(app)
    body = json.dumps({"action": "opened"}).encode("utf-8")
    resp = client.post(
        "/webhook/github",
        content=body,
        headers={
            "X-GitHub-Event": "issues",
            "X-GitHub-Delivery": "deliv-bad-1",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert resp.status_code == 401


def test_webhook_accepts_and_deduplicates(monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "test-secret")
    _seen_deliveries.clear()

    payload = {
        "action": "opened",
        "repository": {"full_name": "octocat/hello-world"},
        "issue": {"number": 42, "title": "Crash on login", "body": "Traceback when clicking login."},
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "X-GitHub-Event": "issues",
        "X-GitHub-Delivery": "deliv-ok-1",
        "X-Hub-Signature-256": _sign(body, "test-secret"),
    }

    with patch("app.main.process_github_event", new=AsyncMock()) as mock_proc:
        client = TestClient(app)
        resp1 = client.post("/webhook/github", content=body, headers=headers)
        assert resp1.status_code == 202
        assert resp1.json()["status"] == "accepted"
        assert mock_proc.await_count == 1

        # Second delivery with same ID should be flagged as duplicate
        resp2 = client.post("/webhook/github", content=body, headers=headers)
        assert resp2.status_code == 202
        assert resp2.json()["status"] == "duplicate"
        assert mock_proc.await_count == 1
