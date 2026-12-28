from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field


class WebhookAck(BaseModel):
    status: Literal["accepted", "ignored", "duplicate"]
    delivery_id: str
    event_type: str
    message: str


class TriageResult(BaseModel):
    category: Literal["bug", "feature", "docs", "question", "chore"]
    priority: Literal["low", "medium", "high", "critical"]
    missing_info: bool = False
    follow_up_questions: list[str] = Field(default_factory=list)
    duplicate_candidates: list[int] = Field(
        default_factory=list, description="Issue numbers that may be duplicates."
    )
    suggested_labels: list[str] = Field(default_factory=list)
    reasoning: str


class FilePointer(BaseModel):
    path: str
    start_line: int = 1
    end_line: int = 1
    reason: str


class ExplorerResult(BaseModel):
    relevant_files: list[FilePointer] = Field(default_factory=list)
    summary_of_context: str
    suspected_root_cause: str = ""
    steps_used: int = 0


class SandboxResult(BaseModel):
    backend: Literal["subprocess", "docker", "skipped"]
    command: str = ""
    exit_code: int = 0
    passed: bool = True
    trimmed_output: str = ""
    duration_ms: int = 0


class ReviewResult(BaseModel):
    verdict: Literal["approve", "comment", "request_changes"]
    labels_to_apply: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    markdown_comment: str


class AgentStepTrace(BaseModel):
    agent_name: str
    duration_ms: int
    status: Literal["ok", "error", "skipped"]
    detail: str = ""


class WorkflowTrace(BaseModel):
    delivery_id: str
    repo_full_name: str
    target_number: int
    event_kind: Literal["issue", "pull_request", "command"]
    started_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    total_duration_ms: int = 0
    steps: list[AgentStepTrace] = Field(default_factory=list)
    triage: TriageResult | None = None
    explorer: ExplorerResult | None = None
    sandbox: SandboxResult | None = None
    review: ReviewResult | None = None
