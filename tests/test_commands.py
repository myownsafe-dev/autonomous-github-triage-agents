import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.config import settings
from app.main import _seen_deliveries, app


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_slash_command_verify_triggers_processing(monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "cmd-secret")
    _seen_deliveries.clear()

    payload = {
        "action": "created",
        "repository": {"full_name": "demo/calc"},
        "issue": {"number": 5, "title": "Fix bug", "body": "Details"},
        "comment": {"body": "Please run /verify on this."},
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "X-GitHub-Event": "issue_comment",
        "X-GitHub-Delivery": "cmd-verify-1",
        "X-Hub-Signature-256": _sign(body, "cmd-secret"),
    }

    with patch("app.main.process_github_event", new=AsyncMock()) as mock_proc:
        client = TestClient(app)
        resp = client.post("/webhook/github", content=body, headers=headers)
        assert resp.status_code == 202
        assert resp.json()["status"] == "accepted"
        assert mock_proc.await_count == 1


def test_regular_comment_without_command_is_ignored(monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "cmd-secret")
    _seen_deliveries.clear()

    payload = {
        "action": "created",
        "repository": {"full_name": "demo/calc"},
        "issue": {"number": 5, "title": "Fix bug", "body": "Details"},
        "comment": {"body": "Looks good to me!"},
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "X-GitHub-Event": "issue_comment",
        "X-GitHub-Delivery": "cmd-ignore-1",
        "X-Hub-Signature-256": _sign(body, "cmd-secret"),
    }

    client = TestClient(app)
    resp = client.post("/webhook/github", content=body, headers=headers)
    assert resp.status_code == 202
    assert resp.json()["status"] == "ignored"
