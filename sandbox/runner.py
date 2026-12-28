from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.config import settings
from app.models import SandboxResult

# Only safe, non-secret environment variables are passed to test subprocesses.
_SAFE_ENV_KEYS = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG")


def _build_sanitized_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_tests_in_sandbox(
    repo_dir: Path,
    command: list[str] | None = None,
    mode: str | None = None,
    timeout_seconds: int | None = None,
) -> SandboxResult:
    """
    Execute tests in an isolated environment.
    - 'subprocess': copies repo to an ephemeral temp dir, strips secret env vars, enforces timeout.
    - 'docker': runs inside an ephemeral container with --network=none and CPU/RAM limits.
    """
    chosen_mode = (mode or settings.sandbox_mode).lower()
    timeout = timeout_seconds or settings.sandbox_timeout_seconds
    cmd = command or [sys.executable, "-m", "pytest", "-q"]
    cmd_str = " ".join(cmd)

    if chosen_mode == "docker":
        return _run_docker_sandbox(repo_dir, cmd, cmd_str, timeout)
    return _run_subprocess_sandbox(repo_dir, cmd, cmd_str, timeout)


def _run_subprocess_sandbox(
    repo_dir: Path, cmd: list[str], cmd_str: str, timeout: int
) -> SandboxResult:
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="gh_sandbox_") as tmpdir:
        work_dir = Path(tmpdir) / "repo"
        shutil.copytree(
            repo_dir,
            work_dir,
            ignore=shutil.ignore_patterns(".git", ".venv", "imp_resources", "__pycache__"),
        )
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(work_dir),
                env=_build_sanitized_env(),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            combined = (proc.stdout + "\n" + proc.stderr).strip()
            duration_ms = int((time.perf_counter() - start) * 1000)
            return SandboxResult(
                backend="subprocess",
                command=cmd_str,
                exit_code=proc.returncode,
                passed=proc.returncode == 0,
                trimmed_output=combined[-3000:],
                duration_ms=duration_ms,
            )
        except subprocess.TimeoutExpired:
            duration_ms = int((time.perf_counter() - start) * 1000)
            return SandboxResult(
                backend="subprocess",
                command=cmd_str,
                exit_code=124,
                passed=False,
                trimmed_output=f"Test execution timed out after {timeout}s.",
                duration_ms=duration_ms,
            )


def _run_docker_sandbox(
    repo_dir: Path, cmd: list[str], cmd_str: str, timeout: int
) -> SandboxResult:
    start = time.perf_counter()
    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--memory=512m",
        "--cpus=1",
        "-v",
        f"{repo_dir.resolve()}:/workspace:ro",
        "-w",
        "/workspace",
        "gh-triage-sandbox:latest",
        *cmd,
    ]
    try:
        proc = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        duration_ms = int((time.perf_counter() - start) * 1000)
        return SandboxResult(
            backend="docker",
            command=cmd_str,
            exit_code=proc.returncode,
            passed=proc.returncode == 0,
            trimmed_output=combined[-3000:],
            duration_ms=duration_ms,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return SandboxResult(
            backend="docker",
            command=cmd_str,
            exit_code=1,
            passed=False,
            trimmed_output=f"Docker sandbox unavailable or timed out: {exc}",
            duration_ms=duration_ms,
        )
