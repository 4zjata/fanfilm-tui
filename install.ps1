<#
.SYNOPSIS
    Single-file Windows installer for FanFilm TUI.
.DESCRIPTION
    Installs uv, Python 3.12+, ffmpeg, ffprobe, mpv, FanFilm TUI (including
    yt-dlp and all locked Python dependencies), creates a global `fanfilm-tui`
    command on PATH, optionally creates a Start Menu shortcut, and verifies the
    installation with `fanfilm-tui --check`.
.PARAMETER InstallDir
    Target directory when cloning/downloading FanFilm TUI outside an existing
    repository checkout. Defaults to %LOCALAPPDATA%\Programs\fanfilm-tui.
.PARAMETER RepoUrl
    Git repository URL used when installing outside a local checkout.
.PARAMETER Branch
    Git branch or archive ref to download when installing outside a local checkout.
.PARAMETER WithQBittorrent
    Also install qBittorrent via winget (optional, for torrent streaming/downloads).
.PARAMETER NoShortcut
    Skip creating the Start Menu shortcut.
.PARAMETER SkipCheck
    Skip running `fanfilm-tui --check` at the end of installation.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "Programs\fanfilm-tui"),
    [string]$RepoUrl = "https://github.com/4zjata/fanfilm-tui.git",
    [string]$Branch = "main",
    [switch]$WithQBittorrent,
    [switch]$NoShortcut,
    [switch]$SkipCheck
)

$ErrorActionPreference = "Stop"

# Ensure TLS 1.2 for Windows PowerShell 5.1 downloads.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch {
}

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "  [OK] $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "  [WARN] $Message" -ForegroundColor Yellow
}

function Refresh-SessionPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $parts = @()
    foreach ($chunk in @($machinePath, $userPath, $env:Path)) {
        if (-not [string]::IsNullOrWhiteSpace($chunk)) {
            foreach ($entry in ($chunk -split ";")) {
                $trimmed = $entry.Trim()
                if (-not [string]::IsNullOrWhiteSpace($trimmed)) {
                    $parts += $trimmed
                }
            }
        }
    }
    $seen = @{}
    $unique = @()
    foreach ($p in $parts) {
        $key = $p.TrimEnd("\").ToLowerInvariant()
        if (-not $seen.ContainsKey($key)) {
            $seen[$key] = $true
            $unique += $p
        }
    }
    $env:Path = $unique -join ";"
}

function Add-UserPath {
    param([string]$Directory)
    if ([string]::IsNullOrWhiteSpace($Directory) -or -not (Test-Path -LiteralPath $Directory -PathType Container)) {
        return
    }
    $resolved = (Resolve-Path -LiteralPath $Directory).Path.TrimEnd("\")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $entries = @()
    if (-not [string]::IsNullOrWhiteSpace($userPath)) {
        $entries = @($userPath -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
    }
    $alreadyInUser = $false
    foreach ($entry in $entries) {
        if ($entry.TrimEnd("\").ToLowerInvariant() -eq $resolved.ToLowerInvariant()) {
            $alreadyInUser = $true
            break
        }
    }
    if (-not $alreadyInUser) {
        $newUserPath = if ($entries.Count -gt 0) { ($entries + $resolved) -join ";" } else { $resolved }
        [Environment]::SetEnvironmentVariable("Path", $newUserPath, "User")
        Write-Ok "Added to User PATH: $resolved"
    }

    $sessionEntries = @($env:Path -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
    $alreadyInSession = $false
    foreach ($entry in $sessionEntries) {
        if ($entry.TrimEnd("\").ToLowerInvariant() -eq $resolved.ToLowerInvariant()) {
            $alreadyInSession = $true
            break
        }
    }
    if (-not $alreadyInSession) {
        $env:Path = "$resolved;$env:Path"
    }
}

function Test-HasCommand {
    param([string]$Name)
    return [bool](Get-Command -Name $Name -ErrorAction SilentlyContinue)
}

function Find-ToolExecutable {
    param(
        [string]$Name,
        [string[]]$ExtraNames = @()
    )

    $candidates = @($Name) + $ExtraNames
    foreach ($candidate in $candidates) {
        $cmd = Get-Command -Name $candidate -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source -PathType Leaf)) {
            return $cmd.Source
        }
    }

    $searchRoots = @(
        (Join-Path $env:USERPROFILE ".local\bin"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"),
        (Join-Path $env:USERPROFILE "scoop\shims"),
        (Join-Path $env:LOCALAPPDATA "Programs\ffmpeg"),
        (Join-Path $env:LOCALAPPDATA "Programs\mpv"),
        "C:\Tools\mpv",
        "C:\Program Files\mpv",
        "C:\Program Files\MPV.NET",
        "C:\Program Files\qBittorrent"
    )

    $exeNames = @()
    foreach ($candidate in $candidates) {
        if ($candidate.EndsWith(".exe") -or $candidate.EndsWith(".com")) {
            $exeNames += $candidate
        } else {
            $exeNames += "$candidate.exe"
        }
    }

    foreach ($root in $searchRoots) {
        if ([string]::IsNullOrWhiteSpace($root) -or -not (Test-Path -LiteralPath $root -PathType Container)) {
            continue
        }
        foreach ($exeName in $exeNames) {
            $direct = Join-Path $root $exeName
            if (Test-Path -LiteralPath $direct -PathType Leaf) {
                return $direct
            }
        }
        $found = Get-ChildItem -LiteralPath $root -Recurse -File -Include $exeNames -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) {
            return $found.FullName
        }
    }
    return $null
}

function Invoke-WingetInstall {
    param(
        [string]$PackageId,
        [string]$Label
    )
    if (-not (Test-HasCommand "winget")) {
        return $false
    }
    Write-Host "  Installing $Label via winget ($PackageId)..." -ForegroundColor Gray
    $args = @(
        "install",
        "--id", $PackageId,
        "--exact",
        "--accept-package-agreements",
        "--accept-source-agreements",
        "--disable-interactivity"
    )
    try {
        & winget @args
        Refresh-SessionPath
        return $true
    } catch {
        Write-Warn "winget install failed for ${PackageId}: $($_.Exception.Message)"
        return $false
    }
}

function Invoke-DownloadFile {
    param(
        [string]$Url,
        [string]$Destination
    )
    $parent = Split-Path -Path $Destination -Parent
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $headers = @{ "User-Agent" = "fanfilm-tui-installer" }
    Invoke-WebRequest -Uri $Url -OutFile $Destination -Headers $headers -UseBasicParsing
}

function Ensure-Uv {
    Write-Step "Checking uv (Python package & runtime manager)"
    $uvExe = Find-ToolExecutable -Name "uv"
    if (-not $uvExe) {
        $null = Invoke-WingetInstall -PackageId "astral-sh.uv" -Label "uv"
        $uvExe = Find-ToolExecutable -Name "uv"
    }
    if (-not $uvExe) {
        Write-Host "  Installing uv via official PowerShell installer..." -ForegroundColor Gray
        Invoke-RestMethod -Uri "https://astral.sh/uv/install.ps1" -UseBasicParsing | Invoke-Expression
        Refresh-SessionPath
        Add-UserPath (Join-Path $env:USERPROFILE ".local\bin")
        $uvExe = Find-ToolExecutable -Name "uv"
    }
    if (-not $uvExe) {
        throw "Failed to install 'uv'. Install it manually from https://docs.astral.sh/uv/ and re-run this script."
    }
    Add-UserPath (Split-Path -Path $uvExe -Parent)
    Write-Ok "uv found: $uvExe"
    return $uvExe
}

function Ensure-Python312 {
    param([string]$UvExe)
    Write-Step "Checking Python 3.12+ via uv"
    $found = $null
    try {
        $found = & $UvExe python find ">=3.12" 2>$null
    } catch {
        $found = $null
    }
    if (-not $found) {
        Write-Host "  Installing Python 3.12 via uv..." -ForegroundColor Gray
        & $UvExe python install 3.12
        if ($LASTEXITCODE -ne 0) {
            throw "uv failed to install Python 3.12."
        }
        $found = & $UvExe python find ">=3.12"
    }
    Write-Ok "Python ready: $found"
}

function Ensure-Ffmpeg {
    Write-Step "Checking ffmpeg and ffprobe"
    $ffmpegExe = Find-ToolExecutable -Name "ffmpeg"
    $ffprobeExe = Find-ToolExecutable -Name "ffprobe"

    if (-not ($ffmpegExe -and $ffprobeExe)) {
        $null = Invoke-WingetInstall -PackageId "Gyan.FFmpeg" -Label "FFmpeg"
        $ffmpegExe = Find-ToolExecutable -Name "ffmpeg"
        $ffprobeExe = Find-ToolExecutable -Name "ffprobe"
    }

    if (-not ($ffmpegExe -and $ffprobeExe) -and (Test-HasCommand "scoop")) {
        Write-Host "  Installing ffmpeg via scoop..." -ForegroundColor Gray
        & scoop install ffmpeg
        Refresh-SessionPath
        $ffmpegExe = Find-ToolExecutable -Name "ffmpeg"
        $ffprobeExe = Find-ToolExecutable -Name "ffprobe"
    }

    if (-not ($ffmpegExe -and $ffprobeExe)) {
        Write-Host "  Downloading FFmpeg essentials build from gyan.dev..." -ForegroundColor Gray
        $ffmpegRoot = Join-Path $env:LOCALAPPDATA "Programs\ffmpeg"
        $tempZip = Join-Path $env:TEMP ("ffmpeg-" + [Guid]::NewGuid().ToString("N") + ".zip")
        $tempExtract = Join-Path $env:TEMP ("ffmpeg-extract-" + [Guid]::NewGuid().ToString("N"))
        try {
            Invoke-DownloadFile -Url "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -Destination $tempZip
            Expand-Archive -LiteralPath $tempZip -DestinationPath $tempExtract -Force
            $binParent = Get-ChildItem -LiteralPath $tempExtract -Recurse -File -Filter "ffmpeg.exe" | Select-Object -First 1
            if (-not $binParent) {
                throw "ffmpeg.exe not found inside downloaded archive."
            }
            if (Test-Path -LiteralPath $ffmpegRoot) {
                Remove-Item -LiteralPath $ffmpegRoot -Recurse -Force
            }
            New-Item -ItemType Directory -Path $ffmpegRoot -Force | Out-Null
            $sourceRoot = Split-Path -Path (Split-Path -Path $binParent.FullName -Parent) -Parent
            Copy-Item -Path (Join-Path $sourceRoot "*") -Destination $ffmpegRoot -Recurse -Force
            Add-UserPath (Join-Path $ffmpegRoot "bin")
        } finally {
            Remove-Item -LiteralPath $tempZip -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $tempExtract -Recurse -Force -ErrorAction SilentlyContinue
        }
        $ffmpegExe = Find-ToolExecutable -Name "ffmpeg"
        $ffprobeExe = Find-ToolExecutable -Name "ffprobe"
    }

    if (-not ($ffmpegExe -and $ffprobeExe)) {
        throw "Failed to install ffmpeg and ffprobe."
    }

    Add-UserPath (Split-Path -Path $ffmpegExe -Parent)
    Add-UserPath (Split-Path -Path $ffprobeExe -Parent)
    Write-Ok "ffmpeg found:  $ffmpegExe"
    Write-Ok "ffprobe found: $ffprobeExe"
}

function Ensure-Mpv {
    Write-Step "Checking mpv media player"
    $mpvExe = Find-ToolExecutable -Name "mpv" -ExtraNames @("mpv.exe", "mpv.com")

    if (-not $mpvExe) {
        $null = Invoke-WingetInstall -PackageId "mpv-player.mpv-CI.MSVC" -Label "mpv (official CI portable)"
        $mpvExe = Find-ToolExecutable -Name "mpv" -ExtraNames @("mpv.exe", "mpv.com")
    }

    if (-not $mpvExe) {
        $null = Invoke-WingetInstall -PackageId "shinchiro.mpv" -Label "mpv (shinchiro build)"
        $mpvExe = Find-ToolExecutable -Name "mpv" -ExtraNames @("mpv.exe", "mpv.com")
    }

    if (-not $mpvExe -and (Test-HasCommand "scoop")) {
        Write-Host "  Installing mpv via scoop..." -ForegroundColor Gray
        & scoop install mpv
        Refresh-SessionPath
        $mpvExe = Find-ToolExecutable -Name "mpv" -ExtraNames @("mpv.exe", "mpv.com")
    }

    if (-not $mpvExe) {
        Write-Host "  Downloading latest mpv Windows ZIP release from GitHub..." -ForegroundColor Gray
        $mpvRoot = Join-Path $env:LOCALAPPDATA "Programs\mpv"
        $tempZip = Join-Path $env:TEMP ("mpv-" + [Guid]::NewGuid().ToString("N") + ".zip")
        try {
            $headers = @{ "User-Agent" = "fanfilm-tui-installer" }
            $release = Invoke-RestMethod -Uri "https://api.github.com/repos/mpv-player/mpv/releases/latest" -Headers $headers -UseBasicParsing
            $asset = $release.assets | Where-Object { $_.name -match "x86_64-pc-windows-msvc.*\.zip$" } | Select-Object -First 1
            if (-not $asset) {
                throw "Could not find Windows MSVC zip asset in latest mpv release."
            }
            Invoke-DownloadFile -Url $asset.browser_download_url -Destination $tempZip
            if (Test-Path -LiteralPath $mpvRoot) {
                Remove-Item -LiteralPath $mpvRoot -Recurse -Force
            }
            New-Item -ItemType Directory -Path $mpvRoot -Force | Out-Null
            Expand-Archive -LiteralPath $tempZip -DestinationPath $mpvRoot -Force
            $mpvBinary = Get-ChildItem -LiteralPath $mpvRoot -Recurse -File -Filter "mpv.exe" | Select-Object -First 1
            if ($mpvBinary) {
                Add-UserPath (Split-Path -Path $mpvBinary.FullName -Parent)
            }
        } finally {
            Remove-Item -LiteralPath $tempZip -Force -ErrorAction SilentlyContinue
        }
        $mpvExe = Find-ToolExecutable -Name "mpv" -ExtraNames @("mpv.exe", "mpv.com")
    }

    if (-not $mpvExe) {
        throw "Failed to install mpv."
    }

    Add-UserPath (Split-Path -Path $mpvExe -Parent)
    Write-Ok "mpv found: $mpvExe"
}

function Ensure-QBittorrent {
    Write-Step "Checking qBittorrent (optional torrent engine)"
    $qbExe = Find-ToolExecutable -Name "qbittorrent"
    if (-not $qbExe) {
        $null = Invoke-WingetInstall -PackageId "qBittorrent.qBittorrent" -Label "qBittorrent"
        $qbExe = Find-ToolExecutable -Name "qbittorrent"
    }
    if ($qbExe) {
        Write-Ok "qBittorrent found: $qbExe"
    } else {
        Write-Warn "qBittorrent was not installed automatically. You can install it later from https://www.qbittorrent.org/."
    }
}

function Test-IsFanFilmRepo {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Container)) {
        return $false
    }
    $pyproject = Join-Path $Path "pyproject.toml"
    $entry = Join-Path $Path "fanfilm_tui.py"
    return ((Test-Path -LiteralPath $pyproject -PathType Leaf) -and (Test-Path -LiteralPath $entry -PathType Leaf))
}

function Resolve-AppDirectory {
    Write-Step "Locating FanFilm TUI source directory"
    if (-not [string]::IsNullOrWhiteSpace($PSScriptRoot) -and (Test-IsFanFilmRepo $PSScriptRoot)) {
        Write-Ok "Using script repository: $PSScriptRoot"
        return (Resolve-Path -LiteralPath $PSScriptRoot).Path
    }

    $cwd = (Get-Location).Path
    if (Test-IsFanFilmRepo $cwd) {
        Write-Ok "Using current directory repository: $cwd"
        return $cwd
    }

    $target = $InstallDir
    $hasGit = Test-HasCommand "git"

    if (Test-IsFanFilmRepo $target) {
        Write-Ok "Existing installation found at: $target"
        if ($hasGit -and (Test-Path -LiteralPath (Join-Path $target ".git") -PathType Container)) {
            Write-Host "  Checking for git updates..." -ForegroundColor Gray
            try {
                & git -C $target pull --ff-only
            } catch {
                Write-Warn "Could not fast-forward git repository; continuing with existing files."
            }
        }
        return (Resolve-Path -LiteralPath $target).Path
    }

    $parent = Split-Path -Path $target -Parent
    if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }

    if ($hasGit) {
        Write-Host "  Cloning $RepoUrl ($Branch) into $target..." -ForegroundColor Gray
        & git clone --branch $Branch $RepoUrl $target
        if ($LASTEXITCODE -ne 0) {
            throw "git clone failed."
        }
    } else {
        Write-Host "  git not found; downloading source archive ($Branch) into $target..." -ForegroundColor Gray
        $archiveBase = $RepoUrl -replace "\.git$", ""
        $zipUrl = "$archiveBase/archive/refs/heads/$Branch.zip"
        $tempZip = Join-Path $env:TEMP ("fanfilm-src-" + [Guid]::NewGuid().ToString("N") + ".zip")
        $tempExtract = Join-Path $env:TEMP ("fanfilm-src-extract-" + [Guid]::NewGuid().ToString("N"))
        try {
            Invoke-DownloadFile -Url $zipUrl -Destination $tempZip
            Expand-Archive -LiteralPath $tempZip -DestinationPath $tempExtract -Force
            $innerDir = Get-ChildItem -LiteralPath $tempExtract -Directory | Select-Object -First 1
            if (-not $innerDir) {
                throw "Downloaded source archive was empty."
            }
            if (Test-Path -LiteralPath $target) {
                Remove-Item -LiteralPath $target -Recurse -Force
            }
            Move-Item -LiteralPath $innerDir.FullName -Destination $target
        } finally {
            Remove-Item -LiteralPath $tempZip -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $tempExtract -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    if (-not (Test-IsFanFilmRepo $target)) {
        throw "Expected FanFilm TUI files were not found in $target."
    }
    Write-Ok "Source ready: $target"
    return (Resolve-Path -LiteralPath $target).Path
}

function Install-FanFilmEnvironment {
    param(
        [string]$UvExe,
        [string]$AppDir
    )
    Write-Step "Syncing Python dependencies and yt-dlp with uv"
    Push-Location -LiteralPath $AppDir
    try {
        if (Test-Path -LiteralPath (Join-Path $AppDir "uv.lock") -PathType Leaf) {
            & $UvExe sync --frozen
        } else {
            & $UvExe sync
        }
        if ($LASTEXITCODE -ne 0) {
            throw "uv sync failed with exit code $LASTEXITCODE."
        }
    } finally {
        Pop-Location
    }

    $venvScripts = Join-Path $AppDir ".venv\Scripts"
    $tuiExe = Join-Path $venvScripts "fanfilm-tui.exe"
    $ytdlpExe = Join-Path $venvScripts "yt-dlp.exe"
    if (-not (Test-Path -LiteralPath $tuiExe -PathType Leaf)) {
        throw "fanfilm-tui.exe was not created at $tuiExe"
    }
    Write-Ok "Environment synced: $tuiExe"
    if (Test-Path -LiteralPath $ytdlpExe -PathType Leaf) {
        Write-Ok "yt-dlp installed: $ytdlpExe"
    } else {
        Write-Warn "yt-dlp.exe was not found in $venvScripts"
    }
    return $venvScripts
}

function Install-GlobalLauncher {
    param(
        [string]$AppDir,
        [string]$VenvScripts
    )
    Write-Step "Creating global 'fanfilm-tui' command shim"
    $shimDir = Join-Path $env:USERPROFILE ".local\bin"
    if (-not (Test-Path -LiteralPath $shimDir)) {
        New-Item -ItemType Directory -Path $shimDir -Force | Out-Null
    }
    $cmdPath = Join-Path $shimDir "fanfilm-tui.cmd"
    $tuiExe = Join-Path $VenvScripts "fanfilm-tui.exe"
    $cmdContent = @(
        "@echo off",
        "setlocal",
        "set `"PATH=$VenvScripts;%PATH%`"",
        "`"$tuiExe`" %*"
    ) -join "`r`n"
    Set-Content -LiteralPath $cmdPath -Value $cmdContent -Encoding Ascii
    Add-UserPath $shimDir
    Write-Ok "Command installed: $cmdPath"

    if (-not $NoShortcut) {
        try {
            $startMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
            $shortcutPath = Join-Path $startMenuDir "FanFilm TUI.lnk"
            $wsh = New-Object -ComObject WScript.Shell
            $shortcut = $wsh.CreateShortcut($shortcutPath)
            $wtExe = Find-ToolExecutable -Name "wt"
            if ($wtExe) {
                $shortcut.TargetPath = $wtExe
                $shortcut.Arguments = "cmd.exe /c `"$cmdPath`""
            } else {
                $shortcut.TargetPath = "cmd.exe"
                $shortcut.Arguments = "/c `"$cmdPath`""
            }
            $shortcut.WorkingDirectory = $AppDir
            $shortcut.Description = "FanFilm TUI"
            $shortcut.Save()
            Write-Ok "Start Menu shortcut created: $shortcutPath"
        } catch {
            Write-Warn "Could not create Start Menu shortcut: $($_.Exception.Message)"
        }
    }

    return $cmdPath
}

function Verify-Installation {
    param(
        [string]$CmdPath
    )
    Write-Step "Verifying installation (fanfilm-tui --check)"
    $raw = & $CmdPath --check 2>&1
    $exitCode = $LASTEXITCODE

    $text = ($raw | Out-String).Trim()
    try {
        $report = $text | ConvertFrom-Json
    } catch {
        Write-Host $text
        throw "Verification command did not return valid JSON (exit code $exitCode)."
    }

    Write-Host ("  Version:    {0}" -f $report.version)
    Write-Host ("  Providers:  {0}" -f $report.providers)
    Write-Host ("  Resolvers:  {0} (+ {1} local)" -f $report.resolvers, $report.local_resolvers)
    Write-Host ("  Profile:    {0}" -f $report.profile)
    Write-Host ("  Tools:      mpv={0}, ffmpeg={1}, ffprobe={2}, yt-dlp={3}" -f `
        $report.tools.mpv, $report.tools.ffmpeg, $report.tools.ffprobe, $report.tools.'yt-dlp')

    if (-not $report.ok -or $exitCode -ne 0) {
        throw "fanfilm-tui --check reported errors: $($report.errors -join '; ')"
    }
    if (-not ($report.tools.mpv -and $report.tools.ffmpeg -and $report.tools.ffprobe -and $report.tools.'yt-dlp')) {
        Write-Warn "One or more external tools were not detected on PATH. Open a new terminal and run 'fanfilm-tui --check'."
    } else {
        Write-Ok "All checks passed!"
    }
}

# --- Main ---
Write-Host "FanFilm TUI Windows Installer" -ForegroundColor Magenta
Refresh-SessionPath

$uvExe = Ensure-Uv
Ensure-Python312 -UvExe $uvExe
Ensure-Ffmpeg
Ensure-Mpv
if ($WithQBittorrent) {
    Ensure-QBittorrent
}
$appDir = Resolve-AppDirectory
$venvScripts = Install-FanFilmEnvironment -UvExe $uvExe -AppDir $appDir
$cmdPath = Install-GlobalLauncher -AppDir $appDir -VenvScripts $venvScripts

if (-not $SkipCheck) {
    Verify-Installation -CmdPath $cmdPath
}

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
Write-Host "  Run: fanfilm-tui" -ForegroundColor White
Write-Host "  (If 'fanfilm-tui' is not recognized in an already-open terminal, open a new terminal or run: `"$cmdPath`")" -ForegroundColor Gray
if (-not $WithQBittorrent) {
    Write-Host "  Optional: re-run with -WithQBittorrent if you want qBittorrent for torrent playback." -ForegroundColor Gray
}
