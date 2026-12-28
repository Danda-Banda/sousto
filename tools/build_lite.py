"""Postaví Sousto Lite z rozhraní hlavní aplikace (static/) a tools/lite_adapter.js."""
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
