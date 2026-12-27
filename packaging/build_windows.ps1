param(
    [switch]$SkipInstaller,
    [switch]$RequireInstaller,
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$version = (& python -c "import mozhi; print(mozhi.__version__)").Trim()
if (-not $version) { throw "Could not read MOZHI version" }
Write-Host "Building MOZHI $version"

if (-not $SkipTests) {
    Write-Host "Running unit tests..."
    python tests/test_core.py
    if ($LASTEXITCODE -ne 0) { throw "Unit tests failed with exit code $LASTEXITCODE" }
} else {
    Write-Host "Skipping unit tests (-SkipTests)." -ForegroundColor DarkGray
}

Write-Host "Collecting third-party license texts..."
python packaging/collect_licenses.py
if ($LASTEXITCODE -ne 0) { throw "License collection failed with exit code $LASTEXITCODE" }

python -m PyInstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller MOZHI.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed with exit code $LASTEXITCODE" }

$exe = Join-Path $root "dist\MOZHI\MOZHI.exe"
if (-not (Test-Path $exe)) { throw "Packaged executable not found: $exe" }

# Guard rails: third-party license texts must ship with the bundle, and the
# removed LLM polish modules must never sneak back into a packaged build.
$licenseIndex = Join-Path $root "dist\MOZHI\_internal\licenses\INDEX.md"
if (-not (Test-Path $licenseIndex)) { throw "Bundled third-party license index missing: $licenseIndex" }
$forbidden = Get-ChildItem -Path (Join-Path $root "dist\MOZHI") -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -in @("llm.py", "prompts.py", "llm.pyc", "prompts.pyc") }
if ($forbidden) {
    $names = ($forbidden | ForEach-Object { $_.FullName }) -join "; "
    throw "Removed LLM modules were found in the bundled build: $names"
}

Write-Host "Running packaged self-test..."
$proc = Start-Process -FilePath $exe -ArgumentList "--self-test" -Wait -PassThru
if ($proc.ExitCode -ne 0) { throw "Packaged self-test failed with exit code $($proc.ExitCode)" }
Write-Host "Packaged self-test passed."

$zip = Join-Path $root "dist\MOZHI-$version-windows-x64-portable.zip"
Remove-Item $zip -Force -ErrorAction SilentlyContinue
Write-Host "Creating portable zip..."
# The just-finished self-test process (or antivirus scanning it) can keep
# MOZHI.exe locked for a moment after exit, so retry the archive operation.
$zipped = $false
for ($attempt = 1; $attempt -le 10; $attempt++) {
    try {
        Compress-Archive -Path (Join-Path $root "dist\MOZHI") -DestinationPath $zip -CompressionLevel Optimal -ErrorAction Stop
        $zipped = $true
        break
    } catch {
        Remove-Item $zip -Force -ErrorAction SilentlyContinue
        if ($attempt -eq 10) { throw }
        Write-Host "Portable zip was locked (attempt $attempt/10); retrying in 2s..." -ForegroundColor DarkYellow
        Start-Sleep -Seconds 2
    }
}
if (-not $zipped) { throw "Could not create portable zip: $zip" }

$artifacts = @($zip)
$setup = Join-Path $root "dist\MOZHI-$version-windows-x64-setup.exe"
if (-not $SkipInstaller) {
    $iscc = $env:ISCC_EXE
    if (-not $iscc) {
        $candidates = @(
            "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe",
            (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
        )
        $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $iscc) {
        if ($RequireInstaller) {
            throw "ISCC.exe not found; install Inno Setup 6 or set ISCC_EXE."
        }
        Write-Warning "ISCC.exe not found; skipping installer. Install Inno Setup 6 or set ISCC_EXE (or pass -RequireInstaller to fail)."
    } else {
        Write-Host "Compiling installer with $iscc"
        & $iscc "/DMyAppVersion=$version" (Join-Path $PSScriptRoot "MOZHI.iss")
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }
        if (-not (Test-Path $setup)) { throw "Installer was not created: $setup" }
    }
}
if (Test-Path $setup) { $artifacts += $setup }

$lines = foreach ($f in $artifacts) {
    $hash = (Get-FileHash -Path $f -Algorithm SHA256).Hash.ToLower()
    "$hash  $(Split-Path -Leaf $f)"
}
$shaPath = Join-Path $root "dist\SHA256SUMS.txt"
$lines | Set-Content -Path $shaPath -Encoding ascii

Write-Host ""
Write-Host "Artifacts:"
Get-ChildItem -Path $artifacts | ForEach-Object {
    "{0}  ({1:N1} MB)" -f $_.FullName, ($_.Length / 1MB)
}
Write-Host "Checksums: $shaPath"
