# Translations

[Česky](TRANSLATING.cs.md)

The interface is available in Czech, English, Slovak, German and Polish. Czech is the source language: the
Czech texts are written directly in `static/index.html` and `main.py`. The other languages are translation packs.

## How a pack works

`static/i18n/<code>.json` has three parts:

- `dict`: the exact Czech text as the key, the translation as the value. Most texts live here.
- `rx`: a list of `[regular expression, flags, replacement]` for texts that contain numbers or names, for example
  `["^cíl (\\d+) kcal$", "", "goal $1 kcal"]`. `$1`, `$2` are the captured groups. The first rule that matches wins.
- `plural`: words that change with a number, with the forms `one`, `few`, `many`, `other`
  (see `pl.json` for four forms and `en.json` for two).

The text of the page is translated in the browser. Names of products and data sources have no entry in the pack, so they
stay as written; mark them with `translate="no"` in the HTML so that `tools/i18n_check.py` and the browser's own
auto-translate leave them alone.

## Check that nothing is missing

```bash
python tools/i18n_check.py
```

It lists Czech texts in the HTML and in the server messages that have no translation, and keys that differ
between the packs. Run it after you add or change any text. The exit code is 1 when something is missing.

## Change a translation

Edit the value in `dict` (or `rx`) of the pack. If you change a Czech source text in the code, change the same key in
all four packs, otherwise the text stays Czech. Test with long languages (German) on a narrow screen: texts must
wrap and never run out of the screen.

## Add a language

1. Copy `en.json` to `<code>.json` and translate the values (not the keys). Set `"lang"` to the code.
2. In `main.py` add the code to `LANG_NAMES` (the name is used for the AI prompt, so foods are named in that language).
3. In `static/index.html` add the code to `LANGS` and `LNAME`. In `static/gate.html` add a line to `D` and a button to
   the language row.
4. Run `python tools/i18n_check.py` and look through the whole app.

Translations were produced with the help of a machine. A native speaker should read them before you rely on them;
corrections are welcome.
