## Which version?

| | Sousto Lite | Serverová verze |
|---|---|---|
| Běží | v telefonu | na tvém počítači s Windows |
| Nastavení | vložíš bezplatný AI klíč od Googlu | nainstaluješ Python a spustíš server |
| Data | v prohlížeči telefonu | v databázi na počítači |
| Funkce | foto, text, čárový kód, etiketa, cíle, záloha | všechny, včetně účtů |

**Lite:** otevři v telefonu `https://<uživatel>.github.io/<repozitář>/lite/` a přidej si ho na plochu.

## Run the server

Nainstaluj Python 3 a ve složce aplikace spusť v PowerShellu:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
notepad .env
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

V `.env` nastav `SITE_PASSWORD` (aspoň 12 znaků), otevři http://127.0.0.1:8000 a založ si účet.
Automatické spouštění po startu Windows nastaví `tools\install-windows.ps1` (spusť jako správce). Server ovládáš přes `tools\sousto-ctl.ps1 status|restart|diag`.
Z telefonu se k počítači dostaneš přes Tailscale (HTTPS).

## Settings

Nastavení serveru je v souboru `.env` (viz `.env.example`): heslo k webu, `REGISTRATION=closed` po založení účtů, Google přihlášení, noční záloha, hlídání výpadku a limity. Po změně server restartuj.
Pro Google přihlášení vytvoř v Google Cloud OAuth client ID typu Web application, přidej adresu aplikace mezi povolené origins a vyplň `GOOGLE_CLIENT_ID`. Potom účet propoj v Profilu.

## Security

Hesla se ukládají jako otisk, AI klíče šifrovaně. Soubory `.env`, `data.db` a `.secret_key` nikdy nezveřejňuj.
Server nevystavuj na internet bez HTTPS. Dvoufázové přihlášení bylo ve verzi 46 odebráno, používej dlouhé heslo.
Zapomenuté heslo: `.venv\Scripts\python tools\reset_password.py JMÉNO`.

## Data and backups

Data serveru jsou v `data.db`. Zálohu uděláš příkazem `python tools\backup.py` nebo v Profilu. Fotky jídel se posílají AI poskytovateli, kterého si zvolíš.
Lite ukládá vše do prohlížeče telefonu, proto si občas stáhni zálohu v Profilu.

[Seznam funkcí s obrázky](docs/FUNKCE.html) · [Seznam změn (anglicky)](docs/CHANGELOG.md)
