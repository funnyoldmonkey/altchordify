<#
.SYNOPSIS
    Bump AltChordify semantic version in VERSION and pyproject.toml, and print git release commands.
.EXAMPLE
    .\scripts\bump_version.ps1 -Version 1.0.1
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Version
)

$ErrorActionPreference = "Stop"
if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "Version must follow X.Y.Z semantic versioning (e.g. 1.0.1). Got: $Version"
}

$RootDir = Split-Path -Parent $PSScriptRoot
$VersionFile = Join-Path $RootDir "VERSION"
$PyProjectFile = Join-Path $RootDir "pyproject.toml"

Set-Content -Path $VersionFile -Value $Version -Encoding utf8 -NoNewline
Add-Content -Path $VersionFile -Value "" -Encoding utf8

$Toml = Get-Content -Path $PyProjectFile -Raw -Encoding utf8
$Toml = $Toml -replace '(?m)^version\s*=\s*"[^"]+"', "version = `"$Version`""
Set-Content -Path $PyProjectFile -Value $Toml -Encoding utf8 -NoNewline

Write-Host "Updated VERSION and pyproject.toml to $Version" -ForegroundColor Green
Write-Host ""
Write-Host "Run these commands to commit, tag, and trigger the GitHub Release build:" -ForegroundColor Cyan
Write-Host "  git add VERSION pyproject.toml"
Write-Host "  git commit -m `"Release v$Version`""
Write-Host "  git tag v$Version"
Write-Host "  git push origin main --tags"
