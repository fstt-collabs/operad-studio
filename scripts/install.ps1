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
    [switch]$Repair,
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
    $originalMirror = $env:UV_PYTHON_INSTALL_MIRROR
    $originalRetries = $env:UV_HTTP_RETRIES
    $originalTimeout = $env:UV_HTTP_TIMEOUT
    $mirrorRoot = $null
    $mirrorFiles = [Collections.Generic.List[string]]::new()
    $mirrorDirs = [Collections.Generic.List[string]]::new()

    function Save-PythonArchive([string]$VersionSpec) {
        # Let uv select the version and architecture. Download the complete
        # archive with a different HTTP client before asking uv to unpack it.
        $catalog = & $uv python list $VersionSpec --only-downloads --show-urls --output-format json
        if ($LASTEXITCODE -ne 0) { throw "could not find a download for Python $VersionSpec" }
        $entry = @($catalog | ConvertFrom-Json) | Select-Object -First 1
        $releasePattern = '^https://(?:releases\.astral\.sh/github|github\.com/(?:astral-sh|indygreg))/python-build-standalone/releases/download/([0-9]+)/([^/?#]+)$'
        if (-not $entry.url -or $entry.url -notmatch $releasePattern) {
            throw "no supported download for Python $VersionSpec"
        }
        $tag = $Matches[1]
        $filename = [Uri]::UnescapeDataString($Matches[2])
        if ($filename -notmatch '^[a-zA-Z0-9_.+-]+\.tar\.gz$') { throw 'invalid Python archive name' }
        $folder = Join-Path $mirrorRoot $tag
        $destination = Join-Path $folder $filename
        if ($mirrorFiles.Contains($destination) -and [IO.File]::Exists($destination)) { return }
        if (-not $mirrorDirs.Contains($folder)) {
            $null = [IO.Directory]::CreateDirectory($folder)
            $mirrorDirs.Add($folder)
        }
        $mirrorFiles.Add($destination)

        [Console]::Error.WriteLine("Retrying Python $VersionSpec as a complete archive download")
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $base = $entry.url.Substring(0, $entry.url.LastIndexOf('/'))
        $checksums = (Invoke-WebRequest -UseBasicParsing -Uri "$base/SHA256SUMS" -TimeoutSec 120).Content
        if ($checksums -is [byte[]]) { $checksums = [Text.Encoding]::ASCII.GetString($checksums) }
        $line = $checksums -split '\r?\n' | Where-Object {
            $_ -match ('^[a-f0-9]{64}\s+\*?' + [regex]::Escape($filename) + '$')
        } | Select-Object -First 1
        if (-not $line) { throw "no checksum for $filename" }
        $expected = ($line -split '\s+')[0]
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            try {
                Invoke-WebRequest -UseBasicParsing -Uri $entry.url -TimeoutSec 180 -OutFile $destination
                if ((Get-FileHash -LiteralPath $destination).Hash -ne $expected) {
                    throw 'Python archive checksum mismatch'
                }
                return
            } catch {
                if ($attempt -eq 3) { throw }
            }
        }
    }

    try {
        if (-not $originalRetries) { $env:UV_HTTP_RETRIES = '5' }
        if (-not ($originalTimeout -or $env:UV_REQUEST_TIMEOUT -or $env:HTTP_TIMEOUT)) {
            $env:UV_HTTP_TIMEOUT = '60'
        }
        if ($payload.StartsWith('@') -and $PSScriptRoot) {
            $candidate = Split-Path -Parent $PSScriptRoot
            $worker = Join-Path $candidate 'apps/api/src/operad_studio/installer.py'
            if (Test-Path -LiteralPath $worker -PathType Leaf) { $checkout = $candidate }
        }
        $options = @()
        foreach ($entry in @(
            @{Flag='--source'; Set=$Source}, @{Flag='--release'; Set=$Release},
            @{Flag='--skip-web'; Set=$SkipWeb}, @{Flag='--skip-migrate'; Set=$SkipMigrate},
            @{Flag='--repair'; Set=$Repair}, @{Flag='--reset'; Set=$Reset}, @{Flag='--backup'; Set=$Backup},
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
        $canRetryPython = -not ($originalMirror -or $env:UV_ASTRAL_MIRROR_URL -or
            $env:UV_PYTHON_DOWNLOADS_JSON_URL -or $env:UV_OFFLINE -eq '1' -or
            $env:UV_PYTHON_DOWNLOADS -eq 'never')
        if ($canRetryPython) {
            $mirrorRoot = Join-Path ([IO.Path]::GetTempPath()) "operad-python-$([guid]::NewGuid())"
        }
        if (-not $python) {
            & $uv python install --no-bin --no-registry 3.14 | Out-Host
            if ($LASTEXITCODE -ne 0 -and $canRetryPython) {
                Save-PythonArchive '3.14'
                $env:UV_PYTHON_INSTALL_MIRROR = ([Uri]::new($mirrorRoot)).AbsoluteUri
                & $uv python install --no-bin --no-registry 3.14 | Out-Host
            }
            if ($LASTEXITCODE -ne 0) { throw 'could not install Python' }
            $python = & $uv python find --no-project --managed-python 3.14
            if ($LASTEXITCODE -ne 0) { throw 'could not locate Python' }
        }
        $options += "--uv=$uv"
        if ($downloadedUv) { $options += '--save-uv' }
        if ($checkout) {
            $entryPoint = @($worker)
        } else {
            $code = "import base64,zlib; INSTALLER_SOURCE=zlib.decompress(base64.b64decode('$payload')).decode(); exec(compile(INSTALLER_SOURCE,'operad-installer.py','exec'))"
            $entryPoint = @('-c', $code)
        }
        & $python -I @entryPoint @options | Out-Host
        # Status 4 is reserved for failure before the installer creates its venv.
        if ($LASTEXITCODE -eq 4 -and $canRetryPython) {
            $runtimeVersion = if ($env:OPERAD_STUDIO_PYTHON) { $env:OPERAD_STUDIO_PYTHON } else { '3.14' }
            Save-PythonArchive $runtimeVersion
            $env:UV_PYTHON_INSTALL_MIRROR = ([Uri]::new($mirrorRoot)).AbsoluteUri
            & $python -I @entryPoint @options | Out-Host
        }
        return $LASTEXITCODE
    } catch {
        [Console]::Error.WriteLine("error: $($_.Exception.Message)")
        return 1
    } finally {
        $env:UV_PYTHON_INSTALL_MIRROR = $originalMirror
        $env:UV_HTTP_RETRIES = $originalRetries
        $env:UV_HTTP_TIMEOUT = $originalTimeout
        [Net.ServicePointManager]::SecurityProtocol = $tls
        if ($uvStream) { $uvStream.Dispose() }
        if ($archive) { [IO.File]::Delete($archive) }
        if ($downloadedUv) { [IO.File]::Delete($downloadedUv) }
        foreach ($path in $mirrorFiles) { [IO.File]::Delete($path) }
        foreach ($path in $mirrorDirs) { [IO.Directory]::Delete($path) }
        if ($mirrorRoot -and [IO.Directory]::Exists($mirrorRoot)) { [IO.Directory]::Delete($mirrorRoot) }
    }
}
if ($PSCommandPath) { exit $status }
