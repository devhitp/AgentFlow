# AgentFlow Database Backup Script
# Backs up Docker PostgreSQL (agentflow-postgres-1) to C:\AgentFlowBackups
# Usage: powershell -ExecutionPolicy Bypass -File backup-agentflow.ps1

param(
    [string]$BackupDir = "C:\AgentFlowBackups",
    [int]$RetentionDays = 14
)

$ErrorActionPreference = "Stop"
$timestamp = Get-Date -Format "yyyyMMdd_HHmm"
$backupFile = Join-Path $BackupDir "agentflow_${timestamp}.dump"
$checksumFile = "$backupFile.sha256"
$logFile = Join-Path $BackupDir "backup.log"
$containerName = "agentflow-postgres-1"
$dbUser = "agentflow_user"
$dbName = "agentflow"

function Write-Log {
    param([string]$Message)
    $entry = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $Message"
    Add-Content -Path $logFile -Value $entry
    Write-Host $entry
}

# Ensure backup directory exists
if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

Write-Log "START backup to $backupFile"

try {
    # Run pg_dump inside Docker container (use sh -c to avoid Git Bash path translation)
    docker exec $containerName sh -c "pg_dump -U $dbUser -d $dbName -Fc -f /tmp/agentflow_backup.dump" 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }

    # Copy dump out of container
    docker cp "${containerName}:/tmp/agentflow_backup.dump" $backupFile 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "docker cp failed with exit code $LASTEXITCODE" }

    # Clean up temp file in container
    docker exec $containerName rm -f /tmp/agentflow_backup.dump 2>&1 | Out-Null

    # Verify backup with local pg_restore --list
    $listOutput = & "C:\Program Files\PostgreSQL\19\bin\pg_restore.exe" --list $backupFile 2>&1
    if ($LASTEXITCODE -ne 0) { throw "pg_restore --list verification failed: $listOutput" }
    if (-not ($listOutput -match "Archive created")) { throw "Invalid backup format" }

    # Verify file is non-empty
    if (-not (Test-Path $backupFile)) { throw "Backup file not created" }
    $fileSize = (Get-Item $backupFile).Length
    if ($fileSize -lt 1000) { throw "Backup file too small ($fileSize bytes)" }

    # Generate SHA-256 checksum
    $hash = (Get-FileHash $backupFile -Algorithm SHA256).Hash
    "$hash  $([System.IO.Path]::GetFileName($backupFile))" | Set-Content $checksumFile

    Write-Log "SUCCESS: Backup created ($fileSize bytes), SHA-256: $hash"

    # Retention: keep latest 14 successful backups, only if new backup succeeded
    $backups = Get-ChildItem -Path $BackupDir -Filter "agentflow_*.dump" | Sort-Object LastWriteTime -Descending
    if ($backups.Count -gt $RetentionDays) {
        $toDelete = $backups | Select-Object -Skip $RetentionDays
        foreach ($old in $toDelete) {
            $oldChecksum = "$($old.FullName).sha256"
            Remove-Item $old.FullName -Force
            if (Test-Path $oldChecksum) { Remove-Item $oldChecksum -Force }
            Write-Log "RETENTION: Deleted old backup $($old.Name)"
        }
    }

    Write-Log "END backup"
    exit 0
} catch {
    Write-Log "FAILED: $($_.Exception.Message)"
    # Clean up partial backup
    if (Test-Path $backupFile) { Remove-Item $backupFile -Force }
    if (Test-Path $checksumFile) { Remove-Item $checksumFile -Force }
    Write-Log "END backup (failed)"
    exit 1
}