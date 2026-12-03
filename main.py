import base64
import copy
import csv
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import statistics
import struct
import unicodedata
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from openai import OpenAI
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel

load_dotenv()
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "data.db"
SITE_PASSWORD = os.getenv("SITE_PASSWORD", "")
REGISTRATION = os.getenv("REGISTRATION", "open").strip().lower()
SHARED_AI = os.getenv("SHARED_AI", "0").strip() == "1"
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_ALLOWED = {e.strip().lower() for e in os.getenv("GOOGLE_ALLOWED_EMAILS", "").split(",") if e.strip()}
USDA_KEY = os.getenv("USDA_API_KEY", "").strip() or "DEMO_KEY"
UA = {"User-Agent": "Sousto-osobni-app/1.0"}
ALLOW_PRIVATE_PROVIDERS = os.getenv("ALLOW_PRIVATE_PROVIDERS", "0").strip() == "1"
MAX_UPLOAD = 12_000_000
MAX_PIXELS = 40_000_000
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
if GOOGLE_CLIENT_ID:  # Google Identity Services potřebuje svůj skript, styl, iframe a spojení
    CSP = (CSP.replace("script-src 'self' 'unsafe-inline';", "script-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/client;")
           .replace("style-src 'self' 'unsafe-inline';", "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style;")
           .replace("connect-src 'self';", "connect-src 'self' https://accounts.google.com/gsi/; frame-src https://accounts.google.com/gsi/;"))


def load_secret():
    s = os.getenv("SECRET_KEY", "").strip()
    if s:
        return s
    f = BASE_DIR / ".secret_key"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        try:
            os.chmod(f, 0o600)
        except OSError:
            pass
    return f.read_text(encoding="utf-8").strip()


SECRET = load_secret()
FERNET = Fernet(base64.urlsafe_b64encode(hashlib.sha256(SECRET.encode()).digest()))

PROMPT = """Jsi výživový asistent. Na fotce je jídlo. Urči jednotlivé položky na talíři
a odhadni gramáž každé položky podle velikosti porce vůči talíři a příboru.
Pro každou položku uveď typické hodnoty na 100 g (jídlo tak, jak je na talíři, tedy uvařené/upečené). sugar_per_100g jsou celkové cukry (podmnožina sacharidů, nikdy víc než sacharidy). fiber_per_100g je vláknina, satfat_per_100g jsou nasycené mastné kyseliny (podmnožina tuků, nikdy víc než tuky), salt_per_100g je sůl v gramech (sodík × 2,5).
Důležité: započítej i skrytý tuk (olej na smažení, máslo, dresink, omáčky, sýr). Fotografie systematicky podhodnocují tuk, takže u smažených a omáčkových jídel raději odhadni vyšší hodnotu.
Když si nejsi jistý konkrétním druhem (příchuť zmrzliny, druh sýra, druh masa), nevymýšlej specifickou variantu: zapiš nejběžnější obecnou verzi (např. "zmrzlina vanilková", "sýr eidam") a nejistotu uveď v poznámce. Nepřidávej suroviny, které na fotce nevidíš.

Odpověz POUZE jedním JSON objektem bez dalšího textu a bez markdownu, přesně v tomto tvaru:
{
  "items": [
    {
      "name": "krátký název česky, nejvýš 2 až 3 slova a do 25 znaků (např. Kuřecí řízek, Rýže, Okurkový salát), bez popisu přípravy",
      "grams": 150,
      "kcal_per_100g": 0,
      "protein_per_100g": 0,
      "carbs_per_100g": 0,
      "sugar_per_100g": 0,
      "fat_per_100g": 0,
      "fiber_per_100g": 0,
      "satfat_per_100g": 0,
      "salt_per_100g": 0,
      "db_query": "english generic food name with cooking state, e.g. chicken breast roasted"
    }
  ],
  "health_score": 7,
  "note": "krátká poznámka o nejistotě odhadu",
  "need_more": ""
}
health_score je zdravost celého jídla od 1 do 10 (10 = velmi zdravé). Všechna čísla musí být čísla, ne text. Pokud na fotce není jídlo, vrať prázdné pole items.
need_more: když z fotky nedokážeš jídlo spolehlivě určit (něco je zakryté, např. salát uvnitř sendviče, nevidíš ingredience, špatný úhel nebo světlo), napiš jednu krátkou větu česky, co má uživatel ještě nafotit (např. \"Vyfoť sendvič rozevřený nebo jednotlivé ingredience.\"); jinak prázdný řetězec. Když je přiloženo víc fotek, první je hlavní pohled na jídlo a další jsou ingredience nebo jiný úhel téhož jídla; použij všechny."""

PROMPT_TEXT = PROMPT.replace("Na fotce je jídlo.", "Uživatel popisuje, co snědl.").replace(
    "podle velikosti porce vůči talíři a příboru", "podle popisu (když množství chybí, odhadni běžnou porci)")

LABEL_PROMPT = """Na fotce je výživová etiketa potraviny. Přečti z ní hodnoty na 100 g (nebo 100 ml) a velikost porce.
Odpověz POUZE jedním JSON objektem: {"name": "název produktu", "grams": 100, "kcal_per_100g": 0, "protein_per_100g": 0, "carbs_per_100g": 0, "sugar_per_100g": 0, "fat_per_100g": 0, "fiber_per_100g": 0, "satfat_per_100g": 0, "salt_per_100g": 0}
satfat_per_100g jsou nasycené tuky, fiber_per_100g vláknina, salt_per_100g je sůl v gramech (když je uveden jen sodík, vynásob ho 2,5). grams je velikost uvedené porce v gramech (když není uvedena, dej 100). sugar_per_100g jsou cukry (z toho sacharidů). Čísla musí být čísla. Když etiketa není čitelná, dej nuly."""


def load_env_providers():
    out = []
    for i in range(1, 6):
        key = os.getenv(f"PROVIDER{i}_API_KEY", "").strip()
        url = os.getenv(f"PROVIDER{i}_BASE_URL", "").strip()
        model = os.getenv(f"PROVIDER{i}_MODEL", "").strip()
        if key and url and model:
            out.append({"name": os.getenv(f"PROVIDER{i}_NAME", model), "base_url": url, "api_key": key, "model": model,
                        "timeout": float(os.getenv(f"PROVIDER{i}_TIMEOUT", "35") or 35), "trusted": True})
    return out


ENV_PROVIDERS = load_env_providers()


def _test_image():
    im = Image.new("RGB", (128, 128), (200, 30, 30))
    b = io.BytesIO()
    im.save(b, "JPEG")
    return base64.b64encode(b.getvalue()).decode()


TEST_B64 = _test_image()


# ---------- databáze ----------
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
            CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,
                pw TEXT NOT NULL, salt TEXT NOT NULL, settings TEXT);
            CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS entries (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, ts TEXT NOT NULL,
                name TEXT NOT NULL, kcal REAL, protein REAL, carbs REAL, fat REAL, items TEXT, thumb TEXT);
            CREATE TABLE IF NOT EXISTS water (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, day TEXT NOT NULL, ml INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS recipes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL,
                portions REAL NOT NULL, items TEXT NOT NULL, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS ix_recipes_user ON recipes(user_id);
            CREATE TABLE IF NOT EXISTS corrections (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, key TEXT NOT NULL,
                name TEXT NOT NULL, ai REAL NOT NULL, usr REAL NOT NULL, ts REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS ix_corr_user_key ON corrections(user_id, key);
            CREATE TABLE IF NOT EXISTS providers (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL,
                base_url TEXT NOT NULL, api_key TEXT NOT NULL, model TEXT NOT NULL, timeout REAL DEFAULT 35);""")
        cols = [r[1] for r in c.execute("PRAGMA table_info(entries)")]
        for col, typ in (("health", "REAL"), ("user_id", "INTEGER"), ("fav", "INTEGER"), ("sugar", "REAL"), ("fiber", "REAL"), ("satfat", "REAL"), ("salt", "REAL")):
            if col not in cols:
                c.execute(f"ALTER TABLE entries ADD COLUMN {col} {typ}")
        ucols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        for col, typ in (("totp_secret", "TEXT"), ("totp_on", "INTEGER DEFAULT 0"), ("totp_last", "INTEGER DEFAULT 0"), ("totp_rec", "TEXT"), ("iters", "INTEGER"), ("google_sub", "TEXT"), ("email", "TEXT"), ("pw_set", "INTEGER")):
            if col not in ucols:
                c.execute(f"ALTER TABLE users ADD COLUMN {col} {typ}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_google ON users(google_sub) WHERE google_sub IS NOT NULL")
        c.execute("DELETE FROM sessions WHERE created < ?", (time.time() - 90 * 86400,))


@asynccontextmanager
async def lifespan(_app):
    init_db()
    miss = [f for f in STATIC_FILES if not (STATIC / f).exists()]
    if miss:
        print('VAROVANI: ve slozce static chybi: ' + ', '.join(miss) + ' (rozbal znovu cely balicek).')
    if not (STATIC / 'zxing.min.js').exists():
        print('TIP: chybi static/zxing.min.js (ctecka carovych kodu bez podpory prohlizece), stahni ho podle navodu.')
    if not SITE_PASSWORD:
        print('VAROVANI: SITE_PASSWORD je prazdne, web nema pristupove heslo.')
    elif len(SITE_PASSWORD) < 12:
        print('VAROVANI: SITE_PASSWORD je kratke (doporuceno aspon 16 znaku).')
    if REGISTRATION != 'closed':
        print('TIP: po zaregistrovani svych uctu nastav REGISTRATION=closed v .env.')
    yield


app = FastAPI(title="Sousto", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
FAILS, USAGE, JOBS = {}, {}, {}


def to_float(v):
    try:
        return max(0.0, float(v))
    except (TypeError, ValueError):
        return 0.0


# ---------- ochrana: limity, hlavičky, brána ----------
LOOPBACK = ("127.0.0.1", "::1")
AUDIT = BASE_DIR / "security.log"


def client_ip(request):
    """IP klienta. X-Forwarded-For se bere jen od proxy na tomto počítači (Tailscale) a jen poslední údaj,
    který proxy přidala; co si do hlavičky napíše útočník, se ignoruje."""
    host = request.client.host if request.client else "?"
    if host in LOOPBACK:
        xf = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if xf:
            return xf[:64]
    return host


def check_rate(key, limit=8):
    now = time.time()
    if len(FAILS) > 5000:
        for k in [k for k, v in FAILS.items() if not v or now - v[-1] > 900]:
            FAILS.pop(k, None)
    hits = [t for t in FAILS.get(key, []) if now - t < 900]
    FAILS[key] = hits
    if len(hits) >= limit:
        raise HTTPException(429, "Příliš mnoho pokusů. Zkus to za 15 minut.")


def note_fail(key):
    FAILS.setdefault(key, []).append(time.time())


def audit(event, request, extra=""):
    """Zápis bezpečnostních událostí do security.log (bez hesel)."""
    try:
        if AUDIT.exists() and AUDIT.stat().st_size > 2_000_000:
            AUDIT.replace(BASE_DIR / "security.log.old")
        with AUDIT.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {event} ip={client_ip(request)} {extra}\n")
    except OSError:
        pass


@app.middleware("http")
async def guard(request: Request, call_next):
    try:
        if int(request.headers.get("content-length") or 0) > (60_000_000 if request.url.path == "/api/import" else 15_000_000):
            return JSONResponse({"detail": "Příliš velký požadavek."}, status_code=413)
    except ValueError:
        pass
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["Permissions-Policy"] = "microphone=(), geolocation=(), payment=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups" if GOOGLE_CLIENT_ID else "same-origin"
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def _gate_msg(exp):
    """Podpis je vázaný na SITE_PASSWORD: po změně hesla přestanou platit všechny staré cookies."""
    return (str(int(exp)) + "|" + hashlib.sha256(SITE_PASSWORD.encode()).hexdigest()[:16]).encode()


def gate_token(exp):
    sig = hmac.new(SECRET.encode(), _gate_msg(exp), hashlib.sha256).hexdigest()
    return f"{int(exp)}.{sig}"


def gate_ok(token):
    try:
        exp, sig = token.rsplit(".", 1)
        good = hmac.new(SECRET.encode(), _gate_msg(float(exp)), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and float(exp) > time.time()
    except Exception:
        return False


def require_gate(request: Request):
    if SITE_PASSWORD and not gate_ok(request.cookies.get("gate", "")):
        raise HTTPException(403, "gate")


class GateIn(BaseModel):
    password: str


@app.post("/api/gate")
def gate(g: GateIn, request: Request):
    if not SITE_PASSWORD:
        return {"ok": True}
    key = "gate|" + client_ip(request)
    check_rate(key, 10)
    check_rate("gate|*", 100)
    if len(g.password) > 500 or not secrets.compare_digest(g.password.encode(), SITE_PASSWORD.encode()):
        note_fail(key)
        note_fail("gate|*")
        audit("gate_fail", request)
        time.sleep(1)
        raise HTTPException(403, "Špatné přístupové heslo.")
    audit("gate_ok", request)
    resp = JSONResponse({"ok": True})
    secure = request.headers.get("x-forwarded-proto", "") == "https" or request.url.scheme == "https"
    resp.set_cookie("gate", gate_token(time.time() + 30 * 86400), max_age=30 * 86400, httponly=True, samesite="strict", secure=secure)
    return resp


# ---------- účty ----------
class Cred(BaseModel):
    name: str
    password: str
    code: str = ""


PBKDF2_ITERS = 600_000   # doporučení OWASP pro PBKDF2-HMAC-SHA256
LEGACY_ITERS = 200_000   # účty vytvořené starší verzí; po prvním přihlášení se přehashují


def hash_pw(pw: str, salt: str, iters: int = PBKDF2_ITERS) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), iters).hex()


DUMMY_SALT = secrets.token_hex(16)
NAME_RE = re.compile(r"[\w .@-]{3,40}")


def sess_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(c, uid: int) -> str:
    """Do databáze se ukládá jen otisk tokenu; únik data.db tedy neprozradí přihlášení."""
    token = secrets.token_urlsafe(32)
    c.execute("DELETE FROM sessions WHERE created < ?", (time.time() - 90 * 86400,))
    c.execute("DELETE FROM sessions WHERE user_id = ? AND token NOT IN "
              "(SELECT token FROM sessions WHERE user_id = ? ORDER BY created DESC LIMIT 8)", (uid, uid))   # po vložení nové je jich nejvýše 9
    c.execute("INSERT INTO sessions VALUES (?,?,?)", (sess_hash(token), uid, time.time()))
    return token


def current_user(request: Request, x_token: str = Header(default="")) -> int:
    require_gate(request)
    with db() as c:
        r = c.execute("SELECT user_id, created FROM sessions WHERE token = ?", (sess_hash(x_token),)).fetchone()
    if not r or time.time() - r["created"] > 90 * 86400:
        raise HTTPException(401, "Přihlas se")
    return r["user_id"]


@app.post("/api/auth/register", dependencies=[Depends(require_gate)])
def register(cr: Cred, request: Request):
    if REGISTRATION == "closed":
        raise HTTPException(403, "Registrace je vypnutá.")
    reg_key = "reg|" + client_ip(request)
    check_rate(reg_key, 10)
    name = cr.name.strip().lower()
    if not NAME_RE.fullmatch(name) or len(cr.password) < 8 or len(cr.password) > 200:
        raise HTTPException(400, "Jméno musí mít 3 až 40 znaků (písmena, číslice, mezera, tečka, @, pomlčka) a heslo 8 až 200 znaků.")
    salt = secrets.token_hex(16)
    with db() as c:
        try:
            uid = c.execute("INSERT INTO users (name, pw, salt, iters) VALUES (?,?,?,?)", (name, hash_pw(cr.password, salt), salt, PBKDF2_ITERS)).lastrowid
        except sqlite3.IntegrityError:
            note_fail(reg_key)
            audit("register_fail", request, "name=" + json.dumps(name))
            raise HTTPException(409, "Toto jméno už existuje.")
        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1:
            c.execute("UPDATE entries SET user_id = ? WHERE user_id IS NULL", (uid,))
        audit("register_ok", request, "name=" + json.dumps(name))
        return {"token": new_session(c, uid), "name": name}


@app.post("/api/auth/login", dependencies=[Depends(require_gate)])
def login(cr: Cred, request: Request):
    if len(cr.password) > 1000:
        raise HTTPException(400, "Špatné jméno nebo heslo.")
    ip, nm = client_ip(request), cr.name.strip().lower()[:40]
    keys = [(ip + "|" + nm, 8), ("lip|" + ip, 30), ("lname|" + nm, 30)]
    for k, lim in keys:
        check_rate(k, lim)
    with db() as c:
        u = c.execute("SELECT * FROM users WHERE name = ?", (nm,)).fetchone()
        # hash se počítá i pro neexistující jméno, aby se podle doby odpovědi nedalo poznat, které jméno existuje
        it = (u["iters"] or LEGACY_ITERS) if u else PBKDF2_ITERS
        good = secrets.compare_digest(hash_pw(cr.password, u["salt"] if u else DUMMY_SALT, it), u["pw"] if u else "x" * 64)
        if not u or not good:
            for k, _ in keys:
                note_fail(k)
            audit("login_fail", request, "name=" + json.dumps(nm))
            time.sleep(1)
            raise HTTPException(400, "Špatné jméno nebo heslo.")
        if u["totp_on"]:
            if not cr.code.strip():
                audit("login_need_2fa", request, "name=" + json.dumps(nm))
                return {"need_2fa": True}
            if not verify_second(c, u, cr.code):
                for k, _ in keys:
                    note_fail(k)
                audit("login_2fa_fail", request, "name=" + json.dumps(nm))
                time.sleep(1)
                raise HTTPException(400, "Kód nesedí. Zkus nový kód z aplikace nebo záložní kód.")
        if (u["iters"] or LEGACY_ITERS) != PBKDF2_ITERS:
            c.execute("UPDATE users SET pw = ?, iters = ? WHERE id = ?", (hash_pw(cr.password, u["salt"]), PBKDF2_ITERS, u["id"]))
        audit("login_ok", request, "name=" + json.dumps(nm))
        return {"token": new_session(c, u["id"]), "name": u["name"]}


@app.post("/api/auth/logout")
def logout(x_token: str = Header(default="")):
    with db() as c:
        c.execute("DELETE FROM sessions WHERE token = ?", (sess_hash(x_token),))
    return {"ok": True}


# ---------- dvoufázové ověření (TOTP, RFC 6238; jen standardní knihovna) ----------
REC_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def totp_at(secret_b32, step):
    mac = hmac.new(base64.b32decode(secret_b32), struct.pack(">Q", step), "sha1").digest()
    o = mac[-1] & 15
    return "%06d" % ((struct.unpack(">I", mac[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000)


def totp_check(secret_b32, code, last_step):
    """Vrátí číslo 30s kroku, ve kterém kód platí (±1 krok), jinak None. Krok musí být novější než poslední použitý."""
    code = re.sub(r"\s", "", code or "")
    if not re.fullmatch(r"\d{6}", code):
        return None
    now = int(time.time() // 30)
    for st in (now, now - 1, now + 1):
        if st > last_step and hmac.compare_digest(totp_at(secret_b32, st), code):
            return st
    return None


def rec_hash(code):
    return hashlib.sha256(re.sub(r"[^a-z0-9]", "", (code or "").lower()).encode()).hexdigest()


def new_recovery():
    codes = ["".join(secrets.choice(REC_ALPHABET) for _ in range(4)) + "-" + "".join(secrets.choice(REC_ALPHABET) for _ in range(4)) for _ in range(8)]
    return codes, [rec_hash(x) for x in codes]


def verify_second(c, u, code):
    """Platí kód z aplikace nebo záložní kód? Použitý kód se zneplatní (nejde použít podruhé)."""
    code = (code or "").strip()
    secret = decrypt(u["totp_secret"] or "")
    if not secret:
        return False
    st = totp_check(secret, code, u["totp_last"] or 0)
    if st:
        cur = c.execute("UPDATE users SET totp_last = ? WHERE id = ? AND COALESCE(totp_last, 0) < ?", (st, u["id"], st))
        return cur.rowcount == 1
    if len(re.sub(r"[^a-z0-9]", "", code.lower())) == 8:
        rec = json.loads(u["totp_rec"] or "[]")
        h = rec_hash(code)
        if h in rec:
            rec.remove(h)
            c.execute("UPDATE users SET totp_rec = ? WHERE id = ?", (json.dumps(rec), u["id"]))
            return True
    return False


class TotpIn(BaseModel):
    code: str = ""
    password: str = ""


def _user_row(c, uid):
    return c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


@app.get("/api/2fa")
def twofa_status(uid: int = Depends(current_user)):
    with db() as c:
        u = _user_row(c, uid)
    on = bool(u["totp_on"])
    return {"on": on, "recovery": len(json.loads(u["totp_rec"] or "[]")) if on else 0}


@app.post("/api/2fa/setup")
def twofa_setup(request: Request, uid: int = Depends(current_user)):
    with db() as c:
        u = _user_row(c, uid)
        if u["totp_on"]:
            raise HTTPException(409, "Dvoufázové ověření už je zapnuté.")
        secret = base64.b32encode(secrets.token_bytes(20)).decode()
        c.execute("UPDATE users SET totp_secret = ?, totp_last = 0 WHERE id = ?", (FERNET.encrypt(secret.encode()).decode(), uid))
    uri = ("otpauth://totp/Sousto:" + urllib.parse.quote(u["name"]) + "?secret=" + secret
           + "&issuer=Sousto&algorithm=SHA1&digits=6&period=30")
    return {"secret": secret, "uri": uri}


@app.post("/api/2fa/enable")
def twofa_enable(t: TotpIn, request: Request, uid: int = Depends(current_user), x_token: str = Header(default="")):
    key = "2fa|" + str(uid)
    check_rate(key, 8)
    with db() as c:
        u = _user_row(c, uid)
        if u["totp_on"]:
            raise HTTPException(409, "Dvoufázové ověření už je zapnuté.")
        secret = decrypt(u["totp_secret"] or "")
        if not secret:
            raise HTTPException(400, "Nejdřív začni nastavení znovu.")
        st = totp_check(secret, t.code, 0)
        if not st:
            note_fail(key)
            audit("2fa_enable_fail", request, "uid=" + str(uid))
            raise HTTPException(400, "Kód nesedí. Zkontroluj čas v telefonu a zkus nový kód.")
        codes, hashes = new_recovery()
        c.execute("UPDATE users SET totp_on = 1, totp_last = ?, totp_rec = ? WHERE id = ?", (st, json.dumps(hashes), uid))
        c.execute("DELETE FROM sessions WHERE user_id = ? AND token <> ?", (uid, sess_hash(x_token)))
    audit("2fa_on", request, "uid=" + str(uid))
    return {"codes": codes}


@app.post("/api/2fa/disable")
def twofa_disable(t: TotpIn, request: Request, uid: int = Depends(current_user)):
    key = "2fa|" + str(uid)
    check_rate(key, 8)
    with db() as c:
        u = _user_row(c, uid)
        if not u["totp_on"]:
            return {"ok": True}
        pw_ok = len(t.password) <= 1000 and secrets.compare_digest(hash_pw(t.password, u["salt"], u["iters"] or LEGACY_ITERS), u["pw"])
        if not (pw_ok and verify_second(c, u, t.code)):
            note_fail(key)
            audit("2fa_disable_fail", request, "uid=" + str(uid))
            time.sleep(1)
            raise HTTPException(400, "Heslo nebo kód nesedí.")
        c.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, totp_rec = NULL, totp_last = 0 WHERE id = ?", (uid,))
    audit("2fa_off", request, "uid=" + str(uid))
    return {"ok": True}


# ---------- přihlášení přes Google (Google Identity Services; ID token se ověřuje tady, bez cizí knihovny) ----------
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISS = ("https://accounts.google.com", "accounts.google.com")
_JWKS = {"keys": {}, "at": 0.0}
NONCES = {}  # nonce -> (platí do, účel, uživatel); jednorázové, 5 minut
_GLOCK = threading.Lock()


def _b64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def google_keys(force=False):
    now = time.time()
    with _GLOCK:
        if _JWKS["keys"] and (now - _JWKS["at"] < 3600 or (force and now - _JWKS["at"] < 60)):
            return _JWKS["keys"]
        data = json.loads(http_get(GOOGLE_JWKS_URL, timeout=8, limit=200_000))
        keys = {}
        for k in data.get("keys", []):
            if k.get("kty") == "RSA" and k.get("kid"):
                keys[k["kid"]] = rsa.RSAPublicNumbers(int.from_bytes(_b64u(k["e"]), "big"), int.from_bytes(_b64u(k["n"]), "big")).public_key()
        if not keys:
            raise ValueError("Google nevrátil klíče")
        _JWKS["keys"], _JWKS["at"] = keys, now
        return keys


def new_nonce(purpose, uid=None):
    now = time.time()
    with _GLOCK:
        for k in [k for k, v in NONCES.items() if v[0] < now]:
            NONCES.pop(k, None)
        if len(NONCES) > 2000:
            raise HTTPException(429, "Zkus to za chvíli.")
        n = secrets.token_urlsafe(24)
        NONCES[n] = (now + 300, purpose, uid)
        return n


def take_nonce(n, purpose, uid):
    with _GLOCK:
        v = NONCES.pop(n or "", None)
    if not v or v[0] < time.time() or v[1] != purpose or v[2] != uid:
        raise HTTPException(400, "Přihlášení přes Google vypršelo. Zkus to znovu.")


def verify_google_credential(token, purpose, uid=None):
    """Vrátí {sub, email}, jen když sedí podpis Googlu, vydavatel, naše aplikace, platnost, ověřený e-mail a jednorázový nonce."""
    try:
        h, p, sg = (token or "").split(".")
        header, claims, sig = json.loads(_b64u(h)), json.loads(_b64u(p)), _b64u(sg)
        if header.get("alg") != "RS256":
            raise ValueError("alg")
        key = google_keys().get(header.get("kid")) or google_keys(force=True).get(header.get("kid"))
        if not key:
            raise ValueError("kid")
        key.verify(sig, (h + "." + p).encode(), padding.PKCS1v15(), hashes.SHA256())
        now = time.time()
        if claims.get("iss") not in GOOGLE_ISS or claims.get("aud") != GOOGLE_CLIENT_ID:
            raise ValueError("iss/aud")
        if float(claims.get("exp", 0)) <= now or not (now - 600 < float(claims.get("iat", 0)) <= now + 120):
            raise ValueError("cas")
        if claims.get("email_verified") not in (True, "true") or not claims.get("sub") or not claims.get("email"):
            raise ValueError("claims")
        nonce = claims.get("nonce")
    except Exception:
        raise HTTPException(400, "Přihlášení přes Google se nepovedlo. Zkus to znovu.")
    take_nonce(nonce, purpose, uid)
    return {"sub": str(claims["sub"]), "email": str(claims["email"]).lower()}


def google_on():
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(404, "Přihlášení přes Google není zapnuté.")


def free_name(c, email):
    base = re.sub(r"[^\w .@-]", "", email.lower())[:40]
    if len(base) < 3:
        base = (base + "user")[:40]
    n = base
    while c.execute("SELECT 1 FROM users WHERE name = ?", (n,)).fetchone():
        n = base[:34] + "-" + secrets.token_hex(2)
    return n


class GoogleIn(BaseModel):
    credential: str = ""


@app.get("/api/auth/google/nonce", dependencies=[Depends(require_gate)])
def google_nonce(request: Request, purpose: str = "login", x_token: str = Header(default="")):
    google_on()
    key = "gn|" + client_ip(request)
    check_rate(key, 60)
    note_fail(key)
    if purpose not in ("login", "link", "reauth"):
        raise HTTPException(400, "Neplatný účel.")
    uid = None if purpose == "login" else current_user(request, x_token)
    return {"nonce": new_nonce(purpose, uid)}


@app.post("/api/auth/google", dependencies=[Depends(require_gate)])
def google_login(g: GoogleIn, request: Request):
    google_on()
    key = "gl|" + client_ip(request)
    check_rate(key, 10)
    try:
        info = verify_google_credential(g.credential, "login")
    except HTTPException:
        note_fail(key)
        audit("google_fail", request, "")
        time.sleep(1)
        raise
    if GOOGLE_ALLOWED and info["email"] not in GOOGLE_ALLOWED:
        audit("google_denied", request, "email=" + json.dumps(info["email"]))
        raise HTTPException(403, "Tento Google účet nemá povolený přístup.")
    with db() as c:
        u = c.execute("SELECT * FROM users WHERE google_sub = ?", (info["sub"],)).fetchone()
        created = False
        if u:
            uid, name = u["id"], u["name"]
        else:
            if REGISTRATION == "closed":
                audit("google_unlinked", request, "email=" + json.dumps(info["email"]))
                raise HTTPException(403, "Tento Google účet není propojený s žádným účtem. Přihlas se heslem a propoj ho v Profilu.")
            name, salt = free_name(c, info["email"]), secrets.token_hex(16)
            uid = c.execute("INSERT INTO users (name, pw, salt, iters, google_sub, email, pw_set) VALUES (?,?,?,?,?,?,0)",
                            (name, secrets.token_hex(32), salt, PBKDF2_ITERS, info["sub"], info["email"])).lastrowid
            if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1:
                c.execute("UPDATE entries SET user_id = ? WHERE user_id IS NULL", (uid,))
            created = True
        audit("google_login_ok", request, "name=" + json.dumps(name) + (" new" if created else ""))
        return {"token": new_session(c, uid), "name": name, "created": created}


@app.post("/api/auth/google/link")
def google_link(g: GoogleIn, request: Request, uid: int = Depends(current_user)):
    google_on()
    key = "gl|" + client_ip(request)
    check_rate(key, 10)
    try:
        info = verify_google_credential(g.credential, "link", uid)
    except HTTPException:
        note_fail(key)
        raise
    if GOOGLE_ALLOWED and info["email"] not in GOOGLE_ALLOWED:
        raise HTTPException(403, "Tento Google účet nemá povolený přístup.")
    with db() as c:
        if c.execute("SELECT 1 FROM users WHERE google_sub = ? AND id <> ?", (info["sub"], uid)).fetchone():
            raise HTTPException(409, "Tento Google účet už je propojený s jiným účtem.")
        c.execute("UPDATE users SET google_sub = ?, email = ? WHERE id = ?", (info["sub"], info["email"], uid))
    audit("google_linked", request, "uid=" + str(uid))
    return {"ok": True, "email": info["email"]}


@app.post("/api/auth/google/unlink")
def google_unlink(request: Request, uid: int = Depends(current_user)):
    with db() as c:
        u = _user_row(c, uid)
        if u["pw_set"] == 0:
            raise HTTPException(400, "Nejdřív si nastav heslo, jinak by ses nemohl přihlásit.")
        c.execute("UPDATE users SET google_sub = NULL, email = NULL WHERE id = ?", (uid,))
    audit("google_unlinked", request, "uid=" + str(uid))
    return {"ok": True}


@app.get("/api/account")
def account(uid: int = Depends(current_user)):
    with db() as c:
        u = _user_row(c, uid)
    return {"name": u["name"], "has_password": u["pw_set"] != 0,
            "google": {"configured": bool(GOOGLE_CLIENT_ID), "linked": bool(u["google_sub"]), "email": u["email"]}}


class PwChange(BaseModel):
    old: str = ""
    new: str = ""
    code: str = ""
    credential: str = ""


@app.post("/api/auth/password")
def change_password(t: PwChange, request: Request, uid: int = Depends(current_user), x_token: str = Header(default="")):
    key = "pw|" + str(uid)
    check_rate(key, 8)
    if not (8 <= len(t.new) <= 200):
        raise HTTPException(400, "Nové heslo musí mít 8 až 200 znaků.")

    def fail(msg):
        note_fail(key)
        audit("password_change_fail", request, "uid=" + str(uid))
        time.sleep(1)
        raise HTTPException(400, msg)

    with db() as c:
        u = _user_row(c, uid)
        if t.credential:  # zapomenuté heslo: potvrzení čerstvým přihlášením přes propojený Google
            google_on()
            if not u["google_sub"]:
                raise HTTPException(400, "Účet není propojený s Googlem.")
            try:
                info = verify_google_credential(t.credential, "reauth", uid)
            except HTTPException:
                note_fail(key)
                raise
            if info["sub"] != u["google_sub"]:
                fail("Tento Google účet není propojený s tvým účtem.")
        else:
            if u["pw_set"] == 0:
                raise HTTPException(400, "Účet zatím nemá heslo. Potvrď změnu přes Google.")
            if not (len(t.old) <= 1000 and secrets.compare_digest(hash_pw(t.old, u["salt"], u["iters"] or LEGACY_ITERS), u["pw"])):
                fail("Současné heslo nesedí.")
            if u["totp_on"] and not verify_second(c, u, t.code):
                fail("Kód z aplikace nesedí.")
            if t.old == t.new:
                raise HTTPException(400, "Nové heslo musí být jiné než současné.")
        salt = secrets.token_hex(16)
        c.execute("UPDATE users SET pw = ?, salt = ?, iters = ?, pw_set = 1 WHERE id = ?", (hash_pw(t.new, salt), salt, PBKDF2_ITERS, uid))
        c.execute("DELETE FROM sessions WHERE user_id = ? AND token <> ?", (uid, sess_hash(x_token)))
    audit("password_changed", request, "uid=" + str(uid))
    return {"ok": True}


# ---------- fáze 2: rychlé zadávání (nedávná jídla, kopie dne, recepty, paměť oprav) ----------
PER100 = ("kcal_per_100g", "protein_per_100g", "carbs_per_100g", "sugar_per_100g", "fat_per_100g", "fiber_per_100g", "satfat_per_100g", "salt_per_100g")


def clean_items(items):
    out = []
    for it in (items or [])[:60]:
        if not isinstance(it, dict):
            continue
        d = {"name": str(it.get("name", "")).strip()[:80] or "Surovina", "grams": min(max(to_float(it.get("grams")), 0.0), 20000.0)}
        for k in PER100:
            d[k] = min(max(to_float(it.get(k)), 0.0), 5000.0)
        if it.get("src"):
            d["src"] = str(it["src"])[:40]
        out.append(d)
    return out


def items_totals(items, mult=1.0):
    t = {"kcal": 0.0, "protein": 0.0, "carbs": 0.0, "sugar": 0.0, "fat": 0.0, "fiber": 0.0, "satfat": 0.0, "salt": 0.0}
    names = ("kcal", "protein", "carbs", "sugar", "fat", "fiber", "satfat", "salt")
    for it in items:
        g = to_float(it.get("grams")) / 100.0 * mult
        for n, k in zip(names, PER100):
            t[n] += to_float(it.get(k)) * g
    return t


def entry_insert(c, uid, day, ts, name, t, items, thumb=None, health=None):
    c.execute("INSERT INTO entries (day, ts, name, kcal, protein, carbs, sugar, fat, items, thumb, health, fav, fiber, satfat, salt, user_id) "
              "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (day, ts, name, t["kcal"], t["protein"], t["carbs"], t["sugar"], t["fat"], json.dumps(items, ensure_ascii=False), thumb, health, 0,
               t["fiber"], t["satfat"], t["salt"], uid))


@app.get("/api/recent")
def recent_meals(uid: int = Depends(current_user)):
    since = (date.today() - timedelta(days=21)).isoformat()
    with db() as c:
        rows = c.execute("SELECT * FROM entries WHERE user_id = ? AND day >= ? ORDER BY day DESC, ts DESC, id DESC LIMIT 400", (uid, since)).fetchall()
    seen, out = set(), []
    for r in rows:
        if r["name"] in seen:
            continue
        seen.add(r["name"])
        out.append(dict(r))
        if len(out) >= 25:
            break
    return {"items": out}


class CopyIn(BaseModel):
    from_day: str
    to_day: str
    ids: list[int] | None = None


@app.post("/api/meals/copy")
def copy_meals(b: CopyIn, uid: int = Depends(current_user)):
    fd, td = valid_day(b.from_day), valid_day(b.to_day)
    n = 0
    with db() as c:
        rows = c.execute("SELECT * FROM entries WHERE user_id = ? AND day = ? ORDER BY id LIMIT 60", (uid, fd)).fetchall()
        for r in rows:
            if b.ids is not None and r["id"] not in b.ids:
                continue
            c.execute("INSERT INTO entries (day, ts, name, kcal, protein, carbs, sugar, fat, items, thumb, health, fav, fiber, satfat, salt, user_id) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (td, r["ts"], r["name"], r["kcal"], r["protein"], r["carbs"], r["sugar"], r["fat"], r["items"], r["thumb"], r["health"], 0,
                       r["fiber"], r["satfat"], r["salt"], uid))
            n += 1
    return {"copied": n}


class RecipeIn(BaseModel):
    name: str
    portions: float = 1
    items: list[dict] = []


class RecipeAddIn(BaseModel):
    day: str | None = None
    portions: float = 1
    ts: str | None = None


def recipe_view(r):
    items = json.loads(r["items"] or "[]")
    per = items_totals(items, 1.0 / max(float(r["portions"]), 0.5))
    return {"id": r["id"], "name": r["name"], "portions": r["portions"], "items": items, "per_portion": {k: round(v, 1) for k, v in per.items()}}


@app.get("/api/recipes")
def list_recipes(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT * FROM recipes WHERE user_id = ? ORDER BY id DESC LIMIT 200", (uid,)).fetchall()
    return {"items": [recipe_view(r) for r in rows]}


@app.post("/api/recipes")
def create_recipe(b: RecipeIn, uid: int = Depends(current_user)):
    name = b.name.strip()[:80]
    items = clean_items(b.items)
    if not name:
        raise HTTPException(400, "Zadej název receptu.")
    if not items:
        raise HTTPException(400, "Recept potřebuje aspoň jednu surovinu.")
    portions = min(max(to_float(b.portions), 0.5), 100.0)
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM recipes WHERE user_id = ?", (uid,)).fetchone()[0] >= 200:
            raise HTTPException(400, "Máš už 200 receptů, nějaký smaž.")
        rid = c.execute("INSERT INTO recipes (user_id, name, portions, items, created) VALUES (?,?,?,?,?)",
                        (uid, name, portions, json.dumps(items, ensure_ascii=False), time.time())).lastrowid
    return {"id": rid}


@app.delete("/api/recipes/{rid}")
def delete_recipe(rid: int, uid: int = Depends(current_user)):
    with db() as c:
        c.execute("DELETE FROM recipes WHERE id = ? AND user_id = ?", (rid, uid))
    return {"ok": True}


@app.post("/api/recipes/{rid}/add")
def add_recipe(rid: int, b: RecipeAddIn, uid: int = Depends(current_user)):
    ts = b.ts or datetime.now().strftime("%H:%M")
    if not TS_RE.fullmatch(ts):
        raise HTTPException(400, "Neplatný čas.")
    day = valid_day(b.day) if b.day else date.today().isoformat()
    with db() as c:
        r = c.execute("SELECT * FROM recipes WHERE id = ? AND user_id = ?", (rid, uid)).fetchone()
        if not r:
            raise HTTPException(404, "Recept nenalezen.")
        k = min(max(to_float(b.portions), 0.25), 50.0) / max(float(r["portions"]), 0.5)
        items = json.loads(r["items"] or "[]")
        scaled = [{**it, "grams": round(to_float(it.get("grams")) * k, 1)} for it in items]
        entry_insert(c, uid, day, ts, r["name"], items_totals(items, k), scaled)
    return {"ok": True}


def norm_key(s):
    t = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in t if not unicodedata.combining(ch)).lower())[:40]


class CorrIn(BaseModel):
    items: list[dict] = []


@app.post("/api/corrections")
def add_corrections(b: CorrIn, uid: int = Depends(current_user)):
    n = 0
    with db() as c:
        for it in (b.items or [])[:20]:
            if not isinstance(it, dict):
                continue
            key, ai, usr = norm_key(it.get("name")), to_float(it.get("ai")), to_float(it.get("user"))
            if not key or not (3 <= ai <= 5000) or not (3 <= usr <= 5000):
                continue
            ratio = usr / ai
            if 0.92 < ratio < 1.08:
                continue
            c.execute("INSERT INTO corrections (user_id, key, name, ai, usr, ts) VALUES (?,?,?,?,?,?)", (uid, key, str(it.get("name"))[:80], ai, usr, time.time()))
            c.execute("DELETE FROM corrections WHERE user_id = ? AND key = ? AND id NOT IN "
                      "(SELECT id FROM corrections WHERE user_id = ? AND key = ? ORDER BY id DESC LIMIT 8)", (uid, key, uid, key))
            n += 1
        c.execute("DELETE FROM corrections WHERE user_id = ? AND id NOT IN (SELECT id FROM corrections WHERE user_id = ? ORDER BY id DESC LIMIT 400)", (uid, uid))
    return {"saved": n}


@app.get("/api/corrections")
def list_corrections(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT * FROM corrections WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(r["key"], []).append(r)
    out = []
    for key, rs in groups.items():
        ratios = [min(max(x["usr"] / x["ai"], 0.2), 5.0) for x in rs[:5]]
        out.append({"key": key, "name": rs[0]["name"], "n": len(rs), "ratio": round(statistics.median(ratios), 3)})
    return {"items": sorted(out, key=lambda x: -x["n"])}


@app.delete("/api/corrections")
def delete_corrections(key: str = "", uid: int = Depends(current_user)):
    with db() as c:
        if key:
            c.execute("DELETE FROM corrections WHERE user_id = ? AND key = ?", (uid, key[:40]))
        else:
            c.execute("DELETE FROM corrections WHERE user_id = ?", (uid,))
    return {"ok": True}


# ---------- nastavení, dotazník, cíle ----------
DEFAULT_GOALS = {"kcal": 2000, "protein": 125, "sugar": 50, "fat": 67, "water": 2000, "carbs": 250, "fiber": 30, "satfat": 20, "salt": 5}
GOAL_LIMITS = {"kcal": (800, 8000), "protein": (10, 500), "sugar": (0, 500), "fat": (10, 400), "water": (500, 8000),
               "carbs": (20, 800), "fiber": (5, 100), "satfat": (1, 150), "salt": (1, 20)}


def targets(p):
    """Doporučené denní cíle z údajů v dotazníku. Dospělí: Mifflin-St Jeor, do 18 let: rovnice WHO pro mládež (hubnutí je vypnuté)."""
    teen = p["age"] < 18
    goal = "maintain" if teen and p["goal"] == "lose" else p["goal"]
    if teen:
        bmr = (17.686 * p["weight"] + 658.2) if p["sex"] == "m" else (13.384 * p["weight"] + 692.6)
        floor = 1800 if p["sex"] == "m" else 1600
        prot_k = {"maintain": 1.3, "gain": 1.6}[goal]
    else:
        bmr = 10 * p["weight"] + 6.25 * p["height"] - 5 * p["age"] + (5 if p["sex"] == "m" else -161)
        floor = 1500 if p["sex"] == "m" else 1200
        prot_k = {"lose": 2.0, "maintain": 1.6, "gain": 1.8}[goal]
    adj = {"lose": 0.85, "maintain": 1.0, "gain": 1.1}[goal]
    kcal = max(floor, bmr * p["activity"] * adj)
    prot = p["weight"] * prot_k
    fat = kcal * 0.28 / 9
    carbs = max(50.0, (kcal - prot * 4 - fat * 9) / 4)
    return {"kcal": int(round(kcal / 10) * 10), "protein": int(round(prot)), "fat": int(round(fat)),
            "sugar": int(round(kcal * 0.10 / 4)), "water": int(min(4000, max(1500, round(p["weight"] * 35 / 250) * 250))),
            "carbs": int(round(carbs)), "fiber": int(min(38, max(20, round(kcal * 14 / 1000)))),
            "satfat": int(round(kcal * 0.10 / 9)), "salt": 5}


def clean_profile(pr):
    try:
        out = {"sex": "f" if pr.get("sex") == "f" else "m", "age": float(pr.get("age")), "height": float(pr.get("height")),
               "weight": float(pr.get("weight")), "activity": float(pr.get("activity")), "goal": pr.get("goal")}
    except (TypeError, ValueError):
        raise HTTPException(400, "Vyplň věk, výšku a váhu čísly.")
    if not (14 <= out["age"] <= 100):
        raise HTTPException(400, "Věk musí být 14 až 100 let.")
    if not (120 <= out["height"] <= 230):
        raise HTTPException(400, "Výška musí být 120 až 230 cm.")
    if not (30 <= out["weight"] <= 250):
        raise HTTPException(400, "Váha musí být 30 až 250 kg.")
    if out["activity"] not in (1.2, 1.375, 1.55, 1.725):
        raise HTTPException(400, "Vyber úroveň aktivity.")
    if out["goal"] not in ("lose", "maintain", "gain"):
        raise HTTPException(400, "Vyber cíl.")
    if out["age"] < 18 and out["goal"] == "lose":
        out["goal"] = "maintain"
    return out


def load_settings(uid):
    with db() as c:
        r = c.execute("SELECT settings FROM users WHERE id = ?", (uid,)).fetchone()
    try:
        return json.loads(r["settings"] or "{}") if r else {}
    except ValueError:
        return {}


def save_settings(uid, st):
    with db() as c:
        c.execute("UPDATE users SET settings = ? WHERE id = ?", (json.dumps(st), uid))


def settings_view(st):
    prof = st.get("profile")
    rec = targets(prof) if prof else None
    custom = {k: v for k, v in (st.get("custom") or {}).items() if k in DEFAULT_GOALS}
    return {**DEFAULT_GOALS, **(rec or {}), **custom, "glass": st.get("glass", 250), "profile": prof, "recommended": rec, "custom": custom}


@app.get("/api/settings")
def get_settings(uid: int = Depends(current_user)):
    return settings_view(load_settings(uid))


@app.put("/api/profile")
def put_profile(data: dict, uid: int = Depends(current_user)):
    st = load_settings(uid)
    st["profile"] = clean_profile(data)
    st["custom"] = {}
    save_settings(uid, st)
    return settings_view(st)


@app.put("/api/settings")
def put_settings(data: dict, uid: int = Depends(current_user)):
    st = load_settings(uid)
    custom = dict(st.get("custom") or {})
    for k, v in (data.get("custom") or {}).items():
        if k not in DEFAULT_GOALS:
            continue
        n = to_float(v)
        lo, hi = GOAL_LIMITS[k]
        if n <= 0:
            custom.pop(k, None)
        else:
            custom[k] = int(round(min(hi, max(lo, n))))
    st["custom"] = custom
    if "glass" in data:
        st["glass"] = int(min(1000, max(50, to_float(data.get("glass")) or 250)))
    save_settings(uid, st)
    return settings_view(st)


@app.post("/api/settings/reset")
def reset_settings(uid: int = Depends(current_user)):
    st = load_settings(uid)
    st["custom"] = {}
    save_settings(uid, st)
    return settings_view(st)


# ---------- AI poskytovatelé po účtech ----------
class ProviderIn(BaseModel):
    id: int | None = None
    name: str
    base_url: str
    api_key: str = ""
    model: str
    timeout: float = 35


def check_public_url(url):
    """Server smí volat jen veřejné https adresy (ne domácí síť, localhost ani cloudová metadata)."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise ValueError("Adresa API musí začínat https://")
    if ALLOW_PRIVATE_PROVIDERS:
        return
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise ValueError("Adresu API se nepodařilo najít (DNS).")
    for inf in infos:
        ip = ipaddress.ip_address(inf[4][0].split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise ValueError("Adresa API míří do soukromé nebo lokální sítě, to není povolené.")


def key_hint(k):
    return "bez klíče" if k.lower() in ("anonymous", "none") else "…" + k[-4:]


def decrypt(s):
    try:
        return FERNET.decrypt(s.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def user_providers(uid):
    with db() as c:
        rows = c.execute("SELECT * FROM providers WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    out = []
    for r in rows:
        key = decrypt(r["api_key"])
        if key:
            out.append({"id": r["id"], "name": r["name"], "base_url": r["base_url"], "api_key": key, "model": r["model"], "timeout": r["timeout"] or 35})
    return out


def effective_providers(uid):
    provs = user_providers(uid)
    return provs if provs or not SHARED_AI else ENV_PROVIDERS


@app.get("/api/providers")
def list_providers(uid: int = Depends(current_user)):
    return {"items": [{"id": p["id"], "name": p["name"], "base_url": p["base_url"], "model": p["model"], "timeout": p["timeout"],
                       "hint": key_hint(p["api_key"])} for p in user_providers(uid)],
            "shared": bool(SHARED_AI and ENV_PROVIDERS)}


@app.post("/api/providers")
def save_provider(p: ProviderIn, uid: int = Depends(current_user)):
    name, url, model = p.name.strip()[:40], p.base_url.strip(), ",".join(x.strip() for x in p.model.split(",") if x.strip())
    if not name or not model or not url:
        raise HTTPException(400, "Vyplň název, adresu API (začíná https://) a modely.")
    if len(url) > 300 or len(model) > 300 or len(p.api_key) > 500:
        raise HTTPException(400, "Některá hodnota je příliš dlouhá.")
    try:
        check_public_url(url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    timeout = min(180.0, max(10.0, p.timeout or 35))
    with db() as c:
        if p.id:
            old = c.execute("SELECT api_key FROM providers WHERE id = ? AND user_id = ?", (p.id, uid)).fetchone()
            if not old:
                raise HTTPException(404, "Poskytovatel nenalezen")
            enc = FERNET.encrypt(p.api_key.strip().encode()).decode() if p.api_key.strip() else old["api_key"]
            c.execute("UPDATE providers SET name=?, base_url=?, api_key=?, model=?, timeout=? WHERE id=? AND user_id=?", (name, url, enc, model, timeout, p.id, uid))
        else:
            if not p.api_key.strip():
                raise HTTPException(400, "Vyplň API klíč (u poskytovatele bez klíče napiš anonymous).")
            if c.execute("SELECT COUNT(*) FROM providers WHERE user_id = ?", (uid,)).fetchone()[0] >= 10:
                raise HTTPException(400, "Nejvýše 10 poskytovatelů na účet.")
            c.execute("INSERT INTO providers (user_id, name, base_url, api_key, model, timeout) VALUES (?,?,?,?,?,?)",
                      (uid, name, url, FERNET.encrypt(p.api_key.strip().encode()).decode(), model, timeout))
    return {"ok": True}


@app.delete("/api/providers/{pid}")
def delete_provider(pid: int, uid: int = Depends(current_user)):
    with db() as c:
        c.execute("DELETE FROM providers WHERE id = ? AND user_id = ?", (pid, uid))
    return {"ok": True}


@app.post("/api/providers/{pid}/test")
def test_provider(pid: int, uid: int = Depends(current_user)):
    p = next((x for x in user_providers(uid) if x["id"] == pid), None)
    if not p:
        raise HTTPException(404, "Poskytovatel nenalezen")
    models = [m.strip() for m in p["model"].split(",") if m.strip()]

    def one(model):
        t = time.time()
        try:
            r = ask({**p, "model": model}, TEST_B64, "Jakou barvu má tento obrázek? Odpověz jedním slovem.", lambda s: {"text": s.strip()[:40]})
            return {"model": model, "ok": True, "sec": round(time.time() - t, 1), "text": r["text"]}
        except Exception as e:
            return {"model": model, "ok": False, "sec": round(time.time() - t, 1), "error": str(e)[:160]}

    ex = ThreadPoolExecutor(max(1, len(models)))
    futs = [ex.submit(one, m) for m in models]
    done, _ = wait(futs, timeout=p["timeout"] + 10)
    ex.shutdown(wait=False, cancel_futures=True)
    return {"results": [f.result() if f in done else {"model": m, "ok": False, "error": "časový limit"} for f, m in zip(futs, models)]}


# ---------- analýza jídla (více modelů, předběžný výsledek, databáze) ----------
def parse_model_output(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("Odpověď modelu neobsahuje JSON")
    data = json.loads(m.group(0))
    items = [{"name": str(i.get("name", "?")).strip()[:40], "grams": to_float(i.get("grams")),
              "kcal_per_100g": to_float(i.get("kcal_per_100g")), "protein_per_100g": to_float(i.get("protein_per_100g")),
              "carbs_per_100g": to_float(i.get("carbs_per_100g")), "sugar_per_100g": to_float(i.get("sugar_per_100g")),
              "fat_per_100g": to_float(i.get("fat_per_100g")), "fiber_per_100g": to_float(i.get("fiber_per_100g")),
              "satfat_per_100g": to_float(i.get("satfat_per_100g")), "salt_per_100g": min(to_float(i.get("salt_per_100g")), 100.0),
              "db_query": str(i.get("db_query", ""))[:80]}
             for i in data.get("items", [])]
    for it in items:
        if it["carbs_per_100g"] > 0:
            it["sugar_per_100g"] = min(it["sugar_per_100g"], it["carbs_per_100g"])
        it["satfat_per_100g"] = min(it["satfat_per_100g"], it["fat_per_100g"])
    return {"items": items, "note": str(data.get("note", "")), "health": min(10.0, to_float(data.get("health_score"))),
            "need_more": str(data.get("need_more") or "").strip()[:200]}


def total(r):
    return sum(i["kcal_per_100g"] * i["grams"] / 100 for i in r["items"])


def prep_image(f):
    raw = f.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "Fotka je příliš velká.")
    try:
        im = Image.open(io.BytesIO(raw))
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("příliš velké rozlišení")
        img = ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        raise HTTPException(400, "Soubor se nepodařilo načíst jako obrázek")
    img.thumbnail((900, 900))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    th = img.copy()
    th.thumbnail((720, 720))
    tb = io.BytesIO()
    th.save(tb, "JPEG", quality=78)
    return base64.b64encode(buf.getvalue()).decode(), "data:image/jpeg;base64," + base64.b64encode(tb.getvalue()).decode()


def ask(p, b64, prompt, parser=None):
    """Zeptá se poskytovatele. V p["model"] může být seznam modelů oddělený čárkou (zkouší se popořadě)."""
    parser = parser or parse_model_output
    if not p.get("trusted"):
        check_public_url(p["base_url"])
    from openai import DefaultHttpxClient
    hooks = {"request": [lambda r: r.headers.pop("authorization", None)]} if p["api_key"].lower() in ("anonymous", "none") else {}
    extra = {"http_client": DefaultHttpxClient(follow_redirects=False, event_hooks=hooks)}
    client = OpenAI(base_url=p["base_url"], api_key=p["api_key"], timeout=p.get("timeout") or 35, max_retries=0, **extra)
    content = [{"type": "text", "text": prompt}]
    for im in (b64 if isinstance(b64, list) else ([b64] if b64 else [])):
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{im}"}})
    errs = []
    for model in [x.strip() for x in p["model"].split(",") if x.strip()]:
        kw = {}
        if "gpt-4" in model:
            kw["temperature"] = 0.2
        elif model.startswith("gemini"):
            kw["reasoning_effort"] = "low"
        for attempt in range(3):
            try:
                resp = client.chat.completions.create(model=model, messages=[{"role": "user", "content": content}], **kw)
                if isinstance(resp, str):
                    raise ValueError(f"adresa {p['base_url']} nevrací JSON (je to adresa API, ne webové stránky?): {resp[:50]!r}")
                r = parser(resp.choices[0].message.content or "")
                r["model"] = model
                return r
            except Exception as e:
                if "reasoning_effort" in kw and "reasoning" in str(e).lower():
                    kw.pop("reasoning_effort")
                    continue
                if attempt < 2 and ("503" in str(e) or "high demand" in str(e) or "overloaded" in str(e).lower()):
                    time.sleep(2 + attempt * 2)
                    continue
                errs.append(f"{model}: {str(e)[:90]}")
                print("Model", model, "selhal:", e)
                break
    raise Exception("; ".join(errs))


def consensus(ok):
    """Z více modelů: vyřadí extrémního odlehlého, průměruje hmotnost porce, vrátí seznam surovin nejbližší průměru."""
    tots = [total(r) for _, r in ok]
    if len(ok) >= 3:
        med = sorted(tots)[len(tots) // 2]
        far = max(range(len(tots)), key=lambda i: abs(tots[i] - med))
        if med > 0 and abs(tots[far] - med) / med > 0.3:
            ok = [x for i, x in enumerate(ok) if i != far]
            tots = [t for i, t in enumerate(tots) if i != far]
    mean = sum(tots) / len(tots)
    base = min(ok, key=lambda x: abs(total(x[1]) - mean))[1]
    gs = [sum(i["grams"] for i in r["items"]) for _, r in ok]
    bg = sum(i["grams"] for i in base["items"])
    k = min(1.6, max(0.6, (sum(gs) / len(gs)) / bg)) if bg > 0 else 1
    for i in base["items"]:
        i["grams"] = round(i["grams"] * k)
    return ok, base


_usda_cache = {}


def usda_cached(q, types, size):
    k = (q.lower(), types, size)
    if k not in _usda_cache:
        _usda_cache[k] = search_usda(q, types, size)
    return _usda_cache[k]


def db_verify(items):
    """AI určí, co to je; hodnoty na 100 g se (když se najde shoda) vezmou z databáze USDA."""
    def one(it):
        q = it.get("db_query", "").strip()
        ai = it["kcal_per_100g"]
        if len(q) < 3 or ai <= 0:
            return
        try:
            cands = usda_cached(q, "Foundation,SR Legacy", 5)
        except Exception:
            return
        best = None
        for c in cands:
            if c["kcal_per_100g"] > 0:
                r = c["kcal_per_100g"] / ai
                if 0.6 <= r <= 1.7 and (best is None or abs(r - 1) < abs(best[0] - 1)):
                    best = (r, c)
        if best:
            for k in ("kcal_per_100g", "protein_per_100g", "carbs_per_100g", "sugar_per_100g", "fat_per_100g"):
                if k == "sugar_per_100g" and not best[1].get(k) and it.get(k, 0) >= 1:
                    continue
                it[k] = best[1].get(k, 0)
            for k in ("fiber_per_100g", "satfat_per_100g", "salt_per_100g"):
                if best[1].get(k) is not None:
                    it[k] = best[1][k]
            it["src"] = "USDA"
    ex = ThreadPoolExecutor(max(1, len(items)))
    wait([ex.submit(one, it) for it in items], timeout=8)
    ex.shutdown(wait=False, cancel_futures=True)


def build(ok, errors, empty, thumb, pending, n_prov):
    info = {"failed": errors, "configured": n_prov, "pending": pending}
    if not ok:
        return {"items": [], "note": "", "thumb": thumb, "health": 0, "estimates": [], "spread": None, "need_more": "", **info}
    ok = copy.deepcopy(ok)
    all_tots = [total(r) for _, r in ok]
    mean_all = sum(all_tots) / len(all_tots)
    spread = (max(all_tots) - min(all_tots)) / mean_all if len(ok) > 1 and mean_all > 0 else None
    kept, base = consensus(ok)
    db_verify(base["items"])
    needs = [r.get("need_more", "") for _, r in kept if r.get("need_more")]
    need_more = needs[0] if needs and len(needs) * 2 >= len(kept) else ""
    return {"items": base["items"], "note": base["note"], "need_more": need_more, "thumb": thumb, "health": sum(r["health"] for _, r in kept) / len(kept),
            "estimates": [round(t) for t in all_tots], "spread": spread, "models": [n for n, _ in kept],
            "verified": sum(1 for i in base["items"] if i.get("src")), **info}


def run_job(job, provs, b64, prompt, thumb):
    try:
        ex = ThreadPoolExecutor(len(provs))
        pend = {ex.submit(ask, p, b64, prompt): p for p in provs}
        ok, errors, empty = [], [], False
        t0, first = time.time(), None
        hard = max(p.get("timeout") or 35 for p in provs) + 5
        while pend:
            limit = hard if first is None else min(hard, (first - t0) + 40)
            left = t0 + limit - time.time()
            if left <= 0:
                break
            done, _ = wait(list(pend), timeout=left, return_when=FIRST_COMPLETED)
            if not done:
                break
            for f in done:
                p = pend.pop(f)
                try:
                    r = f.result()
                    if r["items"]:
                        ok.append((p["name"], r))
                        first = first or time.time()
                    else:
                        empty = True
                except Exception as e:
                    errors.append(f"{p['name']}: {str(e)[:200]}")
            if ok and pend:
                job["result"] = build(ok, errors, empty, thumb, len(pend), len(provs))
                job["v"] += 1
        for p in pend.values():
            errors.append(f"{p['name']}: časový limit")
        ex.shutdown(wait=False, cancel_futures=True)
        job["result"] = build(ok, errors, empty, thumb, 0, len(provs))
        job["v"] += 1
        if not ok and not empty:
            job["error"] = "Žádný model neodpověděl. " + " | ".join(errors)
    except Exception as e:
        job["error"] = str(e)[:300]
    job["done"] = True


def start_job(b64, prompt, thumb, lang, uid):
    provs = effective_providers(uid)
    if not provs:
        raise HTTPException(409, "Nemáš nastavený žádný AI klíč. Přidej ho v Nastavení.")
    now = time.time()
    for k in [k for k, j in JOBS.items() if now - j["t"] > 900]:
        JOBS.pop(k, None)
    if len(JOBS) > 200 or sum(1 for j in JOBS.values() if j["uid"] == uid and not j["done"]) >= 3:
        raise HTTPException(429, "Příliš mnoho běžících analýz, počkej chvíli.")
    today = date.today().isoformat()
    for k in [k for k in USAGE if k[1] != today]:
        USAGE.pop(k, None)
    day_key = (uid, today)
    USAGE[day_key] = USAGE.get(day_key, 0) + 1
    if USAGE[day_key] > int(os.getenv("DAILY_LIMIT", "60") or 60):
        raise HTTPException(429, "Denní limit analýz byl vyčerpán.")
    if lang in LANG_NAMES:
        ln = LANG_NAMES[lang]
        prompt = (prompt.replace("krátký název česky", f"short name in {ln}").replace("krátká poznámka o nejistotě odhadu", f"short note about the uncertainty (in {ln})")
                  .replace("jednu krátkou větu česky", f"one short sentence in {ln}"))
    jid = secrets.token_urlsafe(8)
    job = {"t": now, "uid": uid, "done": False, "result": None, "error": None, "v": 0}
    JOBS[jid] = job
    threading.Thread(target=run_job, args=(job, provs, b64, prompt, thumb), daemon=True).start()
    return {"job": jid}


@app.get("/api/job/{jid}")
def get_job(jid: str, uid: int = Depends(current_user)):
    j = JOBS.get(jid)
    if not j or j["uid"] != uid:
        raise HTTPException(404, "Úloha nenalezena")
    return {"done": j["done"], "result": j["result"], "error": j["error"], "v": j["v"]}


@app.post("/api/analyze")
def analyze(photo: UploadFile = File(...), extra: list[UploadFile] | None = File(None), hint: str = Form(""), lang: str = Form("cs"),
            uid: int = Depends(current_user)):
    b64, thumb = prep_image(photo.file)
    imgs = [b64] + [prep_image(f.file)[0] for f in (extra or [])[:4]]
    prompt = PROMPT + (f"\n\nUpřesnění od uživatele (ber v potaz): {hint[:300]}" if hint else "")
    if len(imgs) > 1:
        prompt += f"\n\nPřiloženo je {len(imgs)} fotek téhož jídla (první je hlavní, ostatní jsou ingredience nebo jiný úhel). Použij je všechny a need_more nech prázdné, pokud už jídlo poznáš."
    return start_job(imgs if len(imgs) > 1 else b64, prompt, thumb, lang, uid)


@app.post("/api/analyze_text")
def analyze_text(data: dict, uid: int = Depends(current_user)):
    text = str(data.get("text", "")).strip()[:500]
    if len(text) < 3:
        raise HTTPException(400, "Napiš, co jsi jedl.")
    return start_job(None, PROMPT_TEXT + f"\n\nPopis jídla od uživatele: {text}", None, str(data.get("lang", "cs")), uid)


def parse_label(text):
    mt = re.search(r"\{.*\}", text, re.S)
    if not mt:
        raise ValueError("Odpověď neobsahuje JSON")
    d = json.loads(mt.group(0))
    carbs = to_float(d.get("carbs_per_100g"))
    sugar = to_float(d.get("sugar_per_100g"))
    return {"name": str(d.get("name") or "Produkt z etikety").strip()[:50], "grams": to_float(d.get("grams")) or 100,
            "kcal_per_100g": to_float(d.get("kcal_per_100g")), "protein_per_100g": to_float(d.get("protein_per_100g")),
            "carbs_per_100g": carbs, "sugar_per_100g": min(sugar, carbs) if carbs > 0 else sugar,
            "fat_per_100g": to_float(d.get("fat_per_100g")), "fiber_per_100g": to_float(d.get("fiber_per_100g")),
            "satfat_per_100g": to_float(d.get("satfat_per_100g")), "salt_per_100g": min(to_float(d.get("salt_per_100g")), 100.0), "src": "etiketa"}


@app.post("/api/analyze_label")
def analyze_label(photo: UploadFile = File(...), uid: int = Depends(current_user)):
    provs = effective_providers(uid)
    if not provs:
        raise HTTPException(409, "Nemáš nastavený žádný AI klíč. Přidej ho v Nastavení.")
    b64, thumb = prep_image(photo.file)
    errors = []
    for p in provs:
        try:
            it = ask(p, b64, LABEL_PROMPT, parse_label)
            if it["kcal_per_100g"] > 0:
                return {"item": it, "thumb": thumb}
        except Exception as e:
            errors.append(f"{p['name']}: {str(e)[:100]}")
    raise HTTPException(422, "Etiketu se nepodařilo přečíst. Vyfoť ji ostře a celou. " + " | ".join(errors))


# ---------- deník ----------
class MealIn(BaseModel):
    day: str | None = None
    name: str
    kcal: float
    protein: float
    carbs: float
    fat: float
    items: list[dict] = []
    thumb: str | None = None
    health: float | None = None
    fav: int | None = None
    ts: str | None = None
    sugar: float | None = None
    fiber: float | None = None
    satfat: float | None = None
    salt: float | None = None


DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TS_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
THUMB_RE = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


def valid_day(d):
    if not isinstance(d, str) or not DAY_RE.fullmatch(d):
        raise HTTPException(400, "Neplatné datum.")
    try:
        date.fromisoformat(d)
    except ValueError:
        raise HTTPException(400, "Neplatné datum.")
    return d


def clean_meal(m):
    """Ověří a ořízne data jídla (náhled musí být obrázek, čas HH:MM, rozumné hodnoty)."""
    thumb = m.thumb or None
    if thumb is not None and (len(thumb) > 400_000 or not THUMB_RE.fullmatch(thumb)):
        raise HTTPException(400, "Neplatný náhled.")
    ts = m.ts or None
    if ts is not None and not TS_RE.fullmatch(ts):
        raise HTTPException(400, "Neplatný čas.")
    items = json.dumps(m.items[:60], ensure_ascii=False)
    if len(items) > 40_000:
        raise HTTPException(400, "Příliš dlouhý seznam surovin.")
    return {"day": valid_day(m.day) if m.day else date.today().isoformat(), "ts": ts, "name": m.name.strip()[:120] or "Jídlo",
            "kcal": min(to_float(m.kcal), 20000.0), "protein": min(to_float(m.protein), 2000.0), "carbs": min(to_float(m.carbs), 5000.0),
            "sugar": min(to_float(m.sugar), 5000.0), "fat": min(to_float(m.fat), 2000.0), "items": items,
            "fiber": min(to_float(m.fiber), 1000.0), "satfat": min(to_float(m.satfat), 1000.0), "salt": min(to_float(m.salt), 200.0), "thumb": thumb,
            "health": None if m.health is None else min(10.0, to_float(m.health)), "fav": int(bool(m.fav))}


@app.post("/api/meals")
def add_meal(m: MealIn, uid: int = Depends(current_user)):
    d = clean_meal(m)
    with db() as c:
        c.execute("INSERT INTO entries (day, ts, name, kcal, protein, carbs, sugar, fat, items, thumb, health, fav, fiber, satfat, salt, user_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (d["day"], d["ts"] or datetime.now().strftime("%H:%M"), d["name"], d["kcal"], d["protein"], d["carbs"],
                   d["sugar"], d["fat"], d["items"], d["thumb"], d["health"], d["fav"], d["fiber"], d["satfat"], d["salt"], uid))
    return {"ok": True}


@app.put("/api/meals/{meal_id}")
def update_meal(meal_id: int, m: MealIn, uid: int = Depends(current_user)):
    d = clean_meal(m)
    with db() as c:
        c.execute("UPDATE entries SET name=?, ts=COALESCE(?, ts), kcal=?, protein=?, carbs=?, sugar=?, fat=?, items=?, thumb=COALESCE(?, thumb), health=?, fav=?, fiber=?, satfat=?, salt=? WHERE id=? AND user_id=?",
                  (d["name"], d["ts"], d["kcal"], d["protein"], d["carbs"], d["sugar"], d["fat"], d["items"], d["thumb"], d["health"], d["fav"], d["fiber"], d["satfat"], d["salt"], meal_id, uid))
        if not d["fav"]:
            c.execute("UPDATE entries SET fav = 0 WHERE user_id = ? AND name = ?", (uid, d["name"]))
    return {"ok": True}


@app.get("/api/meals")
def list_meals(day: str | None = None, uid: int = Depends(current_user)):
    day = valid_day(day) if day else date.today().isoformat()
    with db() as c:
        rows = c.execute("SELECT * FROM entries WHERE day = ? AND user_id = ? ORDER BY id DESC", (day, uid)).fetchall()
    return {"day": day, "items": [dict(r) for r in rows]}


@app.delete("/api/meals/{meal_id}")
def delete_meal(meal_id: int, uid: int = Depends(current_user)):
    with db() as c:
        c.execute("DELETE FROM entries WHERE id = ? AND user_id = ?", (meal_id, uid))
    return {"ok": True}


@app.get("/api/days")
def days(start: str, end: str, uid: int = Depends(current_user)):
    valid_day(start)
    valid_day(end)
    with db() as c:
        rows = c.execute("SELECT day, SUM(kcal) kcal, SUM(protein) protein, SUM(carbs) carbs, COALESCE(SUM(sugar), 0) sugar, SUM(fat) fat, COALESCE(SUM(fiber), 0) fiber, COALESCE(SUM(satfat), 0) satfat, COALESCE(SUM(salt), 0) salt FROM entries "
                         "WHERE user_id = ? AND day BETWEEN ? AND ? GROUP BY day", (uid, start, end)).fetchall()
    return {"days": {r["day"]: dict(r) for r in rows}}


@app.get("/api/favorites")
def favorites(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT * FROM entries WHERE user_id = ? AND fav = 1 AND id IN (SELECT MAX(id) FROM entries WHERE user_id = ? AND fav = 1 GROUP BY name) "
                         "ORDER BY id DESC LIMIT 50", (uid, uid)).fetchall()
    return {"items": [dict(r) for r in rows]}


@app.delete("/api/favorites/{meal_id}")
def remove_favorite(meal_id: int, uid: int = Depends(current_user)):
    with db() as c:
        r = c.execute("SELECT name FROM entries WHERE id = ? AND user_id = ?", (meal_id, uid)).fetchone()
        if r:
            c.execute("UPDATE entries SET fav = 0 WHERE user_id = ? AND name = ?", (uid, r["name"]))
    return {"ok": True}


@app.get("/api/water")
def get_water(day: str | None = None, uid: int = Depends(current_user)):
    with db() as c:
        s = c.execute("SELECT COALESCE(SUM(ml), 0) s FROM water WHERE user_id = ? AND day = ?", (uid, valid_day(day) if day else date.today().isoformat())).fetchone()["s"]
    return {"ml": max(0, s)}


@app.post("/api/water")
def add_water(data: dict, uid: int = Depends(current_user)):
    day = valid_day(data.get("day")) if data.get("day") else date.today().isoformat()
    try:
        ml = int(max(-2000, min(2000, float(data.get("ml", 0)))))
    except (TypeError, ValueError):
        ml = 0
    with db() as c:
        cur = c.execute("SELECT COALESCE(SUM(ml), 0) s FROM water WHERE user_id = ? AND day = ?", (uid, day)).fetchone()["s"]
        if ml < 0:
            ml = -min(max(cur, 0), -ml)
        if ml:
            c.execute("INSERT INTO water (user_id, day, ml) VALUES (?,?,?)", (uid, day, ml))
    return {"ml": max(0, cur + ml)}


def csv_safe(s):
    s = str(s)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@app.get("/api/export")
def export(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT day, ts, name, kcal, protein, carbs, sugar, fat, fiber, satfat, salt FROM entries WHERE user_id = ? ORDER BY day, id", (uid,)).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["den", "cas", "jidlo", "kcal", "bilkoviny_g", "sacharidy_g", "cukry_g", "tuky_g", "vlaknina_g", "nasycene_tuky_g", "sul_g"])
    for r in rows:
        w.writerow([r["day"], r["ts"], csv_safe(r["name"])] + [round(r[k] or 0, 1) for k in ("kcal", "protein", "carbs", "sugar", "fat", "fiber", "satfat", "salt")])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8")


# ---------- úplná záloha: export a import ----------
BACKUP_FORMAT = 1


@app.get("/api/export/full")
def export_full(photos: int = 1, uid: int = Depends(current_user)):
    """Záloha všech dat účtu do JSON: jídla (i s náhledy, photos=0 je vynechá), voda, recepty, naučené porce, cíle.
    Nikdy neobsahuje heslo, AI klíče, 2FA ani relace."""
    st = load_settings(uid)
    with db() as c:
        meals = c.execute("SELECT day, ts, name, kcal, protein, carbs, sugar, fat, fiber, satfat, salt, items, thumb, health, fav "
                          "FROM entries WHERE user_id = ? ORDER BY day, id", (uid,)).fetchall()
        water = c.execute("SELECT day, SUM(ml) ml FROM water WHERE user_id = ? GROUP BY day HAVING SUM(ml) > 0 ORDER BY day", (uid,)).fetchall()
        recipes = c.execute("SELECT name, portions, items FROM recipes WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
        corr = c.execute("SELECT name, ai, usr, ts FROM corrections WHERE user_id = ? ORDER BY id", (uid,)).fetchall()

    def parse(t):
        try:
            v = json.loads(t or "[]")
            return v if isinstance(v, list) else []
        except ValueError:
            return []
    out = {"app": "sousto", "format": BACKUP_FORMAT, "exported": datetime.now().isoformat(timespec="seconds"),
           "settings": {k: st[k] for k in ("profile", "custom", "glass") if k in st},
           "meals": [{**{k: r[k] for k in ("day", "ts", "name", "kcal", "protein", "carbs", "sugar", "fat", "fiber", "satfat", "salt", "health", "fav")},
                      "items": parse(r["items"]), "thumb": r["thumb"] if photos else None} for r in meals],
           "water": [{"day": r["day"], "ml": r["ml"]} for r in water],
           "recipes": [{"name": r["name"], "portions": r["portions"], "items": parse(r["items"])} for r in recipes],
           "corrections": [{"name": r["name"], "ai": r["ai"], "usr": r["usr"], "ts": r["ts"]} for r in corr]}
    return Response(json.dumps(out, ensure_ascii=False), media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sousto-backup-' + date.today().isoformat() + '.json"', "Cache-Control": "no-store"})


@app.post("/api/import")
def import_full(data: dict, request: Request, uid: int = Depends(current_user)):
    """Obnova ze zálohy. Nic nemaže: jídla se přidají (duplicity se přeskočí), voda jen za dny bez záznamu, recept se stejným
    názvem se přeskočí, cíle se převezmou jen do účtu, který žádné nemá. Každá položka se ověřuje jako při běžném přidání."""
    key = "imp|" + str(uid)
    check_rate(key, 6)
    note_fail(key)
    if not isinstance(data, dict) or data.get("app") != "sousto" or data.get("format") != BACKUP_FORMAT:
        raise HTTPException(400, "Toto není záloha ze Sousta.")

    def lst(name, limit):
        v = data.get(name, [])
        if not isinstance(v, list):
            raise HTTPException(400, "Záloha je poškozená.")
        if len(v) > limit:
            raise HTTPException(400, "Záloha je příliš velká.")
        return v
    meals, water, recipes, corr = lst("meals", 50_000), lst("water", 20_000), lst("recipes", 200), lst("corrections", 400)
    n = {"meals": 0, "duplicates": 0, "invalid": 0, "water_days": 0, "recipes": 0, "corrections": 0}
    with db() as c:
        have = {(r[0], r[1], r[2], round(r[3] or 0, 1)) for r in c.execute("SELECT day, ts, name, kcal FROM entries WHERE user_id = ?", (uid,))}
        for x in meals:
            try:
                if not isinstance(x, dict) or not isinstance(x.get("day"), str):
                    raise ValueError("meal")
                th, ts = x.get("thumb"), x.get("ts")
                d = clean_meal(MealIn(day=x["day"], name=str(x.get("name") or ""), kcal=to_float(x.get("kcal")), protein=to_float(x.get("protein")),
                                      carbs=to_float(x.get("carbs")), fat=to_float(x.get("fat")), sugar=to_float(x.get("sugar")),
                                      fiber=to_float(x.get("fiber")), satfat=to_float(x.get("satfat")), salt=to_float(x.get("salt")),
                                      items=clean_items(x["items"]) if isinstance(x.get("items"), list) else [],
                                      thumb=th if isinstance(th, str) and th else None, ts=ts if isinstance(ts, str) else None,
                                      health=None if x.get("health") is None else to_float(x.get("health")), fav=1 if x.get("fav") else 0))
            except Exception:
                n["invalid"] += 1
                continue
            d["ts"] = d["ts"] or "12:00"
            sig = (d["day"], d["ts"], d["name"], round(d["kcal"], 1))
            if sig in have:
                n["duplicates"] += 1
                continue
            have.add(sig)
            c.execute("INSERT INTO entries (day, ts, name, kcal, protein, carbs, sugar, fat, items, thumb, health, fav, fiber, satfat, salt, user_id) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (d["day"], d["ts"], d["name"], d["kcal"], d["protein"], d["carbs"], d["sugar"], d["fat"], d["items"], d["thumb"],
                       d["health"], d["fav"], d["fiber"], d["satfat"], d["salt"], uid))
            n["meals"] += 1
        # voda: jen za dny, kde zatím nic není (jinak by se započítala dvakrát)
        wdays = {r[0] for r in c.execute("SELECT day FROM water WHERE user_id = ? GROUP BY day HAVING SUM(ml) > 0", (uid,))}
        for x in water:
            try:
                day, ml = valid_day(x.get("day")), int(min(20000, float(x.get("ml"))))
            except Exception:
                continue
            if ml > 0 and day not in wdays:
                wdays.add(day)
                c.execute("INSERT INTO water (user_id, day, ml) VALUES (?,?,?)", (uid, day, ml))
                n["water_days"] += 1
        # recepty: stejný název se přeskočí, nejvýše 200 na účet
        names = {str(r[0]).lower() for r in c.execute("SELECT name FROM recipes WHERE user_id = ?", (uid,))}
        for x in recipes:
            try:
                name = str(x.get("name") or "").strip()[:80]
                items = clean_items(x.get("items") if isinstance(x.get("items"), list) else [])
                portions = min(max(to_float(x.get("portions")), 0.5), 100.0)
            except Exception:
                continue
            if not name or not items or name.lower() in names or len(names) >= 200:
                continue
            names.add(name.lower())
            c.execute("INSERT INTO recipes (user_id, name, portions, items, created) VALUES (?,?,?,?,?)",
                      (uid, name, portions, json.dumps(items, ensure_ascii=False), time.time()))
            n["recipes"] += 1
        # naučené porce
        seen = {(r[0], r[1], r[2]) for r in c.execute("SELECT key, ai, usr FROM corrections WHERE user_id = ?", (uid,))}
        keys = set()
        for x in corr:
            try:
                k, ai, usr = norm_key(x.get("name")), to_float(x.get("ai")), to_float(x.get("usr"))
            except Exception:
                continue
            if not k or not (3 <= ai <= 5000) or not (3 <= usr <= 5000) or (k, ai, usr) in seen:
                continue
            seen.add((k, ai, usr))
            keys.add(k)
            c.execute("INSERT INTO corrections (user_id, key, name, ai, usr, ts) VALUES (?,?,?,?,?,?)", (uid, k, str(x.get("name"))[:80], ai, usr, to_float(x.get("ts")) or time.time()))
            n["corrections"] += 1
        for k in keys:
            c.execute("DELETE FROM corrections WHERE user_id = ? AND key = ? AND id NOT IN (SELECT id FROM corrections WHERE user_id = ? AND key = ? ORDER BY id DESC LIMIT 8)", (uid, k, uid, k))
        c.execute("DELETE FROM corrections WHERE user_id = ? AND id NOT IN (SELECT id FROM corrections WHERE user_id = ? ORDER BY id DESC LIMIT 400)", (uid, uid))
        # cíle a profil: jen do účtu, který je ještě nemá
        row = c.execute("SELECT settings FROM users WHERE id = ?", (uid,)).fetchone()
        try:
            st = json.loads(row["settings"] or "{}") if row else {}
        except ValueError:
            st = {}
        inc, n["settings"] = data.get("settings"), "none"
        if isinstance(inc, dict):
            if st.get("profile") or st.get("custom"):
                n["settings"] = "kept"
            else:
                new = {}
                if isinstance(inc.get("profile"), dict):
                    try:
                        new["profile"] = clean_profile(inc["profile"])
                    except HTTPException:
                        pass
                if isinstance(inc.get("custom"), dict):
                    new["custom"] = {k: int(round(min(GOAL_LIMITS[k][1], max(GOAL_LIMITS[k][0], to_float(v))))) for k, v in inc["custom"].items() if k in DEFAULT_GOALS and to_float(v) > 0}
                if "glass" in inc:
                    new["glass"] = int(min(1000, max(50, to_float(inc.get("glass")) or 250)))
                if new:
                    c.execute("UPDATE users SET settings = ? WHERE id = ?", (json.dumps({**st, **new}), uid))
                    n["settings"] = "applied"
    audit("import", request, "uid=" + str(uid) + " meals=" + str(n["meals"]) + " dup=" + str(n["duplicates"]) + " invalid=" + str(n["invalid"]))
    return {"ok": True, **n}


# ---------- databáze potravin (Open Food Facts, USDA) ----------
def http_get(url, timeout=12, limit=5_000_000):
    if not url.startswith("https://"):
        raise ValueError("Povoleno jen https")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read(limit)


def off_item(p):
    n = p.get("nutriments") or {}
    kcal = n.get("energy-kcal_100g")
    if kcal is None and n.get("energy_100g") is not None:
        kcal = to_float(n["energy_100g"]) / 4.184
    name = (p.get("product_name") or "").strip()
    if kcal is None or not name:
        return None
    return {"name": name, "brand": (p.get("brands") or "").split(",")[0].strip(), "grams": to_float(p.get("serving_quantity")) or 100,
            "kcal_per_100g": to_float(kcal), "protein_per_100g": to_float(n.get("proteins_100g")),
            "carbs_per_100g": to_float(n.get("carbohydrates_100g")), "sugar_per_100g": to_float(n.get("sugars_100g")),
            "fat_per_100g": to_float(n.get("fat_100g")), "fiber_per_100g": to_float(n.get("fiber_100g")),
            "satfat_per_100g": to_float(n.get("saturated-fat_100g")),
            "salt_per_100g": to_float(n.get("salt_100g")) or to_float(n.get("sodium_100g")) * 2.5, "source": "Open Food Facts"}


def usda_item(f):
    n = {x.get("nutrientId"): x.get("value") for x in f.get("foodNutrients", [])}
    kcal = next((n[k] for k in (1008, 2047, 2048) if n.get(k) is not None), None)
    if kcal is None:
        return None
    return {"name": str(f.get("description", "?")).capitalize(), "brand": f.get("brandName") or "", "grams": 100,
            "kcal_per_100g": to_float(kcal), "protein_per_100g": to_float(n.get(1003)),
            "carbs_per_100g": to_float(n.get(1005)), "sugar_per_100g": to_float(n.get(2000) if n.get(2000) is not None else n.get(1063)),
            "fat_per_100g": to_float(n.get(1004)),
            "fiber_per_100g": None if n.get(1079) is None else to_float(n.get(1079)),
            "satfat_per_100g": None if n.get(1258) is None else to_float(n.get(1258)),
            "salt_per_100g": None if n.get(1093) is None else to_float(n.get(1093)) * 2.5 / 1000, "source": "USDA"}


def search_off(q):
    qs = urllib.parse.urlencode({"search_terms": q, "search_simple": 1, "action": "process", "json": 1, "page_size": 10,
                                 "fields": "code,product_name,brands,nutriments,serving_quantity"})
    d = json.loads(http_get("https://cs.openfoodfacts.org/cgi/search.pl?" + qs))
    return [i for i in map(off_item, d.get("products", [])) if i]


def search_usda(q, types="Foundation,SR Legacy,Survey (FNDDS)", size=10):
    qs = urllib.parse.urlencode({"api_key": USDA_KEY, "query": q, "pageSize": size, "dataType": types})
    d = json.loads(http_get("https://api.nal.usda.gov/fdc/v1/foods/search?" + qs))
    return [i for i in map(usda_item, d.get("foods", [])) if i]


@app.get("/api/search")
def search_food(q: str, uid: int = Depends(current_user)):
    q = q.strip()[:100]
    if len(q) < 2:
        raise HTTPException(400, "Hledaný text je příliš krátký.")
    results, errors = [], []
    ex = ThreadPoolExecutor(2)
    futs = [("Open Food Facts", ex.submit(search_off, q)), ("USDA", ex.submit(search_usda, q))]
    wait([f for _, f in futs], timeout=20)
    ex.shutdown(wait=False, cancel_futures=True)
    for name, f in futs:
        try:
            results += f.result(timeout=0)
        except Exception as e:
            errors.append(f"{name}: {str(e)[:100]}")
    if not results and errors:
        raise HTTPException(502, "Databáze neodpovídají. " + " | ".join(errors))
    return {"results": results, "errors": errors}


@app.get("/api/barcode/{code}")
def barcode(code: str, uid: int = Depends(current_user)):
    if not re.fullmatch(r"[0-9]{6,14}", code):
        raise HTTPException(400, "Neplatný čárový kód")
    try:
        d = json.loads(http_get(f"https://world.openfoodfacts.org/api/v2/product/{code}.json?fields=code,product_name,brands,nutriments,serving_quantity,image_front_small_url"))
    except Exception:
        raise HTTPException(502, "Open Food Facts neodpovídá")
    p = d.get("product") if d.get("status") == 1 else None
    item = off_item(p) if p else None
    if not item:
        raise HTTPException(404, "Produkt není v databázi nebo nemá výživové údaje.")
    thumb = None
    if p.get("image_front_small_url"):
        try:
            host = urllib.parse.urlparse(p["image_front_small_url"]).hostname or ""
            if not host.endswith((".openfoodfacts.org", ".openfoodfacts.net")):
                raise ValueError("cizí adresa obrázku")
            im = Image.open(io.BytesIO(http_get(p["image_front_small_url"]))).convert("RGB")
            im.thumbnail((480, 480))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=72)
            thumb = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
        except Exception:
            pass
    return {"item": item, "thumb": thumb}


# ---------- webová aplikace ----------
STATIC = BASE_DIR / "static"
LANG_NAMES = {"en": "English", "sk": "Slovak", "de": "German", "pl": "Polish"}   # jazyky rozhraní kromě češtiny


@app.get("/i18n/{lang}.json")
def i18n_pack(lang: str):
    f = STATIC / "i18n" / f"{lang}.json"
    if lang not in LANG_NAMES or not f.exists():
        raise HTTPException(404, "Nenalezeno")
    return FileResponse(f, media_type="application/json")
STATIC_FILES = ("index.html", "gate.html", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "favicon.svg")


def make_icon(size):
    """Náhradní ikona (znak ou), když v static chybí soubory s ikonami."""
    img = Image.new("RGB", (size, size), (17, 17, 19))
    d = ImageDraw.Draw(img)
    k = size * 0.86 / 100.0
    X = lambda x: size / 2 + (x - 50) * k
    Y = lambda y: size / 2 + (y - 50) * k
    ro, ri = 22 * k, 11 * k                       # kruh: vnější a vnitřní poloměr
    cx, cy = X(25.25), Y(50)
    d.ellipse([cx - ro, cy - ro, cx + ro, cy + ro], fill=(255, 255, 255))
    d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=(17, 17, 19))
    w, r = 11 * k, 5.5 * k                        # u: tloušťka a zakulacení konců
    y_top, y_mid = Y(33.5), Y(50)
    for xs in (X(58.25), X(91.25)):
        d.rectangle([xs - r, y_top, xs + r, y_mid], fill=(255, 194, 31))
        d.ellipse([xs - r, y_top - r, xs + r, y_top + r], fill=(255, 194, 31))
    ux0, ux1, rr = X(58.25), X(91.25), 16.5 * k
    d.pieslice([ux0 - r, y_mid - rr - r, ux1 + r, y_mid + rr + r], 0, 180, fill=(255, 194, 31))
    d.pieslice([ux0 + r, y_mid - rr + r, ux1 - r, y_mid + rr - r], 0, 180, fill=(17, 17, 19))
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


GATE_HTML = r"""<!DOCTYPE html>
<html lang="cs" data-theme="light"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Sousto</title><link rel="icon" href="/favicon.svg" type="image/svg+xml"><meta name="theme-color" content="#f4f4f6">
<script>(function(){var t=localStorage.getItem("theme")||"auto",d=t==="dark"||(t==="auto"&&matchMedia("(prefers-color-scheme:dark)").matches);document.documentElement.dataset.theme=d?"dark":"light"})()</script>
<style>
:root{--bg:#f4f4f6;--card:#fff;--text:#111113;--muted:#8a8a92;--line:#ececef;--ink:#111113;--ink-t:#fff;--p:#ef5b52}
:root[data-theme=dark]{--bg:#141318;--card:#1d1c24;--text:#f5f5f8;--muted:#a09fac;--line:rgba(255,255,255,.07);--ink:#fff;--ink-t:#141318;--p:#e5636a}
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--text);font:16px/1.4 ui-rounded,"SF Pro Rounded",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;display:flex;align-items:center;justify-content:center;padding:16px}
:root[data-theme=dark] body{background:radial-gradient(130% 70% at 85% -5%,#2b2535 0%,#141318 60%) fixed}
.c{width:100%;max-width:380px;background:var(--card);border:1px solid var(--line);border-radius:28px;padding:24px;animation:up .6s cubic-bezier(.22,1,.36,1) both}
.logo{height:30px;width:auto;display:block;overflow:visible}h1{margin:0 0 10px;font-size:1.7rem;letter-spacing:-.02em}p{margin:0 0 14px;color:var(--muted);font-size:.9rem}
input{font:inherit;width:100%;padding:14px 16px;border:0;border-radius:16px;background:var(--bg);color:var(--text)}
button{font:inherit;width:100%;margin-top:12px;padding:15px;border:0;border-radius:999px;background:var(--ink);color:var(--ink-t);font-weight:700;cursor:pointer}
button:active{transform:scale(.97)}button:disabled{opacity:.5}#e{color:var(--p);margin:10px 0 0;min-height:1.2em}
.al{display:flex;flex-wrap:wrap;justify-content:center;gap:6px;margin-top:16px}.al button{width:auto;margin:0;min-width:44px;min-height:44px;padding:6px 12px;background:transparent;color:var(--muted);border:1px solid var(--line);font-size:.8rem}.al button.on{background:var(--ink);color:var(--ink-t);border-color:var(--ink)}
@keyframes up{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
</style></head><body>
<div class="c"><h1><svg class="logo" viewBox="-10 -30 700 138" role="img" aria-label="Sousto"><path transform="translate(0 0)" d="M68 28C68 17 58 10 40 10C22 10 12 18 12 30C12 42 24 47 40 50C56 53 68 58 68 70C68 82 58 90 40 90C22 90 12 83 11 72" stroke="currentColor" fill="none" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"/><path transform="translate(108 0)" d="M10 50a40 40 0 1 0 80 0a40 40 0 1 0 -80 0" stroke="currentColor" fill="none" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"/><path transform="translate(236 0)" d="M10 10V50A40 40 0 0 0 90 50V10" stroke="#E5A500" style="stroke:var(--yolk)" fill="none" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"/><path transform="translate(364 0)" d="M68 28C68 17 58 10 40 10C22 10 12 18 12 30C12 42 24 47 40 50C56 53 68 58 68 70C68 82 58 90 40 90C22 90 12 83 11 72" stroke="currentColor" fill="none" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"/><path transform="translate(472 0)" d="M36 -12V66A24 24 0 0 0 60 90H66M10 10H66" stroke="currentColor" fill="none" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"/><path transform="translate(576 0)" d="M10 50a40 40 0 1 0 80 0a40 40 0 1 0 -80 0" stroke="currentColor" fill="none" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"/></svg></h1><p id="t">Zadej přístupové heslo.</p>
<input id="p" type="password" autocomplete="current-password" aria-label="Přístupové heslo" autofocus>
<p id="e"></p><button id="go">Pokračovat</button><div class="al" id="al" translate="no"><button data-l="cs">CS</button><button data-l="en">EN</button><button data-l="sk">SK</button><button data-l="de">DE</button><button data-l="pl">PL</button></div></div>
<script>
const D={cs:{t:"Zadej přístupové heslo.",b:"Pokračovat",a:"Přístupové heslo",w:"Špatné přístupové heslo.",s:"Server neodpovídá",x:"Chyba"},
en:{t:"Enter the access password.",b:"Continue",a:"Access password",w:"Wrong access password.",s:"Server not responding",x:"Error"},
sk:{t:"Zadaj prístupové heslo.",b:"Pokračovať",a:"Prístupové heslo",w:"Nesprávne prístupové heslo.",s:"Server neodpovedá",x:"Chyba"},
de:{t:"Gib das Zugangspasswort ein.",b:"Weiter",a:"Zugangspasswort",w:"Falsches Zugangspasswort.",s:"Server antwortet nicht",x:"Fehler"},
pl:{t:"Wpisz hasło dostępu.",b:"Dalej",a:"Hasło dostępu",w:"Błędne hasło dostępu.",s:"Serwer nie odpowiada",x:"Błąd"}};
const nl=(navigator.language||"en").slice(0,2).toLowerCase();let lang=localStorage.getItem("lang")||(D[nl]?nl:"en");if(!D[lang])lang="en";const T=D[lang];
document.documentElement.lang=lang;t.textContent=T.t;go.textContent=T.b;p.setAttribute("aria-label",T.a);
document.querySelectorAll("#al button").forEach(b=>{b.classList.toggle("on",b.dataset.l===lang);b.onclick=()=>{localStorage.setItem("lang",b.dataset.l);location.reload()}});
async function send(){go.disabled=true;e.textContent="";
 try{const r=await fetch("/api/gate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({password:p.value})});const d=await r.json().catch(()=>({}));
  if(r.ok){location.reload();return}e.textContent=d.detail==="Špatné přístupové heslo."?T.w:(typeof d.detail==="string"&&lang==="cs"?d.detail:T.x)}
 catch(x){e.textContent=T.s}go.disabled=false}
go.onclick=send;p.onkeydown=ev=>{if(ev.key==="Enter")send()};
</script></body></html>
"""


@app.get("/manifest.webmanifest")
def manifest():
    return Response(json.dumps({"name": "Sousto", "short_name": "Sousto", "description": "Spočítej sousto: kalorie a makra z fotky jídla.", "start_url": "/", "display": "standalone",
                                "background_color": "#111113", "theme_color": "#111113",
                                "icons": [{"src": f"/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any"} for n in (192, 512)]
                                + [{"src": "/icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
                                   {"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]}),
                    media_type="application/manifest+json")


@app.get("/icon-{size}.png")
def icon(size: int):
    if size not in (192, 512):
        raise HTTPException(404, "Nenalezeno")
    f = STATIC / f"icon-{size}.png"
    if f.exists():
        return FileResponse(f)
    return Response(make_icon(size), media_type="image/png")


@app.get("/icon-maskable.png")
def icon_maskable():
    f = STATIC / "icon-maskable-512.png"
    return FileResponse(f) if f.exists() else Response(make_icon(512), media_type="image/png")


@app.get("/favicon.svg")
def favicon():
    f = STATIC / "favicon.svg"
    if f.exists():
        return FileResponse(f, media_type="image/svg+xml")
    raise HTTPException(404, "Nenalezeno")


@app.get("/sw.js")
def sw():
    return Response("self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('fetch',()=>{});", media_type="application/javascript")


@app.get("/zxing.min.js")
def zxing(request: Request):
    require_gate(request)
    f = STATIC / "zxing.min.js"
    if not f.exists():
        raise HTTPException(404, "Nenalezeno")
    return FileResponse(f, media_type="application/javascript")


@app.get("/api/version")
def version():
    return {"v": 15, "gate": bool(SITE_PASSWORD), "google": GOOGLE_CLIENT_ID}


@app.get("/")
def index(request: Request):
    ok = (not SITE_PASSWORD) or gate_ok(request.cookies.get("gate", ""))
    f = STATIC / ("index.html" if ok else "gate.html")
    hdr = {"Cache-Control": "no-store"}
    if f.exists():
        return FileResponse(f, headers=hdr)
    if not ok:
        return Response(GATE_HTML, media_type="text/html; charset=utf-8", headers=hdr)
    return Response("Chybí soubor static/index.html. Rozbal znovu celý balíček (složka static musí obsahovat index.html, gate.html a ikony).",
                    status_code=500, media_type="text/plain; charset=utf-8", headers=hdr)
