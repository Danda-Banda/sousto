"""Vypnutí dvoufázového ověření (ztracený telefon i záložní kódy): python reset_2fa.py jmeno
Spouští se na počítači se serverem, ve složce s data.db. Potom se přihlásíš jen heslem."""
import sqlite3
import sys

if len(sys.argv) != 2:
    sys.exit("Pouziti: python reset_2fa.py jmeno")
name = sys.argv[1].strip().lower()
conn = sqlite3.connect("data.db")
cur = conn.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, totp_rec = NULL, totp_last = 0 WHERE name = ?", (name,))
conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE name = ?)", (name,))
conn.commit()
print("Dvoufazove overeni vypnuto." if cur.rowcount else "Uzivatel nenalezen.")
