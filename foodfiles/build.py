"""The command: every country's file, index-v2.json and RELEASE.md, from Open Food Facts' JSONL dump.

    set -o pipefail; curl -fsSL https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz | gzip -dc \\
      | python -I -m foodfiles.build --dump - --out <dir> --base-url <URL> [--countries de,at]

The whole stream is read into a staging file under --out before anything else is written, so a dump that
looks cut (a line that is no JSON object, fewer products than --min-products, no product with a date) ends
the build with nothing written.
"""

import argparse
import contextlib
import gzip
import json
import sys
import time
import zlib
from pathlib import Path

from foodfiles.countries import TAXONOMY_URL, countries_by_tag, load_taxonomy
from foodfiles.dump import DumpError, DumpStats, dump_date, read_products
from foodfiles.mapping import map_product
from foodfiles.prefixes import PREFIXES
from foodfiles.stage import Stage
from foodfiles.write import write_country

# The real dump holds about 4.9 million products; one with fewer than this was cut short.
MIN_PRODUCTS = 4_000_000
STAGE = "stage.sqlite"


def parse(argv):
    parser = argparse.ArgumentParser(prog="python -m foodfiles.build", description=__doc__.split("\n")[0])
    parser.add_argument("--dump", required=True,
                        help="the dump's unpacked lines: a file (gzipped when it ends in .gz), or - for stdin")
    parser.add_argument("--out", required=True, type=Path, help="the folder for the files")
    parser.add_argument("--base-url", required=True, help="the address the files will be served from")
    parser.add_argument("--countries", help="write only these countries' files, by code: de,at")
    parser.add_argument("--min-products", type=int, default=MIN_PRODUCTS,
                        help=f"refuse a dump with fewer products (default {MIN_PRODUCTS:,})")
    parser.add_argument("--taxonomy", default=TAXONOMY_URL, help="Open Food Facts' countries taxonomy, a URL or a path")
    return parser.parse_args(argv)


def count_countries(n):
    return f"{n} {'country' if n == 1 else 'countries'}"


def release_notes(built_at, index):
    countries = index["countries"]
    products = sum(c["products"] for c in countries.values())
    return f"""# Kostlog food data, {built_at}

One gzipped SQLite file per country (format 2) and `index-v2.json`, built from Open Food Facts' JSONL dump of {built_at}:
{count_countries(len(countries))}, {products:,} products in all (a product sold in several countries is in each of their files).

The data is from [Open Food Facts](https://world.openfoodfacts.org) and is under the
[Open Database License 1.0 (ODbL 1.0)](https://opendatacommons.org/licenses/odbl/1-0/), © Open Food Facts contributors.
These files are a database made from it and are offered under the same licence. The repo's README describes the
format and how the files are built.
"""


@contextlib.contextmanager
def open_dump(dump):
    """The dump's lines, as bytes: stdin for -, a gzipped file for a path ending in .gz, else a plain file."""
    if dump == "-":
        yield sys.stdin.buffer
    else:
        with (gzip.open if dump.endswith(".gz") else open)(dump, "rb") as f:
            yield f


def stage_dump(dump, stage, countries):
    """Every mapped row of the dump into `stage`, placed; the dump's stats. Raises DumpError on a line that is
    no JSON object or a gzipped file that is cut."""
    stats = DumpStats()
    with open_dump(dump) as lines:
        try:
            for p in read_products(lines, stats):
                if row := map_product(p):
                    stage.add(row, p["countries_tags"])
        except (EOFError, gzip.BadGzipFile, zlib.error) as e:
            raise DumpError(f"the gzipped dump is cut or broken after {stats.products:,} products: {e}") from None
    stage.place(countries)
    return stats


def main(argv=None):
    args = parse(argv)
    started = time.monotonic()
    countries = countries_by_tag(load_taxonomy(args.taxonomy))
    known = {c["code"] for c in countries.values()}
    wanted = known
    if args.countries:
        wanted = {code.strip().lower() for code in args.countries.split(",")}
        unknown = wanted - known
        if unknown:
            sys.exit(f"--countries: no country in the taxonomy has the code {', '.join(sorted(unknown))}")
    if lacking := sorted({code for _, _, code in PREFIXES} - known):
        print("the taxonomy has no country for these prefix countries, so their products come in by tag alone: "
              f"{', '.join(lacking)}", file=sys.stderr, flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    # Everything of the dump goes into the stage before anything else is written, and the stage is deleted
    # whatever happens.
    stage = Stage(args.out / STAGE)
    try:
        try:
            stats = stage_dump(args.dump, stage, countries)
            if stats.products < args.min_products:
                raise DumpError(f"the dump holds {stats.products:,} products, fewer than {args.min_products:,}: it looks cut")
            if stats.newest is None:
                raise DumpError("no product of the dump has a last_modified_t, so the dump has no date")
        except DumpError as e:
            sys.exit(f"refused: {e}; nothing was written")
        built_at = dump_date(stats)
        names = {c["code"]: c for c in countries.values()}
        base = args.base_url.rstrip("/")
        index = {"format": 2, "builtAt": built_at, "countries": {}}
        # --countries limits the files written, not what was staged: a country's file is the same either way.
        for code in (c for c in stage.countries() if c in wanted):
            complete, incomplete = stage.rows(code)
            written = write_country(args.out / f"{code}.sqlite.gz", code, built_at, complete, incomplete)
            index["countries"][code] = {
                "nameEn": names[code]["nameEn"],
                "nameDe": names[code]["nameDe"],
                "products": written["products"],
                "incomplete": written["incomplete"],
                "file": f"{base}/{code}.sqlite.gz",
                "bytes": written["bytes"],
                "installedBytes": written["installedBytes"],
                "md5": written["md5"],
            }
            print(f"{code}: {written['products']:,} products ({written['incomplete']:,} incomplete), "
                  f"{written['bytes']:,} bytes to download, {written['installedBytes']:,} installed", flush=True)
        (args.out / "index-v2.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.out / "RELEASE.md").write_text(release_notes(built_at, index), encoding="utf-8")
    finally:
        stage.close()
    entries = index["countries"].values()
    print(
        f"{count_countries(len(entries))}, {sum(c['products'] for c in entries):,} products "
        f"({sum(c['incomplete'] for c in entries):,} incomplete), {sum(c['bytes'] for c in entries):,} bytes to download, "
        f"{sum(c['installedBytes'] for c in entries):,} installed; dump of {built_at}, {stats.products:,} products read, "
        f"{time.monotonic() - started:.0f} s",
        flush=True,
    )


if __name__ == "__main__":
    main()
