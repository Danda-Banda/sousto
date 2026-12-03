# Changelog

## 19

- New: Profile > Settings > About, with data sources, licenses and a privacy summary. Results from barcodes
  are credited to Open Food Facts.
- New: backup and restore inside the app (Profile): a JSON file with meals (with photos), water, recipes, learned
  portions and goals, without passwords or AI keys. Restoring adds to the account, skips duplicates, deletes nothing.
- New: five interface languages (Czech, English, Slovak, German, Polish). Long words and large text sizes
  no longer overflow.
- New: `tools/install-windows.ps1` (autostart, nightly backup, private Tailscale address), `tools/backup.py`,
  `tools/i18n_check.py`, `start.sh`, backend tests in `tests/`.
- New: README in English and Czech, `docs/` (hosting, security, Google sign-in, translating), landing page for
  GitHub Pages, `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md`, `.env.example`.
- Tests: 156 checks, including Google token verification with a locally generated key and the import with hostile files.
- Fixed: the sentence with age, height and weight in the questionnaire stayed partly in Czech in other languages.
- Fixed: 13 server error messages were shown in Czech in all other languages.
- Fixed: after a sign-in an account could keep 10 sessions instead of the documented 9.
- Changed: the recovery scripts find `data.db` next to themselves, so they work from any folder.
- Docs: age rule corrected (goals are calculated from age 14; under 18 weight loss is off).

## 18

- Re-add tab with favourites, recent meals, yesterday and recipes; one tap adds a meal.
- Recipes: name, portions and ingredients, calculated by the AI, add one portion with one tap.
- Learned portions: when you correct grams twice the same way, the app offers your portion next time.
- The letters in the logo are slightly bolder.

## 17

- New mark "Ou" and new logo, app icons (including maskable) and favicon; brand manual in `brand/`.
- Cleaner Home screen.

## 16

- The app is called Sousto: new name, logo, icon, favicon and manifest.

## 15 (as Kalorie)

- Optional Google sign-in; password change inside the app; desktop layout fix.

## 14

- 14.1: security review: stronger password hashing (600,000 iterations, old hashes upgraded at the next
  sign-in), 2FA signs out other devices.
- 14.0: two-factor authentication (TOTP) with recovery codes.

Versions before 14 were not documented.
