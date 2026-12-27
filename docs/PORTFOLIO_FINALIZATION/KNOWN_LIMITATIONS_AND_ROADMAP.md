# AgentFlow — Known Limitations and Roadmap

## Current V1.0 Limitations

### 1. In-Memory Rate Limiting (Per-Process)
- **Current**: Fixed-window counter in process memory (10,000 keys max)
- **Impact**: Not shared across multiple API instances
- **Mitigation**: Single-instance deployment topology documented
- **V1.1**: Redis-based distributed rate limiting

### 2. Progressive Login Lockout Not Implemented
- **Current**: Fixed-window rate limiter provides basic protection
- **Impact**: No escalating lockout after repeated failures
- **Mitigation**: Rate limiter caps attempts per window
- **V1.1**: Progressive lockout with exponential backoff

### 3. No Idle/Sliding Session Timeout
- **Current**: JWT expiry provides bounded token lifetime (30 min default)
- **Impact**: No automatic session invalidation on inactivity
- **Mitigation**: Short token lifetime limits exposure window
- **V1.1**: Sliding session with activity-based refresh

### 4. No PostgreSQL Row-Level Security (RLS)
- **Current**: Application-level owner scoping + composite owner-scoped FKs
- **Impact**: DB-level tenant isolation not enforced
- **Mitigation**: All queries filtered by owner_id; composite FKs at DB layer
- **Long-term**: PostgreSQL RLS policies for defense-in-depth

### 5. No Refresh-Token Rotation
- **Current**: Short-lived access tokens only (30 min default)
- **Impact**: No long-lived session without re-authentication
- **Mitigation**: Bounded token lifetime reduces risk
- **Long-term**: Refresh token with rotation and family tracking

### 6. JWT Revocation Sentinel Concurrency
- **Current**: Per-user sentinel with issuance cutoff; fail-closed on store errors
- **Impact**: Same-second edge case between token issuance and revocation
- **Mitigation**: Fail-closed behavior (deny on ambiguity)
- **V1.1**: Improved timestamp precision and concurrency handling

### 7. Worker Healthcheck Limited
- **Current**: Docker checks PID 1 liveness only
- **Impact**: Worker may report healthy while unable to process jobs
- **Mitigation**: Process-level liveness is basic but functional
- **V1.1**: Genuine readiness check with DB connectivity verification

### 8. Cloudflare Quick Tunnel (Temporary)
- **Current**: Quick Tunnel for temporary public demonstrations
- **Impact**: URL changes on restart; not suitable for production
- **Mitigation**: Documented as temporary in all materials
- **Long-term**: Named tunnel with custom domain (requires domain purchase)

### 9. Single-Machine Deployment
- **Current**: All services on one machine
- **Impact**: No horizontal scaling or high availability
- **Mitigation**: Sufficient for development and small-scale use
- **Long-term**: Multi-instance deployment with load balancing

### 10. Automated Backup Scheduling Inactive
- **Current**: Backup script exists but no scheduled task configured
- **Impact**: Backups must be run manually
- **Mitigation**: Script is tested and verified; manual execution documented
- **V1.1**: Windows Task Scheduler registration (requires Administrator)

## V1.1 Improvements

1. Redis-based distributed rate limiting
2. Stronger worker readiness healthcheck
3. Progressive login lockout
4. Sliding session management
5. Improved JWT revocation concurrency
6. Automated backup scheduling
7. Enhanced observability (distributed tracing)

## Long-Term Production Roadmap

1. PostgreSQL Row-Level Security (RLS)
2. Refresh-token rotation with family tracking
3. Multi-instance deployment architecture
4. Distributed worker pool
5. Advanced observability (OpenTelemetry)
6. Production-grade deployment (Kubernetes or similar)
7. Multi-region support
```