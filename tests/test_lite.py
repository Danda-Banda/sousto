"""Sousto Lite in a real browser. Run:  python tests/test_lite.py
Sousto Lite ve skutečném prohlížeči. Spuštění:  python tests/test_lite.py

The page is the generated docs/lite (run python tools/build_lite.py after changing static/ or tools/lite_adapter.js). There is no server,
the adapter keeps data in localStorage; the AI provider is a fake answered by this file, nothing goes to the network.
Needs Playwright like tests/test_ui.py; without it exits with 0, unless SOUSTO_REQUIRE_UI=1.
"""
import asyncio, os, sys, json, tempfile, shutil
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

REQUIRE = os.environ.get("SOUSTO_REQUIRE_UI") == "1"
def skip(why):
    print(("MISSING (required) / CHYBÍ (vyžadováno): " if REQUIRE else "SKIPPED / PŘESKOČENO: ") + why)
    sys.exit(1 if REQUIRE else 0)
try:
    from playwright.async_api import async_playwright
except ImportError as e:
    skip("playwright is not installed / není nainstalován: %s" % e)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LITE = os.path.join(ROOT, "docs", "lite")
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)

AI = {"items": [{"name": "Rýže", "grams": 100, "kcal_per_100g": 130}], "health": -3, "note": ""}
FAIL = {"mode": None}   # None = the AI answers, a number = that status, "offline", "slow", "garbage"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}
async def handler(route):
    url = route.request.url
    if url.startswith("https://generativelanguage.googleapis.com/"):
        mode = FAIL["mode"]
        if mode == "offline": await route.abort(); return
        if mode == "slow": await asyncio.sleep(2.5)
        if mode == "garbage": await route.fulfill(status=200, headers=CORS, body=json.dumps({"candidates": [{"content": {"parts": [{"text": "nevím"}]}}]})); return
        if mode == "badkey": await route.fulfill(status=400, headers=CORS, body=json.dumps({"error": {"message": "API key not valid.", "details": [{"reason": "API_KEY_INVALID"}]}})); return
        if isinstance(mode, int): await route.fulfill(status=mode, headers=CORS, body="{}"); return
        await route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*", "access-control-allow-headers": "*"},
                            body=json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(AI)}]}}]})); return
    path = url.split("lite.test", 1)[-1].split("?")[0].lstrip("/") or "index.html"
    f = os.path.join(LITE, path)
    if "lite.test" in url and os.path.isfile(f): await route.fulfill(path=f)
    else: await route.fulfill(status=404, body="")

async def open_page(browser, saved=None):
    ctx = await browser.new_context(viewport={"width": 390, "height": 844}, locale="cs-CZ", service_workers="block")
    await ctx.route("**/*", handler)
    if saved is not None:   # only before the first load, a reload must see what the app saved
        await ctx.add_init_script("if(!localStorage.getItem('sousto-lite'))localStorage.setItem('sousto-lite',%s)" % json.dumps(json.dumps(saved)))
    page = await ctx.new_page(); errs = []; page.on("pageerror", lambda e: errs.append(str(e)[:200]))
    await page.goto("http://lite.test/"); await page.wait_for_timeout(1200)
    return ctx, page, errs

API = "(async([u,m,b])=>{const r=await fetch(u,{method:m,body:b?JSON.stringify(b):undefined});return{status:r.status,body:await r.json()}})"
STORED = "JSON.parse(localStorage.getItem('sousto-lite'))"
def meal(name, **extra):
    return {"day": "2026-11-01", "ts": "12:00", "name": name, "kcal": 100, "protein": 1, "carbs": 1, "fat": 1, "items": [], **extra}

async def edit_and_delete(page, label):
    meals = (await page.evaluate(STORED))["meals"]
    ids = [m.get("id") for m in meals]
    t(label + ": každé jídlo má vlastní číselné ID", all(isinstance(i, int) and i > 0 for i in ids) and len(set(ids)) == len(ids), ids)
    if not all(ids): return
    r = await page.evaluate(API, ["/api/meals/%s" % ids[0], "PUT", {"name": "Upravené"}])
    t(label + ": jídlo jde upravit", r["status"] == 200 and r["body"]["name"] == "Upravené" and r["body"]["id"] == ids[0], r)
    r = await page.evaluate(API, ["/api/meals/%s" % ids[1], "DELETE", None])
    left = [m.get("id") for m in (await page.evaluate(STORED))["meals"]]
    t(label + ": jídlo jde smazat", r["status"] == 200 and ids[1] not in left and len(left) == len(ids) - 1, (r, left))

async def main():
    tmp = tempfile.mkdtemp(prefix="sousto-lite-")
    try:
        async with async_playwright() as p:
            try: browser = await p.chromium.launch(executable_path=os.environ.get("SOUSTO_CHROMIUM") or None)
            except Exception as e: skip("Chromium cannot be started / Chromium nejde spustit: %s" % str(e)[:200])

            # restore: a server backup has no meal ids; duplicate ids in a file must not stay duplicate
            ctx, page, errs = await open_page(browser)
            backup = os.path.join(tmp, "zaloha.json")
            with open(backup, "w", encoding="utf-8") as f:
                json.dump({"meals": [meal("A"), meal("B"), meal("C", id=7), meal("D", id=7)], "water": {}, "settings": {}}, f)
            page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
            await page.set_input_files("#li", backup); await page.wait_for_timeout(1500)
            await edit_and_delete(page, "obnova ze zálohy")
            t("obnova ze zálohy: bez chyb na stránce", not errs, errs)
            await ctx.close()

            # meals already saved without ids by the old restore are repaired on start
            ctx, page, errs = await open_page(browser, {"meals": [meal("A", health=-4), meal("B"), meal("C", id=5)], "water": {}, "providers": []})
            data = await page.evaluate(STORED)
            t("uložená jídla bez ID: ID 5 zůstalo, nic se neztratilo", [m["name"] for m in data["meals"]] == ["A", "B", "C"] and data["meals"][2]["id"] == 5, data["meals"])
            t("uložené záporné skóre zdravosti se opraví na 0", data["meals"][0].get("health") == 0, data["meals"][0])
            await edit_and_delete(page, "už uložená jídla")
            await ctx.close()

            # a backup downloaded from the server has water as a list and only profile + own goals, not the resulting numbers
            profile = {"sex": "f", "age": 34, "height": 170, "weight": 65, "activity": 1.55, "goal": "maintain"}
            want = {"kcal": 1900, "protein": 104, "sugar": 54, "fat": 67, "water": 2250, "carbs": 281, "fiber": 30, "satfat": 24, "salt": 5,
                    "glass": 300, "plate": 27, "calib": True, "second": "never"}   # what the server shows for this account
            server = {"app": "sousto", "format": 1, "meals": [meal("Ze serveru")], "water": [{"day": "2026-11-01", "ml": 500}, {"day": "2026-11-02", "ml": 750}],
                      "settings": {"profile": profile, "custom": {"kcal": 1900}, "glass": 300, "plate": 27, "calib": True, "second": "never"}}
            lite = {"meals": [meal("Z Lite", id=3)], "water": {"2026-11-03": 250}, "settings": {"kcal": 2222}}
            for label, data, water, goals in (("záloha ze serveru", server, {"2026-11-01": 500, "2026-11-02": 750}, want),
                                              ("záloha z Lite", lite, {"2026-11-03": 250}, {"kcal": 2222})):
                ctx, page, errs = await open_page(browser)
                path = os.path.join(tmp, "b.json")
                with open(path, "w", encoding="utf-8") as f: json.dump(data, f)
                page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
                await page.set_input_files("#li", path); await page.wait_for_timeout(1500)
                got = {d: (await page.evaluate(API, ["/api/water?day=" + d, "GET", None]))["body"]["ml"] for d in water}
                t(label + ": voda se obnoví", got == water, got)
                st = (await page.evaluate(API, ["/api/settings", "GET", None]))["body"]
                diff = {k: (st.get(k), v) for k, v in goals.items() if st.get(k) != v}
                t(label + ": cíle a nastavení odpovídají", not diff and not errs, (diff, errs))
                await ctx.close()

            # a broken backup must not replace the diary with zero calories
            for label, bad in (("slovo místo kalorií", meal("X", kcal="abc")), ("chybí kalorie", {"day": "2026-11-01", "name": "X"}),
                               ("rozbitá surovina", meal("X", items=[{"name": "a", "grams": "abc"}])), ("nečitelný seznam surovin", meal("X", items="[{"))):
                ctx, page, errs = await open_page(browser, {"meals": [meal("Moje", id=1)], "water": {}, "providers": []})
                path = os.path.join(tmp, "bad.json")
                with open(path, "w", encoding="utf-8") as f: json.dump({"meals": [meal("Dobré"), bad], "water": {}, "settings": {}}, f)
                said = []
                async def answer(d, said=said): said.append(d.message); await d.accept()
                page.on("dialog", lambda d: asyncio.ensure_future(answer(d)))
                await page.set_input_files("#li", path); await page.wait_for_timeout(1500)
                names = [x["name"] for x in (await page.evaluate(STORED))["meals"]]
                t("rozbitá záloha (%s): deník zůstane a aplikace to řekne" % label, names == ["Moje"] and said == ["Záloha je poškozená."], (names, said))
                await ctx.close()

            # a successful analysis shows the result and no error card (photo and text)
            prov = {"meals": [], "water": {}, "providers": [{"id": 1, "name": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "api_key": "k", "model": "m", "timeout": 35}]}
            from PIL import Image
            jpg = os.path.join(tmp, "jidlo.jpg"); Image.new("RGB", (80, 60), (200, 120, 40)).save(jpg, "JPEG")
            STATE = "({err:!document.querySelector('#dErr').classList.contains('hidden'),head:document.querySelector('#dErrT').textContent,st:document.querySelector('#dSt').textContent,n:S.det.items.length})"
            for label in ("fotka", "text"):
                ctx, page, errs = await open_page(browser, prov)
                if label == "fotka": await page.set_input_files("#fileGal", jpg)
                else: await page.evaluate("document.querySelector('#tx').value='rýže';document.querySelector('#txGo').click()")
                await page.wait_for_timeout(2000)
                st = await page.evaluate(STATE)
                t("povedená analýza (%s): výsledek bez chybové karty" % label, st["n"] == 1 and not st["err"] and "Odhad AI" in st["st"] and not errs, (st, errs))
                await ctx.close()

            # water already restored in the server shape is repaired on start
            ctx, page, errs = await open_page(browser, {"meals": [], "water": [{"day": "2026-11-01", "ml": 500}], "providers": []})
            r = (await page.evaluate(API, ["/api/water?day=2026-11-01", "GET", None]))["body"]
            t("už obnovená voda ve tvaru serveru se opraví", r["ml"] == 500, r)
            await ctx.close()

            # own daily goals behave like on the server: applied, merged, limited, removable
            ctx, page, errs = await open_page(browser)
            put = lambda custom: page.evaluate(API, ["/api/settings", "PUT", {"custom": custom}])
            r = (await put({"kcal": 1800}))["body"]
            t("vlastní cíl bez dotazníku platí", r["kcal"] == 1800 and r["custom"] == {"kcal": 1800} and r["protein"] == 125, r)
            r = (await put({"protein": 9999}))["body"]
            t("další vlastní cíl nesmaže první a drží se v mezích", r["kcal"] == 1800 and r["protein"] == 500, r)
            r = (await put({"kcal": None}))["body"]
            t("smazaný vlastní cíl se vrátí na výchozí", r["kcal"] == 2000 and r["protein"] == 500, r)
            r = (await page.evaluate(API, ["/api/profile", "PUT", {"sex": "f", "age": 34, "height": 170, "weight": 65, "activity": 1.55, "goal": "maintain"}]))["body"]
            t("nové vyplnění dotazníku nechá vlastní cíle (jako server)", r["custom"] == {"protein": 500} and r["protein"] == 500 and r["kcal"] != 2000 and r["recommended"]["protein"] != 500, r)
            await page.reload(); await page.wait_for_timeout(1200)
            await page.evaluate("go(2)"); await page.wait_for_timeout(500)
            await page.evaluate("saveCustom('carbs','300')"); await page.wait_for_timeout(500)
            shown = await page.evaluate("({v:S.set.carbs,f:document.querySelector('#g_carbs').value,k:S.set.kcal})")
            t("ruční změna v Profilu se hned zobrazí", shown["v"] == 300 and shown["f"] == "300" and shown["k"] != 2000, shown)
            await page.reload(); await page.wait_for_timeout(1200)
            t("ruční změna vydrží po znovuotevření", await page.evaluate("S.set.carbs") == 300)
            await page.evaluate("go(2);document.querySelector('#goalReset').click()"); await page.wait_for_timeout(500)
            after = await page.evaluate("({v:S.set.carbs,rec:S.set.recommended.carbs,custom:S.set.custom})")
            t("návrat k doporučeným cílům funguje", after["v"] == after["rec"] == 281 and after["custom"] == {}, after)
            t("vlastní cíle: bez chyb na stránce", not errs, errs)
            await ctx.close()

            # a goal saved earlier that never took effect is applied on start
            ctx, page, errs = await open_page(browser, {"meals": [], "water": {}, "providers": [], "settings": {"kcal": 2000, "custom": {"kcal": 1700}, "profile": None}})
            r = (await page.evaluate(API, ["/api/settings", "GET", None]))["body"]
            t("už uložený vlastní cíl se po spuštění projeví", r["kcal"] == 1700, r)
            await ctx.close()

            # the health score from the AI is kept in 0 to 10
            prov = {"id": 1, "name": "fake", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "api_key": "test-key", "model": "m1", "timeout": 5}
            ctx, page, errs = await open_page(browser, {"meals": [], "water": {}, "providers": [prov]})
            for raw, want in ((-3, 0), (14, 10), (7, 7)):
                AI["health"] = raw
                job = await page.evaluate(API, ["/api/analyze_text", "POST", {"text": "rýže", "lang": "cs"}])
                res = (await page.evaluate(API, ["/api/job/" + job["body"]["job"], "GET", None]))["body"]
                t("zdravost od AI %s se uloží jako %s" % (raw, want), bool(res.get("result")) and res["result"]["health"] == want, res)
            r = await page.evaluate(API, ["/api/meals", "POST", meal("Z", health=-2)])
            t("uložení jídla: záporná zdravost se neuloží", r["body"]["health"] == 0, r)
            await ctx.close()
            # every failure gets the same heading and buttons as in the server version
            PHOTO = """(async()=>{const c=document.createElement('canvas');c.width=c.height=64;const b=await new Promise(r=>c.toBlob(r,'image/jpeg'));
              const f=new File([b],'a.jpg',{type:'image/jpeg'});openDet({id:null,ts:'12:00',photo:f,photoUrl:URL.createObjectURL(f),items:[],name:'',nameEdited:false,health:0,note:'',mult:1});void runAI('')})()"""
            CARD = "({shown:!document.querySelector('#dErr').classList.contains('hidden'),t:document.querySelector('#dErrT').textContent,b:document.querySelector('#dErrB').textContent,a:[...document.querySelectorAll('#eRetry,#eAlt')].filter(e=>!e.classList.contains('hidden')).map(e=>e.textContent)})"
            fast = dict(prov, timeout=1)
            gone, bad, lost, silent, unknown = "AI je teď nedostupná", "AI poskytovatel nefunguje", "Analýza se nespojila", "AI neodpověděla", "AI jídlo nepoznala"
            again, profile = ["Zkusit znovu", "Popsat textem"], ["Otevřít Profil", "Zkusit znovu"]
            for mode, title, body, buttons, p_ in ((429, gone, "vyčerpaný limit", again, fast), (401, bad, "Klíč AI poskytovatele", profile, fast),
                    (403, bad, "Klíč AI poskytovatele", profile, dict(fast, model="")), ("badkey", bad, "Klíč AI poskytovatele", profile, fast),
                    (404, bad, "Model nebo adresa API", profile, fast), (400, bad, "požadavek odmítl", profile, fast), (500, gone, "chybu na své straně", again, fast),
                    ("offline", lost, "Zkontroluj připojení", ["Zkusit znovu", "Uložit na později"], fast), ("slow", silent, "Zkus to znovu za chvíli", again, fast),
                    ("garbage", unknown, "Zkus to znovu", again, fast)):
                FAIL["mode"] = mode
                ctx, page, errs = await open_page(browser, {"meals": [], "water": {}, "providers": [p_]})
                await page.evaluate(PHOTO); await page.wait_for_timeout(3500 if mode == "slow" else 1200)
                c = await page.evaluate(CARD)
                t("chyba %s: nadpis, text a tlačítka" % mode, c["shown"] and c["t"] == title and body in c["b"] + "" and c["a"] == buttons and not errs, (c, errs))
                await ctx.close()
            FAIL["mode"] = None

            # without a provider the same dialog as on the server, and nothing keeps spinning
            ctx, page, errs = await open_page(browser, {"meals": [], "water": {}, "providers": []})
            await page.evaluate("document.querySelectorAll('button').forEach(b=>{if(b.textContent==='Později')b.click()})"); await page.wait_for_timeout(900)
            await page.evaluate(PHOTO); await page.wait_for_timeout(900)
            txt = await page.inner_text("body")
            t("bez poskytovatele: okno AI klíč chybí", "AI klíč chybí" in txt and "Přidat klíč" in txt, txt[-200:])
            st = await page.evaluate("({s:document.querySelector('#dSt').textContent,e:!document.querySelector('#dErr').classList.contains('hidden')})")
            t("bez poskytovatele: nezůstane kolečko ani karta „nepoznala“", st == {"s": "", "e": False}, st)
            r = await page.evaluate(API, ["/api/analyze_text", "POST", {"text": "rýže", "lang": "cs"}])
            t("bez poskytovatele: text odpoví jako server (409)", r["status"] == 409 and "AI klíč" in r["body"].get("detail", ""), r)
            await ctx.close()
            await browser.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

asyncio.run(main())
print("passed", ok, "failed", fail)
sys.exit(1 if fail else 0)
