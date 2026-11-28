"""Cut tests/fixtures/slice.parquet from the real export, and the part of the countries taxonomy it needs.

    python tools/make_slice.py --export export/food.parquet

About 300 real products, in the export's own columns and types (only the columns the build reads, and of
the nutrients only the seven it maps): the most scanned of Germany, Austria, France and the United States,
and one of each case the tests need. Every pick is by scans, then code, so a cut from the same export is
the same slice.
"""

import argparse
import json
import urllib.request
from pathlib import Path

import duckdb

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
TAXONOMY_URL = "https://static.openfoodfacts.org/data/taxonomies/countries.json"
NUTRIENTS = ["energy-kcal", "proteins", "carbohydrates", "fat", "fiber", "sugars", "salt"]


def name_in(lang):
    return f"list_filter(product_name, lambda x: x.lang = '{lang}')[1].text"


def nutrient(name):
    return f"list_filter(nutriments, lambda x: x.name = '{name}')[1].\"100g\""


DE = "list_contains(countries_tags, 'en:germany')"
USABLE = " AND ".join(f"{nutrient(n)} IS NOT NULL" for n in ["energy-kcal", "proteins", "carbohydrates", "fat"])
ORDER = "ORDER BY unique_scans_n DESC NULLS LAST, code"

# (what it is, how many, the condition)
PICKS = [
    ("Germany's most scanned", 120, DE),
    ("Austria's most scanned", 50, "list_contains(countries_tags, 'en:austria')"),
    ("France's most scanned", 50, "list_contains(countries_tags, 'en:france')"),
    ("the United States' most scanned", 50, "list_contains(countries_tags, 'en:united-states')"),
    ("tagged Germany and Austria", 3, f"{DE} AND list_contains(countries_tags, 'en:austria') AND {USABLE}"),
    ("a drink (ml)", 3, f"{DE} AND product_quantity_unit = 'ml' AND {USABLE}"),
    ("without carbs", 2, f"{DE} AND {nutrient('carbohydrates')} IS NULL AND {nutrient('energy-kcal')} IS NOT NULL"
     f" AND {nutrient('proteins')} IS NOT NULL AND {nutrient('fat')} IS NOT NULL"),
    # The export's few 7-digit codes have no nutrients; a usable one is made below.
    ("a 7-digit code", 1, "length(code) = 7"),
    ("a code over 14 digits", 1, f"length(code) > 14 AND regexp_full_match(code, '[0-9]+') AND {USABLE}"),
    ("a name in capitals", 3, f"{DE} AND {name_in('main')} = upper({name_in('main')})"
     f" AND {name_in('main')} <> lower({name_in('main')}) AND {USABLE}"),
    ("different English and German names", 3, f"{DE} AND {name_in('en')} IS NOT NULL AND {name_in('de')} IS NOT NULL"
     f" AND lower({name_in('en')}) <> lower({name_in('de')}) AND {USABLE}"),
    ("no scan count", 3, f"{DE} AND unique_scans_n IS NULL AND {USABLE}"),
    ("no product_name, a localised name", 2, f"{DE} AND {name_in('main')} IS NULL AND {name_in('en')} IS NOT NULL"
     f" AND {USABLE}"),
    ("only a tag the taxonomy has no code for", 2, "len(countries_tags) = 1 AND countries_tags[1] NOT LIKE 'en:%'"
     f" AND {USABLE}"),
    ("a usable product with no country", 1, f"len(countries_tags) = 0 AND {USABLE}"),
    # What the real export broke (Step 5): names and a brand with doubled spaces, a line break, a tab, a no-break
    # space, a soft hyphen, a zero-width space, direction marks and a stray control character.
    ("names the build cleans", 9, "code IN ('4056489150527', '4016249153786', '3284230006408', '4000400008602', "
     "'4056489441007', '4260703371982', '4002221025035', '42177814', '4020500922080')"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", required=True)
    parser.add_argument("--taxonomy", default=TAXONOMY_URL)
    args = parser.parse_args()

    con = duckdb.connect()
    nutrients = ", ".join(f"'{n}'" for n in NUTRIENTS)
    con.execute(
        "CREATE VIEW export AS SELECT code, product_name, brands, "
        f"list_filter(nutriments, lambda x: x.name IN ({nutrients})) AS nutriments, product_quantity, "
        "product_quantity_unit, quantity, serving_quantity, countries_tags, unique_scans_n, last_modified_t "
        f"FROM read_parquet('{args.export}')"
    )
    con.execute("CREATE TABLE slice AS SELECT * FROM export LIMIT 0")
    for what, count, condition in PICKS:
        pick = f"FROM export WHERE ({condition}) AND code NOT IN (SELECT code FROM slice) {ORDER} LIMIT {count}"
        codes = [c for (c,) in con.execute(f"SELECT code {pick}").fetchall()]
        con.execute(f"INSERT INTO slice SELECT * {pick}")
        print(f"{what}: {', '.join(codes) or 'none'}", flush=True)

    # Not a real product: a usable one of Germany with its code cut to its last 7 digits, since no product
    # with a 7-digit code in the export has nutrients.
    cut = f"FROM export WHERE {DE} AND {USABLE} AND code NOT IN (SELECT code FROM slice) {ORDER} LIMIT 1"
    (source,) = con.execute(f"SELECT code {cut}").fetchone()
    con.execute(f"INSERT INTO slice SELECT * REPLACE (right(code, 7) AS code) {cut}")
    print(f"a usable product with a 7-digit code: {source[-7:]}, cut from {source}")

    # The same code twice: both rows usable, with different scan counts.
    twice = con.execute(
        f"SELECT code FROM export WHERE {USABLE} GROUP BY code "
        "HAVING count(*) > 1 AND count(DISTINCT coalesce(unique_scans_n, 0)) > 1 "
        "ORDER BY max(unique_scans_n) DESC NULLS LAST, code LIMIT 1"
    ).fetchone()
    if twice:
        con.execute("DELETE FROM slice WHERE code = ?", [twice[0]])
        con.execute("INSERT INTO slice SELECT * FROM export WHERE code = ?", [twice[0]])
    print(f"the same code twice: {twice[0] if twice else 'none'}")

    FIXTURES.mkdir(parents=True, exist_ok=True)
    slice_path = FIXTURES / "slice.parquet"
    con.execute(f"COPY (SELECT * FROM slice ORDER BY code) TO '{slice_path}' (FORMAT parquet, COMPRESSION zstd)")
    print(f"{con.execute('SELECT count(*) FROM slice').fetchone()[0]} products -> {slice_path}")

    # The countries taxonomy, cut to the tags the slice uses and the fields the build reads.
    tags = {t for (t,) in con.execute("SELECT DISTINCT unnest(countries_tags) FROM slice").fetchall()}
    with urllib.request.urlopen(urllib.request.Request(args.taxonomy, headers={"User-Agent": "kostlog-food-data"})) as res:
        taxonomy = json.load(res)
    needed = {
        tag: {key: taxonomy[tag][key] for key in ("name", "country_code_2") if key in taxonomy[tag]}
        for tag in sorted(tags)
        if tag in taxonomy
    }
    for entry in needed.values():
        entry["name"] = {lang: entry["name"][lang] for lang in ("en", "de") if lang in entry.get("name", {})}
    (FIXTURES / "countries.json").write_text(json.dumps(needed, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(needed)} taxonomy entries -> {FIXTURES / 'countries.json'}")


if __name__ == "__main__":
    main()
