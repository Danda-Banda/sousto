"""Backup / Záloha: python tools/backup.py [target-folder]

Copies data.db (safely, while the server is running) and .secret_key into a dated folder and keeps the
newest 14 copies. Default target: backups/ in the project folder. Copy that folder to another disk or
cloud storage too: a backup on the same disk does not survive a dead disk.
The backup contains the key that decrypts the AI keys, so store it somewhere private.

Zkopíruje data.db (bezpečně i za běhu serveru) a .secret_key do složky s datem a nechá nejnovějších
14 kopií. Výchozí cíl: složka backups/ v adresáři projektu. Kopii dávej i na jiný disk nebo do cloudu.
Záloha obsahuje klíč k šifrovaným AI klíčům, ukládej ji soukromě.
"""
import datetime
import shutil
import sqlite3
import sys
from pathlib import Path

KEEP = 14
root = Path(__file__).resolve().parent.parent
target = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "backups"
db = root / "data.db"
if not db.exists():
    sys.exit(f"Nothing to back up, {db} does not exist. / Není co zálohovat, {db} neexistuje.")

dest = target / ("sousto-" + datetime.date.today().isoformat())
dest.mkdir(parents=True, exist_ok=True)
src = sqlite3.connect(db)
out = sqlite3.connect(dest / "data.db")
with out:
    src.backup(out)
out.close()
src.close()
if (root / ".secret_key").exists():
    shutil.copy2(root / ".secret_key", dest / ".secret_key")

old = sorted(p for p in target.glob("sousto-*") if p.is_dir())[:-KEEP]
for p in old:
    shutil.rmtree(p, ignore_errors=True)
print(f"OK: {dest}" + (f" (removed {len(old)} old / smazáno {len(old)} starých)" if old else ""))
