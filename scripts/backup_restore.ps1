# PowerShell Database Backup & Restore Utility for Windows Docker Desktop
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("backup", "restore")]
    [string]$Action,
    [string]$BackupFile = ".\backups\tbc_aihrms_$(Get-Date -Format 'yyyyMMdd_HHmmss').sql"
)

if ($Action -eq "backup") {
    New-Item -ItemType Directory -Force -Path ".\backups" | Out-Null
    Write-Host "Creating PostgreSQL backup at $BackupFile ..."
    docker compose exec -T postgres pg_dump -U tbc_app -d tbc_aihrms > $BackupFile
    Write-Host "Backup completed successfully: $BackupFile"
}
elseif ($Action -eq "restore") {
    if (-not (Test-Path $BackupFile)) {
        Write-Error "Backup file not found: $BackupFile"
        exit 1
    }
    Write-Host "Restoring PostgreSQL database from $BackupFile ..."
    Get-Content $BackupFile | docker compose exec -T postgres psql -U tbc_app -d tbc_aihrms
    Write-Host "Database restore completed."
}
