"""Offline and live evaluation runner for the multi-agent triage & review pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.llm import GeminiClient
from agents.orchestrator import process_github_event
from agents.triage_agent import run_triage_agent
from tools.github_client import GitHubClient


async def run_evaluation(live: bool = False) -> dict:
    dataset_path = Path(__file__).parent / "dataset.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))

    llm = GeminiClient() if live else GeminiClient(api_key="")
    if live and not llm.is_configured:
        raise SystemExit("GEMINI_API_KEY is not set in .env. Use --offline or configure .env.")

    dry_gh = GitHubClient(token="", post_enabled=False)

    issue_total = 0
    category_correct = 0
    dup_total = 0
    dup_detected = 0
    pr_total = 0
    sandbox_correct = 0
    latencies_ms: list[int] = []

    for case in cases:
        t0 = time.perf_counter()
        if case["kind"] == "issue":
            issue_total += 1
            res = run_triage_agent(
                title=case["title"],
                body=case["body"],
                existing_issues=case.get("existing_issues", []),
                llm=llm,
            )
            if res.category == case["expected_category"]:
                category_correct += 1
            expected_dup = case.get("expected_duplicate")
            if expected_dup is not None:
                dup_total += 1
                if expected_dup in res.duplicate_candidates:
                    dup_detected += 1
        elif case["kind"] == "pr":
            pr_total += 1
            with tempfile.TemporaryDirectory(prefix="eval_pr_") as tmpdir:
                repo_dir = Path(tmpdir)
                for fname, content in case["code_files"].items():
                    (repo_dir / fname).write_text(content, encoding="utf-8")
                payload = {
                    "action": "opened",
                    "repository": {"full_name": "eval/repo"},
                    "pull_request": {
                        "number": 1,
                        "title": case["title"],
                        "body": case["body"],
                        "head": {"ref": "eval-branch"},
                    },
                }
                trace = await process_github_event(
                    delivery_id=f"eval-{case['id']}",
                    event_type="pull_request",
                    payload=payload,
                    llm=llm,
                    gh=dry_gh,
                    local_repo_override=repo_dir,
                )
                if trace.sandbox and trace.sandbox.passed == case["expected_sandbox_passed"]:
                    sandbox_correct += 1

        latencies_ms.append(int((time.perf_counter() - t0) * 1000))

    avg_latency = round(sum(latencies_ms) / max(1, len(latencies_ms)), 1)
    return {
        "mode": "live" if live else "offline",
        "total_cases": len(cases),
        "issue_category_accuracy": f"{category_correct}/{issue_total}",
        "duplicate_recall": f"{dup_detected}/{dup_total}",
        "sandbox_accuracy": f"{sandbox_correct}/{pr_total}",
        "avg_latency_ms": avg_latency,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run multi-agent evaluation benchmark.")
    parser.add_argument("--live", action="store_true", help="Use live Gemini API key from .env")
    args = parser.parse_args()

    summary = asyncio.run(run_evaluation(live=args.live))
    print("\n=== Evaluation Summary ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
