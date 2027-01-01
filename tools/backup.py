"""Backup / Záloha:  python tools/backup.py [target-folder]      create a backup
                    python tools/backup.py --verify <folder>    check an existing backup

What it does / Co dělá:
- copies data.db safely while the server runs (SQLite backup API), shrinks the copy (VACUUM) and checks it (integrity, can be opened);
- copies the key that decrypts AI keys and 2FA secrets: the file .secret_key, or .env when SECRET_KEY is set there;
- copies .env too (it has the access password and may have API keys);
- decrypts one stored AI key or 2FA secret with the backed-up key to prove that the key and the data belong together;
- builds the folder under a temporary name and renames it only when everything is fine, then keeps the newest 14 copies.
  If anything fails, nothing old is deleted.
- zkopíruje data.db bezpečně i za běhu serveru, zmenší kopii a zkontroluje ji; zkopíruje klíč (.secret_key, nebo .env, když je v něm SECRET_KEY)
  i .env; ověří, že se uložený AI klíč nebo 2FA tajemství s klíčem ze zálohy dešifruje; složku vytvoří pod dočasným názvem a přejmenuje
  ji až po úspěchu; nechá nejnovějších 14 kopií a při chybě nic starého nemaže.

The backup holds passwords and keys: store it somewhere private and copy it to another disk or cloud too.
Záloha obsahuje hesla a klíče: ukládej ji soukromě a kopii dávej i na jiný disk nebo do cloudu.
Exit codes / návratové kódy: 0 OK, 1 nothing to back up, 2 the database is damaged, 3 the key does not match the data or is missing.
"""
import base64
import datetime
import hashlib
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles (cp1250/cp1252) / konzole Windows
    except Exception:
        pass

KEEP = 14
root = Path(__file__).resolve().parent.parent
data_dir = Path(os.getenv("SOUSTO_DATA") or root)   # v Dockeru /data; jinak složka projektu


def env_secret(envfile):
    """SECRET_KEY z .env (jednoduchý rozbor, bez knihoven); prázdné = není."""
    try:
        for line in envfile.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("SECRET_KEY="):
                return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return ""


def find_secret(folder):
    """Klíč, který by aplikace použila při obnově do složky `folder`: SECRET_KEY z prostředí (má přednost jako v aplikaci),
    jinak z .env, jinak soubor .secret_key."""
    e = os.getenv("SECRET_KEY", "").strip()
    if e and e != env_secret(folder / ".env"):
        return e, "the environment / z prostředí"
    s = env_secret(folder / ".env")
    if s:
        return s, ".env"
    f = folder / ".secret_key"
    if f.exists():
        return f.read_text(encoding="utf-8").strip(), ".secret_key"
    return "", ""


def check_db(path):
    """(ok, text): integrita, otevření a počet uživatelů."""
    try:
        c = sqlite3.connect(path, timeout=30)
        try:
            r = c.execute("PRAGMA quick_check").fetchone()[0]
            if r != "ok":
                return False, "quick_check: " + str(r)[:200]
            n = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            return True, f"{n} users / uživatelů"
        finally:
            c.close()
    except sqlite3.Error as e:
        return False, str(e)[:200]


def verify_key(folder):
    """(ok, text): s klíčem ze zálohy se musí dešifrovat uložený AI klíč nebo 2FA tajemství."""
    secret, where = find_secret(folder)
    c = sqlite3.connect(folder / "data.db")
    try:
        row = c.execute("SELECT api_key FROM providers LIMIT 1").fetchone() or c.execute("SELECT totp_secret FROM users WHERE totp_secret IS NOT NULL LIMIT 1").fetchone()
    except sqlite3.Error:
        row = None
    finally:
        c.close()
    if not row:
        return True, "nothing encrypted to verify / není co dešifrovat"
    if not secret:
        return False, "KEY MISSING: the data has encrypted values but no key was found (.secret_key, or SECRET_KEY in .env or in the environment) / klíč chybí"
    try:
        from cryptography.fernet import Fernet, InvalidToken
    except ImportError:
        return True, "cryptography is not installed, decryption was not verified / dešifrování neověřeno"
    try:
        Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())).decrypt(row[0].encode())
    except (InvalidToken, ValueError):
        return False, f"KEY MISMATCH: the key from {where} does not decrypt the stored data / klíč ze souboru {where} data nedešifruje"
    return True, f"decrypts with the key from {where} / dešifruje se klíčem z {where}"


def replace_folder(new, dest):
    """Dá složku `new` na místo `dest`; dosavadní se smaže až potom a při chybě se vrátí zpátky."""
    aside = dest.with_name(dest.name + ".old")
    if dest.exists():
        shutil.rmtree(aside, ignore_errors=True)
        dest.rename(aside)
    try:
        new.rename(dest)
    except OSError:
        if aside.exists() and not dest.exists():
            aside.rename(dest)
        raise
    shutil.rmtree(aside, ignore_errors=True)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--verify":
        folder = Path(sys.argv[2])
        if not (folder / "data.db").exists():
            sys.exit(f"{folder / 'data.db'} not found / nenalezeno")
        ok1, t1 = check_db(folder / "data.db")
        ok2, t2 = verify_key(folder) if ok1 else (False, "")
        print(("OK" if ok1 and ok2 else "FAIL") + f": {t1}; {t2}")
        sys.exit(0 if ok1 and ok2 else (2 if not ok1 else 3))

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else data_dir / "backups"   # v Dockeru /data/backups (kořen aplikace je jen pro čtení)
    db = data_dir / "data.db"
    if not db.exists():
        print(f"Nothing to back up, {db} does not exist. / Není co zálohovat, {db} neexistuje.")
        sys.exit(1)
    ok, text = check_db(db)
    if not ok:
        print(f"FAIL: the database is damaged, no backup was made and nothing was deleted. / Databáze je poškozená, záloha se neudělala: {text}")
        sys.exit(2)

    dest = target / ("sousto-" + datetime.date.today().isoformat())
    tmp = target / (dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        os.chmod(tmp, 0o700)
    except OSError:
        pass
    src = sqlite3.connect(db, timeout=30)
    out = sqlite3.connect(tmp / "data.db")
    try:
        src.backup(out)
        out.execute("PRAGMA journal_mode = DELETE")   # one file, no -wal
        out.execute("VACUUM")
    finally:
        out.close()
        src.close()
    for name, where in ((".secret_key", data_dir), (".env", root)):
        if (where / name).exists():
            shutil.copy2(where / name, tmp / name)
    if os.getenv("SECRET_KEY", "").strip() and not env_secret(tmp / ".env"):
        print("WARNING: SECRET_KEY is set in the environment, not in .env. Store it yourself, the backup cannot contain it. / SECRET_KEY je jen v prostředí, ulož si ho sám.")

    ok1, t1 = check_db(tmp / "data.db")
    ok2, t2 = verify_key(tmp) if ok1 else (False, "")
    if not (ok1 and ok2):
        print(f"FAIL: the new copy is not usable ({t1}; {t2}). It was kept as {tmp}, old backups were not touched. / Nová kopie není použitelná, staré zálohy zůstaly.")
        sys.exit(2 if not ok1 else 3)

    replace_folder(tmp, dest)
    old = sorted(p for p in target.glob("sousto-*") if p.is_dir() and re.fullmatch(r"sousto-\d{4}-\d{2}-\d{2}", p.name))[:-KEEP]   # jen složky tohoto nástroje, cizí sousto-* se nemažou
    for p in old:
        shutil.rmtree(p, ignore_errors=True)
    size = sum(f.stat().st_size for f in dest.iterdir()) / 1e6
    print(f"OK: {dest} ({size:.1f} MB; {t1}; {t2})" + (f" (removed {len(old)} old / smazáno {len(old)} starých)" if old else ""))
    print("Contains passwords and keys, keep it private. / Obsahuje hesla a klíče, ukládej ji soukromě.")


if __name__ == "__main__":
    main()
