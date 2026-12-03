# Sousto

**Vyfoť. Spočítej. Hotovo.**

Sousto je osobní počítadlo kalorií a živin z fotky jídla. Je to malá webová aplikace (PWA, kterou
přidáš na plochu telefonu), kterou si provozuješ sám, takže deník zůstává na tvém počítači.

[English](README.md)

> Odhady jsou orientační. Sousto není zdravotnický prostředek a nenahrazuje radu lékaře ani
> dietologa. Denní cíle se počítají od 14 let; do 18 let jsou čísla jen orientační a hubnutí je vypnuté.

## Co umí

- **Z fotky na živiny.** Vyfotíš jídlo a dostaneš seznam potravin s gramy, kalorie, bílkoviny,
  sacharidy, cukry, tuky, vlákninu, nasycené tuky a sůl, plus zdravotní skóre 1 až 10.
- **Víc AI modelů najednou.** Každý model, který nastavíš, odpovídá souběžně. První odpověď se
  ukáže hned a zpřesňuje se, jak dorazí ostatní. Při třech a více modelech se vyřadí nejvíce
  odlehlý odhad a aplikace ukáže, jak moc se modely shodují.
- **Kontrola proti databázi potravin.** Suroviny se ověřují v USDA FoodData Central a pokud jsou
  hodnoty na 100 g věrohodné, použijí se (označeno „USDA“).
- **Další způsoby přidání jídla.** Popis textem, čárový kód nebo etiketa, hledání v Open Food
  Facts a USDA, znovu přidat oblíbená, nedávná nebo včerejší jídla, recepty.
- **Učí se tvé porce.** Když dvakrát stejně opravíš gramy, příště ti nabídne tvoji porci.
- **Denní cíle z krátkého dotazníku** (Mifflin-St Jeor pro dospělé, vzorec pro mládež do 18 let) s vlastními úpravami. Pitný režim,
  7denní detail živin, export do CSV.
- **Záloha a obnova přímo v aplikaci.** Profil > Stáhnout zálohu (JSON) uloží jídla (s fotkami), vodu, recepty,
  naučené porce a cíle; Obnovit ze zálohy je přidá do libovolného účtu na libovolném počítači. Nic se nemaže,
  duplicity se přeskočí a soubor neobsahuje hesla ani AI klíče. Je tu i export do CSV.
- **Jazyky:** čeština, angličtina, slovenština, němčina, polština. AI pojmenuje jídla ve tvém jazyce.
- **Bez placených API.** Použiješ vlastní klíče: Google Gemini, OpenRouter, GitHub Models, Mistral,
  OVHcloud nebo libovolný OpenAI kompatibilní endpoint. Fungují i bezplatné tarify.

## Požadavky

- Python 3.12 nebo novější
- API klíč aspoň jednoho AI poskytovatele (přidáš ho v aplikaci: Profil > AI poskytovatelé)
- Volitelně bezplatný [klíč USDA](https://fdc.nal.usda.gov/api-key-signup) (bez něj se používá
  sdílený `DEMO_KEY`, který může být omezený)

## Rychlý start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # a nastav SITE_PASSWORD
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Otevři <http://127.0.0.1:8000>, zadej přístupové heslo, vytvoř účet, vyplň dotazník a přidej AI klíč.
Místo posledního příkazu můžeš spustit `start.ps1` (Windows) nebo `./start.sh` (Linux, macOS).

**Pro notebook, který má běžet pořád,** použij místo toho `tools/install-windows.ps1`; nastaví autostart, noční zálohy
a soukromou adresu přes Tailscale. Viz [docs/HOSTING.cs.md](docs/HOSTING.cs.md).

Nastavení je v souboru `.env`, každá volba je vysvětlená v `.env.example`.
Po vytvoření účtů nastav `REGISTRATION=closed`.

## Použití z telefonu

Server spusť na počítači, který zůstává zapnutý, a dostaň se k němu soukromě přes [Tailscale](https://tailscale.com),
nebo ho později zveřejni přes tunel. Nikdy neotevírej port na routeru. Krok za krokem včetně autostartu, záloh
a aktualizací: [docs/HOSTING.cs.md](docs/HOSTING.cs.md).

## Bezpečnost a soukromí

- Celý web je za přístupovým heslem (podepsaný cookie), potom následuje přihlášení do účtu.
  Hesla používají PBKDF2-SHA256 (600 000 iterací). Volitelné dvoufázové ověření (TOTP) se
  záložními kódy. Volitelné přihlášení přes Google ([docs/GOOGLE_LOGIN.cs.md](docs/GOOGLE_LOGIN.cs.md)).
- AI klíče a tajemství 2FA jsou v databázi šifrované (`SECRET_KEY` nebo soubor `.secret_key`).
  Zálohuj ho spolu s `data.db`.
- Adresy AI poskytovatelů musí být HTTPS na veřejné adrese. Nahrané fotky se překódují a mají limit velikosti.
- **Fotka se odešle jen AI poskytovatelům, které sis nastavil.** Hledání v databázi posílá text nebo
  čárový kód do USDA a Open Food Facts. Samotný deník je uložený jen v `data.db` na tvém serveru.
- Podrobnosti, známá omezení a kontrolní seznam: [docs/SECURITY.cs.md](docs/SECURITY.cs.md).

## Záloha a stěhování na jiný počítač

- **V aplikaci:** Profil > Stáhnout zálohu (JSON). Na novém počítači si vytvoř účet a použij Obnovit ze zálohy.
  Přenese data jednoho účtu. Hesla a AI klíče nepřenáší, ty zadej znovu.
- **Celý server:** zkopíruj `data.db` a `.secret_key` (noční záloha ve `backups/` má obojí).
  Viz [docs/HOSTING.cs.md](docs/HOSTING.cs.md).

## Obnovení přístupu

```bash
python reset_password.py jmeno nove-heslo
python reset_2fa.py jmeno
```

## Struktura projektu

| Cesta | Co to je |
|---|---|
| `main.py` | Backend ve FastAPI, databáze SQLite, AI pipeline |
| `static/` | Frontend: `index.html` (čisté JS, bez buildu), `gate.html`, `i18n/*.json` (překlady) |
| `tools/` | `install-windows.ps1`, `backup.py`, `i18n_check.py` |
| `tests/` | Testy backendu: `python tests/test_backend.py` (pracuje na dočasné kopii, tvé `data.db` se nedotkne) |
| `docs/` | Provoz, bezpečnost, přihlášení přes Google, překlady a landing page pro GitHub Pages |
| `brand/` | Soubory loga a manuál značky |
| `reset_password.py`, `reset_2fa.py` | Skripty pro obnovu přístupu (viz výše) |
| `start.ps1`, `start.sh` | Spuštění serveru |

## Nápady do budoucna

Dobré další kroky pro osobní aplikaci, kterou si sám provozuješ:

- Záznam váhy a míry s grafem trendu, týdenní a měsíční souhrny.
- Připomínky (web push) na jídlo a pití.
- Stavový řádek v Profilu: poslední záloha, volné místo na disku, doba běhu.
- Fotky pořízené offline se analyzují, až se vrátí připojení.
- Vitaminy a minerály z USDA, kde jsou k dispozici; živé čtení čárových kódů v zobrazení kamery.
- Lokální AI modely (například přes Ollamu, `ALLOW_PRIVATE_PROVIDERS=1`): soukromě a bez API klíčů.
- Plánování jídel, nákupní seznam z receptů, recepty sdílené mezi rodinnými účty.
- README ve slovenštině, němčině a polštině a kontrola překladů rodilými mluvčími.

Co chybí, aby z toho byla **veřejná služba pro cizí lidi**:

- Ověření e-mailu a obnova hesla e-mailem.
- Limity na účet pro AI a úložiště (`DAILY_LIMIT` dnes platí pro celý server) a ochrana proti zneužití.
- Limity pokusů, které přežijí restart, a správné adresy klientů za proxy.
- Správcovský pohled (účty, využití disku) a smazání účtu se všemi daty přímo z aplikace.
- Zásady soukromí a podmínky užití; zálohy na druhé místo; monitoring a upozornění.
- Při větším počtu uživatelů PostgreSQL místo SQLite a fronta pro AI úlohy.

## Zdroje dat a licence

- Údaje o živinách: [USDA FoodData Central](https://fdc.nal.usda.gov) (CC0) a
  [Open Food Facts](https://openfoodfacts.org) (ODbL; obrázky výrobků CC BY-SA).
- Ikony: Lucide (ISC) a Feather (MIT).
- Úplný seznam včetně Python knihoven: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Zdrojový kód je pod licencí MIT ([LICENSE](LICENSE)). Název Sousto, logo a ikony aplikace licence
  nepokrývá: fork by měl mít vlastní.

Stejné informace jsou v aplikaci: Profil > Nastavení > O aplikaci.
