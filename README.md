# Sousto

Osobní počítadlo kalorií a maker z fotky jídla. Webová aplikace (PWA) s backendem ve FastAPI a databází SQLite. Běží na tvém vlastním počítači, data zůstávají u tebe.

*English: a self-hosted personal calorie and macro tracker. Take a photo of your meal, several AI models estimate the ingredients and portions, the result is cross-checked against USDA data. FastAPI + SQLite + a single-file PWA frontend (Czech and English UI). You bring your own AI API keys (free tiers work). No cloud service, no telemetry.*

> **Upozornění:** odhady z fotek jsou orientační. Aplikace není zdravotnická pomůcka a nenahrazuje radu lékaře nebo dietologa.

## Co umí

- **Foto jídla:** AI rozpozná položky, odhadne gramáž a spočítá kalorie, bílkoviny, cukry, tuky, vlákninu, nasycené tuky a sůl. Více modelů běží paralelně, výsledky se sloučí a ověří v USDA. Když si AI není jistá, vyzve k další fotce.
- **Další způsoby zadání:** popis textem, čárový kód (Open Food Facts), etiketa z fotky, hledání v databázi.
- **Rychlé zadávání:** oblíbená, nedávná, včerejšek jedním klepnutím a vlastní recepty s přepočtem na porci.
- **Paměť oprav:** když opakovaně upravuješ gramy stejné suroviny, příště nabídne tvoje porce.
- **Domov:** kalorie a makra za den, další živiny, voda, seznam jídel, kalendář, série dnů.
- **Účty a zabezpečení:** registrace, přístupové heslo k webu, dvoufázové ověření (TOTP), volitelné přihlášení přes Google, omezení počtu pokusů, uložené AI klíče jsou šifrované.
- **PWA:** instalace na plochu telefonu, světlý a tmavý režim, čeština a angličtina, podpora velkého písma, export do CSV.

## Požadavky

- Python 3.12 nebo novější
- vlastní klíč k nějaké AI (v Profilu jsou předvolby: Google Gemini, OpenRouter, GitHub Models, Mistral, OVHcloud bez klíče a vlastní adresa kompatibilní s OpenAI)

## Rychlý start

**Linux a macOS**

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
cp .env.example .env        # a uprav hodnoty
bash start.sh
```

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Pak otevři <http://127.0.0.1:8000>, zaregistruj se a v **Profil > AI poskytovatelé** přidej svůj klíč.

**Čtečka čárových kódů (volitelné, jednou):** prohlížeče bez vestavěné podpory potřebují knihovnu ZXing (Apache-2.0), která se do repozitáře nepřibaluje:

```bash
curl -L https://cdn.jsdelivr.net/npm/@zxing/library@0.21.3/umd/index.min.js -o static/zxing.min.js
```

## Nastavení (`.env`)

Všechny proměnné jsou popsané v `.env.example`. Nejdůležitější:

| Proměnná | Význam |
|---|---|
| `SITE_PASSWORD` | přístupové heslo k celému webu, nastav dlouhé, pokud web poběží mimo tvůj počítač |
| `REGISTRATION` | `open` nebo `closed`; po založení svých účtů dej `closed` |
| `SHARED_AI` | `1` = uživatelé smějí používat AI klíče ze serveru |
| `GOOGLE_CLIENT_ID`, `GOOGLE_ALLOWED_EMAILS` | přihlášení přes Google, viz [docs/GOOGLE_LOGIN.md](docs/GOOGLE_LOGIN.md) |
| `SECRET_KEY` | šifrovací klíč; prázdné = vytvoří se soubor `.secret_key` |

Soubory `.env`, `.secret_key`, `data.db` a `security.log` jsou v `.gitignore` a nikdy se nenahrávají.

## Přístup z telefonu

Instalace PWA a přihlášení vyžadují HTTPS. Nejjednodušší je Tailscale (Serve nebo Funnel), případně reverzní proxy s certifikátem. Před zveřejněním na internet si přečti [docs/SECURITY.md](docs/SECURITY.md): nastav `SITE_PASSWORD`, dej `REGISTRATION=closed` a zapni dvoufázové ověření.

## Soukromí

Aplikace nemá žádnou telemetrii. Z tvého počítače odchází jen:

- fotky a texty jídel k **AI poskytovatelům, které sis sám nastavil**,
- dotazy na potraviny a čárové kódy do **Open Food Facts** a **USDA FoodData Central**,
- komunikace s **Googlem**, pokud zapneš přihlášení přes Google.

Data (jídla, účty, šifrované AI klíče) jsou v lokální databázi `data.db`. Zálohuj ji spolu s `.secret_key`.

## Struktura

```
main.py            backend (FastAPI, SQLite)
static/            frontend (index.html), brána, ikony
brand/             logo a manuál značky
docs/              bezpečnost a přihlášení přes Google
reset_password.py  ruční změna hesla:  python reset_password.py jmeno nove-heslo
reset_2fa.py       vypnutí 2FA:        python reset_2fa.py jmeno
```

## Poděkování a zdroje dat

- [Open Food Facts](https://world.openfoodfacts.org) (data pod licencí ODbL)
- [USDA FoodData Central](https://fdc.nal.usda.gov) (volná data)
- [ZXing-js](https://github.com/zxing-js/library) (Apache-2.0, volitelně)

## Licence

Kód je pod licencí [MIT](LICENSE).

Název **Sousto**, logo a ikony ve složce `brand` a `static` nejsou součástí licence MIT. Pro vlastní upravenou verzi nebo vlastní provoz pod jiným jménem použij prosím vlastní název a vlastní logo.
