"""The website in docs/: the demo and the links. Run:  python tests/test_web.py
Web v docs/: ukázka a odkazy. Spuštění:  python tests/test_web.py

docs/demo.html is generated together with docs/lite by python tools/build_lite.py. The browser part needs Playwright like
tests/test_ui.py; without it that part is skipped, unless SOUSTO_REQUIRE_UI=1.
"""
import asyncio, glob, os, re, shutil, subprocess, sys, tempfile
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
REQUIRE = os.environ.get("SOUSTO_REQUIRE_UI") == "1"
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)
def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f: return f.read()

# generated files are up to date / vygenerované soubory odpovídají zdrojům
tmp = tempfile.mkdtemp(prefix="sousto-web-")
try:
    for d in ("static", "tools", os.path.join("docs", "lite")):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(tmp, d))
    r = subprocess.run([sys.executable, os.path.join(tmp, "tools", "build_lite.py")], capture_output=True, text=True, errors="replace")
    t("build_lite.py doběhne", r.returncode == 0, r.stderr[-400:])
    for rel in (("docs", "demo.html"), ("docs", "lite", "index.html"), ("docs", "lite", "adapter.js")):
        f = os.path.join(tmp, *rel)
        same = os.path.isfile(f) and open(f, encoding="utf-8").read() == read(*rel)
        t("/".join(rel) + " odpovídá zdrojům (python tools/build_lite.py)", same)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

version = re.search(r"Verze (\d+)", read("static", "index.html"))[1]
demo = read("docs", "demo.html")
t("ukázka má verzi aplikace", re.findall(r"Verze (\d+)", demo) == [version] and re.search(r'"?v"?: ?%s\b' % version, demo), re.findall(r"Verze \d+", demo))

for lang in ("en", "sk", "de", "pl"):   # the version line is translated as a whole text
    t("překlad %s zná řádek s verzí" % lang, '"Verze %s":' % version in read("static", "i18n", lang + ".json"))
t("README ukazuje verzi aplikace", "Version %s " % version in read("README.md"))
t("changelog má záznam o verzi", "## v%s (" % version in read("docs", "CHANGELOG.md"))

# links / odkazy
pages = glob.glob(os.path.join(DOCS, "*.html")) + glob.glob(os.path.join(DOCS, "cs", "*.html")) + glob.glob(os.path.join(ROOT, "tools", "site", "*.html")) + [os.path.join(ROOT, "tools", "build_site.py")]
bad = [os.path.relpath(p, ROOT) for p in pages if "YOUR-USER" in open(p, encoding="utf-8").read()]
t("v odkazech není YOUR-USER", not bad, bad)
for p in ("index.html", os.path.join("cs", "index.html")):
    t("docs/%s vede na repozitář" % p.replace(os.sep, "/"), 'href="https://github.com/Danda-Banda/sousto"' in read("docs", p))

# the demo in a real browser / ukázka ve skutečném prohlížeči
async def browser_part(async_playwright):
    asked = []
    async def handler(route):
        path = route.request.url.split("web.test", 1)[-1].split("?")[0].lstrip("/")
        f = os.path.join(DOCS, path)
        if "web.test" in route.request.url and os.path.isfile(f): await route.fulfill(path=f)
        else: asked.append(path); await route.fulfill(status=404, body="")
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for lang, words in (("cs", ("Kuřecí salát", "Bílkoviny")), ("de", ("Kuřecí salát", "Eiweiß"))):
            ctx = await browser.new_context(viewport={"width": 390, "height": 844}, locale="cs-CZ", service_workers="block")
            await ctx.route("**/*", handler)
            page = await ctx.new_page(); errs = []; page.on("pageerror", lambda e: errs.append(str(e)[:200]))
            await page.goto("http://web.test/demo.html?lang=" + lang); await page.wait_for_timeout(1500)
            txt = await page.evaluate("document.body.innerText")
            t(lang + ": ukázka má dnešní jídla a přeložené popisky", all(w in txt for w in words), txt[:300])
            t(lang + ": ukázka nezačíná oknem o AI klíči", await page.evaluate("document.querySelector('#dlg').classList.contains('hidden')"))
            r = await page.evaluate("(async()=>{const r=await fetch('/api/meals',{method:'POST',body:'{}'});return[r.status,(await r.json()).detail]})()")
            t(lang + ": ukázka nic neukládá", r[0] == 400 and "ukázka" in r[1], r)
            t(lang + ": ukázka nemá chyby stránky", not errs, errs)
            await ctx.close()
        await browser.close()
    t("ukázce nechybí žádný soubor", not asked, asked)

try:
    from playwright.async_api import async_playwright
    asyncio.run(browser_part(async_playwright))
except ImportError as e:
    if REQUIRE: t("playwright je nainstalován", False, e)
    else: print("SKIPPED browser part / PŘESKOČENA část v prohlížeči:", e)

print("passed", ok, "failed", fail)
sys.exit(1 if fail else 0)
