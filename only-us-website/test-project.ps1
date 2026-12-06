$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (Test-Path $VenvPython) {
  $Python = $VenvPython
} else {
  throw "Project environment was not found. Run start-backend.ps1 first."
}

Write-Host "[1/2] Backend acceptance tests"
Set-Location $ProjectRoot
& $Python -m unittest backend.tests.test_acceptance -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[2/2] Frontend production build"
Set-Location (Join-Path $ProjectRoot "frontend")
$Npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $Npm) { $Npm = Get-Command npm -ErrorAction SilentlyContinue }
if ($Npm) {
  & $Npm.Source run build
} else {
  throw "npm was not found. Install Node.js 20 or newer."
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "All checks passed."
