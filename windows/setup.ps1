# Perspective Cuts — Windows fork.
# Originally created by Taylor Arndt — https://github.com/taylorarndt/perspective-cuts
# Windows fork: https://github.com/pasThal/perspective-cuts_win
#
# setup.ps1 — Install Swift for Windows and build perspective-cuts.
#
# Usage:
#   .\windows\setup.ps1                # check + build
#   .\windows\setup.ps1 -InstallSwift  # also install Swift if missing
#   .\windows\setup.ps1 -SkipBuild     # only check the toolchain
#
# What this does NOT do:
#   - Install Apple's `shortcuts` CLI (impossible on Windows).
#   - Sign or import .shortcut files.
#
# What it DOES do:
#   - Detect Swift on PATH; optionally install via winget if missing.
#   - Run `swift build` from the repo root.
#   - Surface common build errors.

[CmdletBinding()]
param(
    [switch]$InstallSwift,
    [switch]$SkipBuild,
    [switch]$Release
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Write-Section($text) {
    Write-Host ""
    Write-Host "=== $text ===" -ForegroundColor Cyan
}

# --- Swift toolchain check ---
Write-Section "Toolchain check"

$swift = Get-Command swift -ErrorAction SilentlyContinue
if ($swift) {
    $version = (& swift --version 2>&1) -join " "
    Write-Host "Swift: $version" -ForegroundColor Green
} else {
    Write-Host "Swift not found on PATH." -ForegroundColor Yellow
    if ($InstallSwift) {
        Write-Host "Attempting to install via winget..."
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if (-not $winget) {
            Write-Host "winget is not available. Install Swift manually from:" -ForegroundColor Yellow
            Write-Host "  https://www.swift.org/install/windows/"
            exit 1
        }
        # Swift.Toolchain is the official package id (Swift 5.9+ on Windows).
        winget install --id Swift.Toolchain --accept-source-agreements --accept-package-agreements
        Write-Host ""
        Write-Host "Swift installed. Open a NEW PowerShell window and re-run this script." -ForegroundColor Green
        Write-Host "(The current shell won't see the updated PATH until restarted.)"
        exit 0
    } else {
        Write-Host ""
        Write-Host "To install Swift:" -ForegroundColor Yellow
        Write-Host "  1. Run: .\windows\setup.ps1 -InstallSwift"
        Write-Host "  2. Or download manually from: https://www.swift.org/install/windows/"
        Write-Host ""
        Write-Host "You can still use the Python helper without Swift:"
        Write-Host "  python .\windows\pcuts.py actions"
        Write-Host "  python .\windows\pcuts.py lint Examples\hello-world.perspective"
        exit 1
    }
}

# Note about Visual Studio prerequisite (Swift on Windows links the MSVC runtime).
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (-not (Test-Path $vswhere)) {
    Write-Host ""
    Write-Host "Note: Swift on Windows requires Visual Studio 2019/2022 with the" -ForegroundColor Yellow
    Write-Host "      'Desktop development with C++' workload. If the build fails"
    Write-Host "      with link errors about libcmt or vcruntime, install it from:"
    Write-Host "      https://visualstudio.microsoft.com/downloads/"
}

# --- Build ---
if ($SkipBuild) {
    Write-Host "Skipping build (-SkipBuild)." -ForegroundColor Yellow
    exit 0
}

Write-Section "Building"
Push-Location $RepoRoot
try {
    $config = if ($Release) { "release" } else { "debug" }
    Write-Host "swift build -c $config"
    swift build -c $config
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "Build failed. Common causes on Windows:" -ForegroundColor Yellow
        Write-Host "  - Missing 'Desktop development with C++' workload in Visual Studio"
        Write-Host "  - Stale .build directory: try 'Remove-Item -Recurse .build' and retry"
        Write-Host "  - Swift toolchain version mismatch (need 5.9+ on Windows)"
        exit $LASTEXITCODE
    }
    Write-Host ""
    Write-Host "Build succeeded." -ForegroundColor Green

    $binary = Join-Path $RepoRoot ".build\$config\perspective-cuts.exe"
    if (Test-Path $binary) {
        Write-Host "Binary: $binary"
        Write-Host ""
        Write-Host "Try it:" -ForegroundColor Cyan
        Write-Host "  & '$binary' --help"
        Write-Host "  & '$binary' actions"
        Write-Host "  & '$binary' validate Examples\hello-world.perspective"
        Write-Host "  & '$binary' compile  Examples\hello-world.perspective"
    }
} finally {
    Pop-Location
}
