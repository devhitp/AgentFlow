# Contributing to AgentFlow

Thank you for your interest in contributing. AgentFlow is a local-first AI agent management and orchestration platform built with FastAPI, LangGraph, Next.js 16, and PostgreSQL + pgvector.

## Getting Started

1. Fork the repository and clone your fork:
   ```bash
   git clone https://github.com/<your-username>/AgentFlow.git
   cd AgentFlow
   ```
2. Create a feature branch:
   ```bash
   git checkout -b feat/short-description
   ```
3. Follow the development setup in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and the README.

## Development Setup

- Backend: Python 3.11+, PostgreSQL 17 + pgvector (or SQLite for tests), Ollama.
- Frontend: Node.js 22+.
- Copy `.env.example` to `.env` and populate real secrets locally.

## Testing Requirements

Run all checks before submitting a PR:

```powershell
# Backend
Set-Location backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\python.exe -m pytest -v -m "not postgres"

# Frontend
Set-Location frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## Code Quality

- Keep changes focused and minimal.
- Preserve existing security guarantees (owner-scoped reads, RBAC, HttpOnly cookies, fail-closed config).
- Add regression tests for bug fixes.
- Use conventional commit messages (e.g., `feat:`, `fix:`, `chore:`).
- Do not introduce `eval`/`exec`, unsafe regex, or auto-downloading of LLM models.

## Pull Requests

- Target the `master` branch.
- Provide a clear description of changes and motivation.
- Include test results and any limitations.
- Ensure CI passes before requesting review.
