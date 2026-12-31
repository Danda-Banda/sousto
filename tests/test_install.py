"""Installation and start checks (phase 4). Run:  python tests/test_install.py
Kontroly instalace a startu (fáze 4). Spuštění:  python tests/test_install.py

- the access password policy (12+ characters, no placeholder) is the same in main.py and tools/check_env.py, and the server refuses to start
  with a bad one (lifespan), unless SOUSTO_ALLOW_WEAK_PASSWORD=1;
- tools/check_env.py as a program: missing .env, placeholder, short password, good password, the stricter --for-service;
- the gate page comes from static/gate.html only (GATE_HTML is gone) and a missing file is a clear error 500;
- PowerShell scripts cannot be run here, so they get static checks: UTF-8 BOM (Windows PowerShell 5.1 reads a file without BOM as ANSI and
  garbles the Czech text), they call check_env.py, the installer checks exit codes and does not reach Tailscale before the server answers,
  no script assigns the read-only variable $pid.
"""
import os, sys, re, shutil, tempfile, subprocess, asyncio, importlib.util, io, contextlib
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)

TMP = tempfile.mkdtemp(prefix="sousto-install-")
shutil.copy(os.path.join(ROOT, "main.py"), TMP); shutil.copytree(os.path.join(ROOT, "static"), os.path.join(TMP, "static"))
os.chdir(TMP); sys.path.insert(0, TMP)
os.environ.update(SITE_PASSWORD="testpass-123", REGISTRATION="open", SHARED_AI="0"); os.environ.pop("SECRET_KEY", None); os.environ.pop("SOUSTO_ALLOW_WEAK_PASSWORD", None)
import main as m
m.init_db()
spec = importlib.util.spec_from_file_location("check_env", os.path.join(ROOT, "tools", "check_env.py"))
ce = importlib.util.module_from_spec(spec); spec.loader.exec_module(ce)

# ---- one password policy ----
table = ["", "change-me", "CHANGE-ME", "  changeme  ", "password", "heslo", "short", "x" * 11, "x" * 12, "dobre-heslo-16-znaku", "Zlé-heslo-ěščř", "123456789012"]
t("heslo: pravidla v main.py a tools/check_env.py se shodují", all((m.password_problem(p) is None) == (ce.password_problem(p) is None) for p in table), [(p, m.password_problem(p), ce.password_problem(p)) for p in table if (m.password_problem(p) is None) != (ce.password_problem(p) is None)])
t("heslo: zástupné texty a krátká hesla se odmítnou", all(m.password_problem(p) for p in ("change-me", "CHANGE-ME", "  changeme  ", "password", "short", "x" * 11)))
t("heslo: 12 znaků, dlouhé a s diakritikou projdou", all(m.password_problem(p) is None for p in ("x" * 12, "dobre-heslo-16-znaku", "Zlé-heslo-ěščř")))
t("heslo: prázdné se tu neřeší (bez brány, jen lokálně)", m.password_problem("") is None)
t("heslo: text chyby nikdy nevypíše heslo", "dobre" not in (m.password_problem("short") or "") and "tajne-kratke" not in (m.password_problem("tajne-kratke") or ""))

# ---- the server refuses to start ----
async def run_lifespan():
    async with m.lifespan(m.app): pass
def start(pw, allow=False):
    m.SITE_PASSWORD = pw
    if allow: os.environ["SOUSTO_ALLOW_WEAK_PASSWORD"] = "1"
    else: os.environ.pop("SOUSTO_ALLOW_WEAK_PASSWORD", None)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf): asyncio.run(run_lifespan())
        return None, buf.getvalue()
    except RuntimeError as e: return e, buf.getvalue()
err, out = start("change-me")
t("start: se zástupným heslem server odmítne nastartovat", err is not None and "CHYBA" in out, (err, out))
err, out = start("kratke")
t("start: s krátkým heslem server odmítne nastartovat", err is not None, (err, out))
err, out = start("kratke", allow=True)
t("start: SOUSTO_ALLOW_WEAK_PASSWORD=1 start povolí (jen na zkoušku)", err is None, (err, out))
err, out = start("dobre-heslo-16-znaku")
t("start: dobré heslo projde a vypíše jen délku", err is None and "20 znaku" in out and "dobre-heslo" not in out, (err, out))
err, out = start("")
t("start: prázdné heslo jen varuje (bez brány)", err is None and "VAROVANI" in out, (err, out))
m.SITE_PASSWORD = "testpass-123"; os.environ.pop("SOUSTO_ALLOW_WEAK_PASSWORD", None)

# ---- gate page only from the file ----
t("GATE_HTML už v main.py není", not hasattr(m, "GATE_HTML"))
class Req:
    def __init__(s): s.headers = {}; s.cookies = {}; s.client = type("C", (), {"host": "203.0.113.9"})(); s.url = type("U", (), {"scheme": "https", "path": "/"})()
status_of = lambda r: getattr(r, "status_code", None) or getattr(r, "k", {}).get("status_code")
r = m.index(Req())
body0 = r.body.decode("utf-8") if hasattr(r, "body") else r.a[0].decode("utf-8")
hdr0 = r.headers if hasattr(r, "headers") else r.k.get("headers", {})
t("bez brány se vrací stránka brány z gate.html s hlavičkou X-Sousto-Page: gate", status_of(r) in (None, 200) and 'id="go"' in body0 and dict(hdr0).get("X-Sousto-Page", dict(hdr0).get("x-sousto-page")) == "gate", (status_of(r), dict(hdr0)))
os.rename(os.path.join(TMP, "static", "gate.html"), os.path.join(TMP, "static", "gate.html.bak"))
r = m.index(Req())
text = r.body.decode("utf-8") if hasattr(r, "body") else r.a[0]   # real Response / test stub
t("chybějící gate.html je srozumitelná chyba 500 se jménem souboru", status_of(r) == 500 and "static/gate.html" in text, (status_of(r), text[:120]))
os.rename(os.path.join(TMP, "static", "gate.html.bak"), os.path.join(TMP, "static", "gate.html"))

# ---- check_env as a program ----
def run_check(env_text, *flags, name=".env"):
    d = tempfile.mkdtemp(prefix="envcheck-", dir=TMP); p = os.path.join(d, name)
    if env_text is not None: open(p, "w", encoding="utf-8").write(env_text)
    env = {k: v for k, v in os.environ.items() if k not in ("SITE_PASSWORD", "SECRET_KEY")}
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "check_env.py"), "--env", p, "--no-packages", *flags], capture_output=True, text=True, encoding="utf-8", env=env)
    return r.returncode, r.stdout
rc, out = run_check(None); t("check_env: chybí .env → 1 a návod", rc == 1 and "neexistuje" in out, out)
rc, out = run_check("SITE_PASSWORD=change-me\n"); t("check_env: zástupné heslo → 1", rc == 1 and "zástupný" in out, out)
rc, out = run_check("SITE_PASSWORD=krátké\n"); t("check_env: krátké heslo → 1 a uvede délku", rc == 1 and "6 znaků" in out, out)
rc, out = run_check("SITE_PASSWORD=\n"); t("check_env: prázdné heslo → 1", rc == 1, out)
rc, out = run_check("SITE_PASSWORD=\n", "--allow-empty"); t("check_env: prázdné heslo s --allow-empty → 0", rc == 0, out)
rc, out = run_check('SITE_PASSWORD="dobre-heslo-16-znaku"\nREGISTRATION=closed\n'); t("check_env: dobré heslo (v uvozovkách) → 0 a vypíše jen délku", rc == 0 and "20 znaků" in out and "dobre-heslo" not in out and "WARN" not in out, out)
rc, out = run_check("SITE_PASSWORD=dobre-heslo-16-znaku\n"); t("check_env: REGISTRATION=open jen varuje", rc == 0 and "WARN" in out, out)
rc, out = run_check("SITE_PASSWORD=dobre-heslo-16-znaku\nSECRET_KEY=kratky\n"); t("check_env: krátký SECRET_KEY jen varuje", rc == 0 and "SECRET_KEY" in out, out)
open(os.path.join(TMP, "bom.env"), "w", encoding="utf-8-sig").write("SITE_PASSWORD=dobre-heslo-16-znaku\n")
rc, out = run_check("\ufeffSITE_PASSWORD=dobre-heslo-16-znaku\n"); t("check_env: .env uložený s BOM (Poznámkový blok) se přečte", rc == 0 and "20 znaků" in out, out)

# ---- PowerShell scripts: static checks (they cannot be run here) ----
ps1 = [os.path.join(ROOT, "start.ps1"), os.path.join(ROOT, "tools", "install-windows.ps1"), os.path.join(ROOT, "tools", "sousto-ctl.ps1")]
for f in ps1:
    raw = open(f, "rb").read(); name = os.path.basename(f); text = raw.decode("utf-8-sig")
    t("%s: UTF-8 s BOM (Windows PowerShell 5.1 jinak zkomolí diakritiku)" % name, raw.startswith(b"\xef\xbb\xbf"))
    t("%s: nepřiřazuje do vyhrazené proměnné $pid" % name, not re.search(r"\$pid\s*=", text, re.I) and not re.search(r"param\([^)]*\$pid", text, re.I))
start, inst, ctl = (open(f, encoding="utf-8-sig").read() for f in ps1)
t("start.ps1 volá check_env.py a kontroluje návratový kód", "check_env.py" in start and "$LASTEXITCODE" in start and start.index("check_env.py") < start.index("uvicorn main:app"))
t("start.ps1 zjistí obsazený port dřív než spustí server", "Get-NetTCPConnection" in start and start.index("Get-NetTCPConnection") < start.index("uvicorn main:app"))
t("instalátor: kontroluje Python 3.12+, Microsoft Store a návratové kódy", "sys.version_info >= (3, 12)" in inst and "WindowsApps" in inst and "function Run" in inst and inst.count("$LASTEXITCODE") >= 4)
t("instalátor: venv a pip jdou přes Run (kontrola návratového kódu)", "Run $cmd.Source @('-m', 'venv', '.venv')" in inst and "Run $py @('-m', 'pip', 'install'" in inst)
t("instalátor: check_env --for-service běží před registrací úloh", "--for-service" in inst and inst.index("--for-service") < inst.index("Register-ScheduledTask"))
t("instalátor: Tailscale a powercfg až po odpovědi serveru", inst.index("if (-not $up)") < inst.index("& tailscale serve") and inst.index("if (-not $up)") < inst.index("powercfg /change"))
t("instalátor: špatný server = Fail, ne pokračování", re.search(r"if \(-not \$up\) \{\s*Fail", inst) is not None)
t("sousto-ctl: má status, diag, start, stop, restart", all(x in ctl for x in ("'status'", "'diag'", "'start'", "'stop'", "'restart'")))
t("sousto-ctl: zastavuje jen proces uvicorn main:app, cizí program ne", "-match 'uvicorn'" in ctl and "-match 'main:app'" in ctl and "I will not stop it" in ctl)
t("sousto-ctl: nevypisuje heslo (jen volá check_env)", "SITE_PASSWORD" not in ctl)
t(".env.example nemá zástupné heslo", not re.search(r"^SITE_PASSWORD=\S", open(os.path.join(ROOT, ".env.example"), encoding="utf-8").read(), re.M))
t(".env.example popisuje ALLOW_PRIVATE_PROVIDERS s varováním", "ALLOW_PRIVATE_PROVIDERS=0" in open(os.path.join(ROOT, ".env.example"), encoding="utf-8").read() and "WARNING" in open(os.path.join(ROOT, ".env.example"), encoding="utf-8").read())

# ---- the advice for a forgotten password points to the real script ----
import glob, json
page = open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8").read()
texts = {"index.html": page}
for f in glob.glob(os.path.join(ROOT, "static", "i18n", "*.json")):
    d = json.load(open(f, encoding="utf-8"))["dict"]
    hits = {k: v for k, v in d.items() if "reset_password" in k}
    t("%s: překlad má stejný klíč jako text v aplikaci" % os.path.basename(f), hits and all('"%s"' % k in page for k in hits), list(hits)[:1])
    texts[os.path.basename(f)] = " | ".join(list(hits) + list(hits.values()))
for name, text in texts.items():
    cmds = re.findall(r"python (\S*reset_password\.py)((?: [^\s\"|]+)*)", text)
    t("%s: rada k heslu vede na tools/reset_password.py" % name, cmds and all(c == "tools/reset_password.py" and os.path.isfile(os.path.join(ROOT, c)) for c, _ in cmds), cmds)
    t("%s: rada k heslu nepíše heslo do příkazu" % name, all(len(a.split()) == 1 for _, a in cmds), cmds)

print("passed", ok, "failed", fail)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fail else 0)
