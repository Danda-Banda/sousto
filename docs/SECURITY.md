# Bezpečnost

## Co aplikace dělá

- **Hesla:** PBKDF2-HMAC-SHA256 se solí, 600 000 iterací, porovnání v konstantním čase; starší účty se přehashují při prvním přihlášení.
- **Přístupová brána:** volitelné `SITE_PASSWORD`, podepsaný cookie (HttpOnly, SameSite=Strict, Secure přes HTTPS).
- **Relace:** v databázi je jen otisk tokenu, nejvýše 9 zařízení, platnost 90 dní, token v hlavičce (žádné CSRF).
- **Dvoufázové ověření:** TOTP (RFC 6238) bez cizí knihovny, ochrana proti opakovanému použití kódu, 8 jednorázových záložních kódů uložených jen jako otisky. Zapnutí 2FA odhlásí ostatní zařízení.
- **Přihlášení přes Google:** ID token se ověřuje na serveru (podpis, vydavatel, aplikace, platnost, ověřený e-mail a jednorázový nonce). Skript a okna Googlu se povolí v CSP jen při nastaveném `GOOGLE_CLIENT_ID`.
- **AI poskytovatelé:** adresa musí být https na veřejné IP (kontrola při uložení i při každém volání, přesměrování vypnutá). Uložené klíče a tajemství 2FA jsou šifrované (Fernet).
- **Nahrávání fotek:** limit velikosti i počtu pixelů, obrázek se znovu zakóduje (zahodí se metadata).
- **Databáze a výstup:** všechny dotazy jsou parametrizované, data se do HTML vkládají přes escapování, CSV export chrání proti vzorcům (`=`, `+`, `-`, `@`).
- **Hlavičky:** CSP, `nosniff`, HSTS, COOP, Permissions-Policy, API bez cache, dokumentace API vypnutá.
- **Omezení pokusů** u přihlášení, 2FA, přístupové brány a Google přihlášení; audit v `security.log` (bez hesel a tokenů).

## Doporučení pro provoz

1. Nastav dlouhé `SITE_PASSWORD` (16+ znaků) a po založení svých účtů `REGISTRATION=closed`.
2. Zapni dvoufázové ověření (Profil) a ulož si záložní kódy mimo telefon.
3. Zálohuj `data.db` a `.secret_key` (bez klíče se uložené AI klíče nedají přečíst).
4. Pravidelně aktualizuj knihovny: `pip install -U -r requirements.txt`.
5. Server spouštěj pod běžným uživatelem a drž aktuální systém.
6. Občas zkontroluj `security.log` (hodně řádků `login_fail` nebo `gate_fail` znamená, že někdo hádá heslo).
7. Za reverzní proxy ověř, že se předává skutečná IP návštěvníka (`X-Forwarded-For`), jinak jsou limity pokusů společné pro všechny.

## Známá omezení

- CSP povoluje inline skripty (`'unsafe-inline'`), protože frontend je jeden soubor. Ochranou je důsledné escapování dat a žádné cizí skripty.
- Omezení pokusů je jen v paměti (po restartu se nuluje) a navázané na jméno: kdo zná tvoje jméno, může ti přihlášení na pár minut zablokovat.
- Mezi kontrolou a voláním adresy AI poskytovatele je teoreticky úzké okno pro DNS rebinding (vyžaduje účet a přístupové heslo).
- Přihlášený uživatel může poslat upload bez hlavičky `Content-Length` a zabrat dočasné místo na disku.
- Server neposílá e-maily, obnova hesla je přes Google nebo `reset_password.py`.

## Nahlášení zranitelnosti

Zranitelnost prosím nehlas veřejným issue. Použij na GitHubu záložku **Security > Report a vulnerability** (soukromé hlášení), případně napiš majiteli repozitáře.
