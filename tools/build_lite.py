"""Postaví Sousto Lite a ukázku (docs/demo.html) z rozhraní hlavní aplikace (static/)."""
import re, shutil
from pathlib import Path
R = Path(__file__).resolve().parent.parent
L, S = R / "docs/lite", R / "static"
h = (S / "index.html").read_text(encoding="utf-8")
h = re.sub(r'(href|src)="/(?!/)', r'\1="', h)
h = h.replace('manifest.webmanifest', 'manifest.json').replace('"/zxing.min.js"', '"zxing.min.js"').replace('register("/sw.js"', 'register("sw.js"')
i = h.index("<script")
(L / "index.html").write_text(h[:i] + '<script src="adapter.js"></script>\n' + h[i:], encoding="utf-8")
shutil.copy(R / "tools/lite_adapter.js", L / "adapter.js")
shutil.copytree(S / "i18n", L / "i18n", dirs_exist_ok=True)
for f in S.iterdir():
    if f.is_file() and f.suffix in (".png", ".svg", ".js", ".woff2", ".webmanifest") and f.name != "sw.js":
        shutil.copy(f, L / f.name)
m = L / "manifest.webmanifest"
if m.exists():
    m.write_text(m.read_text(encoding="utf-8").replace('"/', '"./'), encoding="utf-8")

# ukázka na webu (docs/demo.html): stejné rozhraní, vymyšlená data z tools/demo_adapter.js; obrázky a překlady si bere z lite/
d = (S / "index.html").read_text(encoding="utf-8")
version = re.search(r"Verze (\d+)", d)[1]
d = re.sub(r'(href|src)="/(?!/)', r'\1="lite/', d)
d = d.replace('manifest.webmanifest', 'manifest.json').replace('"/zxing.min.js"', '"lite/zxing.min.js"')
d = d.replace('if("serviceWorker" in navigator)', 'if(false)')   # ukázka nesmí instalovat service worker
ask = "if(!d.items.length&&!d.shared)needProviders()"   # ukázka nezačíná oknem „AI klíč chybí“
assert d.count(ask) == 1, "start dialog not found in static/index.html"
d = d.replace(ask, "")
fake = (R / "tools/demo_adapter.js").read_text(encoding="utf-8").replace("__VERSION__", version)
i = d.index("<script")
(R / "docs/demo.html").write_text(d[:i] + "<script>\n" + fake + "</script>\n" + d[i:], encoding="utf-8")
