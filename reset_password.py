"""Ruční změna hesla: python reset_password.py jmeno nove-heslo"""
import hashlib
import secrets
import sqlite3
import sys

ITERS = 600_000  # stejně jako PBKDF2_ITERS v main.py

if len(sys.argv) != 3 or len(sys.argv[2]) < 8:
    sys.exit("Použití: python reset_password.py jmeno nove-heslo (aspon 8 znaku)")
name, pw = sys.argv[1].strip().lower(), sys.argv[2]
salt = secrets.token_hex(16)
h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITERS).hex()
conn = sqlite3.connect("data.db")
if "iters" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]:
    conn.execute("ALTER TABLE users ADD COLUMN iters INTEGER")
if "pw_set" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]:
    conn.execute("ALTER TABLE users ADD COLUMN pw_set INTEGER")
cur = conn.execute("UPDATE users SET pw = ?, salt = ?, iters = ?, pw_set = 1 WHERE name = ?", (h, salt, ITERS, name))
conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE name = ?)", (name,))
conn.commit()
print("Heslo zmeneno." if cur.rowcount else "Uzivatel nenalezen.")
