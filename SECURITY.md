# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.0.x   | :white_check_mark: |
| < 1.0   | :x:                |

## Reporting a Vulnerability

AgentFlow is developed by Hitesh Pareek. If you believe you have found a security vulnerability, please report it responsibly by opening a private security advisory on GitHub or contacting the repository owner through GitHub's contact mechanisms.

Please include:
- A clear description of the vulnerability and its impact.
- Steps to reproduce (repositories, endpoints, versions).
- Any proposed fix or mitigation, if you have one.

Do not post vulnerability details in public issues, pull requests, or comments until they have been reviewed and addressed.

## Security Baseline

AgentFlow V1.0 enforces the following security controls by default:

- **HttpOnly session cookies** (`agentflow_session`) — tokens never stored in browser `localStorage`/`sessionStorage`.
- **Signed CSRF tokens** (`agentflow_csrf`) validated on all state-changing BFF requests via HMAC-SHA256 (`CSRF_SECRET`, minimum 32 characters).
- **SameSite=lax session cookie** (`Secure` in production).
- **Fail-closed production config**: `AGENTFLOW_DEBUG=false`, explicit `AGENTFLOW_CORS_ORIGINS` (no `*`), non-placeholder `AGENTFLOW_JWT_SECRET_KEY` (>= 32 chars).
- **RBAC** with `owner`/`admin`/`developer`/`viewer` roles and last-owner protection.
- **Owner-scoped reads** returning uniform `404` for cross-user access.
- **Structured JSON logs** with `X-Request-ID` correlation; credentials, prompts, and URLs redacted from logs.
- **No `eval`/`exec`**; bounded regex only; deterministic template routing DSL.

## Local Development Safety

- Never commit `.env` or `.env.local` — they contain real secrets and are gitignored.
- `.env.example` provides safe placeholder values only; populate real secrets locally before running.
- Do not run `docker compose up -d --build` without explicit authorization.
- Ollama models are **never** auto-downloaded; install `phi3:mini` and `nomic-embed-text` manually.
