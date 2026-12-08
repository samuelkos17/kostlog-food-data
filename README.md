# kostlog-food-data

The food database that the Kostlog app downloads to the phone: one SQLite file per country, built
from [Open Food Facts](https://world.openfoodfacts.org)' JSONL dump, plus a small `index-v2.json` that
the app reads before a download. This repo holds only the build script; the files are published as
releases.

## The files

Each release (`data-YYYY-MM-DD`) holds:

- `<cc>.sqlite.gz`, a gzipped SQLite file per country (`de.sqlite.gz`, `at.sqlite.gz`, …; ISO 3166-1
  alpha-2, lower case), for every country that has at least one complete product. A file holds every
  usable product of its country, with no cap: the complete ones ranked by scans, and the incomplete
  ones in a table of their own ("The dump" below says which is which and which country a product
  goes to). A product tagged with several countries is in each of their files.
- `index-v2.json`: the format, the dump's date and, per country, its English and German names, its
  product count (`products`, every product of the file, `incomplete` how many of them are
  incomplete), its file's address, size (`bytes` as downloaded, `installedBytes` once installed on the
  phone) and the MD5 of the file as downloaded:

  ```json
  { "format": 2, "builtAt": "2026-12-04",
    "countries": { "de": { "nameEn": "Germany", "nameDe": "Deutschland", "products": 542138,
      "incomplete": 186994,
      "file": "https://github.com/samuelkos17/kostlog-food-data/releases/download/data-2026-12-04/de.sqlite.gz",
      "bytes": 0, "installedBytes": 0, "md5": "…" } } }
  ```

  Each format is published under a name of its own, so an older app keeps its files: format 1 was
  `index.json`, which is no longer built.
- The release's notes (`RELEASE.md`): the licence, the source, the dump's date and the format.

## The format (version 2)

`PRAGMA user_version = 2`. The statements are in [`foodfiles/schema.sql`](foodfiles/schema.sql):

- `meta (key, value)`: `format` (`2`), `country` (its code), `built_at` (the dump's date,
  `YYYY-MM-DD`), `products` (every product of the file, both tables) and `incomplete` (how many of
  them are in `incomplete`).
- `products`, the complete products: `id` (the rank: 1 is the most scanned, then the shorter name,
  then the barcode), `barcode`, `name` (the product's own name), `name_en` and `name_de` (only where
  they differ from `name`), `brand` (the first of its brands), `basis` (`100g` or `100ml`), `kcal`,
  `protein`, `carbs`, `fat` (per 100 g or 100 ml), `fiber`, `sugar`, `salt` (or null),
  `serving_amount` and `pack_size` (in g or ml, or null) and `scans` (Open Food Facts' count of unique
  scans, 0 when unknown).
- `products_fts`: an FTS5 index over `name`, `name_en`, `name_de` and `brand` of `products`, with the
  trigram tokenizer and `remove_diacritics 1`, so a search finds any part of a name, whatever its
  capitals and accents. It needs SQLite 3.45 or later. The file travels with this index empty, which
  makes it the smallest download: the phone inflates the file and builds the index with
  `INSERT INTO products_fts(products_fts) VALUES('rebuild')` (`install` in
  [`foodfiles/write.py`](foodfiles/write.py) does the same).
- `incomplete`, the incomplete products, for the scanner alone and outside the search index: keyed by
  `barcode` (`WITHOUT ROWID`), with the columns of `products` but `id` and `scans`, and `kcal`,
  `protein`, `carbs` and `fat` null where the product doesn't have them. A barcode is in one of the
  two tables, never in both.

A name sent in capitals ("HAFERFLOCKEN") is stored title-cased ("Haferflocken"). Names and brands are
stored as they show: without invisible characters (zero-width spaces, soft hyphens, direction marks,
control characters, and a lone half of an emoji, which the dump can hold) and with every run of
spaces, tabs and line breaks made one space, so the search finds them as typed.

## The dump

The build reads Open Food Facts' **JSONL dump**,
`https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz`, one product a line
(13,860,190,203 bytes gzipped, about 87 GB unpacked, 4,947,846 products, on 4 Dec 2026). It is
**streamed and never stored**: `curl` sends it through `gzip -dc` into the build, which reads it once,
line by line, from stdin. Only the build's staging file (every mapped product, one row per barcode,
about 2.2 GB for the whole dump, deleted at the end) and the output touch the disk.

The nutrients follow the rule of Open Food Facts' own Parquet converter (openfoodfacts-exports): for a
product before schema 1003 its legacy `nutriments` (`energy-kcal_100g`, `proteins_100g`, …); from
schema 1003 its `nutrition.aggregated_set`, only when that set is per 100 g or 100 ml as sold, each
nutrient's `value`; otherwise none.

A product with a barcode of 8 to 14 digits and a name is **usable**:

- **complete** when it has kcal, protein, carbs and fat per 100 g or 100 ml: it goes into `products`;
- **incomplete** when it lacks any of the four: it goes into `incomplete`, with what it has.

A product without such a barcode or without any name is in no file. When the dump holds one barcode
twice, the complete row wins, then the more scanned one, whatever order the lines come in.

A usable product goes into the file of every country it is tagged with. A complete product with a
13-digit barcode also goes into the file of the country its GS1 prefix names, tagged there or not
(a country's own prefixes, [`foodfiles/prefixes.py`](foodfiles/prefixes.py), from GS1's list of
4 Dec 2026). A prefix names where the company got its number, not where a product is sold, so it only
adds products: the shared ranges (000–019, 030–039 and 060–139 of the United States and Canada,
540–549 of Belgium and Luxembourg), in-store codes, coupons, books and periodicals and unassigned
prefixes add nothing, and an incomplete product goes by its tags alone. A prefix country the
countries taxonomy has no entry for gets no product by prefix; the build names those countries on
stderr.

There is **no cap**: a file holds every usable product of its country, ranked by scans.

The build **refuses a dump that looks cut**: a line that is no JSON object (a stream cut in the middle
of a product), a gzipped file that ends early, fewer than 4,000,000 products (`--min-products`), or no
product with a `last_modified_t`. It then prints why on stderr, exits non-zero and writes nothing: no
index, no country file, and its staging file deleted. A stream cut exactly between two lines with more
products than that is caught by the shell's `pipefail`: `curl` or `gzip` fails, and so does the
command.

The dump's date in the files is the day of the newest change among its products
(`max(last_modified_t)`, UTC): the date of the data, which can be older than the file's upload.

Country codes and their English and German names come from Open Food Facts' countries taxonomy
(`https://static.openfoodfacts.org/data/taxonomies/countries.json`), fetched at build time; a tag
without a two-letter code there (`en:world`, `en:european-union`, a tag in another language) is in no
file. The taxonomy's code for the United Kingdom, `UK`, is written as ISO's `gb`, which is what a
phone's region reports. A country without a German name in the taxonomy takes its English one.

## Building

Python 3.12 or later (built and tested with 3.15.2 on macOS; the workflow uses 3.13). The build needs
nothing beyond the standard library; pytest runs the tests.

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest

set -o pipefail
# One country:
curl -fsSL https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz | gzip -dc \
  | .venv/bin/python -I -m foodfiles.build --dump - --out out --base-url http://127.0.0.1:8090 --countries de
# Every country:
curl -fsSL https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz | gzip -dc \
  | .venv/bin/python -I -m foodfiles.build --dump - --out out --base-url http://127.0.0.1:8090
```

`--dump -` reads the dump's unpacked lines from stdin; `--dump <path>` reads them from a file, gzipped
when its name ends in `.gz` (such as the reduced copy `tools/make_slice.py --keep` writes, every
product with only the fields the build reads). `--base-url` is where the files will be served from (the
index's `file` addresses); `--countries` writes only those countries' files, each the same, byte for
byte, as in a build of every country, since the whole dump is read either way; `--min-products` is the
fewest products a dump may hold (4,000,000); `--taxonomy` reads the countries taxonomy from a file or
another address. The build prints one line per country (products, of them incomplete, bytes to
download, bytes installed) and the total.

The tests run on `tests/fixtures/slice.jsonl`, 315 real products of the dump of 4 Dec 2026 cut by
`tools/make_slice.py`, and a copy of the taxonomy's needed part (`tests/fixtures/countries.json`).

The workflow (`.github/workflows/build.yml`) runs on the 2nd of each month and on a manual run: it
streams the dump into the build of every country under `set -o pipefail`, with no `--retry` on `curl`
(a retry would send the stream's start into the same pipe a second time); a failed build is tried
again from an emptied `out`, three times at most. It then publishes a release `data-<date>` with every
country's file and `index-v2.json`, with `RELEASE.md` as its notes, and deletes all but the newest
three releases. The release stays a draft until every file is up, and the files go up one at a time
with a pause, each tried up to five times: all of them at once broke GitHub's secondary rate limit.

## Licence

The data in the releases is from Open Food Facts and is under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
© Open Food Facts contributors. A database made from it is offered under the same licence.

The build script in this repo is under the MIT licence ([`LICENSE`](LICENSE)).
