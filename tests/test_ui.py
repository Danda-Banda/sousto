"""UI tests in a real browser (Chromium through Playwright). Run:  python tests/test_ui.py
Testy rozhraní ve skutečném prohlížeči (Chromium přes Playwright). Spuštění:  python tests/test_ui.py

Needs:  pip install playwright   and   python -m playwright install chromium
Without them the file says so and exits with 0, unless SOUSTO_REQUIRE_UI=1 is set (then it exits with 1).
The page is the real static/index.html. Its /api calls are answered by the real backend functions of main.py (real SQLite, real validation),
called directly in this process, so no server is needed. Chromium path: SOUSTO_CHROMIUM, or the one Playwright installed.
Stránka je skutečná static/index.html, volání /api obsluhují přímo funkce backendu z main.py (skutečné SQLite i validace).

Covers: V-20 double tap on Save, V-21 order of day responses, V-22 portion multiplier, V-23 errors of the analysis, V-24 dialog keyboard,
V-25 user text is not translated, V-26 barcode script is loaded on demand, V-27 midnight, timeout, heading, logout, V-28 date format and toast length.
"""
import asyncio, os, sys, re, json, shutil, tempfile, datetime, time, threading, http.server
from urllib.parse import urlparse, parse_qs
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

REQUIRE = os.environ.get("SOUSTO_REQUIRE_UI") == "1"
def skip(why):
    print(("MISSING (required) / CHYBÍ (vyžadováno): " if REQUIRE else "SKIPPED / PŘESKOČENO: ") + why)
    print("Install / instalace:  pip install playwright  &&  python -m playwright install chromium")
    sys.exit(1 if REQUIRE else 0)
try:
    from playwright.async_api import async_playwright
except ImportError as e:
    skip("playwright is not installed / není nainstalován: %s" % e)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="sousto-ui-")
shutil.copy(os.path.join(ROOT, "main.py"), TMP); shutil.copytree(os.path.join(ROOT, "static"), os.path.join(TMP, "static"))
os.chdir(TMP); sys.path.insert(0, TMP)
os.environ.update(SITE_PASSWORD="testpass-123", REGISTRATION="open", SHARED_AI="0"); os.environ.pop("SECRET_KEY", None)
import main as m
m.init_db()
STATIC = os.path.join(TMP, "static")

class Req:
    def __init__(s, ip="203.0.113.5"):
        s.headers = {}; s.cookies = {"gate": m.gate_token(time.time() + 3600)}; s.client = type("C", (), {"host": ip})(); s.url = type("U", (), {"scheme": "https", "path": "/"})()
UID = m.current_user(Req(), m.register(m.Cred(name="ui-test", password="Heslo-UI-1234"), Req())["token"])
M = m.MealIn
TODAY = datetime.date.today(); YEST = TODAY - datetime.timedelta(days=1)
def seed(name, day, kcal=400):
    m.add_meal(M(name=name, kcal=kcal, protein=10, carbs=40, fat=5, day=day.isoformat(), ts="12:00"), UID)
def count_meals(name):
    import sqlite3
    return sqlite3.connect("data.db").execute("select count(*) from entries where user_id=? and name=?", (UID, name)).fetchone()[0]

ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)

# ---- the fake network: static files from disk, /api from main.py ----
HANG = []   # requests that the tests leave unanswered on purpose, released before the page closes
async def hang():
    ev = asyncio.Event(); HANG.append(ev); await ev.wait()
async def release():
    for ev in HANG: ev.set()
    HANG.clear(); await asyncio.sleep(0.2)
PRODDEL = []; PRODPUTS = []; WPOST = []; SETPUTS = []; JOBQ = {"j2": [], "j3": []}; DELAY = {}; POSTS = []; POST_DELAY = [0.0]; ANALYZE = ["ok"]; ZX_REQ = []; UPLOADS = []; RECENT_SIZES = []; PUTS = []; TF_SECRET = [""]; TF_ENABLE = []; SEARCH_DELAY = {}; SESS = []; SESS_CALLS = []; RC_PUTS = []; BK = [{"configured": True, "last": None, "count": 0}]; CORR = []; SAVE_FAIL = [False]; I18N_FAIL = [False]; GATE_RESP = [(200, {})]
async def api(method, path, q, data):
    try:
        try: body = json.loads(data) if data else None
        except ValueError: body = None   # multipart upload
        one = lambda k: (q.get(k) or [None])[0]
        if path == "/api/meals" and method == "POST" and SAVE_FAIL[0]: return 500, {"detail": "x"}
        if path == "/api/backup/status": return 200, BK[0]
        if path == "/api/recipes" and method == "GET": return 200, m.list_recipes(UID)
        if path.startswith("/api/recipes/") and method == "PUT": RC_PUTS.append(body); return 200, m.update_recipe(int(path.rsplit("/", 1)[1]), m.RecipeIn(**body), UID)
        if path == "/api/sessions" and method == "GET": return 200, {"sessions": list(SESS)}
        if path.startswith("/api/sessions/") and method == "DELETE":
            sid = path.rsplit("/", 1)[1]; SESS_CALLS.append(("del", sid)); SESS[:] = [x for x in SESS if x["id"] != sid]; return 200, {"ok": True}
        if path == "/api/sessions/revoke_others" and method == "POST":
            n = len([x for x in SESS if not x["current"]]); SESS_CALLS.append(("others", n)); SESS[:] = [x for x in SESS if x["current"]]; return 200, {"revoked": n}
        if path == "/api/version": return 200, m.version()
        if path == "/api/settings" and method == "PUT": SETPUTS.append(body); return 200, m.put_settings(body, UID)
        if path.startswith("/api/barcode/"):
            try: return 200, m.barcode(path.rsplit("/", 1)[1], UID)
            except m.HTTPException as e: return e.status_code, {"detail": e.detail}
        if path.startswith("/api/products/") and method == "PUT":
            PRODPUTS.append((path.rsplit("/", 1)[1], body))
            try: return 200, m.put_product(path.rsplit("/", 1)[1], body, UID)
            except m.HTTPException as e: return e.status_code, {"detail": e.detail}
        if path == "/api/products" and method == "GET": return 200, m.list_products(UID)
        if path.startswith("/api/products/") and method == "DELETE": PRODDEL.append(path.rsplit("/", 1)[1]); return 200, m.delete_product(path.rsplit("/", 1)[1], UID)
        if path == "/api/week": return 200, m.week(one("end") or "", UID)
        if path == "/api/corrections/shift": return 200, m.corrections_shift(UID)
        if path == "/api/settings": return 200, m.get_settings(UID)
        if path == "/api/meals" and method == "GET":
            await asyncio.sleep(DELAY.get(one("day"), 0))
            if one("day") == "hang": await hang()
            return 200, m.list_meals(one("day"), UID)
        if path == "/api/meals" and method == "POST":
            POSTS.append(body); await asyncio.sleep(POST_DELAY[0]); return 200, m.add_meal(M(**body), UID)
        mt = re.match(r"^/api/meals/(\d+)/thumb$", path)
        if mt: return 200, m.meal_thumb(int(mt.group(1)), UID)
        mm = re.match(r"^/api/meals/(\d+)$", path)
        if mm and method == "PUT": PUTS.append(body); return 200, m.update_meal(int(mm.group(1)), M(**body), UID)
        if mm and method == "DELETE": return 200, m.delete_meal(int(mm.group(1)), UID)
        if path == "/api/days": return 200, m.days(one("start"), one("end"), UID)
        if path == "/api/corrections" and method == "POST": CORR.append(body); return 200, {}
        if path == "/api/gate": return GATE_RESP[0]
        if path == "/api/search":
            q = one("q"); await asyncio.sleep(SEARCH_DELAY.get(q, 0))
            return 200, {"results": [{"name": "res-" + q, "brand": "", "source": "x", "kcal_per_100g": 100, "protein_per_100g": 1, "carbs_per_100g": 1, "fat_per_100g": 1}]}
        if path == "/api/job/j1": return 200, {"done": True, "v": 1, "error": None, "result": {"items": [ITEM], "thumb": None, "health": 5, "note": "", "need_more": "", "pending": 0, "spread": 0.05, "configured": 2, "failed": [], "estimates": [130], "verified": 0, "range": {"low": 100, "high": 170}}}
        if path == "/api/analyze" and ANALYZE[0] == "result": return 200, {"job": "j1"}
        if path == "/api/analyze" and ANALYZE[0] == "ratereset": return 200, {"job": "j4"}
        if path == "/api/analyze" and ANALYZE[0] in ("result2", "result3"): JOBQ["j2" if ANALYZE[0] == "result2" else "j3"].clear(); return 200, {"job": "j2" if ANALYZE[0] == "result2" else "j3"}
        if path == "/api/job/j2":   # nový server: první odpověď hned s odhadem (ověřuje se), druhá po "dlouhém čekání" s ověřenými hodnotami
            JOBQ["j2"].append((one("since"), one("wait"), time.time())); n = len(JOBQ["j2"])
            base = {"thumb": None, "health": 5, "note": "", "need_more": "", "pending": 0, "spread": 0.05, "configured": 1, "failed": [], "estimates": [130], "range": {"low": 100, "high": 170}}
            if n == 1: return 200, {"done": False, "v": 1, "error": None, "result": {"items": [ITEM], "verifying": True, "verified": 0, **base}}
            await asyncio.sleep(0.4); return 200, {"done": True, "v": 2, "error": None, "result": {"items": [dict(ITEM, src="USDA")], "verifying": False, "verified": 1, **base}}
        if path == "/api/job/j4": return 200, {"done": True, "v": 1, "result": None, "reset": "09:00", "error": "Poskytovatel AI hlásí vyčerpaný limit nebo velké vytížení. Zkus to později."}
        if path == "/api/job/j3":   # starší server: wait ignoruje a odpovídá hned beze změny
            JOBQ["j3"].append(time.time())
            if len(JOBQ["j3"]) < 4: return 200, {"done": False, "v": 0, "error": None, "result": None}
            return 200, {"done": True, "v": 1, "error": None, "result": {"items": [ITEM], "verifying": False, "verified": 0, "thumb": None, "health": 5, "note": "", "need_more": "", "pending": 0, "spread": 0.05, "configured": 1, "failed": [], "estimates": [130], "range": {"low": 100, "high": 170}}}
        if path == "/api/account": return 200, m.account(UID)
        if path == "/api/2fa" and method == "GET": return 200, m.twofa_status(UID)
        if path == "/api/2fa/setup": r = m.twofa_setup(Req(), UID); TF_SECRET[0] = r["secret"]; return 200, r
        if path == "/api/2fa/enable": TF_ENABLE.append(body); return 200, m.twofa_enable(m.TotpIn(**body), Req(), UID, "t")
        if path == "/api/water" and method == "POST": WPOST.append(body); return 200, m.add_water(body, UID)
        if path == "/api/water": return 200, m.get_water(one("day"), UID)
        if path == "/api/favorites": return 200, m.favorites(UID)
        if path == "/api/recent": return 200, m.recent_meals(UID)
        if path == "/api/corrections": return 200, m.list_corrections(UID)
        if path == "/api/providers": return 200, {"items": [{"id": 1, "name": "fake", "base_url": "https://x.invalid/v1", "model": "m", "key_hint": "…1234"}], "shared": False}   # no "add an AI key" dialog on start
        if path.startswith("/api/analyze"):
            if ANALYZE[0] == "slowfail": await asyncio.sleep(0.8); raise m.HTTPException(409, "Analýza selhala.")
            if ANALYZE[0] == "nokey": raise m.HTTPException(409, "Nemáš nastavený žádný AI klíč. Přidej ho v Nastavení.")
            await hang()
        return 200, {}
    except m.HTTPException as e:
        return e.status_code, {"detail": getattr(e, "detail", str(e))}

async def handler(route):
    u = urlparse(route.request.url); path = u.path
    if path.startswith("/i18n/") and I18N_FAIL[0]: await route.fulfill(status=404, body="no"); return
    if path == "/api/export": await route.fulfill(status=200, content_type="text/csv", headers={"content-disposition": 'attachment; filename="sousto-2026-12-15.csv"'}, body="a;b"); return
    if path.startswith("/api/"):
        if path.startswith("/api/analyze"): UPLOADS.append(len(route.request.post_data_buffer or b""))
        try: pd = route.request.post_data
        except Exception: pd = None   # a binary upload (photo) is not text
        status, body = await api(route.request.method, path, parse_qs(u.query), pd)
        if path == "/api/recent": RECENT_SIZES.append(len(json.dumps(body)))
        await route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
        return
    if path == "/zxing.min.js": ZX_REQ.append(path); await route.fulfill(status=404, body="no"); return
    f = os.path.join(STATIC, "index.html" if path in ("/", "") else path.lstrip("/"))
    if os.path.isfile(f): await route.fulfill(path=f)
    else: await route.fulfill(status=404, body="not found")

ITEM = {"name": "Rýže", "grams": 100.0, "kcal_per_100g": 130.0, "protein_per_100g": 2.7, "carbs_per_100g": 28.0, "sugar_per_100g": 0.1, "fat_per_100g": 0.3,
        "fiber_per_100g": 0.4, "satfat_per_100g": 0.1, "salt_per_100g": 0.0}
def det(name="Rýže", items=None, extra=""):
    return "openDet({id:null,ts:'12:00',photo:null,thumb:null,items:%s,name:%s,nameEdited:true,health:0,note:'',mult:1%s})" % (json.dumps(items or [ITEM]), json.dumps(name), extra)

async def heading(page): return await page.evaluate("(document.querySelector('#mealsH')||{}).textContent||''")

async def new_page(browser, lang="cs", clock=None, tz="Europe/Prague", width=390):
    ctx = await browser.new_context(viewport={"width": width, "height": 844}, locale="cs-CZ" if lang == "cs" else lang, timezone_id=tz)
    await ctx.add_init_script("if(!localStorage.getItem('__init')){localStorage.setItem('__init','1');localStorage.setItem('token','t');localStorage.setItem('svSkip','1');localStorage.setItem('anim','0');localStorage.setItem('lang','%s')}" % lang)
    await ctx.route("**/*", handler)
    page = await ctx.new_page()
    errs = []; page.on("pageerror", lambda e: errs.append(str(e)))
    if clock: await page.clock.install(time=clock)
    await page.goto("http://sousto.test/")
    await page.wait_for_function("typeof S !== 'undefined' && S.loaded === true", timeout=8000)
    return ctx, page, errs

async def main():
    async with async_playwright() as p:
        exe = os.environ.get("SOUSTO_CHROMIUM") or ("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome" if os.path.exists("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome") else None)
        try: browser = await p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else await p.chromium.launch(args=["--no-sandbox"])
        except Exception as e: skip("Chromium cannot be started / Chromium nejde spustit: %s" % str(e)[:150])

        # V-21: late answer of another day must not replace the current list
        seed("Dnešní guláš", TODAY); seed("Včerejší řízek", YEST)
        DELAY[YEST.isoformat()] = 0.8
        ctx, page, errs = await new_page(browser)
        await page.wait_for_selector("#meals .nm")
        await page.evaluate("document.querySelector('.dtab[data-d=\"1\"]').click();document.querySelector('.dtab[data-d=\"0\"]').click()")
        await page.wait_for_timeout(1500)
        txt = await page.inner_text("#meals")
        t("V-21 po rychlém přepnutí dnů se nezobrazí jídla jiného dne", "Dnešní guláš" in txt and "Včerejší řízek" not in txt, txt)
        await page.evaluate("document.querySelector('.dtab[data-d=\"1\"]').click()"); await page.wait_for_timeout(1300)
        txt = await page.inner_text("#meals")
        t("V-21 po přepnutí na včerejšek a čekání se včerejší jídla zobrazí", "Včerejší řízek" in txt and "Dnešní guláš" not in txt, txt)
        t("V-27 nadpis seznamu pro jiný den není „Naposledy přidáno“", (await heading(page)).strip() == "Jídla tohoto dne", await heading(page))
        await page.evaluate("document.querySelector('.dtab[data-d=\"0\"]').click()"); await page.wait_for_timeout(500)
        t("V-27 nadpis pro dnešek je „Naposledy přidáno“", (await heading(page)).strip() == "Naposledy přidáno")
        DELAY.clear()

        # V-20: double tap on Save gives one meal
        POSTS.clear(); POST_DELAY[0] = 0.4
        await page.evaluate(det("Dvojklik UI"))
        await page.evaluate("const b=document.querySelector('#dDone');b.click();b.click();b.click()")
        await page.wait_for_timeout(1500)
        t("V-20 trojité klepnutí na Uložit odešle jediný požadavek s identifikátorem operace", len(POSTS) == 1 and POSTS[0].get("op"), POSTS)
        t("V-20 v databázi je jedno jídlo", count_meals("Dvojklik UI") == 1, count_meals("Dvojklik UI"))
        POST_DELAY[0] = 0.0

        # V-22: portion multiplier, display and saved values agree
        POSTS.clear()
        await page.evaluate(det("Násobek UI")); await page.click("#mPlus"); await page.wait_for_timeout(200)
        shown_g = float(await page.eval_on_selector("#rows .it input[aria-label='Gramy']", "e=>e.value")); shown_k = float((await page.inner_text("#rows .it .k")).replace(" ", ""))
        t("V-22 po ×1,5 řádek ukazuje 150 g a 195 kcal", shown_g == 150 and shown_k == 195, (shown_g, shown_k))
        await page.evaluate("document.querySelector('#dDone').click()"); await page.wait_for_timeout(800)
        sg = POSTS[-1]["items"][0]["grams"]; sk = POSTS[-1]["kcal"]
        t("V-22 uložené gramy a kcal odpovídají zobrazeným", abs(sg - shown_g) <= .5 and abs(sk - shown_k) <= .5, (sg, sk))
        POSTS.clear()
        await page.evaluate(det("Násobek UI 2")); await page.click("#mPlus"); await page.click("#mPlus")   # x2
        await page.fill("#rows .it input[aria-label='Gramy']", "300"); await page.wait_for_timeout(200)
        await page.evaluate("document.querySelector('#dDone').click()"); await page.wait_for_timeout(800)
        t("V-22 ručně zadané gramy se uloží tak, jak jsou vidět (300 g, 390 kcal)", abs(POSTS[-1]["items"][0]["grams"] - 300) <= .5 and abs(POSTS[-1]["kcal"] - 390) <= .5, POSTS[-1]["items"][0]["grams"])

        # V-24: dialog keyboard, focus, backdrop
        await page.evaluate("window.__v='open';void dlg({title:'T',text:'X',ok:'Ano',cancel:'Ne'}).then(v=>window.__v=v)"); await page.wait_for_timeout(200)
        t("V-24 po otevření dialogu je zaostřeno tlačítko Zrušit", await page.evaluate("document.activeElement.id") == "dNo")
        await page.keyboard.press("Tab"); a1 = await page.evaluate("document.activeElement.id")
        await page.keyboard.press("Tab"); a2 = await page.evaluate("document.activeElement.id")
        await page.keyboard.press("Shift+Tab"); a3 = await page.evaluate("document.activeElement.id")
        t("V-24 Tab zůstává uvnitř dialogu (dNo → dOk → dNo, Shift+Tab zpět)", (a1, a2, a3) == ("dOk", "dNo", "dOk"), (a1, a2, a3))
        t("V-24 zbytek stránky je při dialogu neaktivní (inert)", await page.evaluate("[...document.body.children].some(x=>x.hasAttribute('inert'))"))
        await page.keyboard.press("Escape"); await page.wait_for_timeout(150)
        t("V-24 Escape zavře dialog a vrátí false", await page.evaluate("window.__v") is False and await page.evaluate("document.querySelector('#dlg').classList.contains('hidden')"))
        t("V-24 po zavření dialogu není nic inert", not await page.evaluate("[...document.body.children].some(x=>x.hasAttribute('inert'))"))
        await page.evaluate("window.__v='open';void dlg({title:'T',text:'X',input:true,ok:'Ok'}).then(v=>window.__v=v)"); await page.wait_for_timeout(200)
        t("V-24 u dialogu se vstupem je zaostřen vstup", await page.evaluate("document.activeElement.id") == "dI")
        await page.keyboard.press("Escape"); await page.wait_for_timeout(150)
        t("V-24 Escape u dialogu se vstupem vrátí null", await page.evaluate("window.__v") is None)
        await page.evaluate("window.__v='open';void dlg({title:'T',text:'X',ok:'Ano',cancel:'Ne'}).then(v=>window.__v=v)"); await page.wait_for_timeout(200)
        await page.mouse.click(4, 4); await page.wait_for_timeout(150)
        t("V-24 klik na pozadí dialog zruší", await page.evaluate("window.__v") is False)
        await page.evaluate("window.__v='open';void dlg({title:'T',text:'X',ok:'Ano',cancel:'Ne'}).then(v=>window.__v=v)"); await page.wait_for_timeout(200)
        await page.keyboard.press("Tab"); await page.keyboard.press("Enter"); await page.wait_for_timeout(150)
        t("V-24 Enter na tlačítku Ano vrátí true", await page.evaluate("window.__v") is True)
        await page.evaluate("go(2)"); await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('#lgBtn').scrollIntoView();document.querySelector('#lgBtn').click()"); await page.wait_for_timeout(300)
        await page.focus("#lgl .sr[data-l='en']")
        t("V-24 jazykový řádek jde zaostřit klávesnicí", await page.evaluate("document.activeElement.dataset.l") == "en")
        await page.keyboard.press("Enter"); await page.wait_for_timeout(1200)
        t("V-24 jazykový řádek jde přepnout klávesnicí (Enter)", await page.evaluate("localStorage.getItem('lang')") == "en")
        await page.evaluate("localStorage.setItem('lang','cs')")

        # V-26: barcode script only on demand
        t("V-26 při načtení stránky se zxing.min.js nestahuje", len(ZX_REQ) == 0, ZX_REQ)
        res = await page.evaluate("decodeImage(new Blob([new Uint8Array(10)],{type:'image/jpeg'})).then(v=>({v}),e=>({err:String(e)}))")
        t("V-26 čtení kódu načte skript až při použití a chybu ošetří (vrátí null)", len(ZX_REQ) == 1 and res == {"v": None}, (ZX_REQ, res))

        # V-28: date format independent of the locale
        iso_ = await page.evaluate("(()=>{const o=Date.prototype.toLocaleDateString;Date.prototype.toLocaleDateString=()=>'x';const r=iso(new Date(2026,0,5));Date.prototype.toLocaleDateString=o;return r})()")
        t("V-28 iso() nezávisí na toLocaleDateString", iso_ == "2026-01-05", iso_)

        # V-23: analysis error, the Save button must not stay blocked
        ANALYZE[0] = "nokey"
        await page.evaluate("const f=new File([new Uint8Array(10)],'a.jpg',{type:'image/jpeg'});openDet({id:null,ts:'12:00',photo:f,photoUrl:URL.createObjectURL(f),items:[],name:'',nameEdited:false,health:0,note:'',mult:1});void runAI('')")
        await page.wait_for_timeout(900)
        st = await page.evaluate("({dis:document.querySelector('#dDone').disabled,busy:S.busy,err:document.querySelector('#dErr')?document.querySelector('#dErr').innerText:''})")
        print("   info V-23 po chybě analýzy:", st)
        await page.evaluate("S.det.items.push(%s);renderDet()" % json.dumps(ITEM)); await page.wait_for_timeout(200)
        t("V-23 po chybě analýzy jde jídlo přidat ručně a Uložit je aktivní", not await page.evaluate("document.querySelector('#dDone').disabled"))
        await page.evaluate("document.querySelector('#tx').value='kuře s rýží';document.querySelector('#txGo').click()"); await page.wait_for_timeout(900)
        st2 = await page.evaluate("({dis:document.querySelector('#dDone').disabled,st:document.querySelector('#dSt').textContent})")
        print("   info V-23 po chybě textové analýzy:", st2)
        t("V-23 po chybě textové analýzy se zobrazí chyba a Uložit není zablokované", st2["st"] != "" and not st2["dis"], st2)
        ANALYZE[0] = "ok"

        # V-65: the error card belongs to one analysis, it must not stay on the next detail
        CARD = "({card:!document.querySelector('#dErr').classList.contains('hidden'),reset:!document.querySelector('#dErrR').classList.contains('hidden'),retry:!!document.querySelector('#eRetry').offsetParent,err:!!S.det.err})"
        PHOTO = "const f=new File([new Uint8Array(10)],'a.jpg',{type:'image/jpeg'});openDet({id:null,ts:'12:00',photo:f,photoUrl:URL.createObjectURL(f),items:[],name:'',nameEdited:false,health:0,note:'',mult:1});void runAI('')"
        ANALYZE[0] = "ratereset"
        await page.evaluate("closeDet()"); await page.wait_for_timeout(700)
        await page.evaluate("(()=>{%s})()" % PHOTO); await page.wait_for_timeout(900)
        before = await page.evaluate(CARD)
        t("V-65 příprava: po chybě je karta vidět i s časem obnovy", before["card"] and before["reset"], before)
        await page.evaluate("closeDet()"); await page.wait_for_timeout(700)
        await page.evaluate(det()); await page.wait_for_timeout(500)
        after = await page.evaluate(CARD)
        t("V-65 po chybě, zavření a otevření jiného jídla karta není vidět", not any(after.values()), after)
        # the same when the failure arrives only after another meal has been opened
        ANALYZE[0] = "slowfail"
        await page.evaluate("closeDet()"); await page.wait_for_timeout(700)
        await page.evaluate("(()=>{%s})()" % PHOTO); await page.wait_for_timeout(200)
        await page.evaluate("closeDet()"); await page.wait_for_timeout(100)
        await page.evaluate(det()); await page.wait_for_timeout(1500)
        late = await page.evaluate(CARD)
        t("V-65 pozdní chyba cizí analýzy se na otevřeném jídle neukáže", not any(late.values()), late)
        await page.evaluate("closeDet()"); await page.wait_for_timeout(700)
        ANALYZE[0] = "ok"

        # a failed repeated analysis keeps the old items and must not say the meal was not recognised
        for items, want in (([ITEM], "Nová analýza se nepovedla"), ([], "AI jídlo nepoznala")):
            ANALYZE[0] = "slowfail"
            await page.evaluate("const f=new File([new Uint8Array(10)],'a.jpg',{type:'image/jpeg'});openDet({id:null,ts:'12:00',photo:f,photoUrl:URL.createObjectURL(f),items:%s,name:'',nameEdited:false,health:0,note:'',mult:1});void runAI('')" % json.dumps(items)); await page.wait_for_timeout(1500)
            got = await page.evaluate("[S.det.err.t,S.det.err.b,S.det.items.length]")
            t("opakovaná analýza, položek %d: nadpis %s" % (len(items), want), got[0] == want and got[2] == len(items) and (not items or got[1] == "Zůstává předchozí výsledek. Můžeš to zkusit znovu."), got)
            await page.evaluate("closeDet()"); await page.wait_for_timeout(700)
        ANALYZE[0] = "ok"
        for lang in ("en", "sk", "de", "pl"):
            d = json.load(open(os.path.join(STATIC, "i18n", lang + ".json"), encoding="utf-8"))["dict"]
            t("%s: nové texty chyby jsou přeložené" % lang, all(d.get(k) for k in ("Nová analýza se nepovedla", "Zůstává předchozí výsledek. Můžeš to zkusit znovu.")))

        # health score outside 0 to 10 (old or foreign data) is never shown
        for raw, want in ((-3, "–"), (14, "10/10"), (7, "7/10")):
            await page.evaluate(det().replace("health:0", "health:%d" % raw)); await page.wait_for_timeout(200)
            shown = await page.evaluate("document.querySelector('#hsV').textContent")
            t("zdravost %s se zobrazí jako %s" % (raw, want), shown == want, shown)
        await page.evaluate("closeDet()"); await page.wait_for_timeout(700)

        # P-03: photos are shrunk before the upload (server size + 60 px, JPEG 0.8)
        BIG = """(async()=>{const c=document.createElement('canvas');c.width=3000;c.height=2250;const g=c.getContext('2d');
          const d=g.createImageData(3000,2250);for(let i=0;i<d.data.length;i+=4){d.data[i]=(i*7)&255;d.data[i+1]=Math.random()*255;d.data[i+2]=(i>>6)&255;d.data[i+3]=255}g.putImageData(d,0,0);
          const blob=await new Promise(r=>c.toBlob(r,'image/jpeg',.95));window.__big=new File([blob],'IMG_0001.HEIC.jpg',{type:'image/jpeg'});return window.__big.size})()"""
        big_size = await page.evaluate(BIG)
        shr = await page.evaluate("""(async()=>{const o=await shrink(window.__big),bm=await createImageBitmap(o),small=new File([new Uint8Array(1000)],'s.jpg',{type:'image/jpeg'});
          return {after:o.size,w:bm.width,h:bm.height,type:o.type,name:o.name,smallSame:(await shrink(small))===small}})()""")
        print("   info P-03 zmenšení fotky: %.1f MB → %.0f kB, %dx%d" % (big_size / 1e6, shr["after"] / 1e3, shr["w"], shr["h"]), flush=True)
        t("P-03 velká fotka se zmenší na nejvýš 960 px (server stejně zmenšuje na 900) a méně než čtvrtinu", max(shr["w"], shr["h"]) <= 960 and shr["after"] < big_size / 4 and shr["type"] == "image/jpeg" and shr["name"].endswith(".jpg"), (big_size, shr))
        t("P-03 malá fotka se nemění", shr["smallSame"])
        UPLOADS.clear(); ANALYZE[0] = "hang"
        await page.evaluate("openDet({id:null,ts:'12:00',photo:window.__big,photoUrl:URL.createObjectURL(window.__big),items:[],name:'',nameEdited:false,health:0,note:'',mult:1});void runAI('')")
        await page.wait_for_timeout(2500)
        t("P-03 na server se nahraje zmenšená fotka (%.1f MB → %.0f kB)" % (big_size / 1e6, (UPLOADS[-1] if UPLOADS else 0) / 1e3), UPLOADS and UPLOADS[-1] < big_size / 3, (big_size, UPLOADS))
        ANALYZE[0] = "ok"

        # B3: the target size follows the server (AI_IMAGE_PX + 60), a small photo is never enlarged
        t("B3 klient zná rozměr ze serveru (/api/version)", await page.evaluate("SRV_PX") == 900)
        shr2 = await page.evaluate("""(async()=>{SRV_PX=1280;const o=await shrink(window.__big),bm=await createImageBitmap(o);SRV_PX=900;return {w:bm.width,h:bm.height,after:o.size}})()""")
        t("B3 při AI_IMAGE_PX=1280 posílá klient 1 340 px (ne víc, ne míň než 1 000)", 1000 < max(shr2["w"], shr2["h"]) <= 1340, shr2)
        mid = await page.evaluate("""(async()=>{const c=document.createElement('canvas');c.width=800;c.height=600;const g=c.getContext('2d');const d=g.createImageData(800,600);for(let i=0;i<d.data.length;i+=4){d.data[i]=Math.random()*255;d.data[i+1]=Math.random()*255;d.data[i+2]=Math.random()*255;d.data[i+3]=255}g.putImageData(d,0,0);
          const b=await new Promise(r=>c.toBlob(r,'image/jpeg',.97));const f=new File([b],'m.jpg',{type:'image/jpeg'});const o=await shrink(f),bm=await createImageBitmap(o);return {src:f.size,out:o.size,w:bm.width,h:bm.height}})()""")
        t("B3 fotka menší než cíl se nezvětšuje (rozměr zůstane 800x600)", mid["w"] == 800 and mid["h"] == 600 and mid["out"] <= mid["src"], mid)

        # B1/B2: first result before the check in the database, long-poll parameters
        async def run_photo(mode):
            ANALYZE[0] = mode
            await page.evaluate("openDet({id:null,ts:'12:00',photo:window.__big,photoUrl:URL.createObjectURL(window.__big),items:[],name:'',nameEdited:false,health:0,note:'',mult:1});void runAI('')")
        await run_photo("result2")
        for _ in range(60):   # čekat na první výsledek (zmenšení fotky trvá různě dlouho); ověření v databázi trvá v stubu ještě 0,4 s
            if await page.evaluate("S.det&&S.det.items.length>0"): break
            await page.wait_for_timeout(25)
        st1 = await page.evaluate("({n:S.det.items.length,st:document.querySelector('#dSt').textContent,save:document.querySelector('#dDone').disabled})")
        t("B1 výsledek je vidět dřív, než doběhne ověření v databázi", st1["n"] == 1 and "verifying in the database" in st1["st"] and not st1["save"], st1)
        await page.wait_for_timeout(900)
        st2 = await page.evaluate("({n:S.det.items.length,src:S.det.items[0].src||'',st:document.querySelector('#dSt').textContent,busy:S.det.busy})")
        t("B1 po ověření se tiše doplní hodnoty z databáze a stav se přepíše", st2["src"] == "USDA" and "verified in the database: 1 of 1" in st2["st"] and "verifying" not in st2["st"] and not st2["busy"], st2)
        jq = JOBQ["j2"]
        t("B2 klient žádá o stav s wait=1 a since podle poslední verze", len(jq) == 2 and [x[1] for x in jq] == ["1", "1"] and [x[0] for x in jq] == ["0", "1"], [(x[0], x[1]) for x in jq])
        t("B2 klient po změně nečeká dalších 1,2 s, ale ptá se hned", len(jq) == 2 and jq[1][2] - jq[0][2] < 0.9, jq[1][2] - jq[0][2] if len(jq) > 1 else None)
        await run_photo("result3"); await page.wait_for_timeout(2000)
        n3 = len(JOBQ["j3"])
        t("B2 starší server (wait se ignoruje): klient nezačne dotazovat v rychlé smyčce", 1 <= n3 <= 3, n3)
        await page.wait_for_timeout(2600)
        t("B2 starší server: výsledek se nakonec zobrazí", len(JOBQ["j3"]) == 4 and await page.evaluate("S.det.items.length") == 1, len(JOBQ["j3"]))

        # E2: the reset time of the Gemini daily limit
        await run_photo("ratereset"); await page.wait_for_timeout(500)
        er = await page.evaluate("({vis:!document.querySelector('#dErrR').classList.contains('hidden'),tx:document.querySelector('#dErrR').textContent,eb:document.querySelector('#dErrB').textContent})")
        t("E2 u chyby limitu se ukáže čas obnovení (přeložený) a hlavní text zůstane přeložený", er["vis"] and "The Gemini daily limit resets at 09:00." in er["tx"] and "limit" in er["eb"].lower() and "Poskytovatel" not in er["eb"], er)
        await run_photo("result2"); await page.wait_for_timeout(300)
        t("E2 po úspěšné analýze je celé okno chyby (i s časem) skryté", await page.evaluate("document.querySelector('#dErr').classList.contains('hidden')"))

        # C1/C2: plate size, calibration switch and the hint in Profile
        await page.evaluate("go(2)"); await page.wait_for_timeout(400)
        await page.evaluate("(()=>{const e=document.querySelector('#sPlate');e.value='24';e.dispatchEvent(new Event('change'))})()"); await page.wait_for_timeout(400)
        t("C1 průměr talíře se uloží na server a ukáže v poli", SETPUTS and SETPUTS[-1] == {"plate": "24"} and await page.evaluate("S.set.plate") == 24 and await page.evaluate("document.querySelector('#sPlate').value") == "24", SETPUTS[-1:])
        hint0 = await page.evaluate("document.querySelector('#sCalibHint').textContent")
        t("C2 bez 10 oprav hint vysvětlí, že se korekce zatím nepoužije", "at least 10 weight corrections" in hint0 and not await page.evaluate("document.querySelector('#sCalib').checked"), hint0)
        await page.evaluate("(()=>{const e=document.querySelector('#sCalib');e.checked=true;e.dispatchEvent(new Event('change'))})()"); await page.wait_for_timeout(400)
        t("C2 přepínač korekce se uloží na server", SETPUTS[-1] == {"calib": True} and await page.evaluate("S.set.calib") is True and await page.evaluate("document.querySelector('#sCalib').checked"), SETPUTS[-1:])
        its_ = [{"name": "ctest%d" % i, "ai": 100.0, "user": 130.0} for i in range(12)]; m.add_corrections(m.CorrIn(items=its_), UID)
        await page.evaluate("loadShift()"); await page.wait_for_timeout(400)
        hint1 = await page.evaluate("document.querySelector('#sCalibHint').textContent")
        t("C2 po 10 opravách hint ukáže posun v procentech", "+30 %" in hint1 and "may be overstated" in hint1, hint1)
        ms1 = await page.evaluate("modelStatus({items:[{}],pending:0,spread:.05,estimates:[130],configured:1,failed:[],calibrated:1.25,verified:0,verifying:false})")
        ms0 = await page.evaluate("modelStatus({items:[{}],pending:0,spread:.05,estimates:[130],configured:1,failed:[],calibrated:null,verified:0,verifying:false})")
        t("C2 stavový řádek ukáže odznak jen u upraveného výsledku", "upraveno podle tvých oprav" in ms1 and "upraveno" not in ms0, (ms1, ms0))
        await page.evaluate("go(0)")

        # C4: the usual portion is pre-filled when adding a food from the database
        await page.evaluate("S.corr={ryze:{key:'ryze',name:'Rýže',n:3,ratio:1.3,grams:180},pizza:{key:'pizza',name:'Pizza',n:1,ratio:1.4,grams:300}}")
        food = "{name:'%s',grams:100,kcal_per_100g:130,protein_per_100g:2.7,carbs_per_100g:28,sugar_per_100g:0,fat_per_100g:0.3,fiber_per_100g:0.4,satfat_per_100g:0.1,salt_per_100g:0}"
        g1 = await page.evaluate("(()=>{openFood(%s,null,'USDA');return S.det.items[0].grams})()" % (food % "Rýže, vařená"))
        t("C4 při přidání z databáze se předvyplní tvoje obvyklá porce (180 g)", g1 == 180, g1)
        await page.evaluate("closeDet()")
        g2 = await page.evaluate("(()=>{openFood(%s,null,'USDA');return S.det.items[0].grams})()" % (food % "Pizza margherita"))
        t("C4 s jedinou opravou (méně než 2) se porce nepředvyplňuje", g2 == 100, g2)
        await page.evaluate("closeDet()")
        g3 = await page.evaluate("(()=>{openFood(%s,null,'USDA');return S.det.items[0].grams})()" % (food % "Jablko"))
        t("C4 u jídla bez oprav zůstane výchozí porce", g3 == 100, g3)
        await page.evaluate("closeDet()")

        # C3: drink and oil questions after an analysis
        await run_photo("result2"); await page.wait_for_timeout(1500)
        t("C3 po analýze je vidět nabídka nápoje a oleje", not await page.evaluate("document.querySelector('#dTune').classList.contains('hidden')"))
        k0 = await page.evaluate("S.tot.k")
        await page.evaluate("document.querySelector('.seg[data-tune=drink] button[data-v=beer]').click()"); await page.wait_for_timeout(200)
        it_b = await page.evaluate("S.det.items.filter(i=>i.tune==='drink').map(i=>({n:i.name,g:i.grams}))")
        k1 = await page.evaluate("S.tot.k")
        t("C3 pivo přidá položku 330 g (přeloženou) a zvýší kalorie o asi 142", len(it_b) == 1 and it_b[0]["g"] == 330 and it_b[0]["n"] == "Beer" and abs((k1 - k0) - 142) < 3 and await page.evaluate("S.det.dirty"), (it_b, k0, k1))
        await page.evaluate("document.querySelector('.seg[data-tune=drink] button[data-v=wine]').click()"); await page.wait_for_timeout(200)
        t("C3 jiný nápoj nahradí předchozí (jen jedna položka nápoje)", await page.evaluate("S.det.items.filter(i=>i.tune==='drink').length") == 1 and await page.evaluate("S.det.items.find(i=>i.tune==='drink').grams") == 150)
        await page.evaluate("document.querySelector('.seg[data-tune=drink] button[data-v=wine]').click()"); await page.wait_for_timeout(200)
        t("C3 klepnutí na vybraný nápoj ho odebere a kalorie se vrátí", await page.evaluate("S.det.items.filter(i=>i.tune==='drink').length") == 0 and abs(await page.evaluate("S.tot.k") - k0) < 0.5)
        await page.evaluate("document.querySelector('.seg[data-tune=oil] button[data-v=\"10\"]').click()"); await page.wait_for_timeout(200)
        t("C3 olej Běžně přidá 10 g (asi 88 kcal)", await page.evaluate("S.det.items.find(i=>i.tune==='oil').grams") == 10 and abs(await page.evaluate("S.tot.k") - k0 - 88.4) < 1.5, await page.evaluate("S.tot.k"))
        await page.evaluate("document.querySelector('.seg[data-tune=oil] button[data-v=\"15\"]').click()"); await page.wait_for_timeout(200)
        t("C3 olej Hodně nahradí předchozí množství (15 g, jedna položka)", await page.evaluate("S.det.items.filter(i=>i.tune==='oil').length") == 1 and await page.evaluate("S.det.items.find(i=>i.tune==='oil').grams") == 15)
        t("C3 vybrané volby jsou vidět jako zapnuté", await page.evaluate("document.querySelector('.seg[data-tune=oil] button.on').dataset.v") == "15")
        t("C3 nabídka nepřepíná stav jiných přepínačů v aplikaci (vzhled v Profilu zůstane zvolený)", await page.evaluate("document.querySelectorAll('.seg[data-key=theme] button.on').length") == 1)
        await page.evaluate("closeDet()")
        await page.evaluate("openFood(%s,null,'USDA')" % (food % "Jablko"))
        t("C3 u jídla přidaného z databáze se nabídka nezobrazuje", await page.evaluate("document.querySelector('#dTune').classList.contains('hidden')"))
        await page.evaluate("closeDet()")

        # D1: shortcut actions from the home screen icon (?a=...)
        w0 = len(WPOST); await page.evaluate("handleAction('water')"); await page.wait_for_timeout(300)
        t("D1 zkratka Voda přidá jednu sklenici", len(WPOST) == w0 + 1 and WPOST[-1]["ml"] == await page.evaluate("S.set.glass"), WPOST[-1:])
        await page.evaluate("handleAction('txt')"); await page.wait_for_timeout(200)
        t("D1 zkratka Popsat jídlo otevře panel textu", not await page.evaluate("document.querySelector('#txt').classList.contains('hidden')"))
        await page.evaluate("show('#txt',false)")
        await page.evaluate("handleAction('cam')"); await page.wait_for_timeout(200)
        t("D1 zkratka Vyfotit přepne na Přidat jídlo a zvýrazní Vyfotit (fotoaparát se bez klepnutí otevřít nesmí)", await page.evaluate("document.querySelector('#v-add').classList.contains('on') || document.querySelector('#v-add').offsetParent!==null") and await page.evaluate("document.querySelector('.bigtile[data-t=bCam]').classList.contains('hint')"))
        await page.evaluate("handleAction('kcal')"); await page.wait_for_timeout(200)
        t("D1 zkratka Rychlé kcal otevře panel", not await page.evaluate("document.querySelector('#qk').classList.contains('hidden')"))
        await page.evaluate("show('#qk',false)")
        await page.evaluate("history.replaceState(null,'','/?a=water')"); w1 = len(WPOST); await page.evaluate("runUrlAction()"); await page.wait_for_timeout(300)
        t("D1 parametr a z adresy se provede jednou a z adresy zmizí", len(WPOST) == w1 + 1 and await page.evaluate("location.search") == "", await page.evaluate("location.href"))
        await page.evaluate("history.replaceState(null,'','/?a=hack')"); w2 = len(WPOST); await page.evaluate("runUrlAction()"); await page.wait_for_timeout(200)
        t("D1 neznámá akce se ignoruje", len(WPOST) == w2 and await page.evaluate("location.search") == "")

        # D3: quick kcal entry
        await page.evaluate("show('#qk',true)"); POSTS.clear()
        await page.evaluate("document.querySelector('#qkGo').click()"); await page.wait_for_timeout(200)
        t("D3 bez kalorií se nic neuloží", not POSTS and not await page.evaluate("document.querySelector('#qk').classList.contains('hidden')"))
        await page.evaluate("(()=>{const s=(i,v)=>{const e=document.querySelector(i);e.value=v;e.dispatchEvent(new Event('input'))};s('#qkK','9999')})()")
        await page.evaluate("document.querySelector('#qkGo').click()"); await page.wait_for_timeout(200)
        t("D3 víc než 5 000 kcal se odmítne", not POSTS)
        await page.evaluate("(()=>{const s=(i,v)=>{const e=document.querySelector(i);e.value=v};s('#qkName','Müsli tyčinka');s('#qkK','180');s('#qkP','3');s('#qkC','25,5');s('#qkF','7')})()")
        await page.evaluate("document.querySelector('#qkGo').click()"); await page.wait_for_timeout(500)
        t("D3 uloží jídlo bez AI s názvem, kalorií a makry", len(POSTS) == 1 and POSTS[0]["name"] == "Müsli tyčinka" and POSTS[0]["kcal"] == 180 and POSTS[0]["protein"] == 3 and POSTS[0]["carbs"] == 25.5 and POSTS[0]["fat"] == 7 and POSTS[0]["items"] == [], POSTS[-1:])
        t("D3 po uložení se panel zavře a vyprázdní", await page.evaluate("document.querySelector('#qk').classList.contains('hidden')") and await page.evaluate("document.querySelector('#qkK').value") == "")
        await page.evaluate("show('#qk',true)"); POSTS.clear()
        await page.evaluate("document.querySelector('#qkK').value='95'; document.querySelector('#qkGo').click()"); await page.wait_for_timeout(500)
        t("D3 bez názvu se použije výchozí „Quick kcal“", len(POSTS) == 1 and POSTS[0]["name"] == "Quick kcal" and POSTS[0]["kcal"] == 95, POSTS[-1:])
        t("D3 volba je v nabídce Přidat jídlo", await page.evaluate("!!document.querySelector('#bQk') && !!document.querySelector('[data-t=bQk]')"))

        # D5: dictation (hidden without browser support)
        mic = await page.evaluate("(()=>{window.SpeechRecognition=undefined;window.webkitSpeechRecognition=undefined;initMic();return document.querySelector('#txMic').classList.contains('hidden')})()")
        t("D5 tlačítko diktování je skryté, když prohlížeč nemá rozpoznávání řeči", mic is True)
        await page.evaluate("""(()=>{window.__rec=null;window.webkitSpeechRecognition=class{constructor(){window.__rec=this}start(){this.started=true}stop(){this.onend&&this.onend()}};initMic()})()""")
        t("D5 s podporou se tlačítko ukáže", not await page.evaluate("document.querySelector('#txMic').classList.contains('hidden')"))
        await page.evaluate("show('#txt',true);document.querySelector('#tx').value='';document.querySelector('#txMic').click()")
        rl = await page.evaluate("({lang:__rec.lang,started:!!__rec.started,fin:__rec.continuous===false})")
        t("D5 diktování se spustí v jazyce aplikace", rl["started"] and rl["lang"] == "en-US" and rl["fin"], rl)
        await page.evaluate("__rec.onresult({results:[[{transcript:'two eggs'}]]});__rec.onresult({results:[[{transcript:'and toast'}]]});__rec.onend()")
        t("D5 diktovaný text se přidá do popisu jídla", await page.evaluate("document.querySelector('#tx').value") == "two eggs, and toast", await page.evaluate("document.querySelector('#tx').value"))
        await page.evaluate("show('#txt',false);document.querySelector('#tx').value=''")

        # D6: meals grouped by time of day (off by default)
        for nm_, ts_ in (("D6 snídaně", "08:15"), ("D6 oběd", "12:40"), ("D6 večeře", "19:05")):
            m.add_meal(M(name=nm_, kcal=300, protein=10, carbs=30, fat=10, sugar=2, items=[], day=TODAY.isoformat(), ts=ts_), UID)
        await page.evaluate("localStorage.removeItem('grp');go(0)"); await page.evaluate("loadDay()"); await page.wait_for_timeout(600)
        t("D6 výchozí stav: seznam jídel bez skupin", await page.evaluate("document.querySelectorAll('#meals .grp').length") == 0)
        await page.evaluate("localStorage.setItem('grp','1');renderHome()"); await page.wait_for_timeout(300)
        gh = await page.evaluate("Array.from(document.querySelectorAll('#meals .grp')).map(e=>e.textContent)")
        t("D6 se zapnutým přepínačem jsou jídla ve skupinách Breakfast, Lunch, Dinner (od nejnovější)", gh[:3] == ["Dinner", "Lunch", "Breakfast"] or (gh and "Breakfast" in gh and "Lunch" in gh and "Dinner" in gh), gh)
        await page.evaluate("go(2)"); await page.wait_for_timeout(300)
        t("D6 přepínač je v Profilu a drží hodnotu", await page.evaluate("(()=>{const e=document.querySelector('#sGroups');return !!e&&e.checked===true})()"))
        await page.evaluate("localStorage.removeItem('grp');renderHome()")

        # D4: the + button can open the camera directly (switch in Profile, off by default)
        await page.evaluate("(()=>{window.__cam=0;const c=document.querySelector('#fileCam');c.addEventListener('click',e=>{window.__cam++;e.preventDefault()},true);localStorage.removeItem('plusCam');go(0)})()")
        await page.evaluate("document.querySelector('#fab').click()")
        t("D4 ve výchozím stavu + přepne na Přidat jídlo a fotoaparát neotevře", await page.evaluate("window.__cam") == 0 and await page.evaluate("PG.i") == 1)
        await page.evaluate("localStorage.setItem('plusCam','1');go(0)"); await page.evaluate("document.querySelector('#fab').click()")
        t("D4 se zapnutým přepínačem + z Domů otevře rovnou fotoaparát", await page.evaluate("window.__cam") == 1 and await page.evaluate("PG.i") == 0)
        await page.evaluate("go(1)"); await page.evaluate("document.querySelector('#fab').click()")
        t("D4 na stránce Přidat jídlo ukáže + nabídku způsobů zápisu jako dřív", await page.evaluate("window.__cam") == 1 and not await page.evaluate("document.querySelector('#addMenu').classList.contains('hidden')"))
        await page.evaluate("show('#addMenu',false)")
        await page.evaluate("go(2)"); await page.wait_for_timeout(300)
        t("D4 přepínač v Profilu odpovídá uložené volbě", await page.evaluate("document.querySelector('#sPlusCam').checked") is True)
        await page.evaluate("(()=>{const e=document.querySelector('#sPlusCam');e.checked=false;e.dispatchEvent(new Event('change'))})()")
        t("D4 vypnutí přepínače se uloží", await page.evaluate("localStorage.getItem('plusCam')") == "0")
        await page.evaluate("go(0)")

        # B4: second provider mode in Profile
        await page.evaluate("go(2)"); await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('.seg[data-second] button[data-v=uncertain]').click()"); await page.wait_for_timeout(400)
        t("B4 volba druhého poskytovatele se uloží na server a označí v Profilu", SETPUTS[-1] == {"second": "uncertain"} and await page.evaluate("S.set.second") == "uncertain" and await page.evaluate("document.querySelector('.seg[data-second] button.on').dataset.v") == "uncertain", SETPUTS[-1:])
        await page.evaluate("document.querySelector('.seg[data-second] button[data-v=always]').click()"); await page.wait_for_timeout(300)
        await page.evaluate("go(0)")

        # D2: a photo shared into the app (the service worker leaves it in a temporary cache)
        up0 = len(UPLOADS)
        await page.evaluate("""window.__store=new Map();window.caches=window.caches||{open:async()=>({put:async(k,r)=>{__store.set(k,r)},match:async k=>__store.get(k),delete:async k=>__store.delete(k)})}""")   # testovací stránka není zabezpečený kontext, Cache API chybí
        await page.evaluate("""(async()=>{const c=await caches.open('share-tmp');await c.put('/__shared__',new Response(window.__big,{headers:{'Content-Type':'image/jpeg','X-Name':encodeURIComponent('IMG_77.jpg')}}));history.replaceState(null,'','/?share=1');await runUrlAction()})()""")
        await page.wait_for_timeout(1500)
        t("D2 sdílená fotka otevře detail a spustí analýzu", await page.evaluate("!!S.det && !!S.det.photo && S.det.photo.name") == "IMG_77.jpg" and len(UPLOADS) == up0 + 1 and await page.evaluate("location.search") == "", (len(UPLOADS), up0))
        t("D2 sdílená fotka se z dočasné cache odstraní", await page.evaluate("(async()=>!(await (await caches.open('share-tmp')).match('/__shared__')))()") is True)
        await page.evaluate("closeDet()")
        await page.evaluate("history.replaceState(null,'','/?share=1');runUrlAction()"); await page.wait_for_timeout(300)
        t("D2 bez uložené fotky se žádná analýza nespustí", len(UPLOADS) == up0 + 1 and await page.evaluate("location.search") == "", len(UPLOADS))

        # photo preview comes from the shrunk photo (the original of up to 12 Mpx is not decoded just for the preview), and it is shrunk only once
        await page.evaluate("(()=>{window.__sh=0;const o=shrink;shrink=async function(f){__sh++;return o(f)};return true})()")
        ANALYZE[0] = "ok"; up1 = len(UPLOADS)
        pv0 = await page.evaluate("(()=>{takePhoto(window.__big);return S.det.photoUrl})()")
        await page.wait_for_timeout(2500)
        pv = await page.evaluate("(async()=>{const u=S.det.photoUrl;if(!u)return null;const b=await (await fetch(u)).blob();return {size:b.size,big:window.__big.size,sh:window.__sh}})()")
        t("Náhled: detail se otevře bez originálu a ukáže zmenšenou fotku", pv0 is None and pv and pv["size"] < pv["big"] / 3, (pv0, pv))
        t("Náhled: fotka se zmenšuje jen jednou a nahraje se zmenšená", pv and pv["sh"] == 1 and len(UPLOADS) == up1 + 1 and UPLOADS[-1] < pv["big"] / 3, (pv, len(UPLOADS) - up1))
        await page.evaluate("(()=>{shrink=undefined;return true})()") if False else None
        await page.evaluate("closeDet()")

        # E6: demo without a key, key wizard, questionnaire in two steps
        await page.evaluate("S.provs=[];S.shared=false;paintDemo()")
        t("E6 bez klíče je na stránce Přidat jídlo vidět ukázka", not await page.evaluate("document.querySelector('#demoBtn').classList.contains('hidden')"))
        POSTS.clear(); await page.evaluate("document.querySelector('#demoBtn').click()"); await page.wait_for_timeout(500)
        dm = await page.evaluate("({name:document.querySelector('#dName').value||document.querySelector('#dName').textContent,k:S.tot.k,rg:document.querySelector('#dRange').textContent,btn:document.querySelector('#dDone').textContent,st:document.querySelector('#dSt').textContent})")
        t("E6 ukázka ukáže hotový výsledek s rozsahem a označením, že je to ukázka", round(dm["k"]) == 544 and "430" in dm["rg"] and "710" in dm["rg"] and "Close the demo" in dm["btn"] and "demo" in dm["st"].lower(), dm)
        await page.evaluate("document.querySelector('#dDone').click()"); await page.wait_for_timeout(800)
        t("E6 ukázka se neukládá do deníku a zavře se", not POSTS and await page.evaluate("document.querySelector('#detail').classList.contains('hidden')"), POSTS)
        await page.evaluate("S.provs=[{id:1}];paintDemo()")
        t("E6 s nastaveným klíčem se ukázka nenabízí", await page.evaluate("document.querySelector('#demoBtn').classList.contains('hidden')"))
        await page.evaluate("window.__open=[];window.open=(u)=>{__open.push(u)};show('#kw',true)")
        await page.evaluate("document.querySelector('#kwOpen').click()")
        t("E6 průvodce otevře Google AI Studio", any("aistudio.google.com" in x for x in await page.evaluate("window.__open")))
        await page.evaluate("document.querySelector('#kwKey').value='';document.querySelector('#kwGo').click()"); await page.wait_for_timeout(200)
        t("E6 průvodce bez klíče ukáže chybu a nic neukládá", await page.evaluate("document.querySelector('#kwErr').textContent.trim().length") > 0)
        await page.evaluate("""(()=>{window.__calls=[];window.__oapi=api;api=async(p,o)=>{__calls.push([p,(o&&o.method)||'GET',o&&o.body]);if(p==='/api/providers'&&o&&o.method==='POST')return {};if(p==='/api/providers')return {items:[{id:7,name:'Google Gemini'}],shared:false};if(p.endsWith('/test'))return {results:[{ok:true,model:'m',sec:1,text:'ok'}]};return __oapi(p,o)};return true})()""")
        await page.evaluate("document.querySelector('#kwKey').value='AIza-test-key';document.querySelector('#kwGo').click()"); await page.wait_for_timeout(600)
        cl = await page.evaluate("__calls"); await page.evaluate("(()=>{api=__oapi;return true})()")
        post_ = [c for c in cl if c[0] == "/api/providers" and c[1] == "POST"]
        t("E6 průvodce uloží Gemini s vloženým klíčem, otestuje ho a zavře se", len(post_) == 1 and "AIza-test-key" in post_[0][2] and "generativelanguage" in post_[0][2] and any(c[0] == "/api/providers/7/test" for c in cl) and await page.evaluate("document.querySelector('#kw').classList.contains('hidden')"), cl)
        await page.evaluate("openSurvey()"); await page.wait_for_timeout(300)
        t("E6 dotazník začíná krátkým prvním krokem (pohlaví, věk, výška)", await page.evaluate("document.querySelector('#vStep2').classList.contains('hidden')") and not await page.evaluate("document.querySelector('#vNext').classList.contains('hidden')") and await page.evaluate("document.querySelector('#vSave').classList.contains('hidden')"))
        await page.evaluate("document.querySelector('#vNext').click()"); await page.wait_for_timeout(200)
        t("E6 Další bez věku a výšky zůstane na prvním kroku a řekne proč", await page.evaluate("document.querySelector('#vStep2').classList.contains('hidden')") and (await page.inner_text("#vErr")).strip() != "")
        await page.evaluate("(()=>{const s=(i,v)=>{const e=document.querySelector(i);e.value=v;e.dispatchEvent(new Event('input'))};s('#vAge','35');s('#vH','180');return true})()"); await page.evaluate("document.querySelector('#vNext').click()"); await page.wait_for_timeout(200)
        t("E6 druhý krok ukáže váhu, aktivitu a cíl a tlačítko Uložit cíle", not await page.evaluate("document.querySelector('#vStep2').classList.contains('hidden')") and not await page.evaluate("document.querySelector('#vSave').classList.contains('hidden')") and await page.evaluate("document.querySelector('#vNext').classList.contains('hidden')"))
        await page.evaluate("document.querySelector('#vBack').click()"); await page.wait_for_timeout(100)
        t("E6 Zpět vrátí na první krok a zachová vyplněné hodnoty", await page.evaluate("document.querySelector('#vStep2').classList.contains('hidden')") and await page.evaluate("document.querySelector('#vAge').value") == "35")
        await page.evaluate("show('#survey',false)")

        # F: weekly summary (no weight)
        wk_srv = m.week(TODAY.isoformat(), UID)
        await page.evaluate("go(2)"); await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('#wkOpen').click()"); await page.wait_for_timeout(700)
        wtxt = await page.evaluate("document.querySelector('#wkBody').textContent")
        t("F týdenní souhrn se otevře z Profilu a ukáže průměr kcal a dny zapsáno", not await page.evaluate("document.querySelector('#wk').classList.contains('hidden')") and str(wk_srv["avg"]["kcal"]) in wtxt and ("%d / 7" % wk_srv["days_logged"]) in wtxt, (wk_srv["avg"], wk_srv["days_logged"], wtxt[:200]))
        t("F týdenní souhrn má sedm sloupců s dny", await page.evaluate("document.querySelectorAll('#wkBars .b').length") == 7)
        bar = await page.evaluate("""(()=>{const i=document.querySelector('#wkBars .b i'),own=getComputedStyle(i).backgroundColor;let e=i.parentElement,bg='rgba(0, 0, 0, 0)';while(e){bg=getComputedStyle(e).backgroundColor;if(!/rgba\\(0, 0, 0, 0\\)|transparent/.test(bg))break;e=e.parentElement}return {own,bg,h:i.getBoundingClientRect().height}})()""")
        t("F sloupce týdne jsou vidět: barva sloupce se liší od pozadí pod ním a mají výšku", bar["own"] != bar["bg"] and "0, 0, 0, 0" not in bar["own"] and bar["h"] >= 2, bar)
        t("F poznámka o večerech jen při aspoň 3 zapsaných dnech a podílu od 50 %", await page.evaluate("[weekNote({days_logged:4,evening_share:.6}),weekNote({days_logged:2,evening_share:.9}),weekNote({days_logged:5,evening_share:.3})]") == ["Většina kalorií přichází po 18. hodině.", "", ""])
        await page.evaluate("renderWeek({days:[],days_logged:0,avg:{kcal:0,protein:0},days_in_goal:0,evening_share:0,goal:{kcal:2000,protein:100},prev:{days_logged:0,avg:{kcal:0,protein:0}}})")
        t("F prázdný týden ukáže jen krátkou zprávu", "nothing logged" in (await page.evaluate("document.querySelector('#wkBody').textContent")).lower() or "yet" in (await page.evaluate("document.querySelector('#wkBody').textContent")).lower())
        await page.evaluate("show('#wk',false);go(0)")

        # F: what else to eat today
        sp = await page.evaluate("suggestPick([{name:'A',kcal:300,protein:30},{name:'B',kcal:900,protein:60},{name:'C',kcal:200,protein:5},{name:'D',kcal:120,protein:15},{name:'a',kcal:300,protein:30},{name:'E',kcal:30,protein:9}],400,40).map(x=>x.name)")
        t("F nápad na dnešek: vejde se do zbývajících kcal, bez duplicit a drobnosti, nejdřív nejvíc bílkovin", sp == ["D", "A", "C"], sp)
        sp2 = await page.evaluate("suggestPick([{name:'A',kcal:300,protein:30},{name:'C',kcal:380,protein:5}],400,0).map(x=>x.name)")
        t("F nápad na dnešek: když bílkoviny nezbývají, vybírá nejvýživnější, které se vejde", sp2 == ["C", "A"], sp2)
        await page.evaluate("(()=>{S.day=iso(new Date());S.set.kcal=6000;S.set.protein=300;window.SUG_CACHE=null;nowHour=()=>10;return true})()"); await page.evaluate("paintSuggest()"); await page.wait_for_timeout(400)
        t("F nápad na dnešek se před 15. hodinou nezobrazuje", await page.evaluate("document.querySelector('#sugg').classList.contains('hidden')"))
        await page.evaluate("(()=>{nowHour=()=>18;return true})()"); await page.evaluate("paintSuggest()"); await page.wait_for_timeout(600)
        n_sg = await page.evaluate("document.querySelectorAll('#suggList button').length")
        t("F nápad na dnešek se večer ukáže s nejvýš třemi jídly z oblíbených a nedávných", not await page.evaluate("document.querySelector('#sugg').classList.contains('hidden')") and 1 <= n_sg <= 3, n_sg)
        POSTS.clear(); nm_sg = await page.evaluate("document.querySelector('#suggList button b').textContent")
        await page.evaluate("document.querySelector('#suggList button').click()"); await page.wait_for_timeout(600)
        t("F klepnutí na návrh uloží jídlo dnes", len(POSTS) == 1 and POSTS[0]["name"] == nm_sg and POSTS[0]["day"] == TODAY.isoformat(), POSTS[-1:])
        await page.evaluate("(()=>{S.set.kcal=100;window.SUG_CACHE=null;return true})()"); await page.evaluate("paintSuggest()"); await page.wait_for_timeout(300)
        t("F nápad na dnešek se neukazuje, když už nezbývá aspoň 150 kcal", await page.evaluate("document.querySelector('#sugg').classList.contains('hidden')"))

        # G: photos waiting for a connection (offline queue in IndexedDB)
        await page.evaluate("(async()=>{await QDB.clear();await paintQueue();return true})()")
        t("G bez čekajících fotek se karta fronty nezobrazuje", await page.evaluate("document.querySelector('#qcard').classList.contains('hidden')"))
        up_q = len(UPLOADS)
        await page.evaluate("(()=>{Object.defineProperty(navigator,'onLine',{get:()=>false,configurable:true});return true})()")
        await page.evaluate("(async()=>{S.det=null;await takePhoto(window.__big);return true})()"); await page.wait_for_timeout(500)
        nq = await page.evaluate("(async()=>(await QDB.all()).length)()")
        t("G offline se fotka uloží do fronty, detail se neotevře a nic se nenahrává", nq == 1 and len(UPLOADS) == up_q and not await page.evaluate("!!S.det"), (nq, len(UPLOADS) - up_q))
        pl_ = await page.evaluate("[1,2,4,5,11,22].map(n=>czPhotos(n))")
        t("G česká množná čísla: 1 fotka, 2 až 4 fotky, 5 a více fotek", pl_ == ["fotka", "fotky", "fotky", "fotek", "fotek", "fotky"], pl_)
        t("G karta fronty ukáže počet čekajících fotek, ale offline bez tlačítka Analyzovat", not await page.evaluate("document.querySelector('#qcard').classList.contains('hidden')") and "1" in await page.evaluate("document.querySelector('#qcard').textContent") and await page.evaluate("document.querySelector('#qBtn').classList.contains('hidden')"))
        await page.evaluate("(()=>{delete navigator.onLine;return true})()")
        await page.evaluate("(async()=>{await paintQueue();return true})()")
        t("G online se u karty objeví tlačítko Analyzovat", not await page.evaluate("document.querySelector('#qBtn').classList.contains('hidden')"))
        prev_an = ANALYZE[0]; ANALYZE[0] = "result"
        await page.evaluate("document.querySelector('#qBtn').click()"); await page.wait_for_timeout(1800)
        t("G Analyzovat otevře detail s uloženou fotkou, spustí analýzu a vyřadí ji z fronty", await page.evaluate("!!S.det && !!S.det.photo") and len(UPLOADS) == up_q + 1 and await page.evaluate("(async()=>(await QDB.all()).length)()") == 0, (len(UPLOADS) - up_q))
        t("G po vyprázdnění fronty karta zmizí", await page.evaluate("document.querySelector('#qcard').classList.contains('hidden')"))
        await page.evaluate("closeDet()")
        ne = await page.evaluate("(()=>{const e=aiErr('offline');return [e.a[1][0],e.t]})()")
        t("G chyba spojení nabízí Uložit na později místo Popsat textem", ne[0] == "Uložit na později", ne)
        await page.evaluate("(()=>{S.det=null;openDet({id:null,ts:nowT(),photo:window.__big,photoUrl:null,items:[],name:'',mult:1});aiErr('offline').a[1][1]();return true})()"); await page.wait_for_timeout(700)
        t("G Uložit na později uloží fotku z detailu do fronty a detail zavře", await page.evaluate("(async()=>(await QDB.all()).length)()") == 1)
        await page.evaluate("(async()=>{await QDB.clear();await paintQueue();return true})()")

        # a queued photo stays until its analysis succeeds / fotka zůstane ve frontě, dokud se analýza nepovede
        NQ = "(async()=>(await QDB.all()).length)()"
        CLICK = "document.querySelector('#qBtn').click()"
        async def fill(*names):
            await page.evaluate("(async(n)=>{S.det=null;await QDB.clear();for(const x of n)await QDB.add(new File([window.__big],x,{type:'image/jpeg'}));await paintQueue();return true})", list(names))
        async def leave():
            await page.evaluate("closeDet()"); await page.wait_for_timeout(700)
        await fill("a.jpg", "b.jpg"); ANALYZE[0] = "slowfail"
        await page.evaluate(CLICK); await page.wait_for_timeout(200)
        first = await page.evaluate("S.det.photo.name")
        t("G během analýzy je fotka pořád ve frontě", await page.evaluate(NQ) == 2)
        await page.wait_for_timeout(1800)
        t("G po neúspěšné analýze fotka ve frontě zůstane", await page.evaluate(NQ) == 2 and await page.evaluate("!!S.det.err"))
        ANALYZE[0] = "nokey"
        await page.evaluate("aiErr('offline').a[1][1]()"); await page.wait_for_timeout(700)
        t("G Uložit na později u fotky z fronty nevytvoří druhou kopii", await page.evaluate(NQ) == 2, await page.evaluate(NQ))
        await leave(); ANALYZE[0] = "slowfail"
        await page.evaluate(CLICK); await page.wait_for_timeout(200)
        second = await page.evaluate("S.det.photo.name")
        t("G neúspěšná fotka neblokuje další, na řadě je ta druhá", (first, second) == ("a.jpg", "b.jpg"), (first, second))
        await leave(); await page.wait_for_timeout(1200)
        t("G zavření detailu během analýzy fotku nesmaže", await page.evaluate(NQ) == 2)
        ANALYZE[0] = "result"
        await page.evaluate(CLICK); await page.wait_for_timeout(1800)
        left = await page.evaluate("(async()=>(await QDB.all()).map(x=>x.file.name))()")
        t("G po úspěšné analýze se smaže jen analyzovaná fotka", left == ["b.jpg"], left)
        await leave(); await fill("c.jpg"); ANALYZE[0] = "slowfail"
        await page.evaluate(CLICK); await page.wait_for_timeout(1800)
        POSTS.clear()
        await page.evaluate("(async()=>{S.det.items=[{name:'Ručně',grams:100,kcal_per_100g:100,protein_per_100g:1,carbs_per_100g:1,sugar_per_100g:0,fat_per_100g:1,fiber_per_100g:0,satfat_per_100g:0,salt_per_100g:0}];renderDet();await saveDet();return true})()"); await page.wait_for_timeout(900)
        t("G po uložení jídla z fotky z fronty se fotka smaže", len(POSTS) == 1 and await page.evaluate(NQ) == 0, (len(POSTS), await page.evaluate(NQ)))
        # the trash button throws a queued photo away / koš zahodí fotku z fronty
        await leave(); await fill("d.jpg", "e.jpg"); ANALYZE[0] = "slowfail"
        HID = "document.querySelector('#dDel').classList.contains('hidden')"
        await page.evaluate(CLICK); await page.wait_for_timeout(1800)
        t("G u fotky z fronty je v detailu koš", not await page.evaluate(HID))
        if not await page.evaluate(HID):
            await page.evaluate("document.querySelector('#dDel').click()"); await page.wait_for_timeout(300)
            dl = await page.evaluate("document.querySelector('#dlg').innerText")
            t("G koš se nejdřív zeptá a mluví o fotce, ne o jídle", "photo" in dl.lower() and "meal" not in dl.lower(), dl)
            await page.evaluate("document.querySelector('#dNo').click()"); await page.wait_for_timeout(300)
            t("G po zrušení fotka zůstane", await page.evaluate(NQ) == 2 and await page.evaluate("!!S.det"))
            await page.evaluate("document.querySelector('#dDel').click()"); await page.wait_for_timeout(300)
            await page.evaluate("document.querySelector('#dOk').click()"); await page.wait_for_timeout(900)
            left = await page.evaluate("(async()=>(await QDB.all()).map(x=>x.file.name))()")
            t("G po potvrzení zmizí jen tahle fotka a detail se zavře", left == ["e.jpg"] and await page.evaluate("document.querySelector('#detail').classList.contains('hidden')"), left)
        await page.evaluate("(()=>{openDet({id:null,ts:nowT(),photo:window.__big,photoUrl:null,items:[],name:'',mult:1});return true})()"); await page.wait_for_timeout(300)
        t("G u obyčejné nové fotky koš není", await page.evaluate(HID))
        await leave()
        ANALYZE[0] = prev_an
        await page.evaluate("(async()=>{S.det=null;await QDB.clear();await paintQueue();return true})()")

        # H: own product by barcode (when the product is not in Open Food Facts)
        orig_http_ui = m.http_get; m.http_get = lambda *a, **k: b'{"status":0}'
        POSTS.clear(); PRODPUTS.clear()
        await page.evaluate("(()=>{lookupCode('8594000000011');return true})()"); await page.wait_for_timeout(600)
        t("H neznámý kód nabídne zadání hodnot z obalu", not await page.evaluate("document.querySelector('#dlg').classList.contains('hidden')") and "database" in (await page.evaluate("document.querySelector('#dT').textContent")).lower(), await page.evaluate("document.querySelector('#dT').textContent"))
        await page.evaluate("document.querySelector('#dOk').click()"); await page.wait_for_timeout(300)
        t("H po souhlasu se otevře formulář s kódem", not await page.evaluate("document.querySelector('#cp').classList.contains('hidden')") and await page.evaluate("document.querySelector('#cpCode').textContent") == "8594000000011")
        await page.evaluate("document.querySelector('#cpGo').click()"); await page.wait_for_timeout(300)
        t("H bez názvu se produkt neuloží a ukáže se důvod", not PRODPUTS and (await page.evaluate("document.querySelector('#cpErr').textContent")).strip() != "")
        await page.evaluate("(()=>{const s=(i,v)=>{document.querySelector(i).value=v};s('#cpName','Müsli tyčinka');s('#cpK','410');s('#cpP','8');s('#cpC','60,5');s('#cpF','14');s('#cpS','25');s('#cpServ','40');return true})()")
        await page.evaluate("document.querySelector('#cpGo').click()"); await page.wait_for_timeout(700)
        t("H uloží hodnoty na 100 g a otevře produkt s porcí 40 g a označením Vlastní produkt", len(PRODPUTS) == 1 and PRODPUTS[0][0] == "8594000000011" and PRODPUTS[0][1]["carbs"] == "60,5" and await page.evaluate("S.det.items[0].grams") == 40 and await page.evaluate("S.det.items[0].kcal_per_100g") == 410 and "own product" in (await page.evaluate("document.querySelector('#dNote').textContent")).lower() and await page.evaluate("document.querySelector('#cp').classList.contains('hidden')"), (PRODPUTS[-1:], await page.evaluate("document.querySelector('#dNote').textContent")))
        await page.evaluate("closeDet()"); await page.wait_for_timeout(500)
        await page.evaluate("(()=>{lookupCode('8594000000011');return true})()"); await page.wait_for_timeout(600)
        t("H podruhé se kód pozná hned, bez dotazu na zadání hodnot", await page.evaluate("document.querySelector('#dlg').classList.contains('hidden')") and await page.evaluate("S.det.items[0].name") == "Müsli tyčinka")
        await page.evaluate("closeDet()"); await page.wait_for_timeout(500)
        await page.evaluate("(()=>{show('#srch',true);const q=document.querySelector('#q');q.value='8594000000011';doSearch();return true})()"); await page.wait_for_timeout(600)
        t("H číslo kódu napsané do hledání se vyhledá jako čárový kód", await page.evaluate("S.det && S.det.items[0].name") == "Müsli tyčinka")
        await page.evaluate("closeDet()"); await page.wait_for_timeout(500)
        m.http_get = orig_http_ui

        # H2: list, edit and delete saved own products
        m.put_product("8594000000201", {"name": "Zelený jogurt", "kcal": 60, "protein": 4, "carbs": 5, "fat": 2, "serving": 150}, UID)
        n_pr = len(m.list_products(UID)["items"])
        await page.evaluate("go(2)"); await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('#plOpen').click()"); await page.wait_for_timeout(600)
        t("H2 Moje produkty v Profilu vypíše uložené produkty", not await page.evaluate("document.querySelector('#pl').classList.contains('hidden')") and await page.evaluate("document.querySelectorAll('#plBody .plEdit').length") == n_pr and n_pr >= 2, n_pr)
        PRODPUTS.clear()
        await page.evaluate("document.querySelector('#plBody .plEdit[data-code=\"8594000000201\"]').click()"); await page.wait_for_timeout(300)
        t("H2 klepnutí na produkt otevře formulář s uloženými hodnotami", not await page.evaluate("document.querySelector('#cp').classList.contains('hidden')") and await page.evaluate("document.querySelector('#cpName').value") == "Zelený jogurt" and await page.evaluate("document.querySelector('#cpK').value") == "60" and await page.evaluate("document.querySelector('#cpServ').value") == "150" and await page.evaluate("document.querySelector('#cpCode').textContent") == "8594000000201")
        await page.evaluate("document.querySelector('#cpName').value='Řecký jogurt';document.querySelector('#cpGo').click()"); await page.wait_for_timeout(700)
        t("H2 úprava se uloží, formulář se zavře, detail jídla se neotevře a seznam ukáže nový název", len(PRODPUTS) == 1 and PRODPUTS[0][1]["name"] == "Řecký jogurt" and await page.evaluate("document.querySelector('#cp').classList.contains('hidden')") and "Řecký jogurt" in await page.evaluate("document.querySelector('#plBody').textContent") and await page.evaluate("document.querySelector('#detail').classList.contains('hidden')"), PRODPUTS[-1:])
        PRODDEL.clear()
        await page.evaluate("document.querySelector('#plBody .plDel[data-code=\"8594000000201\"]').click()"); await page.wait_for_timeout(300)
        t("H2 smazání se nejdřív zeptá", not await page.evaluate("document.querySelector('#dlg').classList.contains('hidden')") and not PRODDEL)
        await page.evaluate("document.querySelector('#dOk').click()"); await page.wait_for_timeout(700)
        t("H2 po potvrzení se produkt smaže a ze seznamu zmizí", PRODDEL == ["8594000000201"] and await page.evaluate("document.querySelectorAll('#plBody .plEdit').length") == n_pr - 1)
        await page.evaluate("renderProducts([])")
        t("H2 prázdný seznam vysvětlí, jak produkt přidat", "scan" in (await page.evaluate("document.querySelector('#plBody').textContent")).lower())
        await page.evaluate("show('#pl',false);go(0)")

        ANALYZE[0] = "ok"
        ANALYZE[0] = "ok"

        # P-04: recent meals come without photos, the photo is fetched when the meal is added or opened
        m.add_meal(M(name="Nedávné s fotkou", kcal=300, protein=5, carbs=30, fat=10, thumb="data:image/jpeg;base64," + "A" * 30000, day=TODAY.isoformat(), ts="11:00"), UID)
        POSTS.clear(); RECENT_SIZES.clear()
        await page.evaluate("document.querySelector('#bFav').click()"); await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('#raSeg button[data-v=rec]').click()"); await page.wait_for_timeout(700)
        t("P-04 /api/recent je malé (%s kB) a seznam se zobrazil" % ((RECENT_SIZES[-1] // 1000) if RECENT_SIZES else "?"), RECENT_SIZES and RECENT_SIZES[-1] < 30000 and "Nedávné s fotkou" in await page.inner_text("#fl"), RECENT_SIZES)
        ROW = "[...document.querySelectorAll('#fl .sr')].find(e=>e.querySelector('.nm').textContent==='Nedávné s fotkou')"
        await page.evaluate(ROW + ".querySelector('.qa').click()"); await page.wait_for_timeout(900)
        t("P-04 při rychlém přidání ze seznamu se fotka dotáhne a uloží", POSTS and str(POSTS[-1].get("thumb")).startswith("data:image/jpeg"), str(POSTS[-1].get("thumb"))[:30] if POSTS else None)
        await page.evaluate(ROW + ".querySelector('.nm').click()"); await page.wait_for_timeout(700)
        t("P-04 při otevření ze seznamu má detail fotku", await page.evaluate("String(S.det.thumb).startsWith('data:image/jpeg')"))
        await page.evaluate("closeDet()")
        ANALYZE[0] = "ok"
        t("žádné chyby JavaScriptu na stránce", not errs, errs[:3])
        await release(); await ctx.close()

        # V-25: user text is not translated (German UI, meal named like a UI phrase)
        seed("Zrušit", TODAY)
        ctx, page, errs = await new_page(browser, lang="de")
        await page.wait_for_selector("#meals .nm"); await page.wait_for_timeout(1500)
        names = await page.eval_on_selector_all("#meals .nm", "els=>els.map(e=>e.textContent)")
        head = (await heading(page)).strip()
        t("V-25 překlad rozhraní běží (nadpis je německy)", head != "Naposledy přidáno", head)
        t("V-25 název jídla „Zrušit“ zůstal beze změny", "Zrušit" in names, names)
        await ctx.close()

        # V-27, V-28: midnight, timeout, logout, toast length (fake clock)
        start = datetime.datetime(2026, 12, 8, 22, 59, 50, tzinfo=datetime.timezone.utc)   # 23:59:50 in Prague
        ctx, page, errs = await new_page(browser, clock=start)
        today0 = await page.evaluate("S.day")
        await page.clock.fast_forward(60_000)
        await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await page.wait_for_timeout(700)
        t("V-27 po půlnoci se „dnes“ přepne na nový den", today0 == "2026-12-08" and await page.evaluate("S.day") == "2026-12-09", (today0, await page.evaluate("S.day")))
        await page.evaluate("S.day='2026-12-01'"); await page.clock.fast_forward(86_400_000)
        await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await page.wait_for_timeout(500)
        t("V-27 ručně zvolený jiný den se o půlnoci nepřepne", await page.evaluate("S.day") == "2026-12-01")
        await page.evaluate("void (window.__r=api('/api/meals?day=hang').then(()=>'ok',e=>e.message))")
        await page.clock.fast_forward(91_000); await page.wait_for_timeout(400)
        t("V-27 požadavek bez odpovědi skončí po 90 s chybou a hláškou", await page.evaluate("window.__r") == "net" and "neodpovídá" in (await page.inner_text("#toast")).lower(), await page.inner_text("#toast"))
        await page.evaluate("toast('Krátká zpráva')"); await page.clock.fast_forward(4700)
        t("V-28 krátký toast zmizí do 4,7 s", await page.evaluate("document.querySelector('#toast').classList.contains('hidden')"))
        await page.evaluate("toast('%s')" % ("Dlouhá zpráva " * 14)); await page.clock.fast_forward(5000)
        t("V-28 dlouhý toast je po 5 s ještě vidět", not await page.evaluate("document.querySelector('#toast').classList.contains('hidden')"))
        await page.clock.fast_forward(9000)
        t("V-28 dlouhý toast po 14 s zmizí", await page.evaluate("document.querySelector('#toast').classList.contains('hidden')"))
        await release()
        await page.evaluate("localStorage.setItem('svSkip','1')")
        await page.evaluate("document.querySelector('#logout').click()"); await page.wait_for_timeout(1500)
        t("V-27 odhlášení smaže token i svSkip", await page.evaluate("localStorage.getItem('token')") is None and await page.evaluate("localStorage.getItem('svSkip')") is None)
        await ctx.close()

        # V-56: "yesterday" is the calendar day also around the change of summer time
        for utc, today_, yest in ((datetime.datetime(2026, 3, 29, 22, 30, tzinfo=datetime.timezone.utc), "2026-03-30", "2026-03-29"),
                                  (datetime.datetime(2026, 10, 25, 23, 30, tzinfo=datetime.timezone.utc), "2026-10-26", "2026-10-25")):
            ctx, page, errs = await new_page(browser, clock=utc)
            await page.evaluate("document.querySelector('.dtab[data-d=\"1\"]').click()"); await page.wait_for_timeout(400)
            got = await page.evaluate("[iso(new Date()), S.day, document.querySelector('.dtab[data-d=\"1\"]').classList.contains('on')]")
            t("V-56 včera kolem změny času (%s): %s a záložka je označená" % (today_, yest), got == [today_, yest, True], got)
            await ctx.close()

        # V-57: blocked localStorage must not break the page
        ctx = await browser.new_context(viewport={"width": 390, "height": 844})
        await ctx.add_init_script("Object.defineProperty(window,'localStorage',{configurable:true,get(){throw new DOMException('denied','SecurityError')}})")
        await ctx.route("**/*", handler); pg = await ctx.new_page(); perr = []; pg.on("pageerror", lambda e: perr.append(str(e)[:100]))
        await pg.goto("http://sousto.test/"); await pg.wait_for_timeout(1500)
        t("V-57 bez dostupného úložiště stránka nespadne na výjimce", not perr, perr[:2])
        t("V-57 a ukáže přihlášení (nic se nepamatuje, ale funguje)", await pg.evaluate("typeof S!=='undefined' && !!document.querySelector('#auth') && !document.querySelector('#auth').classList.contains('hidden')"))
        await ctx.close()

        # V-58: a meal entered only as totals opens with its totals and can be saved
        PUTS.clear(); m.add_meal(M(name="Ručně V58", kcal=450, protein=20, carbs=50, fat=15, sugar=7, items=[], day=TODAY.isoformat(), ts="13:00"), UID)
        ctx, page, errs = await new_page(browser); await page.wait_for_selector("#meals .nm")
        await page.evaluate("[...document.querySelectorAll('#meals .nm')].find(e=>e.textContent==='Ručně V58').click()"); await page.wait_for_timeout(500)
        info = await page.evaluate("({n:S.det.items.length,k:S.tot.k,p:S.tot.p,c:S.tot.c,f:S.tot.f})")
        t("V-58 jídlo zadané jen součty se otevře se svými součty (450 kcal)", info["n"] == 1 and round(info["k"]) == 450 and round(info["p"]) == 20 and round(info["f"]) == 15, info)
        await page.evaluate("document.querySelector('#dDone').click()"); await page.wait_for_timeout(700)
        t("V-58 uložení beze změny zachová součty", PUTS and round(PUTS[-1]["kcal"]) == 450 and round(PUTS[-1]["protein"]) == 20, PUTS[-1:] )
        await page.evaluate("[...document.querySelectorAll('#meals .nm')].find(e=>e.textContent==='Ručně V58').click()"); await page.wait_for_timeout(500)
        await page.fill("#rows .it input[aria-label='Gramy']", "50"); await page.wait_for_timeout(200)
        await page.evaluate("document.querySelector('#dDone').click()"); await page.wait_for_timeout(700)
        t("V-58 poloviční množství uloží poloviční součty (225 kcal)", round(PUTS[-1]["kcal"]) == 225, PUTS[-1]["kcal"])
        await ctx.close()

        # P-01: service worker, offline mode and a new version (a real HTTP server on localhost, the browser works offline when the server stops answering)
        class ST: offline = False; version = "v1"; marker = "<!--REV1-->"
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if ST.offline:
                    self.close_connection = True
                    try: self.connection.close()
                    except Exception: pass
                    return
                path = self.path.split("?")[0]; ctype, body, hdr = "text/plain", b"", {}
                if path in ("/", "/index.html"):
                    ctype, hdr = "text/html; charset=utf-8", {"X-Sousto-Page": "app", "Cache-Control": "private, no-cache"}
                    body = open(os.path.join(STATIC, "index.html"), "rb").read().replace(b"</body>", ST.marker.encode() + b"</body>")
                elif path == "/sw.js": ctype, body, hdr = "application/javascript", m.sw_source(ST.version).encode(), {"Cache-Control": "no-cache"}
                elif path.startswith("/api/"): ctype, body = "application/json", b"{}"
                elif path == "/manifest.webmanifest": ctype, body = "application/manifest+json", b"{}"
                else:
                    f = os.path.join(STATIC, path.lstrip("/"))
                    if not os.path.isfile(f): self.send_response(404); self.end_headers(); return
                    body = open(f, "rb").read(); ctype = "application/json" if f.endswith(".json") else "image/png" if f.endswith(".png") else "image/svg+xml"
                self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
                for k, v in hdr.items(): self.send_header(k, v)
                self.end_headers(); self.wfile.write(body)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        swctx = await browser.new_context(service_workers="allow", viewport={"width": 390, "height": 844}); swpage = await swctx.new_page()
        await swpage.goto(base + "/"); await swpage.evaluate("navigator.serviceWorker.ready.then(()=>true)"); await swpage.reload(); await swpage.wait_for_timeout(600)
        keys = await swpage.evaluate("caches.keys()")
        t("P-01 service worker se zaregistroval a založil verzovanou cache", keys == ["sousto-v1"], keys)
        ST.offline = True
        try: await swpage.reload(); html = await swpage.content()
        except Exception as e: html = "RELOAD FAILED: %s" % str(e)[:80]
        t("P-01 bez sítě se aplikace načte z cache", "<title>Sousto</title>" in html and "REV1" in html, html[:120])
        ST.offline = False; ST.marker = "<!--REV2-->"; ST.version = "v2"
        await swpage.reload(); html = await swpage.content()
        t("P-01 po nasazení nové verze se online načte nová stránka, ne stará z cache", "REV2" in html and "REV1" not in html)
        await swpage.evaluate("navigator.serviceWorker.getRegistration().then(r=>r.update())")
        for _ in range(40):
            keys = await swpage.evaluate("caches.keys()")
            if keys == ["sousto-v2"]: break
            await swpage.wait_for_timeout(150)
        t("P-01 nový worker smazal starou cache (zůstala jen verze v2)", keys == ["sousto-v2"], keys)
        await swpage.reload(); await swpage.wait_for_timeout(400); ST.offline = True
        try: await swpage.reload(); html = await swpage.content()
        except Exception as e: html = "RELOAD FAILED: %s" % str(e)[:80]
        t("P-01 offline po aktualizaci ukáže novou verzi (REV2), ne starou", "REV2" in html and "REV1" not in html, html[:120])
        ST.offline = False; await swctx.close(); srv.shutdown()

        # v22: editing a saved recipe
        rid_ = m.create_recipe(m.RecipeIn(name="Guláš pro čtyři", portions=4, items=[{"name": "Hovězí", "grams": 800, "kcal_per_100g": 150, "protein_per_100g": 20, "carbs_per_100g": 0, "fat_per_100g": 8}]), UID)["id"]
        ctx, page, errs = await new_page(browser); RC_PUTS.clear()
        await page.evaluate("show('#favs',true);raLoad('rcp')"); await page.wait_for_timeout(500)
        t("recept UI: řádek receptu má tlačítko Upravit", await page.evaluate("!!document.querySelector('#fl .sr [data-e]')"))
        await page.evaluate("document.querySelector('#fl .sr [data-e]').click()"); await page.wait_for_timeout(500)
        t("recept UI: úprava otevře recept s jeho názvem a porcemi", await page.input_value("#dName") == "Guláš pro čtyři" and (await page.inner_text("#mVal")).strip() == "4")
        await page.fill("#dName", "Guláš pro dva"); await page.click("#mMinus"); await page.click("#mMinus"); await page.click("#dDone"); await page.wait_for_timeout(700)
        t("recept UI: uložení pošle PUT se změnami", len(RC_PUTS) == 1 and RC_PUTS[0]["name"] == "Guláš pro dva" and RC_PUTS[0]["portions"] == 2 and RC_PUTS[0]["items"][0]["grams"] == 800, RC_PUTS)
        t("recept UI: v seznamu je nový název a nevznikla kopie", (await page.evaluate("[...document.querySelectorAll('#fl .sr .nm')].map(x=>x.textContent)")) == ["Guláš pro dva"])
        await ctx.close()
        import sqlite3 as _s3
        _s3.connect("data.db").execute("delete from recipes").connection.commit()

        # v22: backup status line
        for st_, want in (({"last": None, "count": 0}, "žádná"), ({"last": time.time() - 2 * 86400, "count": 3}, "ok"), ({"last": time.time() - 12 * 86400, "count": 3}, "stará")):
            BK[0] = st_
            ctx, page, errs = await new_page(browser)
            await page.evaluate("bkLoad()"); await page.wait_for_timeout(300)
            txt = await page.evaluate("document.querySelector('#bkNote').textContent"); warn = await page.evaluate("document.querySelector('#bkNote').classList.contains('warn')")
            ok_ = ({"žádná": "zatím není žádná" in txt and warn, "ok": "Poslední záloha" in txt and not warn, "stará": "stará" in txt and warn})[want]
            t("záloha UI: stav %s" % want, ok_, (txt, warn))
            await ctx.close()

        # v23: AI presets (dots-3-note-preview retires on 31 Dec 2026)
        ctx, page, errs = await new_page(browser)
        orp = await page.evaluate("PRE.find(p=>p.n==='OpenRouter')")
        t("v23 předvolba OpenRouter neobsahuje zrušený model dots-", "dots-" not in orp["m"], orp["m"])
        t("v23 OpenRouter: model bez trénování je první a nápověda varuje před trénováním", orp["m"].split(",")[0].startswith("google/gemma") and "trénov" in orp["h"], orp)
        await ctx.close()

        # v22: list of signed-in devices
        now_ = time.time()
        SESS[:] = [dict(id="aaaaaaaaaaaa", label="Chrome · Windows", created=now_ - 5000, last_seen=now_ - 60, current=True),
                   dict(id="bbbbbbbbbbbb", label="Safari · iPhone", created=now_ - 90000, last_seen=now_ - 7200, current=False),
                   dict(id="cccccccccccc", label="Firefox · Android", created=now_ - 99000, last_seen=now_ - 86400, current=False)]
        SESS_CALLS.clear()
        ctx, page, errs = await new_page(browser)
        t("zařízení UI: v Profilu je řádek Přihlášená zařízení", await page.evaluate("!!document.querySelector('#dvBtn')"))
        await page.evaluate("document.querySelector('#dvBtn').click()"); await page.wait_for_timeout(400)
        rows = await page.evaluate("[...document.querySelectorAll('#dvList .dv')].map(r=>r.innerText)")
        t("zařízení UI: vypíše tři zařízení, toto je označené", len(rows) == 3 and "Toto zařízení" in rows[0] and "Chrome" in rows[0] and "Safari" in rows[1], rows)
        t("zařízení UI: u tohoto zařízení není tlačítko Odhlásit, u ostatních je", await page.evaluate("document.querySelectorAll('#dvList .dv')[0].querySelectorAll('button').length===0 && document.querySelectorAll('#dvList .dv')[1].querySelectorAll('button').length===1"))
        await page.evaluate("document.querySelectorAll('#dvList .dv')[1].querySelector('button').click()"); await page.wait_for_timeout(500)
        t("zařízení UI: odhlášení jednoho zařízení pošle DELETE a řádek zmizí", SESS_CALLS == [("del", "bbbbbbbbbbbb")] and await page.evaluate("document.querySelectorAll('#dvList .dv').length") == 2, SESS_CALLS)
        await page.evaluate("document.querySelector('#dvOthers').click()"); await page.wait_for_timeout(300)
        asked = await page.evaluate("!document.querySelector('#dlg').classList.contains('hidden')")
        t("zařízení UI: Odhlásit ostatní se nejdřív zeptá", asked and len(SESS_CALLS) == 1)
        if asked:
            await page.click("#dOk"); await page.wait_for_timeout(500)
            t("zařízení UI: po potvrzení zbyde jen toto zařízení", SESS_CALLS[-1] == ("others", 1) and await page.evaluate("document.querySelectorAll('#dvList .dv').length") == 1, SESS_CALLS)
        await page.keyboard.press("Escape"); await page.wait_for_timeout(500)
        t("zařízení UI: Escape panel zavře", await page.evaluate("document.querySelector('#dv').classList.contains('hidden')"))
        await ctx.close()

        # minimum age 18: the questionnaire does not set goals for younger people
        ctx, page, errs = await new_page(browser)
        await page.evaluate("openSurvey()"); await page.wait_for_timeout(300)
        await page.fill("#vAge", "16"); await page.fill("#vH", "165"); await page.click("#vNext"); await page.fill("#vW", "55"); await page.wait_for_timeout(200)
        tn = await page.inner_text("#vTeen")
        t("věk 18: do 18 let se ukáže vysvětlení a žádné cíle", "18" in tn and "kcal" not in await page.inner_text("#vOut"), tn)
        await page.click("#vSave"); await page.wait_for_timeout(300)
        t("věk 18: do 18 let se profil neuloží", await page.evaluate("!document.querySelector('#survey').classList.contains('hidden')") and (await page.inner_text("#vErr")).strip() != "")
        await page.click("#vBack"); await page.fill("#vAge", "30"); await page.click("#vNext"); await page.wait_for_timeout(200)
        t("věk 18: od 18 let se cíle spočítají", "kcal" in await page.inner_text("#vOut") and not await page.evaluate("!document.querySelector('#vTeen').classList.contains('hidden')"))
        await ctx.close()
        # audit triage: a streak longer than 90 days, no negative grams
        import datetime as _dt
        for k in range(1, 121):
            seed("Série", TODAY - _dt.timedelta(days=k))
        seed("Série", TODAY)
        ctx, page, errs = await new_page(browser); await page.wait_for_timeout(800)
        sn = await page.evaluate("document.querySelector('#streak').dataset.n")
        t("audit: série dní se nezastaví na 90", int(sn or 0) == 121, sn)
        await page.evaluate("openDet({id:null,ts:'12:00',photo:null,thumb:null,items:[{name:'Rýže',grams:100,kcal_per_100g:130,protein_per_100g:2.7,carbs_per_100g:28,sugar_per_100g:0.1,fat_per_100g:0.3,fiber_per_100g:0.4,satfat_per_100g:0.1,salt_per_100g:0}],name:'Rýže',nameEdited:true,health:0,note:'',mult:1})")
        await page.wait_for_timeout(300)
        await page.fill("#rows input[aria-label='Gramy']", "-50"); await page.wait_for_timeout(200)
        gm = await page.evaluate("S.det.items[0].grams")
        t("audit: záporné gramy se ořežou na nulu", gm >= 0, gm)
        await ctx.close()

        # audit triage: learned portions are recorded only after a successful save and use the multiplier
        OPEN = "openDet({id:null,ts:'12:00',photo:null,thumb:null,ai:[{name:'Rýže',grams:100}],items:[{name:'Rýže',grams:100,kcal_per_100g:130,protein_per_100g:2.7,carbs_per_100g:28,sugar_per_100g:0.1,fat_per_100g:0.3,fiber_per_100g:0.4,satfat_per_100g:0.1,salt_per_100g:0}],name:'Rýže',nameEdited:true,health:0,note:'',mult:1})"
        ctx, page, errs = await new_page(browser); CORR.clear()
        await page.evaluate(OPEN); await page.wait_for_timeout(300)
        await page.fill("#rows input[aria-label='Gramy']", "150")
        SAVE_FAIL[0] = True; await page.click("#dDone"); await page.wait_for_timeout(500)
        t("audit: porce se při neúspěšném uložení nenaučí", not CORR, CORR)
        SAVE_FAIL[0] = False; await page.click("#dDone"); await page.wait_for_timeout(600)
        t("audit: po úspěšném uložení se porce naučí", len(CORR) == 1 and CORR[0]["items"][0]["user"] == 150, CORR)
        await ctx.close(); CORR.clear()
        ctx, page, errs = await new_page(browser)
        await page.evaluate(OPEN); await page.wait_for_timeout(300)
        await page.click("#mPlus"); await page.click("#mPlus"); await page.click("#dDone"); await page.wait_for_timeout(600)
        t("audit: naučená porce zahrnuje násobitel", len(CORR) == 1 and CORR[0]["items"][0]["user"] == 200, CORR)
        await ctx.close(); CORR.clear()

        # V-67 (phase 3B): findings confirmed or rejected in a real browser
        from PIL import Image
        JPG = os.path.join(TMP, "t.jpg"); Image.new("RGB", (80, 60), (200, 120, 40)).save(JPG, "JPEG")
        SPY = "window.__cr=[];window.__rv=[];const _c=URL.createObjectURL,_r=URL.revokeObjectURL;URL.createObjectURL=o=>{const u=_c.call(URL,o);window.__cr.push(u);return u};URL.revokeObjectURL=u=>{window.__rv.push(u);return _r.call(URL,u)}"
        async def photo_flow(lang="cs"):
            ANALYZE[0] = "result"
            c_, p_, e_ = await new_page(browser, lang=lang)
            await p_.evaluate(SPY)
            await p_.set_input_files("#fileGal", JPG)
            await p_.wait_for_function("document.querySelector('#dName').value!==''", timeout=8000); await p_.wait_for_timeout(300)
            return c_, p_
        # v23 A1/A2: range of the estimate, order of the result screen, mini photo
        ctx, page = await photo_flow()
        rg = await page.evaluate("(()=>{const e=document.querySelector('#dRange');return e&&!e.classList.contains('hidden')?e.textContent:null})()")
        t("v23 A1 výsledek analýzy ukazuje rozsah kalorií", rg is not None and "100–170" in rg, rg)
        await page.click("#mPlus"); await page.click("#mPlus"); await page.wait_for_timeout(300)
        rg2 = await page.evaluate("document.querySelector('#dRange').textContent")
        t("v23 A1 rozsah se mění s násobitelem porce", "200–340" in rg2, rg2)
        await page.fill("#rows input[aria-label='Gramy']", "400"); await page.wait_for_timeout(300)
        t("v23 A1 po ruční úpravě gramů rozsah zmizí", await page.evaluate("document.querySelector('#dRange').classList.contains('hidden')"))
        t("v23 A2 nabídka dalších fotek je pod ingrediencemi", await page.evaluate("!!(document.querySelector('#rows').compareDocumentPosition(document.querySelector('#dMore')) & 4)"))
        t("v23 A2 kalorie jsou nad nabídkou dalších fotek", await page.evaluate("!!(document.querySelector('#dK').compareDocumentPosition(document.querySelector('#dMore')) & 4)"))
        t("v23 A2 v liště je náhled fotky", await page.evaluate("(()=>{const i=document.querySelector('#dBar #dMini');return !!i&&!i.classList.contains('hidden')&&!!i.getAttribute('src')})()"))
        await page.evaluate("document.querySelector('#dMini').click()"); await page.wait_for_timeout(900)
        y1 = await page.evaluate("SH.y"); ey = await page.evaluate("SH.ey")
        t("v23 A2 klepnutí na náhled rozbalí panel", y1 <= ey + 3, (y1, ey))
        await page.evaluate("document.querySelector('#dMini').click()"); await page.wait_for_timeout(900)
        t("v23 A2 druhé klepnutí panel sníží a ukáže fotku", await page.evaluate("SH.y") > ey + 50)
        await ctx.close()
        # v23 A3: plain wording of the status line
        ctx, page, errs = await new_page(browser)
        txt_ = lambda html: page.evaluate("(h)=>new DOMParser().parseFromString(h,'text/html').body.textContent", html)
        s1 = await txt_(await page.evaluate("modelStatus({items:[1,2,3],pending:0,spread:null,configured:1,estimates:[500],verified:1})"))
        t("v23 A3 stav bez technického žargonu", "Odhad AI" in s1 and "1 z 3" in s1 and "Zapnutý je jen" not in s1 and "1/3" not in s1, s1)
        s2 = await txt_(await page.evaluate("modelStatus({items:[1],pending:0,spread:0.05,configured:2,estimates:[480,520],verified:0})"))
        s3 = await txt_(await page.evaluate("modelStatus({items:[1],pending:0,spread:0.2,configured:2,estimates:[400,520],verified:0})"))
        s4 = await txt_(await page.evaluate("modelStatus({items:[1],pending:0,spread:0.5,configured:2,estimates:[300,520],verified:0})"))
        t("v23 A3 shoda modelů slovy", "shodují" in s2 and "částečně" in s3 and "liší" in s4 and "částečně" not in s4, (s2, s3, s4))
        await ctx.close()
        # v23 A4: carbohydrates in the main rings, sugar as a limit line
        ctx, page, errs = await new_page(browser)
        await page.evaluate("S.meals=[{id:1,name:'Těstoviny',kcal:600,protein:20,carbs:90,sugar:5,fat:10,ts:'12:00'}];renderHome()"); await page.wait_for_timeout(500)
        mc = await page.evaluate("[...document.querySelectorAll('.mc')].map(e=>e.dataset.k+':'+e.querySelector('.ml').textContent)")
        t("v23 A4 hlavní kruhy: bílkoviny, sacharidy, tuky", [x.split(':')[0] for x in mc] == ["p", "c", "f"] and "Sacharidy" in mc[1], mc)
        sl = await page.evaluate("(()=>{const e=document.querySelector('#sugLine');return e?e.textContent:null})()")
        t("v23 A4 cukry jsou řádek s limitem", sl is not None and "Cukry" in sl and "limit" in sl, sl)
        row = await page.evaluate("document.querySelector('#meals .mm').textContent")
        t("v23 A4 řádek jídla ukazuje sacharidy", "90 g" in row, row)
        await page.evaluate("S.meals=[{id:1,name:'Cukr',kcal:100,protein:0,carbs:90,sugar:999,fat:0,ts:'12:00'}];renderHome()"); await page.wait_for_timeout(300)
        t("v23 A4 překročený limit cukrů je označený", await page.evaluate("document.querySelector('#sugLine').classList.contains('bad')"))
        await page.evaluate(det()); await page.wait_for_timeout(300)
        t("v23 A4 detail: sacharidy nahoře, cukry v druhé řadě", "Sacharidy" in await page.evaluate("document.querySelector('#dM').textContent") and "Cukry" in await page.evaluate("document.querySelector('#dM2').textContent"))
        await ctx.close()
        # v23 A5/A6/A7: neutral wording, remaining calories, series switch, health score switch
        ctx, page, errs = await new_page(browser)
        await page.evaluate("S.set.kcal=2000;S.meals=[{id:1,name:'Hodně',kcal:2600,protein:1,carbs:1,sugar:1,fat:1,ts:'12:00'}];renderHome()"); await page.wait_for_timeout(300)
        ob = await page.evaluate("document.querySelector('#ob').textContent")
        t("v23 A5 u překročení neutrální slovo", "Nad cílem" in ob and "Překročeno" not in ob, ob)
        await page.evaluate("S.meals=[{id:1,name:'Málo',kcal:600,protein:1,carbs:1,sugar:1,fat:1,ts:'12:00'}];renderHome()"); await page.wait_for_timeout(900)
        await page.evaluate("document.querySelector('#remTg').click()"); await page.wait_for_timeout(900)
        rem = await page.evaluate("[document.querySelector('#rem').textContent, document.querySelector('#remLbl').textContent]")
        t("v23 A6 klepnutí na číslo ukáže, kolik zbývá", rem[0] == "1400" and "zbývá" in rem[1], rem)
        await page.evaluate("document.querySelector('#remTg').click()"); await page.wait_for_timeout(900)
        rem2 = await page.evaluate("[document.querySelector('#rem').textContent, document.querySelector('#remLbl').textContent]")
        t("v23 A6 druhé klepnutí vrátí snězeno", rem2[0] == "600" and "snězeno" in rem2[1], rem2)
        t("v23 A5 přepínač Série dní existuje a je zapnutý", await page.evaluate("(()=>{const c=document.querySelector('#sStreak');return !!c&&c.checked})()"))
        await page.evaluate("document.querySelector('#sStreak').click()"); await page.wait_for_timeout(300)
        t("v23 A5 vypnutá série zmizí z hlavní obrazovky", await page.evaluate("document.querySelector('#streak').offsetParent===null"))
        await page.evaluate(det()); await page.wait_for_timeout(300)
        t("v23 A7 Zdravost je ve výchozím stavu skrytá", await page.evaluate("document.querySelector('.hs').offsetParent===null"))
        await page.evaluate("closeDet()"); await page.wait_for_timeout(500)
        await page.evaluate("document.querySelector('#sHealth').click()"); await page.evaluate(det()); await page.wait_for_timeout(300)
        t("v23 A7 po zapnutí volby je Zdravost vidět", await page.evaluate("document.querySelector('.hs').offsetParent!==null"))
        await ctx.close()

        # F11: a slow answer to an older search must not replace the newer one
        ctx, page, errs = await new_page(browser)
        SEARCH_DELAY["aa"] = 0.9
        await page.evaluate("document.querySelector('#bSrch').click()"); await page.wait_for_timeout(200)
        await page.fill("#q", "aa"); await page.click("#qgo"); await page.fill("#q", "bb"); await page.click("#qgo"); await page.wait_for_timeout(1500)
        txt = await page.inner_text("#qr")
        t("V-67 F11 starší odpověď hledání nepřepíše novější", "res-bb" in txt and "res-aa" not in txt, txt)
        await ctx.close(); SEARCH_DELAY.clear()
        # F13: the object URL of the photo is released when the detail closes
        ctx, page = await photo_flow()
        await page.click("#dBack"); await page.wait_for_timeout(900)
        lk = await page.evaluate("window.__cr.filter(u=>!window.__rv.includes(u))")
        t("V-67 F13 po zavření detailu je každá vytvořená URL uvolněná", await page.evaluate("window.__cr.length") >= 1 and not lk, lk)
        await ctx.close()
        # F12: closing a detail with unsaved edits asks first
        ctx, page = await photo_flow()
        await page.fill("#dName", "Moje jídlo"); await page.click("#dBack"); await page.wait_for_timeout(500)
        asks = await page.evaluate("!document.querySelector('#dlg').classList.contains('hidden')")
        t("V-67 F12 zavření rozdělané úpravy se zeptá", asks)
        if asks:
            await page.click("#dNo"); await page.wait_for_timeout(400)
            t("V-67 F12 Zrušit nechá detail otevřený", not await page.evaluate("document.querySelector('#detail').classList.contains('hidden')"))
        await ctx.close()
        # F05: a repeated analysis keeps the name the user typed
        ctx, page = await photo_flow()
        await page.fill("#dName", "Moje jídlo")
        await page.evaluate("runAI('oprava')"); await page.wait_for_timeout(900)
        t("V-67 F05 opakovaná analýza nepřepíše ručně zadaný název", await page.input_value("#dName") == "Moje jídlo", await page.input_value("#dName"))
        await ctx.close(); ANALYZE[0] = "ok"
        # U02: the switches have an accessible name
        ctx, page, errs = await new_page(browser)
        t("V-67 U02 přepínače Animace a Vibrace mají přístupný název", await page.get_by_role("checkbox", name="Animace", include_hidden=True).count() == 1 and await page.get_by_role("checkbox", name="Vibrace", include_hidden=True).count() == 1)
        await ctx.close()
        # U07: a language pack that does not load is announced
        I18N_FAIL[0] = True
        ctx, page, errs = await new_page(browser, lang="en"); await page.wait_for_timeout(600)
        t("V-67 U07 nenačtený překlad se oznámí", "Translation could not be loaded" in await page.inner_text("body"))
        await ctx.close(); I18N_FAIL[0] = False
        # U10: the gate page names the "too many attempts" error in the page language
        GATE_RESP[0] = (429, {"detail": "Příliš mnoho pokusů. Zkus to za 15 minut."})
        ctx = await browser.new_context(viewport={"width": 390, "height": 844}, locale="en"); await ctx.route("**/*", handler)
        gp = await ctx.new_page(); await gp.goto("http://sousto.test/gate.html"); await gp.fill("#p", "x"); await gp.click("#go"); await gp.wait_for_timeout(400)
        t("V-67 U10 brána hlásí 429 v jazyce stránky", "many" in (await gp.inner_text("#e")).lower(), await gp.inner_text("#e"))
        await ctx.close(); GATE_RESP[0] = (200, {})

        # batch 1: editing does not send the day; export keeps the server's file name
        seed("Úprava dne", TODAY)
        ctx, page, errs = await new_page(browser)
        await page.wait_for_selector("#meals .nm")
        PUTS.clear()
        await page.evaluate("(()=>{const m=S.meals.find(x=>x.name==='Úprava dne');openDet({id:m.id,ts:m.ts,photo:null,thumb:null,items:[{name:'Rýže',grams:100,kcal_per_100g:130,protein_per_100g:2.7,carbs_per_100g:28,sugar_per_100g:0.1,fat_per_100g:0.3,fiber_per_100g:0.4,satfat_per_100g:0.1,salt_per_100g:0}],name:'Úprava dne',nameEdited:true,health:0,note:'',mult:1})})()")
        await page.wait_for_timeout(300); await page.click("#dDone"); await page.wait_for_timeout(500)
        t("dávka 1 úprava jídla neposílá den", len(PUTS) == 1 and "day" not in PUTS[0], PUTS)
        async with page.expect_download() as dl:
            await page.evaluate("document.querySelector('#export').click()")
        t("dávka 1 export se uloží pod názvem ze serveru", (await dl.value).suggested_filename == "sousto-2026-12-15.csv")
        await ctx.close()

        # V-64: turning on 2FA asks for the password and sends it
        ctx, page, errs = await new_page(browser)
        await page.evaluate("accLoad()"); await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('#tfBtn').click()"); await page.wait_for_timeout(400)
        vis = lambda sel: page.evaluate("(()=>{const e=document.querySelector(%s);return !!e&&!e.closest('.hidden')&&e.offsetParent!==null})()" % json.dumps(sel))
        t("V-64 při zapnutí 2FA je vidět pole Heslo a tlačítko Zapnout", await vis("#tfPwA") and await vis("#tfOn"))
        t("V-64 pole pro potvrzení přes Google je skryté u účtu s heslem", not await vis("#tfGBtn"))
        cd = lambda: m.totp_at(TF_SECRET[0], int(time.time() // 30))
        await page.fill("#tfCode", cd()); await page.click("#tfOn"); await page.wait_for_timeout(300)
        t("V-64 bez hesla se nic neodešle a zobrazí se výzva", not TF_ENABLE and (await page.inner_text("#tfErr")).strip() != "", await page.inner_text("#tfErr"))
        await page.fill("#tfPwA", "spatne-heslo-1"); await page.click("#tfOn"); await page.wait_for_timeout(400)
        t("V-64 špatné heslo: server odmítne, 2FA zůstane vypnuté", len(TF_ENABLE) == 1 and TF_ENABLE[0].get("password") == "spatne-heslo-1" and m.twofa_status(UID)["on"] is False and (await page.inner_text("#tfErr")).strip() != "", TF_ENABLE)
        await page.fill("#tfPwA", "Heslo-UI-1234"); await page.fill("#tfCode", cd()); await page.click("#tfOn"); await page.wait_for_timeout(500)
        t("V-64 správné heslo: 2FA se zapne a ukážou se záložní kódy", m.twofa_status(UID)["on"] is True and await vis("#tfCodes"), TF_ENABLE[-1:])
        await ctx.close()

        # overflow on a 320 px phone in every language: nothing may be wider than the screen (home, tabs, detail, dialog, language sheet)
        for lang in ("cs", "en", "sk", "de", "pl"):
            ctx, page, errs = await new_page(browser, lang=lang, width=320)
            await page.wait_for_timeout(1200 if lang != "cs" else 300)
            wide = []
            async def check(label):
                r = await page.evaluate("(()=>{const w=innerWidth;const bad=[...document.querySelectorAll('body *')].filter(e=>{const b=e.getBoundingClientRect();return b.width>0&&b.height>0&&(b.right>w+1||b.left<-1)&&!e.closest('.hidden,[inert],svg,.chart,#cal,.scroller,[data-scroll],#dBg')&&getComputedStyle(e).position!=='fixed'}).slice(0,3).map(e=>e.tagName+'.'+e.className+'#'+e.id);return [document.documentElement.scrollWidth,w,bad]})()")
                if r[0] > r[1] + 1 or r[2]: wide.append((label, r))
            await check("home")
            for i in (1, 2, 3):
                await page.evaluate("go(%d)" % i); await page.wait_for_timeout(250); await check("tab %d" % i)
            await page.evaluate("go(0)")
            await page.evaluate(det("Dlouhý název jídla pro zkoušku přetékání na úzkém displeji")); await page.wait_for_timeout(300); await check("detail")
            await page.evaluate("closeDet()")
            await page.evaluate("void dlg({title:'Velmi dlouhý nadpis dialogu pro zkoušku',text:'Dlouhý text dialogu '.repeat(12),ok:'Potvrdit',cancel:'Zrušit'})"); await page.wait_for_timeout(300); await check("dialog")
            await page.keyboard.press("Escape")
            t("přetékání 320 px (%s): bez prvků mimo obrazovku" % lang, not wide, wide[:2])
            await ctx.close()
        await browser.close()

asyncio.run(main())
print("environment / prostředí:", "REAL fastapi" if hasattr(__import__("fastapi"), "__version__") else "test STUBS (backend functions are real, FastAPI is a stub)")
print("passed", ok, "failed", fail)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fail else 0)
