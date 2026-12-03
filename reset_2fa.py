"""Turn off two-factor authentication (lost phone and recovery codes) / Vypnutí dvoufázového ověření: python reset_2fa.py username
Run it on the computer that runs the server. Afterwards you sign in with the password only. / Spusť na počítači se serverem, pak se přihlásíš jen heslem."""
import sqlite3
import sys
from pathlib import Path

if len(sys.argv) != 2:
    sys.exit("Usage / Použití: python reset_2fa.py username")
name = sys.argv[1].strip().lower()
conn = sqlite3.connect(Path(__file__).resolve().with_name("data.db"))
cur = conn.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, totp_rec = NULL, totp_last = 0 WHERE name = ?", (name,))
conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE name = ?)", (name,))
conn.commit()
print("Two-factor authentication turned off / Dvoufázové ověření vypnuto." if cur.rowcount else "User not found / Uživatel nenalezen.")
