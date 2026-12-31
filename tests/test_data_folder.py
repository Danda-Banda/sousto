"""The data folder SOUSTO_DATA (V-51). Run:  python tests/test_data_folder.py
Složka s daty. Spuštění:  python tests/test_data_folder.py

SOUSTO_DATA moves the database, the key and the log out of the application folder, the key is created safely even when several processes
start at once, and backup.py and reset_password.py follow the data folder.
"""
import os, sys, shutil, tempfile, subprocess, sqlite3
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)
# ---- the data folder ----
TMP = tempfile.mkdtemp(prefix="sousto-data-")
def project(path):
    os.makedirs(os.path.join(path, "tools")); shutil.copy(os.path.join(ROOT, "main.py"), path); shutil.copytree(os.path.join(ROOT, "static"), os.path.join(path, "static"))
    shutil.copy(os.path.join(ROOT, "tools", "reset_password.py"), os.path.join(path, "tools"))
    shutil.copy(os.path.join(ROOT, "tools", "backup.py"), os.path.join(path, "tools"))
def run(cmd, cwd, env_extra=None, input_text=None):
    env = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "SOUSTO_DATA")}
    env.update({"SITE_PASSWORD": "testpass-123456", "PYTHONPATH": os.pathsep.join([os.environ.get("PYTHONPATH", ""), cwd]).strip(os.pathsep)}); env.update(env_extra or {})
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", input=input_text)
try:
    app, data = os.path.join(TMP, "app"), os.path.join(TMP, "vol", "data")   # the data folder does not exist yet, like a fresh install
    project(app)
    code = ("import main as m\nm.init_db()\nm.audit('gate_fail', type('R', (), {'headers': {}, 'client': type('C', (), {'host': '203.0.113.1'})()})())\n"
            "with m.db() as c:\n    uid = c.execute(\"INSERT INTO users (name, pw, salt) VALUES ('u', 'x', 'y')\").lastrowid\n    c.execute(\"INSERT INTO providers (user_id, name, base_url, api_key, model) VALUES (?,?,?,?,?)\", (uid, 'P', 'https://x.invalid/v1', m.FERNET.encrypt(b'KEY-ABC').decode(), 'm'))\n")
    r = run([sys.executable, "-c", code], app, {"SOUSTO_DATA": data})
    t("SOUSTO_DATA: aplikace nastartuje a vytvoří chybějící složku s daty", r.returncode == 0 and os.path.isdir(data), r.stderr[-300:])
    t("SOUSTO_DATA: databáze a klíč jsou ve složce s daty", os.path.isfile(os.path.join(data, "data.db")) and os.path.isfile(os.path.join(data, ".secret_key")))
    t("SOUSTO_DATA: ve složce aplikace nevznikla žádná data", not any(os.path.exists(os.path.join(app, f)) for f in ("data.db", ".secret_key", "security.log")), os.listdir(app))
    t("SOUSTO_DATA: bezpečnostní log je ve složce s daty", os.path.isfile(os.path.join(data, "security.log")))
    t("SOUSTO_DATA: v klíči nezůstal dočasný soubor", not [f for f in os.listdir(data) if f.endswith(".tmp")], os.listdir(data))
    # the key is created once, even when many processes start together
    fresh = os.path.join(TMP, "vol2", "data"); procs = []
    for _ in range(6):
        env = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY",)}; env.update({"SOUSTO_DATA": fresh, "SITE_PASSWORD": "testpass-123456", "PYTHONPATH": os.pathsep.join([os.environ.get("PYTHONPATH", ""), app]).strip(os.pathsep)})
        procs.append(subprocess.Popen([sys.executable, "-c", "import main as m, hashlib; print(hashlib.sha256(m.SECRET.encode()).hexdigest()[:12], len(m.SECRET))"], cwd=app, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    outs = [p.communicate() for p in procs]; keys = {o[0].strip() for o in outs}
    t("S07 šest procesů najednou dostane týž klíč o plné délce", len(keys) == 1 and list(keys)[0].endswith(" 64") and all(p.returncode == 0 for p in procs), (keys, [o[1][-120:] for o in outs if o[1]]))
    # backup and reset scripts follow the data folder
    r = run([sys.executable, os.path.join(app, "tools", "backup.py")], app, {"SOUSTO_DATA": data})
    bdirs = [d for d in os.listdir(os.path.join(data, "backups"))] if os.path.isdir(os.path.join(data, "backups")) else []
    t("backup.py: s SOUSTO_DATA zálohuje databázi z /data a ukládá do /data/backups", r.returncode == 0 and len(bdirs) == 1 and os.path.isfile(os.path.join(data, "backups", bdirs[0], ".secret_key")), (r.returncode, r.stdout, r.stderr[-200:]))
    t("backup.py: záloha obsahuje klíč a dešifruje se (ověřeno nástrojem)", "decrypts" in r.stdout, r.stdout)
    t("backup.py: kořen aplikace zůstal čistý", not os.path.exists(os.path.join(app, "backups")))
    r = run([sys.executable, os.path.join(app, "tools", "reset_password.py"), "u", "--stdin"], app, {"SOUSTO_DATA": data}, "Nove-Heslo-1234\n")
    t("reset_password.py: s SOUSTO_DATA mění heslo v databázi na /data", r.returncode == 0 and "changed" in r.stdout and sqlite3.connect(os.path.join(data, "data.db")).execute("select pw_set from users where name='u'").fetchone()[0] == 1, (r.stdout, r.stderr[-200:]))
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("passed", ok, "failed", fail)
sys.exit(1 if fail else 0)
