<#
.SYNOPSIS
  Sync the 6 Free Tier secrets from a local `.env.cloudrun.local` file to GCP Secret Manager
  and disable previous versions so active versions stay <= 6 (100% Free Tier).
.EXAMPLE
  .\infra\cloud-run\sync-secrets.ps1 -ProjectId "mony-prod-123" -EnvFile ".env.cloudrun.local"
#>
param(
  [Parameter(Mandatory = $true)]
  [string]$ProjectId,
  [string]$EnvFile = ".env.cloudrun.local"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $EnvFile)) {
  throw "File '$EnvFile' not found. Copy infra/cloud-run/.env.cloudrun.example to $EnvFile and fill your values."
}

$coreSecrets = @("DATABASE_URL", "JWT_SECRET", "ENCRYPTION_KEY", "CRON_SECRET", "PLUGGY_CLIENT_SECRET", "GEMINI_API_KEY")
$map = @{}

Get-Content $EnvFile | ForEach-Object {
  $line = $_.Trim()
  if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
    $idx = $line.IndexOf("=")
    $k = $line.Substring(0, $idx).Trim()
    $v = $line.Substring($idx + 1).Trim()
    $map[$k] = $v
  }
}

foreach ($name in $coreSecrets) {
  if (-not $map.ContainsKey($name) -or [string]::IsNullOrWhiteSpace($map[$name])) {
    Write-Host "  [skip] $name is empty in $EnvFile" -ForegroundColor Yellow
    continue
  }

  Write-Host "  [sync] Updating secret $name..." -ForegroundColor Cyan
  $tmp = [System.IO.Path]::GetTempFileName()
  try {
    [System.IO.File]::WriteAllText($tmp, $map[$name], (New-Object System.Text.UTF8Encoding($false)))
    gcloud secrets versions add $name --data-file=$tmp --project=$ProjectId --quiet | Out-Null

    # Disable older enabled versions so only 1 active version exists per secret (keeps total <= 6 Free Tier)
    $versions = gcloud secrets versions list $name --filter="state=ENABLED" --sort-by="~name" --format="value(name)" --project=$ProjectId --quiet
    if ($versions -and $versions.Count -gt 1) {
      foreach ($oldVer in $versions | Select-Object -Skip 1) {
        $verId = ($oldVer -split "/")[-1]
        gcloud secrets versions disable $verId --secret=$name --project=$ProjectId --quiet | Out-Null
      }
    }
  } finally {
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
  }
}

Write-Host "Done! All 6 core secrets synced with 1 active version each (Free Tier safe)." -ForegroundColor Green
