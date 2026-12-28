from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from app.config import settings

_IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "imp_resources",
    ".pytest_cache",
    "dist",
    "build",
}


def safe_repo_path(repo_full_name: str) -> Path:
    """Resolve a safe local clone path inside imp_resources/repos."""
    sanitized = re.sub(r"[^a-zA-Z0-9_.-]", "_", repo_full_name)
    base = settings.repos_dir.resolve()
    base.mkdir(parents=True, exist_ok=True)
    target = (base / sanitized).resolve()
    if base not in target.parents:
        raise ValueError("Invalid repository path.")
    return target


def ensure_repo_checkout(clone_url: str, repo_full_name: str, ref: str = "HEAD") -> Path:
    """Shallow-clone or fetch a repo into imp_resources/repos and checkout ref."""
    repo_dir = safe_repo_path(repo_full_name)
    if not (repo_dir / ".git").exists():
        subprocess.run(
            ["git", "clone", "--depth", "1", clone_url, str(repo_dir)],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
    else:
        subprocess.run(
            ["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin"],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
    if ref and ref != "HEAD":
        subprocess.run(
            ["git", "-C", str(repo_dir), "checkout", ref],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    return repo_dir


def list_repo_files(repo_dir: Path, max_files: int = 120) -> list[str]:
    """List relative file paths inside a repository, skipping noisy directories."""
    results: list[str] = []
    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = [d for d in sorted(dirs) if d not in _IGNORED_DIRS]
        for fname in sorted(files):
            rel = Path(root, fname).relative_to(repo_dir).as_posix()
            results.append(rel)
            if len(results) >= max_files:
                return results
    return results


def search_code(repo_dir: Path, pattern: str, max_hits: int = 25) -> list[dict]:
    """Search repository text files for a regex/keyword pattern."""
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error:
        regex = re.compile(re.escape(pattern), re.IGNORECASE)

    hits: list[dict] = []
    for rel_path in list_repo_files(repo_dir, max_files=400):
        full_path = repo_dir / rel_path
        try:
            if full_path.stat().st_size > 250_000:
                continue
            with full_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line_no, line in enumerate(fh, start=1):
                    if regex.search(line):
                        hits.append(
                            {
                                "path": rel_path,
                                "line": line_no,
                                "snippet": line.strip()[:160],
                            }
                        )
                        if len(hits) >= max_hits:
                            return hits
        except OSError:
            continue
    return hits


def read_file_lines(repo_dir: Path, rel_path: str, start_line: int = 1, end_line: int = 120) -> str:
    """Safely read a bounded line range from a file inside repo_dir."""
    base = repo_dir.resolve()
    target = (base / rel_path).resolve()
    if base != target and base not in target.parents:
        raise ValueError("Path traversal blocked.")
    if not target.is_file():
        return f"File not found: {rel_path}"

    start = max(1, start_line)
    end = max(start, min(end_line, start + 180))
    lines: list[str] = []
    with target.open("r", encoding="utf-8", errors="ignore") as fh:
        for idx, line in enumerate(fh, start=1):
            if idx < start:
                continue
            if idx > end:
                break
            lines.append(f"{idx}: {line.rstrip()}")
    return "\n".join(lines)
