# kostlog-food-data

The food database that the Kostlog app downloads to the phone: one SQLite file per country, built
from [Open Food Facts](https://world.openfoodfacts.org)' export, plus a small `index.json` that the app
reads before a download. This repo holds only the build script; the files are published as releases.

## The files

Each release (`data-YYYY-MM-DD`) holds:

- `<cc>.sqlite.gz`, a gzipped SQLite file per country (`de.sqlite.gz`, `at.sqlite.gz`, …; ISO 3166-1
  alpha-2, lower case), for every country that has at least one usable product. A product is usable when it has a barcode of 8
  to 14 digits, a name, and kcal, protein, carbs and fat per 100 g or 100 ml. A product tagged with
  several countries is in each of their files. A file holds at most 300,000 products, the most
  scanned first.
- `index.json`: the format, the export's date and, per country, its English and German names, its
  product count, its file's address, size (`bytes` as downloaded, `installedBytes` once installed on
  the phone) and the MD5 of the file as downloaded:

  ```json
  { "format": 1, "builtAt": "2026-11-28",
    "countries": { "de": { "nameEn": "Germany", "nameDe": "Deutschland", "products": 257000,
      "file": "https://github.com/samuelkos17/kostlog-food-data/releases/download/data-2026-12-02/de.sqlite.gz",
      "bytes": 0, "installedBytes": 0, "md5": "…" } } }
  ```

  A later format is published under a new name (`index-v2.json`), so an older app keeps its files.
- The release's notes (`RELEASE.md`): the licence, the source and the export's date.

## The format (version 1)

`PRAGMA user_version = 1`. The statements are in [`foodfiles/schema.sql`](foodfiles/schema.sql):

- `meta (key, value)`: `format` (`1`), `country` (its code), `built_at` (the export's date,
  `YYYY-MM-DD`), `products` (the row count).
- `products`: `id` (the rank: 1 is the most scanned, then the shorter name, then the barcode),
  `barcode`, `name` (the product's own name), `name_en` and `name_de` (only where they differ from
  `name`), `brand` (the first of its brands), `basis` (`100g` or `100ml`), `kcal`, `protein`, `carbs`,
  `fat` (per 100 g or 100 ml), `fiber`, `sugar`, `salt` (or null), `serving_amount` and `pack_size`
  (in g or ml, or null) and `scans` (Open Food Facts' count of unique scans, 0 when unknown).
- `products_fts`: an FTS5 index over `name`, `name_en`, `name_de` and `brand`, with the trigram
  tokenizer and `remove_diacritics 1`, so a search finds any part of a name, whatever its capitals
  and accents. It needs SQLite 3.45 or later. The file travels with this index empty, which makes it
  the smallest download: the phone inflates the file and builds the index with
  `INSERT INTO products_fts(products_fts) VALUES('rebuild')` (`install` in
  [`foodfiles/write.py`](foodfiles/write.py) does the same).

A name sent in capitals ("HAFERFLOCKEN") is stored title-cased ("Haferflocken"). Names and brands are
stored as they show: without invisible characters (zero-width spaces, soft hyphens, direction marks,
control characters) and with every run of spaces, tabs and line breaks made one space, so the search
finds them as typed.

## The export

The build reads Open Food Facts' **Parquet export**,
`https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet`
(7,716,177,869 bytes, 7.2 GiB, on 28 Nov 2026: the revision published at 09:01 UTC that day, which
holds 4,807,583 products changed up to 23 Nov 2026). It was taken because it is the smallest export
that carries every field the files need, and DuckDB reads only the columns it uses:

| Export (28 Nov 2026) | Size | Has every field? |
| --- | --- | --- |
| Parquet, `food.parquet` (Hugging Face) | 7.2 GiB | yes |
| JSONL, `openfoodfacts-products.jsonl.gz` | 12.9 GiB | yes (whole products) |
| CSV, `en.openfoodfacts.org.products.csv.gz` | 1.4 GiB | no: no `product_name_en` / `_de`, no `product_quantity_unit` |

The export's date in the files is the day of the newest change among its products
(`max(last_modified_t)`, UTC): the date of the data, which can be days older than the file's upload
(the file uploaded on 28 Nov 2026 held data of 23 Nov).

Country codes and their English and German names come from Open Food Facts' countries taxonomy
(`https://static.openfoodfacts.org/data/taxonomies/countries.json`), fetched at build time; a tag
without a two-letter code there (`en:world`, `en:european-union`, a tag in another language) is in no
file. The taxonomy's code for the United Kingdom, `UK`, is written as ISO's `gb`, which is what a
phone's region reports. A country without a German name in the taxonomy takes its English one.

## Building

Python 3.12 or later (built and tested with 3.15.2 on macOS; the workflow uses 3.13).

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest
.venv/bin/python -m foodfiles.build --export export/food.parquet --out out \
  --base-url http://127.0.0.1:8090 [--countries de,at] [--limit 300000]
```

`--export` takes a path or a URL; `--base-url` is where the files will be served from (the index's
`file` addresses); `--countries` builds only those countries; `--limit` caps each file (300,000);
`--taxonomy` reads the countries taxonomy from a file or another address. The tests run on
`tests/fixtures/slice.parquet`, about 300 real products cut from the export by
`tools/make_slice.py`, and a copy of the taxonomy's needed part.

The workflow (`.github/workflows/build.yml`) runs on the 2nd of each month and on a manual run: it
builds every country, publishes a release `data-<date>` with every file and `index.json`, with
`RELEASE.md` as its notes, and deletes all but the newest three releases.

## Licence

The data in the releases is from Open Food Facts and is under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
© Open Food Facts contributors. A database made from it is offered under the same licence.

The build script in this repo is under the MIT licence ([`LICENSE`](LICENSE)).
