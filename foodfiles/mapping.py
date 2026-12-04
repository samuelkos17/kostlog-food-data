"""One export product -> one row of a country file, or None when it has no name or no valid barcode.

A port of the app's `mapOffProduct`, `mapOffPackSize` (src/food-data/off-client.ts) and
`titleCaseIfShouting` (src/food-data/names.ts), with three differences: a product without all four of
kcal, protein, carbs and fat is a row marked `complete` False with None for what it lacks (the app
dropped one without kcal or protein and made missing carbs and fat 0), its barcode must be 8 to 14
digits, and its names and brand lose invisible characters and doubled spaces (the real export has them,
and they break the substring search). The
product is a dict shaped as Open Food Facts' API sends one (`product_name_en`, `nutriments["fat_100g"]`,
...); `export.py` makes it.
"""

import math
import re
import unicodedata

BARCODE_RE = re.compile(r"[0-9]{8,14}")
# Free-text quantity such as "500 g" or "1,5 l"; anything else ("6 x 330 ml", "3 pieces") is no single size.
# As JavaScript reads it: \s takes any Unicode space, and \b is the ASCII word boundary.
QUANTITY_RE = re.compile(r"\s*([0-9]+(?:[.,][0-9]+)?)\s*(g|kg|ml|l)(?![A-Za-z0-9_])", re.IGNORECASE)


def _num(v):
    """A finite number, or None. Open Food Facts sometimes sends numbers as strings."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else None
    if isinstance(v, str) and v.strip() != "" and "_" not in v:
        try:
            n = float(v)
        except ValueError:
            return None
        return n if math.isfinite(n) else None
    return None


def _text(v):
    return v.strip() if isinstance(v, str) and v.strip() != "" else None


# Characters that show nothing and break the substring search ("Sliced \u200bBrioche" isn't found by "sliced
# brioche"): control characters that aren't spaces, the soft hyphen, the zero-width space, the left-to-right and
# right-to-left marks, the direction embeddings and overrides (U+202A to U+202E), the word joiner, the direction
# isolates (U+2066 to U+2069) and the byte order mark. Zero-width joiners stay: some scripts spell with them.
INVISIBLE = re.compile("[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")
SPACES = re.compile(r"\s+")


def _clean(v):
    """Text as shown: without invisible characters, every run of spaces, tabs and line breaks one space."""
    return _text(SPACES.sub(" ", INVISIBLE.sub("", v))) if isinstance(v, str) else None


def _is_letter(ch):
    return unicodedata.category(ch).startswith("L")


def title_case_if_shouting(name):
    """A name in capitals ("FLOCONS D'AVOINE") is title-cased word by word (words split on spaces and
    hyphens): "Flocons D'avoine". Any other name is unchanged."""
    # ß has no everyday capital, so a German name in capitals still contains it ("WEIßE BOHNEN").
    if not any(_is_letter(ch) for ch in name) or any(
        unicodedata.category(ch) == "Ll" for ch in name.replace("ß", "")
    ):
        return name

    def word(w):
        lower = w.lower()
        first = next((i for i, ch in enumerate(lower) if _is_letter(ch)), -1)
        return lower if first < 0 else lower[:first] + lower[first].upper() + lower[first + 1 :]

    return "".join(word(w) for w in re.split(r"([\s-]+)", name))


def _name(v):
    t = _clean(v)
    return None if t is None else title_case_if_shouting(t)


def map_pack_size(p):
    """The pack size in base units (g or ml): product_quantity, else the free-text quantity; None when
    missing, unparseable or not above zero."""
    size = _num(p.get("product_quantity"))
    if size is not None and size > 0:
        return size
    quantity = p.get("quantity")
    match = QUANTITY_RE.match(quantity) if isinstance(quantity, str) else None
    if not match:
        return None
    amount = float(match.group(1).replace(",", "."))
    unit = match.group(2).lower()
    parsed = amount * 1000 if unit in ("kg", "l") else amount
    return parsed if parsed > 0 else None


def map_product(p):
    barcode = _text(p.get("code"))
    if barcode is None or not BARCODE_RE.fullmatch(barcode):
        return None

    own, en, de = _name(p.get("product_name")), _name(p.get("product_name_en")), _name(p.get("product_name_de"))
    name = own or en or de
    if name is None:
        return None

    n = p.get("nutriments") or {}
    kcal = _num(n.get("energy-kcal_100g"))
    protein = _num(n.get("proteins_100g"))
    carbs = _num(n.get("carbohydrates_100g"))
    fat = _num(n.get("fat_100g"))

    serving = _num(p.get("serving_quantity"))
    brands = p.get("brands")
    scans = _num(p.get("unique_scans_n"))

    return {
        "barcode": barcode,
        "name": name,
        "name_en": en if en != name else None,
        "name_de": de if de != name else None,
        "brand": _clean(brands.split(",")[0]) if isinstance(brands, str) else None,
        "basis": "100ml" if p.get("product_quantity_unit") == "ml" else "100g",
        "kcal": kcal,
        "protein": protein,
        "carbs": carbs,
        "fat": fat,
        "fiber": _num(n.get("fiber_100g")),
        "sugar": _num(n.get("sugars_100g")),
        "salt": _num(n.get("salt_100g")),
        "serving_amount": serving if serving is not None and serving > 0 else None,
        "pack_size": map_pack_size(p),
        "scans": int(scans) if scans is not None else 0,
        "complete": None not in (kcal, protein, carbs, fat),
    }
