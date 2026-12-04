"""Reading Open Food Facts' JSONL dump (openfoodfacts-products.jsonl.gz, one product a line) into products
shaped as the API sends one, which `map_product` reads.

The nutrients follow the rule of Open Food Facts' Parquet converter (openfoodfacts-exports): before schema
1003 a product's legacy `nutriments`; from 1003 its `nutrition.aggregated_set`, only when that set is per
100 g or 100 ml as sold, each nutrient's `value`; otherwise none.
"""

import dataclasses
import datetime
import json
import math

# The dump's nutrient names (as the aggregated set writes them) -> the API's keys, which the mapping reads.
NUTRIENTS = {
    "energy-kcal": "energy-kcal_100g",
    "proteins": "proteins_100g",
    "carbohydrates": "carbohydrates_100g",
    "fat": "fat_100g",
    "fiber": "fiber_100g",
    "sugars": "sugars_100g",
    "salt": "salt_100g",
}
# A product's other keys, as the mapping reads them, and its countries.
KEYS = [
    "code", "product_name", "product_name_en", "product_name_de", "brands", "product_quantity",
    "product_quantity_unit", "quantity", "serving_quantity", "countries_tags", "unique_scans_n",
]


class DumpError(ValueError):
    """A line of the dump that is no JSON object."""


@dataclasses.dataclass
class DumpStats:
    products: int = 0
    newest: int | None = None


def _schema(product):
    v = product.get("schema_version")
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return None


def nutriments(product):
    """The seven nutrients the build maps, under the API's keys (`fat_100g` ...), by the converter's rule;
    None for one the product doesn't have."""
    schema = _schema(product)
    if schema is None or schema < 1003:
        legacy = product.get("nutriments")
        legacy = legacy if isinstance(legacy, dict) else {}
        return {key: legacy.get(key) for key in NUTRIENTS.values()}
    nutrition = product.get("nutrition")
    agg = nutrition.get("aggregated_set") if isinstance(nutrition, dict) else None
    if not isinstance(agg, dict) or agg.get("per") not in ("100g", "100ml") or agg.get("preparation") != "as_sold":
        return {key: None for key in NUTRIENTS.values()}
    nutrients = agg.get("nutrients")
    nutrients = nutrients if isinstance(nutrients, dict) else {}
    out = {}
    for name, key in NUTRIENTS.items():
        entry = nutrients.get(name)
        out[key] = entry.get("value") if isinstance(entry, dict) else None
    return out


def product(raw):
    """One parsed line of the dump -> the product `map_product` reads, with its `countries_tags`."""
    p = {key: raw.get(key) for key in KEYS}
    if isinstance(p["code"], int) and not isinstance(p["code"], bool):
        p["code"] = str(p["code"])
    p["nutriments"] = nutriments(raw)
    return p


def _time(v):
    """A timestamp in whole seconds: the dump writes some with a fraction, or as text."""
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        try:
            v = float(v)
        except ValueError:
            return None
    if isinstance(v, (int, float)) and math.isfinite(v):
        return int(v)
    return None


def read_objects(lines, stats=None):
    """Each line of the dump (bytes or text) as its parsed object. An empty line is skipped; a line that is
    no JSON object raises DumpError naming its line (1 is the first). `stats` counts the products and keeps
    the newest `last_modified_t`."""
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except ValueError as e:
            raise DumpError(f"line {number} of the dump is no JSON: {e}") from None
        if not isinstance(raw, dict):
            raise DumpError(f"line {number} of the dump is no JSON object")
        if stats is not None:
            stats.products += 1
            t = _time(raw.get("last_modified_t"))
            if t is not None and (stats.newest is None or t > stats.newest):
                stats.newest = t
        yield raw


def read_products(lines, stats=None):
    """Every product of the dump's lines (any iterable of bytes or text), as `product` gives it."""
    for raw in read_objects(lines, stats):
        yield product(raw)


def dump_date(stats):
    """The dump's date: the day (UTC) of the newest change among its products."""
    return datetime.datetime.fromtimestamp(stats.newest, datetime.UTC).strftime("%Y-%m-%d")


def reduced(raw):
    """A product of the dump with only the fields the build reads, which reads as the whole one: a line of
    the slice and of the reduced copy that `tools/make_slice.py --keep` writes."""
    out = {key: raw[key] for key in [*KEYS, "last_modified_t", "schema_version"] if key in raw}
    legacy = raw.get("nutriments")
    if isinstance(legacy, dict):
        out["nutriments"] = {key: legacy[key] for key in NUTRIENTS.values() if key in legacy}
    nutrition = raw.get("nutrition")
    agg = nutrition.get("aggregated_set") if isinstance(nutrition, dict) else None
    if isinstance(agg, dict):
        small = {key: agg[key] for key in ("per", "preparation") if key in agg}
        nutrients = agg.get("nutrients")
        if isinstance(nutrients, dict):
            small["nutrients"] = {
                name: {"value": nutrients[name]["value"]}
                for name in NUTRIENTS
                if isinstance(nutrients.get(name), dict) and "value" in nutrients[name]
            }
        out["nutrition"] = {"aggregated_set": small}
    return out
