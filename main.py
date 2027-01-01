import base64
import copy
import csv
import gzip
import hashlib
import hmac
import io
import ipaddress
import json
import math
import os
import re
import secrets
import socket
import sqlite3
import statistics
import struct
import unicodedata
import subprocess
import sys
import shutil
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone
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
DATA_DIR = Path(os.getenv("SOUSTO_DATA") or BASE_DIR)   # složka s daty (databáze, klíč, log); v Dockeru /data, jinak složka projektu
DB_PATH = DATA_DIR / "data.db"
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
AUTO_BACKUP = os.getenv("AUTO_BACKUP", "").strip() == "1"          # noční záloha ze serveru (výchozí vypnuto)
_abt = os.getenv("AUTO_BACKUP_TIME", "03:00").strip()
AUTO_BACKUP_TIME = _abt if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", _abt) else "03:00"
BACKUP_COPY_DIR = os.getenv("BACKUP_COPY_DIR", "").strip()        # volitelná druhá složka pro kopii zálohy (jiný disk, WebDAV připojený jako disk)
BACKUP_SCRIPT = BASE_DIR / "tools" / "backup.py"
HEALTHCHECK_URL = os.getenv("HEALTHCHECK_URL", "").strip()        # adresa pro hlídání výpadku (např. healthchecks.io), server ji volá každých 5 minut
try:
    AI_IMAGE_PX = min(2048, max(512, int(os.getenv("AI_IMAGE_PX", "900"))))   # delší strana fotky, kterou uvidí model (výchozí 900)
except ValueError:
    AI_IMAGE_PX = 900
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
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    f = DATA_DIR / ".secret_key"
    if not f.exists():
        # klíč se napíše do dočasného souboru a zveřejní se jedním krokem (link selže, když už existuje), takže dva procesy
        # nezačnou číst napůl napsaný soubor ani si navzájem klíč nepřepíšou
        tmp = DATA_DIR / (".secret_key.%d.tmp" % os.getpid())
        tmp.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        try:
            os.link(tmp, f)
        except OSError:
            pass
        finally:
            try:
                tmp.unlink()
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

API_VERSION = 56   # one constant: /api/version and the About text must match / jedna konstanta pro verzi


def env_num(name, default, lo, hi, cast=float):
    """Číslo z prostředí; špatný zápis nebo nekonečno vrátí výchozí hodnotu, výsledek se ořízne na <lo, hi>."""
    try:
        v = cast(os.getenv(name) or default)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(hi, max(lo, v)) if math.isfinite(v) else default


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
                        "timeout": env_num(f"PROVIDER{i}_TIMEOUT", 35.0, 5.0, 300.0), "trusted": True})
    return out


ENV_PROVIDERS = load_env_providers()


def _test_image():
    im = Image.new("RGB", (128, 128), (200, 30, 30))
    b = io.BytesIO()
    im.save(b, "JPEG")
    return base64.b64encode(b.getvalue()).decode()


TEST_B64 = _test_image()


# ---------- databáze ----------
@contextmanager
def db():
    """Spojení s databází: při úspěchu commit, při chybě rollback a v každém případě zavřít (dřív `with` spojení jen commitlo a nechalo otevřené).
    Čekání na zámek (busy_timeout) je 15 s."""
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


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
            CREATE TABLE IF NOT EXISTS products (user_id INTEGER NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, kcal REAL NOT NULL, protein REAL NOT NULL,
                carbs REAL NOT NULL, fat REAL NOT NULL, sugar REAL, fiber REAL, satfat REAL, salt REAL, serving REAL, ts REAL NOT NULL, PRIMARY KEY (user_id, code));
            CREATE TABLE IF NOT EXISTS providers (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL,
                base_url TEXT NOT NULL, api_key TEXT NOT NULL, model TEXT NOT NULL, timeout REAL DEFAULT 35);""")
        cols = [r[1] for r in c.execute("PRAGMA table_info(entries)")]
        for col, typ in (("health", "REAL"), ("user_id", "INTEGER"), ("fav", "INTEGER"), ("sugar", "REAL"), ("fiber", "REAL"), ("satfat", "REAL"), ("salt", "REAL")):
            if col not in cols:
                c.execute(f"ALTER TABLE entries ADD COLUMN {col} {typ}")
        scols = [r[1] for r in c.execute("PRAGMA table_info(sessions)")]
        for col, typ in (("label", "TEXT"), ("last_seen", "REAL")):
            if col not in scols:
                c.execute(f"ALTER TABLE sessions ADD COLUMN {col} {typ}")
        ucols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        for col, typ in (("totp_secret", "TEXT"), ("totp_on", "INTEGER DEFAULT 0"), ("totp_last", "INTEGER DEFAULT 0"), ("totp_rec", "TEXT"), ("iters", "INTEGER"), ("google_sub", "TEXT"), ("email", "TEXT"), ("pw_set", "INTEGER")):
            if col not in ucols:
                c.execute(f"ALTER TABLE users ADD COLUMN {col} {typ}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_google ON users(google_sub) WHERE google_sub IS NOT NULL")
        for ix in ("CREATE INDEX IF NOT EXISTS ix_entries_user_day ON entries(user_id, day)",
                   "CREATE INDEX IF NOT EXISTS ix_entries_user_fav ON entries(user_id, fav)",
                   "CREATE INDEX IF NOT EXISTS ix_water_user_day ON water(user_id, day)",
                   "CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id)",
                   "CREATE INDEX IF NOT EXISTS ix_recipes_user ON recipes(user_id)",
                   "CREATE INDEX IF NOT EXISTS ix_corrections_user_key ON corrections(user_id, key)",
                   "CREATE INDEX IF NOT EXISTS ix_providers_user ON providers(user_id)"):
            c.execute(ix)
        c.execute("DELETE FROM sessions WHERE created < ?", (time.time() - 90 * 86400,))


PLACEHOLDER_PASSWORDS = {"change-me", "changeme", "change_me", "zmen-me", "zmenme", "password", "heslo", "admin", "sousto", "secret", "12345678", "123456789012"}
MIN_PASSWORD = 12


def password_problem(pw):
    """Proč přístupové heslo nestačí (text), nebo None. Prázdné = bez brány, to se tu neřeší (jen pro lokální použití).
    Stejná pravidla má tools/check_env.py, test hlídá, že se shodují."""
    if not pw:
        return None
    if pw.strip().lower() in PLACEHOLDER_PASSWORDS:
        return "SITE_PASSWORD je zástupný text, který zná každý. Nastav vlastní heslo. / SITE_PASSWORD is a placeholder everybody knows. Set your own."
    if len(pw) < MIN_PASSWORD:
        return f"SITE_PASSWORD má jen {len(pw)} znaků, potřebuje aspoň {MIN_PASSWORD} (doporučeno 16). / SITE_PASSWORD has {len(pw)} characters, at least {MIN_PASSWORD} are needed."
    return None


@asynccontextmanager
async def lifespan(_app):
    problem = password_problem(SITE_PASSWORD)
    if problem and os.getenv("SOUSTO_ALLOW_WEAK_PASSWORD") != "1":
        print("CHYBA: " + problem)
        print("Server se nespustil. Uprav SITE_PASSWORD v souboru .env a spusť ho znovu. / The server did not start. Edit SITE_PASSWORD in .env and start again.")
        raise RuntimeError(problem)
    init_db()
    miss = [f for f in STATIC_FILES if not (STATIC / f).exists()]
    if miss:
        print('VAROVANI: ve slozce static chybi: ' + ', '.join(miss) + ' (rozbal znovu cely balicek).')
    if not (STATIC / 'zxing.min.js').exists():
        print('TIP: chybi static/zxing.min.js (ctecka carovych kodu bez podpory prohlizece), stahni ho podle navodu.')
    if not SITE_PASSWORD:
        print('VAROVANI: SITE_PASSWORD je prazdne, web nema pristupove heslo (jen pro pouziti na tomto pocitaci).')
    else:
        print(f'Pristupove heslo nacteno ({len(SITE_PASSWORD)} znaku).')
    if REGISTRATION != 'closed':
        print('TIP: po zaregistrovani svych uctu nastav REGISTRATION=closed v .env.')
    if AUTO_BACKUP or HEALTHCHECK_URL:
        if AUTO_BACKUP:
            print(f'Automaticka zaloha zapnuta: denne po {AUTO_BACKUP_TIME}' + (f', kopie do {BACKUP_COPY_DIR}' if BACKUP_COPY_DIR else '') + '.')
        if HEALTHCHECK_URL:
            print('Hlidani vypadku zapnuto (HEALTHCHECK_URL).')
    threading.Thread(target=_background_loop, daemon=True).start()
    yield


app = FastAPI(title="Sousto", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
FAILS, USAGE, JOBS = {}, {}, {}
ACTIVE = {}                 # uživatel -> počet běžících AI volání
RECENT_OPS = {}             # (uživatel, identifikátor operace) -> (čas, id jídla)
OPS_LOCK = threading.Lock()
AI_LOCK = threading.Lock()  # chrání USAGE a ACTIVE


def to_float(v):
    """Konečné nezáporné číslo, jinak 0 (nekonečno, NaN, záporné a nečíselné hodnoty = 0)."""
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return f if math.isfinite(f) and f > 0 else 0.0


def extract_json(text, key=None):
    """První JSON objekt v odpovědi modelu. Text před ním i za ním nevadí. S `key` má přednost objekt, který ho obsahuje."""
    if not isinstance(text, str):
        raise ValueError("Odpověď modelu není text")
    text = text[:200_000]
    dec = json.JSONDecoder()
    first = None
    for n, mt in enumerate(re.finditer(r"\{", text)):
        if n >= 200:
            break
        try:
            obj, _ = dec.raw_decode(text, mt.start())
        except (ValueError, RecursionError):
            continue
        if not isinstance(obj, dict):
            continue
        if key is None or key in obj:
            return obj
        if first is None:
            first = obj
    if first is not None:
        return first
    raise ValueError("Odpověď modelu neobsahuje JSON")


# ---------- ochrana: limity, hlavičky, brána ----------
LOOPBACK = ("127.0.0.1", "::1")
AUDIT = DATA_DIR / "security.log"


def client_ip(request):
    """IP klienta. X-Forwarded-For se bere jen od proxy na tomto počítači (Tailscale) a jen poslední údaj,
    který proxy přidala; co si do hlavičky napíše útočník, se ignoruje."""
    host = request.client.host if request.client else "?"
    if host in LOOPBACK:
        xf = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if xf:
            return xf[:64]
    return host


FAILS_LOCK = threading.Lock()


def check_rate(key, limit=8):
    now = time.time()
    with FAILS_LOCK:
        if len(FAILS) > 5000:
            for k in [k for k, v in FAILS.items() if not v or now - v[-1] > 900]:
                FAILS.pop(k, None)
        hits = [t for t in FAILS.get(key, []) if now - t < 900]
        FAILS[key] = hits
        if len(hits) >= limit:
            raise HTTPException(429, "Příliš mnoho pokusů. Zkus to za 15 minut.")


def note_fail(key):
    with FAILS_LOCK:
        FAILS.setdefault(key, []).append(time.time())


def audit(event, request, extra=""):
    """Zápis bezpečnostních událostí do security.log (bez hesel)."""
    try:
        if AUDIT.exists() and AUDIT.stat().st_size > 2_000_000:   # tři generace: security.log, .1, .2
            for k in (2, 1):
                src = AUDIT if k == 1 else DATA_DIR / "security.log.1"
                if src.exists():
                    src.replace(DATA_DIR / f"security.log.{k}")
        with AUDIT.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {event} ip={client_ip(request)} {extra}\n")
    except OSError:
        pass


def body_limit_for(path):
    """Nejvyšší velikost těla požadavku v bajtech: záloha (import) 60 MB, ostatní 15 MB."""
    return 60_000_000 if path == "/api/import" else 15_000_000


class BodyTooLarge(Exception):
    pass


class BodyLimit:
    """Čistý ASGI obal, který počítá skutečné bajty těla za pochodu, ne jen hlavičku Content-Length.
    Požadavek poslaný po částech (Transfer-Encoding: chunked) žádnou hlavičku nemá a samotná kontrola hlavičky ho nechala projít
    celý do paměti. Při překročení limitu se aplikaci čtení těla přeruší a klient dostane 413, ať už aplikace
    chybu přeložila na cokoli (FastAPI ji mění na 400)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = body_limit_for(scope.get("path", ""))
        st = {"total": 0, "over": False, "started": False, "rejected": False}

        async def reject():
            if st["rejected"] or st["started"]:
                return
            st["rejected"] = True
            body = json.dumps({"detail": "Příliš velký požadavek."}).encode()
            await send({"type": "http.response.start", "status": 413, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close"),
                (b"x-content-type-options", b"nosniff"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})

        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > limit:   # už hlavička říká, že je to moc: aplikace se vůbec nespustí
                        st["over"] = True
                        await reject()
                        return
                except ValueError:
                    pass

        async def counting_receive():
            msg = await receive()
            if msg["type"] == "http.request":
                st["total"] += len(msg.get("body") or b"")
                if st["total"] > limit:
                    st["over"] = True
                if st["over"]:
                    raise BodyTooLarge()
            return msg

        async def guarded_send(msg):
            if st["over"]:
                await reject()   # cokoli aplikace po překročení limitu odpoví, nahradí se jedinou odpovědí 413
                return
            if msg["type"] == "http.response.start":
                st["started"] = True
            await send(msg)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except BodyTooLarge:
            pass
        if st["over"]:
            await reject()


@app.middleware("http")
async def guard(request: Request, call_next):
    try:
        if int(request.headers.get("content-length") or 0) > body_limit_for(request.url.path):
            return JSONResponse({"detail": "Příliš velký požadavek."}, status_code=413)
    except ValueError:
        pass
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=(), payment=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups" if GOOGLE_CLIENT_ID else "same-origin"
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


app.add_middleware(BodyLimit)   # po guardu, takže běží jako první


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
    check_rate("gate|*", 1000)   # globální pojistka, jednotlivec je omezen limitem podle IP výše
    if len(g.password) > 500 or not secrets.compare_digest(g.password.encode(), SITE_PASSWORD.encode()):
        note_fail(key)
        note_fail("gate|*")
        audit("gate_fail", request)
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


def ua_label(request) -> str:
    """Krátký popis zařízení z hlavičky User-Agent (prohlížeč a systém), jen pro seznam zařízení."""
    try:
        ua = request.headers.get("user-agent", "") or ""
    except Exception:
        ua = ""
    osn = next((n for p, n in ((r"iPhone", "iPhone"), (r"iPad", "iPad"), (r"Android", "Android"), (r"Windows", "Windows"),
                               (r"Mac OS X|Macintosh", "macOS"), (r"CrOS", "ChromeOS"), (r"Linux", "Linux")) if re.search(p, ua)), "")
    br = next((n for p, n in ((r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/|FxiOS", "Firefox"),
                              (r"Chrome/|CriOS", "Chrome"), (r"Safari/", "Safari")) if re.search(p, ua)), "")
    return " · ".join(x for x in (br, osn) if x) or "Neznámé zařízení"


def new_session(c, uid: int, request=None) -> str:
    """Do databáze se ukládá jen otisk tokenu; únik data.db tedy neprozradí přihlášení."""
    token = secrets.token_urlsafe(32)
    c.execute("DELETE FROM sessions WHERE created < ?", (time.time() - 90 * 86400,))
    c.execute("DELETE FROM sessions WHERE user_id = ? AND token NOT IN "
              "(SELECT token FROM sessions WHERE user_id = ? ORDER BY created DESC LIMIT 8)", (uid, uid))   # po vložení nové je jich nejvýše 9
    now = time.time()
    c.execute("INSERT INTO sessions (token, user_id, created, label, last_seen) VALUES (?,?,?,?,?)",
              (sess_hash(token), uid, now, ua_label(request) if request is not None else "Neznámé zařízení", now))
    return token


def current_user(request: Request, x_token: str = Header(default="")) -> int:
    require_gate(request)
    with db() as c:
        r = c.execute("SELECT user_id, created, last_seen FROM sessions WHERE token = ?", (sess_hash(x_token),)).fetchone()
        if r and time.time() - (r["last_seen"] or r["created"]) > 300:
            c.execute("UPDATE sessions SET last_seen = ? WHERE token = ?", (time.time(), sess_hash(x_token)))   # zapisuje se nejvýše jednou za 5 minut
    if not r or time.time() - r["created"] > 90 * 86400:
        raise HTTPException(401, "Přihlas se")
    return r["user_id"]


@app.post("/api/auth/register", dependencies=[Depends(require_gate)])
def register(cr: Cred, request: Request):
    if REGISTRATION == "closed":
        raise HTTPException(403, "Registrace je vypnutá.")
    reg_key = "reg|" + client_ip(request)
    check_rate(reg_key, 10)
    note_fail(reg_key)   # počítá se každý pokus, i úspěšný: hromadné zakládání účtů z jedné adresy se zastaví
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
        return {"token": new_session(c, uid, request), "name": name}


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
            raise HTTPException(400, "Špatné jméno nebo heslo.")
        if False and u["totp_on"]:  # 2FA odebráno ve verzi 46
            if not cr.code.strip():
                audit("login_need_2fa", request, "name=" + json.dumps(nm))
                return {"need_2fa": True}
            if not verify_second(c, u, cr.code):
                for k, _ in keys:
                    note_fail(k)
                audit("login_2fa_fail", request, "name=" + json.dumps(nm))
                raise HTTPException(400, "Kód nesedí. Zkus nový kód z aplikace nebo záložní kód.")
        if (u["iters"] or LEGACY_ITERS) != PBKDF2_ITERS:
            c.execute("UPDATE users SET pw = ?, iters = ? WHERE id = ?", (hash_pw(cr.password, u["salt"]), PBKDF2_ITERS, u["id"]))
        audit("login_ok", request, "name=" + json.dumps(nm))
        return {"token": new_session(c, u["id"], request), "name": u["name"]}


@app.post("/api/auth/logout")
def logout(x_token: str = Header(default="")):
    with db() as c:
        c.execute("DELETE FROM sessions WHERE token = ?", (sess_hash(x_token),))
    return {"ok": True}


@app.get("/api/backup/status")
def backup_status(uid: int = Depends(current_user)):
    """Kdy naposledy proběhla hotová záloha (tools/backup.py) ve složce backups. Jen čte časy, nic neotevírá."""
    last, n = None, 0
    try:
        for d in (DATA_DIR / "backups").iterdir():
            db_f = d / "data.db"
            if d.is_dir() and db_f.is_file():
                n += 1
                ts = db_f.stat().st_mtime
                last = ts if last is None or ts > last else last
    except OSError:
        pass
    return {"last": last, "count": n}


@app.get("/api/sessions")
def sessions_list(uid: int = Depends(current_user), x_token: str = Header(default="")):
    """Zařízení, kde je účet přihlášený. Id je jen začátek otisku tokenu, k přihlášení nestačí."""
    me = sess_hash(x_token)
    with db() as c:
        rows = c.execute("SELECT token, created, label, last_seen FROM sessions WHERE user_id = ? ORDER BY COALESCE(last_seen, created) DESC", (uid,)).fetchall()
    return {"sessions": [{"id": r["token"][:12], "label": r["label"] or "Neznámé zařízení", "created": r["created"],
                          "last_seen": r["last_seen"] or r["created"], "current": r["token"] == me} for r in rows]}


@app.delete("/api/sessions/{sid}")
def session_revoke(sid: str, request: Request, uid: int = Depends(current_user), x_token: str = Header(default="")):
    if not re.fullmatch(r"[0-9a-f]{12}", sid):
        raise HTTPException(404, "Zařízení nenalezeno.")
    with db() as c:
        n = c.execute("DELETE FROM sessions WHERE user_id = ? AND substr(token, 1, 12) = ?", (uid, sid)).rowcount
    if not n:
        raise HTTPException(404, "Zařízení nenalezeno.")
    audit("session_revoke", request, "uid=" + str(uid))
    return {"ok": True}


@app.post("/api/sessions/revoke_others")
def sessions_revoke_others(request: Request, uid: int = Depends(current_user), x_token: str = Header(default="")):
    with db() as c:
        n = c.execute("DELETE FROM sessions WHERE user_id = ? AND token <> ?", (uid, sess_hash(x_token))).rowcount
    audit("session_revoke_others", request, "uid=" + str(uid) + " n=" + str(n))
    return {"revoked": n}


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
        orig = u["totp_rec"] or "[]"
        rec = json.loads(orig)
        h = rec_hash(code)
        if h in rec:
            rec.remove(h)
            # podmíněný zápis: platí jen když se seznam mezitím nezměnil, takže stejný kód neprojde dvakrát ani při souběhu
            cur = c.execute("UPDATE users SET totp_rec = ? WHERE id = ? AND COALESCE(totp_rec, '[]') = ?", (json.dumps(rec), u["id"], orig))
            return cur.rowcount == 1
    return False


class TotpIn(BaseModel):
    code: str = ""
    password: str = ""
    credential: str = ""  # čerstvé přihlášení přes Google (účet bez hesla)


def _user_row(c, uid):
    return c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def reauth_ok(u, password="", credential=""):
    """Čerstvé potvrzení účtu před citlivou změnou (V-64): heslo, nebo u účtu bez hesla znovu přihlášení původním Googlem."""
    if u["pw_set"] != 0:
        return len(password) <= 1000 and secrets.compare_digest(hash_pw(password, u["salt"], u["iters"] or LEGACY_ITERS), u["pw"])
    if not (credential and u["google_sub"] and GOOGLE_CLIENT_ID):
        return False
    try:
        info = verify_google_credential(credential, "reauth", u["id"])
    except HTTPException:
        return False
    return info["sub"] == u["google_sub"]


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
        if not reauth_ok(u, t.password, t.credential):
            note_fail(key)
            audit("2fa_enable_reauth_fail", request, "uid=" + str(uid))
            raise HTTPException(400, "Potvrď to heslem." if u["pw_set"] != 0 else "Potvrď to přihlášením přes Google.")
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
        # účet vytvořený přes Google nemá heslo (pw_set = 0): stačí platný kód
        pw_ok = u["pw_set"] == 0 or (len(t.password) <= 1000 and secrets.compare_digest(hash_pw(t.password, u["salt"], u["iters"] or LEGACY_ITERS), u["pw"]))
        if not (pw_ok and verify_second(c, u, t.code)):
            note_fail(key)
            audit("2fa_disable_fail", request, "uid=" + str(uid))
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
        if _JWKS["keys"] and ((not force and now - _JWKS["at"] < 3600) or (force and now - _JWKS["at"] < 60)):   # vynucené obnovení nejvýš jednou za minutu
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


THROTTLE = {}
THROTTLE_LOCK = threading.Lock()


def throttle(key, n, seconds):
    """Klouzavé okno: nejvýš n volání za `seconds` sekund na klíč, jinak 429. Pro služby, které volají cizí servery (hledání, čárové kódy)."""
    now = time.time()
    with THROTTLE_LOCK:
        lst = [t for t in THROTTLE.get(key, []) if now - t < seconds]
        if len(lst) >= n:
            THROTTLE[key] = lst
            raise HTTPException(429, "Příliš mnoho dotazů, zkus to za chvíli.")
        lst.append(now)
        THROTTLE[key] = lst
        if len(THROTTLE) > 5000:
            for k in [k for k, v in THROTTLE.items() if not v or now - v[-1] > 3600]:
                THROTTLE.pop(k, None)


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
    for _ in range(50):
        if not c.execute("SELECT 1 FROM users WHERE name = ?", (n,)).fetchone():
            return n
        n = base[:34] + "-" + secrets.token_hex(2)
    return base[:30] + "-" + secrets.token_hex(4)


class GoogleIn(BaseModel):
    credential: str = ""
    password: str = ""  # propojení: současné heslo (V-64)
    reauth: str = ""    # propojení u účtu bez hesla: čerstvé přihlášení původním Googlem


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
        return {"token": new_session(c, uid, request), "name": name, "created": created}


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
        if not reauth_ok(_user_row(c, uid), g.password, g.reauth):
            note_fail(key)
            audit("google_link_reauth_fail", request, "uid=" + str(uid))
            raise HTTPException(400, "Potvrď to heslem." if _user_row(c, uid)["pw_set"] != 0 else "Potvrď to přihlášením původním Google účtem.")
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
            if False and u["totp_on"] and not verify_second(c, u, t.code):  # 2FA odebráno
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


def load_items(raw):
    """Položky z databáze: vždy seznam konečných nezáporných čísel (staré řádky mohly mít Infinity, NaN nebo záporné hodnoty)."""
    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError, RecursionError):
        return []
    return clean_items(data) if isinstance(data, list) else []


def entry_out(r):
    d = dict(r)
    if "items" in d:
        d["items"] = json.dumps(load_items(d["items"]), ensure_ascii=False, allow_nan=False)
    return d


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
        out.append(light_entry(r))
        if len(out) >= 25:
            break
    return {"items": out}


def light_entry(r):
    """Řádek jídla bez náhledu (asi 50 kB base64 na jídlo); `has_thumb` říká, že si ho klient může vyžádat přes /api/meals/{id}/thumb."""
    d = entry_out(r)
    d["has_thumb"] = bool(d.get("thumb"))
    d["thumb"] = None
    return d


@app.get("/api/meals/{meal_id}/thumb")
def meal_thumb(meal_id: int, uid: int = Depends(current_user)):
    with db() as c:
        r = c.execute("SELECT thumb FROM entries WHERE id = ? AND user_id = ?", (meal_id, uid)).fetchone()
    if not r:
        raise HTTPException(404, "Jídlo nenalezeno.")
    return {"thumb": r["thumb"]}


class CopyIn(BaseModel):
    from_day: str
    to_day: str
    ids: list[int] | None = None


@app.post("/api/meals/copy")
def copy_meals(b: CopyIn, uid: int = Depends(current_user)):
    fd, td = valid_day(b.from_day), valid_day(b.to_day)
    n = 0
    where, args = "user_id = ? AND day = ?", [uid, fd]
    if b.ids is not None:   # výběr se filtruje v SQL, ne až po ořezání na prvních N řádků
        ids = [i for i in b.ids[:500] if isinstance(i, int)]
        if not ids:
            return {"copied": 0, "skipped": 0}
        where += " AND id IN (%s)" % ",".join("?" * len(ids))
        args += ids
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM entries WHERE " + where, args).fetchone()[0]
        rows = c.execute("SELECT * FROM entries WHERE " + where + " ORDER BY id LIMIT 500", args).fetchall()
        for r in rows:
            c.execute("INSERT INTO entries (day, ts, name, kcal, protein, carbs, sugar, fat, items, thumb, health, fav, fiber, satfat, salt, user_id) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (td, r["ts"], r["name"], r["kcal"], r["protein"], r["carbs"], r["sugar"], r["fat"], r["items"], r["thumb"], r["health"], 0,
                       r["fiber"], r["satfat"], r["salt"], uid))
            n += 1
    return {"copied": n, "skipped": max(0, total - len(rows))}


class RecipeIn(BaseModel):
    name: str
    portions: float = 1
    items: list[dict] = []


class RecipeAddIn(BaseModel):
    day: str | None = None
    portions: float = 1
    ts: str | None = None


def recipe_view(r):
    items = load_items(r["items"])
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


@app.put("/api/recipes/{rid}")
def update_recipe(rid: int, b: RecipeIn, uid: int = Depends(current_user)):
    name = b.name.strip()[:80]
    items = clean_items(b.items)
    if not name:
        raise HTTPException(400, "Zadej název receptu.")
    if not items:
        raise HTTPException(400, "Recept potřebuje aspoň jednu surovinu.")
    portions = min(max(to_float(b.portions), 0.5), 100.0)
    with db() as c:
        n = c.execute("UPDATE recipes SET name = ?, portions = ?, items = ? WHERE id = ? AND user_id = ?",
                      (name, portions, json.dumps(items, ensure_ascii=False), rid, uid)).rowcount
    if not n:
        raise HTTPException(404, "Recept nenalezen.")
    return {"ok": True}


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
        items = load_items(r["items"])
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
                      "(SELECT id FROM corrections WHERE user_id = ? AND key = ? ORDER BY ts DESC, id DESC LIMIT 8)", (uid, key, uid, key))
            n += 1
        c.execute("DELETE FROM corrections WHERE user_id = ? AND id NOT IN (SELECT id FROM corrections WHERE user_id = ? ORDER BY ts DESC, id DESC LIMIT 400)", (uid, uid))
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
        out.append({"key": key, "name": rs[0]["name"], "n": len(rs), "ratio": round(statistics.median(ratios), 3),
                    "grams": round(statistics.median([x["usr"] for x in rs[:5]]))})   # obvyklá porce podle uživatele
    return {"items": sorted(out, key=lambda x: -x["n"])}


PLATE_MIN, PLATE_MAX = 20, 32
CALIB_MIN, CALIB_LAST = 10, 30     # kolik oprav je nejméně potřeba a z kolika posledních se počítá
CALIB_LO, CALIB_HI = 0.8, 1.5


def plate_note(uid):
    """Věta pro prompt s měřítkem; prázdná, když uživatel průměr talíře nezadal."""
    pl = load_settings(uid).get("plate")
    if not pl:
        return ""
    return f"\n\nUživatel jí obvykle z talíře o průměru {int(pl)} cm. Pokud je na fotce talíř, použij to jako měřítko pro velikost porcí."


def corr_shift(uid):
    """Systematický posun: medián poměru (gramy podle uživatele / gramy podle AI) z posledních oprav. Počítá jen z položek, které uživatel opravil."""
    with db() as c:
        rows = c.execute("SELECT ai, usr FROM corrections WHERE user_id = ? ORDER BY id DESC LIMIT ?", (uid, CALIB_LAST)).fetchall()
    if len(rows) < CALIB_MIN:
        return {"n": len(rows), "factor": None}
    f = statistics.median([min(max(r["usr"] / r["ai"], 0.2), 5.0) for r in rows])
    return {"n": len(rows), "factor": round(min(CALIB_HI, max(CALIB_LO, f)), 2)}


def calib_factor(uid):
    """Faktor, kterým se mají násobit gramy z AI; None, když je korekce vypnutá, je málo oprav nebo je posun zanedbatelný."""
    if not load_settings(uid).get("calib"):
        return None
    f = corr_shift(uid)["factor"]
    return f if f and abs(f - 1) >= 0.02 else None


@app.get("/api/corrections/shift")
def corrections_shift(uid: int = Depends(current_user)):
    return {**corr_shift(uid), "on": bool(load_settings(uid).get("calib"))}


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


def rnd(x):
    """Zaokrouhlení půlek nahoru jako JS Math.round (Python round() zaokrouhluje půlky k sudému a výsledky by se lišily od prohlížeče)."""
    return int(math.floor(x + 0.5))


def targets(p):
    """Doporučené denní cíle z údajů v dotazníku (Mifflin-St Jeor). Jen pro dospělé: pod 18 let aplikace cíle nenastavuje."""
    goal = p["goal"]
    bmr = 10 * p["weight"] + 6.25 * p["height"] - 5 * p["age"] + (5 if p["sex"] == "m" else -161)
    floor = 1500 if p["sex"] == "m" else 1200
    prot_k = {"lose": 2.0, "maintain": 1.6, "gain": 1.8}[goal]
    adj = {"lose": 0.85, "maintain": 1.0, "gain": 1.1}[goal]
    kcal = max(floor, bmr * p["activity"] * adj)
    prot = p["weight"] * prot_k
    fat = kcal * 0.28 / 9
    carbs = max(50.0, (kcal - prot * 4 - fat * 9) / 4)
    return {"kcal": rnd(kcal / 10) * 10, "protein": rnd(prot), "fat": rnd(fat),
            "sugar": rnd(kcal * 0.10 / 4), "water": int(min(4000, max(1500, rnd(p["weight"] * 35 / 250) * 250))),
            "carbs": rnd(carbs), "fiber": int(min(38, max(20, rnd(kcal * 14 / 1000)))),
            "satfat": rnd(kcal * 0.10 / 9), "salt": 5}


def clean_profile(pr):
    try:
        out = {"sex": "f" if pr.get("sex") == "f" else "m", "age": float(pr.get("age")), "height": float(pr.get("height")),
               "weight": float(pr.get("weight")), "activity": float(pr.get("activity")), "goal": pr.get("goal")}
    except (TypeError, ValueError):
        raise HTTPException(400, "Vyplň věk, výšku a váhu čísly.")
    if out["age"] < 18:
        raise HTTPException(400, "Cíle počítáme jen od 18 let. Mladším doporučujeme poradit se s lékařem nebo dietologem.")
    if not (18 <= out["age"] <= 100):
        raise HTTPException(400, "Věk musí být 18 až 100 let.")
    if not (120 <= out["height"] <= 230):
        raise HTTPException(400, "Výška musí být 120 až 230 cm.")
    if not (30 <= out["weight"] <= 250):
        raise HTTPException(400, "Váha musí být 30 až 250 kg.")
    if out["activity"] not in (1.2, 1.375, 1.55, 1.725):
        raise HTTPException(400, "Vyber úroveň aktivity.")
    if out["goal"] not in ("lose", "maintain", "gain"):
        raise HTTPException(400, "Vyber cíl.")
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
    rec = targets(prof) if prof and prof.get("age", 0) >= 18 else None
    custom = {k: v for k, v in (st.get("custom") or {}).items() if k in DEFAULT_GOALS}
    return {**DEFAULT_GOALS, **(rec or {}), **custom, "glass": st.get("glass", 250), "profile": prof, "recommended": rec, "custom": custom,
            "plate": st.get("plate"), "calib": bool(st.get("calib")), "second": st.get("second", "always")}


@app.get("/api/settings")
def get_settings(uid: int = Depends(current_user)):
    return settings_view(load_settings(uid))


@app.put("/api/profile")
def put_profile(data: dict, uid: int = Depends(current_user)):
    st = load_settings(uid)
    st["profile"] = clean_profile(data)
    save_settings(uid, st)
    return settings_view(st)


@app.put("/api/settings")
def put_settings(data: dict, uid: int = Depends(current_user)):
    st = load_settings(uid)
    custom = dict(st.get("custom") or {})
    cu = data.get("custom") or {}
    if not isinstance(cu, dict):
        raise HTTPException(400, "Neplatná data.")
    for k, v in cu.items():
        if k not in DEFAULT_GOALS:
            continue
        if v is None or v == "" or v is False:   # prázdné = vrátit doporučenou hodnotu
            custom.pop(k, None)
            continue
        lo, hi = GOAL_LIMITS[k]
        custom[k] = int(round(min(hi, max(lo, to_float(v)))))
    st["custom"] = custom
    if "glass" in data:
        st["glass"] = int(min(1000, max(50, to_float(data.get("glass")) or 250)))
    if "plate" in data:   # průměr talíře v cm (měřítko pro odhad porcí); prázdné = smazat
        v = data.get("plate")
        if v is None or v == "" or v is False:
            st.pop("plate", None)
        else:
            pl = to_float(v)
            if not (PLATE_MIN <= pl <= PLATE_MAX):
                raise HTTPException(400, "Průměr talíře musí být 20 až 32 cm.")   # PLATE_MIN a PLATE_MAX, text je pevný kvůli překladu
            st["plate"] = int(round(pl))
    if "calib" in data:
        st["calib"] = bool(data.get("calib"))
    if "second" in data:   # kdy volat druhého poskytovatele: vždy / jen u velkých nebo nejistých jídel / nikdy
        if data.get("second") not in ("always", "uncertain", "never"):
            raise HTTPException(400, "Neplatná volba.")
        st["second"] = data["second"]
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
            r = ask({**p, "model": model}, TEST_B64, "Jakou barvu má tento obrázek? Odpověz jedním slovem.", lambda s: {"text": s.strip()[:40]}, time.time() + p["timeout"] + 5)
            return {"model": model, "ok": True, "sec": round(time.time() - t, 1), "text": r["text"]}
        except Exception as e:
            return {"model": model, "ok": False, "sec": round(time.time() - t, 1), "error": str(e)[:160]}

    ticket = ai_acquire(uid, 0)   # test nestojí kvótu, ale počítá se do souběhu
    try:
        ex = ThreadPoolExecutor(max(1, len(models)))
        futs = [ex.submit(one, m) for m in models]
        done, _ = wait(futs, timeout=p["timeout"] + 10)
        ex.shutdown(wait=False, cancel_futures=True)
    finally:
        ai_release(ticket)
    return {"results": [f.result() if f in done else {"model": m, "ok": False, "error": "časový limit"} for f, m in zip(futs, models)]}


# ---------- analýza jídla (více modelů, předběžný výsledek, databáze) ----------
def parse_model_output(text: str) -> dict:
    data = extract_json(text, "items")
    raw = data.get("items")
    items = []
    for i in (raw if isinstance(raw, list) else [])[:60]:
        if not isinstance(i, dict):
            continue
        it = {"name": str(i.get("name", "?")).strip()[:40] or "?", "grams": min(to_float(i.get("grams")), 5000.0),
              "kcal_per_100g": min(to_float(i.get("kcal_per_100g")), 900.0)}
        for k in ("protein", "carbs", "sugar", "fat", "fiber", "satfat", "salt"):
            it[k + "_per_100g"] = min(to_float(i.get(k + "_per_100g")), 100.0)
        it["db_query"] = str(i.get("db_query") or "")[:80]
        if it["kcal_per_100g"] == 0 and it["protein_per_100g"] + it["carbs_per_100g"] + it["fat_per_100g"] > 0:
            it["kcal_per_100g"] = min(900.0, 4 * it["protein_per_100g"] + 4 * it["carbs_per_100g"] + 9 * it["fat_per_100g"])   # model dal makra a zapomněl kcal
        if it["carbs_per_100g"] > 0:
            it["sugar_per_100g"] = min(it["sugar_per_100g"], it["carbs_per_100g"])
        it["satfat_per_100g"] = min(it["satfat_per_100g"], it["fat_per_100g"])
        items.append(it)
    return {"items": items, "note": str(data.get("note", ""))[:1000], "health": min(10.0, to_float(data.get("health_score"))),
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
    img.thumbnail((AI_IMAGE_PX, AI_IMAGE_PX))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    th = img.copy()
    th.thumbnail((720, 720))
    tb = io.BytesIO()
    th.save(tb, "JPEG", quality=78)
    return base64.b64encode(buf.getvalue()).decode(), "data:image/jpeg;base64," + base64.b64encode(tb.getvalue()).decode()


ERR_TEXT = {
    "auth": "Klíč AI poskytovatele nebyl přijat. Zkontroluj ho v Nastavení.",
    "model": "Model nebo adresa API neexistuje. Zkontroluj název modelu a adresu v Nastavení.",
    "request": "Poskytovatel AI požadavek odmítl, model možná nepodporuje fotky. Zkus jiný model.",
    "rate": "Poskytovatel AI hlásí vyčerpaný limit nebo velké vytížení. Zkus to později.",
    "network": "K poskytovateli AI se nepodařilo připojit. Zkontroluj internet na počítači s aplikací.",
    "timeout": "Poskytovatel AI neodpověděl včas. Zkus to znovu.",
    "server": "Poskytovatel AI má chybu na své straně. Zkus to později.",
    "format": "Model odpověděl ve špatném formátu. Zkus to znovu nebo jiný model.",
    "address": "Adresa AI poskytovatele není správná nebo není dostupná. Zkontroluj ji v Nastavení.",
    "other": "Analýza selhala.",
}
KIND_ORDER = ["auth", "model", "request", "rate", "network", "timeout", "server", "format", "address", "other"]


class AIError(Exception):
    """Chyba AI volání s druhem (auth, model, request, rate, network, timeout, server, format, address, other)."""

    def __init__(self, kind, msg=""):
        super().__init__(msg)
        self.kind = kind


def classify_error(e):
    if isinstance(e, AIError):
        return e.kind
    st = getattr(e, "status_code", None)
    if isinstance(st, int):
        if st in (401, 403):
            return "auth"
        if st == 404:
            return "model"
        if st in (400, 422):
            return "request"
        if st in (408, 504):
            return "timeout"
        if st == 429:
            return "rate"
        return "server" if st >= 500 else "other"
    name = type(e).__name__
    if "Timeout" in name or isinstance(e, TimeoutError):
        return "timeout"
    if "Connection" in name or isinstance(e, OSError):
        return "network"
    if isinstance(e, ValueError):
        return "format"
    return "other"


def best_kind(kinds):
    return next((k for k in KIND_ORDER if k in kinds), "other")


def analyze_budget():
    """Celkový čas na jednu analýzu v sekundách (ANALYZE_TIMEOUT, 20 až 300, výchozí 60)."""
    return env_num("ANALYZE_TIMEOUT", 60.0, 20.0, 300.0)


def ai_acquire(uid, cost=1):
    """Jediná brána pro všechny AI požadavky (fotka, text, etiketa, test poskytovatele): souběh a denní kvóta na účet.
    Kvóta se kontroluje před započtením, zamítnutý požadavek se nepočítá. Vrací lístek pro ai_release()."""
    day = date.today().isoformat()
    limit = env_num("DAILY_LIMIT", 60, 1, 100000, int)
    with AI_LOCK:
        for k in [k for k in USAGE if k[1] != day]:
            USAGE.pop(k, None)
        if ACTIVE.get(uid, 0) >= 3:
            raise HTTPException(429, "Příliš mnoho běžících analýz, počkej chvíli.")
        if cost and USAGE.get((uid, day), 0) + cost > limit:
            raise HTTPException(429, "Denní limit analýz byl vyčerpán.")
        if cost:
            USAGE[(uid, day)] = USAGE.get((uid, day), 0) + cost
        ACTIVE[uid] = ACTIVE.get(uid, 0) + 1
    return (uid, day, cost)


def ai_release(ticket, refund=False):
    """Uvolní souběh a při neúspěchu vrátí započtenou kvótu."""
    uid, day, cost = ticket
    with AI_LOCK:
        n = ACTIVE.get(uid, 0) - 1
        if n > 0:
            ACTIVE[uid] = n
        else:
            ACTIVE.pop(uid, None)
        if refund and cost and (uid, day) in USAGE:
            USAGE[(uid, day)] = max(0, USAGE[(uid, day)] - cost)


def ask(p, b64, prompt, parser=None, deadline=None):
    """Zeptá se poskytovatele. V p["model"] může být seznam modelů oddělený čárkou (zkouší se popořadě), vše do společného termínu `deadline`.
    Při chybě klíče, sítě nebo limitu se další modely nezkoušejí (u stejného poskytovatele by nepomohly)."""
    parser = parser or parse_model_output
    deadline = deadline or time.time() + analyze_budget()
    if not p.get("trusted"):
        try:
            check_public_url(p["base_url"])
        except ValueError as e:
            raise AIError("address", str(e))
    from openai import DefaultHttpxClient
    hooks = {"request": [lambda r: r.headers.pop("authorization", None)]} if p["api_key"].lower() in ("anonymous", "none") else {}
    extra = {"http_client": DefaultHttpxClient(follow_redirects=False, event_hooks=hooks)}
    client = OpenAI(base_url=p["base_url"], api_key=p["api_key"], timeout=p.get("timeout") or 35, max_retries=0, **extra)
    content = [{"type": "text", "text": prompt}]
    for im in (b64 if isinstance(b64, list) else ([b64] if b64 else [])):
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{im}"}})
    errs, kinds = [], []
    for model in [x.strip() for x in p["model"].split(",") if x.strip()]:
        kw = {}
        if "gpt-4" in model:
            kw["temperature"] = 0.2
        elif model.startswith("gemini"):
            kw["reasoning_effort"] = "low"
        for attempt in range(3):
            left = deadline - time.time()
            if left < 3:
                errs.append(f"{model}: časový limit")
                kinds.append("timeout")
                break
            try:
                resp = client.chat.completions.create(model=model, messages=[{"role": "user", "content": content}],
                                                      timeout=min(p.get("timeout") or 35, left), **kw)
                if isinstance(resp, str):
                    raise ValueError(f"adresa {p['base_url']} nevrací JSON (je to adresa API, ne webové stránky?): {resp[:50]!r}")
                r = parser(resp.choices[0].message.content or "")
                r["model"] = model
                return r
            except Exception as e:
                if "reasoning_effort" in kw and "reasoning" in str(e).lower():
                    kw.pop("reasoning_effort")
                    continue
                kind = classify_error(e)
                if attempt < 2 and kind == "server" and ("503" in str(e) or "high demand" in str(e) or "overloaded" in str(e).lower()):
                    time.sleep(min(2 + attempt * 2, max(0.0, deadline - time.time() - 3)))
                    continue
                errs.append(f"{model}: {str(e)[:90]}")
                kinds.append(kind)
                print("Model", model, "selhal:", e)
                break
        if (kinds and kinds[-1] in ("auth", "network", "rate")) or deadline - time.time() < 3:
            break
    raise AIError(best_kind(kinds), "; ".join(errs))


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


_usda_cache = {}   # (dotaz, typy, počet) -> (čas, výsledek); nejvýš 500 položek a platnost 24 hodin
USDA_CACHE_MAX, USDA_CACHE_TTL = 500, 86400


def usda_cached(q, types, size):
    k = (q.lower(), types, size)
    now = time.time()
    hit = _usda_cache.get(k)
    if hit and now - hit[0] < USDA_CACHE_TTL:
        return hit[1]
    res = search_usda(q, types, size)
    if res:   # prázdný výsledek (často chyba sítě) se neukládá, ať se příště zkusí znovu
        if len(_usda_cache) >= USDA_CACHE_MAX:
            for old in sorted(_usda_cache, key=lambda x: _usda_cache[x][0])[:USDA_CACHE_MAX // 5]:
                _usda_cache.pop(old, None)
        _usda_cache[k] = (now, res)
    return res


DB_VERIFY_TIMEOUT = 8.0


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
            return it

    if not items:
        return
    ex = ThreadPoolExecutor(max(1, len(items)))
    futs = {ex.submit(one, dict(it)): n for n, it in enumerate(items)}   # vlákna pracují na kopiích
    done, _ = wait(list(futs), timeout=DB_VERIFY_TIMEOUT)
    ex.shutdown(wait=False, cancel_futures=True)
    for f in done:   # do položek se zapisuje jen tady, a jen z hotových výsledků (pozdní vlákno už nic nepřepíše)
        try:
            res = f.result()
        except Exception:
            res = None
        if res:
            items[futs[f]].update(res)


def kcal_range(kcal, spread):
    """Odhad, v jakém rozmezí asi leží skutečné kalorie. Heuristika podle studií o odhadu porcí z fotek:
    jednotlivé jídlo bývá mimo o desítky procent a modely porce spíš podceňují, takže horní mez je dál než dolní.
    Šířku zužuje shoda modelů (spread); u jednoho modelu se počítá s ±30 %. Pro drobnosti rozsah nemá smysl."""
    if not kcal or kcal < 50:
        return None
    rel = 0.30 if spread is None else min(0.45, max(0.15, 0.15 + 0.8 * spread))
    r10 = lambda x: int(round(x / 10.0)) * 10
    return {"low": r10(kcal * (1 - 0.7 * rel)), "high": r10(kcal * (1 + rel))}


def build(ok, errors, empty, thumb, pending, n_prov, verify=True, calib=None):
    """verify=False: rychlý první výsledek hned z odpovědi modelu (hodnoty z USDA se doplní dalším sestavením)."""
    info = {"failed": errors, "configured": n_prov, "pending": pending, "verifying": not verify}
    if not ok:
        return {"items": [], "note": "", "thumb": thumb, "health": 0, "estimates": [], "spread": None, "need_more": "", **info}
    ok = copy.deepcopy(ok)
    all_tots = [total(r) for _, r in ok]
    before = {id(r): total(r) for _, r in ok}   # součty před úpravou porce v consensus()
    kept, base = consensus(ok)
    kt = [before[id(r)] for _, r in kept]
    mean_kept = sum(kt) / len(kt)
    spread = (max(kt) - min(kt)) / mean_kept if len(kept) > 1 and mean_kept > 0 else None   # jen z modelů, které se opravdu použily
    if calib:   # posun podle uživatelových oprav (volitelné): gramy × faktor
        for it in base["items"]:
            it["grams"] = round(to_float(it.get("grams")) * calib, 1)
    if verify:
        db_verify(base["items"])
    needs = [r.get("need_more", "") for _, r in kept if r.get("need_more")]
    need_more = needs[0] if needs and len(needs) * 2 >= len(kept) else ""
    return {"items": base["items"], "note": base["note"], "need_more": need_more, "thumb": thumb, "health": sum(r["health"] for _, r in kept) / len(kept),
            "estimates": [round(t) for t in all_tots], "spread": spread, "models": [n for n, _ in kept],
            "verified": sum(1 for i in base["items"] if i.get("src")), "range": kcal_range(total(base), spread), "calibrated": calib, **info}


def _nth_sunday(y, mo, n):
    d = date(y, mo, 1)
    return d + timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))


def _pt_offset(u):
    """Posun pacifického času od UTC v hodinách (-8 zima, -7 léto; USA: 2. neděle v březnu až 1. neděle v listopadu v 2:00). Bez knihovny tzdata."""
    start = datetime(u.year, 3, _nth_sunday(u.year, 3, 2).day, 10, tzinfo=timezone.utc)
    end = datetime(u.year, 11, _nth_sunday(u.year, 11, 1).day, 9, tzinfo=timezone.utc)
    return -7 if start <= u < end else -8


def gemini_reset_utc(now):
    """Kdy se obnoví denní limit Gemini: půlnoc pacifického času (UTC datetime)."""
    u = now.astimezone(timezone.utc)
    local = u + timedelta(hours=_pt_offset(u))
    mid = datetime(local.year, local.month, local.day, tzinfo=timezone.utc) + timedelta(days=1)
    cands = [mid - timedelta(hours=o) for o in (-8, -7)]
    return min(c for c in cands if c > u and _pt_offset(c) == (-8 if c == cands[0] else -7))


def backup_due(now, at, have_today, last_try):
    """Je na řadě noční záloha? now = místní čas serveru, at = "HH:MM"."""
    if have_today:
        return False
    hh, mm = int(at[:2]), int(at[3:])
    if now < now.replace(hour=hh, minute=mm, second=0, microsecond=0):
        return False
    return not (last_try and now - last_try < timedelta(hours=1))


def _prune_backups(folder, keep=14):
    old = sorted(p for p in folder.glob("sousto-*") if p.is_dir() and re.fullmatch(r"sousto-\d{4}-\d{2}-\d{2}", p.name))[:-keep]
    for p in old:
        shutil.rmtree(p, ignore_errors=True)


def slim_env(folder):
    """.env pro druhou kopii zálohy (bývá v cloudu): jen SECRET_KEY, bez hesla k webu a API klíčů."""
    try:
        lines = (folder / ".env").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None
    return "\n".join(["# Zkráceno: nastav znovu SITE_PASSWORD a ostatní hodnoty podle .env.example.",
                      "# Shortened: set SITE_PASSWORD and the other values again, see .env.example.",
                      "SITE_PASSWORD=change-me"] + [x for x in lines if x.strip().startswith("SECRET_KEY=")]) + "\n"


def auto_backup_once():
    """Spustí tools/backup.py (stejná logika jako ruční záloha) a volitelně zkopíruje výsledek do BACKUP_COPY_DIR. Vrací (ok, text), nikdy nevyhodí výjimku."""
    try:
        env = dict(os.environ, SOUSTO_DATA=str(DATA_DIR))
        r = subprocess.run([sys.executable, str(BACKUP_SCRIPT)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        print("Automatická záloha selhala:", str(e)[:200])
        return False, str(e)[:200]
    out = ((r.stdout or "") + (r.stderr or "")).strip()[-300:]
    if r.returncode != 0:
        print("Automatická záloha selhala (kód %s): %s" % (r.returncode, out))
        return False, out
    if BACKUP_COPY_DIR:
        try:
            name = "sousto-" + date.today().isoformat()
            dst = Path(BACKUP_COPY_DIR)
            dst.mkdir(parents=True, exist_ok=True)
            tmp = dst / (name + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            src = DATA_DIR / "backups" / name
            shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(".env"))   # celý .env se do druhé složky ani na chvíli nedostane
            env_copy = slim_env(src)
            if env_copy is not None:
                (tmp / ".env").write_text(env_copy, encoding="utf-8")
            aside = dst / (name + ".old")   # dnešní kopie se maže až po úspěšném přejmenování nové
            if (dst / name).exists():
                shutil.rmtree(aside, ignore_errors=True)
                (dst / name).rename(aside)
            try:
                tmp.rename(dst / name)
            except OSError:
                if aside.exists() and not (dst / name).exists():
                    aside.rename(dst / name)
                raise
            shutil.rmtree(aside, ignore_errors=True)
            _prune_backups(dst)
        except OSError as e:
            print("Kopie zálohy do BACKUP_COPY_DIR selhala:", str(e)[:200])
            return True, out + " (kopie do druhé složky selhala)"
    return True, out


def ping_health(url, timeout=10):
    """GET na hlídací adresu. Vrací True/False, nikdy nevyhodí výjimku ani neblokuje déle než timeout."""
    if not re.match(r"https?://", url or "", re.I):
        return False
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            r.read(1)
            return r.status < 400
    except Exception:
        return False


def _background_loop():
    last_try, last_ping = None, 0.0
    while True:
        time.sleep(30)
        try:
            now = datetime.now()
            if AUTO_BACKUP:
                have = (DATA_DIR / "backups" / ("sousto-" + now.date().isoformat()) / "data.db").is_file()
                if backup_due(now, AUTO_BACKUP_TIME, have, last_try):
                    last_try = now
                    auto_backup_once()
            if HEALTHCHECK_URL and time.time() - last_ping >= 300:
                last_ping = time.time()
                ping_health(HEALTHCHECK_URL)
        except Exception as e:
            print("Úloha na pozadí:", str(e)[:200])


JOB_WAIT_MAX = 15.0     # nejdéle tolik sekund drží server dotaz na stav úlohy (long-poll)
JOB_WAIT_CONC = 8        # nejvýš tolik současně čekajících dotazů (každý zabírá vlákno)
JOB_WAITING = 0
_jw_lock = threading.Lock()


def touch_job(job, done=False):
    """Zvýší verzi úlohy (nebo ji dokončí) a probudí čekající dotazy."""
    cv = job.get("cv")
    if cv is None:
        if done:
            job["done"] = True
        else:
            job["v"] += 1
        return
    with cv:
        if done:
            job["done"] = True
        else:
            job["v"] += 1
        cv.notify_all()


def uncertain_meal(r):
    """Velké nebo nejisté jídlo, u kterého se vyplatí druhý názor: nad 600 kcal, 5 a více položek nebo model žádá další fotku."""
    return total(r) >= 600 or len(r["items"]) >= 5 or bool(r.get("need_more"))


def run_job(job, provs, b64, prompt, thumb, ticket=None):
    ok, errors, kinds, empty = [], [], [], False
    try:
        t0 = time.time()
        calib = calib_factor(job["uid"]) if job.get("uid") else None
        budget = analyze_budget()
        mode = load_settings(job["uid"]).get("second", "always") if job.get("uid") and len(provs) > 1 else "always"
        ex = ThreadPoolExecutor(len(provs))
        first_provs, deferred = (provs, []) if mode == "always" else (provs[:1], list(provs[1:]))
        n_used = len(provs)
        pend = {ex.submit(ask, p, b64, prompt, None, t0 + budget): p for p in first_provs}
        first = None
        hard = budget + 2   # ask() končí o něco dřív a vrátí srozumitelnou chybu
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
                    kind = classify_error(e)
                    kinds.append(kind)
                    errors.append(f"{p['name']}: {ERR_TEXT[kind]}")   # klientovi jen kategorie, podrobnosti (adresy, části klíčů) jen do logu
                    print("AI chyba", p["name"], kind, str(e)[:300])
            if deferred and not pend:   # první poskytovatel doběhl: druhý jen jako záloha při selhání, nebo u velkého či nejistého jídla
                if not ok or (mode == "uncertain" and uncertain_meal(ok[0][1])):
                    for p in deferred:
                        pend[ex.submit(ask, p, b64, prompt, None, t0 + budget)] = p
                else:
                    n_used -= len(deferred)
                deferred = []
            if ok and pend:
                job["result"] = build(ok, errors, empty, thumb, len(pend), n_used, verify=False, calib=calib)
                touch_job(job)
        for p in pend.values():
            errors.append(f"{p['name']}: časový limit")
            kinds.append("timeout")
        ex.shutdown(wait=False, cancel_futures=True)
        if ok:   # nejdřív odhad z modelu, ověření v USDA (až několik sekund) se doplní hned potom
            job["result"] = build(ok, errors, empty, thumb, 0, n_used, verify=False, calib=calib)
            touch_job(job)
        job["result"] = build(ok, errors, empty, thumb, 0, n_used, calib=calib)
        touch_job(job)
        if not ok and not empty:
            job["error"] = ERR_TEXT[best_kind(kinds)]
            if best_kind(kinds) == "rate" and any("generativelanguage.googleapis.com" in (p.get("base_url") or "") for p in provs):
                job["reset"] = gemini_reset_utc(datetime.now(timezone.utc)).astimezone().strftime("%H:%M")   # místní čas serveru
    except Exception as e:
        job["error"] = str(e)[:300]
    finally:
        if ticket:
            ai_release(ticket, refund=bool(job.get("error")))   # za neúspěšnou analýzu se kvóta vrací
        touch_job(job, done=True)


def localize_prompt(prompt, lang):
    """Jazyk výstupu modelu podle jazyka rozhraní (čeština zůstává zdrojem)."""
    if lang in LANG_NAMES:
        ln = LANG_NAMES[lang]
        prompt = (prompt.replace("krátký název česky", f"short name in {ln}").replace("krátká poznámka o nejistotě odhadu", f"short note about the uncertainty (in {ln})")
                  .replace("jednu krátkou větu česky", f"one short sentence in {ln}").replace("název produktu", f"product name in {ln}"))
    return prompt


def start_job(b64, prompt, thumb, lang, uid):
    provs = effective_providers(uid)
    if not provs:
        raise HTTPException(409, "Nemáš nastavený žádný AI klíč. Přidej ho v Nastavení.")
    now = time.time()
    for k in [k for k, j in JOBS.items() if now - j["t"] > 900]:
        JOBS.pop(k, None)
    if len(JOBS) > 200:
        raise HTTPException(429, "Příliš mnoho běžících analýz, počkej chvíli.")
    ticket = ai_acquire(uid, 1)
    prompt = localize_prompt(prompt, lang)
    jid = secrets.token_urlsafe(8)
    job = {"t": now, "uid": uid, "done": False, "result": None, "error": None, "v": 0, "cv": threading.Condition()}
    JOBS[jid] = job
    try:
        threading.Thread(target=run_job, args=(job, provs, b64, prompt, thumb, ticket), daemon=True).start()
    except Exception:
        JOBS.pop(jid, None)
        ai_release(ticket, refund=True)
        raise
    return {"job": jid}


@app.get("/api/job/{jid}")
def get_job(jid: str, since: int = -1, wait: int = 0, uid: int = Depends(current_user)):
    """Stav úlohy. S wait=1 a since=<v> server drží dotaz, dokud se verze nezvýší nebo úloha nedoběhne (nejdéle JOB_WAIT_MAX s)."""
    global JOB_WAITING
    j = JOBS.get(jid)
    if not j or j["uid"] != uid:
        raise HTTPException(404, "Úloha nenalezena")
    cv = j.get("cv")
    if wait and cv is not None and not j["done"] and j["v"] <= since:
        with _jw_lock:
            slot = JOB_WAITING < JOB_WAIT_CONC
            if slot:
                JOB_WAITING += 1
        if slot:   # když je čekajících moc, odpoví se hned a klient to zkusí znovu (jako dřív)
            try:
                end = time.monotonic() + JOB_WAIT_MAX
                with cv:
                    while not j["done"] and j["v"] <= since:
                        left = end - time.monotonic()
                        if left <= 0:
                            break
                        cv.wait(left)
            finally:
                with _jw_lock:
                    JOB_WAITING -= 1
    return {"done": j["done"], "result": j["result"], "error": j["error"], "v": j["v"], "reset": j.get("reset")}


@app.post("/api/analyze")
def analyze(photo: UploadFile = File(...), extra: list[UploadFile] | None = File(None), hint: str = Form(""), lang: str = Form("cs"),
            uid: int = Depends(current_user)):
    b64, thumb = prep_image(photo.file)
    imgs = [b64] + [prep_image(f.file)[0] for f in (extra or [])[:4]]
    prompt = PROMPT + (f"\n\nUpřesnění od uživatele (ber v potaz): {hint[:300]}" if hint else "") + plate_note(uid)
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
    d = extract_json(text, "kcal_per_100g")
    carbs = min(to_float(d.get("carbs_per_100g")), 100.0)
    sugar = min(to_float(d.get("sugar_per_100g")), 100.0)
    return {"name": str(d.get("name") or "Produkt z etikety").strip()[:50], "grams": min(to_float(d.get("grams")) or 100, 5000.0),
            "kcal_per_100g": min(to_float(d.get("kcal_per_100g")), 900.0), "protein_per_100g": min(to_float(d.get("protein_per_100g")), 100.0),
            "carbs_per_100g": carbs, "sugar_per_100g": min(sugar, carbs) if carbs > 0 else sugar,
            "fat_per_100g": min(to_float(d.get("fat_per_100g")), 100.0), "fiber_per_100g": min(to_float(d.get("fiber_per_100g")), 100.0),
            "satfat_per_100g": min(to_float(d.get("satfat_per_100g")), 100.0), "salt_per_100g": min(to_float(d.get("salt_per_100g")), 100.0), "src": "etiketa"}


@app.post("/api/analyze_label")
def analyze_label(photo: UploadFile = File(...), lang: str = Form("cs"), uid: int = Depends(current_user)):
    provs = effective_providers(uid)
    if not provs:
        raise HTTPException(409, "Nemáš nastavený žádný AI klíč. Přidej ho v Nastavení.")
    b64, thumb = prep_image(photo.file)
    ticket = ai_acquire(uid, 1)   # etiketa jde stejnou branou jako ostatní analýzy
    found, errors = None, []
    try:
        deadline = time.time() + analyze_budget()
        prompt = localize_prompt(LABEL_PROMPT, lang)
        ex = ThreadPoolExecutor(len(provs))
        pend = {ex.submit(ask, p, b64, prompt, parse_label, deadline): p for p in provs}   # poskytovatelé paralelně, vyhraje první čitelný výsledek
        while pend and found is None:
            left = deadline + 2 - time.time()
            if left <= 0:
                break
            done, _ = wait(list(pend), timeout=left, return_when=FIRST_COMPLETED)
            if not done:
                break
            for f in done:
                p = pend.pop(f)
                try:
                    it = f.result()
                    if it["kcal_per_100g"] > 0 and found is None:
                        found = it
                    elif it["kcal_per_100g"] <= 0:
                        errors.append(f"{p['name']}: bez hodnot")
                except Exception as e:
                    errors.append(f"{p['name']}: {ERR_TEXT[classify_error(e)]}")
                    print("AI chyba (etiketa)", p["name"], classify_error(e), str(e)[:300])
        for p in pend.values():
            errors.append(f"{p['name']}: časový limit")
        ex.shutdown(wait=False, cancel_futures=True)
    finally:
        ai_release(ticket, refund=found is None)
    if found is not None:
        return {"item": found, "thumb": thumb}
    raise HTTPException(422, "Etiketu se nepodařilo přečíst. Vyfoť ji ostře a celou. " + " | ".join(errors))


# ---------- deník ----------
class MealIn(BaseModel):
    day: str | None = None
    name: str
    kcal: float
    protein: float
    carbs: float
    fat: float
    items: list[dict] | None = None   # None = u úpravy beze změny, u nového jídla prázdný seznam
    thumb: str | None = None
    health: float | None = None
    fav: int | None = None
    ts: str | None = None
    sugar: float | None = None
    fiber: float | None = None
    satfat: float | None = None
    salt: float | None = None
    op: str | None = None   # klientský identifikátor operace (ochrana proti dvojímu uložení)


DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TS_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
THUMB_RE = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


DAY_MIN, DAY_MAX = date(2000, 1, 1), date(2100, 12, 31)


def valid_day(d):
    if not isinstance(d, str) or not DAY_RE.fullmatch(d):
        raise HTTPException(400, "Neplatné datum.")
    try:
        dt = date.fromisoformat(d)
    except ValueError:
        raise HTTPException(400, "Neplatné datum.")
    if not DAY_MIN <= dt <= DAY_MAX:
        raise HTTPException(400, "Datum je mimo povolený rozsah.")
    return d


def clean_meal(m):
    """Ověří a ořízne data jídla (náhled musí být obrázek, čas HH:MM, rozumné hodnoty)."""
    thumb = m.thumb or None
    if thumb is not None and (len(thumb) > 400_000 or not THUMB_RE.fullmatch(thumb)):
        raise HTTPException(400, "Neplatný náhled.")
    ts = m.ts or None
    if ts is not None and not TS_RE.fullmatch(ts):
        raise HTTPException(400, "Neplatný čas.")
    items = json.dumps(clean_items(m.items or []), ensure_ascii=False, allow_nan=False)
    if len(items) > 40_000:
        raise HTTPException(400, "Příliš dlouhý seznam surovin.")
    return {"day": valid_day(m.day) if m.day else date.today().isoformat(), "ts": ts, "name": m.name.strip()[:120] or "Jídlo",
            "kcal": min(to_float(m.kcal), 20000.0), "protein": min(to_float(m.protein), 2000.0), "carbs": min(to_float(m.carbs), 5000.0),
            "sugar": min(to_float(m.sugar), 5000.0), "fat": min(to_float(m.fat), 2000.0), "items": items,
            "fiber": min(to_float(m.fiber), 1000.0), "satfat": min(to_float(m.satfat), 1000.0), "salt": min(to_float(m.salt), 200.0), "thumb": thumb,
            "health": None if m.health is None else min(10.0, to_float(m.health)), "fav": None if m.fav is None else int(bool(m.fav))}


@app.post("/api/meals")
def add_meal(m: MealIn, uid: int = Depends(current_user)):
    d = clean_meal(m)
    op = (m.op or "")[:64]
    with OPS_LOCK:
        if op:
            now = time.time()
            for k in [k for k, v in RECENT_OPS.items() if now - v[0] > 600]:
                RECENT_OPS.pop(k, None)
            hit = RECENT_OPS.get((uid, op))
            if hit:   # stejná operace do 10 minut (dvojité klepnutí, opakovaný požadavek) = stejné jídlo, ne další
                return {"ok": True, "id": hit[1], "duplicate": True}
        with db() as c:
            cur = c.execute("INSERT INTO entries (day, ts, name, kcal, protein, carbs, sugar, fat, items, thumb, health, fav, fiber, satfat, salt, user_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (d["day"], d["ts"] or datetime.now().strftime("%H:%M"), d["name"], d["kcal"], d["protein"], d["carbs"],
                   d["sugar"], d["fat"], d["items"], d["thumb"], d["health"], d["fav"] or 0, d["fiber"], d["satfat"], d["salt"], uid))
        if op:
            RECENT_OPS[(uid, op)] = (time.time(), cur.lastrowid)
    return {"ok": True, "id": cur.lastrowid}


@app.put("/api/meals/{meal_id}")
def update_meal(meal_id: int, m: MealIn, uid: int = Depends(current_user)):
    """Úprava jídla. Co klient neuvede (`day`, `ts`, `items`, `thumb`, `health`, `sugar`, `fiber`, `satfat`, `salt`, `fav`), zůstane, jak bylo;
    prázdný řetězec v `thumb` náhled smaže. Oblíbené se řídí názvem: hvězdičku z oblíbeného jídla odebere všem jídlům stejného
    názvu, úprava neoblíbeného jídla ostatním oblíbeným nesahá."""
    d = clean_meal(m)
    new_day = valid_day(m.day) if m.day else None
    with db() as c:
        old = c.execute("SELECT name, fav FROM entries WHERE id = ? AND user_id = ?", (meal_id, uid)).fetchone()
        if not old:
            raise HTTPException(404, "Jídlo nenalezeno.")
        fav = old["fav"] if d["fav"] is None else d["fav"]
        keep = lambda field, val: None if getattr(m, field) is None else val
        c.execute("UPDATE entries SET name=?, day=COALESCE(?, day), ts=COALESCE(?, ts), kcal=?, protein=?, carbs=?, sugar=COALESCE(?, sugar), fat=?, "
                  "items=COALESCE(?, items), thumb=CASE WHEN ? THEN NULL ELSE COALESCE(?, thumb) END, health=COALESCE(?, health), fav=?, "
                  "fiber=COALESCE(?, fiber), satfat=COALESCE(?, satfat), salt=COALESCE(?, salt) WHERE id=? AND user_id=?",
                  (d["name"], new_day, d["ts"], d["kcal"], d["protein"], d["carbs"], keep("sugar", d["sugar"]), d["fat"], keep("items", d["items"]),
                   1 if m.thumb == "" else 0, d["thumb"], d["health"], fav, keep("fiber", d["fiber"]), keep("satfat", d["satfat"]), keep("salt", d["salt"]),
                   meal_id, uid))
        if old["fav"] and not fav:
            c.execute("UPDATE entries SET fav = 0 WHERE user_id = ? AND name = ?", (uid, old["name"]))
    return {"ok": True}


@app.get("/api/meals")
def list_meals(day: str | None = None, uid: int = Depends(current_user)):
    day = valid_day(day) if day else date.today().isoformat()
    with db() as c:
        rows = c.execute("SELECT * FROM entries WHERE day = ? AND user_id = ? ORDER BY id DESC", (day, uid)).fetchall()
    return {"day": day, "items": [entry_out(r) for r in rows]}


@app.delete("/api/meals/{meal_id}")
def delete_meal(meal_id: int, uid: int = Depends(current_user)):
    with db() as c:
        cur = c.execute("DELETE FROM entries WHERE id = ? AND user_id = ?", (meal_id, uid))
        if cur.rowcount == 0:
            raise HTTPException(404, "Jídlo nenalezeno.")
    return {"ok": True}


@app.get("/api/days")
def days(start: str, end: str, uid: int = Depends(current_user)):
    valid_day(start)
    valid_day(end)
    span = (date.fromisoformat(end) - date.fromisoformat(start)).days
    if span < 0 or span > 400:
        raise HTTPException(400, "Neplatný rozsah dnů (nejvýše 400).")
    with db() as c:
        rows = c.execute("SELECT day, SUM(kcal) kcal, SUM(protein) protein, SUM(carbs) carbs, COALESCE(SUM(sugar), 0) sugar, SUM(fat) fat, COALESCE(SUM(fiber), 0) fiber, COALESCE(SUM(satfat), 0) satfat, COALESCE(SUM(salt), 0) salt FROM entries "
                         "WHERE user_id = ? AND day BETWEEN ? AND ? GROUP BY day", (uid, start, end)).fetchall()
    return {"days": {r["day"]: dict(r) for r in rows}}


WEEK_GOOD_LO, WEEK_GOOD_HI = 0.85, 1.10   # den je "v cíli", když je kcal mezi 85 % a 110 % cíle


def _week_stats(rows, start, goal_kcal):
    days = {}
    for r in rows:
        d = days.setdefault(r["day"], {"kcal": 0.0, "protein": 0.0, "n": 0, "evening": 0.0})
        d["kcal"] += r["kcal"] or 0
        d["protein"] += r["protein"] or 0
        d["n"] += 1
        try:
            if int(str(r["ts"] or "12:00")[:2]) >= 18:
                d["evening"] += r["kcal"] or 0
        except ValueError:
            pass
    out = []
    for i in range(7):
        k = (start + timedelta(days=i)).isoformat()
        d = days.get(k, {"kcal": 0.0, "protein": 0.0, "n": 0, "evening": 0.0})
        out.append({"day": k, **d})
    logged = [d for d in out if d["n"]]
    n = len(logged)
    tot_k = sum(d["kcal"] for d in logged)
    return {"days": out, "days_logged": n,
            "avg": {"kcal": round(tot_k / n) if n else 0, "protein": round(sum(d["protein"] for d in logged) / n) if n else 0},
            "days_in_goal": sum(1 for d in logged if WEEK_GOOD_LO * goal_kcal <= d["kcal"] <= WEEK_GOOD_HI * goal_kcal) if goal_kcal else 0,
            "evening_share": round(sum(d["evening"] for d in logged) / tot_k, 3) if tot_k else 0}


@app.get("/api/week")
def week(end: str = "", uid: int = Depends(current_user)):
    """Týdenní souhrn bez váhy: sedm dní končících `end` (výchozí dnes), průměr jen ze zapsaných dnů, dny v cíli a srovnání s minulým týdnem."""
    end_d = date.fromisoformat(valid_day(end)) if end else date.today()
    goals = settings_view(load_settings(uid))
    goal = to_float(goals.get("kcal")) or 0
    with db() as c:
        def rows(e):
            s0 = e - timedelta(days=6)
            return s0, c.execute("SELECT day, ts, kcal, protein FROM entries WHERE user_id = ? AND day BETWEEN ? AND ?", (uid, s0.isoformat(), e.isoformat())).fetchall()
        s1, r1 = rows(end_d)
        s2, r2 = rows(end_d - timedelta(days=7))
    cur, prev = _week_stats(r1, s1, goal), _week_stats(r2, s2, goal)
    return {"end": end_d.isoformat(), "goal": {"kcal": goal, "protein": to_float(goals.get("protein")) or 0},
            **cur, "prev": {"avg": prev["avg"], "days_logged": prev["days_logged"], "days_in_goal": prev["days_in_goal"]}}


@app.get("/api/favorites")
def favorites(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT * FROM entries WHERE user_id = ? AND fav = 1 AND id IN (SELECT MAX(id) FROM entries WHERE user_id = ? AND fav = 1 GROUP BY name) "
                         "ORDER BY id DESC LIMIT 50", (uid, uid)).fetchall()
    return {"items": [light_entry(r) for r in rows]}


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
        c.execute("BEGIN IMMEDIATE")   # čtení a zápis v jednom zámku, souběžná úprava nemůže vyrobit záporný zůstatek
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
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sousto-' + date.today().isoformat() + '.csv"', "Cache-Control": "no-store"})


# ---------- úplná záloha: export a import ----------
BACKUP_FORMAT = 1


@app.get("/api/export/info")
def export_info(uid: int = Depends(current_user)):
    """Orientační velikost zálohy, aby šlo před stažením nabídnout verzi bez fotek."""
    with db() as c:
        r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(LENGTH(thumb)), 0) tb, COALESCE(SUM(LENGTH(items)), 0) ib FROM entries WHERE user_id = ?", (uid,)).fetchone()
    return {"meals": r["n"], "photo_bytes": r["tb"], "bytes": r["tb"] + r["ib"] + r["n"] * 300}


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
        prods = c.execute("SELECT code, name, kcal, protein, carbs, fat, sugar, fiber, satfat, salt, serving FROM products WHERE user_id = ? ORDER BY ts", (uid,)).fetchall()

    def parse(t):
        try:
            v = json.loads(t or "[]")
            return v if isinstance(v, list) else []
        except ValueError:
            return []
    out = {"app": "sousto", "format": BACKUP_FORMAT, "exported": datetime.now().isoformat(timespec="seconds"),
           "settings": {k: st[k] for k in ("profile", "custom", "glass", "plate", "calib", "second") if k in st},
           "meals": [{**{k: r[k] for k in ("day", "ts", "name", "kcal", "protein", "carbs", "sugar", "fat", "fiber", "satfat", "salt", "health", "fav")},
                      "items": parse(r["items"]), "thumb": r["thumb"] if photos else None} for r in meals],
           "water": [{"day": r["day"], "ml": r["ml"]} for r in water],
           "recipes": [{"name": r["name"], "portions": r["portions"], "items": parse(r["items"])} for r in recipes],
           "corrections": [{"name": r["name"], "ai": r["ai"], "usr": r["usr"], "ts": r["ts"]} for r in corr],
           "products": [{k: r[k] for k in r.keys()} for r in prods]}
    return Response(json.dumps(out, ensure_ascii=False), media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sousto-backup-' + date.today().isoformat() + '.json"', "Cache-Control": "no-store"})


PER100_MEAL = ("protein", "carbs", "sugar", "fat", "fiber", "satfat", "salt")


def broken_meal(x):
    """Jídlo ze zálohy s rozbitým číslem: kalorie musí být, ostatní hodnoty smí chybět, ale nesmí to být nesmysl (jinak by se uložila nula)."""
    def num(v):
        try:
            return math.isfinite(float(v))
        except (TypeError, ValueError, OverflowError):
            return False
    if not num(x.get("kcal")):
        return True
    items = [i for i in x["items"] if isinstance(i, dict)] if isinstance(x.get("items"), list) else []
    return any(d.get(k) is not None and not num(d[k]) for d, keys in [(x, PER100_MEAL)] + [(i, ("grams", *PER100)) for i in items] for k in keys)


@app.post("/api/import")
def import_full(data: dict, request: Request, uid: int = Depends(current_user)):
    """Obnova ze zálohy. Nic nemaže: jídla se přidají (duplicity se přeskočí), voda jen za dny bez záznamu, recept se stejným
    názvem se přeskočí, cíle se převezmou jen do účtu, který žádné nemá. Každá položka se ověřuje jako při běžném přidání."""
    key = "imp|" + str(uid)
    check_rate(key, 8)   # počítají se jen neúspěšné pokusy, obnova po dávkách (klient posílá po 200 jídlech) tedy limit nevyčerpá

    def bad(msg):
        note_fail(key)
        raise HTTPException(400, msg)
    if not isinstance(data, dict) or data.get("app") != "sousto" or data.get("format") != BACKUP_FORMAT:
        bad("Toto není záloha ze Sousta.")

    def lst(name, limit):
        v = data.get(name, [])
        if not isinstance(v, list):
            bad("Záloha je poškozená.")
        if len(v) > limit:
            bad("Záloha je příliš velká.")
        return v
    meals, water, recipes, corr = lst("meals", 50_000), lst("water", 20_000), lst("recipes", 200), lst("corrections", 400)
    prods = lst("products", PRODUCT_LIMIT)
    n = {"meals": 0, "duplicates": 0, "invalid": 0, "water_days": 0, "recipes": 0, "corrections": 0, "products": 0}
    with db() as c:
        have = {}   # kolikrát už je který podpis v databázi: záloha smí přidat jen to, co tam ještě chybí (dvě stejné kávy v jedné minutě zůstanou dvě)
        for r in c.execute("SELECT day, ts, name, kcal FROM entries WHERE user_id = ?", (uid,)):
            sg = (r[0], r[1], r[2], round(r[3] or 0, 1))
            have[sg] = have.get(sg, 0) + 1
        for x in meals:
            try:
                if not isinstance(x, dict) or not isinstance(x.get("day"), str) or broken_meal(x):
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
            if have.get(sig, 0) > 0:
                have[sig] -= 1
                n["duplicates"] += 1
                continue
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
            c.execute("DELETE FROM corrections WHERE user_id = ? AND key = ? AND id NOT IN (SELECT id FROM corrections WHERE user_id = ? AND key = ? ORDER BY ts DESC, id DESC LIMIT 8)", (uid, k, uid, k))
        c.execute("DELETE FROM corrections WHERE user_id = ? AND id NOT IN (SELECT id FROM corrections WHERE user_id = ? ORDER BY ts DESC, id DESC LIMIT 400)", (uid, uid))
        # vlastní produkty podle čárového kódu: existující kód se přeskočí, nejvýše PRODUCT_LIMIT na účet
        have = {r[0] for r in c.execute("SELECT code FROM products WHERE user_id = ?", (uid,))}
        for x in prods:
            try:
                code_ = str(x.get("code") or "")
                d_ = clean_product(code_, x)
            except Exception:
                continue
            if code_ in have or len(have) >= PRODUCT_LIMIT:
                continue
            have.add(code_)
            c.execute("INSERT INTO products (user_id, code, name, kcal, protein, carbs, fat, sugar, fiber, satfat, salt, serving, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (uid, code_, d_["name"], d_["kcal"], d_["protein"], d_["carbs"], d_["fat"], d_["sugar"], d_["fiber"], d_["satfat"], d_["salt"], d_["serving"], time.time()))
            n["products"] += 1
        # cíle a profil: jen do účtu, který je ještě nemá
        row = c.execute("SELECT settings FROM users WHERE id = ?", (uid,)).fetchone()
        try:
            st = json.loads(row["settings"] or "{}") if row else {}
        except ValueError:
            st = {}
        inc, n["settings"] = data.get("settings"), "none"
        if isinstance(inc, dict):
            extra = {}   # talíř, kalibrace a druhý poskytovatel: doplní se jen to, co účet ještě nemá
            if PLATE_MIN <= to_float(inc.get("plate")) <= PLATE_MAX:
                extra["plate"] = int(round(to_float(inc["plate"])))
            if isinstance(inc.get("calib"), bool):
                extra["calib"] = inc["calib"]
            if inc.get("second") in ("always", "uncertain", "never"):
                extra["second"] = inc["second"]
            extra = {k: v for k, v in extra.items() if k not in st}
            if extra:
                st = {**st, **extra}
                c.execute("UPDATE users SET settings = ? WHERE id = ?", (json.dumps(st), uid))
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
    throttle(("search", uid), 60, 60)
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


PRODUCT_LIMIT = 200
BARCODE_RE = re.compile(r"[0-9]{6,14}")


def clean_product(code, d):
    """Vlastní produkt z obalu: hodnoty na 100 g. Povinné jsou název, kcal a tři makra, ostatní nepovinné."""
    if not BARCODE_RE.fullmatch(code or ""):
        raise HTTPException(400, "Neplatný čárový kód")
    name = str(d.get("name") or "").strip()[:80]
    if not name:
        raise HTTPException(400, "Zadej název produktu.")

    def num(k, hi, required):
        v = d.get(k)
        if v is None or str(v).strip() == "":
            if required and k != "kcal":
                return 0.0
            if required:
                raise HTTPException(400, "Hodnoty musí být čísla v rozumném rozsahu.")
            return None
        try:
            x = float(str(v).replace(",", "."))
        except ValueError:
            raise HTTPException(400, "Hodnoty musí být čísla v rozumném rozsahu.")
        if not math.isfinite(x) or x < 0 or x > hi:
            raise HTTPException(400, "Hodnoty musí být čísla v rozumném rozsahu.")
        return round(x, 2)
    out = {"name": name, "kcal": num("kcal", 900, True), "protein": num("protein", 100, True), "carbs": num("carbs", 100, True), "fat": num("fat", 100, True)}
    for k in ("sugar", "fiber", "satfat", "salt"):
        out[k] = num(k, 100, False)
    sv = d.get("serving")
    out["serving"] = None
    if sv is not None and str(sv).strip() != "":
        try:
            x = float(str(sv).replace(",", "."))
        except ValueError:
            raise HTTPException(400, "Hodnoty musí být čísla v rozumném rozsahu.")
        if not (1 <= x <= 2000):
            raise HTTPException(400, "Hodnoty musí být čísla v rozumném rozsahu.")
        out["serving"] = round(x, 1)
    return out


def product_item(r):
    return {"name": r["name"], "brand": "", "grams": r["serving"] or 100, "kcal_per_100g": r["kcal"], "protein_per_100g": r["protein"], "carbs_per_100g": r["carbs"],
            "sugar_per_100g": r["sugar"] or 0, "fat_per_100g": r["fat"], "fiber_per_100g": r["fiber"] or 0, "satfat_per_100g": r["satfat"] or 0,
            "salt_per_100g": r["salt"] or 0, "source": "Vlastní produkt", "own": True}


@app.put("/api/products/{code}")
def put_product(code: str, data: dict, uid: int = Depends(current_user)):
    d = clean_product(code, data)
    with db() as c:
        exists = c.execute("SELECT 1 FROM products WHERE user_id = ? AND code = ?", (uid, code)).fetchone()
        if not exists and c.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (uid,)).fetchone()[0] >= PRODUCT_LIMIT:
            raise HTTPException(400, "Je tu příliš mnoho vlastních produktů.")
        c.execute("INSERT OR REPLACE INTO products (user_id, code, name, kcal, protein, carbs, fat, sugar, fiber, satfat, salt, serving, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (uid, code, d["name"], d["kcal"], d["protein"], d["carbs"], d["fat"], d["sugar"], d["fiber"], d["satfat"], d["salt"], d["serving"], time.time()))
    return {"item": product_item(d), "thumb": None}


@app.get("/api/products")
def list_products(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT code, name, kcal, protein, carbs, fat, sugar, fiber, satfat, salt, serving FROM products WHERE user_id = ? ORDER BY lower(name), code", (uid,)).fetchall()
    return {"items": [{k: r[k] for k in r.keys()} for r in rows]}


@app.delete("/api/products/{code}")
def delete_product(code: str, uid: int = Depends(current_user)):
    with db() as c:
        c.execute("DELETE FROM products WHERE user_id = ? AND code = ?", (uid, code))
    return {"ok": True}


@app.get("/api/barcode/{code}")
def barcode(code: str, uid: int = Depends(current_user)):
    throttle(("barcode", uid), 60, 60)
    if not re.fullmatch(r"[0-9]{6,14}", code):
        raise HTTPException(400, "Neplatný čárový kód")
    with db() as c:   # vlastní produkt zadaný z obalu má přednost a nepotřebuje internet
        own = c.execute("SELECT * FROM products WHERE user_id = ? AND code = ?", (uid, code)).fetchone()
    if own:
        return {"item": product_item(own), "thumb": None}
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


_STATIC_CACHE = {}   # soubor -> (mtime, velikost, obsah, gzip, ETag)
GZIP_TYPES = ("text/", "application/json", "application/javascript", "image/svg+xml", "application/manifest+json")


def static_payload(f, accept_encoding, if_none_match, cache_control, media_type, extra=None):
    """Statický soubor jako (stav, hlavičky, tělo): gzip (jen pro textové typy a soubory nad 1 kB) a ETag pro podmíněné dotazy (304).
    Stahuje se jen to, co se změnilo. Dynamická data z /api se záměrně nekomprimují (BREACH)."""
    st = f.stat()
    c = _STATIC_CACHE.get(str(f))
    # čerstvě změněnému souboru se nevěří (hrubé časové razítko, např. Windows: stejný čas a velikost, jiný obsah)
    if not c or c[0] != st.st_mtime_ns or c[1] != st.st_size or time.time_ns() - c[0] < 2_000_000_000:
        raw = f.read_bytes()
        gz = gzip.compress(raw, 6, mtime=0) if len(raw) >= 1024 and media_type.startswith(GZIP_TYPES) else None
        c = (st.st_mtime_ns, st.st_size, raw, gz, 'W/"' + hashlib.sha1(raw).hexdigest()[:20] + '"')
        _STATIC_CACHE[str(f)] = c
    raw, gz, etag = c[2], c[3], c[4]
    headers = {"ETag": etag, "Cache-Control": cache_control, "Vary": "Accept-Encoding"}
    headers.update(extra or {})
    if if_none_match and etag in [x.strip() for x in if_none_match.split(",")]:
        return 304, headers, b""
    if gz and "gzip" in (accept_encoding or "").lower():
        headers["Content-Encoding"] = "gzip"
        return 200, headers, gz
    return 200, headers, raw


def static_response(request, f, media_type, cache_control, extra=None):
    status, headers, body = static_payload(f, request.headers.get("accept-encoding", ""), request.headers.get("if-none-match", ""), cache_control, media_type, extra)
    return Response(body, status_code=status, headers=headers, media_type=media_type)


@app.get("/i18n/{lang}.json")
def i18n_pack(lang: str, request: Request):
    f = STATIC / "i18n" / f"{lang}.json"
    if lang not in LANG_NAMES or not f.exists():
        raise HTTPException(404, "Nenalezeno")
    return static_response(request, f, "application/json", "no-cache")   # no-cache = vždy zeptat s ETag, přenese se jen změněné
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


@app.get("/manifest.webmanifest")
def manifest():
    return Response(json.dumps({"name": "Sousto", "short_name": "Sousto", "description": "Spočítej sousto: kalorie a makra z fotky jídla.", "start_url": "/", "display": "standalone",
                                "background_color": "#111113", "theme_color": "#111113",
                                "share_target": {"action": "/share-target", "method": "POST", "enctype": "multipart/form-data", "params": {"files": [{"name": "photo", "accept": ["image/*"]}]}},
                                "shortcuts": [{"name": nm, "short_name": sn, "url": "/?a=" + a_, "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}]}
                                              for nm, sn, a_ in (("Vyfotit jídlo", "Vyfotit", "cam"), ("Voda", "Voda", "water"), ("Popsat jídlo", "Popsat", "txt"), ("Rychlé kcal", "Kcal", "kcal"))],
                                "icons": [{"src": f"/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any"} for n in (192, 512)]
                                + [{"src": "/icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
                                   {"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]}),
                    media_type="application/manifest+json")


@app.get("/icon-{size}.png")
def icon(size: int, request: Request):
    if size not in (192, 512):
        raise HTTPException(404, "Nenalezeno")
    f = STATIC / f"icon-{size}.png"
    if f.exists():
        return static_response(request, f, "image/png", "public, max-age=86400")
    return Response(make_icon(size), media_type="image/png")


@app.get("/icon-maskable.png")
def icon_maskable(request: Request):
    f = STATIC / "icon-maskable-512.png"
    return static_response(request, f, "image/png", "public, max-age=86400") if f.exists() else Response(make_icon(512), media_type="image/png")


@app.get("/favicon.svg")
def favicon(request: Request):
    f = STATIC / "favicon.svg"
    if f.exists():
        return static_response(request, f, "image/svg+xml", "public, max-age=86400")
    raise HTTPException(404, "Nenalezeno")


SW_TEMPLATE = r"""const CACHE = "sousto-@V@";
const OFFLINE = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sousto</title><body style="font:16px system-ui;padding:2rem;max-width:30rem;margin:auto"><h1>Sousto</h1><p>Nejsi online a tahle stránka ještě není uložená. Zapni internet a zkus to znovu. / You are offline and this page is not saved yet.</p>';
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then(c => c.addAll(["/favicon.svg", "/icon-192.png", "/icon-512.png"])).catch(() => {})); });
self.addEventListener("activate", e => e.waitUntil((async () => { for (const k of await caches.keys()) if (k.startsWith("sousto-") && k !== CACHE) await caches.delete(k); await self.clients.claim(); })()));
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method === "POST" && u.origin === location.origin && u.pathname === "/share-target") { e.respondWith(shareTarget(r)); return; }
  if (r.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api/") || u.pathname === "/sw.js") return;
  if (r.mode === "navigate") e.respondWith(page(r));
  else if (u.pathname.startsWith("/i18n/") || u.pathname === "/manifest.webmanifest") e.respondWith(netFirst(r));
  else e.respondWith(cacheFirst(r));
});
async function shareTarget(r) {   // fotka sdílená z galerie ("Sdílet" -> Sousto): uložit stranou (cache mimo sousto-*, aby ji nesmazala aktualizace) a otevřít aplikaci
  try {
    const f = (await r.formData()).get("photo");
    if (f && f.size) await (await caches.open("share-tmp")).put("/__shared__", new Response(f, { headers: { "Content-Type": f.type || "image/jpeg", "X-Name": encodeURIComponent(f.name || "photo.jpg") } }));
  } catch (err) {}
  return Response.redirect("/?share=1", 303);
}
async function page(r) {
  try {
    const res = await fetch(r);
    if (res.ok && res.headers.get("X-Sousto-Page") === "app") await (await caches.open(CACHE)).put("/", res.clone());
    return res;
  } catch (err) {
    return (await caches.match("/", { ignoreSearch: true })) || new Response(OFFLINE, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } });
  }
}
async function netFirst(r) {
  try {
    const res = await fetch(r);
    if (res.ok) await (await caches.open(CACHE)).put(r, res.clone());
    return res;
  } catch (err) {
    const c = await caches.match(r);
    if (c) return c;
    throw err;
  }
}
async function cacheFirst(r) {
  const c = await caches.match(r);
  if (c) return c;
  const res = await fetch(r);
  if (res.ok) await (await caches.open(CACHE)).put(r, res.clone());
  return res;
}
"""


_SW_VER = {"sig": None, "v": ""}


def sw_version():
    """Verze service workeru z OBSAHU aplikace (index, brána, překlady): mění se jen s opravdovou změnou, ne s časem souboru.
    Prohlížeč pak nainstaluje nový worker a smaže starou cache. Obsah se čte znovu jen když se změní čas nebo velikost souboru."""
    files = [STATIC / "index.html", STATIC / "gate.html", *sorted((STATIC / "i18n").glob("*.json"))]
    sig = []
    for f in files:
        try:
            st = f.stat()
            sig.append((f.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    sig = tuple(sig)
    if _SW_VER["sig"] != sig:
        h = hashlib.sha1(str(API_VERSION).encode())
        for f in files:
            try:
                h.update(f.name.encode() + f.read_bytes())
            except OSError:
                pass
        _SW_VER["sig"], _SW_VER["v"] = sig, h.hexdigest()[:10]
    return _SW_VER["v"]


def sw_source(version):
    return SW_TEMPLATE.replace("@V@", version)


@app.get("/sw.js")
def sw():
    return Response(sw_source(sw_version()), media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/zxing.min.js")
def zxing(request: Request):
    require_gate(request)
    f = STATIC / "zxing.min.js"
    if not f.exists():
        raise HTTPException(404, "Nenalezeno")
    return FileResponse(f, media_type="application/javascript")


@app.get("/api/health")
def health():
    """Pro hlídání výpadku: bez přihlášení a bez dat."""
    return {"ok": True}


@app.get("/api/version")
def version():
    return {"v": API_VERSION, "gate": bool(SITE_PASSWORD), "google": GOOGLE_CLIENT_ID, "px": AI_IMAGE_PX}


@app.get("/")
def index(request: Request):
    ok = (not SITE_PASSWORD) or gate_ok(request.cookies.get("gate", ""))
    f = STATIC / ("index.html" if ok else "gate.html")
    hdr = {"Cache-Control": "no-store"}
    if f.exists():
        # stejná adresa dává aplikaci nebo bránu podle cookie: soukromé a vždy s dotazem na ETag; hlavička říká service workeru, co dostal
        return static_response(request, f, "text/html", "private, no-cache", {"Vary": "Accept-Encoding, Cookie", "X-Sousto-Page": "app" if ok else "gate"})
    return Response(f"Chybí soubor static/{f.name}. Rozbal znovu celý balíček (složka static musí obsahovat index.html, gate.html a ikony).",
                    status_code=500, media_type="text/plain; charset=utf-8", headers=hdr)
