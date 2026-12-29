<#
.SYNOPSIS
    Address Analyzing Terminal Tool - Cross-platform PowerShell Installer
.DESCRIPTION
    Creates/verifies the project virtual environment, installs Python dependencies,
    and installs a global 'address_analyzing_tool' wrapper command that works from
    any directory in PowerShell, Command Prompt, and Git Bash.
.PARAMETER InstallDir
    Directory where the global wrapper command will be installed.
    Defaults to "$env:USERPROFILE\.local\bin" on Windows or "$HOME/.local/bin" on Unix.
.PARAMETER PythonBin
    Explicit Python 3 executable path or command name to use.
.PARAMETER Help
    Display usage information and exit.
.EXAMPLE
    .\install.ps1
.EXAMPLE
    .\install.ps1 -InstallDir "$HOME\.local\bin"
#>

# =========================================
# Address Analyzing Terminal Tool - Installer
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# =========================================

[CmdletBinding()]
param(
    [Alias('d')]
    [string]$InstallDir = $env:INSTALL_DIR,

    [string]$PythonBin = $env:PYTHON_BIN,

    [Alias('h')]
    [switch]$Help
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ScriptName = 'address_analyzing_tool'
$MainScript = 'main.py'
$isWindowsVar = Get-Variable -Name IsWindows -ErrorAction SilentlyContinue
$psEdition = if ($PSVersionTable.ContainsKey('PSEdition')) { $PSVersionTable['PSEdition'] } else { $null }
$IsWin = ($env:OS -eq 'Windows_NT') -or ($psEdition -eq 'Desktop') -or (($null -ne $isWindowsVar) -and [bool]$isWindowsVar.Value)
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Show-Help {
    Write-Host "Address Analyzing Tool - Installer"
    Write-Host ""
    Write-Host "Usage: .\install.ps1 [OPTIONS]"
    Write-Host ""
    Write-Host "Options:"
    Write-Host "  -InstallDir <DIR>   Install the global wrapper command into <DIR>"
    Write-Host "  -PythonBin <PATH>   Explicit Python 3 executable to use"
    Write-Host "  -Help, -h           Show this help message"
    Write-Host ""
    Write-Host "Environment variables:"
    Write-Host "  INSTALL_DIR         Same as -InstallDir"
    Write-Host "  PYTHON_BIN          Same as -PythonBin"
}

if ($Help) {
    Show-Help
    exit 0
}

function Write-ErrLine {
    param([string]$Message)
    [Console]::Error.WriteLine($Message)
}

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [string[]]$Arguments = @(),
        [switch]$Quiet
    )

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $global:LASTEXITCODE = 0
        if ($Quiet) {
            $output = @(& $FilePath @Arguments 2>$null)
        } else {
            & $FilePath @Arguments | Out-Host
            $output = @()
        }
        $code = if ($null -ne $global:LASTEXITCODE) { [int]$global:LASTEXITCODE } else { 0 }
        return [PSCustomObject]@{
            ExitCode = $code
            Output   = $output
        }
    } catch {
        return [PSCustomObject]@{
            ExitCode = 1
            Output   = @()
        }
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

function Get-UserHomeDir {
    if ($IsWin -and -not [string]::IsNullOrWhiteSpace($env:USERPROFILE)) {
        return $env:USERPROFILE
    }
    $homeVar = Get-Variable -Name HOME -ErrorAction SilentlyContinue
    if ($null -ne $homeVar -and -not [string]::IsNullOrWhiteSpace([string]$homeVar.Value)) {
        return [string]$homeVar.Value
    }
    if (-not [string]::IsNullOrWhiteSpace($env:HOME)) {
        return $env:HOME
    }
    return $null
}

function Normalize-DirPath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$PathValue,
        [string]$UserHome
    )

    $p = $PathValue.Trim()
    if ($p -eq '~') {
        if ([string]::IsNullOrWhiteSpace($UserHome)) {
            throw "Cannot expand '~': user home directory is not set."
        }
        $p = $UserHome
    } elseif ($p.StartsWith('~/') -or $p.StartsWith('~\')) {
        if ([string]::IsNullOrWhiteSpace($UserHome)) {
            throw "Cannot expand '~/': user home directory is not set."
        }
        $p = Join-Path $UserHome $p.Substring(2)
    }

    if (-not [System.IO.Path]::IsPathRooted($p)) {
        $p = Join-Path (Get-Location).Path $p
    }

    $full = [System.IO.Path]::GetFullPath($p)
    $root = [System.IO.Path]::GetPathRoot($full)
    if ($full -ne $root) {
        $full = $full.TrimEnd('\', '/')
    }
    return $full
}

function Normalize-PathForCompare {
    param(
        [string]$PathValue,
        [bool]$IsWindowsOS
    )

    if ([string]::IsNullOrWhiteSpace($PathValue)) {
        return ''
    }

    $trimmed = $PathValue.Trim().Trim('"')
    if ([string]::IsNullOrWhiteSpace($trimmed)) {
        return ''
    }

    $expanded = [Environment]::ExpandEnvironmentVariables($trimmed)
    $root = [System.IO.Path]::GetPathRoot($expanded)
    if ($expanded -ne $root) {
        $expanded = $expanded.TrimEnd('\', '/')
    }

    if ($IsWindowsOS) {
        $expanded = $expanded.Replace('/', '\').ToLowerInvariant()
    }

    return $expanded
}

function Test-DirInPathString {
    param(
        [string]$DirPath,
        [string]$PathString,
        [string]$Separator,
        [bool]$IsWindowsOS
    )

    if ([string]::IsNullOrWhiteSpace($PathString)) {
        return $false
    }

    $target = Normalize-PathForCompare -PathValue $DirPath -IsWindowsOS $IsWindowsOS
    foreach ($entry in ($PathString -split [regex]::Escape($Separator))) {
        if ([string]::IsNullOrWhiteSpace($entry)) {
            continue
        }
        if ((Normalize-PathForCompare -PathValue $entry -IsWindowsOS $IsWindowsOS) -eq $target) {
            return $true
        }
    }
    return $false
}

function Resolve-ScriptDirectory {
    param(
        [string]$ScriptFilePath,
        [string]$FallbackScriptRoot
    )

    if (-not [string]::IsNullOrWhiteSpace($ScriptFilePath) -and (Test-Path -LiteralPath $ScriptFilePath)) {
        $current = $ScriptFilePath
        for ($hops = 0; $hops -lt 40; $hops++) {
            $item = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
            if ($null -eq $item) {
                break
            }
            $linkTypeProp = $item.PSObject.Properties['LinkType']
            $targetProp = $item.PSObject.Properties['Target']
            if ($null -ne $linkTypeProp -and $linkTypeProp.Value -eq 'SymbolicLink' -and $null -ne $targetProp -and $null -ne $targetProp.Value) {
                $target = [string](@($targetProp.Value)[0])
                if ([string]::IsNullOrWhiteSpace($target)) {
                    break
                }
                if (-not [System.IO.Path]::IsPathRooted($target)) {
                    $parentDir = Split-Path -Parent $current
                    $target = Join-Path $parentDir $target
                }
                $current = [System.IO.Path]::GetFullPath($target)
            } else {
                break
            }
        }
        return (Split-Path -Parent ([System.IO.Path]::GetFullPath($current)))
    }

    if (-not [string]::IsNullOrWhiteSpace($FallbackScriptRoot)) {
        return [System.IO.Path]::GetFullPath($FallbackScriptRoot)
    }

    return [System.IO.Path]::GetFullPath((Get-Location).Path)
}

function Resolve-Python3 {
    param([string]$ExplicitPython)

    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($ExplicitPython)) {
        $candidates += ,@($ExplicitPython)
    } else {
        $candidates += ,@('python3')
        $candidates += ,@('python')
        if ($IsWin) {
            $candidates += ,@('py', '-3')
        }
    }

    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $extraArgs = if ($candidate.Count -gt 1) { @($candidate[1..($candidate.Count - 1)]) } else { @() }

        $exists = (Test-Path -LiteralPath $exe -PathType Leaf) -or ($null -ne (Get-Command -Name $exe -ErrorAction SilentlyContinue))
        if (-not $exists) {
            continue
        }

        $checkArgs = @($extraArgs) + @('-c', 'import sys; sys.exit(1) if sys.version_info[0] != 3 else sys.stdout.write(sys.executable + chr(10))')
        $res = Invoke-NativeCommand -FilePath $exe -Arguments $checkArgs -Quiet
        if ($res.ExitCode -eq 0 -and @($res.Output).Count -gt 0) {
            $realExe = [string](@($res.Output)[0])
            if (-not [string]::IsNullOrWhiteSpace($realExe)) {
                $realExe = $realExe.Trim()
                if (Test-Path -LiteralPath $realExe -PathType Leaf) {
                    return $realExe
                }
            }
        }
    }

    return $null
}

function Find-VenvPython {
    param([string]$VenvPath)

    $candidates = @(
        (Join-Path (Join-Path $VenvPath 'Scripts') 'python.exe'),
        (Join-Path (Join-Path $VenvPath 'bin') 'python3'),
        (Join-Path (Join-Path $VenvPath 'bin') 'python')
    )

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }

    return $null
}

function Escape-BatchValue {
    param([string]$Value)
    return $Value.Replace('%', '%%')
}

function Escape-PosixSingleQuote {
    param([string]$Value)
    return "'" + $Value.Replace("'", "'\''") + "'"
}

function Get-DefaultInstallDir {
    param([string]$UserHome)

    if ($IsWin) {
        if (-not [string]::IsNullOrWhiteSpace($UserHome)) {
            return (Join-Path (Join-Path $UserHome '.local') 'bin')
        }
        if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
            return (Join-Path (Join-Path $env:LOCALAPPDATA $ScriptName) 'bin')
        }
        return $null
    }

    if (-not [string]::IsNullOrWhiteSpace($env:XDG_BIN_HOME)) {
        return $env:XDG_BIN_HOME
    }
    if (-not [string]::IsNullOrWhiteSpace($UserHome)) {
        $localBin = Join-Path (Join-Path $UserHome '.local') 'bin'
        $homeBin = Join-Path $UserHome 'bin'
        if (Test-DirInPathString -DirPath $localBin -PathString $env:PATH -Separator ':' -IsWindowsOS $false) {
            return $localBin
        }
        if (Test-DirInPathString -DirPath $homeBin -PathString $env:PATH -Separator ':' -IsWindowsOS $false) {
            return $homeBin
        }
        return $localBin
    }
    return $null
}

function Test-TargetNotDirectory {
    param([string]$TargetPath)
    if (Test-Path -LiteralPath $TargetPath -PathType Container) {
        Write-ErrLine "[ERROR] Cannot install wrapper at $TargetPath because a directory already exists there."
        Write-ErrLine "        Back up any files inside it and remove the directory first."
        return $false
    }
    return $true
}

function Find-LegacyProfileAliases {
    param([string]$UserHome)

    $profileCandidates = New-Object System.Collections.Generic.List[string]
    $profileVar = Get-Variable -Name PROFILE -ErrorAction SilentlyContinue
    if ($null -ne $profileVar -and $null -ne $profileVar.Value) {
        $profileObj = $profileVar.Value
        $pStr = [string]$profileObj
        if (-not [string]::IsNullOrWhiteSpace($pStr)) {
            $profileCandidates.Add($pStr)
        }
        $allHostsProp = $profileObj.PSObject.Properties['CurrentUserAllHosts']
        if ($null -ne $allHostsProp -and -not [string]::IsNullOrWhiteSpace([string]$allHostsProp.Value)) {
            $profileCandidates.Add([string]$allHostsProp.Value)
        }
    }
    if ($IsWin -and -not [string]::IsNullOrWhiteSpace($UserHome)) {
        $legacyPs5 = Join-Path (Join-Path (Join-Path $UserHome 'Documents') 'WindowsPowerShell') 'profile.ps1'
        $profileCandidates.Add($legacyPs5)
    }

    $seen = @{}
    $matchesFound = @()
    foreach ($p in $profileCandidates) {
        if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {
            continue
        }
        $full = [System.IO.Path]::GetFullPath($p)
        $key = $full.ToLowerInvariant()
        if ($seen.ContainsKey($key)) {
            continue
        }
        $seen[$key] = $true

        try {
            $content = Get-Content -LiteralPath $full -Raw -ErrorAction SilentlyContinue
            if ($null -ne $content -and ($content -match '(?im)^\s*Set-Alias\s+.*address_analyzing_tool\b')) {
                $matchesFound += $full
            }
        } catch {
            continue
        }
    }

    return $matchesFound
}

# Resolve project directory from the installer's own location
$UserHome = Get-UserHomeDir
$ProjectDir = Resolve-ScriptDirectory -ScriptFilePath $PSCommandPath -FallbackScriptRoot $PSScriptRoot
$MainScriptPath = Join-Path $ProjectDir $MainScript
$RequirementsPath = Join-Path $ProjectDir 'requirements.txt'
$VenvDir = Join-Path $ProjectDir 'venv'
$EnvFilePath = Join-Path $ProjectDir '.env'

# Validate project files
if (-not (Test-Path -LiteralPath $MainScriptPath -PathType Leaf)) {
    Write-ErrLine "[ERROR] $MainScript not found in $ProjectDir."
    exit 1
}

if (-not (Test-Path -LiteralPath $RequirementsPath -PathType Leaf)) {
    Write-ErrLine "[ERROR] requirements.txt not found in $ProjectDir."
    exit 1
}

# Resolve target install directory
if ($PSBoundParameters.ContainsKey('InstallDir') -and [string]::IsNullOrWhiteSpace($InstallDir)) {
    Write-ErrLine "[ERROR] -InstallDir requires a non-empty directory path."
    exit 1
}

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $InstallDir = Get-DefaultInstallDir -UserHome $UserHome
    if ([string]::IsNullOrWhiteSpace($InstallDir)) {
        Write-ErrLine "[ERROR] Could not determine an installation directory. Specify -InstallDir <DIR>."
        exit 1
    }
}

try {
    $InstallDir = Normalize-DirPath -PathValue $InstallDir -UserHome $UserHome
} catch {
    Write-ErrLine "[ERROR] $($_.Exception.Message)"
    exit 1
}

# Detect Python 3 interpreter
$PythonExe = Resolve-Python3 -ExplicitPython $PythonBin
if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    if (-not [string]::IsNullOrWhiteSpace($PythonBin)) {
        Write-ErrLine "[ERROR] Specified PythonBin ($PythonBin) is not a valid Python 3 interpreter."
    } else {
        Write-ErrLine "[ERROR] Python 3 is not installed or not available in PATH."
        Write-ErrLine "        Install Python 3 from https://www.python.org/downloads/ and ensure it is added to PATH."
    }
    exit 1
}

# Create or verify virtual environment
$VenvPython = $null
if (Test-Path -LiteralPath $VenvDir) {
    $existingPython = Find-VenvPython -VenvPath $VenvDir
    if (-not [string]::IsNullOrWhiteSpace($existingPython)) {
        $verCheck = Invoke-NativeCommand -FilePath $existingPython -Arguments @('--version') -Quiet
        $pipCheck = Invoke-NativeCommand -FilePath $existingPython -Arguments @('-m', 'pip', '--version') -Quiet
        if ($verCheck.ExitCode -eq 0 -and $pipCheck.ExitCode -eq 0) {
            $VenvPython = $existingPython
            Write-Host "[OK] Virtual environment already exists."
        }
    }

    if ([string]::IsNullOrWhiteSpace($VenvPython)) {
        Write-Host "[WARN] Existing virtual environment at $VenvDir appears broken or incomplete. Recreating..."
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
    }
}

if ([string]::IsNullOrWhiteSpace($VenvPython)) {
    Write-Host "[*] Creating virtual environment..."
    $venvRes = Invoke-NativeCommand -FilePath $PythonExe -Arguments @('-m', 'venv', $VenvDir)
    if ($venvRes.ExitCode -ne 0) {
        if (Test-Path -LiteralPath $VenvDir) {
            Remove-Item -LiteralPath $VenvDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        Write-ErrLine "[ERROR] Failed to create virtual environment at $VenvDir."
        exit 1
    }

    $VenvPython = Find-VenvPython -VenvPath $VenvDir
    if ([string]::IsNullOrWhiteSpace($VenvPython)) {
        Write-ErrLine "[ERROR] Virtual environment was created, but Python executable was not found in $VenvDir."
        exit 1
    }
}

# Install dependencies inside the virtual environment
Write-Host "[*] Installing dependencies..."
$pipUpgradeRes = Invoke-NativeCommand -FilePath $VenvPython -Arguments @('-m', 'pip', 'install', '--upgrade', 'pip')
if ($pipUpgradeRes.ExitCode -ne 0) {
    Write-ErrLine "[WARN] Could not upgrade pip; continuing with the installed version..."
}

$pipReqRes = Invoke-NativeCommand -FilePath $VenvPython -Arguments @('-m', 'pip', 'install', '-r', $RequirementsPath)
if ($pipReqRes.ExitCode -ne 0) {
    Write-ErrLine "[ERROR] Failed to install dependencies from $RequirementsPath."
    exit 1
}

if (Test-Path -LiteralPath $EnvFilePath -PathType Leaf) {
    Write-Host "[OK] Environment file detected at $EnvFilePath."
} else {
    Write-Host "[WARN] No .env file found at $EnvFilePath. Remember to create one with your API keys."
}

# Ensure installation directory exists
try {
    [void][System.IO.Directory]::CreateDirectory($InstallDir)
} catch {
    Write-ErrLine "[ERROR] Failed to create installation directory '$InstallDir': $($_.Exception.Message)"
    exit 1
}

# Write portable wrapper launcher(s)
$InstalledPath = $null
$PosixProjectDir = if ($IsWin) { $ProjectDir.Replace('\', '/') } else { $ProjectDir }
$QuotedPosixProjectDir = Escape-PosixSingleQuote -Value $PosixProjectDir
$QuotedPosixMainScript = Escape-PosixSingleQuote -Value $MainScript

$PosixWrapperLines = @(
    '#!/usr/bin/env sh',
    'set -eu',
    '',
    "PROJECT_DIR=$QuotedPosixProjectDir",
    "MAIN_SCRIPT=$QuotedPosixMainScript",
    'VENV_DIR="$PROJECT_DIR/venv"',
    '',
    'if [ -x "$VENV_DIR/bin/python3" ]; then',
    '    PYTHON_BIN="$VENV_DIR/bin/python3"',
    'elif [ -x "$VENV_DIR/bin/python" ]; then',
    '    PYTHON_BIN="$VENV_DIR/bin/python"',
    'elif [ -x "$VENV_DIR/Scripts/python.exe" ]; then',
    '    PYTHON_BIN="$VENV_DIR/Scripts/python.exe"',
    'else',
    '    printf ''%s\n'' "Error: Virtual environment not found at $VENV_DIR. Please re-run install.ps1." >&2',
    '    exit 1',
    'fi',
    '',
    'if [ ! -f "$PROJECT_DIR/$MAIN_SCRIPT" ]; then',
    '    printf ''%s\n'' "Error: $MAIN_SCRIPT not found at $PROJECT_DIR/$MAIN_SCRIPT. Please re-run install.ps1." >&2',
    '    exit 1',
    'fi',
    '',
    'exec "$PYTHON_BIN" "$PROJECT_DIR/$MAIN_SCRIPT" ${1+"$@"}'
)
$PosixWrapperContent = ($PosixWrapperLines -join "`n") + "`n"

if ($IsWin) {
    $CmdWrapperPath = Join-Path $InstallDir ($ScriptName + '.cmd')
    $ShWrapperPath = Join-Path $InstallDir $ScriptName

    if (-not (Test-TargetNotDirectory -TargetPath $CmdWrapperPath)) {
        exit 1
    }
    if (-not (Test-TargetNotDirectory -TargetPath $ShWrapperPath)) {
        exit 1
    }

    $EscapedProjectDir = Escape-BatchValue -Value $ProjectDir
    $EscapedMainScript = Escape-BatchValue -Value $MainScript
    $NeedsUtf8CodePage = $ProjectDir -match '[^\x00-\x7F]'

    $CmdLines = New-Object System.Collections.Generic.List[string]
    $CmdLines.Add('@echo off')
    $CmdLines.Add('setlocal')
    if ($NeedsUtf8CodePage) {
        $CmdLines.Add('set "_AATT_CP="')
        $CmdLines.Add('for /f "tokens=2 delims=:." %%i in (''chcp'') do set "_AATT_CP=%%i"')
        $CmdLines.Add('chcp 65001 >nul')
    }
    $CmdLines.Add("set ""PROJECT_DIR=$EscapedProjectDir""")
    $CmdLines.Add("set ""MAIN_SCRIPT=$EscapedMainScript""")
    $CmdLines.Add('set "VENV_PYTHON=%PROJECT_DIR%\venv\Scripts\python.exe"')
    $CmdLines.Add('if not exist "%VENV_PYTHON%" goto :missing_venv')
    $CmdLines.Add('if not exist "%PROJECT_DIR%\%MAIN_SCRIPT%" goto :missing_main')
    $CmdLines.Add('"%VENV_PYTHON%" "%PROJECT_DIR%\%MAIN_SCRIPT%" %*')
    $CmdLines.Add('set "_AATT_EXIT=%ERRORLEVEL%"')
    if ($NeedsUtf8CodePage) {
        $CmdLines.Add('if defined _AATT_CP chcp %_AATT_CP% >nul 2>&1')
    }
    $CmdLines.Add('exit /b %_AATT_EXIT%')
    $CmdLines.Add('')
    $CmdLines.Add(':missing_venv')
    $CmdLines.Add('echo Error: Virtual environment not found at "%PROJECT_DIR%\venv". Please re-run install.ps1. 1>&2')
    if ($NeedsUtf8CodePage) {
        $CmdLines.Add('if defined _AATT_CP chcp %_AATT_CP% >nul 2>&1')
    }
    $CmdLines.Add('exit /b 1')
    $CmdLines.Add('')
    $CmdLines.Add(':missing_main')
    $CmdLines.Add('echo Error: %MAIN_SCRIPT% not found at "%PROJECT_DIR%\%MAIN_SCRIPT%". Please re-run install.ps1. 1>&2')
    if ($NeedsUtf8CodePage) {
        $CmdLines.Add('if defined _AATT_CP chcp %_AATT_CP% >nul 2>&1')
    }
    $CmdLines.Add('exit /b 1')

    $CmdContent = ($CmdLines -join "`r`n") + "`r`n"
    [System.IO.File]::WriteAllText($CmdWrapperPath, $CmdContent, $Utf8NoBom)
    # Also install a POSIX sh shim for Git Bash / MSYS2 users on Windows
    [System.IO.File]::WriteAllText($ShWrapperPath, $PosixWrapperContent, $Utf8NoBom)

    $InstalledPath = $CmdWrapperPath

    # Update persistent User PATH (no Administrator privileges required)
    $UserPathUpdated = $false
    try {
        $currentUserPath = [Environment]::GetEnvironmentVariable('Path', 'User')
        if (-not (Test-DirInPathString -DirPath $InstallDir -PathString $currentUserPath -Separator ';' -IsWindowsOS $true)) {
            $newUserPath = if ([string]::IsNullOrWhiteSpace($currentUserPath)) {
                $InstallDir
            } else {
                $currentUserPath.TrimEnd(';') + ';' + $InstallDir
            }
            [Environment]::SetEnvironmentVariable('Path', $newUserPath, 'User')
            $UserPathUpdated = $true
        }
    } catch {
        Write-ErrLine "[WARN] Could not update persistent User PATH: $($_.Exception.Message)"
        Write-ErrLine "       Add '$InstallDir' to your User PATH environment variable manually."
    }

    # Update current session PATH so the command works immediately
    if (-not (Test-DirInPathString -DirPath $InstallDir -PathString $env:Path -Separator ';' -IsWindowsOS $true)) {
        $env:Path = if ([string]::IsNullOrWhiteSpace($env:Path)) {
            $InstallDir
        } else {
            $env:Path.TrimEnd(';') + ';' + $InstallDir
        }
    }

    # Remove legacy alias in the current session if present
    if (Get-Alias -Name $ScriptName -ErrorAction SilentlyContinue) {
        Remove-Item -Path ("Alias:" + $ScriptName) -Force -ErrorAction SilentlyContinue
    }
} else {
    $ShWrapperPath = Join-Path $InstallDir $ScriptName
    if (-not (Test-TargetNotDirectory -TargetPath $ShWrapperPath)) {
        exit 1
    }

    [System.IO.File]::WriteAllText($ShWrapperPath, $PosixWrapperContent, $Utf8NoBom)
    $chmodRes = Invoke-NativeCommand -FilePath 'chmod' -Arguments @('755', $ShWrapperPath) -Quiet
    if ($chmodRes.ExitCode -ne 0) {
        Write-ErrLine "[ERROR] Failed to mark $ShWrapperPath as executable."
        exit 1
    }

    $InstalledPath = $ShWrapperPath
    $UserPathUpdated = $false
}

Write-Host "[OK] Installation completed successfully."
Write-Host "Command installed at: $InstalledPath"

if ($IsWin) {
    if ($UserPathUpdated) {
        Write-Host "[OK] Added $InstallDir to your User PATH (new terminals will pick it up automatically)."
    }

    $legacyProfiles = @(Find-LegacyProfileAliases -UserHome $UserHome)
    foreach ($legacyProfile in $legacyProfiles) {
        Write-Host ""
        Write-Host "[WARN] Legacy 'Set-Alias $ScriptName' entry detected in: $legacyProfile"
        Write-Host "       Remove that line so it does not shadow the newly installed command in future sessions."
    }
} else {
    if (-not (Test-DirInPathString -DirPath $InstallDir -PathString $env:PATH -Separator ':' -IsWindowsOS $false)) {
        Write-Host ""
        Write-Host "[WARN] $InstallDir is not currently in your PATH."
        Write-Host "       Add it to your shell profile:"
        Write-Host ('       export PATH="{0}:$PATH"' -f $InstallDir)
    }
}

$resolvedCmd = Get-Command -Name $ScriptName -ErrorAction SilentlyContinue
if ($null -ne $resolvedCmd) {
    $resolvedSource = if ($resolvedCmd.PSObject.Properties['Source'] -and -not [string]::IsNullOrWhiteSpace([string]$resolvedCmd.Source)) {
        [string]$resolvedCmd.Source
    } else {
        [string]$resolvedCmd.Name
    }
    $normResolved = Normalize-PathForCompare -PathValue $resolvedSource -IsWindowsOS $IsWin
    $normInstalled = Normalize-PathForCompare -PathValue $InstalledPath -IsWindowsOS $IsWin
    if ($normResolved -ne $normInstalled) {
        Write-Host ""
        Write-Host "[WARN] Another '$ScriptName' was found earlier in command resolution: $resolvedSource ($($resolvedCmd.CommandType))"
        Write-Host "       It may shadow the newly installed wrapper at: $InstalledPath"
    }
}

Write-Host ""
Write-Host "You can now use the tool globally by running:"
Write-Host "    $ScriptName --help"
Write-Host "    $ScriptName --url https://example.com --engine HybridAnalysis"
Write-Host ""
Write-Host "Note: If you encounter any issues, ensure:"
Write-Host "- The virtual environment exists at $VenvDir."
Write-Host "- The .env file at $EnvFilePath contains the required API keys."
