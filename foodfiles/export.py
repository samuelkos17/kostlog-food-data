"""Reading Open Food Facts' Parquet export, and the usable-product filter."""

import datetime

import duckdb

from foodfiles.mapping import map_product
from foodfiles.write import rank_key

# The export's nutrient names -> the API's keys, which the mapping reads.
NUTRIENTS = {
    "energy-kcal": "energy-kcal_100g",
    "proteins": "proteins_100g",
    "carbohydrates": "carbohydrates_100g",
    "fat": "fat_100g",
    "fiber": "fiber_100g",
    "sugars": "sugars_100g",
    "salt": "salt_100g",
}
FIELDS = [
    "code", "product_name", "product_name_en", "product_name_de", "brands", *NUTRIENTS.values(),
    "product_quantity", "product_quantity_unit", "quantity", "serving_quantity", "countries_tags", "unique_scans_n",
]


def _name(lang):
    return f"list_filter(product_name, lambda x: x.lang = '{lang}')[1].text"


def _nutrient(name):
    # The export stores nutrients as 32-bit floats (0.35 as 0.3499999940395355); DuckDB writes the
    # shortest text that reads back as the same float ("0.35"), and the mapping reads text as a number.
    return f"CAST(list_filter(nutriments, lambda x: x.name = '{name}')[1].\"100g\" AS VARCHAR)"


SELECT = ", ".join(
    [
        "code",
        _name("main"),
        _name("en"),
        _name("de"),
        "brands",
        *(_nutrient(n) for n in NUTRIENTS),
        "product_quantity",
        "product_quantity_unit",
        "quantity",
        "serving_quantity",
        "countries_tags",
        "unique_scans_n",
    ]
)


def read_products(export, tags=None):
    """Every product of the export (a path or a URL) as the API sends one, with its `countries_tags`.
    With `tags`, only the products tagged with one of them, and every other row of their codes, so the
    rows that compete for a code are the same as in a build of every country."""
    sql = f"SELECT {SELECT} FROM read_parquet($export)"
    params = {"export": export}
    if tags is not None:
        sql += " WHERE code IN (SELECT code FROM read_parquet($export) WHERE list_has_any(countries_tags, $tags))"
        params["tags"] = list(tags)
    cursor = duckdb.connect().execute(sql, params)
    while batch := cursor.fetchmany(50_000):
        for values in batch:
            p = dict(zip(FIELDS, values))
            p["nutriments"] = {key: p.pop(key) for key in NUTRIENTS.values()}
            yield p


def export_date(export):
    """The export's date: the day (UTC) of the newest change among its products."""
    (newest,) = duckdb.connect().execute("SELECT max(last_modified_t) FROM read_parquet(?)", [export]).fetchone()
    return datetime.datetime.fromtimestamp(newest, datetime.UTC).strftime("%Y-%m-%d")


def _order(row):
    # The rank decides between two rows of one code; the rest only makes the choice the same every time.
    return rank_key(row), repr(sorted(row.items()))


def usable_by_country(products, countries):
    """Country code -> the usable rows tagged with it. `countries` maps a tag to its country
    (`countries_by_tag`); a tag it doesn't hold puts a product in no file. Of two usable rows with one
    barcode, the more scanned stays."""
    best = {}
    for p in products:
        row = map_product(p)
        if row is None or not row["complete"]:
            continue
        current = best.get(row["barcode"])
        if current is None or _order(row) < _order(current[0]):
            best[row["barcode"]] = (row, p.get("countries_tags") or [])
    out = {}
    for row, tags in best.values():
        for code in {countries[t]["code"] for t in tags if t in countries}:
            out.setdefault(code, []).append(row)
    return out
