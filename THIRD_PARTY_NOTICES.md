# Third-party notices

Sousto's own source code is MIT licensed (see `LICENSE`). It uses the following
third-party software, data and ideas.

## Data sources

| Source | Used for | License |
|---|---|---|
| [USDA FoodData Central](https://fdc.nal.usda.gov) (Foundation, SR Legacy) | Nutrients per 100 g for generic foods; used to verify AI estimates | CC0 1.0 (public domain) |
| [Open Food Facts](https://openfoodfacts.org) | Products from barcodes and search | Database: ODbL 1.0. Contents: DbCL 1.0. Product images: CC BY-SA 3.0 |

Product names, nutrients and thumbnails that come from Open Food Facts are
credited in the app (result note and Profile > About).

## Method

- Resting energy expenditure: Mifflin MD, St Jeor ST, et al. "A new predictive
  equation for resting energy expenditure in healthy individuals."
  *Am J Clin Nutr* 1990;51(2):241-247. Daily targets derived from it are
  estimates, not medical advice.
- Under 18: the Schofield equations as published by FAO/WHO/UNU (1985); weight loss is
  switched off for this age group.

## Icons

| Project | License |
|---|---|
| [Lucide](https://lucide.dev) | ISC (portions derived from Feather: MIT) |
| [Feather](https://feathericons.com) | MIT |

## Python dependencies (`requirements.txt`)

| Package | License |
|---|---|
| FastAPI | MIT |
| uvicorn | BSD-3-Clause |
| openai (Python SDK) | Apache-2.0 |
| python-dotenv | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| Pillow | MIT-CMU (HPND) |
| cryptography | Apache-2.0 or BSD-3-Clause |

These packages have their own dependencies; run `pip-licenses` in your virtual
environment for the complete list.

## Optional

- [ZXing-js](https://github.com/zxing-js/library) (Apache-2.0). Not bundled. If you
  want barcode scanning in browsers without `BarcodeDetector`, download
  `zxing.min.js` yourself and place it in `static/`.

## Not included

No web fonts or other third-party assets are bundled; the app uses the system
font stack.
