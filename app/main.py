from __future__ import annotations

from collections import deque
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, status

from agents.orchestrator import process_github_event
from app.config import settings
from app.models import WebhookAck
from app.security import verify_github_signature
from observability.tracer import trace_store

app = FastAPI(
    title="Autonomous GitHub PR & Issue Triage Agents",
    version="0.1.0",
    description="Multi-agent workflow using FastAPI, Google Gemini, and isolated test sandboxing.",
)

# Bounded in-memory idempotency cache for X-GitHub-Delivery IDs
_seen_deliveries: deque[str] = deque(maxlen=500)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "sandbox_mode": settings.sandbox_mode,
        "post_to_github": settings.post_to_github,
        "gemini_configured": bool(settings.gemini_api_key),
    }


@app.get("/traces")
async def get_traces(limit: int = 20) -> dict:
    return {"traces": trace_store.recent(limit=limit)}


@app.post("/webhook/github", status_code=status.HTTP_202_ACCEPTED, response_model=WebhookAck)
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str = Header(default="ping"),
    x_github_delivery: str = Header(default="local-delivery"),
    x_hub_signature_256: str | None = Header(default=None),
) -> WebhookAck:
    raw_body = await request.body()

    if not verify_github_signature(raw_body, x_hub_signature_256, settings.github_webhook_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature.")

    if x_github_delivery in _seen_deliveries:
        return WebhookAck(
            status="duplicate",
            delivery_id=x_github_delivery,
            event_type=x_github_event,
            message="Duplicate delivery ignored.",
        )

    payload = await request.json()
    action = payload.get("action", "")

    supported = False
    if x_github_event == "issues" and action in {"opened", "reopened"}:
        supported = True
    elif x_github_event == "pull_request" and action in {"opened", "synchronize", "reopened"}:
        supported = True
    elif x_github_event == "issue_comment" and action == "created":
        comment_body = (payload.get("comment", {}).get("body") or "").strip()
        if any(cmd in comment_body for cmd in ("/triage", "/verify")):
            supported = True

    if not supported:
        return WebhookAck(
            status="ignored",
            delivery_id=x_github_delivery,
            event_type=x_github_event,
            message=f"Event '{x_github_event}' with action '{action}' does not trigger triage.",
        )

    _seen_deliveries.append(x_github_delivery)
    background_tasks.add_task(process_github_event, x_github_delivery, x_github_event, payload)

    return WebhookAck(
        status="accepted",
        delivery_id=x_github_delivery,
        event_type=x_github_event,
        message="Event queued for multi-agent processing.",
    )
