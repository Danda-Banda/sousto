# Running Sousto at home

[Česky](HOSTING.cs.md)

Goal: use Sousto from your phone, with the server on an old laptop that is always on, at no cost
and without opening anything on your router.

## The simple way: private, only your own devices

Tailscale gives your devices a private network. Sousto is then reachable from your phone and from nobody else.

1. Copy the project folder to the laptop (for example `C:\Sousto`). Install
   [Python 3.12+](https://www.python.org/downloads/) (tick "Add to PATH") and
   [Tailscale](https://tailscale.com/download) on the laptop **and** on your phone, signed in to the same account.
2. In the Tailscale admin console, open **DNS** and turn on **MagicDNS** and **HTTPS Certificates** (once).
   Then open **Machines**, find the laptop and choose **Disable key expiry**. Without this the laptop
   drops off your network after about six months.
3. Open PowerShell **as administrator** and run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\Sousto\tools\install-windows.ps1
   ```
   The first run creates `.env` and stops: open it, set `SITE_PASSWORD` (16 or more characters), save, and run
   the command again.
4. On your phone (Tailscale turned on) open the `https://<laptop>.<your-tailnet>.ts.net` address that the script
   prints, create your account, then add the page to your home screen.

The script is safe to run again. It does the following:

- installs the packages into a virtual environment (`.venv`)
- creates the task **Sousto server**: starts at boot, needs no login, restarts itself after a crash
- creates the task **Sousto backup**: a copy of the database every night at 03:00 (see Backups)
- turns off sleep and the lid-close action while the laptop is plugged in
- publishes the app privately with `tailscale serve --bg 8000`

## Keeping it always on

- Keep the laptop plugged in. Old batteries can swell; check yours, and take it out if the laptop runs without it.
- After a Windows update and restart nobody has to sign in. The server and Tailscale start at boot. In
  Windows settings, set **Active hours** so that updates do not restart it while you use the app.
- Test it once: restart the laptop, wait two minutes and open the address on your phone.
- To stop the server: `Stop-ScheduledTask "Sousto server"`. To start it: `Start-ScheduledTask "Sousto server"`.
  To see errors, run `.\start.ps1` in a window.

On Linux or macOS run `./start.sh`. On Linux you can keep it running with a systemd service:

```ini
[Unit]
Description=Sousto
After=network-online.target

[Service]
User=sousto
WorkingDirectory=/opt/sousto
ExecStart=/opt/sousto/.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

## Backups

The whole diary is `data.db`. The key that decrypts the AI keys and 2FA secrets is `.secret_key` (or `SECRET_KEY`
in `.env`). The nightly task copies both into `backups\sousto-<date>\` and keeps the newest 14.

- **Copy the `backups` folder off the laptop** now and then (other disk, cloud). A backup on the same disk
  does not survive a dead disk. The folder contains the key, so keep it private.
- Manual backup to another place: `.\.venv\Scripts\python.exe tools\backup.py D:\sousto-backups`.
- Restore: stop the server, copy `data.db` and `.secret_key` from a backup into the project folder, start the server.

## Moving to another computer

- **One account, from the app:** Profile > Download backup (JSON) on the old server, then Restore from backup on the new
  one (create the account first). Meals with photos, water, recipes, learned portions and goals move; passwords and AI
  keys do not.
- **Everything:** stop the old server, copy `data.db` and `.secret_key` (both, or the AI keys cannot be read) into the new
  project folder, start the server there.

## Updating

Replace the changed files, then:

```powershell
.\.venv\Scripts\python.exe -m pip install -U -r requirements.txt
Stop-ScheduledTask "Sousto server"; Start-ScheduledTask "Sousto server"
```

The database is migrated automatically. After a rename or new icons, remove the app from your phone's home
screen and add it again.

## Later: opening it to the internet

Two free ways, both without opening a port on the router. Keep uvicorn on `127.0.0.1`.

- **Tailscale Funnel:** `tailscale funnel --bg 8000` gives a public `https://...ts.net` address. In the Tailscale
  admin console allow Funnel for the laptop first.
- **Cloudflare Tunnel with your own domain** (about 150 to 300 CZK a year for the domain): install `cloudflared`, then
  `cloudflared tunnel login` and `cloudflared tunnel create sousto`, and write `config.yml`:
  ```yaml
  tunnel: <tunnel id>
  credentials-file: C:\Users\<you>\.cloudflared\<tunnel id>.json
  ingress:
    - hostname: sousto.example.com
      service: http://127.0.0.1:8000
    - service: http_status:404
  ```
  Then `cloudflared tunnel route dns sousto sousto.example.com` and `cloudflared service install`.

Before you invite strangers, know what changes. Sousto was built for you and people you trust:

- With `REGISTRATION=open` anyone can create an account. Everybody brings their own AI keys, so the AI costs
  nothing to you, but photos and diaries of other people are then stored on your laptop, and you are responsible
  for them (privacy law, a privacy notice).
- There is no e-mail verification and no e-mail password reset. The attempt limits are in memory.
- Keep `REGISTRATION=closed` and add accounts yourself, or treat the public version as a project of its own.
  The README lists what is missing for a real public service.

Check `security.log` after you publish. If every line says `ip=127.0.0.1`, the tunnel does not pass visitor
addresses and the attempt limits are shared by everybody.
