<#
.SYNOPSIS
    Build AltChordify unpacked folder (dist\AltChordify\) and Windows Installer (installer\output\).
#>
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
$VenvPyInstaller = Join-Path $RootDir ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $VenvPython)) {
    $VenvPython = "python"
    $VenvPyInstaller = "pyinstaller"
}

$Version = (Get-Content (Join-Path $RootDir "VERSION") -Raw).Trim()
Write-Host "=== Building AltChordify v$Version ===" -ForegroundColor Green

Write-Host "[1/4] Generating logo & icon assets..." -ForegroundColor Cyan
& $VenvPython scripts/generate_assets.py
if ($LASTEXITCODE -ne 0) { throw "Asset generation failed." }

Write-Host "[2/4] Building unpacked folder via PyInstaller..." -ForegroundColor Cyan
& $VenvPyInstaller --noconfirm --clean AltChordify.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$UnpackedExe = Join-Path $RootDir "dist\AltChordify\AltChordify.exe"
if (-not (Test-Path $UnpackedExe)) { throw "Unpacked executable missing: $UnpackedExe" }

Write-Host "[3/4] Running unpacked self-test..." -ForegroundColor Cyan
$SelfTestProc = Start-Process -FilePath $UnpackedExe -ArgumentList "--self-test" -Wait -PassThru
$SelfTestLog = Join-Path ([System.IO.Path]::GetTempPath()) "AltChordify\self_test.log"
if (Test-Path $SelfTestLog) {
    Get-Content $SelfTestLog | Write-Host
}
if ($SelfTestProc.ExitCode -ne 0) {
    throw "Unpacked executable self-test failed with exit code $($SelfTestProc.ExitCode)."
}

Write-Host "[4/4] Compiling Windows Installer via Inno Setup..." -ForegroundColor Cyan
$IsccCandidates = @(
    (Get-Command "iscc" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) }

$Iscc = $IsccCandidates | Select-Object -First 1
if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) not found. Install JRSoftware.InnoSetup or run in GitHub Actions."
}

& $Iscc "/DMyAppVersion=$Version" "installer\AltChordify.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed." }

$InstallerPath = Join-Path $RootDir "installer\output\AltChordify-Setup-v$Version.exe"
Write-Host ""
Write-Host "Build succeeded!" -ForegroundColor Green
Write-Host "  Unpacked app : $UnpackedExe"
Write-Host "  Installer    : $InstallerPath"
