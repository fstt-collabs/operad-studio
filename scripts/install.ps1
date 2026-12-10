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

    The release asset with the same name is the user-facing installer.

.EXAMPLE
    Invoke-WebRequest https://github.com/fstt-collabs/operad-studio/releases/download/v0.0.0-dev/install.ps1 -OutFile install.ps1
    .\install.ps1 -Release -Version 0.0.0-dev

.EXAMPLE
    .\scripts\install.ps1 -Force

.PARAMETER Reset
    Rebuild the installation and delete local projects, data, models and outputs.
    Requires migrations to be enabled.

.PARAMETER Backup
    Create a .bak.zip before resetting. Requires -Reset.

.PARAMETER NonInteractive
    Do not prompt if an existing database blocks installation.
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
    [switch]$Reset,
    [switch]$Backup,
    [switch]$NonInteractive,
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

function Get-ReleaseAsset {
    param([string]$Tag, [string]$Name, [string]$Destination)

    $base = "https://github.com/$Repo/releases"
    $uri = if ($Tag) { "$base/download/$Tag/$Name" } else { "$base/latest/download/$Name" }
    Invoke-Download -Uri $uri -OutFile $Destination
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
        [string]$VersionLabel,
        [switch]$AddedToUserPath
    )

    $marker = Join-Path $AppHome '.operad-studio-install'
    $lines = @("mode=$Mode")
    if ($VersionLabel) { $lines += "version=$VersionLabel" }
    if ($Mode -eq 'release') {
        $lines += "bin=$BinDir"
        $lines += "repo=$Repo"
        $pathEntry = "user-path=$BinDir"
        if ($AddedToUserPath -or ((Test-Path -LiteralPath $marker) -and
                (Get-Content -LiteralPath $marker -Encoding utf8) -contains $pathEntry)) {
            $lines += $pathEntry
        }
    }
    [IO.File]::WriteAllLines(
        $marker,
        $lines,
        [Text.UTF8Encoding]::new($false)
    )
}

function Write-ReleaseUninstaller {
    # Keep the worker with the launchers so it still runs after a partial uninstall.
    $uninstaller = {
        $ErrorActionPreference = 'Stop'
        $stage = $env:OPERAD_UNINSTALL_STAGE

        function Remove-InstallPath {
            param([string]$Path)

            try {
                $attributes = [IO.File]::GetAttributes($Path)
            } catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {
                return
            }
            $isLink = $attributes -band [IO.FileAttributes]::ReparsePoint
            if ($attributes -band [IO.FileAttributes]::Directory) {
                # Remove junctions directly instead of walking into their targets.
                if (-not $isLink) {
                    foreach ($child in [IO.Directory]::GetFileSystemEntries($Path)) {
                        Remove-InstallPath -Path $child
                    }
                }
                [IO.Directory]::Delete($Path)
            } else {
                if (-not $isLink -and ($attributes -band [IO.FileAttributes]::ReadOnly)) {
                    [IO.File]::SetAttributes($Path, $attributes -band (-bnot [IO.FileAttributes]::ReadOnly))
                }
                [IO.File]::Delete($Path)
            }
        }

        try {
            if ($args[0] -eq '--stage') {
                $batch = @(
                    '@echo off'
                    '"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%OPERAD_UNINSTALLER%" %*'
                    'exit /b %ERRORLEVEL%'
                )
                $file = [IO.File]::Open($stage, [IO.FileMode]::CreateNew)
                try {
                    $bytes = [Text.Encoding]::ASCII.GetBytes(($batch -join "`r`n") + "`r`n")
                    $file.Write($bytes, 0, $bytes.Length)
                } finally {
                    $file.Dispose()
                }
                exit 0
            }

            $purgeData = $false
            $yes = $false
            foreach ($argument in $args) {
                switch ($argument) {
                    'uninstall' {}
                    '--data' { $purgeData = $true }
                    '--yes' { $yes = $true }
                    { $_ -in @('--help', '-h') } {
                        Write-Output 'usage: operad uninstall [--data] [--yes]'
                        exit 0
                    }
                    default { throw "unknown uninstall argument: $argument" }
                }
            }

            if ($appHome -eq [IO.Path]::GetPathRoot($appHome) -or $appHome -eq $env:USERPROFILE) {
                throw "refusing to uninstall from $appHome"
            }
            $binDir = $PSScriptRoot
            $marker = Join-Path $appHome '.operad-studio-install'
            if (-not (Test-Path -LiteralPath $marker -PathType Leaf)) {
                throw "no release install marker at $marker"
            }
            $install = Get-Content -LiteralPath $marker -Encoding utf8
            if ($install -notcontains 'mode=release' -or $install -notcontains "bin=$binDir") {
                throw "no release installed at $appHome with launchers in $binDir"
            }

            $directories = @('app', 'tools', 'cache')
            if ($purgeData) { $directories += @('data', 'projects', 'models', 'outputs', 'logs', 'config') }
            $launchers = @(
                foreach ($name in @('operad', 'operad.cmd')) {
                    $path = Join-Path $binDir $name
                    if (Test-Path -LiteralPath $path -PathType Leaf) {
                        $content = [IO.File]::ReadAllText($path)
                        if ($content.Contains($appHome) -or $content.Contains($appHome.Replace('\', '/'))) {
                            $path
                        }
                    }
                }
            )

            Write-Host "Removing Operad Studio from $appHome"
            foreach ($name in $directories) { Write-Host "  $(Join-Path $appHome $name)" }
            foreach ($path in $launchers) { Write-Host "  $path" }
            if (-not $purgeData) { Write-Host '(local data is kept; pass --data to remove it)' }
            if (-not $yes) {
                [Console]::Write('Remove these paths? [y/N] ')
                $reply = [Console]::ReadLine()
                if ($null -eq $reply) { throw 'no confirmation received; pass --yes to confirm' }
                if ($reply.Trim() -notin @('y', 'yes')) { throw 'aborted' }
            }

            # Windows PowerShell 5.1 needs extended paths for deeply nested packages.
            $extendedHome = if ($appHome.StartsWith('\\?\')) {
                $appHome
            } elseif ($appHome.StartsWith('\\')) {
                '\\?\UNC\' + $appHome.Substring(2)
            } else {
                '\\?\' + $appHome
            }
            foreach ($name in $directories) { Remove-InstallPath -Path "$extendedHome\$name" }

            if ($install -contains "user-path=$binDir") {
                $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
                $remaining = ($userPath -split ';' | Where-Object { $_ -ne $binDir }) -join ';'
                if ($remaining -ne $userPath -and $userPath) {
                    [Environment]::SetEnvironmentVariable('Path', $remaining, 'User')
                }
            }
            foreach ($path in $launchers + @($PSCommandPath)) {
                if ([IO.File]::Exists($path)) { [IO.File]::Delete($path) }
            }
            [IO.File]::Delete($marker)
            if ([IO.Directory]::Exists($binDir) -and
                    $binDir.StartsWith($appHome + '\', [StringComparison]::OrdinalIgnoreCase) -and
                    -not (Get-ChildItem -LiteralPath $binDir -Force | Select-Object -First 1)) {
                [IO.Directory]::Delete($binDir)
            }
            if (-not (Get-ChildItem -LiteralPath $appHome -Force | Select-Object -First 1)) {
                [IO.Directory]::Delete($appHome)
            }
            Write-Host 'Operad Studio uninstalled.'
            exit 0
        } catch {
            [Console]::Error.WriteLine("operad: $($_.Exception.Message)")
            exit 1
        } finally {
            if ($stage -and $args[0] -ne '--stage') {
                # cmd.exe still needs the temporary batch file to deliver our exit code.
                $cleanup = @"
Start-Sleep -Seconds 2
Remove-Item -LiteralPath '$($stage.Replace("'", "''"))' -Force -ErrorAction SilentlyContinue
"@
                $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cleanup))
                try {
                    Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -WindowStyle Hidden -ArgumentList @('-NoProfile', '-EncodedCommand', $encoded)
                } catch {
                    # The temporary batch file can be discarded independently.
                }
            }
        }
    }
    $source = '$appHome = ''{0}''{1}{2}' -f $AppHome.Replace("'", "''"), [Environment]::NewLine, $uninstaller
    [IO.File]::WriteAllText(
        (Join-Path $BinDir 'operad-uninstall.ps1'),
        $source,
        [Text.UTF8Encoding]::new($true)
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
        'setlocal DisableDelayedExpansion'
        "if not defined OPERAD_STUDIO_HOME set `"OPERAD_STUDIO_HOME=$AppHome`""
    )
    if ($RepoRoot) {
        $cmdLines += "if not defined OPERAD_STUDIO_ROOT set `"OPERAD_STUDIO_ROOT=$RepoRoot`""
    }
    if (-not $RepoRoot) {
        # The base interpreter is outside the venv that update replaces. Encode
        # its path to avoid Windows PowerShell's native stdout code page.
        $encoded = & $Python -I -c 'import base64, sys; print(base64.b64encode(sys._base_executable.encode()).decode())'
        if ($LASTEXITCODE -ne 0) { Fail 'could not locate the managed Python interpreter' }
        $basePython = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded))
        $sitePackages = Join-Path (Split-Path -Parent (Split-Path -Parent $Python)) 'Lib\site-packages'
        $cmdLines += @(
            'if /i "%~1"=="uninstall" goto :uninstall'
            'if /i "%~1"=="update" goto :update'
        )
    }
    $cmdLines += "`"$Python`" -m operad_studio %*"
    if (-not $RepoRoot) {
        # A batch file invoked without CALL takes over from the original launcher.
        $cmdLines += @(
            'exit /b %ERRORLEVEL%'
            ':uninstall'
            'set "OPERAD_UNINSTALLER=%~dp0operad-uninstall.ps1"'
            'set "OPERAD_UNINSTALL_STAGE=%TEMP%\operad-uninstall-%RANDOM%-%RANDOM%-%RANDOM%.cmd"'
            '"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%OPERAD_UNINSTALLER%" --stage'
            'if errorlevel 1 exit /b %ERRORLEVEL%'
            '"%OPERAD_UNINSTALL_STAGE%" %*'
            ':update'
            # Parse the exit before the installer rewrites this batch file.
            '('
            "`"$basePython`" -I -c `"import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('operad_studio',run_name='__main__')`" `"$sitePackages`" %*"
            'if errorlevel 1 exit /b 1'
            'exit /b 0'
            ')'
        )
    }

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
    if (-not $RepoRoot) {
        $sh += 'case "${1-}" in uninstall|update) exec "$(dirname "$0")/operad.cmd" "$@";; esac' + [char]10
    }
    $sh += "exec `"$pythonPosix`" -m operad_studio `"`$@`"`n"
    [IO.File]::WriteAllText($shPath, $sh, [Text.UTF8Encoding]::new($false))

    return $cmdPath
}

function Add-ToUserPath {
    param([string]$Directory)

    if ($NoPath) { return $false }

    $current = [Environment]::GetEnvironmentVariable('Path', 'User')
    $parts = @()
    if ($current) { $parts = $current -split ';' }

    $added = $parts -notcontains $Directory
    if ($added) {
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
    return $added
}

function Invoke-Migrate {
    param(
        [Parameter(Mandatory = $true)][string]$Python,
        [switch]$ResetDatabase
    )

    Write-Step 'Applying database migrations'
    $previous = $env:OPERAD_STUDIO_HOME
    $env:OPERAD_STUDIO_HOME = $AppHome
    try {
        $arguments = @('-m', 'operad_studio.migrations')
        if ($ResetDatabase) { $arguments += '--reset-data' }
        if ($ResetDatabase -and $Backup) { $arguments += '--backup' }
        Invoke-External -File $Python `
            -Arguments $arguments `
            -WorkingDirectory $AppHome
    } catch {
        if (-not $ResetDatabase -and $LASTEXITCODE -eq 3) {
            $_.Exception.Data['IncompatibleDatabase'] = $true
        }
        throw
    } finally {
        if ($null -eq $previous) {
            Remove-Item Env:OPERAD_STUDIO_HOME -ErrorAction SilentlyContinue
        } else {
            $env:OPERAD_STUDIO_HOME = $previous
        }
    }
}

function Open-InstallLock {
    param([Parameter(Mandatory = $true)][string]$Path)

    try {
        return [IO.File]::Open($Path, 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        Fail "another installation is in progress or the install lock could not be acquired: $_"
    }
}

function Confirm-Reset {
    if ($NonInteractive -or $env:OPERAD_STUDIO_NONINTERACTIVE -eq '1' -or
        [Console]::IsInputRedirected -or [Console]::IsErrorRedirected) {
        return $false
    }
    Write-Host ''
    Write-Host "Reset and reinstall Operad Studio in `"$AppHome`"?"
    Write-Host 'A reset deletes local projects, datasets, models and outputs.'
    Write-Host '  1) Create a backup ZIP, then reset and reinstall'
    Write-Host '  2) Reset and reinstall without a backup'
    Write-Host '  Enter) Keep data and stop'
    try {
        $answer = Read-Host 'Choose [1/2/Enter]'
        if ($answer -notin @('1', '2')) { return $false }
        $script:Backup = $answer -eq '1'
        return $true
    } catch {
        return $false
    }
}

function Install-Source {
    param([Parameter(Mandatory = $true)][string]$RepoRoot)

    $apiDir = Join-Path $RepoRoot 'apps\api'
    $venv = Join-Path $apiDir '.venv'
    $lock = Open-InstallLock -Path (Join-Path $apiDir '.venv-install-lock')
    try {
        if ($Reset) {
            Reset-SourceEnvironment -RepoRoot $RepoRoot -Venv $venv
        } else {
            try {
                Install-SourceEnvironment -RepoRoot $RepoRoot
            } catch {
                if (-not $_.Exception.Data['IncompatibleDatabase'] -or -not (Confirm-Reset)) {
                    throw
                }
                Reset-SourceEnvironment -RepoRoot $RepoRoot -Venv $venv
            }
        }
        $launcher = Write-Launcher -Python (Join-Path $venv 'Scripts\python.exe') -RepoRoot $RepoRoot
        Write-InstallMarker -Mode 'source'
        $null = Add-ToUserPath -Directory $BinDir
        Show-Summary -Kind 'source checkout' -Launcher $launcher
    } finally {
        $lock.Dispose()
    }
}

function Reset-SourceEnvironment {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$Venv
    )

    $existing = Get-Item -LiteralPath $Venv -Force -ErrorAction SilentlyContinue
    if ($existing -and ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        Fail "refusing to reset a linked Python environment: $Venv"
    }
    $backup = Join-Path (Split-Path -Parent $Venv) ".venv-before-reset.$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory -Path $backup | Out-Null
    $previous = Join-Path $backup 'venv'
    if ($existing) {
        try {
            Move-Item -LiteralPath $Venv -Destination $previous
        } catch {
            [IO.Directory]::Delete($backup)
            throw
        }
    }
    try {
        Install-SourceEnvironment -RepoRoot $RepoRoot -Clean
    } catch {
        try {
            if (Test-Path -LiteralPath $Venv) {
                Remove-Item -LiteralPath $Venv -Recurse -Force
            }
            if (Test-Path -LiteralPath $previous) {
                Move-Item -LiteralPath $previous -Destination $Venv
            }
        } catch {
            Fail "could not restore the previous environment; check ${backup}: $_"
        }
        Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue
        throw
    }
    Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue
}

function Install-SourceEnvironment {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [switch]$Clean
    )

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
        if ($Force -or $Clean -or -not (Test-Path -LiteralPath $index)) {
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

    if (-not $SkipMigrate) { Invoke-Migrate -Python $python -ResetDatabase:$Clean }
}

function Resolve-ReleaseVersion {
    if ($Version) {
        return $Version.TrimStart('v')
    }

    if ($Wheel) {
        $base = Split-Path -Leaf $Wheel
        if ($base -match '^operad_studio-(.+)-py3-none-any\.whl$') {
            return ($Matches[1] -replace '\.dev0$', '-dev')
        }
        Fail "could not infer a version from $Wheel; pass -Version"
    }

    Write-Step 'Resolving the latest release'
    $temp = Join-Path ([IO.Path]::GetTempPath()) "operad-version-$([guid]::NewGuid().ToString('N'))"
    try {
        try {
            Get-ReleaseAsset -Name 'version.txt' -Destination $temp
        } catch {
            Write-Step 'Trying the developer preview (0.0.0-dev)'
            Get-ReleaseAsset -Tag 'v0.0.0-dev' -Name 'version.txt' -Destination $temp
        }
        $resolved = Get-Content -LiteralPath $temp -Raw
    } catch {
        throw "could not fetch a public GitHub release for $Repo`n$_"
    } finally {
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
    }
    if (-not $resolved -or [string]::IsNullOrWhiteSpace($resolved)) {
        Fail 'could not resolve the latest release version'
    }
    return $resolved.Trim().TrimStart('v')
}

function Install-Release {
    $resolvedVersion = Resolve-ReleaseVersion
    $tag = "v$resolvedVersion"
    $wheelVersion = $resolvedVersion -replace '-dev$', '.dev0'
    $wheelName = "operad_studio-$wheelVersion-py3-none-any.whl"
    $temp = Join-Path ([IO.Path]::GetTempPath()) "operad-release-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    $fresh = $null
    $installLock = $null

    try {
        if ($Wheel) {
            $wheelPath = [IO.Path]::GetFullPath((Resolve-AppPath $Wheel))
            if (-not (Test-Path -LiteralPath $wheelPath)) { Fail "wheel not found: $wheelPath" }
        } else {
            $wheelPath = Join-Path $temp $wheelName
            Write-Step "Downloading $wheelName"
            if ($env:OPERAD_STUDIO_WHEEL_URL) {
                Invoke-Download -Uri $env:OPERAD_STUDIO_WHEEL_URL -OutFile $wheelPath
            } else {
                Get-ReleaseAsset -Tag $tag -Name $wheelName -Destination $wheelPath
            }
        }

        if (-not $SkipChecksum -and -not $Wheel) {
            $sumsPath = Join-Path $temp 'SHA256SUMS'
            try {
                Get-ReleaseAsset -Tag $tag -Name 'SHA256SUMS' -Destination $sumsPath
            } catch {
                Fail 'checksums are unavailable; pass -SkipChecksum to continue'
            }

            $line = (Get-Content -LiteralPath $sumsPath |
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
        $previous = Join-Path $appDir 'venv.previous'
        New-Item -ItemType Directory -Force -Path $appDir | Out-Null
        $installLock = Open-InstallLock -Path (Join-Path $appDir '.install-lock')
        Get-ChildItem -LiteralPath $appDir -Directory -Filter 'venv.new.*' | Where-Object {
            $_.Name -match '^venv\.new\.(?:[0-9]+|[0-9a-f]{32})$' -and
                -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)
        } | ForEach-Object {
            Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
        if (-not (Test-Path -LiteralPath $venv) -and (Test-Path -LiteralPath $previous -PathType Container)) {
            Move-Item -LiteralPath $previous -Destination $venv
        }
        $fresh = Join-Path $appDir "venv.new.$([guid]::NewGuid().ToString('N'))"

        Write-Step "Creating a Python $PythonVersion environment"
        Invoke-External -File $uv `
            -Arguments @('venv', '--python', $PythonVersion, '--python-preference', 'only-managed', $fresh) `
            -WorkingDirectory $appDir

        $freshPython = Join-Path $fresh 'Scripts\python.exe'
        Write-Step "Installing Operad Studio $resolvedVersion"
        Invoke-External -File $uv `
            -Arguments @('pip', 'install', '--python', $freshPython, '--torch-backend', 'cpu', $wheelPath) `
            -WorkingDirectory $appDir
        Invoke-External -File $freshPython `
            -Arguments @('-c', 'import operad_studio') `
            -WorkingDirectory $appDir

        if (Test-Path -LiteralPath $venv) {
            if (Test-Path -LiteralPath $previous) { Remove-Item -LiteralPath $previous -Recurse -Force }
            Move-Item -LiteralPath $venv -Destination $previous
        }
        $python = Join-Path $venv 'Scripts\python.exe'
        $activated = $false
        try {
            Move-Item -LiteralPath $fresh -Destination $venv
            $activated = $true
            if (-not $SkipMigrate) {
                try {
                    Invoke-Migrate -Python $python -ResetDatabase:$Reset
                } catch {
                    if ($Reset -or -not $_.Exception.Data['IncompatibleDatabase'] -or -not (Confirm-Reset)) {
                        throw
                    }
                    Invoke-Migrate -Python $python -ResetDatabase
                }
            }
        } catch {
            if ($activated) { Remove-Item -LiteralPath $venv -Recurse -Force }
            if (Test-Path -LiteralPath $previous) { Move-Item -LiteralPath $previous -Destination $venv }
            throw
        }
        Remove-Item -LiteralPath $previous -Recurse -Force -ErrorAction SilentlyContinue
        [IO.File]::WriteAllText(
            (Join-Path $appDir 'VERSION'),
            "$resolvedVersion`n",
            [Text.UTF8Encoding]::new($false)
        )

        Write-ReleaseUninstaller
        $launcher = Write-Launcher -Python $python
        Write-InstallMarker -Mode 'release' -VersionLabel $resolvedVersion
        if (Add-ToUserPath -Directory $BinDir) {
            Write-InstallMarker -Mode 'release' -VersionLabel $resolvedVersion -AddedToUserPath
        }
        Show-Summary -Kind "release $resolvedVersion" -Launcher $launcher
    } finally {
        if ($fresh) { Remove-Item -LiteralPath $fresh -Recurse -Force -ErrorAction SilentlyContinue }
        if ($installLock) { $installLock.Dispose() }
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
    if ($Reset -and $SkipMigrate) {
        Fail '-Reset requires migrations to be enabled'
    }
    if ($Backup -and -not $Reset) {
        Fail '-Backup requires -Reset'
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

    if ($AppHome.TrimEnd('\', '/') -in @([IO.Path]::GetPathRoot($AppHome).TrimEnd('\', '/'), $env:USERPROFILE)) {
        Fail "refusing to use $AppHome as the app home"
    }
    if ($BinDir.TrimEnd('\', '/') -in @([IO.Path]::GetPathRoot($BinDir).TrimEnd('\', '/'), $env:USERPROFILE)) {
        Fail "refusing to use $BinDir as the bin directory"
    }
    $AppHome = $AppHome.TrimEnd('\', '/')
    $BinDir = $BinDir.TrimEnd('\', '/')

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
