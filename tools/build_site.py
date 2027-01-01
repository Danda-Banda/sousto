"""Web pro GitHub Pages: původní vzhled rozdělený na stránky s menu (pip install markdown)."""
import markdown, re
from pathlib import Path
R = Path(__file__).resolve().parent.parent
D = R / "docs"
GH = "https://github.com/Danda-Banda/sousto"
T = {"en": dict(pages=["Home", "Screenshots", "Features", "Privacy", "Quick start", "Documentation", "Pricing"], lite="Sousto Lite", demo="Demo", price="Pricing", sub="Choose the plan that suits you. Take your time.",
                plans=[("Starter", "$0", "Everything."), ("Pro", "$0", "Everything, but you say it in a serious voice."), ("Enterprise", "$0", "Everything, plus a coffee you make yourself.")], btn="Get it on GitHub"),
     "cs": dict(pages=["Úvod", "Snímky", "Co umí", "Soukromí", "Rychlý start", "Dokumentace", "Ceník"], lite="Sousto Lite", demo="Ukázka", price="Ceník", sub="Vyber si tarif, který ti sedí. Nespěchej.",
                plans=[("Začátečník", "0 Kč", "Všechno."), ("Pro", "0 Kč", "Všechno, ale tváříš se u toho vážně."), ("Firma", "0 Kč", "Všechno a k tomu káva, kterou si sám uvaříš.")], btn="Stáhnout z GitHubu")}
FILES = ["index", "screenshots", "features", "privacy", "quick-start", "documentation", "pricing"]
readme = re.split(r"(?m)^## ", (R / "README.md").read_text(encoding="utf-8"))
SUB = {re.sub(r"\W+", "-", p.split("\n")[0].lower()).strip("-"): "## " + p for p in readme[1:]}
NAMES = {"Which version?": "Kterou verzi?", "Run the server": "Spuštění serveru", "Settings": "Nastavení", "Security": "Zabezpečení", "Data and backups": "Data a zálohy"}
CSS = ".menu{position:relative}.menu summary{list-style:none;cursor:pointer;border:1px solid var(--line);background:var(--surface);border-radius:999px;width:44px;height:44px;display:flex;align-items:center;justify-content:center;font-size:20px}.menu summary::-webkit-details-marker{display:none}.menu div{position:absolute;right:0;top:52px;width:230px;z-index:5;background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:8px;box-shadow:0 10px 30px #0003}.menu div a{display:block;padding:11px 14px;border-radius:12px;text-decoration:none}.menu div a[aria-current]{font-weight:800}.right{display:flex;gap:10px;align-items:center}main{min-height:70vh}.price{font-size:2.4rem;font-weight:800;margin:8px 0}"
for lang, t in T.items():
    src = (R / "tools/site" / f"{lang}.html").read_text(encoding="utf-8")
    for a, b in (("ages 14 and up", "ages 18 and up"), ("od 14 let", "od 18 let"), (", optional two-factor authentication", ""), (", volitelné dvoufázové ověření", ""), (" dvoufázové ověření", "")):
        src = src.replace(a, b)
    up = "../" if lang == "cs" else ""
    for n, to in (("HOSTING", "run-the-server"), ("SECURITY", "security"), ("GOOGLE_LOGIN", "settings")):
        src = re.sub(GH + r"/blob/main/docs/" + n + r"(\.cs)?\.md", to + ".html", src)
    src = src.replace("/blob/main/THIRD_PARTY_NOTICES.md", "/blob/main/docs/THIRD_PARTY_NOTICES.md")
    head = src[:src.index("</head>")].replace("</style>", CSS + "</style>")
    hero = re.search(r'<div class="hero">.*?</div>\s*(?=<section)', src, re.S)[0].replace('href="#start"', 'href="quick-start.html"')
    sections = re.findall(r"<section.*?</section>", src, re.S)
    assert len(sections) == 5, (lang, len(sections))
    footer = src[src.index("<footer>"):]
    plans = "".join(f'<div class="card"><h3>{a}</h3><div class="price">{p}</div><p>{d}</p></div>' for a, p, d in t["plans"])
    pricing = f'<section><h2>{t["price"]}</h2><p class="lead">{t["sub"]}</p><div class="grid">{plans}</div><p style="margin-top:24px"><a class="btn" href="{GH}">{t["btn"]}</a></p></section>'
    bodies = [hero] + sections + [pricing]
    out = D / "cs" if lang == "cs" else D
    out.mkdir(exist_ok=True)
    def page(name, body, title):
        menu = "".join(f'<a href="{f}.html"{" aria-current=page" if f == name else ""}>{x}</a>' for f, x in zip(FILES, t["pages"]))
        menu += f'<a href="{up}lite/">{t["lite"]}</a><a href="{up}demo.html?lang={lang}">{t["demo"]}</a><a href="{GH}">GitHub</a>'
        other = ("../", "English", "en") if lang == "cs" else ("cs/", "Česky", "cs")
        logo = f'<a href="index.html"><picture><source srcset="{up}img/logo-white.svg" media="(prefers-color-scheme: dark)"><img src="{up}img/logo.svg" alt="Sousto" width="170" height="34"></picture></a>'
        nav = f'<div class="wrap"><header>{logo}<div class="right"><a class="lang" href="{other[0]}{name + ".html"}" hreflang="{other[2]}">{other[1]}</a><details class="menu"><summary aria-label="Menu">☰</summary><div>{menu}</div></details></div></header></div>'
        (out / f"{name}.html").write_text(f'{head}</head><body>{nav}<main><div class="wrap">{body}</div></main>\n{footer}', encoding="utf-8")
    for name, body, title in zip(FILES, bodies, t["pages"]):
        page(name, body, title)
    subs = SUB
    if lang == "cs":
        cz = re.split(r"(?m)^## ", (R / "tools/site/readme.cs.md").read_text(encoding="utf-8"))[1:]
        subs = dict(zip(SUB, ("## " + NAMES[p.split("\n")[0]] + p[p.index("\n"):] for p in cz)))
    if True:
        for name, text in subs.items():
            text = text.replace("](docs/", "](" + up).replace("](FUNKCE.html)", "](" + up + "FUNKCE.html)").replace('src="docs/', 'src="').replace("](docs/", "](").replace("](LICENSE)", f"]({GH}/blob/main/LICENSE)")
            page(name, '<section><div class="card">' + markdown.markdown(text, extensions=["fenced_code", "tables"]) + "</div></section>", name)
