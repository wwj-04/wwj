$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Port = if ($args.Count -gt 0) { $args[0] } else { "5174" }
$BackendUrl = if ($args.Count -gt 1) { $args[1] } else { "http://127.0.0.1:8003" }

$NpmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $NpmCommand) {
  $NpmCommand = Get-Command npm -ErrorAction SilentlyContinue
}

if (-not $NpmCommand) {
  Write-Host "没有找到 Node.js/npm。请先安装 Node.js 20 或更新版本。"
  Read-Host "按回车退出"
  exit 1
}

Set-Location (Join-Path $ProjectRoot "frontend")
if (-not (Test-Path "node_modules")) {
  & $NpmCommand.Source install
}
$env:VITE_BACKEND_URL = $BackendUrl
& $NpmCommand.Source run dev -- --host 127.0.0.1 --port $Port
