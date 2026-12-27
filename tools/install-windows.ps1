<#
 Sousto: one-time setup on Windows, so that the server starts by itself and keeps running.
 Sousto: jednorázové nastavení ve Windows, aby se server spouštěl sám a běžel pořád.

 Run it in PowerShell opened as administrator, from anywhere:
   powershell -ExecutionPolicy Bypass -File .\tools\install-windows.ps1
 Spusť v PowerShellu jako správce. Skript lze spustit opakovaně.

 What it does / Co udělá:
  1. checks Python (3.12+, not the Microsoft Store one), creates the virtual environment and installs the packages
  2. creates .env from .env.example on the first run and stops so you can set SITE_PASSWORD (12+ characters)
  3. checks .env, the password and the packages (tools\check_env.py)
  4. registers the task "Sousto server": starts at boot (no login needed), restarts after a crash
  5. registers the task "Sousto backup": a daily backup at 03:00 into backups\
  6. starts the server and waits until it answers; if it does not, it stops here and changes nothing else
  7. turns off sleep and the lid-close action while the computer is plugged in
  8. if Tailscale is installed, publishes the app privately in your tailnet with "tailscale serve"
 It does not open any port on your router. If something is wrong later: tools\sousto-ctl.ps1 diag
#>
param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }
function Run($exe, [string[]]$argList) {
    & $exe @argList
    if ($LASTEXITCODE -ne 0) { Fail "The command failed with code ${LASTEXITCODE}: $exe $($argList -join ' ') / Příkaz selhal." }
}

$cmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $cmd) {
    Fail 'Python was not found. Install Python 3.12 or newer from python.org (tick "Add python.exe to PATH") and run this again. / Python nenalezen, nainstaluj ho z python.org a zaškrtni Add to PATH.'
}
if ($cmd.Source -like '*\WindowsApps\*') {
    Fail 'The python on PATH is the Microsoft Store one, a scheduled task cannot rely on it. Install Python from python.org and run this again. / Python z Microsoft Store pro naplánovanou úlohu nestačí, nainstaluj Python z python.org.'
}
& $cmd.Source -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'
if ($LASTEXITCODE -ne 0) {
    Fail 'Python 3.12 or newer is needed. Install it from python.org and run this again. / Potřebuješ Python 3.12 nebo novější.'
}

$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { Run $cmd.Source @('-m', 'venv', '.venv') }
Run $py @('-m', 'pip', 'install', '--quiet', '-r', 'requirements.txt')

if (-not (Test-Path '.env')) {
    Copy-Item '.env.example' '.env'
    $g = [guid]::NewGuid().ToString('N').Substring(0,20)
    (Get-Content .env) -replace '^SITE_PASSWORD=.*', "SITE_PASSWORD=$g" | Set-Content .env -Encoding ascii
    Write-Host "Site password / Heslo k webu: $g  (change it later in .env / změníš v .env). Run this script again / Spusť skript znovu." -ForegroundColor Yellow
    exit 0
}
& $py tools\check_env.py --for-service
if ($LASTEXITCODE -ne 0) { Fail 'Fix the problems above and run this script again. / Oprav problémy výše a spusť skript znovu.' }

$me = "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId $me -LogonType S4U -RunLevel Limited
foreach ($n in 'Sousto server', 'Sousto backup') {
    if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $n -Confirm:$false }
}
$srvAction = New-ScheduledTaskAction -Execute $py -Argument "-m uvicorn main:app --host 127.0.0.1 --port $Port" -WorkingDirectory $root
$srvSettings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'Sousto server' -Action $srvAction -Trigger (New-ScheduledTaskTrigger -AtStartup) `
    -Principal $principal -Settings $srvSettings | Out-Null
$bkAction = New-ScheduledTaskAction -Execute $py -Argument "tools\backup.py" -WorkingDirectory $root
Register-ScheduledTask -TaskName 'Sousto backup' -Action $bkAction -Trigger (New-ScheduledTaskTrigger -Daily -At 3am) `
    -Principal $principal -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)) | Out-Null

Stop-ScheduledTask -TaskName 'Sousto server' -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName 'Sousto server'
$up = $false
foreach ($i in 1..30) {
    Start-Sleep -Seconds 1
    try { $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/version" -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { $up = $true; break } } catch {}
}
if (-not $up) {
    Fail 'The server did not answer in 30 seconds, so nothing else was changed. Find out why: .\tools\sousto-ctl.ps1 diag (or run .\start.ps1 in a window and read the error). / Server neodpovídá, nic dalšího se nenastavilo. Zjisti proč: .\tools\sousto-ctl.ps1 diag'
}
Write-Host "Sousto is running on http://127.0.0.1:$Port / Sousto běží." -ForegroundColor Green

powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT

if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    & tailscale serve --bg $Port
    if ($LASTEXITCODE -ne 0) { Write-Host "Run manually / Spusť ručně: tailscale serve --bg $Port" -ForegroundColor Yellow }
    else { & tailscale serve status }
} else {
    Write-Host "Tailscale is not installed. Install it from tailscale.com/download, sign in, then run: tailscale serve --bg $Port" -ForegroundColor Yellow
}
