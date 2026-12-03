# Bezpečnost

[English](SECURITY.md)

Sousto je určené k provozu na tvém počítači pro tebe a pár lidí, kterým věříš. Tato stránka popisuje,
co kód dělá pro ochranu dat, co nedělá a co bys měl udělat ty.

## Co dělá kód

- **Přístupová brána.** Bez přístupového hesla se odmítne každý požadavek kromě stránky brány
  (podepsaný cookie: HttpOnly, SameSite=Strict, Secure přes HTTPS, 30 dní).
- **Účty.** Hesla používají PBKDF2-SHA256 se solí a 600 000 iteracemi a porovnávají se v konstantním
  čase. Starší otisky se přehashují při dalším přihlášení. Neexistující jména dostanou falešný otisk,
  aby čas odpovědi neprozradil, které účty existují.
- **Relace.** V databázi je jen otisk tokenu. Relace platí 90 dní, nejvýše 9 zařízení na účet. Změna
  hesla nebo zapnutí 2FA odhlásí ostatní zařízení. Token putuje v hlavičce, ne v cookie, takže
  CSRF nehrozí.
- **Dvoufázové ověření (volitelné).** TOTP (RFC 6238) s ochranou proti opakování, omezením pokusů
  a 8 jednorázovými záložními kódy uloženými jen jako otisky.
- **Přihlášení přes Google (volitelné).** ID token se ověřuje na serveru: podpis RS256, vydavatel,
  příjemce, platnost, ověřený e-mail a jednorázový nonce vázaný na účel a uživatele.
  `GOOGLE_ALLOWED_EMAILS` omezí, které účty se smějí přihlásit. Viz [GOOGLE_LOGIN.cs.md](GOOGLE_LOGIN.cs.md).
- **Tajemství v databázi.** AI klíče a tajemství 2FA jsou šifrované Fernetem. Klíčem je `SECRET_KEY`
  nebo vygenerovaný soubor `.secret_key`.
- **Adresy AI poskytovatelů.** Jen HTTPS na veřejnou IP adresu. Kontroluje se při uložení i při každém
  volání, přesměrování jsou vypnutá. Tím se blokují požadavky do domácí sítě, na localhost a na
  metadata cloudu.
- **Nahrávání.** Limit velikosti a počtu pixelů; každý obrázek se překóduje, čímž zmizí metadata
  a poškozený obsah.
- **Výstup.** SQL je parametrizované. Data z databáze a z internetu se před vložením do HTML escapují.
  CSV export neutralizuje buňky začínající `=`, `+`, `-` nebo `@`.
- **Hlavičky.** CSP, `nosniff`, HSTS, COOP, Permissions-Policy, API bez cache, dokumentace API vypnutá.
- **Záloha a obnova.** Export nikdy neobsahuje hesla, AI klíče, tajemství 2FA ani relace. Import přidává data jen do tvého
  účtu, každou položku ověřuje jako běžný záznam (neplatné přeskočí a spočítá), ignoruje id a user id v souboru, nic
  nemaže a je omezený na 6 pokusů za 15 minut a 60 MB.
- **Audit.** `security.log` zaznamenává neúspěšné pokusy o bránu a přihlášení bez tajemství.

## Známá omezení

- CSP povoluje inline skripty, protože frontend je jeden soubor. Ochranou je, že se všechna data
  escapují a nenačítá se žádný cizí skript.
- Omezení pokusů je jen v paměti (po restartu se nuluje). Po 8 špatných pokusech z jedné adresy pro jedno
  jméno, nebo po 30 špatných pokusech pro toto jméno odkudkoli, se další pokusy na 15 minut odmítnou.
  Kdo zná tvoje jméno, může ti tedy přihlášení na 15 minut zablokovat. Data tím nezíská.
- U adres poskytovatelů existuje velmi úzké okno pro DNS rebinding (kontrola se opakuje při každém
  volání a útočník by potřeboval účet a přístupové heslo).
- Přihlášený uživatel může poslat upload nebo import bez hlavičky `Content-Length` a zabrat dočasné místo na disku nebo paměť.
- Přihlášení přes Google obchází vlastní 2FA Sousta, protože se spoléhá na zabezpečení účtu Google.
  Chceš-li přísnější režim, nepropojuj Google u účtů s 2FA.
- Server neposílá e-maily, takže není obnova hesla e-mailem. Obnova je přes propojený Google nebo
  `python reset_password.py`.
- Nebylo ověřeno, zda Tailscale Funnel předává skutečnou IP návštěvníka. Podívej se do `security.log`:
  pokud je na každém řádku `ip=127.0.0.1`, jsou limity pokusů společné pro všechny.

## Co udělat

1. Po založení svých účtů nastav v `.env` `REGISTRATION=closed` a restartuj.
2. Přístupové heslo ať má aspoň 16 znaků a nepoužívej ho jinde.
3. Zálohuj `data.db` **i** `.secret_key` (dělá to `tools/backup.py` a `tools/install-windows.ps1` ho plánuje každou noc).
   Bez klíče se nedají přečíst AI klíče ani tajemství 2FA.
4. Server spouštěj pod běžným uživatelem, nikdy ne jako správce nebo SYSTEM, a udržuj aktuální
   operační systém i software tunelu.
5. Občas aktualizuj knihovny: `pip install -U -r requirements.txt`, pak restartuj.
6. Občas se podívej do `security.log`. Mnoho řádků `gate_fail` nebo `login_fail` znamená, že někdo hádá.
7. Zapni 2FA (Profil) a ulož záložní kódy jinde než v telefonu.
8. Uvicorn nech na `127.0.0.1` a zveřejňuj jen přes tunel. Viz [HOSTING.cs.md](HOSTING.cs.md).

## Nahlášení problému

Zranitelnosti prosím hlas soukromě: na záložce Security repozitáře zvol „Report a vulnerability“
(je-li zapnuté), jinak otevři issue, které říká jen to, že máš bezpečnostní hlášení, bez podrobností.
