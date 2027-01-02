<div align="center">

<img src="docs/lite/icon-192.png" width="96" alt="Sousto icon">

# Sousto

**Take a photo of your meal, check the estimate, save it.**

Version 57 · [Changelog](docs/CHANGELOG.md)

<img src="docs/img/home-en.webp" width="230" alt="Home screen"> &nbsp; <img src="docs/img/add-en.webp" width="230" alt="Add a meal">

</div>

## Which version?

| | Sousto Lite | Server version |
|---|---|---|
| Runs on | your phone | your Windows computer |
| Setup | paste a free Google AI key | install Python, start the server |
| Data | in the phone browser | in a database on the computer |
| Features | photo, text, manual entry, macros, backup | all of them, with accounts |

**Lite:** open `https://<user>.github.io/<repo>/lite/` on the phone and add it to the home screen.

## Run the server

Install Python 3, then in PowerShell in this folder:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
notepad .env
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Set `SITE_PASSWORD` (12+ characters) in `.env`, then open http://127.0.0.1:8000 and create your account.
To start automatically with Windows, run `tools\install-windows.ps1` as administrator. Manage it with `tools\sousto-ctl.ps1 status|restart|diag`.
From a phone, reach the computer over Tailscale (HTTPS).

## Settings

Server settings live in `.env` (see `.env.example`): site password, `REGISTRATION=closed` once your accounts exist, Google sign-in, nightly backup, health check and limits. Restart the server after a change.
For Google sign-in create a Web application OAuth client ID in Google Cloud, add the app address as an authorized origin and set `GOOGLE_CLIENT_ID`. Then link the account in Profile.

## Security

Passwords are stored hashed, AI keys encrypted. Keep `.env`, `data.db` and `.secret_key` private; never publish them.
Do not expose the server to the public internet without HTTPS. Two-factor sign-in was removed in version 46, so use a long password.
Forgotten password: `.venv\Scripts\python tools\reset_password.py NAME`.

## Data and backups

Server data is in `data.db`. Back up with `python tools\backup.py` or in Profile. Meal photos go to the AI provider you choose.
Lite keeps everything in the phone's browser: download a backup from its settings now and then.

[Feature list with pictures (Czech only)](FUNKCE.html) · [Changelog](docs/CHANGELOG.md) · [Third-party notices](docs/THIRD_PARTY_NOTICES.md) · [License](LICENSE)
