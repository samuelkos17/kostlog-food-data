"""Cut tests/fixtures/slice.jsonl from Open Food Facts' JSONL dump, read on stdin, and the part of the countries
taxonomy it needs.

    set -o pipefail; curl -fsSL https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz | gzip -dc \\
      | .venv/bin/python -I tools/make_slice.py --keep export/dump-fields.jsonl.gz
    gzip -dc export/dump-fields.jsonl.gz | .venv/bin/python -I tools/make_slice.py

About 300 real products of the dump, each with only the fields the build reads (`dump.reduced`): the most
scanned of Germany, Austria, France and the United States, and one of each case the tests need. Every pick is
by scans, then code, so a cut from the same dump is the same slice. With `--keep <path>` every product of the
dump is also written that way, gzipped, to <path>: the reduced copy, which reads as the dump and cuts the
same slice.
"""

import argparse
import gzip
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from foodfiles.dump import DumpStats, dump_date, product, read_objects, reduced
from foodfiles.mapping import BARCODE_RE, map_product

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
TAXONOMY_URL = "https://static.openfoodfacts.org/data/taxonomies/countries.json"
FOUR = ["energy-kcal_100g", "proteins_100g", "carbohydrates_100g", "fat_100g"]
# Candidates kept per pick beyond its count: more than the codes all the picks before it take.
SPARE = 400


def facts(raw):
    """What the picks ask of a product of the dump (a reduced one)."""
    p = product(raw)
    code = p["code"] if isinstance(p["code"], str) else ""
    tags = p["countries_tags"] if isinstance(p["countries_tags"], list) else []
    four = [p["nutriments"][k] is not None for k in FOUR]
    names = [p[key] for key in ("product_name", "product_name_en", "product_name_de")]
    main, en, de = (n.strip() if isinstance(n, str) and n.strip() else None for n in names)
    scans = p["unique_scans_n"]
    scans = scans if isinstance(scans, (int, float)) and not isinstance(scans, bool) else None
    schema = raw.get("schema_version")
    nutrition = raw.get("nutrition") or {}
    changed = raw.get("last_modified_t")
    row = map_product(p)
    return SimpleNamespace(
        code=code,
        tags=tags,
        de="en:germany" in tags,
        usable=all(four),
        known=sum(four),
        main=main,
        en=en,
        de_name=de,
        named=bool(main or en or de),
        barcode=BARCODE_RE.fullmatch(code.strip()) is not None,
        complete=row is not None and row["complete"],
        scans=scans,
        unit=p["product_quantity_unit"],
        carbs=p["nutriments"]["carbohydrates_100g"],
        new_schema=isinstance(schema, int) and not isinstance(schema, bool) and schema >= 1003,
        prepared=(nutrition.get("aggregated_set") or {}).get("preparation") == "prepared",
        fraction=isinstance(changed, float) and not changed.is_integer(),
        gs1=int(code[:3]) if len(code) == 13 and code.isdigit() else None,
    )


def capitals(name):
    return name is not None and name == name.upper() and name != name.lower()


CLEANED = {"4056489150527", "4016249153786", "3284230006408", "4000400008602", "4056489441007", "4260703371982",
           "4002221025035", "42177814", "4020500922080"}
CUT = "a usable product of Germany, for a 7-digit code"

# (what it is, how many, the condition)
PICKS = [
    ("Germany's most scanned", 120, lambda f: f.de),
    ("Austria's most scanned", 50, lambda f: "en:austria" in f.tags),
    ("France's most scanned", 50, lambda f: "en:france" in f.tags),
    ("the United States' most scanned", 50, lambda f: "en:united-states" in f.tags),
    ("tagged Germany and Austria", 3, lambda f: f.de and "en:austria" in f.tags and f.usable),
    ("a drink (ml)", 3, lambda f: f.de and f.unit == "ml" and f.usable),
    ("without carbs", 2, lambda f: f.de and f.carbs is None and f.known == 3),
    # The dump's few 7-digit codes have no nutrients; a usable one is made below (CUT).
    ("a 7-digit code", 1, lambda f: len(f.code) == 7),
    ("a code over 14 digits", 1, lambda f: len(f.code) > 14 and f.code.isdigit() and f.usable),
    ("a name in capitals", 3, lambda f: f.de and capitals(f.main) and f.usable),
    ("different English and German names", 3,
     lambda f: f.de and f.en and f.de_name and f.en.lower() != f.de_name.lower() and f.usable),
    ("no scan count", 3, lambda f: f.de and f.scans is None and f.usable),
    ("no product_name, a localised name", 2, lambda f: f.de and f.main is None and f.en and f.usable),
    ("only a tag the taxonomy has no code for", 2,
     lambda f: len(f.tags) == 1 and not f.tags[0].startswith("en:") and f.usable),
    ("a usable product with no country", 1, lambda f: not f.tags and f.usable),
    # What the real export broke: names and a brand with doubled spaces, a line break, a tab, a no-break space,
    # a soft hyphen, a zero-width space, direction marks and a stray control character.
    ("names the build cleans", 9, lambda f: f.code in CLEANED),
    # The coverage plan's cases ("complete": a complete row, with all four).
    ("Germany's, schema before 1003", 1, lambda f: f.de and not f.new_schema and f.complete),
    ("Germany's, schema 1003 or later", 1, lambda f: f.de and f.new_schema and f.complete),
    ("Germany's, a nutrition set that is prepared only", 1,
     lambda f: f.de and f.new_schema and f.prepared and f.named and f.barcode),
    ("Germany's, a name and none of the four", 1, lambda f: f.de and f.named and f.barcode and f.known == 0),
    ("Germany's, a name and some of the four", 1, lambda f: f.de and f.named and f.barcode and 0 < f.known < 4),
    ("Germany's, the four and no name", 1, lambda f: f.de and not f.named and f.barcode and f.usable),
    ("a complete 13-digit code of 400-440 not tagged Germany", 1,
     lambda f: f.complete and f.gs1 is not None and 400 <= f.gs1 <= 440 and not f.de),
    ("a complete 13-digit code of 300-379 tagged Germany only", 1,
     lambda f: f.complete and f.gs1 is not None and 300 <= f.gs1 <= 379 and f.tags == ["en:germany"]),
    ("the Vegane Pommersche", 1, lambda f: f.code == "4000405002360"),
    ("the Wagner pizza", 1, lambda f: f.code == "4009233006584"),
    ("a last_modified_t with a fraction", 1, lambda f: f.fraction),
    (CUT, 1, lambda f: f.de and f.usable),
]


def order(f):
    """By scans (none last), then code."""
    return (f.scans is None, -(f.scans or 0), f.code)


class Candidates:
    """The first `keep` products by `order` that a pick's condition takes, as (order, code, line)."""

    def __init__(self, keep):
        self.keep, self.items = keep, []

    def add(self, item):
        self.items.append(item)
        if len(self.items) > 2 * self.keep:
            self.trim()

    def trim(self):
        self.items.sort()
        del self.items[self.keep :]


def dumps(product):
    line = json.dumps(product, ensure_ascii=False, separators=(",", ":"))
    try:
        line.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate, which only its escape writes
        line = json.dumps(product, separators=(",", ":"))
    return line


def read_dump(stream, keep):
    """One pass over the dump: each pick's candidates, the rows of every code the dump holds more than once,
    and the dump's count and date."""
    stats = DumpStats()
    candidates = [Candidates(count + SPARE) for _, count, _ in PICKS]
    first, twice = {}, {}
    out = None
    if keep:
        Path(keep).parent.mkdir(parents=True, exist_ok=True)
        out = gzip.open(keep + ".part", "wt", encoding="utf-8", compresslevel=6)
    started = time.monotonic()
    for raw in read_objects(stream, stats):
        small = reduced(raw)
        line = dumps(small)
        if out:
            out.write(line + "\n")
        f = facts(small)
        item = (order(f), f.code, line)
        for (_, _, condition), c in zip(PICKS, candidates):
            if condition(f):
                c.add(item)
        if f.code in twice:
            twice[f.code].append(line)
        elif f.code in first:
            twice[f.code] = [first.pop(f.code), line]
        else:
            first[f.code] = line
        if stats.products % 500_000 == 0:
            print(f"{stats.products:,} products, {time.monotonic() - started:.0f} s", file=sys.stderr, flush=True)
    if out:
        out.close()
        os.replace(keep + ".part", keep)
    for c in candidates:
        c.trim()
    return stats, candidates, twice


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", help="also write every product of the dump, reduced and gzipped, to this path")
    parser.add_argument("--taxonomy", default=TAXONOMY_URL)
    args = parser.parse_args()

    started = time.monotonic()
    stats, candidates, twice = read_dump(sys.stdin.buffer, args.keep)
    print(f"{stats.products:,} products, newest change {dump_date(stats)}, {time.monotonic() - started:.0f} s", flush=True)

    chosen = {}  # code -> its lines
    picked = {}  # what -> its codes
    for (what, count, _), c in zip(PICKS, candidates):
        codes = picked[what] = []
        for _, code, line in c.items:
            if len(codes) == count:
                break
            if code not in chosen:
                codes.append(code)
                chosen[code] = [line]
        print(f"{what}: {', '.join(codes) or 'none'}", flush=True)

    # Not a real product: a usable one of Germany with its code cut to its last 7 digits, since no product with a
    # 7-digit code in the dump has nutrients.
    [source] = picked[CUT]
    cut = json.loads(chosen.pop(source)[0])
    cut["code"] = source[-7:]
    chosen[cut["code"]] = [dumps(cut)]
    print(f"a usable product with a 7-digit code: {cut['code']}, cut from {source}")

    # The same code twice: the most scanned code with two usable rows of different scan counts; every row of it
    # goes in.
    pairs = []
    for code, lines in twice.items():
        usable = [f for f in (facts(json.loads(line)) for line in lines) if f.usable]
        if code and len(usable) > 1 and len({f.scans or 0 for f in usable}) > 1:
            pairs.append((min(order(f) for f in usable), code))
    code = min(pairs)[1] if pairs else None
    if code:
        chosen[code] = twice[code]
    print(f"the same code twice: {code or 'none'} (the dump holds {len(twice)} codes more than once)")

    lines = sorted((code, line) for code, rows in chosen.items() for line in rows)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    slice_path = FIXTURES / "slice.jsonl"
    slice_path.write_text("".join(line + "\n" for _, line in lines), encoding="utf-8")
    print(f"{len(lines)} products -> {slice_path}")

    # The countries taxonomy, cut to the tags the slice uses and the fields the build reads.
    tags = {t for _, line in lines for t in json.loads(line).get("countries_tags") or []}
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
