param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('dev', 'build')]
  [string]$Mode
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$cacheRoot = Join-Path $repoRoot '.cache'
$env:CARGO_HOME = Join-Path $cacheRoot 'cargo'
$env:RUSTUP_HOME = Join-Path $cacheRoot 'rustup'
$env:PATH = "$env:CARGO_HOME\bin;$env:PATH"
$env:CARGO_TARGET_DIR = Join-Path $repoRoot 'apps\shell\src-tauri\target'
$env:PIP_CACHE_DIR = Join-Path $cacheRoot 'pip'
$env:PYINSTALLER_CONFIG_DIR = Join-Path $cacheRoot 'pyinstaller'

Push-Location $repoRoot
try {
  python (Join-Path $PSScriptRoot 'generate-tauri-icons.py')
  if ($LASTEXITCODE -ne 0) { throw 'Tauri icon generation failed.' }

  & (Join-Path $PSScriptRoot 'build-tauri-sidecar.ps1')
  if ($LASTEXITCODE -ne 0) { throw 'Python sidecar generation failed.' }

  $tauriCli = Join-Path $repoRoot 'node_modules\.bin\tauri.cmd'
  if (-not (Test-Path -LiteralPath $tauriCli)) { throw 'Tauri CLI is missing from the repository node_modules.' }
  Push-Location (Join-Path $repoRoot 'apps\shell')
  try {
    if ($Mode -eq 'dev') {
      & $tauriCli dev
    } else {
      & $tauriCli build
    }
    if ($LASTEXITCODE -ne 0) { throw "Tauri $Mode failed with exit code $LASTEXITCODE." }
  }
  finally {
    Pop-Location
  }
}
finally {
  Pop-Location
}
