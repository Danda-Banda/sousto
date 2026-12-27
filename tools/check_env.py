"""Check the installation before the server starts or is published / Kontrola instalace před spuštěním nebo zveřejněním.

    python tools/check_env.py                 check .env, the password and the packages
    python tools/check_env.py --for-service   stricter: also refuses the Microsoft Store Python (the scheduled task cannot use it)
    python tools/check_env.py --allow-empty   an empty SITE_PASSWORD is accepted (only for use on this computer)
    python tools/check_env.py --no-packages   skip the check of installed packages (used by the tests)

Exit code 0 = all fine, 1 = something must be fixed (each problem is printed in Czech and English).
Kód 0 = v pořádku, 1 = něco je potřeba opravit. start.ps1, start.sh and tools/install-windows.ps1 call it.
The password itself is never printed, only its length. / Heslo se nevypisuje, jen jeho délka.
"""
import importlib.util
import os
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles (cp1250/cp1252) / konzole Windows
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 12)
MIN_PASSWORD = 12
PLACEHOLDER_PASSWORDS = {"change-me", "changeme", "change_me", "zmen-me", "zmenme", "password", "heslo", "admin", "sousto", "secret", "12345678", "123456789012"}
PACKAGES = ("fastapi", "uvicorn", "openai", "dotenv", ("python_multipart", "multipart"), "PIL", "cryptography")   # a tuple = any of the names


def password_problem(pw):
    """Same rules as password_problem() in main.py (a test keeps them equal). Empty is handled by the caller."""
    if not pw:
        return None
    if pw.strip().lower() in PLACEHOLDER_PASSWORDS:
        return "SITE_PASSWORD je zástupný text, který zná každý. Nastav vlastní heslo. / SITE_PASSWORD is a placeholder everybody knows. Set your own."
    if len(pw) < MIN_PASSWORD:
        return f"SITE_PASSWORD má jen {len(pw)} znaků, potřebuje aspoň {MIN_PASSWORD} (doporučeno 16). / SITE_PASSWORD has {len(pw)} characters, at least {MIN_PASSWORD} are needed."
    return None


def read_env(path):
    """Jednoduchý rozbor .env (KEY=VALUE, komentáře, uvozovky), bez knihoven."""
    out = {}
    try:
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("\"'")
    except OSError:
        return None
    return out


def check(env_path, for_service=False, allow_empty=False, skip_packages=False):
    """Seznam (úroveň, text); úroveň je OK, WARN nebo ERROR."""
    res = []
    v = sys.version_info
    if (v.major, v.minor) < MIN_PYTHON:
        res.append(("ERROR", f"Python {v.major}.{v.minor} je starý, potřebuješ {MIN_PYTHON[0]}.{MIN_PYTHON[1]} nebo novější (python.org). / Python {v.major}.{v.minor} is too old, {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is needed."))
    else:
        res.append(("OK", f"Python {v.major}.{v.minor}.{v.micro}"))
    if "WindowsApps" in sys.executable:
        res.append(("ERROR" if for_service else "WARN", "Tohle je Python z Microsoft Store, naplánovaná úloha s ním často nefunguje. Nainstaluj Python z python.org. / This is the Microsoft Store Python, a scheduled task often cannot use it. Install Python from python.org."))
    have = lambda p: any(importlib.util.find_spec(n) is not None for n in ((p,) if isinstance(p, str) else p))
    missing = [] if skip_packages else [p if isinstance(p, str) else p[0] for p in PACKAGES if not have(p)]
    if skip_packages:
        pass
    elif missing:
        res.append(("ERROR", "Chybí balíčky: " + ", ".join(missing) + ". Spusť: python -m pip install -r requirements.txt / Missing packages, run the command above."))
    else:
        res.append(("OK", "balíčky jsou nainstalované / packages installed"))

    env = read_env(env_path)
    if env is None:
        res.append(("ERROR", f"Soubor {env_path} neexistuje. Zkopíruj .env.example na .env a nastav SITE_PASSWORD. / {env_path} does not exist. Copy .env.example to .env and set SITE_PASSWORD."))
        return res
    pw = os.environ.get("SITE_PASSWORD", env.get("SITE_PASSWORD", ""))   # proměnná prostředí má přednost, stejně jako v aplikaci
    problem = password_problem(pw)
    if problem:
        res.append(("ERROR", problem))
    elif not pw:
        res.append(("OK" if allow_empty else "ERROR", "SITE_PASSWORD je prázdné, web nemá přístupové heslo (jen pro použití na tomto počítači)." if allow_empty else
                    "SITE_PASSWORD je prázdné. Nastav heslo aspoň 12 znaků, bez něj by byl web veřejný. / SITE_PASSWORD is empty. Set a password of 12+ characters."))
    else:
        res.append(("OK", f"přístupové heslo má {len(pw)} znaků / access password has {len(pw)} characters"))
    key = os.environ.get("SECRET_KEY", env.get("SECRET_KEY", ""))
    if key and len(key) < 32:
        res.append(("WARN", f"SECRET_KEY má jen {len(key)} znaků, doporučeno aspoň 32. / SECRET_KEY is short, 32+ characters are recommended."))
    if env.get("REGISTRATION", "open") != "closed":
        res.append(("WARN", "REGISTRATION=open: po vytvoření svých účtů ho nastav na closed. / Set REGISTRATION=closed after you created your accounts."))
    return res


def main(argv):
    path = ROOT / ".env"
    if "--env" in argv:
        path = Path(argv[argv.index("--env") + 1])
    res = check(path, for_service="--for-service" in argv, allow_empty="--allow-empty" in argv, skip_packages="--no-packages" in argv)
    for level, text in res:
        print(f"{level:5s} {text}")
    return 1 if any(level == "ERROR" for level, _ in res) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
