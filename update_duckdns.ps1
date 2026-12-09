$ErrorActionPreference = "Stop"
$domain = "mahmoud-almorsi"
$token = [Environment]::GetEnvironmentVariable("DUCKDNS_TOKEN", "User")
if (-not $token) { $token = $env:DUCKDNS_TOKEN }
if (-not $token) { throw "Set the DuckDNS token in the DUCKDNS_TOKEN user environment variable first." }

$escapedToken = [Uri]::EscapeDataString($token)
$uri = "https://www.duckdns.org/update?domains=$domain&token=$escapedToken&ip="
try {
    $result = (Invoke-RestMethod -Uri $uri -Method Get -TimeoutSec 20).ToString().Trim()
} catch {
    throw "DuckDNS update request failed. Check your internet connection and DuckDNS token."
}
if ($result -ne "OK") { throw "DuckDNS update failed. Check the domain and token in your DuckDNS account." }
Write-Output "DuckDNS address updated: $domain.duckdns.org"
