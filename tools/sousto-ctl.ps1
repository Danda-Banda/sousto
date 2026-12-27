<#
 Sousto: look after the server on Windows. Run it in PowerShell opened as administrator.
 Sousto: správa serveru ve Windows. Spusť v PowerShellu jako správce.

   .\tools\sousto-ctl.ps1 status     task state, who holds the port, does the API answer
   .\tools\sousto-ctl.ps1 diag       status plus Python, .env, password length, last result of the task
   .\tools\sousto-ctl.ps1 restart    stop (also a leftover process of Sousto on the port) and start again
   .\tools\sousto-ctl.ps1 stop       stop the server
   .\tools\sousto-ctl.ps1 start      start the task and wait until the server answers

 It never stops a program that is not Sousto. The password is never printed, only its length.
 Nikdy nezastaví program, který není Sousto. Heslo se nevypisuje, jen jeho délka.
#>
param(
    [ValidateSet('status', 'diag', 'start', 'stop', 'restart')][string]$Command = 'status',
    [int]$Port = 8000
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
$taskName = 'Sousto server'

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }
function Get-Listener { Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 }
function Get-CommandLine($procId) { (Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue).CommandLine }
function Test-Api {
    try { return ((Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/version" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200) } catch { return $false }
}
function Get-TaskState {
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($t) { return [string]$t.State }
    return $null
}

function Show-Status {
    $state = Get-TaskState
    $l = Get-Listener
    $api = Test-Api
    if ($state) { Write-Host "Task '$taskName': $state" }
    else { Write-Host "Task '$taskName' is not registered (run tools\install-windows.ps1) / Úloha není zaregistrovaná." -ForegroundColor Yellow }
    if ($l) {
        Write-Host "Port ${Port}: listening, process $($l.OwningProcess)"
        Write-Host ("  " + (Get-CommandLine $l.OwningProcess))
    } else { Write-Host "Port ${Port}: nobody listens / nikdo neposlouchá" }
    Write-Host ("API /api/version: " + $(if ($api) { 'answers / odpovídá' } else { 'does not answer / neodpovídá' }))
    if ($l -and $state -ne 'Running') {
        Write-Host 'PROBLEM: the port is held by a process that is not run by the task (started by hand or left over). Run: .\tools\sousto-ctl.ps1 restart / Port drží proces mimo úlohu, spusť restart.' -ForegroundColor Red
    } elseif ((-not $l) -and $state -eq 'Running') {
        Write-Host 'PROBLEM: the task is running but nothing listens (the server probably failed to start). Run: .\tools\sousto-ctl.ps1 diag / Úloha běží, ale nic neposlouchá.' -ForegroundColor Red
    } elseif ($l -and $api -and $state -eq 'Running') {
        Write-Host 'OK' -ForegroundColor Green
    }
}

function Show-Diag {
    Write-Host "--- Python and settings / Python a nastavení"
    if (Test-Path $py) { & $py tools\check_env.py }
    else { Write-Host 'The virtual environment .venv does not exist. Run tools\install-windows.ps1 / Chybí .venv.' -ForegroundColor Red }
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($t) {
        $i = Get-ScheduledTaskInfo -TaskName $taskName
        Write-Host "--- Task / Úloha: last run $($i.LastRunTime), last result $($i.LastTaskResult) (0 = OK)"
    }
    Write-Host "--- Status"
    Show-Status
}

function Stop-Server {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $l = Get-Listener
    if ($l) {
        $cl = Get-CommandLine $l.OwningProcess
        if ($cl -and ($cl -match 'uvicorn') -and ($cl -match 'main:app')) {
            Write-Host "Stopping a leftover Sousto process $($l.OwningProcess) / Zastavuji zbylý proces Sousta."
            Stop-Process -Id $l.OwningProcess -Force
            Start-Sleep -Seconds 2
        } else {
            Fail "Port $Port is held by another program (process $($l.OwningProcess)): $cl. I will not stop it. / Port drží jiný program, nezastavuji ho."
        }
    }
    if (Get-Listener) { Fail "Port $Port is still in use. / Port je pořád obsazený." }
}

function Start-Server {
    if (-not (Get-TaskState)) { Fail "Task '$taskName' is not registered. Run tools\install-windows.ps1 / Úloha není zaregistrovaná." }
    Start-ScheduledTask -TaskName $taskName
    foreach ($i in 1..30) {
        Start-Sleep -Seconds 1
        if (Test-Api) { Write-Host 'Sousto is running. / Sousto běží.' -ForegroundColor Green; return }
    }
    Fail 'The server did not answer in 30 seconds. Run: .\tools\sousto-ctl.ps1 diag / Server neodpovídá, spusť diag.'
}

switch ($Command) {
    'status'  { Show-Status }
    'diag'    { Show-Diag }
    'stop'    { Stop-Server; Write-Host 'Stopped. / Zastaveno.' }
    'start'   { Start-Server }
    'restart' { Stop-Server; Start-Server }
}
