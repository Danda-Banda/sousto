# Přihlášení přes Google (volitelné)

[English](GOOGLE_LOGIN.md)

Jednorázové nastavení, zdarma, bez platební karty. Bez `GOOGLE_CLIENT_ID` v `.env` se tlačítko
nezobrazí a všechno funguje s hesly.

## Nastavení

1. Otevři <https://console.cloud.google.com> a přihlas se. Vytvoř nový projekt (například „Sousto“).
2. Jdi na **APIs & Services > OAuth consent screen** (nebo **Google Auth Platform**):
   - Typ uživatele: External. Název aplikace: Sousto. E-mail podpory a kontakt: tvůj e-mail.
   - Stav nech **Testing** a v části **Test users** přidej e-maily, které se mají přihlašovat.
3. Jdi na **APIs & Services > Credentials > Create credentials > OAuth client ID**:
   - Application type: Web application. Name: Sousto.
   - **Authorized JavaScript origins:** adresa, na které aplikaci otevíráš, přesně jako v prohlížeči,
     s https a bez lomítka na konci, například `https://stroj.tvoje-sit.ts.net`.
     `http://localhost:8000` přidej jen tehdy, když ji používáš i lokálně.
   - **Authorized redirect URIs:** nech prázdné.
   - Create a zkopíruj **Client ID** (končí na `.apps.googleusercontent.com`). Client secret
     nepotřebuješ.
4. Do `.env` přidej:
   ```
   GOOGLE_CLIENT_ID=tvoje-id.apps.googleusercontent.com
   GOOGLE_ALLOWED_EMAILS=ty@example.com,dalsi@example.com
   ```
   Nastavit `GOOGLE_ALLOWED_EMAILS` doporučuji. Jinak si může přes Google založit účet každý, kdo
   projde přístupovým heslem, dokud je registrace otevřená.
5. Restartuj server. Na přihlašovací obrazovce se objeví tlačítko Google.

## Jak to funguje

- **Existující účet:** přihlas se heslem, pak Profil > Přihlášení a zabezpečení > Google > Propojit.
  Od té chvíle stačí tlačítko Google.
- **Nový účet:** při `REGISTRATION=open` se účet vytvoří při prvním přihlášení přes Google (jméno =
  e-mail). Při `REGISTRATION=closed` Google nové účty nezakládá, přihlásí se jen propojené účty.
- **Zapomenuté heslo:** přihlas se přes Google, pak Profil > Heslo > Změnit (nebo Nastavit) a potvrď
  to znovu přes Google. Bez Googlu použij `python reset_password.py jmeno nove-heslo` na počítači,
  kde běží server. Obnova e-mailem není, protože server neposílá e-maily.
- Přihlášení přes Google se neptá na kód 2FA Sousta. Přihlášení heslem se na něj dál ptá.
- Google jde odpojit jen u účtu, který má nastavené heslo.

## Když tlačítko není vidět

- Zkontroluj, že je `GOOGLE_CLIENT_ID` v `.env` a že byl server restartovaný (`/api/version` musí
  obsahovat `"google"`).
- Adresa v konzoli Googlu musí přesně odpovídat adrese v prohlížeči (https, bez lomítka). Změna
  v konzoli se projeví až za pár minut.
- Vypni pro stránku blokátory reklam; blokují `accounts.google.com`.
- „Access blocked“ znamená, že tvůj e-mail není v seznamu **Test users**.
