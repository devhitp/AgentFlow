# AgentFlow V1.0 — Operations Runbook

## Prerequisites

- Docker Desktop installed and running
- Windows PC powered on (no sleep/hibernate)
- Ollama running (if LLM features needed)
- Cloudflare tunnel terminal open (for public access)

## Starting AgentFlow

```powershell
# 1. Ensure Docker Desktop is running
docker info

# 2. Start all services
cd D:\Coding\AgentFlow
docker compose up -d

# 3. Verify health
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/ready
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3000
```

Expected: health → `{"status":"ok"}`, ready → `{"status":"ready"}`, frontend → `200`

## Stopping AgentFlow

```powershell
# Safe stop (preserves database volume)
cd D:\Coding\AgentFlow
docker compose down
```

**Important:** `docker compose down` stops containers but preserves the `pgdata` volume. Data is safe.

To also remove volumes (⚠️ DESTROYS DATA):
```powershell
# DO NOT RUN unless you want to delete all data
docker compose down -v
```

## Restart and Recovery

### API recovery
```powershell
docker compose restart api
docker compose logs api --tail 20
curl http://127.0.0.1:8000/health
```

### Worker recovery
```powershell
docker compose restart worker
docker compose logs worker --tail 20
```

### Frontend recovery
```powershell
docker compose restart frontend
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3000
```

### PostgreSQL recovery
```powershell
docker compose restart postgres
docker compose logs postgres --tail 20
docker exec agentflow-postgres-1 pg_isready -U agentflow_user -d agentflow
```

### Docker Desktop recovery
1. Restart Docker Desktop from system tray
2. Wait for Docker engine to start
3. Run `docker compose up -d` in project directory

### Windows reboot recovery
1. Start Docker Desktop (ensure auto-start is enabled)
2. Open terminal, `cd D:\Coding\AgentFlow`
3. `docker compose up -d`
4. Verify health endpoints
5. Restart Cloudflare tunnel (see below)
6. Verify Ollama is running (if LLM features needed)

## Database Operations

### Daily backup (manual)
```powershell
powershell -ExecutionPolicy Bypass -File "D:\Coding\AgentFlow\scripts\backup\backup-agentflow.ps1"
```

### Backup verification
```powershell
# Check latest backup
Get-ChildItem C:\AgentFlowBackups\*.dump | Sort-Object LastWriteTime -Descending | Select-Object -First 1
# Verify checksum
Get-FileHash C:\AgentFlowBackups\agentflow_*.dump -Algorithm SHA256
# Verify backup integrity
& "C:\Program Files\PostgreSQL\19\bin\pg_restore.exe" --list C:\AgentFlowBackups\agentflow_*.dump | Select-Object -First 5
```

### Restore into disposable database (testing)
Use Docker's exec with the container's internal environment. The password is read from the container's own POSTGRES_PASSWORD env var — never pass it on the command line.

```powershell
# Create test DB (password resolved inside container)
docker exec agentflow-postgres-1 sh -c 'psql -U agentflow_user -d agentflow -c "CREATE DATABASE agentflow_restore_test;"'
# Copy backup into container
docker cp C:\AgentFlowBackups\agentflow_YYYYMMDD_HHMM.dump agentflow-postgres-1:/tmp/restore_test.dump
# Restore
docker exec agentflow-postgres-1 sh -c 'pg_restore -U agentflow_user -d agentflow_restore_test /tmp/restore_test.dump'
# Verify
docker exec agentflow-postgres-1 sh -c 'psql -U agentflow_user -d agentflow_restore_test -c "SELECT version_num FROM alembic_version;"'
# Cleanup
docker exec agentflow-postgres-1 sh -c 'psql -U agentflow_user -d agentflow -c "DROP DATABASE agentflow_restore_test;"'
docker exec agentflow-postgres-1 rm -f /tmp/restore_test.dump
```

**Note:** The container's `POSTGRES_PASSWORD` environment variable is set at container creation from `.env`. Commands run via `docker exec` inherit this environment. Never use `PGPASSWORD=...` on the command line as it exposes credentials in shell history and process listings.
```

### Production restore precautions
⚠️ **NEVER restore directly into the production database without explicit approval.**
1. Create a fresh backup first
2. Test restore in disposable database
3. Verify Alembic revision matches
4. Only restore to production if verified and approved

### Backup retention policy
- Keep latest 14 successful daily backups
- Never delete if newest backup failed
- Backups stored in `C:\AgentFlowBackups\` (outside Git repo and Docker volumes)

## Cloudflare Tunnel

### Start a new protected Quick Tunnel
```powershell
# Download cloudflared if not installed
# https://github.com/cloudflare/cloudflared/releases/latest
# Run in foreground with email restriction
cloudflared tunnel --url http://127.0.0.1:3000 --allowed-mail YOUR_EMAIL@example.com
```

### Important tunnel notes
- The current hostname (hardcover-consumers-honey-displayed.trycloudflare.com) is **temporary**
- Closing the tunnel terminal disconnects public access
- Tunnel URLs change after recreation
- Only frontend (port 3000) is exposed — never API (8000) or PostgreSQL (5432)
- Cloudflare Access OTP protects the tunnel with email verification

### Obtain replacement URL after tunnel termination
1. Run the cloudflared command above
2. Note the new `*.trycloudflare.com` URL from output
3. Share the new URL with users

## Security Operations

### Registration
- Registration is **disabled** in production (AGENTFLOW_ALLOW_REGISTRATION=false)
- Admin provisioning via CLI: `python -m app.cli.bootstrap_admin --email admin@example.com` (interactive password prompt, requires AGENTFLOW_ALLOW_REGISTRATION=false)

### JWT revocation
- Per-token revocation via jti blocklist
- Per-user revocation via sentinel with issuance cutoff
- RevokedToken table tracks both

### CSRF protection
- HMAC-SHA256 double-submit cookie pattern
- Frontend middleware generates and validates CSRF tokens
- Backend validates X-CSRF-Token header against cookie

### PostgreSQL network isolation
- Docker PostgreSQL: internal Docker network only (port 5432 not host-mapped)
- Native PostgreSQL 19: bound to 127.0.0.1 and ::1 only
- No external PostgreSQL access

### API documentation
- Disabled in production (docs_url, redoc_url, openapi_url all None)
- /docs, /redoc, /openapi.json return 404

### Cloudflare OTP protection
- One-Time PIN via Cloudflare Access
- Only approved email addresses receive OTP
- Unauthorized emails are denied

### Local vs public access
- Local: http://127.0.0.1:3000 (frontend), http://127.0.0.1:8000 (API)
- Public: https://*.trycloudflare.com (frontend only, behind Cloudflare Access)

## Troubleshooting

### Frontend not loading
```powershell
docker compose logs frontend --tail 30
docker compose restart frontend
```

### Backend unhealthy
```powershell
docker compose logs api --tail 30
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/ready
```

### Database connection errors
```powershell
docker compose logs postgres --tail 20
docker exec agentflow-postgres-1 pg_isready -U agentflow_user -d agentflow
```

### Worker not processing jobs
```powershell
docker compose logs worker --tail 30
docker compose restart worker
```

### Ollama not responding
```powershell
curl http://127.0.0.1:11434/api/tags
# If not running, start Ollama application
```

### Tunnel not working
```powershell
# Check if tunnel process is running
# Restart tunnel (will get new URL)
cloudflared tunnel --url http://127.0.0.1:3000 --allowed-mail YOUR_EMAIL@example.com
```

### Disk space issues
```powershell
# Check free space
(Get-CimInstance Win32_LogicalDisk -Filter 'DeviceID="C:"').FreeSpace / 1GB
# Clean old Docker images
docker system prune -f
```

## Scheduled Task Setup (requires Administrator — NOT YET ACTIVE)

**Status:** The scheduled task has NOT been created. It requires Administrator privileges.
Run in an elevated PowerShell to create it:
```powershell
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-ExecutionPolicy Bypass -NoProfile -File "D:\Coding\AgentFlow\scripts\backup\backup-agentflow.ps1"'
$trigger = New-ScheduledTaskTrigger -Daily -At 2:00AM
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopOnIdleEnd -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName 'AgentFlow-DailyBackup' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'AgentFlow daily PostgreSQL backup' -Force
```

Verify:
```powershell
Get-ScheduledTask -TaskName 'AgentFlow-DailyBackup' | Select-Object TaskName, State
```
