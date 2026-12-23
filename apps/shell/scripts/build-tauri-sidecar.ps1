param()

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$pythonSite = Join-Path $repoRoot 'apps\shell\.build-site'
$pipCache = Join-Path $repoRoot '.cache\pip'
$pyInstallerCache = Join-Path $repoRoot '.cache\pyinstaller'
$buildRoot = Join-Path $repoRoot '.tmp\pyinstaller'
$binaryDirectory = Join-Path $repoRoot 'apps\shell\src-tauri\binaries'
$targetTriple = if ($env:DAIMON_TAURI_TARGET_TRIPLE) { $env:DAIMON_TAURI_TARGET_TRIPLE } else { 'x86_64-pc-windows-msvc' }
$binaryName = "daimon-orchestrator-$targetTriple"

New-Item -ItemType Directory -Force -Path $pythonSite, $pipCache, $pyInstallerCache, $buildRoot, $binaryDirectory | Out-Null
$env:PIP_CACHE_DIR = $pipCache
$env:PYINSTALLER_CONFIG_DIR = $pyInstallerCache
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$pythonSite;$env:PYTHONPATH" } else { $pythonSite }

$pyInstallerVersion = python -c 'import PyInstaller; print(PyInstaller.__version__)' 2>$null
if ($LASTEXITCODE -ne 0 -or $pyInstallerVersion.Trim() -ne '6.22.3') {
  python -m pip install --upgrade --disable-pip-version-check --target $pythonSite --cache-dir $pipCache -r (Join-Path $repoRoot 'services\orchestrator\requirements-sidecar.txt')
  if ($LASTEXITCODE -ne 0) { throw 'PyInstaller setup failed in the project drive.' }
}

python -m PyInstaller --clean --noconfirm --onefile --windowed --name $binaryName `
  --distpath $binaryDirectory --workpath (Join-Path $buildRoot 'work') --specpath $buildRoot `
  --add-data "$(Join-Path $repoRoot 'skills');skills" `
  (Join-Path $repoRoot 'services\orchestrator\server.py')
if ($LASTEXITCODE -ne 0) { throw 'Python sidecar packaging failed.' }

Write-Output "Sidecar gerado em $binaryDirectory\$binaryName.exe"
