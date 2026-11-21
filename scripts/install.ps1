#Requires -Version 5.1
<#
.SYNOPSIS
    Install Operad Studio on Windows.

.DESCRIPTION
    Two modes, selected automatically:

      source  - run from a checkout: create apps\api\.venv, build the UI, write
                an operad.cmd launcher
      release - run standalone (or with -Release): download a release wheel and
                install it into a self-contained app home using uv-managed Python

    The release asset with the same name is the user-facing one-liner installer.

.EXAMPLE
    irm https://github.com/fstt-collabs/operad-studio/releases/latest/download/install.ps1 | iex

.EXAMPLE
    .\scripts\install.ps1 -Force
#>
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '', Justification = 'The installer reports progress directly to the console.')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', '', Justification = 'Parameters are read by the installer functions.')]
[CmdletBinding()]
param(
    [switch]$Source,
    [switch]$Release,

    [string]$Version = $env:OPERAD_STUDIO_VERSION,

    [string]$Wheel = $env:OPERAD_STUDIO_WHEEL,

    [Alias('Home')]
    [string]$AppHome = $env:OPERAD_STUDIO_HOME,

    [string]$BinDir = $env:OPERAD_BIN_DIR,

    [switch]$SkipWeb,
    [switch]$SkipMigrate,
    [switch]$Force,
    [switch]$SkipChecksum,
    [switch]$NoPath
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$AppName = 'operad-studio'
$Repo = if ($env:OPERAD_STUDIO_REPO) { $env:OPERAD_STUDIO_REPO } else { 'fstt-collabs/operad-studio' }
$UvVersion = if ($env:UV_VERSION) { $env:UV_VERSION } else { '0.13.6' }
$PythonVersion = if ($env:OPERAD_STUDIO_PYTHON) { $env:OPERAD_STUDIO_PYTHON } else { '3.14' }

function Write-Step {
    param([string]$Message)
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Fail {
    param([string]$Message)
    throw $Message
}

function Resolve-AppPath {
    param([Parameter(Mandatory = $true)][string]$Value)

    if ($Value -eq '~') { return $HOME }
    if ($Value -like '~/*' -or $Value -like '~\*') {
        return (Join-Path $HOME $Value.Substring(2))
    }
    return $Value
}

function Invoke-Download {
    param(
        [Parameter(Mandatory = $true)][string]$Uri,
        [Parameter(Mandatory = $true)][string]$OutFile
    )

    $lastError = $null
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Write-Verbose "GET $Uri"
            Invoke-WebRequest -Uri $Uri -OutFile $OutFile -UseBasicParsing
            return
        } catch {
            $lastError = $_
            if ($attempt -lt 3) { Start-Sleep -Seconds (2 * $attempt) }
        }
    }
    throw "could not download $Uri`n$lastError"
}

function Get-RemoteText {
    param([Parameter(Mandatory = $true)][string]$Uri)

    # Download first: GitHub serves release text assets as octet-stream, and
    # Invoke-RestMethod may hand back bytes instead of a string in that case.
    $temp = Join-Path ([IO.Path]::GetTempPath()) "operad-text-$([guid]::NewGuid().ToString('N'))"
    try {
        Invoke-Download -Uri $Uri -OutFile $temp
        return (Get-Content -LiteralPath $temp -Raw)
    } finally {
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory = (Get-Location).Path
    )

    Push-Location -LiteralPath $WorkingDirectory
    try {
        $global:LASTEXITCODE = 0
        & $File @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "command failed with exit code ${LASTEXITCODE}: $File $($Arguments -join ' ')"
        }
    } finally {
        Pop-Location
    }
}

function Get-Uv {
    $command = Get-Command uv -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $local = Join-Path $AppHome 'tools\uv.exe'
    if (Test-Path -LiteralPath $local) { return $local }

    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'aarch64' } else { 'x86_64' }
    $target = "$arch-pc-windows-msvc"
    $archive = Join-Path ([IO.Path]::GetTempPath()) "uv-$UvVersion-$target.zip"
    $extract = Join-Path ([IO.Path]::GetTempPath()) "uv-$([guid]::NewGuid().ToString('N'))"

    Write-Step "Downloading uv $UvVersion for $target"
    try {
        Invoke-Download `
            -Uri "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-$target.zip" `
            -OutFile $archive
        Expand-Archive -LiteralPath $archive -DestinationPath $extract -Force
        $binary = Get-ChildItem -LiteralPath $extract -Recurse -Filter 'uv.exe' |
            Select-Object -First 1
        if (-not $binary) { Fail "the uv archive did not contain uv.exe" }

        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $local) | Out-Null
        Move-Item -LiteralPath $binary.FullName -Destination $local -Force
    } finally {
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $extract -Recurse -Force -ErrorAction SilentlyContinue
    }

    return $local
}

function Invoke-Npm {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npm) {
        $npm = Get-Command npm -ErrorAction SilentlyContinue
    }
    if (-not $npm) {
        Fail 'Node.js/npm was not found. Install Node.js 22+ or use the Docker dev environment.'
    }

    Invoke-External -File $npm.Source -Arguments $Arguments -WorkingDirectory $WorkingDirectory
}

function Initialize-AppEnvironment {
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $AppHome 'app\venv'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $AppHome 'tools\python'
    $env:UV_CACHE_DIR = Join-Path $AppHome 'cache\uv'
}

function Write-InstallMarker {
    param(
        [Parameter(Mandatory = $true)][string]$Mode,
        [string]$VersionLabel
    )

    $lines = @("mode=$Mode")
    if ($VersionLabel) { $lines += "version=$VersionLabel" }
    [IO.File]::WriteAllLines(
        (Join-Path $AppHome '.operad-studio-install'),
        $lines,
        [Text.UTF8Encoding]::new($false)
    )
}

function Write-Launcher {
    param(
        [Parameter(Mandatory = $true)][string]$Python,
        [string]$RepoRoot
    )

    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

    $cmdLines = @(
        '@echo off'
        'setlocal'
        "if not defined OPERAD_STUDIO_HOME set `"OPERAD_STUDIO_HOME=$AppHome`""
    )
    if ($RepoRoot) {
        $cmdLines += "if not defined OPERAD_STUDIO_ROOT set `"OPERAD_STUDIO_ROOT=$RepoRoot`""
    }
    $cmdLines += "`"$Python`" -m operad_studio %*"

    $cmdPath = Join-Path $BinDir 'operad.cmd'
    # Batch files are most reliable with CRLF regardless of the host newline.
    $cmd = (($cmdLines -join "`n") + "`n") -replace "\r?\n", "`r`n"
    [IO.File]::WriteAllText($cmdPath, $cmd, [Text.UTF8Encoding]::new($false))

    # Git Bash and MSYS use the POSIX launcher.
    $pythonPosix = $Python -replace '\\', '/'
    $homePosix = $AppHome -replace '\\', '/'
    $shPath = Join-Path $BinDir 'operad'
    $sh = "#!/usr/bin/env sh`n"
    $sh += "export OPERAD_STUDIO_HOME=`"`${OPERAD_STUDIO_HOME:-$homePosix}`"`n"
    if ($RepoRoot) {
        $rootPosix = $RepoRoot -replace '\\', '/'
        $sh += "export OPERAD_STUDIO_ROOT=`"`${OPERAD_STUDIO_ROOT:-$rootPosix}`"`n"
    }
    $sh += "exec `"$pythonPosix`" -m operad_studio `"`$@`"`n"
    [IO.File]::WriteAllText($shPath, $sh, [Text.UTF8Encoding]::new($false))

    return $cmdPath
}

function Add-ToUserPath {
    param([string]$Directory)

    if ($NoPath) { return }

    $current = [Environment]::GetEnvironmentVariable('Path', 'User')
    $parts = @()
    if ($current) { $parts = $current -split ';' }

    if ($parts -notcontains $Directory) {
        $updated = if ([string]::IsNullOrWhiteSpace($current)) {
            $Directory
        } else {
            "$current;$Directory"
        }
        [Environment]::SetEnvironmentVariable('Path', $updated, 'User')
        Write-Step "Added $Directory to the user PATH (open a new terminal to use it)"
    }

    if (($env:Path -split ';') -notcontains $Directory) {
        $env:Path = "$env:Path;$Directory"
    }
}

function Invoke-Migrate {
    param([Parameter(Mandatory = $true)][string]$Python)

    Write-Step 'Applying database migrations'
    $previous = $env:OPERAD_STUDIO_HOME
    $env:OPERAD_STUDIO_HOME = $AppHome
    try {
        Invoke-External -File $Python `
            -Arguments @('-m', 'operad_studio', 'migrate') `
            -WorkingDirectory $AppHome
    } finally {
        if ($null -eq $previous) {
            Remove-Item Env:OPERAD_STUDIO_HOME -ErrorAction SilentlyContinue
        } else {
            $env:OPERAD_STUDIO_HOME = $previous
        }
    }
}

function Install-Source {
    param([Parameter(Mandatory = $true)][string]$RepoRoot)

    $uv = Get-Uv
    Initialize-AppEnvironment
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $RepoRoot 'apps\api\.venv'

    Write-Step 'Syncing the Python environment'
    Invoke-External -File $uv `
        -Arguments @('sync', '--frozen') `
        -WorkingDirectory (Join-Path $RepoRoot 'apps\api')

    if (-not $SkipWeb) {
        $dist = Join-Path $RepoRoot 'apps\web\dist'
        $index = Join-Path $dist 'index.html'
        if ($Force -or -not (Test-Path -LiteralPath $index)) {
            if ($env:OPERAD_STUDIO_WEB_DIST_URL) {
                Write-Step 'Downloading the prebuilt web UI'
                $archive = Join-Path ([IO.Path]::GetTempPath()) "operad-web-$([guid]::NewGuid().ToString('N')).tar.gz"
                Invoke-Download -Uri $env:OPERAD_STUDIO_WEB_DIST_URL -OutFile $archive
                New-Item -ItemType Directory -Force -Path $dist | Out-Null
                Invoke-External -File 'tar' -Arguments @('-xzf', $archive, '-C', $dist, '--strip-components=1') -WorkingDirectory $RepoRoot
                Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
            } else {
                Write-Step 'Installing and building the web UI'
                Invoke-Npm -Arguments @('ci', '--include=dev') -WorkingDirectory (Join-Path $RepoRoot 'apps\web')
                Invoke-Npm -Arguments @('run', 'build') -WorkingDirectory (Join-Path $RepoRoot 'apps\web')
            }
        }
    }

    $python = Join-Path $RepoRoot 'apps\api\.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        Fail "uv did not create the Python environment at $python"
    }

    $launcher = Write-Launcher -Python $python -RepoRoot $RepoRoot
    Write-InstallMarker -Mode 'source'
    if (-not $SkipMigrate) { Invoke-Migrate -Python $python }

    Add-ToUserPath -Directory $BinDir
    Show-Summary -Kind 'source checkout' -Launcher $launcher
}

function Resolve-ReleaseVersion {
    if ($Version) {
        return $Version.TrimStart('v')
    }

    if ($Wheel) {
        $base = Split-Path -Leaf $Wheel
        if ($base -match '^operad_studio-(.+)-py3-none-any\.whl$') {
            return $Matches[1]
        }
        Fail "could not infer a version from $Wheel; pass -Version"
    }

    Write-Step 'Resolving the latest release'
    $url = "https://github.com/$Repo/releases/latest/download/version.txt"
    $resolved = Get-RemoteText -Uri $url
    if (-not $resolved -or [string]::IsNullOrWhiteSpace($resolved)) {
        Fail "could not resolve the latest version from $url"
    }
    return $resolved.Trim().TrimStart('v')
}

function Install-Release {
    $resolvedVersion = Resolve-ReleaseVersion
    $tag = "v$resolvedVersion"
    $releaseBase = "https://github.com/$Repo/releases"
    $wheelName = "operad_studio-$resolvedVersion-py3-none-any.whl"
    $temp = Join-Path ([IO.Path]::GetTempPath()) "operad-release-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory -Force -Path $temp | Out-Null

    try {
        if ($Wheel) {
            $wheelPath = [IO.Path]::GetFullPath((Resolve-AppPath $Wheel))
            if (-not (Test-Path -LiteralPath $wheelPath)) { Fail "wheel not found: $wheelPath" }
        } else {
            $wheelPath = Join-Path $temp $wheelName
            $wheelUrl = if ($env:OPERAD_STUDIO_WHEEL_URL) {
                $env:OPERAD_STUDIO_WHEEL_URL
            } else {
                "$releaseBase/download/$tag/$wheelName"
            }
            Write-Step "Downloading $wheelName"
            Invoke-Download -Uri $wheelUrl -OutFile $wheelPath
        }

        if (-not $SkipChecksum -and -not $Wheel) {
            $sumsUrl = "$releaseBase/download/$tag/SHA256SUMS"
            try {
                $sums = Get-RemoteText -Uri $sumsUrl
            } catch {
                Fail 'checksums are unavailable; pass -SkipChecksum to continue'
            }

            $line = ($sums -split "\r?\n" |
                Where-Object { $_ -match "\s\*?$([regex]::Escape($wheelName))\s*$" } |
                Select-Object -First 1)
            if (-not $line) { Fail "no checksum for $wheelName" }

            $expected = ($line.Trim() -split '\s+')[0].ToLowerInvariant()
            $actual = (Get-FileHash -LiteralPath $wheelPath -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($expected -ne $actual) { Fail "checksum mismatch for $wheelName" }
        }

        $uv = Get-Uv
        Initialize-AppEnvironment

        $appDir = Join-Path $AppHome 'app'
        $venv = Join-Path $appDir 'venv'
        $fresh = Join-Path $appDir "venv.new.$PID"
        New-Item -ItemType Directory -Force -Path $appDir | Out-Null
        if (Test-Path -LiteralPath $fresh) { Remove-Item -LiteralPath $fresh -Recurse -Force }

        Write-Step "Creating a Python $PythonVersion environment"
        Invoke-External -File $uv `
            -Arguments @('venv', '--python', $PythonVersion, '--python-preference', 'only-managed', $fresh) `
            -WorkingDirectory $appDir

        $freshPython = Join-Path $fresh 'Scripts\python.exe'
        Write-Step "Installing Operad Studio $resolvedVersion"
        Invoke-External -File $uv `
            -Arguments @('pip', 'install', '--python', $freshPython, $wheelPath) `
            -WorkingDirectory $appDir
        Invoke-External -File $freshPython `
            -Arguments @('-c', 'import operad_studio') `
            -WorkingDirectory $appDir

        $previous = Join-Path $appDir 'venv.previous'
        if (Test-Path -LiteralPath $venv) {
            if (Test-Path -LiteralPath $previous) { Remove-Item -LiteralPath $previous -Recurse -Force }
            Move-Item -LiteralPath $venv -Destination $previous
        }
        Move-Item -LiteralPath $fresh -Destination $venv
        Remove-Item -LiteralPath $previous -Recurse -Force -ErrorAction SilentlyContinue
        [IO.File]::WriteAllText(
            (Join-Path $appDir 'VERSION'),
            "$resolvedVersion`n",
            [Text.UTF8Encoding]::new($false)
        )

        $python = Join-Path $venv 'Scripts\python.exe'
        $launcher = Write-Launcher -Python $python
        Write-InstallMarker -Mode 'release' -VersionLabel $resolvedVersion
        if (-not $SkipMigrate) { Invoke-Migrate -Python $python }

        Add-ToUserPath -Directory $BinDir
        Show-Summary -Kind "release $resolvedVersion" -Launcher $launcher
    } finally {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Show-Summary {
    param(
        [Parameter(Mandatory = $true)][string]$Kind,
        [Parameter(Mandatory = $true)][string]$Launcher
    )

    Write-Host ''
    Write-Host "Installed Operad Studio ($Kind)." -ForegroundColor Green
    Write-Host ''
    Write-Host "  app data  $AppHome"
    Write-Host "  command   $Launcher"
    Write-Host ''
    Write-Host 'Next:'
    Write-Host '  operad start    # serve the app on http://127.0.0.1:8000'
    if ($Kind -like 'source*') {
        Write-Host '  operad dev      # Vite + FastAPI with reload'
    }
    if (($env:Path -split ';') -notcontains $BinDir) {
        Write-Host ''
        Write-Host "note: add $BinDir to PATH (then open a new terminal) to run 'operad' from anywhere."
    }
    Write-Host ''
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

try {
    if ($Source -and $Release) {
        Fail 'choose either -Source or -Release, not both'
    }

    $repoRoot = $null
    if ($PSScriptRoot) {
        $candidate = Split-Path -Parent $PSScriptRoot
        if (Test-Path -LiteralPath (Join-Path $candidate 'apps\api\pyproject.toml')) {
            $repoRoot = $candidate
        }
    }

    $mode = if ($Source) {
        'source'
    } elseif ($Release) {
        'release'
    } elseif ($repoRoot) {
        'source'
    } else {
        'release'
    }

    if (-not $AppHome) {
        $base = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $env:USERPROFILE 'AppData\Local' }
        $AppHome = Join-Path $base $AppName
    }
    $AppHome = [IO.Path]::GetFullPath((Resolve-AppPath $AppHome))

    if (-not $BinDir) {
        $BinDir = Join-Path $AppHome 'bin'
    }
    $BinDir = [IO.Path]::GetFullPath((Resolve-AppPath $BinDir))

    if ($AppHome -eq [IO.Path]::GetPathRoot($AppHome) -or $AppHome -eq $env:USERPROFILE) {
        Fail "refusing to use $AppHome as the app home"
    }
    if ($BinDir -eq [IO.Path]::GetPathRoot($BinDir) -or $BinDir -eq $env:USERPROFILE) {
        Fail "refusing to use $BinDir as the bin directory"
    }

    foreach ($name in @('data', 'projects', 'models', 'outputs', 'cache', 'logs', 'config', 'tools')) {
        New-Item -ItemType Directory -Force -Path (Join-Path $AppHome $name) | Out-Null
    }
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

    switch ($mode) {
        'source' {
            if (-not $repoRoot) { Fail "source mode needs a checkout of $AppName" }
            Install-Source -RepoRoot $repoRoot
        }
        'release' {
            Install-Release
        }
        default {
            Fail "unknown mode: $mode"
        }
    }
} catch {
    Write-Host ''
    [Console]::Error.WriteLine("error: $($_.Exception.Message)")
    # `irm ... | iex` runs in the user's session; do not close it.
    if ($PSScriptRoot) { exit 1 }
    return
}
