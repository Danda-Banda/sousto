<#
 Starts Sousto on 127.0.0.1:8000 (Windows). Publish it only through a tunnel, see README.md.
 Spustí Sousto na 127.0.0.1:8000 (Windows). Zveřejňuj ho jen přes tunel, viz README.md.
 Before it starts, it checks .env, the access password (12+ characters, not a placeholder) and the packages.
 Než se server spustí, zkontroluje .env, přístupové heslo (aspoň 12 znaků, ne zástupný text) a balíčky.
#>
param([int]$Port = 8000)
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Write-Host 'The virtual environment .venv does not exist. Create it as described in README.md (python -m venv .venv). / Chybí složka .venv, vytvoř ji podle README.' -ForegroundColor Red
    exit 1
}
& $py tools\check_env.py
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Fix the problems above and start again. / Oprav problémy výše a spusť znovu.' -ForegroundColor Red
    exit 1
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Port $Port is already in use. Find out what holds it: .\tools\sousto-ctl.ps1 status / Port $Port je obsazený, zjisti čím: .\tools\sousto-ctl.ps1 status" -ForegroundColor Red
    exit 1
}
& $py -m uvicorn main:app --host 127.0.0.1 --port $Port
exit $LASTEXITCODE
