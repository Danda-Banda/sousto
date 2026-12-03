"""Manual password reset / Ruční změna hesla: python reset_password.py username new-password
Run it on the computer that runs the server. / Spusť na počítači se serverem."""
import hashlib
import secrets
import sqlite3
import sys
from pathlib import Path

ITERS = 600_000  # stejně jako PBKDF2_ITERS v main.py

if len(sys.argv) != 3 or len(sys.argv[2]) < 8:
    sys.exit("Usage / Použití: python reset_password.py username new-password (at least 8 characters / aspoň 8 znaků)")
name, pw = sys.argv[1].strip().lower(), sys.argv[2]
salt = secrets.token_hex(16)
h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITERS).hex()
conn = sqlite3.connect(Path(__file__).resolve().with_name("data.db"))
if "iters" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]:
    conn.execute("ALTER TABLE users ADD COLUMN iters INTEGER")
if "pw_set" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]:
    conn.execute("ALTER TABLE users ADD COLUMN pw_set INTEGER")
cur = conn.execute("UPDATE users SET pw = ?, salt = ?, iters = ?, pw_set = 1 WHERE name = ?", (h, salt, ITERS, name))
conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE name = ?)", (name,))
conn.commit()
print("Password changed / Heslo změněno." if cur.rowcount else "User not found / Uživatel nenalezen.")
