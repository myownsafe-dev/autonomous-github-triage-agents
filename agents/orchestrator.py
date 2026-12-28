from __future__ import annotations

import logging
import time
from pathlib import Path

from agents.explorer_agent import run_explorer_agent
from agents.llm import GeminiClient
from agents.reviewer_agent import run_reviewer_agent
from agents.sandbox_agent import run_sandbox_agent
from agents.triage_agent import run_triage_agent
from app.models import AgentStepTrace, WorkflowTrace
from observability.tracer import trace_store
from tools.github_client import GitHubClient
from tools.repo_tools import ensure_repo_checkout

logger = logging.getLogger("gh_triage_agents.orchestrator")


async def process_github_event(
    delivery_id: str,
    event_type: str,
    payload: dict,
    llm: GeminiClient | None = None,
    gh: GitHubClient | None = None,
    local_repo_override: Path | None = None,
) -> WorkflowTrace:
    """Coordinate the multi-agent workflow for an incoming GitHub webhook payload."""
    overall_start = time.perf_counter()
    llm = llm or GeminiClient()
    gh = gh or GitHubClient()

    repo_info = payload.get("repository", {})
    repo_full_name = repo_info.get("full_name", "unknown/repo")
    clone_url = repo_info.get("clone_url", "")

    if event_type == "pull_request":
        pr = payload.get("pull_request", {})
        target_number = int(pr.get("number", 0))
        title = pr.get("title", "")
        body = pr.get("body") or ""
        ref = pr.get("head", {}).get("ref", "HEAD")
        event_kind = "pull_request"
    else:
        issue = payload.get("issue", {})
        target_number = int(issue.get("number", 0))
        title = issue.get("title", "")
        body = issue.get("body") or ""
        ref = "HEAD"
        event_kind = "command" if event_type == "issue_comment" else "issue"

    trace = WorkflowTrace(
        delivery_id=delivery_id,
        repo_full_name=repo_full_name,
        target_number=target_number,
        event_kind=event_kind,
    )

    # Prepare local repo checkout (or use test override)
    repo_dir = local_repo_override
    if repo_dir is None and clone_url and gh.token:
        try:
            repo_dir = ensure_repo_checkout(clone_url, repo_full_name, ref=ref)
        except Exception as exc:
            logger.warning("Repo checkout skipped: %s", exc)

    # 1. Triage Agent (for issues & commands)
    if event_kind in ("issue", "command"):
        t0 = time.perf_counter()
        try:
            existing_issues = await gh.list_open_issues(repo_full_name)
            trace.triage = run_triage_agent(title, body, existing_issues, llm)
            trace.steps.append(
                AgentStepTrace(
                    agent_name="triage_agent",
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    status="ok",
                    detail=f"category={trace.triage.category}, priority={trace.triage.priority}",
                )
            )
        except Exception as exc:
            trace.steps.append(
                AgentStepTrace(
                    agent_name="triage_agent",
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    status="error",
                    detail=str(exc),
                )
            )

    # 2. Fetch PR diff if pull_request
    diff_text = ""
    if event_kind == "pull_request" and target_number:
        diff_text = await gh.get_pr_diff(repo_full_name, target_number)

    # 3. Codebase Explorer Agent
    t0 = time.perf_counter()
    try:
        trace.explorer = run_explorer_agent(title, body, repo_dir, diff_text, llm)
        trace.steps.append(
            AgentStepTrace(
                agent_name="explorer_agent",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                status="ok",
                detail=f"files={len(trace.explorer.relevant_files)}, steps={trace.explorer.steps_used}",
            )
        )
    except Exception as exc:
        trace.steps.append(
            AgentStepTrace(
                agent_name="explorer_agent",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                status="error",
                detail=str(exc),
            )
        )

    # 4. Sandbox Test Agent (for PRs or /verify commands)
    should_run_sandbox = event_kind == "pull_request" or (
        event_kind == "command" and "/verify" in (payload.get("comment", {}).get("body") or "")
    )
    if should_run_sandbox:
        t0 = time.perf_counter()
        trace.sandbox = run_sandbox_agent(repo_dir)
        trace.steps.append(
            AgentStepTrace(
                agent_name="sandbox_agent",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                status="skipped" if trace.sandbox.backend == "skipped" else "ok",
                detail=f"backend={trace.sandbox.backend}, passed={trace.sandbox.passed}",
            )
        )

    # 5. Reviewer / Synthesizer Agent
    t0 = time.perf_counter()
    try:
        trace.review = run_reviewer_agent(
            event_kind=event_kind,
            title=title,
            triage=trace.triage,
            explorer=trace.explorer,
            sandbox=trace.sandbox,
            diff_text=diff_text,
            llm=llm,
        )
        trace.steps.append(
            AgentStepTrace(
                agent_name="reviewer_agent",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                status="ok",
                detail=f"verdict={trace.review.verdict}",
            )
        )
    except Exception as exc:
        trace.steps.append(
            AgentStepTrace(
                agent_name="reviewer_agent",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                status="error",
                detail=str(exc),
            )
        )

    # 6. Post comment & labels back to GitHub (respects dry-run POST_TO_GITHUB=false)
    if trace.review and target_number:
        await gh.add_labels(repo_full_name, target_number, trace.review.labels_to_apply)
        await gh.post_comment(repo_full_name, target_number, trace.review.markdown_comment)

    trace.total_duration_ms = int((time.perf_counter() - overall_start) * 1000)
    trace_store.record(trace)
    return trace
