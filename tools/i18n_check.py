"""Finds user-visible Czech texts that have no translation yet. Run after you add or change texts:
    python tools/i18n_check.py
Najde české texty v aplikaci, které nemají překlad. Spusť po přidání nebo změně textů.
Exit code 1 = something is missing. / Návratový kód 1 = něco chybí.
"""
import re, json, html, sys
from pathlib import Path
from html.parser import HTMLParser
ROOT=str(Path(__file__).resolve().parent.parent)+'/'
src=open(ROOT+'static/index.html',encoding='utf-8').read()
packs={l:json.load(open(ROOT+f'static/i18n/{l}.json',encoding='utf-8')) for l in 'en sk de pl'.split()}
rxs={l:[(re.compile(a,re.I if 'i' in f else 0),o) for a,f,o in p['rx']] for l,p in packs.items()}
# 1) HTML text + atributy
VOID={'br','img','input','meta','link','hr','area','base','col','embed','source','track','wbr'}
class P(HTMLParser):
    def __init__(s): super().__init__(); s.skip=0; s.out=[]; s.stack=[]
    def handle_starttag(s,t,a):
        d=dict(a); no=d.get('translate')=='no'
        if t in('script','style'): s.skip+=1
        if t not in VOID:
            s.stack.append(no); s.skip+=no          # translate="no": names that are not translated
        if not no and not s.skip:
            for k,v in a:
                if k in('placeholder','aria-label','title','alt') and v: s.out.append(v)
    def handle_endtag(s,t):
        if t in('script','style'): s.skip-=1
        if t not in VOID and s.stack: s.skip-=s.stack.pop()
    def handle_data(s,d):
        if not s.skip and d.strip(): s.out.append(d.strip())
p=P(); p.feed(src); html_strings=set(p.out)
# 2) JS literály
js=''.join(re.findall(r'<script[^>]*>(.*?)</script>',src,re.S))
lits=set()
for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`',js):
    t=m.group(1) or m.group(2) or m.group(3) or ''
    t=re.sub(r'\$\{[^}]*\}','1',t)  # interpolace -> 1
    lits.add(t.replace('\\n','\n').replace('\\"','"').replace("\\'","'"))
# 3) backend zprávy
py=open(ROOT+'main.py',encoding='utf-8').read()
be=set()
for m in re.finditer(r'(?:detail|error|message|msg)\s*[=:]\s*(?:f)?"((?:[^"\\\n]|\\.)*)"',py): be.add(re.sub(r'\{[^}]*\}','1',m.group(1)))
for m in re.finditer(r'HTTPException\([^)]*?"((?:[^"\\\n]|\\.)*)"',py): be.add(re.sub(r'\{[^}]*\}','1',m.group(1)))
def userlike(t):
    if len(t)<3 or not re.search(r'[A-Za-zÀ-ž]',t): return False
    if re.search(r'[{}<>=#\\/;|\[\]$@]|^\.|\.js|\.png|^[a-z_\-:.0-9]+$|^https?:|^\d',t): return False
    if re.fullmatch(r'[a-zA-Z0-9_\-:. ,()%]+',t) and not re.search(r'[ěščřžýáíéúůďťň]',t,re.I) and ' ' not in t: return False
    return True
CZ=re.compile(r'[ěščřžýáíéúůďťňÁÍÉÚŮĚŠČŘŽÝ]')
def covered(l,t):
    d=packs[l]['dict']
    if t in d: return True
    if ' · ' in t and all(x in d or any(r.search(x) for r,_ in rxs[l]) for x in t.split(' · ')): return True
    return any(r.search(t) for r,_ in rxs[l])
NAMES={'Mifflin-St Jeor','Open Food Facts','USDA FoodData Central','Čeština','Slovenčina'}
def missing(S,diac_only):
    cand=sorted(x for x in S if userlike(x) and (CZ.search(x) or not diac_only) and x not in NAMES)
    return {l:[x for x in cand if not covered(l,x)] for l in packs}
bad=0
for name,S,d in (('HTML',html_strings,False),('Backend',be,False),('JS (informational / informativně)',lits,True)):
    m=missing(S,d)
    for l,v in m.items():
        if v and not name.startswith('JS'):
            bad+=len(v); print(f'[{name}] {l}: {len(v)} missing / chybí')
            for x in v[:30]: print('    ',repr(x[:100]))
ks={l:set(p['dict']) for l,p in packs.items()}
for l in ks:
    d=ks['en']^ks[l]
    if d: bad+=len(d); print(f'[keys] {l} differs from en in {len(d)} keys / liší se od en v {len(d)} klíčích')
print('OK: all texts are translated / vše je přeloženo' if not bad else f'{bad} problem(s)')
sys.exit(1 if bad else 0)
