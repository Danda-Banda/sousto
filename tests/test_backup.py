"""Backup and restore test (V-31). Run:  python tests/test_backup.py
Test zálohy a obnovy. Spuštění:  python tests/test_backup.py

Builds an isolated copy of the project, stores an encrypted AI key, makes a backup with tools/backup.py, "restores" it into another
empty folder and checks that the app there decrypts the key again. Two cases: the key in the file .secret_key and the key in .env.
Also: a missing key is reported (exit 3) and nothing old is deleted, a damaged database is reported (exit 2), --verify works,
only the newest 14 backups are kept.
Vytvoří izolovanou kopii projektu, uloží šifrovaný AI klíč, udělá zálohu, obnoví ji do jiné prázdné složky a ověří dešifrování.
"""
import os, sys, shutil, tempfile, subprocess, sqlite3, base64, hashlib, re
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)

def project(path, secret_env=None, env_only=None):
    """New project folder with the app, an initialised database and one encrypted AI key."""
    os.makedirs(path); os.makedirs(os.path.join(path, "tools"))
    shutil.copy(os.path.join(ROOT, "main.py"), path)
    shutil.copytree(os.path.join(ROOT, "static"), os.path.join(path, "static"))
    shutil.copy(os.path.join(ROOT, "tools", "backup.py"), os.path.join(path, "tools")); shutil.copy(os.path.join(ROOT, "tools", "reset_password.py"), os.path.join(path, "tools"))
    if secret_env:
        open(os.path.join(path, ".env"), "w", encoding="utf-8").write("SITE_PASSWORD=testpass-123456\nSECRET_KEY=%s\n" % secret_env)
    code = ("import main as m, sqlite3\nm.init_db()\n"
            "with m.db() as c:\n"
            "    uid = c.execute(\"INSERT INTO users (name, pw, salt) VALUES ('u', 'x', 'y')\").lastrowid\n"
            "    c.execute(\"INSERT INTO providers (user_id, name, base_url, api_key, model) VALUES (?,?,?,?,?)\", (uid, 'P', 'https://x.invalid/v1', m.FERNET.encrypt(b'SECRET-KEY-ABC').decode(), 'm'))\n")
    r = run([sys.executable, "-c", code], path, {"SECRET_KEY": env_only} if env_only else None)
    assert r.returncode == 0, r.stderr

def run(cmd, cwd, env_extra=None, drop=("SECRET_KEY",), input_text=None):
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update({"SITE_PASSWORD": "testpass-123456", "PYTHONPATH": os.pathsep.join([os.environ.get("PYTHONPATH", ""), cwd]).strip(os.pathsep)})
    env.update(env_extra or {})
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", input=input_text)

def decrypt_in(folder):
    code = ("import main as m, sqlite3\nrow = sqlite3.connect('data.db').execute('SELECT api_key FROM providers').fetchone()\nprint(m.decrypt(row[0]))")
    r = run([sys.executable, "-c", code], folder)
    return r.stdout.strip(), r.stderr[-300:]

def restore(backup, dest):
    os.makedirs(dest)
    shutil.copy(os.path.join(ROOT, "main.py"), dest); shutil.copytree(os.path.join(ROOT, "static"), os.path.join(dest, "static"))
    for f in os.listdir(backup): shutil.copy(os.path.join(backup, f), os.path.join(dest, f))

TMP = tempfile.mkdtemp(prefix="sousto-backup-")
try:
    for label, secret in (("klíč v souboru .secret_key", None), ("klíč v .env (SECRET_KEY)", "env-key-" + "x" * 40)):
        base = os.path.join(TMP, "a" if secret is None else "b")
        proj = os.path.join(base, "proj"); os.makedirs(base)
        project(proj, secret)
        r = run([sys.executable, os.path.join(proj, "tools", "backup.py"), os.path.join(base, "bk")], proj)
        t("záloha (%s): návratový kód 0" % label, r.returncode == 0, r.stdout + r.stderr)
        dirs = [d for d in os.listdir(os.path.join(base, "bk")) if d.startswith("sousto-")] if os.path.isdir(os.path.join(base, "bk")) else []
        t("záloha (%s): vznikla jedna složka bez dočasných" % label, len(dirs) == 1 and not dirs[0].endswith(".tmp"), dirs)
        bk = os.path.join(base, "bk", dirs[0]) if dirs else base
        files = sorted(os.listdir(bk)) if dirs else []
        t("záloha (%s): data.db je jediný soubor databáze (bez -wal)" % label, "data.db" in files and not any(f.endswith("-wal") for f in files), files)
        t("záloha (%s): obsahuje klíč" % label, (".env" in files) if secret else (".secret_key" in files), files)
        v = run([sys.executable, os.path.join(proj, "tools", "backup.py"), "--verify", bk], proj)
        t("--verify (%s): OK" % label, v.returncode == 0 and v.stdout.startswith("OK"), v.stdout + v.stderr)
        dest = os.path.join(base, "restored"); restore(bk, dest)
        plain, err = decrypt_in(dest)
        t("obnova (%s): AI klíč se v obnovené instanci dešifruje" % label, plain == "SECRET-KEY-ABC", (plain, err))

    # SECRET_KEY only in the environment (Docker, service settings): the backup works and says that the key is not in it
    base = os.path.join(TMP, "envonly"); proj = os.path.join(base, "proj"); os.makedirs(base); key = "only-env-" + "z" * 40
    project(proj, env_only=key)
    bkp = [sys.executable, os.path.join(proj, "tools", "backup.py"), os.path.join(base, "bk")]
    r = run(bkp, proj, {"SECRET_KEY": key})
    made = [d for d in os.listdir(os.path.join(base, "bk")) if re.fullmatch(r"sousto-\d{4}-\d{2}-\d{2}", d)]
    t("klíč jen v prostředí: záloha se udělá", r.returncode == 0 and len(made) == 1, (r.returncode, r.stdout, r.stderr[-200:]))
    t("klíč jen v prostředí: varuje, že klíč v záloze není", "WARNING" in r.stdout, r.stdout)
    if made:
        bk = os.path.join(base, "bk", made[0])
        t("klíč jen v prostředí: klíč se do zálohy nezapíše", not any(key in open(os.path.join(bk, f), "rb").read().decode("latin-1") for f in os.listdir(bk)))
        v = run(bkp[:2] + ["--verify", bk], proj)
        t("klíč jen v prostředí: --verify bez klíče hlásí, že chybí", v.returncode == 3 and "KEY MISSING" in v.stdout, (v.returncode, v.stdout))
        v = run(bkp[:2] + ["--verify", bk], proj, {"SECRET_KEY": key})
        t("klíč jen v prostředí: --verify s klíčem projde", v.returncode == 0, (v.returncode, v.stdout))
    r = run(bkp, proj, {"SECRET_KEY": "jiny-" + "q" * 40})
    t("klíč jen v prostředí: špatný klíč se pozná", r.returncode == 3 and "KEY MISMATCH" in r.stdout, (r.returncode, r.stdout))

    # missing key: exit 3, old backups stay
    base = os.path.join(TMP, "c"); proj = os.path.join(base, "proj"); os.makedirs(base); project(proj)
    old_dirs = [os.path.join(base, "bk", "sousto-2020-01-%02d" % d) for d in range(1, 16)]
    for d in old_dirs: os.makedirs(d); open(os.path.join(d, "data.db"), "w").write("x")
    foreign = [os.path.join(base, "bk", n) for n in ("sousto-poznamky", "sousto-backup-old", "sousto-2020-01-01-kopie")]
    for d in foreign: os.makedirs(d); open(os.path.join(d, "dulezite.txt"), "w").write("nemazat")
    os.remove(os.path.join(proj, ".secret_key"))
    r = run([sys.executable, os.path.join(proj, "tools", "backup.py"), os.path.join(base, "bk")], proj)
    t("chybějící klíč: návratový kód 3 a hláška KEY MISSING", r.returncode == 3 and "KEY MISSING" in r.stdout, (r.returncode, r.stdout))
    t("chybějící klíč: staré zálohy zůstaly všechny", all(os.path.isdir(d) for d in old_dirs))
    # wrong key
    open(os.path.join(proj, ".secret_key"), "w").write("jiny-klic-" + "y" * 40)
    r = run([sys.executable, os.path.join(proj, "tools", "backup.py"), os.path.join(base, "bk")], proj)
    t("špatný klíč: návratový kód 3 a hláška KEY MISMATCH", r.returncode == 3 and "KEY MISMATCH" in r.stdout, (r.returncode, r.stdout))
    # right key again: retention keeps 14
    shutil.copy(os.path.join(TMP, "a", "proj", ".secret_key"), os.path.join(proj, ".secret_key"))
    sec_a = open(os.path.join(TMP, "a", "proj", ".secret_key")).read().strip()
    # data in proj were encrypted with its own original key, which we removed: rebuild the project with the matching key
    shutil.rmtree(proj); project(proj)
    r = run([sys.executable, os.path.join(proj, "tools", "backup.py"), os.path.join(base, "bk")], proj)
    kept = sorted(d for d in os.listdir(os.path.join(base, "bk")) if re.fullmatch(r"sousto-\d{4}-\d{2}-\d{2}", d))
    t("uchování: nejvýše 14 záloh, nejnovější zůstává", r.returncode == 0 and len(kept) == 14 and kept[-1].startswith("sousto-20") and kept[-1] > "sousto-2021", (r.returncode, len(kept), r.stdout))
    t("V-59 uchování: cizí složky sousto-* se nesmažou", all(os.path.isfile(os.path.join(d, "dulezite.txt")) for d in foreign), [d for d in foreign if not os.path.isdir(d)])
    t("uchování: nezůstaly dočasné složky", not any(d.endswith(".tmp") for d in os.listdir(os.path.join(base, "bk"))))

    # damaged database: exit 2
    base = os.path.join(TMP, "d"); proj = os.path.join(base, "proj"); os.makedirs(base); project(proj)
    data = bytearray(open(os.path.join(proj, "data.db"), "rb").read()); 
    data[100:400] = b"\xff" * 300   # the schema page header and its first cells
    open(os.path.join(proj, "data.db"), "wb").write(bytes(data))
    for ext in ("-wal", "-shm"):
        try: os.remove(os.path.join(proj, "data.db" + ext))
        except OSError: pass
    r = run([sys.executable, os.path.join(proj, "tools", "backup.py"), os.path.join(base, "bk")], proj)
    t("poškozená databáze: návratový kód 2 a žádná záloha", r.returncode == 2 and not os.path.isdir(os.path.join(base, "bk", "sousto-" + __import__("datetime").date.today().isoformat())), (r.returncode, r.stdout, r.stderr[-200:]))

    # V-60: reset_password asks for the password instead of taking it on the command line
    base = os.path.join(TMP, "g"); proj = os.path.join(base, "proj"); os.makedirs(base); project(proj)
    rp = [sys.executable, os.path.join(proj, "tools", "reset_password.py")]
    r = run(rp + ["u", "--stdin"], proj, input_text="Nove-Heslo-1234\n")
    row = sqlite3.connect(os.path.join(proj, "data.db")).execute("select pw, salt, iters, pw_set from users where name='u'").fetchone()
    expect = hashlib.pbkdf2_hmac("sha256", b"Nove-Heslo-1234", bytes.fromhex(row[1]), row[2]).hex() if row[1] != "y" else None
    t("V-60 reset_password: heslo ze vstupu se uloží jako PBKDF2 s pw_set=1", r.returncode == 0 and "changed" in r.stdout and row[0] == expect and row[3] == 1, (r.returncode, r.stdout, r.stderr[-200:]))
    t("V-60 reset_password: heslo na příkazové řádce se odmítne (návod)", run(rp + ["u", "Nove-Heslo-1234"], proj).returncode != 0)
    r = run(rp + ["u", "--stdin"], proj, input_text="abc\n")
    row2 = sqlite3.connect(os.path.join(proj, "data.db")).execute("select pw from users where name='u'").fetchone()
    t("V-60 reset_password: krátké heslo se odmítne a nic se nezmění", r.returncode != 0 and row2[0] == row[0], (r.returncode, r.stderr[-200:]))
    r = run(rp + ["neexistuje", "--stdin"], proj, input_text="Nove-Heslo-1234\n")
    t("V-60 reset_password: neznámý uživatel", "not found" in r.stdout, r.stdout)
    os.makedirs(os.path.join(base, "empty", "tools")); shutil.copy(os.path.join(ROOT, "tools", "reset_password.py"), os.path.join(base, "empty", "tools"))
    r = run([sys.executable, os.path.join(base, "empty", "tools", "reset_password.py"), "u", "--stdin"], os.path.join(base, "empty"), input_text="Nove-Heslo-1234\n")
    t("V-60 reset_password: bez data.db skončí chybou a nevytvoří prázdnou databázi", r.returncode != 0 and not os.path.exists(os.path.join(base, "empty", "data.db")), (r.returncode, r.stderr[-150:]))

    # today's copy must survive when the new one cannot be put in its place
    base = os.path.join(TMP, "h"); proj = os.path.join(base, "proj"); os.makedirs(base); project(proj)
    bk = os.path.join(base, "bk"); script = os.path.join(proj, "tools", "backup.py")
    run([sys.executable, script, bk], proj)
    day = os.path.join(bk, "sousto-" + __import__("datetime").date.today().isoformat())
    open(os.path.join(day, "prvni.txt"), "w").write("x")
    broken = ("import pathlib, runpy, sys\norig = pathlib.Path.rename\n"
              "def rename(self, target):\n    if self.name.endswith('.tmp'): raise OSError('simulated')\n    return orig(self, target)\n"
              "pathlib.Path.rename = rename\nsys.argv = [sys.argv[1], sys.argv[2]]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
    r = run([sys.executable, "-c", broken, script, bk], proj)
    t("selhané přejmenování: skončí chybou", r.returncode != 0, (r.returncode, r.stdout))
    t("selhané přejmenování: dnešní záloha zůstala celá", os.path.isfile(os.path.join(day, "data.db")) and os.path.isfile(os.path.join(day, "prvni.txt")), os.listdir(bk))
    r = run([sys.executable, script, bk], proj)
    t("další záloha projde a nezůstanou pomocné složky", r.returncode == 0 and os.listdir(bk) == [os.path.basename(day)] and not os.path.exists(os.path.join(day, "prvni.txt")), (r.returncode, os.listdir(bk)))

    # the server: its message is readable and the copy in BACKUP_COPY_DIR survives a failed rename
    copy = os.path.join(base, "kopie")
    code = ("import json, pathlib, main as m\nm.BACKUP_COPY_DIR = %r\nfirst = m.auto_backup_once()\n"
            "name = next(p for p in pathlib.Path(m.BACKUP_COPY_DIR).iterdir())\n(name / 'prvni.txt').write_text('x')\norig = pathlib.Path.rename\n"
            "def rename(self, target):\n    if self.name.endswith('.tmp') and self.parent.name == 'kopie': raise OSError('simulated')\n    return orig(self, target)\n"
            "pathlib.Path.rename = rename\nsecond = m.auto_backup_once()\n"
            "print(json.dumps([first, second, (name / 'data.db').is_file(), (name / 'prvni.txt').is_file()]))\n") % copy
    r = run([sys.executable, "-c", code], proj, {"PYTHONUTF8": "0", "PYTHONIOENCODING": "utf-8"})
    try: first, second, has_db, has_old = __import__("json").loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError): first, second, has_db, has_old = [False, ""], [False, ""], False, False
    t("server: hlášení zálohy je čitelné i s češtinou", first[0] and "OK:" in first[1] and "uživatelů" in first[1], (first, r.stderr[-300:]))
    t("server: kopie z dneška přežije selhané přejmenování", has_db and has_old and "selhala" in second[1], (second, has_db, has_old, r.stderr[-300:]))

    # the second copy (often a cloud folder) gets only SECRET_KEY from .env, not the password or API keys
    base = os.path.join(TMP, "envcopy"); proj = os.path.join(base, "proj"); os.makedirs(base); key = "env-key-" + "w" * 40
    project(proj, key)
    with open(os.path.join(proj, ".env"), "a", encoding="utf-8") as f: f.write("PROVIDER1_API_KEY=sk-tajny-klic-123\n")
    copy = os.path.join(base, "kopie")
    r = run([sys.executable, "-c", "import main as m\nm.BACKUP_COPY_DIR = %r\nprint(m.auto_backup_once()[0])" % copy], proj, {"PYTHONIOENCODING": "utf-8"})
    name = (os.listdir(copy) or [""])[0] if os.path.isdir(copy) else ""
    read = lambda *p: open(os.path.join(*p), encoding="utf-8").read() if os.path.isfile(os.path.join(*p)) else ""
    slim, local = read(copy, name, ".env"), read(proj, "backups", name, ".env")
    t("druhá kopie: z .env jen SECRET_KEY, heslo ani API klíč v ní nejsou", ("SECRET_KEY=" + key) in slim and "testpass" not in slim and "sk-tajny" not in slim, (slim, r.stderr[-200:]))
    t("místní záloha má .env celý", "testpass-123456" in local and "sk-tajny-klic-123" in local)
    t("druhá kopie: obnovený server se bez nového hesla nespustí", "SITE_PASSWORD=change-me" in slim, slim)
    v = run([sys.executable, os.path.join(proj, "tools", "backup.py"), "--verify", os.path.join(copy, name)], proj)
    t("druhá kopie: --verify projde, AI klíč jde dešifrovat", v.returncode == 0, v.stdout + v.stderr)

    # nothing to back up
    base = os.path.join(TMP, "e"); os.makedirs(os.path.join(base, "proj", "tools")); shutil.copy(os.path.join(ROOT, "tools", "backup.py"), os.path.join(base, "proj", "tools"))
    r = run([sys.executable, os.path.join(base, "proj", "tools", "backup.py")], os.path.join(base, "proj"))
    t("bez databáze: návratový kód 1", r.returncode == 1, (r.returncode, r.stdout))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("passed", ok, "failed", fail)
sys.exit(1 if fail else 0)
