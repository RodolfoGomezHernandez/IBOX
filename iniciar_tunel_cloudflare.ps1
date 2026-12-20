<#
.SYNOPSIS
    Inicia Nimbus ERP en modo local y abre un tunel publico con Cloudflare (Quick Tunnel).
.DESCRIPTION
    Permite que personas fuera de la red local accedan a la aplicacion mediante una URL HTTPS temporal
    generada por cloudflared (*.trycloudflare.com).
.EXAMPLE
    .\iniciar_tunel_cloudflare.ps1
    .\iniciar_tunel_cloudflare.ps1 -Port 8080
#>
param(
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

function Find-Cloudflared {
    $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    $candidates = @(
        "$env:LOCALAPPDATA\cloudflared\cloudflared.exe",
        "$env:ProgramFiles\cloudflared\cloudflared.exe",
        "${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe",
        "$env:LOCALAPPDATA\Microsoft\WinGet\Links\cloudflared.exe"
    )
    foreach ($path in $candidates) {
        if ($path -and (Test-Path $path)) { return $path }
    }
    return $null
}

function Test-LocalPort {
    param([int]$CheckPort)
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $async = $tcp.BeginConnect("127.0.0.1", $CheckPort, $null, $null)
        $connected = $async.AsyncWaitHandle.WaitOne(300, $false)
        if ($connected -and $tcp.Connected) {
            $tcp.EndConnect($async)
            $tcp.Close()
            return $true
        }
        $tcp.Close()
    } catch {}
    return $false
}

$cloudflaredExe = Find-Cloudflared
if (-not $cloudflaredExe) {
    Write-Host "cloudflared no esta instalado. Descargando binario oficial..." -ForegroundColor Yellow
    $cfDir = "$env:LOCALAPPDATA\cloudflared"
    New-Item -ItemType Directory -Force -Path $cfDir | Out-Null
    $cfTarget = "$cfDir\cloudflared.exe"
    Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $cfTarget
    $cloudflaredExe = Find-Cloudflared
    if (-not $cloudflaredExe) {
        Write-Host "No se pudo descargar cloudflared." -ForegroundColor Red
        exit 1
    }
}

$pythonExe = Join-Path $ProjectRoot "venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    Write-Host "No se encontro el entorno virtual en: $pythonExe" -ForegroundColor Red
    exit 1
}

$djangoProcess = $null
if (Test-LocalPort -CheckPort $Port) {
    Write-Host "Servidor Django ya detectado en http://127.0.0.1:$Port. Se reutilizara esa instancia." -ForegroundColor Green
} else {
    Write-Host "Iniciando servidor local de Nimbus ERP en puerto $Port..." -ForegroundColor Cyan
    $env:DJANGO_SETTINGS_MODULE = "nimbus_project.settings.local"
    $djangoProcess = Start-Process -FilePath $pythonExe `
        -ArgumentList "manage.py", "runserver", "127.0.0.1:$Port" `
        -WorkingDirectory $ProjectRoot `
        -PassThru `
        -NoNewWindow

    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($djangoProcess.HasExited) {
            Write-Host "El servidor Django se cerro inesperadamente." -ForegroundColor Red
            exit 1
        }
        if (Test-LocalPort -CheckPort $Port) {
            $ready = $true
            break
        }
        Start-Sleep -Milliseconds 500
    }

    if (-not $ready) {
        Write-Host "El servidor Django tardo demasiado en responder en el puerto $Port." -ForegroundColor Red
        if ($djangoProcess -and -not $djangoProcess.HasExited) {
            Stop-Process -Id $djangoProcess.Id -Force
        }
        exit 1
    }
    Write-Host "Servidor local listo en http://127.0.0.1:$Port" -ForegroundColor Green
}

Write-Host ""
Write-Host "Abriendo tunel de Cloudflare hacia http://127.0.0.1:$Port ..." -ForegroundColor Cyan
Write-Host "Busca la URL publica https://...trycloudflare.com mas abajo para compartirla." -ForegroundColor Yellow
Write-Host "Presiona Ctrl+C para cerrar el tunel." -ForegroundColor DarkGray
Write-Host ""

try {
    & $cloudflaredExe tunnel --url "http://127.0.0.1:$Port"
} finally {
    if ($djangoProcess -and -not $djangoProcess.HasExited) {
        Write-Host "`nCerrando servidor Django iniciado por el script..." -ForegroundColor Cyan
        Stop-Process -Id $djangoProcess.Id -Force -ErrorAction SilentlyContinue
    }
}
