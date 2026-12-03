# Překlady

[English](TRANSLATING.md)

Rozhraní je v češtině, angličtině, slovenštině, němčině a polštině. Zdrojová je čeština: české texty jsou přímo
v `static/index.html` a `main.py`. Ostatní jazyky jsou překladové balíčky.

## Jak balíček funguje

`static/i18n/<kód>.json` má tři části:

- `dict`: přesný český text jako klíč, překlad jako hodnota. Sem patří většina textů.
- `rx`: seznam `[regulární výraz, příznaky, náhrada]` pro texty s čísly nebo jmény, například
  `["^cíl (\\d+) kcal$", "", "goal $1 kcal"]`. `$1`, `$2` jsou zachycené skupiny. Platí první pravidlo, které sedí.
- `plural`: slova, která se mění podle čísla, s tvary `one`, `few`, `many`, `other`
  (čtyři tvary viz `pl.json`, dva tvary `en.json`).

Text stránky se překládá v prohlížeči. Názvy produktů a zdrojů dat nemají v balíčku položku, takže zůstanou, jak jsou;
v HTML je označ `translate="no"`, aby je `tools/i18n_check.py` a automatický překlad prohlížeče nechaly být.

## Ověření, že nic nechybí

```bash
python tools/i18n_check.py
```

Vypíše české texty v HTML a v hláškách serveru, které nemají překlad, a klíče, které se mezi balíčky liší.
Spusť po každém přidání nebo změně textu. Návratový kód je 1, když něco chybí.

## Úprava překladu

Uprav hodnotu v `dict` (nebo `rx`) balíčku. Změníš-li český zdrojový text v kódu, změň stejný klíč ve všech čtyřech
balíčcích, jinak zůstane text česky. Zkoušej dlouhé jazyky (němčinu) na úzké obrazovce: texty se musí zalamovat
a nikdy nevylézt z obrazovky.

## Přidání jazyka

1. Zkopíruj `en.json` na `<kód>.json` a přelož hodnoty (ne klíče). `"lang"` nastav na kód.
2. V `main.py` přidej kód do `LANG_NAMES` (název se používá v zadání pro AI, aby pojmenovala jídla v tom jazyce).
3. V `static/index.html` přidej kód do `LANGS` a `LNAME`. V `static/gate.html` přidej řádek do `D` a tlačítko do
   řádku s jazyky.
4. Spusť `python tools/i18n_check.py` a projdi celou aplikaci.

Překlady vznikly s pomocí stroje. Než se na ně spolehneš, měl by je přečíst rodilý mluvčí; opravy jsou vítané.
