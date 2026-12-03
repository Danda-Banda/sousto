# Sousto

**Snap. Count. Done.**

Sousto is a personal calorie and nutrient tracker that works from a photo of your meal.
It is a small self-hosted web app (a PWA you can add to your phone's home screen), so your
diary stays on your own computer.

[Česky](README.cs.md)

> Estimates are approximate. Sousto is not a medical device and does not replace advice
> from a doctor or dietitian. Daily goals are calculated for ages 14 and up; under 18 the numbers
> are only a rough guide and weight loss is switched off.

## What it does

- **Photo to nutrients.** Take a photo, get a list of foods with grams, calories, protein,
  carbs, sugar, fat, fibre, saturated fat and salt, plus a 1-10 health score.
- **Several AI models at once.** Every model you configure answers in parallel. The first answer
  shows immediately and is refined as the others arrive. With three or more models, the most extreme
  outlier is dropped, and the app shows how much the models agree.
- **Checked against a food database.** Ingredients are looked up in USDA FoodData Central and
  the per-100 g values are used when they are plausible (marked "USDA").
- **Other ways to add food.** Describe the meal in text, scan a barcode or a nutrition label,
  search Open Food Facts and USDA, re-add favourites, recent meals or yesterday, save recipes.
- **Learns your portions.** If you correct grams the same way twice, it offers your portion next time.
- **Daily goals from a short questionnaire** (Mifflin-St Jeor for adults, a youth equation under 18), with your own overrides. Water
  tracking, 7-day nutrient detail, CSV export.
- **Backup and restore inside the app.** Profile > Download backup (JSON) saves your meals (with photos), water, recipes,
  learned portions and goals; Restore from backup adds them to any account, on any computer. Nothing is deleted,
  duplicates are skipped, and the file contains no passwords or AI keys. There is also a CSV export.
- **Languages:** Czech, English, Slovak, German, Polish. The AI names foods in your language.
- **No paid APIs required.** Bring your own keys: Google Gemini, OpenRouter, GitHub Models,
  Mistral, OVHcloud, or any OpenAI-compatible endpoint. Free tiers work.

## Requirements

- Python 3.12 or newer
- An API key for at least one AI provider (added in the app under Profile > AI providers)
- Optional: a free [USDA API key](https://fdc.nal.usda.gov/api-key-signup) (without it the shared
  `DEMO_KEY` is used and may be rate limited)

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then set SITE_PASSWORD
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>, enter the access password, create an account, fill in the
questionnaire and add an AI key. Instead of the last command you can run `start.ps1` (Windows) or `./start.sh` (Linux, macOS).

**For a laptop that should run all the time**, use `tools/install-windows.ps1` instead; it sets up autostart,
nightly backups and a private Tailscale address. See [docs/HOSTING.md](docs/HOSTING.md).

Configuration is in `.env`; every option is explained in `.env.example`.
After you have created your accounts, set `REGISTRATION=closed`.

## Using it from your phone

Run the server on a computer that stays on and reach it privately through [Tailscale](https://tailscale.com),
or publish it later through a tunnel. Never open a port on your router. Step by step, including autostart, backups
and updates: [docs/HOSTING.md](docs/HOSTING.md).

## Security and privacy

- The whole site sits behind an access password (signed cookie), then per-account login.
  Passwords use PBKDF2-SHA256 (600,000 iterations). Optional two-factor authentication (TOTP) with
  recovery codes. Optional Google sign-in ([docs/GOOGLE_LOGIN.md](docs/GOOGLE_LOGIN.md)).
- AI keys and 2FA secrets are encrypted in the database (`SECRET_KEY` or the `.secret_key` file).
  Back that file up together with `data.db`.
- AI provider URLs must be HTTPS on a public address. Uploaded photos are re-encoded and size-limited.
- **Your photo is sent only to the AI providers you set up.** Database search sends the search
  text or barcode to USDA and Open Food Facts. The diary itself is stored only in `data.db` on your server.
- Details, known limitations and a checklist: [docs/SECURITY.md](docs/SECURITY.md).

## Backup and moving to another computer

- **In the app:** Profile > Download backup (JSON). On the new computer create an account and use Restore from backup.
  This moves one account's data. It does not move passwords or AI keys; add those again.
- **The whole server:** copy `data.db` and `.secret_key` (the nightly backup in `backups/` has both).
  See [docs/HOSTING.md](docs/HOSTING.md).

## Recovering access

```bash
python reset_password.py username new-password
python reset_2fa.py username
```

## Project layout

| Path | What it is |
|---|---|
| `main.py` | FastAPI backend, SQLite database, AI pipeline |
| `static/` | The frontend: `index.html` (vanilla JS, no build step), `gate.html`, `i18n/*.json` (translations) |
| `tools/` | `install-windows.ps1`, `backup.py`, `i18n_check.py` |
| `tests/` | Backend tests: `python tests/test_backend.py` (works on a temporary copy, never touches your `data.db`) |
| `docs/` | Hosting, security, Google sign-in, translating, and the GitHub Pages landing page |
| `brand/` | Logo files and brand notes |
| `reset_password.py`, `reset_2fa.py` | Recovery scripts (see above) |
| `start.ps1`, `start.sh` | Start the server |

## Ideas for later

Good next steps for a personal, self-hosted app:

- Weight and measurement log with a trend chart, weekly and monthly summaries.
- Reminders (web push) for meals and water.
- A status line in Profile: last backup, free disk space, uptime.
- Photos taken offline are analysed when the connection returns.
- Vitamins and minerals from USDA where available; live barcode scanning in the camera view.
- Local AI models (for example through Ollama, `ALLOW_PRIVATE_PROVIDERS=1`): private and without API keys.
- Meal planning, a shopping list from recipes, recipes shared between family accounts.
- README in Slovak, German and Polish, and a review of the translations by native speakers.

What is missing before it could be a **public service for strangers**:

- E-mail verification and password reset by e-mail.
- Limits per account for AI use and storage (`DAILY_LIMIT` is for the whole server today) and abuse protection.
- Attempt limits that survive a restart, and correct client addresses behind a proxy.
- Admin view (accounts, disk usage) and deleting an account with all its data from the app.
- A privacy notice and terms of use; backups to a second place; monitoring and alerts.
- If many people use it: PostgreSQL instead of SQLite and a queue for the AI jobs.

## Data sources and licenses

- Nutrient data: [USDA FoodData Central](https://fdc.nal.usda.gov) (CC0) and
  [Open Food Facts](https://openfoodfacts.org) (ODbL; product images CC BY-SA).
- Icons: Lucide (ISC) and Feather (MIT).
- Full list including Python dependencies: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- The source code is MIT licensed ([LICENSE](LICENSE)). The name Sousto, the logo and the app icons
  are not covered by the license: a fork should use its own.

The same information is available in the app under Profile > Settings > About.
