#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$Source,
    [switch]$Release,
    [string]$Version,
    [string]$Wheel,
    [Alias('Home')][string]$AppHome,
    [string]$BinDir,
    [switch]$SkipWeb,
    [switch]$SkipMigrate,
    [switch]$Reset,
    [switch]$Backup,
    [switch]$NonInteractive,
    [switch]$Force,
    [switch]$SkipChecksum,
    [switch]$NoPath
)

# Run in a child scope: `irm ... | iex` must leave the caller's session open.
$status = & {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $payload = '@INSTALLER_PAYLOAD@'
    $checkout = $null
    $archive = $null
    $downloadedUv = $null
    $uvStream = $null
    $tls = [Net.ServicePointManager]::SecurityProtocol
    try {
        if ($payload.StartsWith('@') -and $PSScriptRoot) {
            $candidate = Split-Path -Parent $PSScriptRoot
            $worker = Join-Path $candidate 'apps/api/src/operad_studio/installer.py'
            if (Test-Path -LiteralPath $worker -PathType Leaf) { $checkout = $candidate }
        }
        $options = @()
        foreach ($entry in @(
            @{Flag='--source'; Set=$Source}, @{Flag='--release'; Set=$Release},
            @{Flag='--skip-web'; Set=$SkipWeb}, @{Flag='--skip-migrate'; Set=$SkipMigrate},
            @{Flag='--reset'; Set=$Reset}, @{Flag='--backup'; Set=$Backup},
            @{Flag='--non-interactive'; Set=$NonInteractive}, @{Flag='--force'; Set=$Force},
            @{Flag='--skip-checksum'; Set=$SkipChecksum}, @{Flag='--no-path'; Set=$NoPath}
        )) {
            if ($entry.Set) { $options += $entry.Flag }
        }
        foreach ($entry in @(
            @{Flag='--version'; Value=$Version}, @{Flag='--wheel'; Value=$Wheel},
            @{Flag='--home'; Value=$AppHome}, @{Flag='--bin-dir'; Value=$BinDir},
            @{Flag='--checkout'; Value=$checkout}
        )) {
            if ($entry.Value) { $options += "$($entry.Flag)=$($entry.Value)" }
        }
        $uvCommand = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        $uv = if ($uvCommand) { $uvCommand.Source }
        if (-not $uv) {
            $uvVersion = if ($env:UV_VERSION) { $env:UV_VERSION } else { '0.13.6' }
            if ($uvVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'invalid UV_VERSION' }
            $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'aarch64' } else { 'x86_64' }
            $target = "$arch-pc-windows-msvc"
            $archive = [IO.Path]::GetTempFileName()
            $tempBinary = Join-Path ([IO.Path]::GetTempPath()) "operad-uv-$([guid]::NewGuid()).exe"
            $uvStream = [IO.File]::Open($tempBinary, [IO.FileMode]::CreateNew)
            $downloadedUv = $tempBinary
            [Console]::Error.WriteLine("Downloading uv $uvVersion")
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            $url = "https://github.com/astral-sh/uv/releases/download/$uvVersion/uv-$target.zip"
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
            $checksum = (Invoke-WebRequest -UseBasicParsing -Uri "$url.sha256").Content
            if ($checksum -is [byte[]]) { $checksum = [Text.Encoding]::ASCII.GetString($checksum) }
            $expected = ($checksum.Trim() -split '\s+')[0]
            if ($expected -notmatch '^[a-f0-9]{64}$' -or (Get-FileHash -LiteralPath $archive).Hash -ne $expected) {
                throw 'uv download checksum mismatch'
            }
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            $zip = [IO.Compression.ZipFile]::OpenRead($archive)
            try {
                $binary = $zip.GetEntry('uv.exe')
                if (-not $binary) { $binary = $zip.GetEntry("uv-$target/uv.exe") }
                if (-not $binary) { throw 'uv.exe is missing from the archive' }
                $inputStream = $binary.Open()
                try { $inputStream.CopyTo($uvStream) } finally { $inputStream.Dispose() }
            } finally {
                $zip.Dispose()
                $uvStream.Dispose()
            }
            $uv = $downloadedUv
        }
        $python = & {
            $ErrorActionPreference = 'Continue'
            & $uv python find --no-project --system '>=3.13' 2>$null
        }
        if (-not $python) {
            & $uv python install --no-bin --no-registry 3.14 | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'could not install Python' }
            $python = & $uv python find --no-project --managed-python 3.14
            if ($LASTEXITCODE -ne 0) { throw 'could not locate Python' }
        }
        $options += "--uv=$uv"
        if ($downloadedUv) { $options += '--save-uv' }
        if ($checkout) {
            & $python -I $worker @options | Out-Host
        } else {
            $code = "import base64,zlib; INSTALLER_SOURCE=zlib.decompress(base64.b64decode('$payload')).decode(); exec(compile(INSTALLER_SOURCE,'operad-installer.py','exec'))"
            & $python -I -c $code @options | Out-Host
        }
        return $LASTEXITCODE
    } catch {
        [Console]::Error.WriteLine("error: $($_.Exception.Message)")
        return 1
    } finally {
        [Net.ServicePointManager]::SecurityProtocol = $tls
        if ($uvStream) { $uvStream.Dispose() }
        if ($archive) { [IO.File]::Delete($archive) }
        if ($downloadedUv) { [IO.File]::Delete($downloadedUv) }
    }
}
if ($PSCommandPath) { exit $status }
