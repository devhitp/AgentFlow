# AgentFlow — Security Architecture

## Overview

AgentFlow implements defense-in-depth security across authentication, authorization, tenant isolation, prompt injection prevention, and audit logging.

## Security Architecture Diagram

```mermaid
graph TB
    subgraph "Authentication Layer"
        Login[Login Endpoint<br/>Argon2id verify]
        JWT[JWT HS256<br/>jti, iss, exp, iat, sub, type, aud]
        Revoke[Revocation Store<br/>Per-token + per-user sentinel]
        CSRF[CSRF Protection<br/>HMAC-SHA256 double-submit]
    end

    subgraph "Authorization Layer"
        RBAC[RBAC<br/>owner, admin, developer, viewer]
        Tenant[Uniform 404<br/>Cross-user reads]
        LastOwner[Last-Owner Protection<br/>FOR UPDATE lock]
    end

    subgraph "Application Layer"
        RateLimit[Fixed-Window Rate Limiter<br/>10K keys, TTL pruning]
        Config[Fail-Closed Config<br/>No * CORS, no placeholder JWT]
        Headers[Security Headers<br/>CSP, HSTS, etc.]
        Docs[API Docs Disabled<br/>in production]
    end

    subgraph "Data Layer"
        CompositeFK[Composite Owner-Scoped FKs<br/>workflow_executions, workflow_steps, agent_executions]
        AuditTrigger[Append-Only Audit Trigger<br/>UPDATE/DELETE rejected]
        OwnerScope[Owner-Scoped Queries<br/>All reads filtered by owner_id]
    end

    subgraph "AI Safety Layer"
        PromptDelim[UNTRUSTED REFERENCE DATA<br/>delimiters]
        XMLEscape[XML Breakout Escaping<br/>Judge output]
        NoEval[No eval/exec<br/>Deterministic template parser]
        BoundedRegex[Bounded Regex Only]
    end

    Login --> JWT
    JWT --> Revoke
    Revoke -->|Revoked| Reject[401 Unauthorized]
    CSRF -->|Invalid| Reject
    RBAC --> Tenant
    Tenant --> LastOwner
    RateLimit -->|Exceeded| Reject429[429 Too Many Requests]
    Config -->|Invalid| FailStart[Startup Failure]
    CompositeFK --> OwnerScope
    AuditTrigger -->|Mutation| RejectDB[DB Exception]
    PromptDelim --> XMLEscape
    XMLEscape --> NoEval
```

## Security Controls

### Authentication
- **Password hashing**: Argon2id (memory-hard, side-channel resistant)
- **Password complexity**: 8-128 chars, mixed case, digit, special character
- **JWT tokens**: HS256 with jti (unique ID), iss, exp, iat, sub, type, aud claims
- **Token revocation**: Per-token (jti) + per-user sentinel with issuance cutoff
- **Fail-closed**: Revocation store errors reject access (never grant on failure)
- **Session cookie**: HttpOnly, SameSite lax, secure in production

### CSRF Protection
- HMAC-SHA256 double-submit cookie pattern
- Fail-closed secret validation (minimum 32 characters)
- Cookie always rotated on login

### Authorization (RBAC)
- Roles: owner, admin, developer, viewer
- Owner-scoped data access (all queries filtered by owner_id)
- Uniform 404 for cross-user reads (no information leakage)
- Last-owner protection (cannot remove/demote sole owner)
- FOR UPDATE row locking on organization mutations

### Tenant Isolation
- Composite owner-scoped foreign keys at DB level
- Application-level owner filtering on all reads
- Audit log organization_id nullification on org deletion (trigger-protected)

### Rate Limiting
- Fixed-window counter per (scope, identifier)
- Bounded memory (10,000 keys max)
- TTL pruning of expired entries
- Oldest-entry eviction on capacity
- Per-process (single-instance topology)

### Production Configuration (Fail-Closed)
- `AGENTFLOW_DEBUG=false` required
- Explicit `AGENTFLOW_CORS_ORIGINS` (no `*`)
- `AGENTFLOW_JWT_SECRET_KEY` minimum 32 characters
- Placeholder markers rejected
- API docs disabled (`docs_url=None` in production)
- Structured JSON logging

### AI Safety
- `UNTRUSTED REFERENCE DATA` delimiters around retrieved content
- XML breakout escaping for judge output
- No eval/exec in routing DSL (deterministic template parser)
- Bounded regex only (no catastrophic backtracking)
- Prompt injection detection in user inputs

### Audit Logging
- Append-only PostgreSQL trigger (UPDATE/DELETE rejected)
- Only organization_id nullification allowed (cascade delete)
- All other columns immutable
- Sanitized metadata (no credentials/prompts)

### Database Constraints
- Composite FKs: (workflow_id, owner_id) → workflows(id, owner_id)
- Unique constraints on parent tables (id, owner_id)
- Owner_id NOT NULL on workflow_steps
- CASCADE deletes with orderly nullification
```