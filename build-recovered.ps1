$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '../tools/build-env/Scripts/python.exe'
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
    $env:QT_QPA_PLATFORM = 'offscreen'
    & $python -m pytest tests -q --junitxml=../test-results.xml
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed; build stopped.' }
    & $python -m PyInstaller --noconfirm recovered.spec
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
} finally {
    Pop-Location
}
