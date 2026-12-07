# Build a portable Windows onedir executable. Run on Windows PowerShell 5.1+.
# The author builds it once; end users do not need Python / WSL / Android SDK.
param([switch]$SkipDownloads)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$payload = Join-Path $root 'payload'
$tools = Join-Path $root 'tools'
$cache = Join-Path $root '.build-cache'
New-Item -ItemType Directory -Path $cache,$tools -Force | Out-Null

foreach ($filename in @('template.apk', '01_compatibility.delta.zip', '02_localization.delta.zip', '03_offline_store.delta.zip')) {
    if (-not (Test-Path (Join-Path $payload $filename))) {
        throw "Missing payload/$filename. Run prepare_from_wsl.sh in WSL first."
    }
}

function Get-Archive($url, $destination) {
    if (-not (Test-Path $destination)) {
        Write-Host "Downloading: $url"
        Invoke-WebRequest -Uri $url -OutFile $destination -UseBasicParsing -MaximumRedirection 10
    }
}

$zipalign = Join-Path $tools 'zipalign.exe'
$apksigner = Join-Path $tools 'apksigner.jar'
if (-not ((Test-Path $zipalign) -and (Test-Path $apksigner))) {
    if ($SkipDownloads) { throw 'Windows Android Build Tools not found' }
    # Official Google SDK archive, revision 35 (supports -P 16 for zipalign).
    $archive = Join-Path $cache 'build-tools_r35_windows.zip'
    $extract = Join-Path $cache 'android-build-tools'
    Get-Archive 'https://dl.google.com/android/repository/build-tools_r35_windows.zip' $archive
    if (-not (Test-Path $extract)) {
        Expand-Archive -LiteralPath $archive -DestinationPath $extract -Force
    }
    $zipExe = Get-ChildItem -Path $extract -Filter 'zipalign.exe' -Recurse -File | Select-Object -First 1
    $signJar = Get-ChildItem -Path $extract -Filter 'apksigner.jar' -Recurse -File | Select-Object -First 1
    if (-not $zipExe -or -not $signJar) { throw 'zipalign.exe or apksigner.jar not found in the Google archive' }
    Copy-Item -LiteralPath $zipExe.FullName -Destination $zipalign -Force
    Copy-Item -LiteralPath $signJar.FullName -Destination $apksigner -Force
    # zipalign.exe can require adjacent DLLs included in the same SDK build-tools folder.
    Get-ChildItem -LiteralPath $zipExe.Directory.FullName -Filter '*.dll' -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $tools -Force
    }
}

$java = Join-Path $tools 'jre\bin\java.exe'
if (-not (Test-Path $java)) {
    if ($SkipDownloads) { throw 'Windows Java 17 JRE not found' }
    $archive = Join-Path $cache 'temurin17-jre-windows.zip'
    $extract = Join-Path $cache 'temurin-jre'
    Get-Archive 'https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jre/hotspot/normal/eclipse' $archive
    if (-not (Test-Path $extract)) {
        Expand-Archive -LiteralPath $archive -DestinationPath $extract -Force
    }
    $javaExe = Get-ChildItem -Path $extract -Filter 'java.exe' -Recurse -File |
        Where-Object { $_.Directory.Name -eq 'bin' } | Select-Object -First 1
    if (-not $javaExe) { throw 'bin/java.exe not found in the Eclipse Temurin archive' }
    $jreHome = Split-Path -Parent $javaExe.Directory.FullName
    Copy-Item -LiteralPath $jreHome -Destination (Join-Path $tools 'jre') -Recurse -Force
}

# Python 3.12 is deliberately pinned. Existing .venv can be Python 3.15
# and is preserved; release tooling uses a separate .venv-release directory.
$venv = Join-Path $root '.venv-release'
$venvPython = Join-Path $venv 'Scripts\python.exe'
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw 'Python 3.12 and Windows Python Launcher (py) are required. Install: winget install Python.Python.3.12'
}
& py -3.12 -c 'import sys; assert sys.version_info[:2] == (3, 12)'
if ($LASTEXITCODE -ne 0) {
    throw 'Python 3.12 not found. Install: winget install Python.Python.3.12'
}
if (-not (Test-Path $venvPython)) {
    & py -3.12 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create .venv-release (Python 3.12)' }
}
& $venvPython -c 'import sys; assert sys.version_info[:2] == (3, 12), "Release venv must use Python 3.12"'
if ($LASTEXITCODE -ne 0) {
    throw 'Incorrect Python version in .venv-release. Rename that directory and try again.'
}

Write-Host 'Checking local payload…'
& $venvPython (Join-Path $root 'release_preflight.py') --payload $payload
if ($LASTEXITCODE -ne 0) { throw 'Payload preflight failed' }

Write-Host 'Installing build dependencies…'
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed' }
& $venvPython -m pip install -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }

Write-Host 'Building the Windows application…'
& $venvPython -m PyInstaller --noconfirm --clean --onedir --windowed `
    --name 'KTB-Patcher' `
    --add-data "${payload};payload" `
    --add-data "${tools};tools" `
    --distpath (Join-Path $root 'dist') `
    --workpath (Join-Path $root '.build') `
    --specpath $root `
    (Join-Path $root 'ktb_patcher.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

$exe = Join-Path $root 'dist\KTB-Patcher\KTB-Patcher.exe'
if (-not (Test-Path $exe)) { throw 'Built .exe not found' }
$internal = Join-Path $root 'dist\KTB-Patcher\_internal'
foreach ($relative in @(
    'payload\template.apk',
    'payload\01_compatibility.delta.zip',
    'payload\02_localization.delta.zip',
    'payload\03_offline_store.delta.zip',
    'tools\zipalign.exe',
    'tools\apksigner.jar',
    'tools\jre\bin\java.exe'
)) {
    if (-not (Test-Path (Join-Path $internal $relative))) {
        throw "PyInstaller package is missing a required file: _internal/$relative"
    }
}
Write-Host 'PASS: EXE and all required resources are present.'
Write-Host "Done: $exe"
Write-Host 'To move the patcher, copy the entire dist\KTB-Patcher folder, not just the .exe.'
Write-Host 'WARNING: Before publishing, verify redistribution rights for game patches and SDK/JRE components.'
