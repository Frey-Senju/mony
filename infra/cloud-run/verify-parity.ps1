<#
.SYNOPSIS
  Mony — End-to-End Smoke Test & Latency Parity Verifier (Cloud Run vs Vercel)
  Checks API health/diagnostics, security headers, Web routes, OpenGraph PNG,
  and measures warm latency across 3 samples.
.EXAMPLE
  .\infra\cloud-run\verify-parity.ps1 -ApiUrl "https://mony-api-xxx.a.run.app" -WebUrl "https://mony-web-xxx.a.run.app"
#>
param(
  [Parameter(Mandatory = $true)]
  [string]$ApiUrl,
  [Parameter(Mandatory = $true)]
  [string]$WebUrl,
  [string]$CompareVercelWebUrl = "https://mony-kappa.vercel.app",
  [string]$CompareVercelApiUrl = "https://mony-api-one.vercel.app"
)

$ErrorActionPreference = "Stop"
$ApiUrl = $ApiUrl.TrimEnd("/")
$WebUrl = $WebUrl.TrimEnd("/")
$failures = 0

function Test-Endpoint {
  param(
    [string]$Label,
    [string]$Url,
    [string]$ExpectedContentType = ""
  )
  try {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $resp = Invoke-WebRequest -Uri $Url -Method Get -TimeoutSec 25 -UseBasicParsing
    $sw.Stop()
    $ok = ($resp.StatusCode -eq 200)
    if ($ok -and $ExpectedContentType) {
      $ct = [string]$resp.Headers["Content-Type"]
      $ok = $ct.ToLower().Contains($ExpectedContentType.ToLower())
    }
    if ($ok) {
      Write-Host ("  [PASS] {0,-28} HTTP {1} ({2} ms)" -f $Label, $resp.StatusCode, $sw.ElapsedMilliseconds) -ForegroundColor Green
    } else {
      Write-Host ("  [FAIL] {0,-28} HTTP {1} CT={2}" -f $Label, $resp.StatusCode, $resp.Headers["Content-Type"]) -ForegroundColor Red
      $script:failures++
    }
    return $resp
  } catch {
    Write-Host ("  [FAIL] {0,-28} {1}" -f $Label, $_.Exception.Message) -ForegroundColor Red
    $script:failures++
    return $null
  }
}

function Measure-AvgMs {
  param([string]$Url, [int]$Runs = 3)
  $times = @()
  for ($i = 0; $i -lt $Runs; $i++) {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    try {
      $null = Invoke-WebRequest -Uri $Url -Method Get -TimeoutSec 20 -UseBasicParsing
      $sw.Stop()
      $times += $sw.ElapsedMilliseconds
    } catch {
      return -1
    }
  }
  return [math]::Round(($times | Measure-Object -Average).Average, 1)
}

Write-Host "=== [1/4] Cloud Run API Checks ($ApiUrl) ===" -ForegroundColor Cyan
$null = Test-Endpoint -Label "API /health" -Url "$ApiUrl/health" -ExpectedContentType "application/json"
$diagResp = Test-Endpoint -Label "API /health/diagnostics" -Url "$ApiUrl/health/diagnostics" -ExpectedContentType "application/json"

if ($diagResp) {
  $diag = $diagResp.Content | ConvertFrom-Json
  Write-Host "  Diagnostics channels:" -ForegroundColor Gray
  $diag.channels.PSObject.Properties | ForEach-Object {
    $color = if ($_.Value) { "Green" } else { "Yellow" }
    Write-Host ("    - {0,-32}: {1}" -f $_.Name, $_.Value) -ForegroundColor $color
  }
  foreach ($hdr in @("X-Content-Type-Options", "X-Frame-Options", "Strict-Transport-Security")) {
    $val = $diagResp.Headers[$hdr]
    if ($val) {
      Write-Host ("    [HDR] {0}: {1}" -f $hdr, $val) -ForegroundColor DarkGreen
    } else {
      Write-Host ("    [WARN] Missing security header: {0}" -f $hdr) -ForegroundColor Yellow
    }
  }
}

Write-Host "`n=== [2/4] Cloud Run Web Checks ($WebUrl) ===" -ForegroundColor Cyan
$null = Test-Endpoint -Label "Web /api/health" -Url "$WebUrl/api/health" -ExpectedContentType "application/json"
$null = Test-Endpoint -Label "Web / (Landing)" -Url "$WebUrl/" -ExpectedContentType "text/html"
$null = Test-Endpoint -Label "Web /auth/login" -Url "$WebUrl/auth/login" -ExpectedContentType "text/html"
$null = Test-Endpoint -Label "Web /privacy" -Url "$WebUrl/privacy" -ExpectedContentType "text/html"
$null = Test-Endpoint -Label "Web /terms" -Url "$WebUrl/terms" -ExpectedContentType "text/html"
$null = Test-Endpoint -Label "Web /opengraph-image" -Url "$WebUrl/opengraph-image" -ExpectedContentType "image/png"
$null = Test-Endpoint -Label "Web /robots.txt" -Url "$WebUrl/robots.txt"
$null = Test-Endpoint -Label "Web /sitemap.xml" -Url "$WebUrl/sitemap.xml"

Write-Host "`n=== [3/4] Warm Latency Comparison (3 samples avg) ===" -ForegroundColor Cyan
$crApiMs = Measure-AvgMs "$ApiUrl/health"
$vcApiMs = Measure-AvgMs "$CompareVercelApiUrl/health"
$crWebMs = Measure-AvgMs "$WebUrl/api/health"
$vcWebMs = Measure-AvgMs "$CompareVercelWebUrl/"
Write-Host ("  API /health : Cloud Run = {0} ms  |  Vercel = {1} ms" -f $crApiMs, $vcApiMs)
Write-Host ("  Web         : Cloud Run = {0} ms  |  Vercel = {1} ms" -f $crWebMs, $vcWebMs)

Write-Host "`n=== [4/4] Result ===" -ForegroundColor Cyan
if ($failures -eq 0) {
  Write-Host "ALL CHECKS PASSED! Cloud Run is ready for cutover." -ForegroundColor Green
  exit 0
} else {
  Write-Host "$failures check(s) failed. Fix before switching traffic/webhooks." -ForegroundColor Red
  exit 1
}
