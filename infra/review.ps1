# Run only on an isolated review host with a preloaded scanner database.
param([Parameter(Mandatory)][ValidateSet('dta','saas','private-worker')][string]$Profile,
      [string]$SigningThumbprint)
$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot '..\.local\release'
$manifest = Get-Content -LiteralPath (Join-Path $root "$Profile.json") -Raw | ConvertFrom-Json
if ($manifest.profile -ne $Profile -or $manifest.sha256 -notmatch '^[a-f0-9]{64}$') { throw 'Unexpected profile' }
$zip = Join-Path $root "$($manifest.sha256).zip"
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $manifest.sha256) { throw 'Archive changed' }
$scanner = Get-Command trivy -CommandType Application
$images = @()
if ($Profile -ne 'private-worker') {
    $images = @(Get-Content -LiteralPath (Join-Path $PSScriptRoot 'images.yaml') | ForEach-Object {
        if ($_ -match '^\s+image: (\S+@sha256:[0-9a-f]{64})$') { $Matches[1] }
    })
    if ($images.Count -ne 4) { throw 'Expected four pinned dependency images' }
}
$results = foreach ($image in $images) {
    $id = podman image inspect --format '{{.Id}}' $image
    if ($LASTEXITCODE -or !$id) { throw 'Missing local image' }
    & $scanner.Source image --image-src podman --offline-scan --skip-db-update --skip-java-db-update --scanners vuln --severity HIGH,CRITICAL --exit-code 1 --quiet $id
    if ($LASTEXITCODE) { throw 'Image review required' }
    $id
}
$statement = [ordered]@{ profile=$Profile; sha256=$manifest.sha256; base=$manifest.base; dirty=$manifest.dirty; images=@($results); release='HOLD' }
$path = Join-Path $root "$Profile.attestation.json"
$statement | ConvertTo-Json | Set-Content -LiteralPath $path -Encoding UTF8
if ($SigningThumbprint) {
    if ($manifest.dirty) { throw 'Use a clean release commit for signing' }
    if ($SigningThumbprint -notmatch '^[0-9a-f]{40}$') { throw 'Check signing certificate identifier' }
    $cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$SigningThumbprint"
    if (!$cert.HasPrivateKey -or $cert.NotAfter -le (Get-Date)) { throw 'Unavailable signing certificate' }
    Add-Type -AssemblyName System.Security
    $payload = [System.Security.Cryptography.Pkcs.ContentInfo]::new([IO.File]::ReadAllBytes($path))
    $message = [System.Security.Cryptography.Pkcs.SignedCms]::new($payload,$true)
    $message.ComputeSignature([System.Security.Cryptography.Pkcs.CmsSigner]::new($cert))
    $message.CheckSignature($false)
    [IO.File]::WriteAllBytes("$path.p7s",$message.Encode())
}
