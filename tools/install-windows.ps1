<#
 Sousto: one-time setup on Windows, so that the server starts by itself and keeps running.
 Sousto: jednorázové nastavení ve Windows, aby se server spouštěl sám a běžel pořád.

 Run it in PowerShell opened as administrator, from anywhere:
   powershell -ExecutionPolicy Bypass -File .\tools\install-windows.ps1
 Spusť v PowerShellu jako správce. Skript lze spustit opakovaně.

 What it does / Co udělá:
  1. creates the virtual environment and installs the packages (needs Python 3.12+ on PATH)
  2. creates .env from .env.example on the first run and stops so you can set SITE_PASSWORD
  3. registers the task "Sousto server": starts at boot (no login needed), restarts after a crash
  4. registers the task "Sousto backup": a daily backup at 03:00 into backups\
  5. turns off sleep and the lid-close action while the computer is plugged in
  6. if Tailscale is installed, publishes the app privately in your tailnet with "tailscale serve"
 It does not open any port on your router.
#>
param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw 'Python was not found. Install Python 3.12 or newer from python.org (tick "Add to PATH") and run this again. / Python nenalezen.'
}
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
$py = Join-Path $root '.venv\Scripts\python.exe'
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -r requirements.txt

if (-not (Test-Path '.env')) {
    Copy-Item '.env.example' '.env'
    Write-Host 'Created .env. Open it (notepad .env), set SITE_PASSWORD (16+ characters), save, and run this script again.' -ForegroundColor Yellow
    Write-Host 'Vytvořen .env. Otevři ho, nastav SITE_PASSWORD (aspoň 16 znaků), ulož a spusť skript znovu.' -ForegroundColor Yellow
    exit 0
}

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

powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT

Stop-ScheduledTask -TaskName 'Sousto server' -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName 'Sousto server'
$up = $false
foreach ($i in 1..20) {
    Start-Sleep -Seconds 1
    try { $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/version" -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { $up = $true; break } } catch {}
}
if ($up) { Write-Host "Sousto is running on http://127.0.0.1:$Port / Sousto běží." -ForegroundColor Green }
else { Write-Host 'The server did not answer. Run .\start.ps1 in a window to see the error. / Server neodpovídá, spusť .\start.ps1 a podívej se na chybu.' -ForegroundColor Red }

if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    & tailscale serve --bg $Port
    if ($LASTEXITCODE -ne 0) { Write-Host "Run manually / Spusť ručně: tailscale serve --bg $Port" -ForegroundColor Yellow }
    else { & tailscale serve status }
} else {
    Write-Host 'Tailscale is not installed. Install it from tailscale.com/download, sign in, then run: tailscale serve --bg' $Port -ForegroundColor Yellow
}
