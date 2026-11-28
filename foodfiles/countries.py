"""Open Food Facts' country tags ("en:germany") -> ISO 3166-1 alpha-2 codes and English and German names,
from Open Food Facts' own countries taxonomy, fetched at build time."""

import json
import re
import urllib.request

TAXONOMY_URL = "https://static.openfoodfacts.org/data/taxonomies/countries.json"
ALPHA_2 = re.compile(r"[A-Z]{2}")
# The taxonomy's codes that aren't ISO 3166-1's, which is what a phone's region reports.
ISO = {"UK": "GB"}


def load_taxonomy(source):
    """The taxonomy from a URL or a file."""
    if source.startswith(("http://", "https://")):
        request = urllib.request.Request(source, headers={"User-Agent": "kostlog-food-data"})
        with urllib.request.urlopen(request, timeout=60) as res:
            return json.load(res)
    with open(source, encoding="utf-8") as f:
        return json.load(f)


def countries_by_tag(taxonomy):
    """Every tag with a two-letter code (not "world", the European Union or most former countries). A country
    without a German name in the taxonomy takes its English one."""
    out = {}
    for tag, entry in taxonomy.items():
        code = (entry.get("country_code_2") or {}).get("en", "")
        names = entry.get("name") or {}
        if ALPHA_2.fullmatch(code) and names.get("en"):
            out[tag] = {"code": ISO.get(code, code).lower(), "nameEn": names["en"], "nameDe": names.get("de") or names["en"]}
    return out
