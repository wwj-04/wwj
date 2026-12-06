$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Port = if ($args.Count -gt 0) { $args[0] } else { "8003" }
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$BootstrapArgs = @()

if (-not (Test-Path $VenvPython)) {
  $PythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
  if ($PythonCommand) {
    & $PythonCommand.Source -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
      $BootstrapPython = $PythonCommand.Source
    }
  }

  if (-not $BootstrapPython) {
    $PythonCommand = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($PythonCommand) {
      & $PythonCommand.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
      if ($LASTEXITCODE -eq 0) {
        $BootstrapPython = $PythonCommand.Source
        $BootstrapArgs = @("-3")
      }
    }
  }

  if (-not $BootstrapPython) {
    Write-Host "没有找到可用的 Python 3.11 或更新版本。"
    Write-Host "请从 https://www.python.org/downloads/ 安装后重新运行。"
    Read-Host "按回车退出"
    exit 1
  }

  Write-Host "正在创建项目独立的 Python 环境..."
  & $BootstrapPython @BootstrapArgs -m venv $VenvDir
}

Set-Location (Join-Path $ProjectRoot "backend")
& $VenvPython -m pip install --disable-pip-version-check -r requirements.txt
& $VenvPython init_db.py
& $VenvPython -m uvicorn app:app --host 127.0.0.1 --port $Port --reload
