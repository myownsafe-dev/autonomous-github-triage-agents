from __future__ import annotations

from pathlib import Path

from app.models import SandboxResult
from sandbox.runner import run_tests_in_sandbox


def run_sandbox_agent(repo_dir: Path | None) -> SandboxResult:
    """Run repository tests inside the configured sandbox if a checkout is available."""
    if repo_dir is None or not repo_dir.exists():
        return SandboxResult(
            backend="skipped",
            passed=True,
            trimmed_output="No local repository checkout available for test execution.",
        )

    has_tests = (repo_dir / "tests").exists() or any(repo_dir.glob("test_*.py"))
    if not has_tests:
        return SandboxResult(
            backend="skipped",
            passed=True,
            trimmed_output="No Python test suite detected in repository.",
        )

    return run_tests_in_sandbox(repo_dir)
