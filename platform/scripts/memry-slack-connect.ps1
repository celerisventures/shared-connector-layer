# Start Slack OAuth as the Memry product (same calls Memry Sources "Connect" will make).
# Usage (PowerShell):
#   $env:CONNECTOR_SERVICE_URL = "http://127.0.0.1:5100"   # or Memry's value
#   $env:MEMRY_PRODUCT_SECRET  = "<secret from Memry env>" # or CONNECTOR_PRODUCT_SECRET
#   .\scripts\memry-slack-connect.ps1
#
# Optional:
#   $env:MEMRY_RETURN_URL = "http://localhost:5174/connected"
#   $env:MEMRY_REFERENCE  = "memry-tenant-demo-1"

$ErrorActionPreference = "Stop"

$base = ($env:CONNECTOR_SERVICE_URL -replace "/+$", "")
if (-not $base) { $base = "http://127.0.0.1:5100" }

$secret = $env:MEMRY_PRODUCT_SECRET
if (-not $secret) { $secret = $env:CONNECTOR_PRODUCT_SECRET }
if (-not $secret) {
  Write-Error "Set MEMRY_PRODUCT_SECRET or CONNECTOR_PRODUCT_SECRET (Memry's product Bearer secret)."
}

$returnUrl = $env:MEMRY_RETURN_URL
if (-not $returnUrl) { $returnUrl = "http://localhost:5174/connected" }

$reference = $env:MEMRY_REFERENCE
if (-not $reference) { $reference = "memry-tenant-demo-1" }

Write-Host "Service:  $base"
Write-Host "Return:   $returnUrl"
Write-Host "Reference:$reference"

$body = @{
  connector = "slack"
  returnUrl = $returnUrl
  reference = $reference
} | ConvertTo-Json

$res = Invoke-RestMethod -Method Post -Uri "$base/v1/connections/session" `
  -Headers @{ Authorization = "Bearer $secret"; Accept = "application/json" } `
  -ContentType "application/json" `
  -Body $body

if (-not $res.ok) {
  Write-Error ($res | ConvertTo-Json -Depth 6)
}

$connectUrl = $res.data.connectUrl
if (-not $connectUrl) { Write-Error "No connectUrl in reply: $($res | ConvertTo-Json -Depth 6)" }

Write-Host ""
Write-Host "Open this URL, approve Slack, then you should land on the return URL with connectionId:"
Write-Host $connectUrl
Write-Host ""

Start-Process $connectUrl
