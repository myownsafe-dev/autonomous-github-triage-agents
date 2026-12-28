# Autonomous GitHub PR & Issue Triage Agents

An event-driven, multi-agent workflow built with **FastAPI**, **Google Gemini (`google-genai`)**, and **isolated test sandboxing** to triage GitHub issues, detect duplicates, search codebases, run tests, and post evidence-backed PR reviews.

> **Self-Contained Workspace:** All downloaded dependencies, virtual environments, caches, and cloned repositories are stored strictly inside `imp_resources/` (which is gitignored).

---

## Architecture

```mermaid
flowchart LR
    GH["GitHub (Issue / PR / Comment)"] -->|Webhook POST| API["FastAPI Webhook Server"]
    API -->|Verify HMAC + Delivery ID| BG["Async Background Worker"]
    API -->|202 Accepted < 1s| GH
    BG --> ORCH["Multi-Agent Orchestrator"]
    ORCH --> A1["1. Triage & Dedup Agent"]
    ORCH --> A2["2. Codebase Explorer Agent"]
    ORCH --> A3["3. Sandbox Test Agent"]
    ORCH --> A4["4. Reviewer / Synthesizer Agent"]
    A3 -->|Isolated Subprocess / Docker| SBX["Test Sandbox"]
    A4 -->|Labels + Structured Comment| GH
    ORCH -->|Step Traces| OBS["JSONL Trace Store (/traces)"]
```

---

## Project Structure

```text
multi_agent_workflow/
├── app/
│   ├── main.py              # FastAPI endpoints (/health, /traces, /webhook/github)
│   ├── config.py            # Pydantic settings (.env configuration)
│   ├── models.py            # Structured Pydantic schemas for all agent outputs & traces
│   └── security.py          # HMAC-SHA256 webhook verification & prompt-injection defense
├── agents/
│   ├── llm.py               # Google Gemini structured-output wrapper (google-genai)
│   ├── orchestrator.py      # Coordinates agents, budgets, and GitHub responses
│   ├── triage_agent.py      # Issue classification, priority, and TF-IDF duplicate detection
│   ├── explorer_agent.py    # Keyword/regex code search and bounded file reading
│   ├── sandbox_agent.py     # Detects and executes repository test suites
│   └── reviewer_agent.py    # Synthesizes final Markdown comment and verdict
├── tools/
│   ├── github_client.py     # Async GitHub REST API wrapper (with dry-run mode)
│   ├── repo_tools.py        # Safe git checkout, code search, and path-traversal-guarded reader
│   └── dedup_index.py       # Local TF-IDF cosine similarity duplicate detector
├── sandbox/
│   ├── runner.py            # Subprocess sandbox (stripped env + timeout) & Docker runner
│   └── Dockerfile.sandbox   # Optional containerized sandbox image (--network=none)
├── observability/
│   └── tracer.py            # In-memory & JSONL workflow trace logger
├── tests/
│   ├── test_webhook.py      # Webhook signature, 202 response, and idempotency tests
│   └── test_agents.py       # Prompt injection, dedup, and end-to-end PR sandbox tests
├── imp_resources/           # Local venv, pip cache, cloned repos, and traces (gitignored)
├── pyproject.toml
└── .env.example
```

---

## Setup & Running Locally

### 1. Environment Configuration
Copy `.env.example` to `.env` and add your keys:
```powershell
Copy-Item .env.example .env
```
- `GEMINI_API_KEY`: Your Google AI Studio key.
- `GITHUB_WEBHOOK_SECRET`: Any secret string used to sign GitHub webhooks.
- `GITHUB_TOKEN`: GitHub PAT (only needed when `POST_TO_GITHUB=true` or cloning private repos).
- `POST_TO_GITHUB=false`: Keeps the bot in safe **dry-run mode** while developing locally.

### 2. Run the Automated Tests
All packages are installed inside `imp_resources\.venv`:
```powershell
imp_resources\.venv\Scripts\python.exe -m pytest -v
```

### 3. Start the FastAPI Server
```powershell
imp_resources\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
- Health check: `http://127.0.0.1:8000/health`
- Recent agent traces: `http://127.0.0.1:8000/traces`

### 4. Test Locally With the Webhook Simulator
In a second PowerShell terminal (while the server is running):
```powershell
imp_resources\.venv\Scripts\python.exe scripts/simulate_webhook.py --kind issue
imp_resources\.venv\Scripts\python.exe scripts/simulate_webhook.py --kind pr
imp_resources\.venv\Scripts\python.exe scripts/simulate_webhook.py --kind verify
```
This signs a realistic GitHub payload with your `GITHUB_WEBHOOK_SECRET`, sends it to `/webhook/github`, and prints the resulting multi-agent trace from `/traces`.

### 5. Run the Evaluation Benchmark
Run the 10-case benchmark suite (`evals/dataset.json`) in offline baseline mode or live Gemini mode:
```powershell
# Offline heuristic baseline (no API key required)
imp_resources\.venv\Scripts\python.exe evals\run_eval.py

# Live Gemini evaluation (uses GEMINI_API_KEY from .env)
imp_resources\.venv\Scripts\python.exe evals\run_eval.py --live
```

| Mode | Issue Category Accuracy | Duplicate Recall | Sandbox Regression Catch | Avg Latency |
| :--- | :--- | :--- | :--- | :--- |
| Offline Baseline | 4/8 | 1/1 | 2/2 | ~158 ms |
| Live Gemini (`gemini-3.5-flash-lite`) | 8/8 | 1/1 | 2/2 | ~5,216 ms |

---

## Security & Engineering Guardrails
- **Webhook Verification:** Constant-time `X-Hub-Signature-256` HMAC-SHA256 verification and `X-GitHub-Delivery` idempotency.
- **Prompt Injection Mitigation:** Untrusted issue/PR text is stripped of control tags and wrapped in `<untrusted_github_content>` delimiters.
- **Isolated Test Execution:** `SubprocessSandbox` copies the repo to a temporary directory, strips secret env vars (`GEMINI_API_KEY`, `GITHUB_TOKEN`), and enforces a strict timeout. `Dockerfile.sandbox` is also included for `--network=none` container deployments.
- **Human-in-the-Loop:** Never auto-merges or auto-closes PRs/issues; supports `/triage` and `/verify` slash commands.

---

## Build Progress
- [x] **Phase 1:** Core FastAPI webhook server, HMAC + idempotency, 4-agent pipeline (`google-genai`), TF-IDF dedup, subprocess sandbox, trace logging, and `pytest` suite.
- [x] **Phase 2:** Local signed webhook simulator (`scripts/simulate_webhook.py`) + slash-command (`/triage`, `/verify`) tests.
- [x] **Phase 3:** Offline & live evaluation benchmark suite (`evals/dataset.json`, `evals/run_eval.py`) with accuracy and latency metrics.
