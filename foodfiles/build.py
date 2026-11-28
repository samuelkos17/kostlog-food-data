"""The command: every country's file, index.json and RELEASE.md.

    python -m foodfiles.build --export <path or URL> --out <dir> --base-url <URL> [--countries de,at] [--limit 300000]
"""

import argparse
import json
import sys
import time
from pathlib import Path

from foodfiles.countries import TAXONOMY_URL, countries_by_tag, load_taxonomy
from foodfiles.export import export_date, read_products, usable_by_country
from foodfiles.write import write_country

LIMIT = 300_000


def parse(argv):
    parser = argparse.ArgumentParser(prog="python -m foodfiles.build", description=__doc__.split("\n")[0])
    parser.add_argument("--export", required=True, help="Open Food Facts' Parquet export, a path or a URL")
    parser.add_argument("--out", required=True, type=Path, help="the folder for the files")
    parser.add_argument("--base-url", required=True, help="the address the files will be served from")
    parser.add_argument("--countries", help="only these countries, by code: de,at")
    parser.add_argument("--limit", type=int, default=LIMIT, help=f"at most this many products a file ({LIMIT:,})")
    parser.add_argument("--taxonomy", default=TAXONOMY_URL, help="Open Food Facts' countries taxonomy, a URL or a path")
    return parser.parse_args(argv)


def count_countries(n):
    return f"{n} {'country' if n == 1 else 'countries'}"


def release_notes(built_at, index):
    countries = index["countries"]
    products = sum(c["products"] for c in countries.values())
    return f"""# Kostlog food data, {built_at}

One gzipped SQLite file per country (format 1) and `index.json`, built from Open Food Facts' export of {built_at}:
{count_countries(len(countries))}, {products:,} products in all (a product sold in several countries is in each of their files).

The data is from [Open Food Facts](https://world.openfoodfacts.org) and is under the
[Open Database License 1.0 (ODbL 1.0)](https://opendatacommons.org/licenses/odbl/1-0/), © Open Food Facts contributors.
These files are a database made from it and are offered under the same licence. The repo's README describes the
format and how the files are built.
"""


def main(argv=None):
    args = parse(argv)
    started = time.monotonic()
    countries = countries_by_tag(load_taxonomy(args.taxonomy))
    tags = None
    if args.countries:
        wanted = {code.strip().lower() for code in args.countries.split(",")}
        unknown = wanted - {c["code"] for c in countries.values()}
        if unknown:
            sys.exit(f"--countries: no country in the taxonomy has the code {', '.join(sorted(unknown))}")
        countries = {tag: c for tag, c in countries.items() if c["code"] in wanted}
        tags = list(countries)
    built_at = export_date(args.export)
    by_country = usable_by_country(read_products(args.export, tags), countries)
    names = {c["code"]: c for c in countries.values()}

    args.out.mkdir(parents=True, exist_ok=True)
    base = args.base_url.rstrip("/")
    index = {"format": 1, "builtAt": built_at, "countries": {}}
    for code in sorted(by_country):
        stats = write_country(args.out / f"{code}.sqlite.gz", code, built_at, by_country[code], args.limit)
        index["countries"][code] = {
            "nameEn": names[code]["nameEn"],
            "nameDe": names[code]["nameDe"],
            "products": stats["products"],
            "file": f"{base}/{code}.sqlite.gz",
            "bytes": stats["bytes"],
            "installedBytes": stats["installedBytes"],
            "md5": stats["md5"],
        }
        print(f"{code}: {stats['products']:,} products, {stats['bytes']:,} bytes", flush=True)
    (args.out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.out / "RELEASE.md").write_text(release_notes(built_at, index), encoding="utf-8")
    print(f"{count_countries(len(index['countries']))}, export of {built_at}, {time.monotonic() - started:.0f} s", flush=True)


if __name__ == "__main__":
    main()
