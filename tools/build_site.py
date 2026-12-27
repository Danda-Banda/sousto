"""Builds the GitHub Pages site in docs/ from README.md (pip install markdown)."""
import markdown, re
from pathlib import Path
R = Path(__file__).resolve().parent.parent
parts = re.split(r"(?m)^## ", (R / "README.md").read_text(encoding="utf-8"))
pages = [("index", "Home", parts[0])] + [(re.sub(r"\W+", "-", p.split("\n")[0].lower()).strip("-"), p.split("\n")[0], "# " + p) for p in parts[1:]]
for name, title, text in pages:
    text = text.replace("](docs/", "](").replace("](LICENSE)", "](https://opensource.org/license/mit)")
    nav = " ".join(f'<a href="{n}.html">{t}</a>' for n, t, _ in pages) + ' <a href="lite/">Sousto Lite</a>'
    body = markdown.markdown(text, extensions=["fenced_code"])
    (R / "docs" / f"{name}.html").write_text(f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sousto: {title}</title><style>:root{{color-scheme:light dark}}body{{font:17px/1.6 system-ui;max-width:720px;margin:auto;padding:16px}}nav a{{margin-right:12px;display:inline-block}}img{{max-width:40%}}pre{{overflow-x:auto}}</style><nav>{nav}</nav>{body}</html>', encoding="utf-8")
