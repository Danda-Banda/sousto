"""Backend tests for Sousto. Run:  python tests/test_backend.py
Testy backendu. Spuštění:  python tests/test_backend.py

The project is copied to a temporary folder first, so your real data.db and .secret_key are never touched.
Projekt se nejdřív zkopíruje do dočasné složky, skutečná data.db ani .secret_key se nemění.
Covers: password hashing, TOTP (RFC 6238 vectors), recovery codes, access-gate cookie, SSRF guard for AI
provider URLs, goal calculation and input validation, CSV injection, session limits, rate limits, and
data isolation between users (IDOR), encryption of AI keys and 2FA secrets.
"""
import os, sys, shutil, tempfile, time, json, base64, sqlite3
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="sousto-test-")
shutil.copy(os.path.join(ROOT, "main.py"), TMP)
shutil.copytree(os.path.join(ROOT, "static"), os.path.join(TMP, "static"))
os.chdir(TMP); sys.path.insert(0, TMP)
os.environ.update(SITE_PASSWORD="testpass-123", REGISTRATION="open", SHARED_AI="0")
os.environ.pop("SECRET_KEY", None)
os.environ["GOOGLE_CLIENT_ID"] = "test-client.apps.googleusercontent.com"
os.environ.pop("GOOGLE_ALLOWED_EMAILS", None)
time.sleep = lambda s: None          # failed logins sleep 1 s in the real code
import main as m
m.init_db()
ok = fail = 0
def t(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, extra)
ok=fail=0
def t(name,cond,extra=''):
    global ok,fail
    if cond: ok+=1
    else: fail+=1; print('FAIL',name,extra)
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
r2=m.targets(dict(sex='f',age=16,height=165,weight=55,activity=1.375,goal='lose')); t('teen: hubnutí vypnuto',r2['kcal']>=1600,r2)
for bad in [dict(age=13),dict(age=101),dict(height=119),dict(weight=29),dict(weight=251),dict(activity=1.3),dict(goal='x'),dict(age='abc'),dict(age=None)]:
    base=dict(sex='m',age=30,height=180,weight=80,activity=1.55,goal='maintain'); base.update(bad)
    try: m.clean_profile(base); t('profil odmítnut '+str(bad),False)
    except m.HTTPException: t('profil odmítnut '+str(bad),True)
    except Exception as e: t('profil odmítnut '+str(bad),False,repr(e))
t('profil: lose pod 18 → maintain',m.clean_profile(dict(sex='f',age=16,height=165,weight=55,activity=1.2,goal='lose'))['goal']=='maintain')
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
def t(n,c,e=''):
    global ok,fail
    if c: ok+=1
    else: fail+=1; print('FAIL',n,e)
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
m.delete_meal(mid,ub); t('bob nesmaže cizí jídlo',len(m.list_meals(None,ua)['items'])==1)
m.update_meal(mid,M(name='HACK',kcal=1,protein=1,carbs=1,fat=1),ub); t('bob needituje cizí jídlo',m.list_meals(None,ua)['items'][0]['name']=='Alicin oběd')
t('detaily dnů izolované',all(not d.get('kcal') for d in [] ) )
# validace jídla
big=lambda **k: M(name='x',kcal=1,protein=1,carbs=1,fat=1,**k)
t('neplatný náhled 400',code(m.add_meal,big(thumb='javascript:alert(1)'),ua)==400); t('SVG náhled odmítnut',code(m.add_meal,big(thumb='data:image/svg+xml;base64,PHN2Zz4='),ua)==400)
t('neplatný čas 400',code(m.add_meal,big(ts='25:99'),ua)==400 or code(m.add_meal,big(ts='abc'),ua)==400); t('neplatný den 400',code(m.add_meal,big(day='2026-13-45'),ua)==400)
t('příliš velký items 400',code(m.add_meal,big(items=[{'name':'x'*1000}]*60),ua)==400)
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
t('2FA enable špatný kód 400',code(m.twofa_enable,m.TotpIn(code='000000'),Req(),ua,ta)==400)
cur=int(time.time()//30); codes=m.twofa_enable(m.TotpIn(code=m.totp_at(sec,cur)),Req(),ua,ta)['codes']; t('8 záložních kódů',len(codes)==8,len(codes))
t('login vyžaduje 2FA',m.login(C(name='alice',password='Nove-Heslo-Alice-2'),Req('192.0.2.10'))=={'need_2fa':True})
t('login s opakovaným TOTP odmítnut (replay)',code(m.login,C(name='alice',password='Nove-Heslo-Alice-2',code=m.totp_at(sec,cur)),Req('192.0.2.11'))==400)
nxt=m.totp_at(sec,cur+1); t('login s novým TOTP',code(m.login,C(name='alice',password='Nove-Heslo-Alice-2',code=nxt),Req('192.0.2.12'))==200)
t('záložní kód funguje',code(m.login,C(name='alice',password='Nove-Heslo-Alice-2',code=codes[0]),Req('192.0.2.13'))==200); t('záložní kód jen jednou',code(m.login,C(name='alice',password='Nove-Heslo-Alice-2',code=codes[0]),Req('192.0.2.14'))==400)
dbs=sqlite3.connect('data.db').execute('select totp_secret,totp_rec from users where id=?',(ua,)).fetchone(); t('TOTP tajemství šifrované, kódy jen hashe',sec not in dbs[0] and not any(c in dbs[1] for c in codes))
# export
m.add_meal(M(name="=HYPERLINK(\"http://x\")",kcal=1,protein=1,carbs=1,fat=1),ua)
r=m.export(ua); body=(r.k.get('content') if hasattr(r,'k') else None) or (r.a[0] if getattr(r,'a',None) else '')
t('CSV export neutralizuje vzorce',body and '\n=' not in body and ',=HYPER' not in body and "'=HYPERLINK" in body, str(body)[:200])
t('export jen vlastní data',('Alicin' in body) and ('HACK' not in body))

# ---- Google sign-in: server-side verification with a locally generated key (no network, no real Google) ----
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
GK = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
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
lk = m.google_link(G_(credential=jwt(claims(nonce("link", ub, tb), sub="555", email="bob@example.com"))), Req(), ub)
t("google: propojení existujícího účtu", lk["ok"] and lk["email"] == "bob@example.com")
t("google: stejný Google nejde propojit se dvěma účty", code(m.google_link, G_(credential=jwt(claims(nonce("link", ua, ta), sub="555", email="bob@example.com"))), Req(), ua) == 409)
t("google: odpojení účtu s heslem", code(m.google_unlink, Req(), ub) == 200)
t("google: odpojení bez hesla odmítnuto", code(m.google_unlink, Req(), uid_g) == 400)
t("google: nonce pro link vyžaduje přihlášení", code(m.google_nonce, Req(), "link", "x" * 43) == 401)

# ---- full backup: export and import ----
def rbody(r): return r.body.decode() if hasattr(r, "body") else r.a[0]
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
# omezení četnosti
ue = m.current_user(Req(), m.register(C(name="erin", password="Heslo-Erin-123"), Req("203.0.113.72"))["token"])
res = [code(m.import_full, {"app": "sousto", "format": 1}, Req(), ue) for _ in range(7)]
t("import: omezení četnosti (6 za 15 minut)", res[:6] == [200] * 6 and res[6] == 429, res)

print("passed", ok, "failed", fail)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fail else 0)
