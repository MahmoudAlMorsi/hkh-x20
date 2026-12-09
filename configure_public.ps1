$ErrorActionPreference = "Stop"
$domain = "mahmoud-almorsi.duckdns.org"

$securePin = Read-Host "Choose a private admin PIN (at least 12 characters)" -AsSecureString
$pinPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePin)
try {
    $pin = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pinPointer)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pinPointer)
}
if ($pin.Length -lt 12) { throw "The admin PIN must contain at least 12 characters." }
[Environment]::SetEnvironmentVariable("ADMIN_PIN", $pin, "User")
$env:ADMIN_PIN = $pin
$pin = $null

$secret = [Environment]::GetEnvironmentVariable("SECRET_KEY", "User")
if (-not $secret) {
    $secret = (& python -c "import secrets; print(secrets.token_hex(32))").Trim()
    if ($LASTEXITCODE -ne 0 -or $secret.Length -lt 32) { throw "Could not generate SECRET_KEY. Ensure Python is installed." }
    [Environment]::SetEnvironmentVariable("SECRET_KEY", $secret, "User")
}
$env:SECRET_KEY = $secret

$publicUrl = "https://$domain"
[Environment]::SetEnvironmentVariable("PUBLIC_BASE_URL", $publicUrl, "User")
[Environment]::SetEnvironmentVariable("TRUST_PROXY", "1", "User")
$env:PUBLIC_BASE_URL = $publicUrl
$env:TRUST_PROXY = "1"

Write-Output "Public app settings saved for this Windows user. Keep SECRET_KEY unchanged between runs."
