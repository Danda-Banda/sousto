"""Manual password reset / Ruční změna hesla:  python reset_password.py username
Run it on the computer that runs the server. The new password is typed hidden at a prompt, it is never part of the command line
(it would stay in the shell history and be visible in the process list). With --stdin it is read from standard input (for scripts).
Spusť na počítači se serverem. Nové heslo se píše skrytě na výzvu, nikdy ne do příkazové řádky (zůstalo by v historii shellu).
"""
import getpass
import hashlib
import os
import secrets
import sqlite3
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles / konzole Windows
    except Exception:
        pass

ITERS = 600_000  # stejně jako PBKDF2_ITERS v main.py

args = [a for a in sys.argv[1:] if a != "--stdin"]
if len(args) != 1:
    sys.exit("Usage / Použití: python reset_password.py username [--stdin]   (the password is asked for / heslo se zeptá)")
name = args[0].strip().lower()
db_path = Path(os.getenv("SOUSTO_DATA") or Path(__file__).resolve().parent.parent) / "data.db"
if not db_path.exists():
    sys.exit(f"{db_path} does not exist, run this in the project folder / neexistuje, spusť to ve složce projektu.")
if "--stdin" in sys.argv:
    pw = sys.stdin.readline().rstrip("\r\n")
else:
    pw = getpass.getpass("New password / Nové heslo: ")
    if pw != getpass.getpass("Again / Znovu: "):
        sys.exit("The passwords differ / Hesla se liší.")
if len(pw) < 8:
    sys.exit("The password needs at least 8 characters / Heslo má mít aspoň 8 znaků.")
salt = secrets.token_hex(16)
h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITERS).hex()
conn = sqlite3.connect(db_path)
if "iters" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]:
    conn.execute("ALTER TABLE users ADD COLUMN iters INTEGER")
if "pw_set" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]:
    conn.execute("ALTER TABLE users ADD COLUMN pw_set INTEGER")
cur = conn.execute("UPDATE users SET pw = ?, salt = ?, iters = ?, pw_set = 1 WHERE name = ?", (h, salt, ITERS, name))
conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE name = ?)", (name,))
conn.commit()
print("Password changed / Heslo změněno." if cur.rowcount else "User not found / Uživatel nenalezen.")
