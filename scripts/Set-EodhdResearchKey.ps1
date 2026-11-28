# Run as the Windows user who runs the local AQR collector. DPAPI binds the file to that user.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:LOCALAPPDATA 'AQR Lab\research\EODHD'
$path = Join-Path $folder 'key.dpapi'
if (Test-Path -LiteralPath $path) { throw 'An EODHD key file is already installed. Preserve or move it before replacing it.' }
$secret = Read-Host 'Paste your no-card EODHD API key' -AsSecureString
try {
    if ($secret.Length -lt 8 -or $secret.Length -gt 200) { throw 'Unexpected key length.' }
    $encrypted = ConvertFrom-SecureString -SecureString $secret
    New-Item -ItemType Directory -Path $folder -Force | Out-Null
    New-Item -ItemType File -Path $path -Value $encrypted -ErrorAction Stop | Out-Null
    Write-Output 'The key is stored for this Windows user. EODHD will run with the next collector job.'
} finally {
    $secret.Dispose()
}
