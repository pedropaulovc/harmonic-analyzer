# Prove the CI identity can only READ the build cache, from that identity's own
# token (az, signed in by azure/login over GitHub OIDC). Every call declares the
# status it must return; any mismatch fails the step. Nothing here can damage the
# cache even if the role were wrong: the write targets a probe-only name and the
# delete targets a blob that does not exist (404 if deletes were allowed).
param(
  [string]$Account = 'stswbuildcache07aba2',
  [string]$Container = 'buildcache'
)
$ErrorActionPreference = 'Stop'
$token = az account get-access-token --resource https://storage.azure.com/ --query accessToken -o tsv
if (-not $token) { throw 'no storage token for the CI identity' }
$probe = "ci-probe/$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"
$base = "https://$Account.blob.core.windows.net/$Container"
$failures = @()

function Invoke-Probe([string]$Name, [string]$Method, [string]$Uri, [int]$Expect, [string]$Body) {
  $headers = @{
    Authorization  = "Bearer $token"
    'x-ms-version' = '2021-08-06'
    'x-ms-date'    = [DateTime]::UtcNow.ToString('R')
  }
  if ($Method -eq 'PUT') { $headers['x-ms-blob-type'] = 'BlockBlob' }
  # PowerShell 7: HTTP errors come back as responses, not exceptions.
  $response = Invoke-WebRequest -Method $Method -Uri $Uri -Headers $headers -Body $Body -SkipHttpErrorCheck
  $code = [int]$response.StatusCode
  $error_code = "$($response.Headers['x-ms-error-code'])"
  $line = "{0}: {1} -> {2} {3} (expected {4})" -f $Name, $Method, $code, $error_code, $Expect
  if ($code -ne $Expect) { $script:failures += $line; Write-Output "FAIL $line" } else { Write-Output "ok   $line" }
}

Invoke-Probe 'list (read)' 'GET' "$base`?restype=container&comp=list&maxresults=1" 200
Invoke-Probe 'write' 'PUT' "$base/$probe.txt" 403 'probe'
Invoke-Probe 'delete' 'DELETE' "$base/$probe-absent.txt" 403

if ($failures.Count) {
  Write-Output "FAIL: the CI cache identity is not read-only ($($failures.Count) mismatches)"
  exit 1
}
Write-Output 'PASS: the CI cache identity reads the cache and can neither write nor delete'
