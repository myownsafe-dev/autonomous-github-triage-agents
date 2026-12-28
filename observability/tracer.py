from __future__ import annotations

import json
import logging
from collections import deque
from pathlib import Path

from app.models import WorkflowTrace

logger = logging.getLogger("gh_triage_agents")


class TraceStore:
    """Stores recent workflow traces in memory and appends JSONL logs."""

    def __init__(self, max_memory: int = 100, log_path: Path | None = None) -> None:
        self._traces: deque[WorkflowTrace] = deque(maxlen=max_memory)
        self._log_path = log_path or Path("imp_resources/traces.jsonl")

    def record(self, trace: WorkflowTrace) -> None:
        self._traces.appendleft(trace)
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_path.open("a", encoding="utf-8") as fh:
                fh.write(trace.model_dump_json() + "\n")
        except OSError as exc:
            logger.warning("Failed to persist trace: %s", exc)

    def recent(self, limit: int = 20) -> list[dict]:
        return [t.model_dump() for t in list(self._traces)[:limit]]

    def get_by_delivery(self, delivery_id: str) -> WorkflowTrace | None:
        for t in self._traces:
            if t.delivery_id == delivery_id:
                return t
        return None


trace_store = TraceStore()
