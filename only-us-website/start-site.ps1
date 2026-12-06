$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendScript = Join-Path $ProjectRoot "start-backend.ps1"
$FrontendScript = Join-Path $ProjectRoot "start-frontend.ps1"
$BackendPort = 8003
$FrontendPort = 5174
$BackendUrl = "http://127.0.0.1:$BackendPort"

function Test-LocalPort($Port) {
  $client = New-Object Net.Sockets.TcpClient
  try {
    $client.Connect("127.0.0.1", $Port)
    return $true
  } catch {
    return $false
  } finally {
    $client.Close()
  }
}

if (-not (Test-LocalPort $BackendPort)) {
  Start-Process powershell -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $BackendScript, "$BackendPort" -WorkingDirectory $ProjectRoot
  Start-Sleep -Seconds 3
}

if (-not (Test-LocalPort $FrontendPort)) {
  Start-Process powershell -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $FrontendScript, "$FrontendPort", $BackendUrl -WorkingDirectory $ProjectRoot
}

Start-Sleep -Seconds 5
Start-Process "http://127.0.0.1:$FrontendPort/"
