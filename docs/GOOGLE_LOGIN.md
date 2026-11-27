# Přihlášení přes Google (volitelné)

Funkce se zapne nastavením `GOOGLE_CLIENT_ID`. Bez něj se tlačítko vůbec nezobrazí.

## Nastavení (zdarma, bez platební karty)

1. V [Google Cloud Console](https://console.cloud.google.com) vytvoř nový projekt.
2. **APIs & Services > OAuth consent screen**: typ uživatele External, název aplikace, kontaktní e-mail. Stav nech *Testing* a v části *Test users* přidej e-maily, které se mají přihlašovat.
3. **Credentials > Create credentials > OAuth client ID**: typ *Web application*.
   - *Authorized JavaScript origins*: adresa, na které aplikaci otevíráš (`https://tvoje-adresa`, bez lomítka na konci; lokálně `http://localhost:8000`).
   - *Authorized redirect URIs*: nevyplňuj, nejsou potřeba.
4. Zkopíruj *Client ID* (končí na `.apps.googleusercontent.com`). *Client secret* nepotřebuješ.
5. Do `.env` přidej:

   ```
   GOOGLE_CLIENT_ID=zkopirovane-id.apps.googleusercontent.com
   GOOGLE_ALLOWED_EMAILS=tvuj@example.com,dalsi@example.com
   ```

   `GOOGLE_ALLOWED_EMAILS` doporučuji vyplnit, jinak se může přes Google zaregistrovat kdokoli, kdo projde přístupovým heslem (při `REGISTRATION=open`).
6. Restartuj server.

## Jak to funguje

- Existující účet propojíš v **Profil > Přihlášení a zabezpečení > Google**. Pak stačí tlačítko Google.
- Nový účet se přes Google založí jen při `REGISTRATION=open`.
- Přihlášení přes Google se neptá na dvoufázové ověření aplikace (spoléhá na zabezpečení Google účtu).
- Odpojit Google jde jen u účtu, který má nastavené heslo.
- Zapomenuté heslo: přihlas se přes Google, v Profilu zvol *Heslo > Změnit* a potvrď přes Google. Server neposílá e-maily. Bez Googlu zbývá `python reset_password.py jmeno nove-heslo`.

## Když tlačítko není vidět

- `GOOGLE_CLIENT_ID` musí být v `.env` a server restartovaný.
- Adresa v *Authorized JavaScript origins* se musí přesně shodovat s adresou v prohlížeči. Změna v konzoli se projeví po pár minutách.
- Vypni blokátor reklam pro tuto stránku (blokuje `accounts.google.com`).
- „Access blocked“ znamená, že e-mail není v seznamu *Test users*.
