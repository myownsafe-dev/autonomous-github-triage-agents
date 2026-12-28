from __future__ import annotations

from agents.llm import GeminiClient
from app.models import ExplorerResult, ReviewResult, SandboxResult, TriageResult
from app.security import sanitize_untrusted_text

_SYSTEM_PROMPT = """You are a Reviewer & Synthesizer Agent.
Produce a concise, actionable, evidence-backed GitHub comment in Markdown.
Cite exact file paths, line numbers, and real sandbox test output when available.
Never invent file paths or test results that were not provided."""


def run_reviewer_agent(
    event_kind: str,
    title: str,
    triage: TriageResult | None,
    explorer: ExplorerResult | None,
    sandbox: SandboxResult | None,
    diff_text: str,
    llm: GeminiClient,
) -> ReviewResult:
    """Synthesize outputs from Triage, Explorer, and Sandbox agents into a GitHub comment."""
    if not llm.is_configured:
        lines = ["### Automated Triage & Verification Summary"]
        labels: list[str] = []
        if triage:
            lines.append(f"- **Category:** `{triage.category}` | **Priority:** `{triage.priority}`")
            labels.extend(triage.suggested_labels)
            if triage.duplicate_candidates:
                dups = ", ".join(f"#{n}" for n in triage.duplicate_candidates)
                lines.append(f"- **Possible duplicates:** {dups}")
        if explorer:
            lines.append(f"- **Context:** {explorer.summary_of_context}")
            for fp in explorer.relevant_files[:5]:
                lines.append(f"  - `{fp.path}:{fp.start_line}` — {fp.reason}")
        if sandbox and sandbox.backend != "skipped":
            status = "PASSED" if sandbox.passed else "FAILED"
            lines.append(f"- **Sandbox Tests ({sandbox.backend}):** `{status}` (exit `{sandbox.exit_code}`)")
            if not sandbox.passed and sandbox.trimmed_output:
                lines.append(f"```\n{sandbox.trimmed_output[-1000:]}\n```")

        verdict = "request_changes" if (sandbox and not sandbox.passed) else "comment"
        return ReviewResult(
            verdict=verdict,
            labels_to_apply=sorted(set(labels)),
            confidence=0.75,
            markdown_comment="\n".join(lines),
        )

    prompt = (
        f"Event Kind: {event_kind}\n"
        f"Title: {sanitize_untrusted_text(title, max_chars=500)}\n\n"
        f"Triage Output: {triage.model_dump_json() if triage else 'None'}\n\n"
        f"Explorer Output: {explorer.model_dump_json() if explorer else 'None'}\n\n"
        f"Sandbox Test Output: {sandbox.model_dump_json() if sandbox else 'None'}\n\n"
        f"PR Diff (truncated): {sanitize_untrusted_text(diff_text, max_chars=8000)}"
    )
    return llm.generate_structured(prompt, ReviewResult, _SYSTEM_PROMPT)
