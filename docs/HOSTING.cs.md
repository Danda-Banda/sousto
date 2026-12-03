# Provoz Sousta doma

[English](HOSTING.md)

Cíl: používat Sousto z telefonu, se serverem na starém notebooku, který běží pořád, zdarma a bez otevírání čehokoli
na routeru.

## Jednoduchá cesta: soukromě, jen tvoje zařízení

Tailscale vytvoří soukromou síť tvých zařízení. Sousto je pak dostupné z tvého telefonu a od nikoho jiného.

1. Zkopíruj složku projektu na notebook (například `C:\Sousto`). Nainstaluj
   [Python 3.12+](https://www.python.org/downloads/) (zaškrtni „Add to PATH“) a
   [Tailscale](https://tailscale.com/download) na notebook **i** na telefon, přihlášené ke stejnému účtu.
2. V administraci Tailscale otevři **DNS** a zapni **MagicDNS** a **HTTPS Certificates** (jednou). Pak otevři
   **Machines**, najdi notebook a zvol **Disable key expiry**. Bez toho notebook asi po šesti měsících
   z tvé sítě vypadne.
3. Otevři PowerShell **jako správce** a spusť:
   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\Sousto\tools\install-windows.ps1
   ```
   První spuštění vytvoří `.env` a skončí: otevři ho, nastav `SITE_PASSWORD` (16 a více znaků), ulož
   a příkaz spusť znovu.
4. V telefonu (se zapnutým Tailscale) otevři adresu `https://<notebook>.<tvoje-sit>.ts.net`, kterou skript
   vypíše, vytvoř si účet a přidej stránku na plochu.

Skript můžeš spouštět opakovaně. Udělá tohle:

- nainstaluje balíčky do virtuálního prostředí (`.venv`)
- vytvoří úlohu **Sousto server**: spustí se po startu, nepotřebuje přihlášení a po pádu se sama restartuje
- vytvoří úlohu **Sousto backup**: každou noc ve 3:00 kopii databáze (viz Zálohy)
- vypne uspávání a akci při zavření víka, dokud je notebook v zásuvce
- zveřejní aplikaci soukromě příkazem `tailscale serve --bg 8000`

## Aby běžel pořád

- Nech notebook v zásuvce. Staré baterie mohou nabobtnat; zkontroluj ji, případně ji vyndej, pokud notebook běží i bez ní.
- Po aktualizaci Windows a restartu se nemusí nikdo přihlašovat. Server i Tailscale naběhnou po startu. V nastavení
  Windows nastav **Doba aktivity**, ať tě restart při používání aplikace nepřekvapí.
- Vyzkoušej to jednou: restartuj notebook, počkej dvě minuty a otevři adresu v telefonu.
- Zastavení serveru: `Stop-ScheduledTask "Sousto server"`. Spuštění: `Start-ScheduledTask "Sousto server"`.
  Chyby uvidíš, když v okně spustíš `.\start.ps1`.

Na Linuxu nebo macOS spusť `./start.sh`. Na Linuxu můžeš server udržet službou systemd:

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

## Zálohy

Celý deník je `data.db`. Klíč, který dešifruje AI klíče a tajemství 2FA, je `.secret_key` (nebo `SECRET_KEY`
v `.env`). Noční úloha zkopíruje obojí do `backups\sousto-<datum>\` a nechá nejnovějších 14.

- **Složku `backups` občas zkopíruj mimo notebook** (jiný disk, cloud). Záloha na stejném disku nepřežije
  smrt disku. Složka obsahuje klíč, ukládej ji soukromě.
- Ruční záloha jinam: `.\.venv\Scripts\python.exe tools\backup.py D:\sousto-zalohy`.
- Obnova: zastav server, zkopíruj `data.db` a `.secret_key` ze zálohy do složky projektu a server spusť.

## Stěhování na jiný počítač

- **Jeden účet, z aplikace:** Profil > Stáhnout zálohu (JSON) na starém serveru, pak Obnovit ze zálohy na novém
  (účet si nejdřív vytvoř). Přenesou se jídla s fotkami, voda, recepty, naučené porce a cíle; hesla a AI klíče ne.
- **Všechno:** zastav starý server, zkopíruj `data.db` a `.secret_key` (obojí, jinak nejdou přečíst AI klíče) do nové
  složky projektu a tam server spusť.

## Aktualizace

Vyměň změněné soubory a pak:

```powershell
.\.venv\Scripts\python.exe -m pip install -U -r requirements.txt
Stop-ScheduledTask "Sousto server"; Start-ScheduledTask "Sousto server"
```

Databáze se doplní sama. Po přejmenování nebo nových ikonách odeber aplikaci z plochy telefonu a přidej ji znovu.

## Později: zpřístupnění na internetu

Dvě bezplatné cesty, obě bez otevření portu na routeru. Uvicorn nech na `127.0.0.1`.

- **Tailscale Funnel:** `tailscale funnel --bg 8000` dá veřejnou adresu `https://...ts.net`. V administraci Tailscale
  nejdřív povol Funnel pro notebook.
- **Cloudflare Tunnel s vlastní doménou** (asi 150 až 300 Kč ročně za doménu): nainstaluj `cloudflared`, pak
  `cloudflared tunnel login` a `cloudflared tunnel create sousto` a napiš `config.yml`:
  ```yaml
  tunnel: <id tunelu>
  credentials-file: C:\Users\<ty>\.cloudflared\<id tunelu>.json
  ingress:
    - hostname: sousto.example.com
      service: http://127.0.0.1:8000
    - service: http_status:404
  ```
  Potom `cloudflared tunnel route dns sousto sousto.example.com` a `cloudflared service install`.

Než pustíš cizí lidi, vědz, co se mění. Sousto vzniklo pro tebe a lidi, kterým věříš:

- S `REGISTRATION=open` si může účet založit kdokoli. Každý používá vlastní AI klíče, takže tě AI nic nestojí, ale
  fotky a deníky cizích lidí jsou pak uložené na tvém notebooku a ty za ně odpovídáš (ochrana osobních údajů,
  zásady soukromí).
- Chybí ověření e-mailu a obnova hesla e-mailem. Limity pokusů jsou jen v paměti.
- Nech `REGISTRATION=closed` a účty přidávej sám, nebo bereš veřejnou verzi jako samostatný projekt.
  README uvádí, co k opravdové veřejné službě chybí.

Po zveřejnění se podívej do `security.log`. Pokud je na každém řádku `ip=127.0.0.1`, tunel adresy návštěvníků
nepředává a limity pokusů jsou pro všechny společné.
