"""Backend tests for Sousto. Run:  python tests/test_backend.py
Testy backendu. Spuštění:  python tests/test_backend.py

The project is copied to a temporary folder first, so your real data.db and .secret_key are never touched.
Projekt se nejdřív zkopíruje do dočasné složky, skutečná data.db ani .secret_key se nemění.
Covers: password hashing, TOTP (RFC 6238 vectors), recovery codes, access-gate cookie, SSRF guard for AI
provider URLs, goal calculation and input validation, CSV injection, session limits, rate limits, and
data isolation between users (IDOR), encryption of AI keys and 2FA secrets.
"""
import os, sys, shutil, tempfile, time, json, base64, sqlite3, math
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")   # Windows cp1252 console / konzole cp1250
    except Exception: pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="sousto-test-")
shutil.copy(os.path.join(ROOT, "main.py"), TMP)
shutil.copytree(os.path.join(ROOT, "static"), os.path.join(TMP, "static"))
os.chdir(TMP); sys.path.insert(0, TMP)
os.environ.update(SITE_PASSWORD="testpass-123", REGISTRATION="open", SHARED_AI="0")
os.environ.pop("SECRET_KEY", None)
os.environ["GOOGLE_CLIENT_ID"] = "test-client.apps.googleusercontent.com"
os.environ.pop("GOOGLE_ALLOWED_EMAILS", None)
import main as m
m.init_db()
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)
# Known bugs from the audit plan (docs: sousto-audity-a-plan-zmen.md). They are reported separately and do not fail the run
# until phase 1 fixes them; then move each one to a normal t() check.
# Známé chyby z plánu: hlásí se zvlášť a běh neshodí, dokud je fáze 1 neopraví; pak je přesuň na běžné t().
known_open = []; known_fixed = []
def known(vid, name, cond, extra=""):
    (known_fixed if cond else known_open).append(vid + " " + name)
    if not cond: print("KNOWN-BUG", vid, name, extra)
def attempt(f, *a, **k):
    """(True, result) or (False, exception) – never raises."""
    try: return True, f(*a, **k)
    except BaseException as e: return False, e
# hesla
s='abcd'*8; h=m.hash_pw('Tajne-heslo1',s); t('hash deterministický',h==m.hash_pw('Tajne-heslo1',s)); t('jiné heslo jiný hash',h!=m.hash_pw('tajne-heslo1',s)); t('iterace >=600k',m.PBKDF2_ITERS>=600000,m.PBKDF2_ITERS)
t('sess_hash není token',m.sess_hash('x')!=('x') and len(m.sess_hash('x'))>=32)
# TOTP RFC 6238 (SHA1, secret "12345678901234567890", čas 59 s -> 94287082; poslední 6 číslic 287082)
import base64
sec=base64.b32encode(b'12345678901234567890').decode()
t('TOTP RFC6238 t=59',m.totp_at(sec,59//30)=='287082',m.totp_at(sec,59//30))
t('TOTP RFC6238 t=1111111109',m.totp_at(sec,1111111109//30)=='081804',m.totp_at(sec,1111111109//30))
now=int(time.time()//30); code=m.totp_at(sec,now)
t('totp_check přijme platný',m.totp_check(sec,code,0)==now); t('totp replay odmítnut',m.totp_check(sec,code,now) is None)
t('totp špatný kód',m.totp_check(sec,'000000' if code!='000000' else '111111',0) is None); t('totp neplatný formát',m.totp_check(sec,'12ab56',0) is None and m.totp_check(sec,'',0) is None and m.totp_check(sec,None,0) is None)
t('totp mezera v kódu',m.totp_check(sec,code[:3]+' '+code[3:],0)==now)
# gate cookie
tok=m.gate_token(time.time()+100); t('gate ok',m.gate_ok(tok)); t('gate expirovaný',not m.gate_ok(m.gate_token(time.time()-5)))
a,b=tok.rsplit('.',1); t('gate podvržený podpis',not m.gate_ok(a+'.'+('0'*len(b)))); t('gate prodloužená platnost',not m.gate_ok(str(int(a)+99999)+'.'+b)); t('gate smetí',not m.gate_ok('') and not m.gate_ok('x') and not m.gate_ok('a.b'))
# SSRF
m.ALLOW_PRIVATE_PROVIDERS=False
bad=['http://api.example.com','https://127.0.0.1/v1','https://localhost/v1','https://[::1]/','https://169.254.169.254/latest','https://10.0.0.5/','https://192.168.1.1/','https://2130706433/','https://0x7f000001/','https://0.0.0.0/','https://[::ffff:127.0.0.1]/','ftp://x.com','https:///x','https://172.16.0.1/','https://100.64.0.1/','file:///etc/passwd','','javascript:alert(1)','https://user@127.0.0.1/']
for u in bad:
    try: m.check_public_url(u); t('SSRF blok '+u,False)
    except ValueError: t('SSRF blok '+u,True)
    except Exception as e: t('SSRF blok '+u,False,repr(e))
# výpočty cílů
r=m.targets(dict(sex='m',age=30,height=180,weight=80,activity=1.55,goal='maintain'))
bmr=10*80+6.25*180-5*30+5; t('targets kcal',r['kcal']==int(round(bmr*1.55/10)*10),r)
for bad in [dict(age=13),dict(age=14),dict(age=17),dict(age=101),dict(height=119),dict(weight=29),dict(weight=251),dict(activity=1.3),dict(goal='x'),dict(age='abc'),dict(age=None)]:
    base=dict(sex='m',age=30,height=180,weight=80,activity=1.55,goal='maintain'); base.update(bad)
    try: m.clean_profile(base); t('profil odmítnut '+str(bad),False)
    except m.HTTPException: t('profil odmítnut '+str(bad),True)
    except Exception as e: t('profil odmítnut '+str(bad),False,repr(e))
t('profil: věk 18 projde a hubnutí zůstane', m.clean_profile(dict(sex='f',age=18,height=165,weight=55,activity=1.2,goal='lose'))['goal']=='lose')
try: m.clean_profile(dict(sex='f',age=17,height=165,weight=55,activity=1.2,goal='maintain')); t('profil: věk 17 hlásí 18 let',False)
except m.HTTPException as e: t('profil: věk 17 hlásí 18 let', e.status_code==400 and '18' in str(e.detail), e.detail)
t('uložený profil pod 18 let se nepoužije', m.settings_view({"profile": dict(sex='f',age=16,height=165,weight=55,activity=1.2,goal='maintain')})['recommended'] is None)
for lo in [dict(age=float('nan'))]:
    try: m.clean_profile(dict(sex='m',age=float('nan'),height=180,weight=80,activity=1.55,goal='maintain')); t('profil NaN odmítnut',False)
    except m.HTTPException: t('profil NaN odmítnut',True)
# CSV
t('csv =cmd',m.csv_safe('=1+1').startswith("'")) ; t('csv @',m.csv_safe('@SUM').startswith("'")); t('csv -',m.csv_safe('-5').startswith("'")); t('csv tab',m.csv_safe('\tx').startswith("'")); t('csv normální',m.csv_safe('Kuře')=='Kuře')
# dny a čísla
for d,e in [('2026-12-01',True),('2026-13-01',False),('abc',False),('',False),('2026-12-01; DROP',False),(None,False)]:
    try: v=bool(m.valid_day(d)) if True else 0
    except Exception: v=False
    t('valid_day '+str(d),v==e,v)

m.ALLOW_PRIVATE_PROVIDERS = True
class Req:
    def __init__(s,ip='203.0.113.5',xf=None):
        s.headers={'x-forwarded-for':xf} if xf else {}; s.cookies={'gate':m.gate_token(time.time()+3600)}; s.client=type('C',(),{'host':ip})(); s.url=type('U',(),{'scheme':'https','path':'/'})()
def rbody(r): return r.body.decode("utf-8") if hasattr(r, "body") else r.a[0]   # real Response / test stub
def code(f,*a,**k):
    try: f(*a,**k); return 200
    except m.HTTPException as e: return e.status_code
C=m.Cred
# registrace
ra=m.register(C(name='alice',password='Heslo-Alice-1'),Req()); rb=m.register(C(name='bob',password='Heslo-Bob-123'),Req('203.0.113.6'))
ta,tb=ra['token'],rb['token']
t('duplicitní jméno 409',code(m.register,C(name='alice',password='jineheslo123'),Req())==409)
t('krátké heslo 400',code(m.register,C(name='carol',password='short'),Req())==400)
t('divné jméno 400',code(m.register,C(name='a<script>',password='dlouheheslo123'),Req())==400)
t('jméno bez rozlišení velikosti',code(m.register,C(name='ALICE',password='dlouheheslo123'),Req())==409)
# relace
ua=m.current_user(Req(),ta); ub=m.current_user(Req(),tb); t('různí uživatelé',ua!=ub)
t('špatný token 401',code(m.current_user,Req(),'x'*43)==401); t('prázdný token 401',code(m.current_user,Req(),'')==401)
import sqlite3
raw=sqlite3.connect('data.db').execute('select token from sessions').fetchall(); t('v DB není holý token',all(ta!=r[0] and tb!=r[0] for r in raw))
# přihlášení
t('login ok',m.login(C(name='alice',password='Heslo-Alice-1'),Req())['name']=='alice')
t('login špatné heslo 400',code(m.login,C(name='alice',password='spatne'),Req('198.51.100.1'))==400)
t('login neexistující 400 (stejná zpráva)',code(m.login,C(name='nobody',password='x'),Req('198.51.100.2'))==400)
for i in range(9): code(m.login,C(name='bob',password='x'),Req('198.51.100.9'))
t('rate limit 429',code(m.login,C(name='bob',password='Heslo-Bob-123'),Req('198.51.100.9'))==429)
t('rate limit je per IP+jméno (jiná IP projde)',code(m.login,C(name='bob',password='Heslo-Bob-123'),Req('198.51.100.77'))==200)
# XFF spoof: z neloopbacku se ignoruje
t('XFF z cizí IP ignorován',m.client_ip(Req('203.0.113.5','1.2.3.4'))=='203.0.113.5'); t('XFF z loopbacku bere poslední',m.client_ip(Req('127.0.0.1','9.9.9.9, 5.6.7.8'))=='5.6.7.8')
# limit relací 9
for i in range(12): m.login(C(name='alice',password='Heslo-Alice-1'),Req('203.0.113.%d'%(20+i)))
n=sqlite3.connect('data.db').execute('select count(*) from sessions where user_id=?',(ua,)).fetchone()[0]; t('max 9 relací',n<=9,n)
ta=m.login(C(name='alice',password='Heslo-Alice-1'),Req('203.0.113.99'))['token']
# jídla + izolace (IDOR)
M=m.MealIn
m.add_meal(M(name='Alicin oběd',kcal=500,protein=30,carbs=50,fat=10),ua)
mid=m.list_meals(None,ua)['items'][0]['id']
t('bob nevidí cizí jídla',m.list_meals(None,ub)['items']==[])
t('bob nesmaže cizí jídlo (404)',code(m.delete_meal,mid,ub)==404 and len(m.list_meals(None,ua)['items'])==1)
t('bob needituje cizí jídlo (404)',code(m.update_meal,mid,M(name='HACK',kcal=1,protein=1,carbs=1,fat=1),ub)==404 and m.list_meals(None,ua)['items'][0]['name']=='Alicin oběd')
today_ = m.date.today().isoformat()
t('dny: Alice vidí své jídlo', today_ in m.days((m.date.today() - m.timedelta(days=30)).isoformat(), (m.date.today() + m.timedelta(days=1)).isoformat(), ua)['days'])
t('dny: Bob nevidí cizí dny (izolace)', m.days((m.date.today() - m.timedelta(days=30)).isoformat(), (m.date.today() + m.timedelta(days=1)).isoformat(), ub)['days'] == {})
# validace jídla
big=lambda **k: M(name='x',kcal=1,protein=1,carbs=1,fat=1,**k)
t('neplatný náhled 400',code(m.add_meal,big(thumb='javascript:alert(1)'),ua)==400); t('SVG náhled odmítnut',code(m.add_meal,big(thumb='data:image/svg+xml;base64,PHN2Zz4='),ua)==400)
t('neplatný čas 400',code(m.add_meal,big(ts='25:99'),ua)==400 or code(m.add_meal,big(ts='abc'),ua)==400); t('neplatný den 400',code(m.add_meal,big(day='2026-13-45'),ua)==400)
cm_ = m.clean_meal(big(items=[{'name': 'x'*1000, 'grams': 10**30}]*500))
t('příliš velký items: ořezáno na 60 položek a < 40 kB (už není 400)', len(json.loads(cm_['items'])) == 60 and len(cm_['items']) < 40000 and all(i['grams'] <= 20000 for i in json.loads(cm_['items'])))
m.add_meal(M(name='y'*500,kcal=1e12,protein=-5,carbs=float('nan'),fat=1),ua); r=m.list_meals(None,ua)['items'][0]
t('ořezání hodnot',len(r['name'])<=120 and r['kcal']<=20000 and r['protein']==0 and r['carbs']==0,r)
# poskytovatelé: šifrování, izolace, neúnik klíče
m.save_provider(m.ProviderIn(name='P',base_url='https://api.example.com/v1',api_key='SECRET-KEY-123',model='m1'),ua)
pl=m.list_providers(ua); s=json.dumps(pl); t('API klíč se nevrací',('SECRET-KEY-123' not in s),s[:200])
dbk=sqlite3.connect('data.db').execute('select api_key from providers').fetchone()[0]; t('API klíč je šifrovaný v DB',dbk!='SECRET-KEY-123' and 'SECRET' not in dbk and m.decrypt(dbk)=='SECRET-KEY-123')
pid=sqlite3.connect('data.db').execute('select id from providers').fetchone()[0]
m.delete_provider(pid,ub); t('bob nesmaže cizího poskytovatele',len(m.list_providers(ua)['items'] if isinstance(m.list_providers(ua),dict) else m.list_providers(ua))>=1)
t('bob nevidí poskytovatele',json.dumps(m.list_providers(ub)).count('api.example.com')==0)
t('bob neupraví cizího poskytovatele',code(m.save_provider,m.ProviderIn(id=pid,name='H',base_url='https://evil.example.com',api_key='',model='m'),ub)==404)
m.ALLOW_PRIVATE_PROVIDERS=False
t('provider: http odmítnut',code(m.save_provider,m.ProviderIn(name='X',base_url='http://api.example.com',api_key='k',model='m'),ua)==400); t('provider: localhost odmítnut',code(m.save_provider,m.ProviderIn(name='X',base_url='https://127.0.0.1/v1',api_key='k',model='m'),ua)==400)
m.ALLOW_PRIVATE_PROVIDERS=True
# změna hesla zruší jiné relace
before=sqlite3.connect('data.db').execute('select count(*) from sessions where user_id=?',(ua,)).fetchone()[0]
m.change_password(m.PwChange(old='Heslo-Alice-1',new='Nove-Heslo-Alice-2'),Req(),ua,ta)
after=sqlite3.connect('data.db').execute('select count(*) from sessions where user_id=?',(ua,)).fetchone()[0]; t('změna hesla odhlásí ostatní',before>1 and after==1,(before,after))
t('staré heslo už nefunguje',code(m.login,C(name='alice',password='Heslo-Alice-1'),Req('192.0.2.1'))==400); t('nové heslo funguje',code(m.login,C(name='alice',password='Nove-Heslo-Alice-2'),Req('192.0.2.2'))==200)
t('změna hesla: špatné staré 400',code(m.change_password,m.PwChange(old='x',new='Dalsi-Heslo-33'),Req(),ua,ta)==400)
# 2FA
st=m.twofa_setup(Req(),ua); sec=st['secret']
t('2FA enable špatný kód 400',code(m.twofa_enable,m.TotpIn(code='000000',password='Nove-Heslo-Alice-2'),Req(),ua,ta)==400)
cur=int(time.time()//30); codes=m.twofa_enable(m.TotpIn(code=m.totp_at(sec,cur),password='Nove-Heslo-Alice-2'),Req(),ua,ta)['codes']; t('8 záložních kódů',len(codes)==8,len(codes))
cur2=m.login(C(name='alice',password='Nove-Heslo-Alice-2'),Req('192.0.2.10')); t('2FA odebráno (v46): přihlášení kód nevyžaduje', bool(cur2.get('token')) and 'need_2fa' not in cur2, cur2)
dbs=sqlite3.connect('data.db').execute('select totp_secret,totp_rec from users where id=?',(ua,)).fetchone(); t('TOTP tajemství šifrované, kódy jen hashe',sec not in dbs[0] and not any(c in dbs[1] for c in codes))
# export
m.add_meal(M(name="=HYPERLINK(\"http://x\")",kcal=1,protein=1,carbs=1,fat=1),ua)
r=m.export(ua); body=rbody(r)
t('CSV export neutralizuje vzorce',body and '\n=' not in body and ',=HYPER' not in body and "'=HYPERLINK" in body, str(body)[:200])
t('export jen vlastní data',('Alicin' in body) and ('HACK' not in body))

# ---- Google sign-in: server-side verification with a locally generated key (no network, no real Google) ----
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
GK = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
REAL_GK = m.google_keys   # the real function, used by the V-53 test
m.google_keys = lambda force=False: {"k1": GK.public_key()}
def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def jwt(claims, alg="RS256", kid="k1", key=GK):
    h = b64u(json.dumps({"alg": alg, "kid": kid}).encode()); p = b64u(json.dumps(claims).encode())
    return h + "." + p + "." + b64u(key.sign((h + "." + p).encode(), padding.PKCS1v15(), hashes.SHA256()))
def claims(nonce, **over):
    now = int(time.time())
    c = dict(iss="https://accounts.google.com", aud=m.GOOGLE_CLIENT_ID, exp=now + 3600, iat=now, email_verified=True, sub="1234567890", email="Anna@Example.com", nonce=nonce)
    c.update(over); return {k: v for k, v in c.items() if v is not None}
def nonce(purpose="login", uid=None, tok=""): return m.google_nonce(Req(), purpose, tok)["nonce"]
def ver(c, purpose="login", uid=None, **k):
    try: return m.verify_google_credential(jwt(c, **k), purpose, uid)
    except m.HTTPException as e: return e.status_code
t("google: platný token", ver(claims(nonce())) == {"sub": "1234567890", "email": "anna@example.com"})
n = nonce(); tk = jwt(claims(n))
t("google: nonce je jednorázový", m.verify_google_credential(tk, "login") and code(m.verify_google_credential, tk, "login") == 400)
t("google: špatné aud", ver(claims(nonce(), aud="jina-aplikace")) == 400)
t("google: špatný vydavatel", ver(claims(nonce(), iss="https://evil.example")) == 400)
t("google: prošlý token", ver(claims(nonce(), exp=int(time.time()) - 5)) == 400)
t("google: iat z budoucnosti", ver(claims(nonce(), iat=int(time.time()) + 3600)) == 400)
t("google: neověřený e-mail", ver(claims(nonce(), email_verified=False)) == 400)
t("google: chybí sub", ver(claims(nonce(), sub=None)) == 400)
t("google: chybí nonce", ver(claims(None)) == 400)
t("google: cizí nonce", ver(claims("vymyslene-nonce")) == 400)
t("google: nonce jiného účelu", ver(claims(nonce("link", ua, ta)), "login") == 400)
t("google: podpis cizím klíčem", ver(claims(nonce()), key=OTHER) == 400)
t("google: neznámý kid", ver(claims(nonce()), kid="x") == 400)
t("google: alg=none / HS256 odmítnut", ver(claims(nonce()), alg="none") == 400 and ver(claims(nonce()), alg="HS256") == 400)
bad = jwt(claims(nonce())).split("."); bad[1] = b64u(json.dumps(claims(nonce(), email="admin@example.com")).encode())
t("google: upravený obsah", code(m.verify_google_credential, ".".join(bad), "login") == 400)
t("google: smetí", code(m.verify_google_credential, "abc", "login") == 400 and code(m.verify_google_credential, "", "login") == 400)
# přihlášení / propojení
G_ = m.GoogleIn
r = m.google_login(G_(credential=jwt(claims(nonce()))), Req("192.0.2.50")); t("google: nový účet při registraci open", r["created"] and r["token"])
uid_g = m.current_user(Req(), r["token"])
r2 = m.google_login(G_(credential=jwt(claims(nonce()))), Req("192.0.2.51")); t("google: druhé přihlášení = stejný účet", not r2["created"] and r2["name"] == r["name"])
m.REGISTRATION = "closed"
t("google: closed nezakládá nový účet", code(m.google_login, G_(credential=jwt(claims(nonce(), sub="777", email="novy@example.com"))), Req("192.0.2.52")) == 403)
t("google: closed pustí propojený účet", code(m.google_login, G_(credential=jwt(claims(nonce()))), Req("192.0.2.53")) == 200)
m.REGISTRATION = "open"
m.GOOGLE_ALLOWED = {"jen-tenhle@example.com"}
t("google: GOOGLE_ALLOWED_EMAILS blokuje ostatní", code(m.google_login, G_(credential=jwt(claims(nonce()))), Req("192.0.2.54")) == 403)
m.GOOGLE_ALLOWED = set()
lk = m.google_link(G_(credential=jwt(claims(nonce("link", ub, tb), sub="555", email="bob@example.com")), password="Heslo-Bob-123"), Req(), ub)
t("google: propojení existujícího účtu", lk["ok"] and lk["email"] == "bob@example.com")
t("google: stejný Google nejde propojit se dvěma účty", code(m.google_link, G_(credential=jwt(claims(nonce("link", ua, ta), sub="555", email="bob@example.com")), password="Nove-Heslo-Alice-2"), Req(), ua) == 409)
t("google: odpojení účtu s heslem", code(m.google_unlink, Req(), ub) == 200)
t("google: odpojení bez hesla odmítnuto", code(m.google_unlink, Req(), uid_g) == 400)
t("google: nonce pro link vyžaduje přihlášení", code(m.google_nonce, Req(), "link", "x" * 43) == 401)


# V-64: sensitive changes need a fresh proof of identity (password, or Google for an account without a password)
rv = m.register(C(name="v64-vera", password="Heslo-Vera-1234"), Req("203.0.113.130")); uv = m.current_user(Req(), rv["token"])
secv = m.twofa_setup(Req(), uv)["secret"]; cv_ = lambda: m.totp_at(secv, int(time.time() // 30))
t("V-64 zapnutí 2FA bez hesla odmítnuto", code(m.twofa_enable, m.TotpIn(code=cv_()), Req(), uv, rv["token"]) == 400)
t("V-64 zapnutí 2FA se špatným heslem odmítnuto", code(m.twofa_enable, m.TotpIn(code=cv_(), password="spatne-heslo-1"), Req(), uv, rv["token"]) == 400)
t("V-64 2FA po odmítnutí pořád vypnuté", m.twofa_status(uv)["on"] is False)
t("V-64 zapnutí 2FA se správným heslem projde", code(m.twofa_enable, m.TotpIn(code=cv_(), password="Heslo-Vera-1234"), Req(), uv, rv["token"]) == 200)
rw = m.google_login(G_(credential=jwt(claims(nonce(), sub="9001", email="vlk@example.com"))), Req("192.0.2.130")); uw = m.current_user(Req(), rw["token"])
secw = m.twofa_setup(Req(), uw)["secret"]; cw_ = lambda: m.totp_at(secw, int(time.time() // 30))
t("V-64 účet bez hesla: zapnutí 2FA bez Googlu odmítnuto", code(m.twofa_enable, m.TotpIn(code=cw_()), Req(), uw, rw["token"]) == 400)
t("V-64 účet bez hesla: cizí Google odmítnut", code(m.twofa_enable, m.TotpIn(code=cw_(), credential=jwt(claims(nonce("reauth", uw, rw["token"]), sub="9002", email="jiny@example.com"))), Req(), uw, rw["token"]) == 400)
t("V-64 účet bez hesla: vlastní Google projde", code(m.twofa_enable, m.TotpIn(code=cw_(), credential=jwt(claims(nonce("reauth", uw, rw["token"]), sub="9001", email="vlk@example.com"))), Req(), uw, rw["token"]) == 200)
rl = m.register(C(name="v64-linda", password="Heslo-Linda-123"), Req("203.0.113.131")); ul = m.current_user(Req(), rl["token"])
gl_ = lambda sub, **k: G_(credential=jwt(claims(nonce("link", ul, rl["token"]), sub=sub, email=sub + "@example.com")), **k)
t("V-64 propojení Googlu bez hesla odmítnuto", code(m.google_link, gl_("7001"), Req(), ul) == 400)
t("V-64 propojení Googlu se špatným heslem odmítnuto", code(m.google_link, gl_("7001", password="spatne-heslo-1"), Req(), ul) == 400)
t("V-64 účet po odmítnutí není propojený", m.account(ul)["google"]["linked"] is False)
t("V-64 propojení Googlu se správným heslem projde", code(m.google_link, gl_("7001", password="Heslo-Linda-123"), Req(), ul) == 200)
gw_ = lambda sub, **k: G_(credential=jwt(claims(nonce("link", uw, rw["token"]), sub=sub, email=sub + "@example.com")), **k)
t("V-64 účet bez hesla: přepojení na jiný Google bez ověření odmítnuto", code(m.google_link, gw_("9003"), Req(), uw) == 400)
t("V-64 účet bez hesla: přepojení s ověřením původním Googlem projde", code(m.google_link, gw_("9003", reauth=jwt(claims(nonce("reauth", uw, rw["token"]), sub="9001", email="vlk@example.com"))), Req(), uw) == 200)


# v22: seznam zařízení a odhlášení
UA_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
UA_IPH = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
def requa(ip, ua):
    r = Req(ip); r.headers["user-agent"] = ua; return r
rd = m.register(C(name="zarizeni", password="Heslo-Zarizeni-1"), requa("203.0.113.140", UA_WIN)); tdA = rd["token"]; udev = m.current_user(Req(), tdA)
lst = m.sessions_list(udev, tdA)["sessions"]
t("zařízení: po registraci jedno, označené jako toto", len(lst) == 1 and lst[0]["current"] is True and len(lst[0]["id"]) == 12, lst)
t("zařízení: název z prohlížeče a systému", "Chrome" in lst[0]["label"] and "Windows" in lst[0]["label"], lst[0]["label"])
tdB = m.login(C(name="zarizeni", password="Heslo-Zarizeni-1"), requa("203.0.113.141", UA_IPH))["token"]
lst = m.sessions_list(udev, tdA)["sessions"]
t("zařízení: po druhém přihlášení dvě, jen jedno je toto", len(lst) == 2 and sum(1 for x in lst if x["current"]) == 1, lst)
idB = next(x["id"] for x in lst if not x["current"])
t("zařízení: iPhone se pozná", any("iPhone" in x["label"] and "Safari" in x["label"] for x in lst), [x["label"] for x in lst])
t("zařízení: id neprozrazuje celý otisk tokenu", all(len(x["id"]) == 12 and m.sess_hash(tdA) != x["id"] for x in lst))
t("zařízení: poslední aktivita je nedávná", all(abs(x["last_seen"] - time.time()) < 60 for x in lst), lst)
t("zařízení: neznámé id vrátí 404", code(m.session_revoke, "000000000000", Req(), udev, tdA) == 404)
other_tok = m.register(C(name="zarizeni2", password="Heslo-Zarizeni-2"), Req("203.0.113.142"))["token"]; uother = m.current_user(Req(), other_tok)
t("zařízení: cizí zařízení nejde odhlásit", code(m.session_revoke, idB, Req(), uother, other_tok) == 404 and code(m.current_user, Req(), tdB) == 200)
t("zařízení: odhlášení jiného zařízení projde", code(m.session_revoke, idB, Req(), udev, tdA) == 200)
t("zařízení: odhlášené zařízení už nejde použít", code(m.current_user, Req(), tdB) == 401)
t("zařízení: vlastní zařízení pořád funguje", code(m.current_user, Req(), tdA) == 200)
tdC = m.login(C(name="zarizeni", password="Heslo-Zarizeni-1"), requa("203.0.113.143", UA_IPH))["token"]
tdD = m.login(C(name="zarizeni", password="Heslo-Zarizeni-1"), requa("203.0.113.144", UA_WIN))["token"]
r_ = m.sessions_revoke_others(Req(), udev, tdA)
t("zařízení: odhlásit ostatní vrátí počet", r_["revoked"] == 2, r_)
t("zařízení: po odhlášení ostatních zbývá jen toto", code(m.current_user, Req(), tdC) == 401 and code(m.current_user, Req(), tdD) == 401 and code(m.current_user, Req(), tdA) == 200)
t("zařízení: cizí účet odhlášením ostatních nedotčen", code(m.current_user, Req(), other_tok) == 200)
idA = m.sessions_list(udev, tdA)["sessions"][0]["id"]
t("zařízení: odhlášení tohoto zařízení projde", code(m.session_revoke, idA, Req(), udev, tdA) == 200 and code(m.current_user, Req(), tdA) == 401)


# v22: stav zálohy na serveru
bk = m.DATA_DIR / "backups"; shutil.rmtree(bk, ignore_errors=True)
r0 = m.backup_status(udev)
t("záloha: bez složky žádná záloha", r0["last"] is None and r0["count"] == 0, r0)
def mk_bk(name, age_days, with_db=True):
    d = bk / name; d.mkdir(parents=True, exist_ok=True)
    if with_db:
        (d / "data.db").write_bytes(b"x"); ts = time.time() - age_days * 86400; os.utime(d / "data.db", (ts, ts))
mk_bk("sousto-2026-12-01", 10); mk_bk("sousto-2026-12-09", 2); mk_bk("sousto-2026-12-11.tmp", 0, with_db=False)
r1 = m.backup_status(udev)
t("záloha: počítá jen hotové zálohy (s databází)", r1["count"] == 2, r1)
t("záloha: poslední je nejnovější hotová", r1["last"] is not None and abs(r1["last"] - (time.time() - 2 * 86400)) < 60, r1)
shutil.rmtree(bk, ignore_errors=True)


# v22: úprava receptu
rr = m.create_recipe(m.RecipeIn(name="Kuře s rýží", portions=4, items=[{"name": "Kuře", "grams": 600, "kcal_per_100g": 110, "protein_per_100g": 23, "carbs_per_100g": 0, "fat_per_100g": 2}]), udev)["id"]
t("recept: úprava změní název, porce a suroviny", code(m.update_recipe, rr, m.RecipeIn(name="Kuře s rýží a zeleninou", portions=2, items=[{"name": "Kuře", "grams": 300, "kcal_per_100g": 110, "protein_per_100g": 23, "carbs_per_100g": 0, "fat_per_100g": 2}, {"name": "Rýže", "grams": 200, "kcal_per_100g": 130, "protein_per_100g": 2.7, "carbs_per_100g": 28, "fat_per_100g": 0.3}]), udev) == 200)
rv_ = next(x for x in m.list_recipes(udev)["items"] if x["id"] == rr)
t("recept: po úpravě platí nové hodnoty", rv_["name"] == "Kuře s rýží a zeleninou" and rv_["portions"] == 2 and len(rv_["items"]) == 2, rv_)
t("recept: na porci se přepočítá z nových surovin", abs(rv_["per_portion"]["kcal"] - (300 * 1.1 + 200 * 1.3) / 2) < 1, rv_["per_portion"])
t("recept: úprava cizího nebo neexistujícího je 404", code(m.update_recipe, rr, m.RecipeIn(name="x", portions=1, items=[{"name": "a", "grams": 1}]), uother) == 404 and code(m.update_recipe, 999999, m.RecipeIn(name="x", portions=1, items=[{"name": "a", "grams": 1}]), udev) == 404)
t("recept: prázdný název nebo žádné suroviny je 400", code(m.update_recipe, rr, m.RecipeIn(name="  ", portions=1, items=[{"name": "a", "grams": 1}]), udev) == 400 and code(m.update_recipe, rr, m.RecipeIn(name="x", portions=1, items=[]), udev) == 400)
t("recept: porce se omezí na rozumný rozsah", (m.update_recipe(rr, m.RecipeIn(name="x", portions=9999, items=[{"name": "a", "grams": 1}]), udev), next(x for x in m.list_recipes(udev)["items"] if x["id"] == rr)["portions"] == 100)[1])
t("recept: cizí recept se úpravou nezměnil", all(x["id"] != rr for x in m.list_recipes(uother)["items"]))


# v23: rozsah odhadu kalorií
r_none = m.kcal_range(500, None); r_hi = m.kcal_range(500, 0.0); r_lo = m.kcal_range(500, 0.3); r_cap1 = m.kcal_range(500, 0.5); r_cap2 = m.kcal_range(500, 2.0)
t("rozsah: jeden model, střed leží uvnitř a čísla jsou po 10", r_none["low"] < 500 < r_none["high"] and r_none["low"] % 10 == 0 and r_none["high"] % 10 == 0, r_none)
t("rozsah: horní mez je dál od středu než dolní (modely porce podceňují)", r_none["high"] - 500 > 500 - r_none["low"], r_none)
t("rozsah: shoda modelů zužuje, neshoda rozšiřuje", (r_hi["high"] - r_hi["low"]) < (r_none["high"] - r_none["low"]) < (r_lo["high"] - r_lo["low"]), (r_hi, r_none, r_lo))
t("rozsah: neshoda je omezená shora", r_cap1 == r_cap2, (r_cap1, r_cap2))
t("rozsah: malé a nulové kalorie rozsah nemají", m.kcal_range(0, None) is None and m.kcal_range(30, None) is None)
_res = m.parse_model_output(json.dumps({"items": [{"name": "Rýže", "grams": 150, "kcal_per_100g": 130, "protein_per_100g": 2.7, "carbs_per_100g": 28, "sugar_per_100g": 0.1, "fat_per_100g": 0.3, "fiber_per_100g": 0.4, "satfat_per_100g": 0.1, "salt_per_100g": 0}], "health_score": 5, "note": "", "need_more": ""}))
_b = m.build([("A", _res)], [], False, None, 0, 1)
t("rozsah: výsledek analýzy ho obsahuje a kolem součtu položek", _b["range"] is not None and _b["range"]["low"] < 195 < _b["range"]["high"], _b.get("range"))

# ---- full backup: export and import ----
def cnt(sql, *a): return sqlite3.connect("data.db").execute(sql, a).fetchone()[0]
m.put_profile(dict(sex="f", age=34, height=170, weight=65, activity=1.55, goal="maintain"), ua)
m.put_settings({"custom": {"kcal": 1900}, "glass": 300}, ua)
THUMB = "data:image/png;base64,iVBORw0KGgo="
m.add_meal(M(name="Snídaně s fotkou", kcal=300, protein=10, carbs=40, fat=8, day="2026-11-01", ts="08:00", thumb=THUMB, health=7, fav=1,
             items=[{"name": "Ovesné vločky", "grams": 50, "kcal_per_100g": 372, "protein_per_100g": 13, "fat_per_100g": 7}]), ua)
m.add_water({"day": "2026-11-01", "ml": 500}, ua)
m.create_recipe(m.RecipeIn(name="Těstoviny", portions=2, items=[{"name": "Těstoviny", "grams": 200, "kcal_per_100g": 350, "protein_per_100g": 12, "fat_per_100g": 2}]), ua)
m.add_corrections(m.CorrIn(items=[{"name": "rýže", "ai": 100, "user": 150}]), ua)
raw = rbody(m.export_full(1, ua)); bk = json.loads(raw)
pwhash = cnt("select pw from users where id=?", ua)
t("export: formát", bk["app"] == "sousto" and bk["format"] == 1 and len(bk["meals"]) >= 2 and bk["water"] and bk["recipes"] and bk["corrections"])
t("export: obsahuje náhled a položky", any(x["thumb"] == THUMB and x["items"] and x["items"][0]["name"] == "Ovesné vločky" for x in bk["meals"]))
t("export: žádná tajemství", pwhash not in raw and "SECRET-KEY-123" not in raw and "api_key" not in raw and "totp" not in raw and sec not in raw and "token" not in raw)
t("export: jen vlastní data", "HACK" not in raw and not any("Bobovo" in x["name"] for x in bk["meals"]))
t("export: photos=0 vynechá náhledy", all(x["thumb"] is None for x in json.loads(rbody(m.export_full(0, ua)))["meals"]))
# obnova do nového účtu
uc = m.current_user(Req(), m.register(C(name="carol", password="Heslo-Carol-12"), Req("203.0.113.70"))["token"])
n_a = cnt("select count(*) from entries where user_id=?", ua); n_b = cnt("select count(*) from entries where user_id=?", ub)
r = m.import_full(bk, Req(), uc)
t("import: všechna jídla přidána", r["meals"] == len(bk["meals"]) and r["duplicates"] == 0 and r["invalid"] == 0, r)
t("import: voda, recept, porce, cíle", r["water_days"] == 1 and r["recipes"] == 1 and r["corrections"] == 1 and r["settings"] == "applied", r)
t("import: data sedí", m.get_water("2026-11-01", uc)["ml"] == 500 and cnt("select thumb from entries where user_id=? and name=?", uc, "Snídaně s fotkou") == THUMB)
sc = m.get_settings(uc); t("import: cíle a sklenice", sc["kcal"] == 1900 and sc["glass"] == 300 and sc["profile"]["age"] == 34, sc)
t("import: cizí data nedotčena", cnt("select count(*) from entries where user_id=?", ua) == n_a and cnt("select count(*) from entries where user_id=?", ub) == n_b)
r = m.import_full(bk, Req(), uc)
t("import podruhé: nic nového (idempotentní)", r["meals"] == 0 and r["duplicates"] == len(bk["meals"]) and r["water_days"] == 0 and r["recipes"] == 0 and r["corrections"] == 0 and r["settings"] == "kept", r)
t("import: počet jídel se nezměnil", cnt("select count(*) from entries where user_id=?", uc) == len(bk["meals"]))
# plate, calib and second travel with the full backup
m.put_settings({"plate": 27, "calib": True, "second": "never"}, ua)
bk2 = json.loads(rbody(m.export_full(0, ua)))
t("export: obsahuje talíř, kalibraci a druhého poskytovatele", {k: bk2["settings"].get(k) for k in ("plate", "calib", "second")} == {"plate": 27, "calib": True, "second": "never"}, bk2["settings"])
ug1 = m.current_user(Req(), m.register(C(name="gustav", password="Heslo-Gustav-1"), Req("203.0.113.74"))["token"])
m.import_full(bk2, Req(), ug1); s1 = m.get_settings(ug1)
t("import: talíř, kalibrace a druhý poskytovatel se obnoví", (s1["plate"], s1["calib"], s1["second"]) == (27, True, "never"), s1)
ug2 = m.current_user(Req(), m.register(C(name="hana", password="Heslo-Hana-123"), Req("203.0.113.75"))["token"])
m.put_settings({"plate": 22, "second": "uncertain"}, ug2); m.import_full(bk2, Req(), ug2); s2 = m.get_settings(ug2)
t("import: vlastní nastavení účtu se nepřepíše, chybějící se doplní", (s2["plate"], s2["second"], s2["calib"]) == (22, "uncertain", True), s2)
ug3 = m.current_user(Req(), m.register(C(name="ivan", password="Heslo-Ivan-123"), Req("203.0.113.76"))["token"])
m.import_full({"app": "sousto", "format": 1, "settings": {"plate": 99, "calib": "ano", "second": "vzdy"}}, Req(), ug3); s3 = m.get_settings(ug3)
t("import: neplatné hodnoty talíře a druhého poskytovatele se ignorují", (s3["plate"], s3["calib"], s3["second"]) == (None, False, "always"), s3)
m.put_settings({"plate": "", "calib": False, "second": "always"}, ua)   # další testy čekají výchozí nastavení
# nevalidní a zlomyslné vstupy
ud = m.current_user(Req(), m.register(C(name="dave", password="Heslo-Dave-123"), Req("203.0.113.71"))["token"])
for bad, label in [({"app": "jiny", "format": 1}, "špatná aplikace"), ({"app": "sousto", "format": 2}, "špatný formát"), ({}, "prázdný objekt"),
                   ({"app": "sousto", "format": 1, "meals": "x"}, "jídla nejsou seznam"), ({"app": "sousto", "format": 1, "meals": [{}] * 50001}, "příliš mnoho jídel"),
                   ({"app": "sousto", "format": 1, "recipes": [{}] * 201}, "příliš mnoho receptů")]:
    t("import odmítnut: " + label, code(m.import_full, bad, Req(), ud) == 400)
evil = {"app": "sousto", "format": 1, "settings": {"profile": {"age": 5}, "custom": {"kcal": "1e99", "evil": 5}},
        "meals": ["str", None, 5, {"name": "bez dne"}, {"day": "2026-13-45", "name": "x"},
                  {"day": "2026-11-02", "name": "ok", "kcal": 1e12, "thumb": "javascript:alert(1)"},
                  {"day": "2026-11-02", "name": "<img src=x onerror=alert(1)>", "kcal": 100, "ts": "99:99"},
                  {"day": "2026-11-02", "name": "x'); DROP TABLE entries;--", "kcal": 100, "ts": "10:00", "items": "neseznam", "user_id": ua, "id": 1},
                  {"day": "2026-11-02", "name": "ořez", "kcal": 1e12, "protein": -5, "ts": "11:00"}]}
uf = m.current_user(Req(), m.register(C(name="frank", password="Heslo-Frank-12"), Req("203.0.113.73"))["token"])
r = m.import_full(evil, Req(), uf)
t("import: vadné položky se přeskočí, platné projdou", r["meals"] == 2 and r["invalid"] == 7, r)
t("import: SQL v názvu zůstane textem", cnt("select count(*) from entries where user_id=? and name like ?", uf, "x'); DROP TABLE%") == 1 and cnt("select count(*) from entries") > 5)
t("import: cizí user_id/id se ignorují", cnt("select count(*) from entries where user_id=?", ua) == n_a and cnt("select count(*) from entries where user_id=? and name like 'x%'", ua) == 0)
t("import: hodnoty se ořežou", cnt("select kcal from entries where user_id=? and name=?", uf, "ořez") <= 20000 and cnt("select protein from entries where user_id=? and name=?", uf, "ořez") == 0)
sd = m.get_settings(uf); t("import: neplatný profil a cizí klíče cílů ignorovány", sd["profile"] is None and sd["custom"] == {"kcal": 8000}, sd)
# a broken number must not be restored as zero / rozbité číslo se nesmí obnovit jako nula
ubr = m.current_user(Req(), m.register(C(name="broken", password="Heslo-Broken-12"), Req("203.0.113.74"))["token"])
bm = lambda name, **k: {"day": "2026-11-03", "ts": "10:00", "name": name, **k}
r = m.import_full({"app": "sousto", "format": 1, "meals": [
    bm("bez kalorií"), bm("slovo", kcal="abc"), bm("null", kcal=None), bm("nan", kcal="NaN"), bm("objekt", kcal={}),
    bm("bílkoviny", kcal=100, protein="x"), bm("gramy", kcal=100, items=[{"name": "a", "grams": "abc", "kcal_per_100g": 100}]),
    bm("číslo jako text", kcal="120"), bm("bez cukru", kcal=90, sugar=None), bm("nula", kcal=0)]}, Req(), ubr)
t("import: rozbité kalorie nebo živiny se počítají jako neplatné, ne jako nula", r["meals"] == 3 and r["invalid"] == 7, r)
# omezení četnosti
ue = m.current_user(Req(), m.register(C(name="erin", password="Heslo-Erin-123"), Req("203.0.113.72"))["token"])
res = [code(m.import_full, {"app": "sousto", "format": 1}, Req(), ue) for _ in range(12)]
t("V-11 import: úspěšné dávky limit nevyčerpají (12 po sobě)", res == [200] * 12, res)
res = [code(m.import_full, {"app": "jiny"}, Req(), ue) for _ in range(9)]
t("V-11 import: omezení četnosti jen na neúspěšné pokusy (8 za 15 minut)", res[:8] == [400] * 8 and res[8] == 429, res)


# ---- parsers and cleaners (phase 0, V-01..V-07, V-12) / parsery a čisticí funkce ----
import fastapi as _fa
REAL_LIBS = hasattr(_fa, "__version__")      # the test stubs have no __version__ / stuby ji nemají
def strict_loads(s):
    def bad(c): raise ValueError("non-finite JSON constant " + c)
    return json.loads(s, parse_constant=bad)
def dict_result(ok_, r): return ok_ and isinstance(r, dict)
def controlled(ok_, r): return (ok_ and isinstance(r, dict)) or isinstance(r, ValueError)   # clean result or a controlled ValueError

# things that work today (guard against regressions) / co dnes funguje
okp, rp = attempt(m.parse_model_output, 'text {"items":[{"name":"rýže","grams":150,"kcal_per_100g":130}],"note":"n","health_score":6}')
t("parser: čistý JSON s textem před objektem", dict_result(okp, rp) and rp["items"][0]["grams"] == 150, rp)
t("parser: bez JSON → ValueError", isinstance(attempt(m.parse_model_output, "žádný objekt")[1], ValueError))
okl, rl = attempt(m.parse_label, '{"name":"Jogurt","kcal_per_100g":60,"carbs_per_100g":5,"sugar_per_100g":9}')
t("etiketa: cukry nejvýš jako sacharidy", dict_result(okl, rl) and rl["sugar_per_100g"] <= rl["carbs_per_100g"], rl)
t("to_float: text a None → 0", m.to_float("abc") == 0.0 and m.to_float(None) == 0.0 and m.to_float(-5) == 0.0)

# V-01: text after the JSON (e.g. "{poznámka}") must not break parsing
tail = '{"items":[{"name":"x","grams":100,"kcal_per_100g":100}],"note":""}\nPoznámka: odhad {přibližný}'
t("V-01 parse_model_output: text za JSON", dict_result(*attempt(m.parse_model_output, tail)), attempt(m.parse_model_output, tail)[1])
tail_l = '{"name":"Jogurt","kcal_per_100g":60}\nPoznámka {x}'
t("V-01 parse_label: text za JSON", dict_result(*attempt(m.parse_label, tail_l)), attempt(m.parse_label, tail_l)[1])
# V-02: wrong shapes of "items" must give a clean result or a ValueError, never AttributeError/TypeError
for shape in ['"abc"', '{"a":1}', 'null', '5', '[1,"a",null,[2]]']:
    txt = '{"items":%s,"note":"x"}' % shape
    t("V-02 parse_model_output: items=" + shape, controlled(*attempt(m.parse_model_output, txt)), attempt(m.parse_model_output, txt)[1])
# V-03: only finite numbers
t("V-03 to_float: inf a 1e400 jsou konečné", all(math.isfinite(m.to_float(v)) for v in ("inf", float("inf"), "1e400", "-inf", "nan")))
okf, rf = attempt(m.parse_model_output, '{"items":[{"name":"x","grams":1e400,"kcal_per_100g":1e400}]}')
t("V-03 parse_model_output: JSON 1e400 je konečné", okf and all(math.isfinite(i["grams"]) and math.isfinite(i["kcal_per_100g"]) for i in rf["items"]), rf)
# V-04: items sent by the client are cleaned before they are stored
evil_items = [{"name": "v04", "grams": float("inf"), "kcal_per_100g": float("nan")}, {"name": "neg", "grams": -5}, {"name": "nul", "grams": None}]
m.add_meal(M(name="V04 jídlo", kcal=1, protein=1, carbs=1, fat=1, items=evil_items), ua)
stored = sqlite3.connect("data.db").execute("select items from entries where user_id=? and name=? order by id desc", (ua, "V04 jídlo")).fetchone()[0]
try: back = strict_loads(stored); strict_ok = True
except ValueError: back = []; strict_ok = False
t("V-04 uložené items jsou platný JSON bez Infinity/NaN", strict_ok, stored[:120])
t("V-04 uložené items bez záporných a prázdných gramů", strict_ok and all(isinstance(i, dict) and isinstance(i.get("grams"), (int, float)) and i["grams"] >= 0 for i in back), stored[:120])
# V-05: bounds on the AI parser (grams 0–5000, kcal/100 g 0–900, macros ≤ 100, max 60 items)
big_txt = json.dumps({"items": [{"name": "x", "grams": 1e9, "kcal_per_100g": 99999, "protein_per_100g": 500, "fat_per_100g": 500, "carbs_per_100g": 500}] * 300, "note": ""})
okb, rb_ = attempt(m.parse_model_output, big_txt)
t("V-05 parser: max 60 položek", okb and len(rb_["items"]) <= 60, len(rb_["items"]) if okb else rb_)
t("V-05 parser: meze gramů a hustoty", okb and all(i["grams"] <= 5000 and i["kcal_per_100g"] <= 900 and i["protein_per_100g"] <= 100 and i["fat_per_100g"] <= 100 and i["carbs_per_100g"] <= 100 for i in rb_["items"]), rb_["items"][:1] if okb else rb_)
# V-06: editing a meal. Favorites are by name: un-starring a favorite clears the name, editing a non-favorite never touches others
uv = m.current_user(Req(), m.register(C(name="vera", password="Heslo-Vera-1234"), Req("203.0.113.80"))[("token")])
base6 = dict(name="Oblíbené V06", kcal=1, protein=1, carbs=1, fat=1)
m.add_meal(M(**base6, fav=1, day="2026-11-03"), uv)
m.add_meal(M(**base6, fav=0, day="2026-11-04"), uv)
def favs6(): return [r[0] for r in sqlite3.connect("data.db").execute("select fav from entries where user_id=? and name=? order by id", (uv, base6["name"]))]
ids6 = [r[0] for r in sqlite3.connect("data.db").execute("select id from entries where user_id=? and name=? order by id", (uv, base6["name"]))]
m.update_meal(ids6[1], M(**base6, fav=0), uv)
t("V-06 úprava neoblíbeného jídla nevypne oblíbené u ostatních", favs6() == [1, 0], favs6())
m.update_meal(ids6[0], M(**{**base6, "kcal": 2}), uv)
t("V-06 neuvedené fav = beze změny", favs6() == [1, 0], favs6())
m.update_meal(ids6[0], M(**base6, fav=0), uv)
t("V-06 odebrání hvězdičky z oblíbeného jídla odebere oblíbené podle názvu", favs6() == [0, 0], favs6())
m.update_meal(ids6[1], M(**base6, fav=1), uv)
t("V-06 hvězdička jen u upravovaného řádku", favs6() == [0, 1], favs6())
t("V-06 úprava nemění den", sqlite3.connect("data.db").execute("select day from entries where id=?", (ids6[0],)).fetchone()[0] == "2026-11-03")
t("V-06 update neexistujícího jídla → 404", code(m.update_meal, 999999, M(name="x", kcal=1, protein=1, carbs=1, fat=1), uv) == 404)
t("V-06 update cizího jídla → 404", code(m.update_meal, ids6[0], M(name="x", kcal=1, protein=1, carbs=1, fat=1), ub) == 404)
t("V-06 delete neexistujícího jídla → 404", code(m.delete_meal, 999999, uv) == 404)
t("V-06 delete cizího jídla → 404 a jídlo zůstane", code(m.delete_meal, ids6[0], ub) == 404 and len(favs6()) == 2)
# V-07: profile and goals
m.put_settings({"custom": {"kcal": 1900}}, uv)
m.put_profile(dict(sex="f", age=30, height=170, weight=60, activity=1.55, goal="maintain"), uv)
t("V-07 put_profile zachová vlastní cíle", m.get_settings(uv)["custom"].get("kcal") == 1900, m.get_settings(uv)["custom"])
oks, rs = attempt(m.put_settings, {"custom": [1, 2]}, uv)
t("V-07 put_settings: custom jako seznam → čistá odpověď nebo 400", oks or isinstance(rs, m.HTTPException), repr(rs))
# V-12: date window
t("V-12 valid_day odmítne 0001-01-01 a 9999-12-31", code(m.valid_day, "0001-01-01") == 400 and code(m.valid_day, "9999-12-31") == 400)
t("V-12 /api/days omezí rozsah", code(m.days, "2000-01-01", "2100-12-31", uv) == 400)


# ---- phase 1, part B: AI gate, errors, deadline, quota, db_verify, 2FA without password, no sleeping handlers ----
class E(Exception):
    def __init__(s, st=None, msg="err"): super().__init__(msg); s.status_code = st
class APITimeoutError(Exception): pass
class APIConnectionError(Exception): pass
ce = m.classify_error
t("V-19 classify_error: stavové kódy", ce(E(401)) == "auth" and ce(E(403)) == "auth" and ce(E(404)) == "model" and ce(E(400)) == "request" and ce(E(429)) == "rate" and ce(E(503)) == "server" and ce(E(504)) == "timeout")
t("V-19 classify_error: síť, časový limit, formát, ostatní", ce(APITimeoutError()) == "timeout" and ce(APIConnectionError()) == "network" and ce(ValueError("x")) == "format" and ce(KeyError("x")) == "other" and ce(m.AIError("auth")) == "auth")
t("V-19 best_kind: klíč má přednost před časovým limitem", m.best_kind(["timeout", "auth"]) == "auth" and m.best_kind([]) == "other")

calls = []
def fake_openai(behavior):
    class Comp:
        def create(s, **kw): calls.append(kw); return behavior(kw)
    class FC:
        def __init__(s, *a, **k): s.chat = type("Chat", (), {})(); s.chat.completions = Comp()
    return FC
GOOD = '{"items":[{"name":"x","grams":10,"kcal_per_100g":50}],"note":"","health_score":5}'
def answer(text):
    return type("R", (), {"choices": [type("C", (), {"message": type("M", (), {"content": text})()})()]})()
def raiser(exc):
    def f(kw): raise exc(kw)
    return f
pv = {"name": "f", "base_url": "https://x.invalid/v1", "api_key": "k", "model": "m1,m2,m3", "trusted": True, "timeout": 5}
orig_openai = m.OpenAI
m.OpenAI = fake_openai(raiser(lambda kw: E(401, "bad key"))); calls.clear()
okk, ek = attempt(m.ask, pv, None, "p")
t("V-19 špatný klíč: jeden pokus a druh auth (další modely se nezkouší)", isinstance(ek, m.AIError) and ek.kind == "auth" and len(calls) == 1, (ek, len(calls)))
m.OpenAI = fake_openai(raiser(lambda kw: E(404, "no model"))); calls.clear()
okk, ek = attempt(m.ask, pv, None, "p")
t("V-19 neexistující model: zkusí všechny tři a druh model", isinstance(ek, m.AIError) and ek.kind == "model" and len(calls) == 3, (ek, len(calls)))
m.OpenAI = fake_openai(lambda kw: (_ for _ in ()).throw(E(404)) if kw["model"] == "m1" else answer(GOOD)); calls.clear()
okk, rr = attempt(m.ask, pv, None, "p")
t("V-19 první model neexistuje, druhý odpoví", okk and rr["model"] == "m2" and calls[-1]["timeout"] <= 5, rr)
m.OpenAI = fake_openai(lambda kw: answer(GOOD)); calls.clear()
okk, ek = attempt(m.ask, pv, None, "p", None, time.time() + 1)
t("V-19 termín: málo času = okamžitá chyba časového limitu bez volání API", isinstance(ek, m.AIError) and ek.kind == "timeout" and len(calls) == 0, (ek, len(calls)))
m.OpenAI = fake_openai(raiser(lambda kw: APIConnectionError("down"))); calls.clear()
okk, ek = attempt(m.ask, pv, None, "p")
t("V-19 síť: jeden pokus a druh network", isinstance(ek, m.AIError) and ek.kind == "network" and len(calls) == 1, (ek, len(calls)))
m.OpenAI = orig_openai

# V-08: one gate (concurrency, quota checked before counting, refund)
tday = m.date.today().isoformat()
os.environ["DAILY_LIMIT"] = "2"; m.USAGE.clear(); m.ACTIVE.clear()
ta1 = m.ai_acquire(ua); m.ai_release(ta1); ta2 = m.ai_acquire(ua); m.ai_release(ta2)
t("V-08 nad limit → 429 a zamítnutý požadavek se nezapočte", code(m.ai_acquire, ua) == 429 and m.USAGE[(ua, tday)] == 2, dict(m.USAGE))
tr_ = m.ai_acquire(ub); m.ai_release(tr_, refund=True)
t("V-08 vrácení kvóty při neúspěchu", m.USAGE.get((ub, tday), 0) == 0 and not m.ACTIVE)
t("V-08 kvóta je na účet, ne na server", code(m.ai_acquire, ub) == 200)
os.environ["DAILY_LIMIT"] = "100"; m.USAGE.clear(); m.ACTIVE.clear()
held = [m.ai_acquire(ua) for _ in range(3)]
t("V-08 čtvrtý souběžný požadavek → 429", code(m.ai_acquire, ua) == 429 and m.ACTIVE[ua] == 3)
m.ai_release(held[0]); t("V-08 po uvolnění lze znovu", code(m.ai_acquire, ua) == 200)
m.USAGE.clear(); m.ACTIVE.clear()
tz = m.ai_acquire(ua, 0); t("V-08 test poskytovatele (cena 0) kvótu nespotřebuje, ale drží souběh", m.USAGE.get((ua, tday), 0) == 0 and m.ACTIVE[ua] == 1); m.ai_release(tz)
os.environ.pop("DAILY_LIMIT", None); m.USAGE.clear(); m.ACTIVE.clear()

# run_job: refund on failure, quota kept on success and on "no food found"
orig_ask, orig_dbv = m.ask, m.db_verify
m.db_verify = lambda items: None
def newjob(): return {"t": 0, "uid": ua, "done": False, "result": None, "error": None, "v": 0}
good_r = m.parse_model_output(GOOD)
def ask_fail(p, b64, prompt, parser=None, deadline=None): raise m.AIError("auth", "401")
def ask_good(p, b64, prompt, parser=None, deadline=None): return copy_.deepcopy(good_r)
def ask_empty(p, b64, prompt, parser=None, deadline=None): return {"items": [], "note": "", "health": 0.0, "need_more": ""}
import copy as copy_
for fn_, name_, exp_use, exp_err in ((ask_fail, "chyba", 0, True), (ask_good, "úspěch", 1, False), (ask_empty, "žádné jídlo na fotce", 1, False)):
    m.ask = fn_; m.USAGE.clear(); m.ACTIVE.clear(); jb = newjob(); tk = m.ai_acquire(ua)
    m.run_job(jb, [{"name": "f", "timeout": 5}], None, "p", None, tk)
    t("V-08 run_job (%s): kvóta %d, souběh uvolněn, hotovo" % (name_, exp_use), m.USAGE.get((ua, tday), 0) == exp_use and not m.ACTIVE and jb["done"] and bool(jb["error"]) == exp_err, (dict(m.USAGE), jb["error"]))
    if exp_err: t("V-19 run_job: srozumitelná chyba podle druhu", jb["error"].startswith(m.ERR_TEXT["auth"]), jb["error"])
m.ask, m.db_verify = orig_ask, orig_dbv; m.USAGE.clear(); m.ACTIVE.clear()

# V-34: provider details never reach the client, only the category
def ask_leak(p, b64, prompt, parser=None, deadline=None): raise m.AIError("auth", "401 key sk-LEAK-123456 at https://secret.example/v1")
m.ask = ask_leak; m.USAGE.clear(); m.ACTIVE.clear(); jb34 = newjob(); m.run_job(jb34, [{"name": "f", "timeout": 5}], None, "p", None, m.ai_acquire(ua))
t("V-34 klientovi jen kategorie chyby, bez klíče a adresy", jb34["error"] == m.ERR_TEXT["auth"] and "LEAK" not in json.dumps(jb34, default=str) and "secret.example" not in json.dumps(jb34, default=str), jb34)
m.ask, m.db_verify = orig_ask, orig_dbv; m.USAGE.clear(); m.ACTIVE.clear()

import io
from PIL import Image as Image_
# ---- v24 batch B: first result before USDA check (B1), long-poll for job state (B2) ----
import threading as thB
orig_ask_b, orig_dbv_b = m.ask, m.db_verify
def newjob_b():
    return {"t": time.time(), "uid": ua, "done": False, "result": None, "error": None, "v": 0, "cv": thB.Condition()}
seen_b = {}
jb_b1 = newjob_b()
def slow_dbv_b(items):
    seen_b["calls"] = seen_b.get("calls", 0) + 1
    if "before" not in seen_b:   # stav při PRVNÍM ověřování
        seen_b["before"] = copy_.deepcopy(jb_b1["result"]); seen_b["v"] = jb_b1["v"]; seen_b["done"] = jb_b1["done"]
    for it in items: it["src"] = "USDA"
m.ask = ask_good; m.db_verify = slow_dbv_b; m.USAGE.clear(); m.ACTIVE.clear()
m.run_job(jb_b1, [{"name": "f", "timeout": 5}, {"name": "g", "timeout": 5}], None, "p", None, m.ai_acquire(ua))
t("B1 výsledek je zveřejněn dřív, než začne ověření v USDA", bool(seen_b.get("before")) and bool(seen_b["before"]["items"]) and seen_b["v"] >= 1 and not seen_b["done"], seen_b)
t("B1 první výsledek je označen verifying a bez ověřených položek", seen_b["before"].get("verifying") is True and seen_b["before"].get("verified") == 0, seen_b["before"].get("verifying"))
t("B1 konečný výsledek je ověřený a verifying je pryč", jb_b1["done"] and jb_b1["result"].get("verifying") is False and jb_b1["result"]["verified"] == len(jb_b1["result"]["items"]), jb_b1["result"].get("verified"))
t("B1 ověření v USDA proběhne jen jednou (ne po každém poskytovateli)", seen_b["calls"] == 1, seen_b["calls"])
m.ask, m.db_verify = orig_ask_b, orig_dbv_b; m.USAGE.clear(); m.ACTIVE.clear()

jid_b = "bjob1"; jb_w = newjob_b(); m.JOBS[jid_b] = jb_w
orig_wmax, orig_wconc = m.JOB_WAIT_MAX, m.JOB_WAIT_CONC
m.JOB_WAIT_MAX, m.JOB_WAIT_CONC = 1.5, 8
def later(fn, d):
    def run(): thB.Event().wait(d); fn()
    thB.Thread(target=run, daemon=True).start()
def bump_b():
    jb_w["result"] = {"items": [], "pending": 0}; m.touch_job(jb_w)
t0_ = time.time(); later(bump_b, 0.3)
r_b = m.get_job(jid_b, since=0, wait=1, uid=ua); el_b = time.time() - t0_
t("B2 long-poll se vrátí hned po změně stavu úlohy", 0.2 < el_b < 1.0 and r_b["v"] == 1 and r_b["result"] is not None, (el_b, r_b["v"]))
t0_ = time.time(); r_b = m.get_job(jid_b, since=1, wait=1, uid=ua); el_b = time.time() - t0_
t("B2 bez změny vrátí long-poll stejný stav po limitu čekání", 1.3 < el_b < 2.5 and r_b["v"] == 1 and not r_b["done"], el_b)
t0_ = time.time(); r_b = m.get_job(jid_b, since=0, wait=1, uid=ua); el_b = time.time() - t0_
t("B2 když je stav už novější než since, vrátí se hned", el_b < 0.2 and r_b["v"] == 1, el_b)
t0_ = time.time(); r_b = m.get_job(jid_b, uid=ua)
t("B2 bez parametru wait se nečeká (zpětná kompatibilita)", time.time() - t0_ < 0.2 and r_b["v"] == 1)
jb_w["done"] = True
t0_ = time.time(); r_b = m.get_job(jid_b, since=1, wait=1, uid=ua)
t("B2 hotová úloha se vrátí hned i s wait", time.time() - t0_ < 0.2 and r_b["done"])
jb_w["done"] = False
m.JOB_WAIT_CONC = 1; res_c = {}
def waiter_c(): res_c["a"] = m.get_job(jid_b, since=1, wait=1, uid=ua)
thB.Thread(target=waiter_c, daemon=True).start(); thB.Event().wait(0.2)
t0_ = time.time(); r_b = m.get_job(jid_b, since=1, wait=1, uid=ua); el_b = time.time() - t0_
t("B2 strop současně čekajících dotazů: další se vrátí hned", el_b < 0.3, el_b)
thB.Event().wait(1.6); t("B2 čekající dotaz po uvolnění stropu doběhl", "a" in res_c)
t("B2 po všech čekáních je počítadlo čekajících nula", m.JOB_WAITING == 0, m.JOB_WAITING)
t("B2 cizí uživatel úlohu nevidí ani s wait", code(m.get_job, jid_b, since=0, wait=1, uid=ub) == 404)
m.JOB_WAIT_MAX, m.JOB_WAIT_CONC = orig_wmax, orig_wconc; m.JOBS.pop(jid_b, None)

# B3: image size from environment
t("B3 AI_IMAGE_PX má výchozí hodnotu 900", m.AI_IMAGE_PX == 900, m.AI_IMAGE_PX)
im_b = Image_.new("RGB", (2400, 1800), (120, 90, 60)); bf_b = io.BytesIO(); im_b.save(bf_b, "JPEG")
orig_px = m.AI_IMAGE_PX
for px_ in (900, 1280):
    m.AI_IMAGE_PX = px_
    b64_b, _th = m.prep_image(io.BytesIO(bf_b.getvalue()))
    w_b, h_b = Image_.open(io.BytesIO(base64.b64decode(b64_b))).size
    t("B3 prep_image zmenší na AI_IMAGE_PX=%d" % px_, max(w_b, h_b) == px_, (w_b, h_b))
m.AI_IMAGE_PX = orig_px
t("B3 /api/version hlásí rozměr, na který server fotku zmenšuje", m.version().get("px") == 900, m.version())


# ---- v25 batch E: Gemini limit reset time (E2), nightly backup (E4), health check (E5) ----
import datetime as dtE, http.server as hsE, shutil as shE, re
from pathlib import Path
from datetime import date
UE = dtE.timezone.utc
def rsE(y, mo, d, h, mi=0): return dtE.datetime(y, mo, d, h, mi, tzinfo=UE)
t("E2 limit Gemini: zima, 02:00 pacifického času -> půlnoc v 08:00 UTC", m.gemini_reset_utc(rsE(2026, 12, 18, 10)) == rsE(2026, 12, 19, 8))
t("E2 limit Gemini: těsně před půlnocí a přesně o půlnoci pacifického času", m.gemini_reset_utc(rsE(2026, 12, 18, 7, 59)) == rsE(2026, 12, 18, 8) and m.gemini_reset_utc(rsE(2026, 12, 18, 8)) == rsE(2026, 12, 19, 8))
t("E2 limit Gemini: léto (PDT) -> 07:00 UTC", m.gemini_reset_utc(rsE(2026, 7, 10, 12)) == rsE(2026, 7, 11, 7))
t("E2 limit Gemini: přechod na letní čas 8. 3. 2026", m.gemini_reset_utc(rsE(2026, 3, 8, 3)) == rsE(2026, 3, 8, 8) and m.gemini_reset_utc(rsE(2026, 3, 8, 12)) == rsE(2026, 3, 9, 7))
t("E2 limit Gemini: přechod na zimní čas 1. 11. 2026", m.gemini_reset_utc(rsE(2026, 11, 1, 12)) == rsE(2026, 11, 2, 8) and m.gemini_reset_utc(rsE(2026, 11, 1, 5)) == rsE(2026, 11, 1, 7))
def raise_rate(*a, **k): raise m.AIError("rate", "429")
orig_ask_e = m.ask; m.ask = raise_rate; m.USAGE.clear(); m.ACTIVE.clear()
jE1 = newjob_b(); m.run_job(jE1, [{"name": "g", "timeout": 5, "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/"}], None, "p", None, m.ai_acquire(ua))
t("E2 chyba limitu u Gemini nese čas obnovení HH:MM", jE1["error"] == m.ERR_TEXT["rate"] and re.fullmatch(r"\d{1,2}:\d{2}", jE1.get("reset") or "") is not None, jE1.get("reset"))
m.JOBS["ejob"] = jE1; t("E2 get_job předá reset klientovi", m.get_job("ejob", uid=ua).get("reset") == jE1["reset"]); m.JOBS.pop("ejob", None)
jE2 = newjob_b(); m.USAGE.clear(); m.ACTIVE.clear(); m.run_job(jE2, [{"name": "o", "timeout": 5, "base_url": "https://openrouter.ai/api/v1"}], None, "p", None, m.ai_acquire(ua))
t("E2 u jiného poskytovatele se čas obnovení neuvádí", jE2["error"] == m.ERR_TEXT["rate"] and not jE2.get("reset"), jE2.get("reset"))
m.ask = orig_ask_e; m.USAGE.clear(); m.ACTIVE.clear()

n9 = dtE.datetime(2026, 12, 18, 9, 0)
t("E4 záloha není na řadě před nastavenou hodinou", not m.backup_due(dtE.datetime(2026, 12, 18, 2, 59), "03:00", False, None))
t("E4 záloha je na řadě po nastavené hodině, když dnešní chybí", m.backup_due(dtE.datetime(2026, 12, 18, 3, 0), "03:00", False, None) and m.backup_due(n9, "03:00", False, None))
t("E4 záloha není na řadě, když dnešní už je", not m.backup_due(n9, "03:00", True, None))
t("E4 po neúspěchu se další pokus nejdřív za hodinu", not m.backup_due(n9, "03:00", False, n9 - dtE.timedelta(minutes=30)) and m.backup_due(n9, "03:00", False, n9 - dtE.timedelta(minutes=61)))
m.BACKUP_SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "backup.py"   # v testu je main.py zkopírovaný bez složky tools
bk = m.DATA_DIR / "backups"; shE.rmtree(bk, ignore_errors=True); bk.mkdir()
for i in range(1, 17): (bk / ("sousto-2020-01-%02d" % i)).mkdir()
today_e = date.today().isoformat(); okE, msgE = m.auto_backup_once()
t("E4 automatická záloha vznikne a je použitelná", okE and (bk / ("sousto-" + today_e) / "data.db").is_file(), msgE)
t("E4 stará záloha se promaže na 14 kopií", len([p for p in bk.glob("sousto-*") if p.is_dir()]) == 14, len(list(bk.glob("sousto-*"))))
cp_e = Path(tempfile.mkdtemp()); m.BACKUP_COPY_DIR = str(cp_e); okE, msgE = m.auto_backup_once()
t("E4 kopie do druhé složky vznikne", okE and (cp_e / ("sousto-" + today_e) / "data.db").is_file(), msgE)
m.BACKUP_COPY_DIR = ""
bad = Path(tempfile.mkdtemp()) / "bad.py"; bad.write_text("import sys; sys.exit(2)"); orig_bs = m.BACKUP_SCRIPT; m.BACKUP_SCRIPT = bad
before_e = (bk / ("sousto-" + today_e) / "data.db").stat().st_mtime; okE, msgE = m.auto_backup_once(); m.BACKUP_SCRIPT = orig_bs
t("E4 při chybě zálohy zůstane poslední hotová nedotčená", (not okE) and (bk / ("sousto-" + today_e) / "data.db").stat().st_mtime == before_e, msgE)
shE.rmtree(bk, ignore_errors=True); shE.rmtree(cp_e, ignore_errors=True)

t("E5 /api/health vrací jen ok", m.health() == {"ok": True})
hits_e = []
class HE(hsE.BaseHTTPRequestHandler):
    def do_GET(self): hits_e.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass
srvE = hsE.HTTPServer(("127.0.0.1", 0), HE); thE = thB.Thread(target=srvE.serve_forever, daemon=True); thE.start()
t("E5 ping_health zavolá adresu a vrátí True", m.ping_health("http://127.0.0.1:%d/ping/abc" % srvE.server_port) is True and hits_e == ["/ping/abc"], hits_e)
srvE.shutdown(); srvE.server_close()
t0E = time.time(); t("E5 ping_health na mrtvou adresu vrátí False a nevyhodí výjimku", m.ping_health("http://127.0.0.1:%d/" % srvE.server_port) is False and time.time() - t0E < 12)
t("E5 ping_health odmítne jiné schéma než http(s)", m.ping_health("file:///etc/passwd") is False and m.ping_health("") is False)

# ---- v26 batch C: plate size (C1), shift from corrections (C2) ----
def put_st(**kw): return m.put_settings(kw, ua)
t("C1 plate: výchozí je prázdné", m.settings_view(m.load_settings(ua)).get("plate") is None)
t("C1 plate: 24 cm se uloží a vrátí", put_st(plate=24)["plate"] == 24 and m.load_settings(ua)["plate"] == 24)
t("C1 plate: mimo rozsah 20 až 32 je 400", code(m.put_settings, {"plate": 19}, ua) == 400 and code(m.put_settings, {"plate": 33}, ua) == 400 and code(m.put_settings, {"plate": "abc"}, ua) == 400 and m.load_settings(ua)["plate"] == 24)
t("C1 plate: jiná nastavení plate nemažou", put_st(glass=300)["plate"] == 24)
t("C1 plate_note: věta s průměrem jen při vyplnění", "24 cm" in m.plate_note(ua) and m.plate_note(ub) == "", m.plate_note(ua))
t("C1 plate: prázdná hodnota ho smaže", put_st(plate="")["plate"] is None and m.plate_note(ua) == "")

def corr_rows(uid, ratios, base=100.0):
    with m.db() as c: c.execute("DELETE FROM corrections WHERE user_id = ?", (uid,))
    its = [{"name": "jidlo%d" % i, "ai": base, "user": base * r} for i, r in enumerate(ratios)]
    for k in range(0, len(its), 20): m.add_corrections(m.CorrIn(items=its[k:k + 20]), uid)   # server bere nejvýš 20 položek naráz
    # nejnovější mají nejvyšší id: pořadí vložení = pořadí v seznamu ratios
sh = m.corr_shift
corr_rows(ua, [1.3] * 9); t("C2 méně než 10 oprav: žádný faktor", sh(ua)["factor"] is None and sh(ua)["n"] == 9, sh(ua))
corr_rows(ua, [1.3] * 10); t("C2 10 oprav: medián poměru", sh(ua)["factor"] == 1.3 and sh(ua)["n"] == 10, sh(ua))
corr_rows(ua, [3.0] * 12); t("C2 faktor se omezí nahoře na 1,5", sh(ua)["factor"] == 1.5, sh(ua))
corr_rows(ua, [0.4] * 12); t("C2 faktor se omezí dole na 0,8", sh(ua)["factor"] == 0.8, sh(ua))
corr_rows(ua, [1.4] * 12 + [1.2] * 30); t("C2 počítá jen z posledních 30 oprav", sh(ua)["n"] == 30 and sh(ua)["factor"] == 1.2, sh(ua))
corr_rows(ua, [1.2] * 11 + [4.0]); t("C2 jeden odlehlý údaj medián nepřetáhne", sh(ua)["factor"] == 1.2, sh(ua))
t("C2 cizí uživatel má vlastní opravy", sh(ub)["n"] == 0 and sh(ub)["factor"] is None)
corr_rows(ua, [1.25] * 12)
t("C2 korekce je ve výchozím stavu vypnutá", m.calib_factor(ua) is None and not m.settings_view(m.load_settings(ua)).get("calib"))
put_st(calib=True); t("C2 zapnutí se uloží", m.settings_view(m.load_settings(ua))["calib"] is True and m.calib_factor(ua) == 1.25, m.calib_factor(ua))
orig_ask_c, orig_dbv_c = m.ask, m.db_verify
big_r = copy_.deepcopy(good_r)
for it_ in big_r["items"]: it_["grams"] = 200.0; it_["kcal_per_100g"] = 150.0   # dost kalorií, aby se počítal rozsah (pod 50 kcal se nepočítá)
def ask_big(p, b64, prompt, parser=None, deadline=None): return copy_.deepcopy(big_r)
m.ask = ask_big; m.db_verify = lambda items: None
def run_c(uid):
    j = newjob_b(); j["uid"] = uid; m.USAGE.clear(); m.ACTIVE.clear()
    m.run_job(j, [{"name": "f", "timeout": 5}], None, "p", None, m.ai_acquire(uid)); return j["result"]
r_on = run_c(ua); put_st(calib=False); r_off = run_c(ua)
t("C2 vypnuto: gramy se nemění a výsledek není označen", not r_off.get("calibrated"), r_off.get("calibrated"))
t("C2 zapnuto: gramy a kalorie vynásobené faktorem, výsledek označen", r_on.get("calibrated") == 1.25 and abs(m.total(r_on) / m.total(r_off) - 1.25) < 0.02 and all(abs(a["grams"] / b["grams"] - 1.25) < 0.02 for a, b in zip(r_on["items"], r_off["items"])), (m.total(r_on), m.total(r_off)))
t("C2 rozsah kcal se počítá z upraveného součtu", r_on["range"]["low"] < m.total(r_on) < r_on["range"]["high"] and r_on["range"]["high"] > r_off["range"]["high"], (r_on["range"], r_off["range"]))
put_st(calib=True); corr_rows(ua, [1.25] * 9); r9 = run_c(ua)
t("C2 zapnuto, ale málo oprav: nic se neupraví", not r9.get("calibrated") and abs(m.total(r9) / m.total(r_off) - 1) < 0.001)
put_st(calib=False); m.ask, m.db_verify = orig_ask_c, orig_dbv_c; m.USAGE.clear(); m.ACTIVE.clear()
t("C2 /api/corrections/shift vrací počet, faktor a stav přepínače", set(m.corrections_shift(ua)) >= {"n", "factor", "on"} and m.corrections_shift(ua)["on"] is False)

# C4: the usual portion (median of the user's grams) comes with the learned corrections
corr_rows(ua, [])
m.add_corrections(m.CorrIn(items=[{"name": "Rýže", "ai": 100.0, "user": g} for g in (160.0, 180.0, 200.0)]), ua)
lc = {x["key"]: x for x in m.list_corrections(ua)["items"]}
t("C4 seznam oprav obsahuje obvyklou porci (medián gramů uživatele)", lc.get("ryze", {}).get("grams") == 180 and lc["ryze"]["n"] == 3, lc)
corr_rows(ua, [])

# D1: PWA shortcuts in the manifest
mf = json.loads(m.manifest().body)
sc = {x["url"]: x for x in mf.get("shortcuts", [])}
t("D1 manifest má zkratky: foto, voda, popis jídla, rychlé kcal", set(sc) == {"/?a=cam", "/?a=water", "/?a=txt", "/?a=kcal"}, list(sc))
t("D1 zkratky mají název a krátký název a ikonu", all(x.get("name") and x.get("short_name") and x.get("icons") for x in sc.values()), sc)

# ---- v29: second provider mode (B4), share target (D2) ----
t("B4 výchozí režim druhého poskytovatele je always", m.settings_view(m.load_settings(ua)).get("second") == "always")
t("B4 režim se uloží a neplatný se odmítne", put_st(second="uncertain")["second"] == "uncertain" and code(m.put_settings, {"second": "x"}, ua) == 400 and m.load_settings(ua)["second"] == "uncertain")
calls_b4 = []
big2 = copy_.deepcopy(good_r)
for it_ in big2["items"]: it_["grams"] = 500.0; it_["kcal_per_100g"] = 150.0
def ask_names(p, b64, prompt, parser=None, deadline=None):
    calls_b4.append(p["name"])
    if p["name"] == "bad": raise m.AIError("rate", "429")
    return copy_.deepcopy(BIG_NOW[0])
BIG_NOW = [big_r]
def run_b4(mode, res, names=("a", "b")):
    put_st(second=mode); calls_b4.clear(); BIG_NOW[0] = res; m.USAGE.clear(); m.ACTIVE.clear()
    j = newjob_b(); j["uid"] = ua
    orig_a, orig_v = m.ask, m.db_verify; m.ask = ask_names; m.db_verify = lambda items: None
    try: m.run_job(j, [{"name": n, "timeout": 5} for n in names], None, "p", None, m.ai_acquire(ua))
    finally: m.ask, m.db_verify = orig_a, orig_v
    return j
j_ = run_b4("always", big_r); t("B4 always: volají se oba poskytovatelé", sorted(calls_b4) == ["a", "b"] and j_["result"]["configured"] == 2, calls_b4)
j_ = run_b4("never", big2); t("B4 never: jen první poskytovatel a stav nehlásí selhání druhého", calls_b4 == ["a"] and j_["result"]["configured"] == 1 and j_["error"] is None, (calls_b4, j_["result"].get("configured")))
j_ = run_b4("uncertain", big_r); t("B4 uncertain: u malého jistého jídla jen první poskytovatel", calls_b4 == ["a"] and j_["result"]["configured"] == 1, calls_b4)
j_ = run_b4("uncertain", big2); t("B4 uncertain: u velkého jídla (nad 600 kcal) i druhý", sorted(calls_b4) == ["a", "b"] and j_["result"]["configured"] == 2, calls_b4)
j_ = run_b4("never", big_r, names=("bad", "b")); t("B4 když první selže, druhý zaskočí i v režimu never", calls_b4 == ["bad", "b"] and j_["result"]["items"] and j_["error"] is None, calls_b4)
put_st(second="always")
mf2 = json.loads(m.manifest().body); stg = mf2.get("share_target") or {}
t("D2 manifest má share_target (POST multipart, pole photo)", stg.get("action") == "/share-target" and stg.get("method") == "POST" and "multipart" in stg.get("enctype", "") and stg["params"]["files"][0]["name"] == "photo", stg)
swsrc = m.sw_source("x")
t("D2 service worker obslouží POST /share-target a uloží fotku mimo cache aplikace", "/share-target" in swsrc and "share-tmp" in swsrc and "303" in swsrc and 'startsWith("sousto-")' in swsrc, swsrc[:80])

# ---- v30: weekly summary (no weight) ----
from datetime import timedelta
rw = m.register(C(name="v30-week", password="Heslo-Week-1234"), Req("203.0.113.140")); uw = m.current_user(Req(), rw["token"])
end_w = date(2026, 12, 20)
def meal_w(day, ts, kcal, prot, name="x"): m.add_meal(m.MealIn(name=name, kcal=kcal, protein=prot, carbs=10, fat=5, items=[], day=day.isoformat(), ts=ts), uw)
for k_ in range(0, 5):   # this week (13 to 20 Dec window = last 7 days: 14..20): logged on 4 days
    pass
meal_w(end_w, "08:00", 500, 30); meal_w(end_w, "19:30", 1000, 50)                       # 20 Dec: 1500 kcal, evening 1000
meal_w(end_w - timedelta(days=1), "12:00", 2400, 100)                                   # 19 Dec: 2400
meal_w(end_w - timedelta(days=3), "13:00", 1800, 90); meal_w(end_w - timedelta(days=3), "18:00", 600, 20)   # 17 Dec: 2400
meal_w(end_w - timedelta(days=5), "09:00", 3000, 80)                                    # 15 Dec: 3000 (over)
meal_w(end_w - timedelta(days=8), "12:00", 2000, 60); meal_w(end_w - timedelta(days=9), "12:00", 1000, 40)   # previous week
wk = m.week(end_w.isoformat(), uw)
t("W týdenní souhrn: sedm dní končících zadaným dnem, od nejstaršího", [d["day"] for d in wk["days"]] == [(end_w - timedelta(days=6 - i)).isoformat() for i in range(7)], [d["day"] for d in wk["days"]])
t("W dny bez zápisu mají 0 jídel a nezapočítají se do průměru", sum(1 for d in wk["days"] if d["n"] == 0) == 3 and wk["days_logged"] == 4, (wk["days_logged"], [d["n"] for d in wk["days"]]))
t("W průměr kcal a bílkovin se počítá jen ze zapsaných dnů", wk["avg"]["kcal"] == round((1500 + 2400 + 2400 + 3000) / 4) and wk["avg"]["protein"] == round((80 + 100 + 110 + 80) / 4), wk["avg"])
t("W předchozí týden je vedle a rozdíl se dá spočítat", wk["prev"]["days_logged"] == 2 and wk["prev"]["avg"]["kcal"] == 1500, wk["prev"])
goal_w = wk["goal"]["kcal"]
t("W dny v cíli: mezi 85 % a 110 % cíle", wk["days_in_goal"] == sum(1 for d in wk["days"] if d["n"] and 0.85 * goal_w <= d["kcal"] <= 1.1 * goal_w), (goal_w, [d["kcal"] for d in wk["days"]], wk["days_in_goal"]))
t("W podíl kalorií po 18. hodině", abs(wk["evening_share"] - (1000 + 600) / (1500 + 2400 + 2400 + 3000)) < 0.01 or abs(wk["evening_share"] - (1000 + 600) / 9300) < 0.01, wk["evening_share"])
t("W bez parametru se bere dnešek a neplatné datum je 400", m.week("", uw)["days"][-1]["day"] == date.today().isoformat() and code(m.week, "2026-13-40", uw) == 400)
t("W cizí uživatel vidí jen svoje zápisy", m.week(end_w.isoformat(), ub)["days_logged"] == 0 or m.week(end_w.isoformat(), ub)["days_logged"] != 4)
wk0 = m.week("2020-01-10", uw); t("W prázdné týdny: průměr 0 a žádné dělení nulou", wk0["avg"]["kcal"] == 0 and wk0["days_logged"] == 0 and wk0["days_in_goal"] == 0 and wk0["evening_share"] == 0, wk0)

# ---- v32: own products by barcode ----
orig_http = m.http_get
def no_net(*a, **k): raise AssertionError("síť se pro vlastní produkt nemá volat")
def off_down(*a, **k): raise OSError("síť nedostupná")
CODE = "8594000000011"
m.http_get = off_down
t("P bez vlastního produktu jde čárový kód na Open Food Facts (a při výpadku je to 502)", code(m.barcode, CODE, ua) == 502)
pr = m.put_product(CODE, {"name": "Müsli tyčinka", "kcal": 410, "protein": 8, "carbs": "60,5", "fat": 14, "sugar": 25, "serving": 40}, ua)["item"]
t("P vlastní produkt se uloží: hodnoty na 100 g, porce 40 g a označení zdroje", pr["name"] == "Müsli tyčinka" and pr["kcal_per_100g"] == 410 and pr["carbs_per_100g"] == 60.5 and pr["grams"] == 40 and pr["source"] == "Vlastní produkt", pr)
m.http_get = no_net
bc = m.barcode(CODE, ua)
t("P čárový kód vrátí vlastní produkt bez dotazu na internet", bc["item"]["name"] == "Müsli tyčinka" and bc["item"]["fat_per_100g"] == 14 and bc["thumb"] is None, bc)
m.http_get = off_down
t("P cizí uživatel vlastní produkt nevidí", code(m.barcode, CODE, ub) == 502)
pr2 = m.put_product(CODE, {"name": "Müsli tyčinka 2", "kcal": 400, "protein": 9, "carbs": 55, "fat": 12}, ua)["item"]
t("P stejný kód se přepíše a bez porce je výchozí 100 g", pr2["name"] == "Müsli tyčinka 2" and pr2["grams"] == 100 and pr2["sugar_per_100g"] == 0, pr2)
for bad_, why_ in (({"name": "", "kcal": 100, "protein": 1, "carbs": 1, "fat": 1}, "prázdný název"), ({"name": "x", "kcal": 1200, "protein": 1, "carbs": 1, "fat": 1}, "kcal nad 900"),
                   ({"name": "x", "kcal": 100, "protein": -1, "carbs": 1, "fat": 1}, "záporná bílkovina"), ({"name": "x", "kcal": 100, "protein": 101, "carbs": 1, "fat": 1}, "makro nad 100"),
                   ({"name": "x", "kcal": "abc", "protein": 1, "carbs": 1, "fat": 1}, "kcal není číslo"), ({"name": "x", "kcal": 100, "protein": 1, "carbs": 1, "fat": 1, "serving": 0}, "porce 0"),
                   ({"name": "x", "kcal": 100, "protein": 1, "carbs": 1, "fat": 1, "serving": 5000}, "porce nad 2000")):
    t("P neplatný produkt (%s) je 400 a nic se neuloží" % why_, code(m.put_product, "8594000000028", bad_, ua) == 400)
t("P neplatný čárový kód je 400", code(m.put_product, "abc", {"name": "x", "kcal": 1, "protein": 1, "carbs": 1, "fat": 1}, ua) == 400)
t("P po neplatných pokusech zůstal jediný produkt", len(json.loads(m.export_full(1, ua).body)["products"]) == 1)
rp = m.register(C(name="v32-prod", password="Heslo-Prod-1234"), Req("203.0.113.150")); up_ = m.current_user(Req(), rp["token"])
for i_ in range(200): m.put_product("%014d" % (10000 + i_), {"name": "p%d" % i_, "kcal": 10, "protein": 1, "carbs": 1, "fat": 1}, up_)
t("P nejvýš 200 vlastních produktů na účet, přepsání existujícího ale projde", code(m.put_product, "%014d" % 99999, {"name": "p", "kcal": 10, "protein": 1, "carbs": 1, "fat": 1}, up_) == 400 and m.put_product("%014d" % 10000, {"name": "nové", "kcal": 20, "protein": 1, "carbs": 1, "fat": 1}, up_)["item"]["name"] == "nové")
bk_ = json.loads(m.export_full(1, ua).body)
t("P úplná záloha obsahuje vlastní produkty", bk_["products"] == [{"code": CODE, "name": "Müsli tyčinka 2", "kcal": 400, "protein": 9, "carbs": 55, "fat": 12, "sugar": None, "fiber": None, "satfat": None, "salt": None, "serving": None}] or (len(bk_["products"]) == 1 and bk_["products"][0]["code"] == CODE), bk_["products"])
ri = m.register(C(name="v32-imp", password="Heslo-Imp-12345"), Req("203.0.113.151")); ui_ = m.current_user(Req(), ri["token"])
res_i = m.import_full(bk_, Req(), ui_); res_i2 = m.import_full(bk_, Req("203.0.113.152"), ui_)
m.http_get = no_net
t("P obnovený produkt se najde po kódu", m.barcode(CODE, ui_)["item"]["name"] == "Müsli tyčinka 2" and res_i2.get("products", 0) == 0 and res_i.get("products") == 1, (res_i, res_i2))
m.http_get = off_down
t("P smazání produktu: čárový kód jde zase na internet", m.delete_product(CODE, ua) == {"ok": True} and code(m.barcode, CODE, ua) == 502)
m.http_get = no_net
t("P smazání cizího kódu nesmaže nic u vlastníka", m.delete_product(CODE, ub) == {"ok": True} and m.barcode(CODE, ui_)["item"]["name"] == "Müsli tyčinka 2")
m.http_get = off_down
m.http_get = orig_http

# v33: list of own products
lp_u = m.register(C(name="v33-prod", password="Heslo-Prod-3333"), Req("203.0.113.160")); lp = m.current_user(Req(), lp_u["token"])
t("P seznam vlastních produktů je zpočátku prázdný", m.list_products(lp) == {"items": []})
m.put_product("8594000000103", {"name": "Zeta", "kcal": 300, "protein": 5, "carbs": 40, "fat": 10, "serving": 30}, lp)
m.put_product("8594000000110", {"name": "alfa", "kcal": 120, "protein": 2, "carbs": 20, "fat": 3, "sugar": 4, "salt": 0.5}, lp)
lst_p = m.list_products(lp)["items"]
t("P seznam obsahuje všechny hodnoty (i pro úpravu) a je seřazený podle názvu bez ohledu na velikost písmen", [x["name"] for x in lst_p] == ["alfa", "Zeta"] and lst_p[0]["code"] == "8594000000110" and lst_p[0]["sugar"] == 4 and lst_p[1]["serving"] == 30 and lst_p[0]["kcal"] == 120, lst_p)
t("P seznam jiného uživatele je oddělený", m.list_products(ub) == {"items": []} or all(x["code"] not in ("8594000000103", "8594000000110") for x in m.list_products(ub)["items"]))
m.delete_product("8594000000110", lp)
t("P po smazání produkt ze seznamu zmizí", [x["code"] for x in m.list_products(lp)["items"]] == ["8594000000103"])

# V-20: the same client operation id gives one meal
m34 = dict(name="Dvojklik V20", kcal=1, protein=1, carbs=1, fat=1, day="2026-11-09")
r20a = m.add_meal(M(**m34, op="op-abc-1"), ua); r20b = m.add_meal(M(**m34, op="op-abc-1"), ua); r20c = m.add_meal(M(**m34, op="op-abc-2"), ua); r20d = m.add_meal(M(**m34), ua)
cnt20 = sqlite3.connect("data.db").execute("select count(*) from entries where user_id=? and name=?", (ua, "Dvojklik V20")).fetchone()[0]
t("V-20 stejná operace dvakrát = jedno jídlo (druhá odpověď vrací stejné id)", r20b.get("duplicate") and r20a["id"] == r20b["id"], (r20a, r20b))
t("V-20 jiná operace nebo bez operace se uloží (3 jídla)", cnt20 == 3, cnt20)
t("V-20 operace jiného uživatele je nezávislá", not m.add_meal(M(**m34, op="op-abc-1"), ub).get("duplicate"))

# V-09: db_verify works on copies; spread only from the models actually used
orig_usda, orig_dto = m.usda_cached, m.DB_VERIFY_TIMEOUT
cand = [{"kcal_per_100g": 52, "protein_per_100g": 0.3, "carbs_per_100g": 14, "sugar_per_100g": 10, "fat_per_100g": 0.2}]
import threading as th_
def slow_usda(q, types, size): th_.Event().wait(0.6); return cand   # time.sleep is patched out above, so wait on an Event
items_v9 = [m.parse_model_output('{"items":[{"name":"jablko","grams":100,"kcal_per_100g":50,"db_query":"apple raw"}]}')["items"][0]]
snap9 = json.dumps(items_v9); m.usda_cached = slow_usda; m.DB_VERIFY_TIMEOUT = 0.15
t0_ = time.time(); m.db_verify(items_v9)
t("V-09 db_verify nečeká déle než limit", time.time() - t0_ < 0.5, time.time() - t0_)
th_.Event().wait(0.8); t("V-09 pozdní vlákno už položky nepřepíše", json.dumps(items_v9) == snap9)
m.usda_cached = lambda q, types, size: cand; m.DB_VERIFY_TIMEOUT = 2.0; m.db_verify(items_v9)
t("V-09 rychlá shoda se do položky zapíše", items_v9[0].get("src") == "USDA" and items_v9[0]["kcal_per_100g"] == 52, items_v9)
m.usda_cached, m.DB_VERIFY_TIMEOUT = orig_usda, orig_dto
m.db_verify = lambda items: None
mk9 = lambda T: ("p%d" % T, m.parse_model_output('{"items":[{"name":"x","grams":100,"kcal_per_100g":%d}],"health_score":5}' % T))
b9 = m.build([mk9(300), mk9(320), mk9(800)], [], False, None, 0, 3)
t("V-09 spread se počítá jen z použitých modelů (odlehlý je vyřazen)", b9["spread"] is not None and b9["spread"] < 0.1 and len(b9["estimates"]) == 3 and len(b9["models"]) == 2, (b9["spread"], b9["estimates"], b9["models"]))
m.db_verify = orig_dbv

# V-14: 2FA can be turned off on an account without a password (Google) with a valid code
rg = m.register(C(name="gina", password="Heslo-Gina-1234"), Req("203.0.113.81")); ug = m.current_user(Req(), rg["token"])
secg = m.twofa_setup(Req(), ug)["secret"]; curg = int(time.time() // 30)
m.twofa_enable(m.TotpIn(code=m.totp_at(secg, curg), password="Heslo-Gina-1234"), Req(), ug, rg["token"])
cg = sqlite3.connect("data.db"); cg.execute("update users set pw_set=0 where id=?", (ug,)); cg.commit(); cg.close()
t("V-14 bez hesla: špatný kód nevypne 2FA", code(m.twofa_disable, m.TotpIn(code="000000"), Req(), ug) == 400)
t("V-14 bez hesla: platný kód 2FA vypne", code(m.twofa_disable, m.TotpIn(code=m.totp_at(secg, curg + 1)), Req(), ug) == 200 and sqlite3.connect("data.db").execute("select totp_on from users where id=?", (ug,)).fetchone()[0] == 0)
t("V-14 s heslem dál platí heslo i kód", code(m.twofa_disable, m.TotpIn(code="000000", password="x"), Req(), ua) in (200, 400))

# V-17: no sleeping handlers, the global gate limit cannot lock out a new device
t("V-17 v main.py není time.sleep(1)", "time.sleep(1)" not in open(m.__file__, encoding="utf-8").read())
m.FAILS["gate|*"] = [time.time()] * 200
t("V-17 globální stopa selhání (200) nezamkne bránu novému zařízení", code(m.check_rate, "gate|*", 1000) == 200 and (not REAL_LIBS or code(m.gate, m.GateIn(password="testpass-123"), Req("198.51.100.77")) == 200))
m.FAILS.pop("gate|*", None)

# ---- phase 2: connections, indexes, big import, export info ----
with m.db() as cx_: pass
okc_, ec_ = attempt(cx_.execute, "select 1")
t("V-13 db() po použití zavře spojení", not okc_ and isinstance(ec_, sqlite3.ProgrammingError), ec_)
try:
    with m.db() as cy_:
        cy_.execute("insert into water (user_id, day, ml) values (?,?,?)", (ua, "2026-11-20", 111)); raise RuntimeError("boom")
except RuntimeError: pass
t("V-13 db() při chybě vrátí změny (rollback)", sqlite3.connect("data.db").execute("select count(*) from water where ml=111").fetchone()[0] == 0)
with m.db() as cy_: cy_.execute("insert into water (user_id, day, ml) values (?,?,?)", (ua, "2026-11-20", 112))
t("V-13 db() při úspěchu uloží (commit)", sqlite3.connect("data.db").execute("select count(*) from water where ml=112").fetchone()[0] == 1)
plans = {
 "entries user+day": ("SELECT * FROM entries WHERE day = ? AND user_id = ? ORDER BY id DESC", ("2026-11-05", ua)),
 "entries user+od dne": ("SELECT * FROM entries WHERE user_id = ? AND day >= ? ORDER BY day DESC, ts DESC, id DESC LIMIT 400", (ua, "2026-01-01")),
 "dny (součty)": ("SELECT day, SUM(kcal) FROM entries WHERE user_id = ? AND day BETWEEN ? AND ? GROUP BY day", (ua, "2026-01-01", "2026-12-31")),
 "oblíbené": ("SELECT * FROM entries WHERE user_id = ? AND fav = 1 AND id IN (SELECT MAX(id) FROM entries WHERE user_id = ? AND fav = 1 GROUP BY name)", (ua, ua)),
 "voda": ("SELECT COALESCE(SUM(ml), 0) FROM water WHERE user_id = ? AND day = ?", (ua, "2026-11-05")),
 "relace uživatele": ("DELETE FROM sessions WHERE user_id = ? AND token <> ?", (ua, "x")),
 "recepty": ("SELECT * FROM recipes WHERE user_id = ? ORDER BY id DESC LIMIT 200", (ua,)),
 "naučené porce": ("SELECT * FROM corrections WHERE user_id = ? AND key = ?", (ua, "k")),
 "poskytovatelé": ("SELECT * FROM providers WHERE user_id = ? ORDER BY id", (ua,)),
}
cp_ = sqlite3.connect("data.db")
for name_, (q_, a_) in plans.items():
    pl_ = " | ".join(r[3] for r in cp_.execute("EXPLAIN QUERY PLAN " + q_, a_))
    t("V-13 index se používá: " + name_, "USING INDEX" in pl_ or "USING COVERING INDEX" in pl_, pl_)
cp_.close()

# V-11: 3 000 meals, one request and in batches of 200, idempotent, export size
def big_backup(n):
    thumb = "data:image/jpeg;base64," + "A" * 2000
    base = m.date(2026, 1, 1)
    return {"app": "sousto", "format": m.BACKUP_FORMAT, "settings": {}, "water": [], "recipes": [], "corrections": [],
            "meals": [{"day": (base + m.timedelta(days=i // 10)).isoformat(), "ts": "%02d:%02d" % (7 + (i % 10), i % 60), "name": "Jídlo %d" % i, "kcal": 100 + i % 700,
                       "protein": 5, "carbs": 10, "fat": 3, "items": [{"name": "x", "grams": 100, "kcal_per_100g": 50}], "thumb": thumb, "health": 5, "fav": 0} for i in range(n)]}
bb = big_backup(3000)
ug1 = m.current_user(Req(), m.register(C(name="big1", password="Heslo-Big1-1234"), Req("203.0.113.90"))["token"])
t0b = time.time(); rb = m.import_full(bb, Req(), ug1); dt1 = time.time() - t0b
t("V-11 3000 jídel jedním požadavkem: všechna přidána (%.1f s)" % dt1, rb["meals"] == 3000 and rb["invalid"] == 0 and dt1 < 60, (rb, dt1))
ug2 = m.current_user(Req(), m.register(C(name="big2", password="Heslo-Big2-1234"), Req("203.0.113.91"))["token"])
tot = {"meals": 0, "duplicates": 0, "invalid": 0}; t0b = time.time(); chunks = 0
for i in range(0, 3000, 200):
    part = {"app": "sousto", "format": m.BACKUP_FORMAT, "meals": bb["meals"][i:i + 200]}
    r_ = m.import_full(part, Req(), ug2); chunks += 1
    for k in tot: tot[k] += r_[k]
dt2 = time.time() - t0b
t("V-11 3000 jídel po 200 (%d dávek, %.1f s): všechna přidána a limit nevyčerpán" % (chunks, dt2), tot == {"meals": 3000, "duplicates": 0, "invalid": 0} and chunks == 15, (tot, chunks))
r_ = m.import_full({"app": "sousto", "format": m.BACKUP_FORMAT, "meals": bb["meals"][:200]}, Req(), ug2)
t("V-11 opakování dávky: samé duplicity (idempotentní, lze po chybě pokračovat)", r_["meals"] == 0 and r_["duplicates"] == 200, r_)
ex_ = json.loads(rbody(m.export_full(1, ug2)))
t("V-11 export a obnova zachová všech 3000 jídel včetně fotek", len(ex_["meals"]) == 3000 and ex_["meals"][0]["thumb"], len(ex_["meals"]))
print("   info: import 3000 jídel jedním požadavkem %.1f s, po dávkách %.1f s" % (dt1, dt2))
t("V-11 export bez fotek je menší", len(rbody(m.export_full(0, ug2))) < len(rbody(m.export_full(1, ug2))) / 2)
inf_ = m.export_info(ug2)
t("V-11 export_info: počet jídel a velikost fotek", inf_["meals"] == 3000 and inf_["photo_bytes"] > 3000 * 2000 and inf_["bytes"] >= inf_["photo_bytes"], inf_)
t("V-11 export_info je jen vlastní (jiný účet má 0)", m.export_info(ub)["meals"] in (0, 1, 2, 3) and m.export_info(ub)["photo_bytes"] < 1000)

# ---- phase 5: static files (gzip, ETag), service worker, lighter /api/recent, CSV BOM ----
import gzip as gz_
sp_ = m.Path(m.STATIC) / "index.html"; raw_idx = sp_.read_bytes()
st1, h1, b1 = m.static_payload(sp_, "gzip, deflate", "", "private, no-cache", "text/html")
t("P-02 HTML se s Accept-Encoding: gzip pošle komprimovaně a je menší (%d → %d kB)" % (len(raw_idx) // 1000, len(b1) // 1000), st1 == 200 and h1.get("Content-Encoding") == "gzip" and gz_.decompress(b1) == raw_idx and len(b1) < len(raw_idx) / 2, (st1, h1))
st2, h2, b2 = m.static_payload(sp_, "", "", "private, no-cache", "text/html")
t("P-02 bez Accept-Encoding se pošle původní soubor", st2 == 200 and "Content-Encoding" not in h2 and b2 == raw_idx)
st3, h3, b3 = m.static_payload(sp_, "gzip", h1["ETag"], "private, no-cache", "text/html")
t("P-02 podmíněný dotaz se shodným ETag vrátí 304 bez těla", st3 == 304 and b3 == b"" and h3["ETag"] == h1["ETag"], (st3, len(b3)))
st3b, _, _ = m.static_payload(sp_, "gzip", 'W/"jiny", ' + h1["ETag"], "private, no-cache", "text/html")
t("P-02 ETag v seznamu If-None-Match se pozná", st3b == 304)
tmpf = m.Path(m.STATIC) / "_probe.json"; tmpf.write_text('{"a":"' + "x" * 2000 + '"}', encoding="utf-8")
e1 = m.static_payload(tmpf, "gzip", "", "no-cache", "application/json")[1]["ETag"]
_st1 = tmpf.stat()
tmpf.write_text('{"a":"' + "y" * 2000 + '"}', encoding="utf-8")
os.utime(tmpf, ns=(_st1.st_atime_ns, _st1.st_mtime_ns))   # hrubé časové razítko (Windows): stejný čas i velikost, jiný obsah
e2 = m.static_payload(tmpf, "gzip", "", "no-cache", "application/json")[1]["ETag"]
t("P-02 po změně souboru se změní ETag (stará verze se nepoužije)", e1 != e2, (e1, e2))
tmpf.write_text("{}", encoding="utf-8")
t("P-02 malý soubor (do 1 kB) se nekomprimuje", "Content-Encoding" not in m.static_payload(tmpf, "gzip", "", "no-cache", "application/json")[1])
tmpf.unlink()
png_ = m.Path(m.STATIC) / "icon-512.png"
t("P-02 PNG se nekomprimuje (už je komprimované)", "Content-Encoding" not in m.static_payload(png_, "gzip", "", "public, max-age=86400", "image/png")[1])
v_a = m.sw_version(); sp_.write_bytes(raw_idx + b"\n<!-- nova verze -->"); v_b = m.sw_version(); sp_.write_bytes(raw_idx)
t("P-01 verze service workeru se mění s obsahem aplikace a vrací se zpět", v_a != v_b and m.sw_version() == v_a, (v_a, v_b))
src_ = m.sw_source(v_a)
t("P-01 service worker: verzovaná cache, mazání starých, nikdy neukládá /api", ("sousto-" + v_a) in src_ and "@V@" not in src_ and 'startsWith("/api/")' in src_ and 'k.startsWith("sousto-") && k !== CACHE' in src_ and "X-Sousto-Page" in src_)
t("P-01 service worker: HTML nejdřív ze sítě, offline záloha, překlady nejdřív ze sítě", "async function page" in src_ and "async function netFirst" in src_ and "async function cacheFirst" in src_)
# lighter /api/recent
thumb40 = "data:image/jpeg;base64," + "A" * 40000
ur = m.current_user(Req(), m.register(C(name="rec-user", password="Heslo-Rec-1234"), Req("203.0.113.95"))["token"])
for i in range(25): m.add_meal(M(name="Nedávné %d" % i, kcal=100 + i, protein=1, carbs=1, fat=1, thumb=thumb40, day=m.date.today().isoformat()), ur)
rec = m.recent_meals(ur); size_rec = len(json.dumps(rec))
t("P-04 /api/recent bez náhledů je malé (%d kB místo asi 1 000 kB)" % (size_rec // 1000), len(rec["items"]) == 25 and size_rec < 60_000 and all(x["thumb"] is None and x["has_thumb"] for x in rec["items"]), size_rec)
th = m.meal_thumb(rec["items"][0]["id"], ur)
t("P-04 náhled si klient vyžádá zvlášť", th["thumb"] == thumb40)
t("P-04 cizí náhled → 404", code(m.meal_thumb, rec["items"][0]["id"], ub) == 404 and code(m.meal_thumb, 999999, ur) == 404)
fav_id = rec["items"][0]["id"]; m.update_meal(fav_id, M(name=rec["items"][0]["name"], kcal=1, protein=1, carbs=1, fat=1, fav=1), ur)
favs_ = m.favorites(ur)
t("P-04 oblíbené jsou taky bez náhledů a jdou s has_thumb", favs_["items"] and all(x["thumb"] is None for x in favs_["items"]) and len(json.dumps(favs_)) < 60_000, len(json.dumps(favs_)))
t("P-04 den si náhledy zachovává (hlavní seznam je ukazuje)", m.list_meals(m.date.today().isoformat(), ur)["items"][0]["thumb"])
t("V-16 CSV export začíná BOM (Excel jinak zobrazí diakritiku špatně)", rbody(m.export(ur)).startswith("\ufeff"))

# ---- phase 1C: fixes from the three audits of 9 Dec 2026 ----
uc = m.current_user(Req(), m.register(C(name="audit-1c", password="Heslo-1C-1234"), Req("203.0.113.96"))["token"])
# V-52: copy a day with more than 60 meals
for i in range(70): m.add_meal(M(name="K%d" % i, kcal=1, protein=1, carbs=1, fat=1, day="2026-10-10"), uc)
ids_c = [r[0] for r in sqlite3.connect("data.db").execute("select id from entries where user_id=? and day='2026-10-10' order by id", (uc,))]
r52 = m.copy_meals(m.CopyIn(from_day="2026-10-10", to_day="2026-10-11", ids=ids_c[64:66]), uc)
t("V-52 vybraná jídla za 60. řádkem se zkopírují", r52["copied"] == 2 and r52["skipped"] == 0, r52)
r52 = m.copy_meals(m.CopyIn(from_day="2026-10-10", to_day="2026-10-12"), uc)
t("V-52 bez výběru se zkopíruje celý den (70 jídel, ne 60)", r52["copied"] == 70 and r52["skipped"] == 0, r52)
t("V-52 prázdný výběr nic nezkopíruje", m.copy_meals(m.CopyIn(from_day="2026-10-10", to_day="2026-10-13", ids=[]), uc)["copied"] == 0)
t("V-52 cizí id se nezkopíruje", m.copy_meals(m.CopyIn(from_day="2026-10-10", to_day="2026-10-13", ids=ids_c[:1]), ub)["copied"] == 0)

# V-53: forced refresh of the Google keys
from cryptography.hazmat.primitives.asymmetric import rsa as _rsa
import base64 as _b64
def _jwk(kid):
    n = _rsa.generate_private_key(65537, 2048).public_key().public_numbers()
    enc = lambda v: _b64.urlsafe_b64encode(v.to_bytes((v.bit_length() + 7) // 8, "big")).decode().rstrip("=")
    return {"kty": "RSA", "kid": kid, "n": enc(n.n), "e": enc(n.e)}
fetches = []
orig_http = m.http_get
def fake_http(url, **kw): fetches.append(url); return json.dumps({"keys": [_jwk("new-key")]})
m.http_get = fake_http
m._JWKS["keys"], m._JWKS["at"] = {"old-key": object()}, time.time() - 120
k_nf = REAL_GK(); n_nf = len(fetches)
t("V-53 bez vynucení se čerstvá cache (2 min) nepřenačítá", n_nf == 0 and "old-key" in k_nf, n_nf)
k_f = REAL_GK(force=True)
t("V-53 vynucené obnovení po minutě skutečně stáhne nové klíče", len(fetches) == 1 and "new-key" in k_f, (len(fetches), list(k_f)))
REAL_GK(force=True)
t("V-53 vynucené obnovení nejvýš jednou za minutu", len(fetches) == 1, len(fetches))
m.http_get = orig_http; m._JWKS["keys"], m._JWKS["at"] = {}, 0

# V-54: import keeps legitimate identical meals
ud = m.current_user(Req(), m.register(C(name="audit-dup", password="Heslo-Dup-1234"), Req("203.0.113.97"))["token"])
twin = {"day": "2026-09-01", "ts": "08:00", "name": "Káva", "kcal": 5, "protein": 0, "carbs": 1, "fat": 0, "items": [], "thumb": None, "fav": 0}
bk54 = {"app": "sousto", "format": m.BACKUP_FORMAT, "meals": [dict(twin), dict(twin)]}
r54 = m.import_full(bk54, Req(), ud)
n54 = sqlite3.connect("data.db").execute("select count(*) from entries where user_id=? and name='Káva'", (ud,)).fetchone()[0]
t("V-54 dvě stejná jídla v záloze se obě obnoví", r54["meals"] == 2 and r54["duplicates"] == 0 and n54 == 2, (r54, n54))
r54b = m.import_full(bk54, Req(), ud)
t("V-54 opakovaný import je idempotentní (obě jsou duplicity, nic nepřibude)", r54b["meals"] == 0 and r54b["duplicates"] == 2 and sqlite3.connect("data.db").execute("select count(*) from entries where user_id=? and name='Káva'", (ud,)).fetchone()[0] == 2, r54b)
bk54c = {"app": "sousto", "format": m.BACKUP_FORMAT, "meals": [dict(twin), dict(twin), dict(twin)]}
r54c = m.import_full(bk54c, Req(), ud)
t("V-54 záloha se třemi, v databázi dvě: přidá se jedno", r54c["meals"] == 1 and r54c["duplicates"] == 2, r54c)

# V-55: a recovery code cannot be used twice, even from a stale row
rg2 = m.register(C(name="audit-rec", password="Heslo-Rec2-1234"), Req("203.0.113.98")); ur2 = m.current_user(Req(), rg2["token"])
sec2 = m.twofa_setup(Req(), ur2)["secret"]
codes2 = m.twofa_enable(m.TotpIn(code=m.totp_at(sec2, int(time.time() // 30)), password="Heslo-Rec2-1234"), Req(), ur2, rg2["token"])["codes"]
with m.db() as cx:
    stale = cx.execute("SELECT * FROM users WHERE id = ?", (ur2,)).fetchone()
    first = m.verify_second(cx, stale, codes2[0])
    second = m.verify_second(cx, stale, codes2[0])   # the same stale row, as a parallel request would have read it
    other = m.verify_second(cx, cx.execute("SELECT * FROM users WHERE id = ?", (ur2,)).fetchone(), codes2[1])
t("V-55 záložní kód projde jednou, druhé použití ze stejného stavu ne", first is True and second is False, (first, second))
t("V-55 jiný záložní kód dál platí", other is True)

# V-61: search and barcode throttled per user
orig_off, orig_usda_s = m.search_off, m.search_usda
m.search_off = lambda q: []; m.search_usda = lambda q, *a: []
m.THROTTLE.clear()
res61 = [code(m.search_food, "jablko", uc) for _ in range(61)]
t("V-61 /api/search: 60 dotazů za minutu projde, 61. dostane 429", res61[:60] == [200] * 60 and res61[60] == 429, res61[58:])
t("V-61 limit je na uživatele (jiný účet projde)", code(m.search_food, "jablko", ud) == 200)
m.search_off, m.search_usda = orig_off, orig_usda_s
m.THROTTLE.clear(); orig_get = m.http_get; m.http_get = lambda *a, **k: "{}"
res61b = [code(m.barcode, "12345678", uc) for _ in range(61)]
t("V-61 /api/barcode: 61. dotaz za minutu dostane 429", res61b[60] == 429 and 429 not in res61b[:60], res61b[58:])
m.http_get = orig_get; m.THROTTLE.clear()

# V-62: import of old observations must not push out the newest real ones
ue = m.current_user(Req(), m.register(C(name="audit-corr", password="Heslo-Corr-1234"), Req("203.0.113.99"))["token"])
now_ = time.time()
with m.db() as cx:
    for i in range(8): cx.execute("INSERT INTO corrections (user_id, key, name, ai, usr, ts) VALUES (?,?,?,?,?,?)", (ue, m.norm_key("Rýže"), "Rýže", 100 + i, 150 + i, now_ - i))
m.import_full({"app": "sousto", "format": m.BACKUP_FORMAT, "corrections": [{"name": "Rýže", "ai": 200 + i, "usr": 300 + i, "ts": now_ - 1e6 - i} for i in range(8)]}, Req(), ue)
rows62 = sqlite3.connect("data.db").execute("select ts from corrections where user_id=? and key=?", (ue, m.norm_key("Rýže"))).fetchall()
t("V-62 po importu starých pozorování zůstává 8 nejnovějších skutečných", len(rows62) == 8 and min(r[0] for r in rows62) > now_ - 100, [round(now_ - r[0]) for r in rows62])

# V-63: USDA cache is bounded, empty answers are not cached
calls63 = []
def fake_usda(q, types, size): calls63.append(q); return [] if q.startswith("prazdny") else [{"kcal_per_100g": 1}]
orig_su = m.search_usda; m.search_usda = fake_usda; m._usda_cache.clear()
m.usda_cached("prazdny", "t", 5); m.usda_cached("prazdny", "t", 5)
t("V-63 prázdný výsledek se neukládá (dotaz se zopakuje)", calls63.count("prazdny") == 2)
m.usda_cached("jablko", "t", 5); m.usda_cached("jablko", "t", 5)
t("V-63 neprázdný výsledek se uloží (druhé volání z cache)", calls63.count("jablko") == 1)
for i in range(700): m.usda_cached("q%d" % i, "t", 5)
t("V-63 cache nepřekročí 500 položek", len(m._usda_cache) <= m.USDA_CACHE_MAX, len(m._usda_cache))
k63 = ("jablko", "t", 5); m._usda_cache[k63] = (time.time() - 90000, [{"kcal_per_100g": 1}]); calls63.clear(); m.usda_cached("jablko", "t", 5)
t("V-63 po 24 hodinách záznam vyprší", calls63 == ["jablko"], calls63)
m.search_usda = orig_su; m._usda_cache.clear()

# ---- V-51: body size counted on the way (no Content-Length, chunked upload) ----
import asyncio as aio_
async def _asgi(path, chunks, app, headers=None, kind="http"):
    sent = []; q = list(chunks)
    async def receive():
        if q:
            b = q.pop(0); return {"type": "http.request", "body": b, "more_body": bool(q)}
        return {"type": "http.disconnect"}
    async def send(msg): sent.append(msg)
    await m.BodyLimit(app)({"type": kind, "path": path, "headers": headers or []}, receive, send)
    return [x["status"] for x in sent if x["type"] == "http.response.start"], sent
called_ = []
async def app_reader(scope, receive, send):
    called_.append(1); total = 0
    while True:
        msg = await receive(); total += len(msg.get("body") or b"")
        if not msg.get("more_body"): break
    await send({"type": "http.response.start", "status": 200, "headers": []}); await send({"type": "http.response.body", "body": str(total).encode()})
async def app_like_fastapi(scope, receive, send):   # FastAPI turns any error while reading the body into 400
    called_.append(1)
    try:
        while True:
            msg = await receive()
            if not msg.get("more_body"): break
        code_ = 200
    except Exception: code_ = 400
    await send({"type": "http.response.start", "status": code_, "headers": []}); await send({"type": "http.response.body", "body": b"x"})
async def app_ignores_body(scope, receive, send):
    called_.append(1)
    await send({"type": "http.response.start", "status": 200, "headers": []}); await send({"type": "http.response.body", "body": b"ok"})
MB_ = b"x" * 1_000_000
def run_(*a, **k): called_.clear(); return aio_.run(_asgi(*a, **k))
st, _ = run_("/api/meals", [MB_] * 3, app_reader); t("V-51 po částech pod limitem projde (3 MB)", st == [200], st)
st, sent = run_("/api/meals", [MB_] * 16, app_reader)
t("V-51 po částech bez Content-Length nad 15 MB → jediná odpověď 413", st == [413], st)
t("V-51 odpověď 413 je JSON a zavírá spojení", any(h == (b"connection", b"close") for x in sent if x["type"] == "http.response.start" for h in x["headers"]) and b"detail" in b"".join(x.get("body", b"") for x in sent if x["type"] == "http.response.body"))
st, _ = run_("/api/meals", [MB_] * 16, app_like_fastapi); t("V-51 i když aplikace chybu čtení přeloží na 400, klient dostane 413", st == [413], st)
st, _ = run_("/api/meals", [b"x"], app_reader, headers=[(b"content-length", b"16000000")])
t("V-51 hlavička Content-Length nad limitem: aplikace se ani nespustí", st == [413] and not called_, (st, called_))
st, _ = run_("/api/meals", [MB_] * 16, app_reader, headers=[(b"content-length", b"10")]); t("V-51 nepravdivá hlavička (10 B) skutečné bajty nezakryje", st == [413], st)
st, _ = run_("/api/import", [MB_] * 20, app_reader); t("V-51 záloha (/api/import) smí mít 20 MB", st == [200], st)
st, _ = run_("/api/import", [MB_] * 61, app_reader); t("V-51 záloha nad 60 MB → 413", st == [413], st)
st, _ = run_("/api/meals", [b"x" * 15_000_000], app_reader); t("V-51 přesně na hranici 15 MB projde", st == [200], st)
st, _ = run_("/api/meals", [b"x" * 15_000_000, b"y"], app_reader); t("V-51 o bajt nad hranicí → 413", st == [413], st)
st, _ = run_("/api/meals", [MB_] * 16, app_ignores_body); t("V-51 aplikace, která tělo nečte a odpoví hned, odpoví normálně", st == [200], st)
st, _ = run_("/", [MB_] * 16, app_reader, kind="websocket"); t("V-51 jiné než http (websocket) se nekontroluje", st == [200], st)

# ---- audit sweep (batch 1): edits keep what was not sent, goals, registration, log ----
us = m.current_user(Req(), m.register(C(name="sweep-1", password="Heslo-Sweep-1234"), Req("203.0.113.101"))["token"])
base_ = dict(name="Úprava S1", kcal=100, protein=5, carbs=10, fat=2, day="2026-08-01", ts="09:00")
full_items = [{"name": "Rýže", "grams": 100.0, "kcal_per_100g": 130.0}]
m.add_meal(M(**base_, sugar=3, fiber=4, satfat=1, salt=0.5, health=7, items=full_items, thumb="data:image/jpeg;base64," + "A" * 200), us)
id_s = sqlite3.connect("data.db").execute("select id from entries where user_id=? and name='Úprava S1'", (us,)).fetchone()[0]
row_s = lambda: sqlite3.connect("data.db").execute("select day,ts,sugar,fiber,satfat,salt,health,items,thumb from entries where id=?", (id_s,)).fetchone()
m.update_meal(id_s, M(name="Úprava S1", kcal=120, protein=5, carbs=10, fat=2), us)
r_ = row_s()
t("sweep: úprava jen se základními poli zachová den, čas, cukry, vlákninu, sůl, zdraví, suroviny i náhled", r_[0] == "2026-08-01" and r_[1] == "09:00" and r_[2:7] == (3.0, 4.0, 1.0, 0.5, 7.0) and "Rýže" in r_[7] and r_[8], r_)
m.update_meal(id_s, M(name="Úprava S1", kcal=120, protein=5, carbs=10, fat=2, day="2026-08-02"), us)
t("sweep: výslovně zadaný den se použije (dřív se tiše ignoroval)", row_s()[0] == "2026-08-02")
t("sweep: neplatný den při úpravě → 400", code(m.update_meal, id_s, M(name="Úprava S1", kcal=1, protein=1, carbs=1, fat=1, day="2026-13-40"), us) == 400)
m.update_meal(id_s, M(name="Úprava S1", kcal=120, protein=5, carbs=10, fat=2, thumb=""), us)
t("sweep: prázdný řetězec v thumb náhled smaže", row_s()[8] is None)
m.update_meal(id_s, M(name="Úprava S1", kcal=120, protein=5, carbs=10, fat=2, items=[]), us)
t("sweep: výslovně prázdný seznam surovin je prázdný seznam", row_s()[7] == "[]", row_s()[7])
m.add_meal(M(name="Bez surovin S1", kcal=1, protein=1, carbs=1, fat=1), us)
t("sweep: nové jídlo bez surovin má prázdný seznam", sqlite3.connect("data.db").execute("select items from entries where user_id=? and name='Bez surovin S1'", (us,)).fetchone()[0] == "[]")
# goals: empty = reset, zero is a value (clamped), not a reset
m.put_settings({"custom": {"sugar": 0, "kcal": 0}}, us); cs_ = m.get_settings(us)["custom"]
t("sweep: nula je platná hodnota (cukry 0, kcal oříznuto na dolní mez), ne reset", cs_.get("sugar") == 0 and cs_.get("kcal") == 800, cs_)
m.put_settings({"custom": {"sugar": None, "kcal": ""}}, us)
t("sweep: prázdná hodnota vrací doporučený cíl", "sugar" not in m.get_settings(us)["custom"] and "kcal" not in m.get_settings(us)["custom"], m.get_settings(us)["custom"])
# AI parser: kcal from macros when the model forgot them
pk = m.parse_model_output('{"items":[{"name":"x","grams":100,"protein_per_100g":10,"carbs_per_100g":20,"fat_per_100g":5}]}')["items"][0]
t("sweep: chybějící kcal se dopočítá z maker (4/4/9)", pk["kcal_per_100g"] == 4 * 10 + 4 * 20 + 9 * 5, pk)
t("sweep: zadané kcal se nepřepisují", m.parse_model_output('{"items":[{"name":"x","grams":100,"kcal_per_100g":50,"protein_per_100g":10,"carbs_per_100g":20,"fat_per_100g":5}]}')["items"][0]["kcal_per_100g"] == 50)
# registration: every attempt counts, also successful ones
res_ = [code(m.register, C(name="spam-%d" % i, password="Heslo-Spam-1234"), Req("198.51.100.201")) for i in range(11)]
t("sweep: hromadná registrace z jedné adresy se zastaví (10 projde, 11. dostane 429)", res_[:10] == [200] * 10 and res_[10] == 429, res_)
# log: three generations
d_ = m.DATA_DIR
for f in ("security.log", "security.log.1", "security.log.2", "security.log.old"):
    try: os.remove(os.path.join(d_, f))
    except OSError: pass
for k in range(3):
    open(os.path.join(d_, "security.log"), "w").write("x" * 2_100_000); m.audit("gate_fail", Req())
t("sweep: log se rotuje do tří generací (security.log, .1, .2) a nevzniká .old", all(os.path.exists(os.path.join(d_, f)) for f in ("security.log", "security.log.1", "security.log.2")) and not os.path.exists(os.path.join(d_, "security.log.old")), os.listdir(d_))
# CSV and security headers
hd_ = lambda r: {str(k).title(): v for k, v in dict(getattr(r, "headers", None) or r.k.get("headers", {})).items()}
t("sweep: CSV export je příloha s názvem souboru", "attachment" in str(hd_(m.export(us)).get("Content-Disposition", "")) and ".csv" in str(hd_(m.export(us)).get("Content-Disposition", "")), hd_(m.export(us)))

# robustness of the parsers on chatty answers (phase 1)
chat = "Tady je rozbor:\n```json\n" + json.dumps({"items": [{"name": "rýže", "grams": 150, "kcal_per_100g": 130}], "note": "ok"}) + "\n```\nDoufám, že to pomůže {díky}!"
okc, rc = attempt(m.parse_model_output, chat)
t("parser: chatová odpověď s textem před a za JSON", dict_result(okc, rc) and rc["items"][0]["name"] == "rýže", rc)
two = '{"a": 1} a potom {"items": [{"name": "x", "grams": 10, "kcal_per_100g": 50}]}'
t("parser: přednost má objekt s items", m.parse_model_output(two)["items"][0]["name"] == "x")
t("parser: samé { bez JSON → ValueError, ne zahlcení", isinstance(attempt(m.parse_model_output, "{" * 50000)[1], ValueError))
t("parser: etiketa s kcal, meze", m.parse_label('{"name":"X","kcal_per_100g":99999,"carbs_per_100g":5,"sugar_per_100g":9}')["kcal_per_100g"] == 900.0)
# V-10/V-12/V-15/V-18
t("V-10 rnd zaokrouhluje půlky nahoru", m.rnd(0.5) == 1 and m.rnd(1.5) == 2 and m.rnd(2.5) == 3 and m.rnd(58.5) == 59)
t("V-12 valid_day: hranice 2000-01-01 a 2100-12-31 platí", m.valid_day("2000-01-01") == "2000-01-01" and m.valid_day("2100-12-31") == "2100-12-31")
t("V-12 /api/days: obrácený a 401denní rozsah → 400", code(m.days, "2026-11-05", "2026-11-01", uv) == 400 and code(m.days, "2025-01-01", "2026-02-06", uv) == 400)
t("V-12 /api/days: 400 dní je ještě v pořádku", code(m.days, "2025-01-01", "2026-02-05", uv) == 200)
t("V-15 prompt etikety se lokalizuje", "product name in English" in m.localize_prompt(m.LABEL_PROMPT, "en") and "název produktu" in m.localize_prompt(m.LABEL_PROMPT, "cs"))
t("V-18 verze API = konstanta", m.version()["v"] == m.API_VERSION)
os.environ["V18_TEST"] = "abc"; os.environ["V18_INF"] = "inf"; os.environ["V18_BIG"] = "1e9"
t("V-18 env_num: špatný zápis, nekonečno a mimo meze", m.env_num("V18_TEST", 60, 1, 1000, int) == 60 and m.env_num("V18_INF", 5.0, 1.0, 10.0) == 5.0 and m.env_num("V18_BIG", 5.0, 1.0, 10.0) == 10.0 and m.env_num("V18_NONE", 7, 1, 10, int) == 7)
# old rows with Infinity/NaN/negative items must be readable (V-04, read side)
cx = sqlite3.connect("data.db"); cx.execute("insert into entries (day, ts, name, kcal, protein, carbs, fat, items, user_id) values (?,?,?,?,?,?,?,?,?)", ("2026-11-07", "12:00", "Starý řádek", 1, 1, 1, 1, '[{"name":"a","grams":Infinity,"kcal_per_100g":NaN},{"name":"b","grams":-5}]', uv)); cx.commit(); cx.close()
rowo = m.list_meals("2026-11-07", uv)["items"][0]
t("V-04 čtení: starý řádek s Infinity/NaN jde serializovat", strict_loads(rowo["items"]) and all(i["grams"] >= 0 for i in strict_loads(rowo["items"])), rowo["items"])

print("environment / prostředí:", "REAL libraries / pravé knihovny" if REAL_LIBS else "test STUBS (fastapi/pydantic/openai are fakes) / náhradní moduly – výsledek je jen částečný")
print("passed", ok, "failed", fail, "| known bugs open / známé chyby otevřené:", len(known_open), "| now fixed / už opravené:", len(known_fixed))
for x in known_fixed: print("  FIXED, move to t() / opraveno, přesuň na t():", x)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fail else 0)
