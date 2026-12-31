"""HTTP-layer tests for Sousto (the real FastAPI app through TestClient). Run:  python tests/test_http.py
Testy HTTP vrstvy (skutečná aplikace FastAPI přes TestClient). Spuštění:  python tests/test_http.py

Needs the real libraries:  pip install -r requirements.txt -r requirements-dev.txt
Without them the file says so and exits with 0, unless SOUSTO_REQUIRE_HTTP=1 is set (CI sets it), then it exits with 1.
Bez pravých knihoven to oznámí a skončí kódem 0, pokud není nastaveno SOUSTO_REQUIRE_HTTP=1 (to nastavuje CI), pak skončí kódem 1.

Covers: access gate, missing/invalid session token, security headers, request size limits, photo upload with a fake
AI provider (no network, no real key), job isolation between users, CSV export, data isolation over HTTP.
The project is copied to a temporary folder first, so your real data.db and .secret_key are never touched.
"""
import os, sys, io, shutil, tempfile, time, json, threading
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

REQUIRE = os.environ.get("SOUSTO_REQUIRE_HTTP") == "1"
def skip(why):
    print(("MISSING (required) / CHYBÍ (vyžadováno): " if REQUIRE else "SKIPPED / PŘESKOČENO: ") + why)
    print("Install / instalace:  pip install -r requirements.txt -r requirements-dev.txt")
    sys.exit(1 if REQUIRE else 0)

try:
    import fastapi
    if not hasattr(fastapi, "__version__"): skip("fastapi is a test stub, not the real library / fastapi je náhrada, ne pravá knihovna")
    from fastapi.testclient import TestClient
    import httpx  # noqa: F401  (TestClient needs it)
    from PIL import Image
except ImportError as e:
    skip("import failed / import selhal: %s" % e)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="sousto-http-")
shutil.copy(os.path.join(ROOT, "main.py"), TMP)
shutil.copytree(os.path.join(ROOT, "static"), os.path.join(TMP, "static"))
os.chdir(TMP); sys.path.insert(0, TMP)
os.environ.update(SITE_PASSWORD="testpass-123", REGISTRATION="open", SHARED_AI="0")
os.environ.pop("SECRET_KEY", None); os.environ.pop("GOOGLE_CLIENT_ID", None)
time.sleep = lambda s: None            # failed gate/login attempts sleep 1 s in the real code
import main as m
m.init_db()

ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)

GATE_PW = "testpass-123"
def client(gated=True):
    c = TestClient(m.app)
    if gated:
        r = c.post("/api/gate", json={"password": GATE_PW}); assert r.status_code == 200, r.text
    return c
def register(c, name, pw="Heslo-Test-1234"):
    r = c.post("/api/auth/register", json={"name": name, "password": pw}); assert r.status_code == 200, r.text
    return {"X-Token": r.json()["token"]}
def jpeg(w=64, h=48):
    b = io.BytesIO(); Image.new("RGB", (w, h), (200, 120, 40)).save(b, "JPEG"); return b.getvalue()

# ---- access gate ----
anon = client(gated=False)
r = anon.get("/api/version"); t("version je veřejná", r.status_code == 200 and "v" in r.json(), r.text)
r = anon.get("/"); t("bez brány se zobrazí přístupové heslo, ne aplikace", r.status_code == 200 and "password" in r.text.lower() and "analyze" not in r.text.lower(), r.text[:120])
t("bez brány: registrace 403", anon.post("/api/auth/register", json={"name": "nobody", "password": "Heslo-Test-1234"}).status_code == 403)
t("bez brány: login 403", anon.post("/api/auth/login", json={"name": "nobody", "password": "x"}).status_code == 403)
t("bez brány: deník 403 (i s tokenem)", anon.get("/api/meals", headers={"X-Token": "x" * 43}).status_code == 403)
t("bez brány: analyze 403", anon.post("/api/analyze", files={"photo": ("a.jpg", jpeg(), "image/jpeg")}, headers={"X-Token": "x" * 43}).status_code == 403)
t("brána: špatné heslo 403", anon.post("/api/gate", json={"password": "spatne"}).status_code == 403)
t("brána: špatný cookie 403", anon.get("/api/meals", cookies={"gate": "1.abc"}).status_code == 403)
r = anon.post("/api/gate", json={"password": GATE_PW})
t("brána: správné heslo 200 a cookie", r.status_code == 200 and "gate" in r.headers.get("set-cookie", "") and "httponly" in r.headers.get("set-cookie", "").lower(), r.headers.get("set-cookie"))
t("po bráně se zobrazí aplikace", "password" not in anon.get("/").text.lower() or len(anon.get("/").text) > 5000)

# ---- session token ----
c = client()
t("bez tokenu 401", c.get("/api/meals").status_code == 401)
t("špatný token 401", c.get("/api/meals", headers={"X-Token": "x" * 43}).status_code == 401)
ha = register(c, "alice-http")
r = c.get("/api/meals", headers=ha); t("s tokenem 200", r.status_code == 200 and r.json()["items"] == [], r.text)

# ---- headers ----
h = r.headers
t("hlavičky: nosniff, DENY, referrer", h.get("x-content-type-options") == "nosniff" and h.get("x-frame-options") == "DENY" and h.get("referrer-policy") == "same-origin", dict(h))
t("hlavičky: CSP a no-store na API", "default-src" in h.get("content-security-policy", "") and h.get("cache-control") == "no-store", dict(h))

# ---- meals over HTTP, validation and isolation ----
cb = client(); hb = register(cb, "bob-http")
meal = {"name": "Oběd HTTP", "kcal": 500, "protein": 30, "carbs": 50, "fat": 10, "day": "2026-11-05", "ts": "12:30"}
t("POST /api/meals 200", c.post("/api/meals", json=meal, headers=ha).status_code == 200)
items = c.get("/api/meals", params={"day": "2026-11-05"}, headers=ha).json()["items"]; mid = items[0]["id"] if items else None
t("GET /api/meals vrací uložené", len(items) == 1 and items[0]["name"] == "Oběd HTTP", items)
t("chybějící povinné pole 422", c.post("/api/meals", json={"name": "x"}, headers=ha).status_code == 422)
t("neplatný den 400", c.post("/api/meals", json={**meal, "day": "2026-13-45"}, headers=ha).status_code == 400)
t("neplatný den v dotazu 400", c.get("/api/meals", params={"day": "abc"}, headers=ha).status_code == 400)
t("Bob nevidí cizí jídla", cb.get("/api/meals", params={"day": "2026-11-05"}, headers=hb).json()["items"] == [])
r = cb.delete("/api/meals/%s" % mid, headers=hb); t("Bob: cizí DELETE → 404", r.status_code == 404, r.text)
t("Bob nesmaže cizí jídlo", len(c.get("/api/meals", params={"day": "2026-11-05"}, headers=ha).json()["items"]) == 1)
r = cb.put("/api/meals/%s" % mid, json={**meal, "name": "HACK"}, headers=hb)
t("Bob: cizí PUT → 404", r.status_code == 404, r.text)
t("Bob needituje cizí jídlo", c.get("/api/meals", params={"day": "2026-11-05"}, headers=ha).json()["items"][0]["name"] == "Oběd HTTP")
t("Bob nevidí cizí dny", cb.get("/api/days", params={"start": "2026-11-01", "end": "2026-11-30"}, headers=hb).json()["days"] == {})
t("days: rozsah nad 400 dní → 400", c.get("/api/days", params={"start": "2020-01-01", "end": "2026-11-30"}, headers=ha).status_code == 400)
t("meals: rok 0001 → 400", c.get("/api/meals", params={"day": "0001-01-01"}, headers=ha).status_code == 400)
t("version: odpovídá konstantě", c.get("/api/version").json()["v"] == m.API_VERSION)

# ---- CSV export through the real Response ----
c.post("/api/meals", json={**meal, "name": "=HYPERLINK(\"http://x\")", "day": "2026-11-06"}, headers=ha)
r = c.get("/api/export", headers=ha)
t("CSV: typ a obsah", r.status_code == 200 and "text/csv" in r.headers.get("content-type", "") and "den,cas,jidlo" in r.text, r.headers.get("content-type"))
t("CSV: vzorec je neutralizován", "'=HYPERLINK" in r.text and "\n=" not in r.text and ",=HYPER" not in r.text, r.text[:200])
t("CSV: jen vlastní data", "HACK" not in r.text)
t("export bez tokenu 401", c.get("/api/export").status_code == 401)

# ---- backup in batches and its size info (phase 2) ----
r = c.get("/api/export/info", headers=ha)
t("export/info: počet jídel a velikost", r.status_code == 200 and r.json()["meals"] >= 2 and "photo_bytes" in r.json(), r.text)
t("export/info bez tokenu 401", c.get("/api/export/info").status_code == 401)
part = {"app": "sousto", "format": m.BACKUP_FORMAT, "meals": [{"day": "2026-10-01", "ts": "08:00", "name": "Dávka 1", "kcal": 300, "protein": 10, "carbs": 30, "fat": 5, "items": [], "thumb": None, "fav": 0}]}
r = c.post("/api/import", json=part, headers=ha); t("import dávky přes HTTP: přidáno", r.status_code == 200 and r.json()["meals"] == 1, r.text)
r = c.post("/api/import", json=part, headers=ha); t("import téže dávky: duplicita", r.status_code == 200 and r.json()["duplicates"] == 1 and r.json()["meals"] == 0, r.text)
ok_imports = [c.post("/api/import", json={**part, "meals": []}, headers=ha).status_code for _ in range(12)]
t("import: úspěšné dávky limit nevyčerpají", ok_imports == [200] * 12, ok_imports)
t("import: špatná záloha 400", c.post("/api/import", json={"app": "jiny"}, headers=ha).status_code == 400)

# ---- static files, caching and the service worker (phase 5) ----
GZH = {"Accept-Encoding": "gzip"}
r = c.get("/", headers=GZH)
t("P-02 stránka: gzip, ETag, soukromé no-cache, hlavička aplikace, Vary: Cookie", r.status_code == 200 and r.headers.get("content-encoding") == "gzip" and r.headers.get("etag") and "no-cache" in r.headers.get("cache-control", "") and r.headers.get("x-sousto-page") == "app" and "cookie" in r.headers.get("vary", "").lower() and "<!doctype html>" in r.text[:200].lower(), dict(r.headers))
etag = r.headers.get("etag", "")
r2 = c.get("/", headers={**GZH, "If-None-Match": etag}); t("P-02 stránka: se shodným ETag přijde 304 bez těla", r2.status_code == 304 and r2.content == b"", (r2.status_code, len(r2.content)))
t("P-02 brána má hlavičku X-Sousto-Page: gate", client(gated=False).get("/").headers.get("x-sousto-page") == "gate")
r = c.get("/i18n/en.json", headers=GZH); t("P-02 překlady: gzip, ETag, platný JSON", r.status_code == 200 and r.headers.get("content-encoding") == "gzip" and r.headers.get("etag") and r.json()["lang"] == "en", dict(r.headers))
t("překlady: neznámý jazyk 404", c.get("/i18n/xx.json").status_code == 404)
r = c.get("/icon-192.png"); t("P-02 ikona: dlouhá cache a bez komprese", r.status_code == 200 and "max-age=86400" in r.headers.get("cache-control", "") and "content-encoding" not in r.headers, dict(r.headers))
r = c.get("/sw.js"); t("P-01 sw.js: verzovaná cache, no-cache, Service-Worker-Allowed", r.status_code == 200 and "javascript" in r.headers.get("content-type", "") and "sousto-" in r.text and "no-cache" in r.headers.get("cache-control", "") and r.headers.get("service-worker-allowed") == "/", dict(r.headers))
r = c.get("/api/meals", headers={**ha, **GZH}); t("API se nekomprimuje (BREACH) a není v cache", "content-encoding" not in r.headers and r.headers.get("cache-control") == "no-store", dict(r.headers))
t("V-16 CSV export začíná BOM", c.get("/api/export", headers=ha).content.startswith(b"\xef\xbb\xbf"))
t("meal s náhledem se uloží", c.post("/api/meals", json={"name": "S náhledem HTTP", "kcal": 100, "protein": 1, "carbs": 1, "fat": 1, "thumb": "data:image/jpeg;base64," + "A" * 30000}, headers=ha).status_code == 200)
rr = c.get("/api/recent", headers=ha).json()["items"]; hit = [x for x in rr if x["name"] == "S náhledem HTTP"]
t("P-04 /api/recent: bez náhledu, s has_thumb", hit and hit[0]["thumb"] is None and hit[0]["has_thumb"], hit[:1])
if hit:
    tr_ = c.get("/api/meals/%s/thumb" % hit[0]["id"], headers=ha)
    t("P-04 náhled na vyžádání přes HTTP", tr_.status_code == 200 and tr_.json()["thumb"].startswith("data:image/jpeg"), tr_.text[:80])
    t("P-04 cizí náhled 404", cb.get("/api/meals/%s/thumb" % hit[0]["id"], headers=hb).status_code == 404)

# ---- fixes from the audits (phase 1C) over HTTP ----
for i in range(70): c.post("/api/meals", json={"name": "H%d" % i, "kcal": 1, "protein": 1, "carbs": 1, "fat": 1, "day": "2026-10-10"}, headers=ha)
ids_h = [x["id"] for x in c.get("/api/meals", params={"day": "2026-10-10"}, headers=ha).json()["items"]]; ids_h.sort()
r = c.post("/api/meals/copy", json={"from_day": "2026-10-10", "to_day": "2026-10-11", "ids": ids_h[64:66]}, headers=ha)
t("V-52 kopie dne přes HTTP: vybraná jídla za 60. se zkopírují", r.status_code == 200 and r.json()["copied"] == 2 and r.json()["skipped"] == 0, r.text)
m.search_off = lambda q: []; m.search_usda = lambda q, *a: []; m.THROTTLE.clear()
codes_ = [c.get("/api/search", params={"q": "jablko"}, headers=ha).status_code for _ in range(61)]
t("V-61 /api/search přes HTTP: 61. dotaz za minutu dostane 429", codes_[:60] == [200] * 60 and codes_[60] == 429, codes_[58:])
m.THROTTLE.clear()

# ---- request size limits ----
big = b"0" * 15_000_001
r = c.post("/api/meals", content=big, headers={**ha, "Content-Type": "application/json"}); t("tělo > 15 MB → 413", r.status_code == 413, r.status_code)
def _chunks():
    for _ in range(16): yield b"x" * 1_000_000
r = c.post("/api/meals", content=_chunks(), headers={**ha, "Content-Type": "application/json"}); t("V-51 tělo po částech bez Content-Length nad 15 MB → 413", r.status_code == 413, (r.status_code, r.text[:80]))
r = c.post("/api/analyze", files={"photo": ("a.jpg", big, "image/jpeg")}, headers=ha); t("upload > 15 MB → 413 (middleware)", r.status_code == 413, r.status_code)
r = c.post("/api/analyze", files={"photo": ("a.jpg", b"0" * (m.MAX_UPLOAD + 1), "image/jpeg")}, headers=ha); t("fotka > MAX_UPLOAD → 413", r.status_code == 413, r.status_code)
r = c.post("/api/import", content=b"0" * 16_000_000, headers={**ha, "Content-Type": "application/json"}); t("import 16 MB není zamítnut limitem 15 MB", r.status_code != 413, r.status_code)
r = c.post("/api/import", content=b"0" * 60_000_001, headers={**ha, "Content-Type": "application/json"}); t("import > 60 MB → 413", r.status_code == 413, r.status_code)

# ---- photo upload with a fake AI provider (no network) ----
FAKE_PROV = {"name": "fake", "base_url": "https://fake.invalid/v1", "api_key": "k", "model": "m", "timeout": 5, "trusted": True}
calls = []
def fake_ask(p, b64, prompt, parser=None, deadline=None):
    if parser is m.parse_label:
        return {"name": "Jogurt", "grams": 150.0, "kcal_per_100g": 60.0, "protein_per_100g": 4.0, "carbs_per_100g": 6.0, "sugar_per_100g": 5.0,
                "fat_per_100g": 2.0, "fiber_per_100g": 0.0, "satfat_per_100g": 1.0, "salt_per_100g": 0.1, "src": "etiketa", "model": "fake-model"}
    calls.append((p["name"], len(b64) if isinstance(b64, list) else bool(b64)))
    return {"items": [{"name": "Rýže", "grams": 150.0, "kcal_per_100g": 130.0, "protein_per_100g": 2.7, "carbs_per_100g": 28.0, "sugar_per_100g": 0.1,
                       "fat_per_100g": 0.3, "fiber_per_100g": 0.4, "satfat_per_100g": 0.1, "salt_per_100g": 0.0, "db_query": ""}],
            "note": "fake", "health": 6.0, "need_more": "", "model": "fake-model"}
m.ask = fake_ask; m.db_verify = lambda items: None
m.effective_providers = lambda uid: []
r = c.post("/api/analyze", files={"photo": ("a.jpg", jpeg(), "image/jpeg")}, headers=ha)
t("analyze bez AI klíče → 409", r.status_code == 409, r.text)
m.effective_providers = lambda uid: [FAKE_PROV]
r = c.post("/api/analyze", files={"photo": ("a.txt", b"toto neni obrazek", "image/jpeg")}, headers=ha)
t("analyze: soubor, který není obrázek → 400", r.status_code == 400, r.text)
r = c.post("/api/analyze", files={"photo": ("a.jpg", jpeg(), "image/jpeg")}, data={"lang": "cs", "hint": "bez omáčky"}, headers=ha)
t("analyze: fotka přijata, vrací job", r.status_code == 200 and "job" in r.json(), r.text)
jid = r.json().get("job"); res = None
for _ in range(100):
    jr = c.get("/api/job/%s" % jid, headers=ha).json()
    if jr["done"]: res = jr; break
    threading.Event().wait(0.1)      # time.sleep is patched to a no-op above / time.sleep je výše vypnutý
t("analyze: úloha doběhla bez chyby", res is not None and res["error"] is None, res)
t("analyze: výsledek má položky a náhled", bool(res) and res["result"]["items"] and res["result"]["items"][0]["name"] == "Rýže" and str(res["result"]["thumb"]).startswith("data:image/jpeg;base64,"), res)
t("analyze: falešný poskytovatel byl zavolán s obrázkem", calls and calls[0][0] == "fake" and calls[0][1], calls)
t("job: cizí uživatel dostane 404", cb.get("/api/job/%s" % jid, headers=hb).status_code == 404)
t("job: bez tokenu 401", c.get("/api/job/%s" % jid).status_code == 401)

# ---- B2: long-poll over the real HTTP stack ----
orig_fake_ask = m.ask
def slow_ask(p, b64, prompt, parser=None, deadline=None):
    threading.Event().wait(0.8); return orig_fake_ask(p, b64, prompt, parser, deadline)
m.ask = slow_ask
rj = c.post("/api/analyze", files={"photo": ("a.jpg", jpeg(), "image/jpeg")}, data={"lang": "cs"}, headers=ha); jid2 = rj.json()["job"]
t0 = time.time(); w1 = c.get("/api/job/%s?since=0&wait=1" % jid2, headers=ha).json(); el = time.time() - t0
t("B2 http: long-poll počká na model a vrátí první výsledek (0,8 s)", 0.5 < el < 3 and w1["v"] >= 1 and w1["result"] is not None and w1["result"]["items"], (el, w1["v"]))
n_req, last = 1, w1
while not last["done"] and n_req < 8:
    last = c.get("/api/job/%s?since=%d&wait=1" % (jid2, last["v"]), headers=ha).json(); n_req += 1
t("B2 http: úloha doběhne s malým počtem dotazů (bez dotazování po 1,2 s)", last["done"] and n_req <= 4 and last["result"]["verifying"] is False, (n_req, last.get("v")))
m.ask = orig_fake_ask
rh = c.get("/api/health")
t("E5 http: /api/health bez přihlášení vrátí ok", rh.status_code == 200 and rh.json() == {"ok": True}, rh.text)

# ---- C1/C2 over HTTP ----
prompts_h = []
def cap_ask(p, b64, prompt, parser=None, deadline=None):
    prompts_h.append(prompt); return orig_fake_ask(p, b64, prompt, parser, deadline)
def analyze_and_wait():
    jj = c.post("/api/analyze", files={"photo": ("a.jpg", jpeg(), "image/jpeg")}, data={"lang": "cs"}, headers=ha).json()["job"]
    for _ in range(20):
        st_ = c.get("/api/job/%s?since=99&wait=1" % jj, headers=ha).json()
        if st_["done"]: return st_
    return st_
m.ask = cap_ask
t("C1 http: průměr talíře 99 cm je 400", c.put("/api/settings", json={"plate": 99}, headers=ha).status_code == 400)
t("C1 http: průměr talíře 26 cm se uloží", c.put("/api/settings", json={"plate": 26}, headers=ha).json()["plate"] == 26)
analyze_and_wait()
t("C1 http: prompt analýzy fotky obsahuje průměr talíře", prompts_h and "26 cm" in prompts_h[-1], prompts_h[-1][-160:] if prompts_h else None)
c.put("/api/settings", json={"plate": ""}, headers=ha); analyze_and_wait()
t("C1 http: bez zadaného talíře prompt větu neobsahuje", "talíře o průměru" not in prompts_h[-1])
m.ask = orig_fake_ask
t("C2 http: /api/corrections/shift bez přihlášení 401", c.get("/api/corrections/shift").status_code == 401)
rs_ = c.get("/api/corrections/shift", headers=ha).json()
t("C2 http: shift vrací n, factor a on", set(rs_) >= {"n", "factor", "on"} and rs_["on"] is False, rs_)
t("F http: /api/week bez přihlášení 401", c.get("/api/week").status_code == 401)
rwk = c.get("/api/week?end=2026-12-20", headers=ha)
t("F http: /api/week vrací sedm dní, průměr a srovnání", rwk.status_code == 200 and len(rwk.json()["days"]) == 7 and {"avg", "prev", "days_in_goal", "evening_share", "goal"} <= set(rwk.json()), rwk.text[:120])
t("F http: /api/week s neplatným datem je 400", c.get("/api/week?end=2026-99-99", headers=ha).status_code == 400)
prod_h = {"name": "Tyčinka", "kcal": 400, "protein": 8, "carbs": 50, "fat": 12}
t("H http: uložení vlastního produktu bez přihlášení je 401", c.put("/api/products/8594000000011", json=prod_h).status_code == 401)
t("H http: vlastní produkt se uloží a čárový kód ho vrátí bez internetu", c.put("/api/products/8594000000011", json=prod_h, headers=ha).status_code == 200 and c.get("/api/barcode/8594000000011", headers=ha).json()["item"]["source"] == "Vlastní produkt")
t("H http: produkt s kcal 5000 je 400", c.put("/api/products/8594000000028", json={**prod_h, "kcal": 5000}, headers=ha).status_code == 400)
t("H http: smazání produktu vrátí ok", c.delete("/api/products/8594000000011", headers=ha).json() == {"ok": True})
t("H http: seznam vlastních produktů bez přihlášení je 401 a s přihlášením vrací items", c.get("/api/products").status_code == 401 and "items" in c.get("/api/products", headers=ha).json())

# ---- label goes through the same gate (quota, refund) ----
used = lambda: sum(m.USAGE.values())
u0 = used()
r = c.post("/api/analyze_label", files={"photo": ("l.jpg", jpeg(), "image/jpeg")}, data={"lang": "cs"}, headers=ha)
t("etiketa: přečtena", r.status_code == 200 and r.json()["item"]["name"] == "Jogurt", r.text)
t("etiketa: počítá se do denní kvóty", used() == u0 + 1, (u0, used()))
def ask_down(p, b64, prompt, parser=None, deadline=None): raise m.AIError("auth", "401 bad key")
good_ask = m.ask; m.ask = ask_down; u1 = used()
r = c.post("/api/analyze_label", files={"photo": ("l.jpg", jpeg(), "image/jpeg")}, data={"lang": "cs"}, headers=ha)
t("etiketa: nepřečtena → 422, klientovi jen kategorie chyby bez detailu", r.status_code == 422 and m.ERR_TEXT["auth"] in r.text and "bad key" not in r.text, r.text)
t("etiketa: za neúspěch se kvóta vrací", used() == u1, (u1, used()))
m.ask = good_ask
t("souběh se po všem uvolnil", not m.ACTIVE, m.ACTIVE)

# ---- AI provider keys never leave the server ----
m.ALLOW_PRIVATE_PROVIDERS = False
import socket
_real_gai = socket.getaddrinfo
def _fake_gai(host, *a, **k):   # DNS is not needed by the test: the name resolves to a public IP only during this call
    if host == "api.example.com": return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    return _real_gai(host, *a, **k)
socket.getaddrinfo = _fake_gai
try:
    r = c.post("/api/providers", json={"name": "P", "base_url": "https://api.example.com/v1", "api_key": "SECRET-KEY-123", "model": "m1"}, headers=ha)
finally:
    socket.getaddrinfo = _real_gai
t("provider: uložení 200", r.status_code == 200, r.text)
r = c.get("/api/providers", headers=ha); t("provider: klíč se nevrací", r.status_code == 200 and "SECRET-KEY-123" not in r.text, r.text[:200])
t("provider: Bob ho nevidí", "api.example.com" not in cb.get("/api/providers", headers=hb).text)
r = c.post("/api/providers", json={"name": "X", "base_url": "https://127.0.0.1/v1", "api_key": "k", "model": "m"}, headers=ha)
t("provider: loopback odmítnut (SSRF)", r.status_code == 400, r.text)

# ---- v22: signed-in devices over real HTTP ----
cd1 = client(); hd1 = register(cd1, "dev-http")
cd2 = client(); r = cd2.post("/api/auth/login", json={"name": "dev-http", "password": "Heslo-Test-1234"}, headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1"})
hd2 = {"X-Token": r.json().get("token", "")}
lst = cd1.get("/api/sessions", headers=hd1).json().get("sessions", [])
t("zařízení HTTP: seznam má dvě zařízení, jedno je toto", r.status_code == 200 and len(lst) == 2 and sum(1 for x in lst if x["current"]) == 1, lst)
other = next((x["id"] for x in lst if not x["current"]), "")
t("zařízení HTTP: DELETE na cizí účet je 404", cb.delete("/api/sessions/" + other, headers=hb).status_code == 404)
t("zařízení HTTP: DELETE odhlásí druhé zařízení", cd1.delete("/api/sessions/" + other, headers=hd1).status_code == 200 and cd2.get("/api/settings", headers=hd2).status_code == 401)
t("zařízení HTTP: bez přihlášení je 401", client().get("/api/sessions").status_code == 401)
t("zařízení HTTP: revoke_others vrací počet", cd1.post("/api/sessions/revoke_others", headers=hd1).json().get("revoked") == 0)

# ---- audit sweep, batch 1 over real HTTP ----
cs = client(); hs = register(cs, "batch1-user"); DAY = "2026-03-10"
def meal_list(day=DAY):
    j = cs.get("/api/meals", params={"day": day}, headers=hs).json()
    return j if isinstance(j, list) else (j.get("items") or j.get("meals") or [])
r = cs.post("/api/meals", json={"name": "Guláš", "kcal": 500, "protein": 30, "carbs": 40, "fat": 20, "day": DAY, "ts": "12:30", "sugar": 3, "fiber": 4, "satfat": 6, "salt": 2,
                                "items": [{"name": "Hovězí", "grams": 200, "kcal_per_100g": 150, "protein_per_100g": 20, "carbs_per_100g": 0, "fat_per_100g": 8}],
                                "thumb": "data:image/jpeg;base64,AAAA", "health": 6}, headers=hs)
t("dávka 1: přidání jídla 200 a vrací id", r.status_code == 200 and r.json().get("id"), r.text)
mid = r.json().get("id")
r = cs.put("/api/meals/%s" % mid, json={"name": "Guláš velký", "kcal": 600, "protein": 35, "carbs": 45, "fat": 25}, headers=hs)
row = next((x for x in meal_list() if x.get("id") == mid), {})
t("dávka 1: úprava bez nezadaných polí je nemaže (den, čas, živiny, položky, zdravost)",
  r.status_code == 200 and row.get("name") == "Guláš velký" and row.get("ts") == "12:30" and row.get("fiber") == 4 and row.get("salt") == 2 and row.get("health") == 6 and row.get("items"), row)
t("dávka 1: úprava bez thumb fotku nesmaže", "AAAA" in cs.get("/api/meals/%s/thumb" % mid, headers=hs).text, cs.get("/api/meals/%s/thumb" % mid, headers=hs).text[:80])
r = cs.put("/api/meals/%s" % mid, json={"name": "Guláš velký", "kcal": 600, "protein": 35, "carbs": 45, "fat": 25, "thumb": ""}, headers=hs)
t("dávka 1: prázdný thumb fotku smaže", r.status_code == 200 and "AAAA" not in cs.get("/api/meals/%s/thumb" % mid, headers=hs).text, cs.get("/api/meals/%s/thumb" % mid, headers=hs).text[:80])
r = cs.put("/api/meals/%s" % mid, json={"name": "Guláš velký", "kcal": 600, "protein": 35, "carbs": 45, "fat": 25, "day": "2026-03-11"}, headers=hs)
t("dávka 1: výslovný den se použije", r.status_code == 200 and any(x.get("id") == mid for x in meal_list("2026-03-11")) and not any(x.get("id") == mid for x in meal_list()))
t("dávka 1: úprava cizího a neexistujícího jídla 404", cs.put("/api/meals/999999", json={"name": "x", "kcal": 1, "protein": 1, "carbs": 1, "fat": 1}, headers=hs).status_code == 404 and cs.delete("/api/meals/999999", headers=hs).status_code == 404)
t("dávka 1: Bob nesmí upravit Aliciino jídlo", cb.put("/api/meals/%s" % mid, json={"name": "x", "kcal": 1, "protein": 1, "carbs": 1, "fat": 1}, headers=hb).status_code == 404)
# water
cs.post("/api/water", json={"ml": 250, "day": DAY}, headers=hs)
r = cs.post("/api/water", json={"ml": -1000, "day": DAY}, headers=hs)
t("dávka 1: voda nejde pod nulu", r.status_code == 200 and r.json()["ml"] == 0 and cs.get("/api/water", params={"day": DAY}, headers=hs).json()["ml"] == 0, r.text)
# goals: empty = recommended, zero is clamped, bad shape is 400
r = cs.put("/api/settings", json={"custom": {"kcal": 2300}}, headers=hs); k1 = r.json()
r2 = cs.put("/api/settings", json={"custom": {"kcal": ""}}, headers=hs)
t("dávka 1: prázdný cíl vrátí doporučený, vlastní se nastaví", r.status_code == 200 and r2.status_code == 200 and json.dumps(k1) != json.dumps(r2.json()), (k1, r2.text[:200]))
t("dávka 1: custom jako seznam je 400, ne 500", cs.put("/api/settings", json={"custom": [1, 2]}, headers=hs).status_code == 400)
t("dávka 1: nula je platný cíl (nespadne)", cs.put("/api/settings", json={"custom": {"kcal": 0}}, headers=hs).status_code == 200)
# CSV + headers
r = cs.get("/api/export", headers=hs)
t("dávka 1: CSV je příloha s datovaným názvem a začíná BOM", r.status_code == 200 and "attachment" in r.headers.get("content-disposition", "") and ".csv" in r.headers.get("content-disposition", "") and r.content[:3] == b"\xef\xbb\xbf", dict(r.headers))
t("dávka 1: Permissions-Policy povoluje kameru jen stránce", "camera=(self)" in cs.get("/api/version").headers.get("permissions-policy", ""), dict(cs.get("/api/version").headers))
# registration: every attempt counts (successful too)
reg = client(); got = []
for i in range(12): got.append(reg.post("/api/auth/register", json={"name": "mass%02d" % i, "password": "Heslo-Mass-1234"}).status_code)
t("dávka 1: hromadná registrace z jedné adresy se zastaví (429)", 429 in got and got.count(200) <= 10, got)

env = "pravé knihovny / real libraries: fastapi %s" % fastapi.__version__
print("environment / prostředí:", env)
print("passed", ok, "failed", fail)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fail else 0)
