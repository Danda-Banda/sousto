"""JS vs Python goal calculation (V-10). Run:  python tests/test_targets_parity.py
Shoda výpočtu cílů v JS (static/index.html) a v Pythonu (main.py). Spuštění:  python tests/test_targets_parity.py

Runs the real `targets()` from index.html in Node and compares it with main.targets() on a grid of inputs.
Any difference fails the run (V-10 was fixed in phase 1: both sides round half up). Needs Node.js (SOUSTO_REQUIRE_NODE=1 = fail without it).
Spustí skutečnou funkci targets() z index.html v Node a porovná ji s main.targets(). Jakýkoli rozdíl test shodí (V-10 opraveno ve fázi 1).
"""
import os, sys, shutil, tempfile, json, subprocess, itertools, re
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
node = shutil.which("node")
if not node:
    print(("MISSING (required)" if os.environ.get("SOUSTO_REQUIRE_NODE") == "1" else "SKIPPED") + ": Node.js not found / Node.js nenalezen")
    sys.exit(1 if os.environ.get("SOUSTO_REQUIRE_NODE") == "1" else 0)

src = open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8").read()
i = src.index("function targets(p){")
depth = 0
for j in range(i, len(src)):
    depth += (src[j] == "{") - (src[j] == "}")
    if depth == 0 and j > i + 20: break
fn = src[i:j + 1]
m_r = re.search(r"[,; ]R=(Math\.round)", src)
assert m_r, "R=Math.round not found in index.html / R=Math.round nenalezeno"

GRID = dict(sex=["m", "f"], age=[18, 19, 25, 30, 35, 40, 45, 50, 60, 70, 80, 100], height=[120, 150, 160, 170, 180, 190, 230],
            weight=[30, 45, 55, 60, 65, 70, 75, 80, 90, 100, 120, 160, 250], activity=[1.2, 1.375, 1.55, 1.725, 1.9], goal=["lose", "maintain", "gain"])
combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]
js = "const R=Math.round;\n" + fn + "\nconst C=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(C.map(targets)));"
r = subprocess.run([node, "-e", js], input=json.dumps(combos), capture_output=True, text=True, encoding="utf-8")
if r.returncode != 0:
    print("FAIL: node error / chyba Node:", r.stderr[:500]); sys.exit(1)
js_out = json.loads(r.stdout)

TMP = tempfile.mkdtemp(prefix="sousto-parity-")
shutil.copy(os.path.join(ROOT, "main.py"), TMP); shutil.copytree(os.path.join(ROOT, "static"), os.path.join(TMP, "static"))
os.chdir(TMP); sys.path.insert(0, TMP)
os.environ.update(SITE_PASSWORD="testpass-123", SHARED_AI="0"); os.environ.pop("SECRET_KEY", None)
import main as m
bad = []
for p, j in zip(combos, js_out):
    py = m.targets(p)
    diff = {k: (py[k], j[k]) for k in py if py[k] != j.get(k)}
    if diff: bad.append((p, diff))
shutil.rmtree(TMP, ignore_errors=True)
print("combinations / kombinací:", len(combos), "| mismatches / rozdílů:", len(bad))
for p, d in bad[:3]: print("  e.g.", p, d)
if bad:
    print("FAIL V-10 JS and Python targets() differ / výpočty cílů se liší")
    sys.exit(1)
print("OK: JS and Python agree / JS a Python se shodují")
