# Changelog

## v57 (2 Jan 2027)

- Meal detail: nutrients are shown as separate compact tiles.
- Offline queue: a photo stays until its analysis succeeds, and it can be deleted from its detail.
- Lite: same error headings and buttons as the server version; restores water and goals from a server backup; own daily goals work and survive the questionnaire.
- A failed new analysis or a late text analysis error no longer shows up on the wrong result or meal.
- Backups: work when `SECRET_KEY` is only in the environment; the second copy (`BACKUP_COPY_DIR`) gets only `SECRET_KEY` from `.env`; broken numbers are no longer restored as zero; a failed rename keeps the previous copy.
- The full backup includes the plate size, calibration and second provider settings.
- Removed the unused two-factor sign-in and signed-in devices code.
- The demo is generated from the app; website links point to the repository.

## v56 (29 Dec 2026)

- Lite: several AI providers (Google or custom OpenAI-compatible) using the app's provider sheet. CLAUDE.md added for Claude Code.

## v55 (29 Dec 2026)

- Lite: removed the empty profile card, the server backup note and the learned portions row.

## v54 (28 Dec 2026)

- Six sheets (quick add, AI key, weekly summary, own product, my products, devices) are anchored to the bottom again. Lite uses the app's AI key sheet and hides server-only controls in every language.

## v53 (28 Dec 2026)

- All website pages in English and Czech; the demo follows the page language.

## v52 (28 Dec 2026)

- Website uses the original design, split into pages with a menu, plus a pricing page. Lite: barcode and goal questionnaire work, server-only buttons are hidden.

## v51 (28 Dec 2026)

- Sousto Lite is now built from the main app interface (tools/build_lite.py). Home page in Czech and English with a menu and GitHub link. Brand folder back as docs/brand.

## v50 (27 Dec 2026)

- New dark website with three steps and a clickable demo (docs/demo.html).

## v49 (27 Dec 2026)

- The Czech feature list with screenshots is back (FUNKCE.html).

## v48 (27 Dec 2026)

- New look for Sousto Lite (ring, cards, bottom sheets), the README and the website.

## v47 (27 Dec 2026)

- Server settings removed from the app; they are read from .env only.

## v46 (27 Dec 2026)

- Folder cleanup: one README, docs/lite, developer tests, Docker files and start.sh removed from the package. 2FA and device list removed from the app. Server settings use bottom sheets with a drag handle.

## v45 (27 Dec 2026)

- Sousto Lite asks the browser for persistent storage.

## v44 (26 Dec 2026)

- Sousto Lite (docs/app): phone web app without a server. Version history merged from v1.

## v43 (25 Dec 2026)

- Version history moved from the feature guide to its own document (docs/HISTORIE.cs.md and .html).

## v42 (25 Dec 2026)

- Feature guide: highlighted screenshots showing where each setting is, and a version history.

## v41 (25 Dec 2026)

- Feature guide (FUNKCE) updated: server settings are described where they now are, in the app, with screenshots of the panels. Settings and data pages of the site corrected.

## v40 (25 Dec 2026)

- Server settings: the fold-out arrows are replaced by rows with a button that opens a bottom sheet.

## v39 (23 Dec 2026)

- The separate admin page is removed. Server settings are in Profile > Sign-in and security (admin only, Czech only). .env.example reduced to what cannot be set in the app.

## v38 (23 Dec 2026)

- Documentation merged into docs/src and built as a multi-page site (tools/site_build.py). Short READMEs. start.sh generates the first site password. Admin page in Czech and English.

## v37 (23 Dec 2026)

- Admin page: shared AI provider, local AI switch, reset of a user password or 2FA, back up now, test the health check. Install app button. Translations completed (the admin page itself is Czech only). The Windows installer generates the first site password. ZXing bundled for barcode reading.

## v36 (23 Dec 2026): server settings in the app

- New page /admin (admin = first account, or ADMIN_USERS): registration, site password, Google sign-in, nightly backup, health check, limits, USDA key. Saved in the database, overrides .env, applies at once. New test tests/test_admin.py.
- Known: tools/i18n_check.py reports the new Czech texts as untranslated.

## v35 (23 Dec 2026): screenshots for settings made in .env

- The feature guide now also shows what the password gate, closed registration and the automatic backup look like after they are switched on in `.env` (they have no switch in the app). No change in how the app behaves.

## v34 (22 Dec 2026): documentation of all features with screenshots

- New `docs/FUNKCE.cs.md` and the stand-alone `docs/FUNKCE.cs.html` (open it by double-click; screenshots are inside): 40 features, each with where it is switched on (in the app, `.env` file, command, browser or phone, or automatic), numbered steps, the exact `.env` lines or commands, and a screenshot with the control outlined. Includes a short "how to edit .env" guide for people who never did.
- New tools: `tools/docs_shots.py` starts the real app on an empty temporary database with demo data and takes the screenshots (`docs/img/funkce/*.jpg`); `tools/docs_build.py` builds the Markdown and the HTML. After changing the UI run both again. New `tests/test_docs.py` checks that every screenshot exists, that links work, that the HTML is self-contained and that the generated files are up to date.
- Fixed (found by looking at the screenshots): the bars of the weekly summary were drawn in the page colour and so invisible; "2 fotek" now reads "2 fotky" (Czech plural for photos waiting in the queue).
- README: the list of ideas no longer lists features that exist, and it links to the new guide.
- Tests: backend 459, HTTP 113, UI 220, docs 10.

## v33 (21 Dec 2026): manage own products

- Profile has "My products": a list of the products you saved from the package (sorted by name, with calories per 100 g and the serving). Tap a product to edit all its values (the same form as when adding), or the cross to delete it (after a confirmation). Closes the gap noted in v32. New: `GET /api/products`.
- Tests: backend 459, HTTP 113, UI 218.

## v32 (21 Dec 2026): own products by barcode

- When a scanned barcode is not in Open Food Facts, the app now offers "Enter values": a short form for the values on the package per 100 g (name, calories, protein, carbs, fat; sugars and the serving size in grams are optional). The product is saved for your account; the next scan of the same code finds it at once, without asking the internet, and opens it with the serving size (or 100 g) and the label "Own product". Typing a barcode number (8 to 14 digits) into the search box does the same lookup.
- New: `PUT /api/products/{code}`, `DELETE /api/products/{code}`; at most 200 products per account; values are checked (calories 0 to 900, the rest 0 to 100 per 100 g, serving 1 to 2000 g). Own products are part of the full backup (`products`), an older backup without them still imports, and an existing code is never overwritten by an import. There is no screen yet to list or edit saved products: entering the same code again replaces the product.
- Tests: backend 455, HTTP 112, UI 212.

## v31 (21 Dec 2026): photos waiting for a connection

- Offline queue: when you are offline, a photo you take or choose is not lost: it is saved on the phone (IndexedDB, in the browser, never on a server) and a card "Photos waiting" appears on the home page. As soon as you are online again the card gets an "Analyse" button that opens the oldest photo and runs the normal analysis (the photo leaves the queue when it is opened). If an analysis fails because of the connection, the error offers "Save for later" instead of "Describe with text" (text analysis needs the connection too). The queue lives only in this browser; clearing site data or logging out of the device removes it.
- Tests: backend 436, HTTP 108, UI 206.

## v30 (20 Dec 2026): weekly summary and "what to eat next"

- Weekly summary (no weight): Profile has "Weekly summary" (a sheet). `GET /api/week?end=YYYY-MM-DD` returns the seven days ending that day (default today): average calories and protein over the days you logged, days logged, days on target (between 85 % and 110 % of the calorie goal), the share of calories after 18:00 and the same figures for the previous week for comparison. The sheet shows the averages with the change since last week, seven small bars (filled dark when the day was on target; no red alarm) and, only with at least 3 logged days and half of the calories in the evening, one neutral sentence about it.
- What to eat next: after 15:00, on today's page, when you have logged something and at least 150 kcal are left, a card suggests up to three meals from your favourites and recent meals that fit into the remaining calories, ordered by protein per kcal (by size when no protein is left). One tap adds the meal to today. It needs no AI and no extra cost; the lists are fetched once per day.
- Tests: backend 436, HTTP 108, UI 198.

## v29 (20 Dec 2026): first run, switches and a faster photo start

- First run (E6): without an AI key the Add meal page offers "Try the demo": a finished result for a sample plate (544 kcal, range 430 to 710) with no AI call; it is clearly marked as a demo and cannot be saved. "AI key missing" now opens a short wizard: open Google AI Studio, paste the key, "Test and save" (saves Gemini with the usual presets, runs the provider test, and reports a failed test without removing the key). "Another provider" still opens the full provider form. The questionnaire has two short steps (sex, age, height; then weight, activity, goal) with Next and Back.
- Second provider (B4): Profile switch "Check with a second provider": Always (as before, default), Only for big meals (over 600 kcal, 5 or more items, or the model asks for another photo), Never. When the first provider fails, the second still runs as a fallback. Saves the free daily limit when two providers are set up.
- Plus button (D4): Profile switch "The + button opens the camera directly" (off by default). On the Add meal page the + still shows the list of ways to add a meal.
- Share a photo into the app (D2): the manifest has a `share_target`; the service worker keeps the shared photo in a temporary cache (not touched by app updates) and opens `/?share=1`, which starts the analysis. Android with the installed app only.
- Faster start of the analysis: the photo detail no longer decodes the original (up to 12 Mpx) just for the preview; it shows the already shrunk photo, so the upload starts earlier. Measured with the 12 Mpx test photo (time from choosing the photo to the start of the upload): 1528 ms to 1001 ms (4x slower CPU), 1669 ms to 1189 ms (6x), 677 ms to 322 ms (no throttling). The shrink itself is still slower inside the app than on its own (about 0.25 s); the rest is not explained. The photo area stays empty for the shrink time (0.3 s and more) instead of showing the original at once.
- Tests: backend 427, HTTP 105, UI 188.

## v28 (20 Dec 2026): everyday comfort (batch D, part)

- Home screen shortcuts (D1): the manifest has four shortcuts (long-press the app icon): Take a photo, Water, Describe a meal, Quick kcal (`/?a=cam|water|txt|kcal`). Water adds one glass; Describe and Quick kcal open their panels; Take a photo opens the Add meal page and highlights the camera tile, because a browser does not let a page open the camera without a tap. The parameter is removed from the address after use and unknown values are ignored. Android only in practice; iPhone has no manifest shortcuts.
- Quick kcal (D3): new tile in Add meal (and in the "+" sheet): name (optional), calories (1 to 5000), optional protein, carbs, fat. Saved through the normal meal endpoint without AI; without a name it is called "Quick kcal".
- Dictation (D5): a "Dictate" button in the text panel when the browser has speech recognition; it fills the description in the app language and is hidden otherwise. Note: in Chrome and most browsers the speech is recognised by the browser vendor's online service, so the audio leaves the device (this is not part of Sousto's server).
- Meals by time of day (D6, off by default): the switch "Meals by time of day" in Profile groups the list into Breakfast (to 10:30), Lunch (to 14:30), Snack (to 17:30), Dinner (to 22:00) and Night, newest first, derived from the time of each meal.
- Not done: D2 (share a photo into the app, Android only) and D4 (the + button opening the camera directly) wait for your decision.
- Tests: backend 418, HTTP 105, UI 166.

## v27 (19 Dec 2026): drink, oil and usual portion (batch C, rest)

- Drink and oil questions after an analysis (C3): under the ingredients, two optional one-tap choices: "Drink with the meal?" (sweet drink 250 ml, juice 250 ml, beer 330 ml, wine 150 ml) and "Extra oil or sauce" (little 5 g, usual 10 g, a lot 15 g). Choosing adds one ingredient and recalculates the totals; choosing another replaces it, tapping the selected one removes it. Shown only for a photo or text analysis, not for saved meals, recipes or foods added from the database. The nutrient values are fixed typical values (per 100 g), the item names follow the app language.
- Usual portion (C4): when you add a food from the database (search or barcode) that you have corrected at least twice before, the grams are pre-filled with your usual portion (median of your last 5 corrected amounts). Names match when one starts with the other (for example "Rýže" and "Rýže, vařená"). `GET /api/corrections` now returns `grams` for every group.
- Fixed while testing: the drink/oil buttons selected all `.seg` buttons in the whole page instead of their own group, which would have reset the appearance switch in Profile; covered by a test.
- Tests: backend 416, HTTP 105, UI 147 (the B1 UI test waits for the result instead of a fixed 300 ms).

## v26 (19 Dec 2026): accuracy and calibration (batch C, part)

- Plate size (C1): Profile has "Your plate diameter (cm)" (20 to 32, empty by default; the server answers 400 outside the range). When filled, the photo prompt adds that the user usually eats from a plate of that diameter, as a scale for portion sizes. Text and label analysis are unchanged.
- Estimates adjusted by my corrections (C2, off by default): the median of "your grams / AI grams" over your last 30 corrections (at least 10 needed, factor limited to 0.8 to 1.5, ignored when within 2 % of 1). When switched on in Profile, the server multiplies the grams of every new analysis by that factor (the kcal range follows) and the status line says "adjusted by your corrections". The hint in Profile shows the measured shift. Caveat: corrections are stored only for items you actually changed (more than 8 % off), so the shift is based on those items alone and can be overstated; that is why it is off by default and the hint says so.
- New: `GET /api/corrections/shift` (`n`, `factor`, `on`); settings carry `plate` and `calib`.
- Not done from batch C: C3 (drink and oil questions after an analysis) and C4 (learned portion as the default when adding an item).
- Tests: backend 415, HTTP 105, UI 135.

## v25 (19 Dec 2026): operations (batch E, part)

- Nightly backup from the server (E4): `AUTO_BACKUP=1` runs the same logic as `tools/backup.py` every day after `AUTO_BACKUP_TIME` (default 03:00, server local time; if the server was off then, it runs after start). It keeps 14 copies, a failed run never touches the last good backup and is retried after an hour. `BACKUP_COPY_DIR` (optional) gets a copy of the newest backup. Off by default. The backup line in Profile shows freshness as before.
- Daily limit message (E2): when Gemini reports an exhausted limit, the error shows when it resets (midnight Pacific time, in the server's local time; about 09:00 in Central Europe in winter). Computed without extra libraries, tested across the US daylight-saving changes.
- Downtime monitoring (E5): `HEALTHCHECK_URL` is called every 5 minutes (it never blocks the app); `GET /api/health` returns `{"ok": true}` without login. Starting a stopped server from a phone is not possible; use Tailscale and `sousto-ctl.ps1` on the PC.
- Not done from batch E: E6 (first-run demo, key wizard, shorter questionnaire). Not done from batch B: the browser-side shrink is still slow on throttled CPUs (cause not found), B4, B5.
- Tests: backend 395, HTTP 99, UI 130.

## v24 (18 Dec 2026): faster analysis (batch B of the implementation plan)

- First result before the USDA check (B1): the server publishes the model's estimate at once and adds the database values a moment later (`verifying` in the result, status "verifying in the database..."). The check runs once at the end instead of after every provider. If the user already edited the meal, the late update does not overwrite it (existing rule).
- Long-poll (B2): `GET /api/job/{id}?since=<v>&wait=1` holds the request up to 15 s until the job changes or finishes (at most 8 waiting requests at a time, then it answers at once). Without `wait` it behaves as before; the client falls back to 1.2 s polling when a server answers at once without a change.
- Photo size (B3, part): `AI_IMAGE_PX` (default 900, range 512 to 2048) is the long side the model sees; `/api/version` reports it as `px` and the browser shrinks to `px + 60` (960 px by default, was 1280). Smaller photos are never enlarged. To try 1280 on your own photos set `AI_IMAGE_PX=1280` in `.env`; the browser follows.
- Fix from the v23 review: the status line showed "1 z 3" in every language ("of" was inside a no-translate span); it is translated now.
- Measured (fake model 2.0 s, fake USDA 0.8 s, sandbox, only the app's own overhead): photo to result 4.38 s -> 2.76 s (fast machine), 6.63 s -> 4.16 s (4x slower CPU, 4G), 8.59 s -> 6.27 s (6x, slow 4G).
- Not done: moving the browser-side shrink off the main thread (in the app it still takes 1.3 to 1.9 s on a throttled CPU, in isolation 0.1 to 0.25 s; the cause is not found), B4 (second provider only for uncertain meals), B5 (streaming).
- Tests: backend 375, HTTP 98, UI 128.

## v23 (17 Dec 2026): result screen and home screen (batch 0 and A of the implementation plan)

- AI presets: OpenRouter no longer lists `dots-studio/dots-3-note-preview:free` (retires 31 Dec 2026); the Gemma model comes first, the hint warns that some free models may train on photos.
- Range of the estimate: `kcal_range()` on the server (about ±30 % for one model, narrower when models agree, wider upwards because models underestimate portions) and `range` in the analysis result. The detail shows "Estimate 430–710 kcal" under the calories; it scales with the portion multiplier and disappears after the ingredients are edited by hand.
- Result screen order: calories and range, name, macros, ingredients, then the offer of more photos. A small photo thumbnail sits in the action bar; tapping it expands or lowers the sheet, so the photo can be seen while editing grams.
- Status line without jargon: "AI estimate · verified in the database: 1 of 3", "The models agree / partly differ / differ".
- Home screen: rings are protein, carbohydrates, fat. Sugar is a separate line with its limit (red when over). Meal rows show carbohydrates. The detail shows carbohydrates in the main row and sugar in the second row.
- "Over goal" instead of "Exceeded" with an alert icon; a button toggles "eaten" and "remaining" calories; switches for the daily streak (default on) and the meal health score (default off) in the profile.
- Tests: backend 358, UI 119.

## v22 (16 Dec 2026): devices, backup status, recipe editing

- Signed-in devices (V-44, first part): the sessions table has a label (browser and system from the User-Agent) and a last-seen time (written at most every 5 minutes).
  `GET /api/sessions`, `DELETE /api/sessions/{id}`, `POST /api/sessions/revoke_others`; the id is only the first 12 characters of the token hash and cannot be used to sign in.
  Profile has "Signed-in devices" with sign-out per device and "Sign out the others" (asks first). Every revoke is written to security.log.
- Backup status: `GET /api/backup/status` reads the newest finished backup in `backups/` (a folder with data.db); the profile shows the date and warns when there is none or it is older than 7 days.
- Recipes can be edited: `PUT /api/recipes/{id}` (same checks as creating), an "Edit" button on each recipe row opens the recipe editor (name, portions, ingredients) and saves in place instead of creating a copy.
- Tests: backend 352, HTTP 96, UI 95.

## v21 (16 Dec 2026): minimum age 18

- Goals are calculated for adults only. The questionnaire and the server (`clean_profile`) reject an age under 18 with a short explanation (talk to a doctor or a dietitian); the youth equation and the "weight loss off under 18" rule are removed. A profile stored with an age under 18 is ignored (no recommended goals, defaults apply).
- Docs: README (both languages) and THIRD_PARTY_NOTICES updated; the parity test grid starts at age 18.
- Tests: backend 327, UI 81 (new checks for the age rule).

## v20 (15 Dec 2026): audit sweep, V-64, phase 3B, audit mapping

The version number follows the delivery folder (sousto-v20); each new delivery gets the next number.
The fixes of V-64, V-67, the UI part of the sweep and the audit mapping are listed below the batch 1 notes. Verified in the sandbox with real libraries; backend and HTTP also on the real machine.

### Batch 1 (server side)

- Editing a meal (update_meal): fields the client does not send (day, time, items, photo, health, sugar, fiber, satfat, salt) stay as they were; an empty `thumb` removes the photo; an explicit `day` is applied (it was silently ignored); an invalid day gives 400.
- Water: the read and the write run under one lock (BEGIN IMMEDIATE), a concurrent edit cannot produce a negative balance.
- Goals: an empty value restores the recommended goal; zero is a real value (clamped to the lower bound) and no longer resets.
- AI parser: if the model returns macros but no kcal, kcal is computed from them (4/4/9).
- Registration: every attempt counts against the limit, including successful ones (mass account creation from one address is stopped after 10).
- `free_name`: bounded loop; the security log keeps three generations (security.log, .1, .2); the failed-attempt table is guarded by a lock.
- CSV export is sent as an attachment with a dated name; Permissions-Policy allows camera for the page itself (the photo button needs it).
- Tests: backend 311 with stubs (new sweep checks). HTTP and UI tests were not extended for this batch.
- UI part of the sweep: editing a meal no longer sends the day (the server keeps it, an explicit day would move the meal); CSV export is saved under the server's dated file name.
- HTTP checks for batch 1 over the real app (14 new: partial edit, photo removal, explicit day, 404, water, goals, CSV, Permissions-Policy, registration limit). Tests now: backend 324, HTTP 91, UI 65.
- V-67 / phase 3B (done): every finding reproduced in a real browser first, all 7 confirmed, then fixed:
  F11 an older search answer no longer replaces a newer one; F13 object URLs of photos are revoked (detail close, removing an extra photo, barcode read);
  F12 leaving a meal with unsaved edits (back button, Escape, swipe down) asks "Discard changes?"; F05 a repeated analysis keeps the name the user typed;
  U02 the Animation and Vibration switches have accessible names; U07 a language pack that fails to load is announced (English toast); U10 the gate page shows "too many attempts" in the page language.
  Not done on purpose: U03 to U05 (sheet close button) - Escape and tapping outside already close sheets, no defect reproduced. 4 new texts in 4 languages, gate has a new key.
  Tests now: backend 324, HTTP 91, UI 73.
- Static file cache no longer trusts a file changed less than 2 s ago (coarse Windows timestamps gave a stale ETag; the P-02 test failed on the real machine, now reproduced in the test).
- From the audit mapping: the streak is no longer capped at 90 days (365); negative grams are clamped to 0; learned portions are recorded only after a successful save and include the portion multiplier. Tests now: backend 324, HTTP 91, UI 78.
- NOT done: phase 1B and the open items listed in the mapping section of the plan.
- V-64 (done): enabling 2FA and linking Google now need a fresh proof of identity. Accounts with a password send the current password; accounts without one
  (created through Google) confirm by signing in again with the Google account already linked (`reauth` nonce). A wrong proof counts as a failed attempt and is logged.
  The 2FA panel and the Google link panel in Profile have a password field; 4 new texts in all languages. Tests: backend 324, HTTP 77, UI 63 (real FastAPI and Chromium).

## Unreleased (V-51 and Docker)

- Request body size (V-51): a pure ASGI layer counts the real bytes of the body while it is read (the limit used to look only at the `Content-Length` header,
  so an upload sent in chunks, which has no such header, was read into memory whole). Over the limit (15 MB, `/api/import` 60 MB) the client gets one `413`, even
  when the framework turns the read error into a `400`, a lying header does not help, and the app never starts when the header already says it is too big.
  Tested with a fake ASGI app (12 cases: chunks, header over limit, false header, exact limit, limit plus one byte, the import path, websocket, an app that ignores the body).
- Docker: `Dockerfile` (normal user, no secrets in the image, a health check without extra packages), `docker-compose.yml` (port only on 127.0.0.1, read-only
  filesystem, no capabilities, no-new-privileges, data in `./data`), `.dockerignore`, `docs/DOCKER.md` and `.cs.md`. They were not run through a real `docker build` here.
- Data folder: `SOUSTO_DATA` moves `data.db`, `.secret_key` and `security.log` out of the application folder (in Docker `/data`); `tools/backup.py` (default target
  `$SOUSTO_DATA/backups`), `reset_password.py` and `reset_2fa.py` follow it. `reset_2fa.py` no longer creates an empty database when it runs in the wrong folder.
- The secret key file is created in one atomic step, so several processes starting together get the same key (before, one could read a half-written file).
- Tests: backend 298, new `tests/test_docker.py` (29: container files as text, the data folder, six processes starting at once, the scripts), CI runs it.

## Unreleased (phase 1C: fixes from the three audits of 9 Dec 2026)

- Copy a day (V-52): the selected meals are filtered in SQL, not after cutting the day to the first 60 rows (selected meals after the 60th were silently lost).
  Up to 500 meals, the answer says how many were skipped.
- Google keys (V-53): a forced refresh really downloads the keys (at most once a minute); before, it never did, so after Google rotated its keys sign-in was broken for an hour.
- Restore from a backup (V-54): identical meals (same day, time, name and kcal, for example two coffees in one minute) are no longer merged into one.
  The backup adds only what the database still lacks, a repeated import stays idempotent.
- Recovery codes (V-55): a code cannot be used twice even by two parallel requests (conditional update).
- "Yesterday" (V-56): a calendar day, not 24 hours, so it is right around the change of summer time (30 March showed 28 March).
- Blocked browser storage (V-57): the page no longer crashes at the start, it works without remembering anything.
- A meal entered only as totals (V-58): it opens with its totals as one 100 g item (before: zeros, and it could not be saved without an ingredient).
- Backups (V-59): old copies are removed only from folders named `sousto-YYYY-MM-DD`, other `sousto-*` folders are left alone.
- `reset_password.py` (V-60): the password is asked for (hidden), it is no longer a command line argument. `--stdin` for scripts, a missing `data.db` is an error.
- Search and barcode (V-61): at most 60 requests per minute per account (they call Open Food Facts and USDA).
- Learned portions (V-62): trimming keeps the newest observations by time, so an imported old backup does not push out the real recent ones.
- USDA cache (V-63): at most 500 entries, 24 hours, empty answers are not stored.
- Tests: backend 286, backup 25, UI 58 (new: V-56, V-57, V-58), HTTP checks for the copy and the search limit (not run here, need the real FastAPI).

## Unreleased (phase 5: speed and PWA)

- Compression and headers (P-02): the page and the translations are sent with gzip when the browser accepts it (page 144.5 kB → 43.8 kB, one translation
  about 30 kB → 12 kB) with an `ETag`, so a repeated visit costs a `304` without a body. The page has `private, no-cache` and `Vary: Cookie` (the same address
  is the app or the gate), translations `no-cache`, icons `max-age=86400`. API answers are deliberately not compressed (BREACH) and stay `no-store`.
- Service worker (P-01): it was empty, so "offline" did not work. The new one keeps the app in a cache named after the content of the app, serves the page
  from the network first and from the cache when the network is down, never touches `/api`, and a changed app means a new worker that deletes the old cache.
  Browser test with a real server that stops answering: the app loads offline, a new version is shown online, the old cache is deleted, and offline after the update shows the new version.
- Photos (P-03): the browser shrinks a photo over 400 kB to 1 280 px and JPEG 0.8 before the upload (a 6.9 MB test photo went up as 580 kB).
- Recent and favorites (P-04): `/api/recent` and `/api/favorites` no longer carry the photo preview (about 50 kB per meal, up to 1 MB per request) but `has_thumb`;
  the preview is fetched with `GET /api/meals/{id}/thumb` only when the meal is added or opened. `/api/recent` now also cleans old items like the day list.
- CSV export starts with a byte order mark so that Excel shows the diacritics correctly (V-16).
- Tests: backend 266 checks, `test_ui.py` 51 checks (new: shrinking, thumbnails on demand, service worker offline and update), HTTP checks for gzip, ETag, 304, headers, `sw.js` and the thumbnail endpoint (not run here, needs the real FastAPI).

## Unreleased (phase 4: Windows and documentation)

- Access password (V-29): the server refuses to start with a placeholder (`change-me` and similar) or a password shorter than 12 characters, and prints only
  the length of a good one. `SOUSTO_ALLOW_WEAK_PASSWORD=1` allows a quick local test. `.env.example` no longer ships a placeholder, the default is empty
  and the scripts require a real password. An empty password still means "no gate" for use on this computer only.
- New `tools/check_env.py`: checks Python 3.12+, the packages, `.env`, the password (12+ characters, no placeholder, never printed), a short `SECRET_KEY`,
  and with `--for-service` refuses the Microsoft Store Python. `start.ps1`, `start.sh` and the installer call it; `start.ps1` also checks the port first.
- Installer (V-30): checks Python (3.12+, not the Microsoft Store one), the exit code of `venv` and `pip`, runs the checks before it registers the tasks,
  waits for the server and stops with a clear message if it does not answer. Tailscale and the power settings come only after the server answers.
- New `tools/sousto-ctl.ps1` (V-32): `status`, `diag`, `start`, `stop`, `restart`. It shows the task state and who holds the port (a task in the state
  `Ready` with something else listening on port 8000 is called out), and stops only a leftover Sousto process, never another program.
- PowerShell scripts are saved with a UTF-8 BOM: Windows PowerShell 5.1 reads a file without it as ANSI and garbled the Czech text of the installer.
- `GATE_HTML` removed from `main.py` (V-33): the gate page is `static/gate.html`, a missing file is a clear error 500 with the file name.
- Documentation (V-35): `ALLOW_PRIVATE_PROVIDERS` with a warning in `.env.example`, `SECURITY.md` says what is reachable without the gate instead of "every request",
  `HOSTING.md` has a troubleshooting section, README "ideas" lists the missing public-service items (invitations, age 18, consent to AI processing).
- `tests/test_install.py`: 41 checks (password policy equal in `main.py` and `check_env.py`, refusing to start, `check_env.py` as a program, the gate page,
  static checks of the PowerShell and shell scripts). The PowerShell scripts themselves could not be run in the test environment.

## Unreleased (phase 3: front end)

- Double tap on Save (V-20): the button is blocked during saving and every new meal carries a client operation id; the server answers a repeated
  id within 10 minutes with the same meal instead of a second one. `POST /api/meals` now returns the meal `id`.
- Order of answers (V-21): a late answer of another day can no longer replace the list of the day shown now.
- Portion multiplier (V-22): the grams in the row are what is saved (before, the row showed the base grams while kcal and the saved grams were
  multiplied, so typing 300 g with x2 saved 600 g).
- Dialog (V-24): Escape, click on the background, focus on open and back, Tab stays inside, the rest of the page is inert; language rows work with Enter and Space.
- Translation (V-25): the translating observer skips `translate="no"` and meal names are marked, so a meal called like a button is not translated.
- Barcode (V-26): `zxing.min.js` (a file that is not in the package) is loaded only when a code is read from a photo, an unsupported browser gets a clear message.
- Midnight, timeout, texts (V-27): "today" follows the clock (on return to the app and once a minute) unless another day was chosen, requests time out
  after 90 s (180 s for uploads), logout also removes `svSkip`, the list heading says "Meals of this day" for other days, "Only one model is enabled" replaces the text about `.env`.
- Dates and toasts (V-28): the ISO date no longer depends on the browser locale, a toast stays longer for longer text.
- Provider errors (V-34): the client gets only the category of the error (key, model, limit, network, ...); the details go to the console log.
- V-23 (state after an analysis error) was checked in the browser: the Save button stays usable after a failed photo and a failed text analysis, no change needed.
- `tests/test_ui.py`: 40 checks in Chromium (Playwright) against the real page and the real backend functions, including a 320 px overflow check in 5 languages
  and a fake clock for midnight and timeouts. The old front end fails 20+ of them. CI installs the browser and requires the test.

## Unreleased (phase 2: backup, restore, database)

- Database connections (V-13): `db()` commits, rolls back on an error and always closes the connection (before, `with` only committed and
  every request left a connection open). Indexes: `entries(user_id, day)`, `entries(user_id, fav)`, `water(user_id, day)`, `sessions(user_id)`,
  and for recipes, learned portions and providers. A test reads `EXPLAIN QUERY PLAN` of the 9 main queries and requires an index.
- Restore (V-11): the app sends the backup in batches of 200 meals with a progress percentage, and the attempt limit counts only failed
  imports (a big restore used up the "6 per 15 minutes" limit). A batch can be repeated, duplicates are skipped, so an interrupted restore
  simply continues. Tested with 3 000 meals in one request and in 15 batches. Before the download the app offers a backup without photos
  when the photos are over 5 MB (`GET /api/export/info`).
- `tools/backup.py` (V-31): copies the key too (`.secret_key`, or `.env` when `SECRET_KEY` is set there) and `.env`, checks the database
  (`quick_check`), shrinks the copy (`VACUUM`), proves that a stored AI key decrypts with the backed-up key, builds the folder under a temporary
  name and renames it only on success, deletes old backups only after a good new one, and has `--verify <folder>`. Exit codes 1, 2, 3.
  `tests/test_backup.py` makes a backup, restores it into an empty project folder and decrypts the key again (key in a file and key in `.env`).
- Not done: streaming export for very large diaries, V-51 (body size without `Content-Length`), the "kcal vs 4/4/9" check.

## Unreleased (phase 1, part B: AI gate, deadline, errors)

- One gate for every AI request (V-08): photo, text, label and the provider test share the concurrency limit (3 per account) and the
  per-account `DAILY_LIMIT` (README and `.env.example` said "whole server"). The quota is checked before it is counted, a rejected request
  is not counted, and a failed analysis gives the quota back. The label reader is part of the gate and asks providers in parallel.
- Total time per analysis (V-19): `ANALYZE_TIMEOUT` (default 60 s, 20 to 300). Models of one provider are tried one after another inside
  that time, each call gets only the time that is left, and a wrong key, a network error or a rate limit stops the other models at once.
  Errors are told apart (key, model or address, request, limit, network, timeout, provider error, format) with a clear text in all 5 languages.
  The old UI showed "daily limit reached" for every message containing the word "limit", including "časový limit"; now only the real daily limit does.
- `db_verify` (V-09) works on copies and merges only the results that finished in time (a late thread used to write into an already shown result).
  `spread` is computed from the models that were actually used.
- 2FA (V-14): an account created through Google (no password) can turn 2FA off with a valid code.
- Login (V-17): no more `time.sleep(1)` in handlers, the global gate limit is 1000 per 15 minutes so one attacker cannot lock out new devices
  (the per-address limit stays 10).
- Tests: backend 226 checks with stubs; new HTTP checks for the label gate. Not measured here with real libraries yet.
- Not done in phase 1: V-13 (connections and indexes, moved to phase 2), V-05 plausibility check kcal vs 4/4/9, request size without `Content-Length`.

## Unreleased (phase 1, part A: data and AI parsers)

- AI parsers (V-01 to V-05): the first JSON object in an answer is read with `raw_decode` (text before or after it, code fences, `{note}` are fine),
  wrong shapes of `items` give an empty or partial result instead of a crash, only finite non-negative numbers are accepted
  (`inf`, `NaN`, `1e400` become 0), bounds: grams 0-5000, kcal/100 g 0-900, macros 0-100, at most 60 items. Same for the label reader.
- Saving meals (V-04): `items` from the client are cleaned (`clean_items`) before they are stored, old rows with `Infinity`, `NaN` or negative
  values are cleaned when read (they used to break `JSON.parse` in the browser). Items over the limit are cut instead of rejected with 400.
- Editing meals (V-06): editing a meal that is not a favorite no longer removes favorites of other meals with the same name. Removing the star
  from a favorite still clears the name (favorites are listed by name). `fav` left out = unchanged. `day` is not changed by an edit.
  Update and delete of a missing or foreign meal return 404 (they returned 200).
- Settings (V-07): changing the profile keeps the user's own goals, `custom` of the wrong type gives 400 instead of 500.
- Dates (V-12): days must be in 2000-01-01 to 2100-12-31, `/api/days` accepts at most 400 days.
- Goals (V-10): one rounding (half up, like `Math.round`) in `targets()`; the Python/JS parity test now passes on 43 680 combinations.
- Label (V-15): the label prompt follows the interface language, the app sends `lang`. Version (V-18): one `API_VERSION` constant (19),
  `DAILY_LIMIT` and `PROVIDER*_TIMEOUT` are read safely (`env_num`).
- New texts translated (EN, SK, DE, PL). Tests: backend 199 checks with the test stubs (known bugs: 0), the previously known-bug checks are now normal checks.
- Not done yet in phase 1: V-08, V-09, V-14, V-17, V-19, and the "kcal vs 4/4/9" plausibility check from V-05.

## Unreleased (phase 0: truth in the tests)

- Tests: `tests/test_backend.py` fixed (one `t()`, a real day-isolation check, CSV read through `.body`, UTF-8 console).
  Added tests of the AI parsers and cleaners (V-01 to V-07, V-12). They are reported as `KNOWN-BUG` and do not fail
  the run until phase 1 fixes them; today 20 are open, so the audit findings are reproduced, not just described.
- Tests: new `tests/test_http.py` (real FastAPI through `TestClient`: access gate, tokens, headers, size limits,
  photo upload with a fake AI provider, job and data isolation, CSV, provider keys) and `tests/test_targets_parity.py`
  (JS `targets()` vs Python in Node, V-10: 4 488 of 43 680 combinations differ). Both need the real libraries / Node.
- Tools: UTF-8 console output in `tools/backup.py`, `tools/i18n_check.py`, `reset_2fa.py`, `reset_password.py`.
  `i18n_check` now also checks the dictionary of `static/gate.html`.
- CI: `.github/workflows/ci.yml` (Linux and Windows: compile, translations, all tests). Dependencies are not pinned yet
  (needs `pip freeze` of the working environment). `requirements-dev.txt` added.
- Test results on Windows 3.13 with the real libraries (pinned in `requirements.txt`): `test_backend.py` 161 pass, 0 fail,
  20 known bugs open; `test_http.py` 44 pass, 1 fail before the DNS-stub fix (the test depended on network DNS), 45 expected after;
  `test_targets_parity.py` 4 488 of 43 680 goal combinations differ (V-10). Earlier results with stubs were not comparable.
- Dependencies pinned to the verified set (`pip freeze`); CI uses Python 3.13.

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
