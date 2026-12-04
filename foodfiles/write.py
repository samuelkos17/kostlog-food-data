"""One country's file (format 2, `schema.sql`), its MD5 and its sizes.

The file travels gzipped with `products_fts` empty, which makes it the smallest download; the phone
inflates it and builds the index (`install` below does what the phone does).
"""

import gzip
import hashlib
import sqlite3
from pathlib import Path

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()
COLUMNS = (
    "barcode", "name", "name_en", "name_de", "brand", "basis", "kcal", "protein", "carbs", "fat",
    "fiber", "sugar", "salt", "serving_amount", "pack_size", "scans",
)
# The `incomplete` table's: a product without all four nutrients has no rank, so no `scans`.
INCOMPLETE_COLUMNS = COLUMNS[:-1]


def rank_key(row):
    """The most scanned first, then the shorter name, then the barcode: the order of `id`."""
    return (-row["scans"], len(row["name"]), row["barcode"])


def _storable(v):
    """Text SQLite can take: a lone surrogate (the dump escapes a few, "\\ud83c", and the mapping and the stage keep
    them) is dropped, and the spaces around it made one. Anything else is returned as it is."""
    if not isinstance(v, str):
        return v
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        return " ".join(v.encode("utf-8", "ignore").decode("utf-8").split())
    return v


def install(path, db):
    """What the phone does with a downloaded file: inflates it into `db` and builds its search index."""
    db = Path(db)
    db.write_bytes(gzip.decompress(Path(path).read_bytes()))
    con = sqlite3.connect(db)
    try:
        con.execute("INSERT INTO products_fts(products_fts) VALUES('rebuild')")
        con.commit()
    finally:
        con.close()


def write_country(path, country, built_at, products, incomplete):
    """Writes `path` (`<cc>.sqlite.gz`): every one of `products`, the complete rows, ranked, and `incomplete`,
    the rows without all four nutrients, in a table of their own outside the search index. The result's
    `products` counts both; `installedBytes` is the file's size once the phone has installed it."""
    path = Path(path)
    ranked = sorted(products, key=rank_key)
    # By barcode, so the same rows give the same bytes whatever order they came in.
    incomplete = sorted(incomplete, key=lambda r: r["barcode"])
    total = len(ranked) + len(incomplete)
    db = path.with_name(path.name.removesuffix(".gz"))
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA)
        con.executemany(
            f"INSERT INTO products (id, {', '.join(COLUMNS)}) VALUES (?, {', '.join('?' * len(COLUMNS))})",
            ((i, *(_storable(r[c]) for c in COLUMNS)) for i, r in enumerate(ranked, 1)),
        )
        con.executemany(
            f"INSERT INTO incomplete ({', '.join(INCOMPLETE_COLUMNS)}) VALUES ({', '.join('?' * len(INCOMPLETE_COLUMNS))})",
            (tuple(_storable(r[c]) for c in INCOMPLETE_COLUMNS) for r in incomplete),
        )
        con.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [
                ("format", "2"),
                ("country", country),
                ("built_at", built_at),
                ("products", str(total)),
                ("incomplete", str(len(incomplete))),
            ],
        )
        con.commit()
        con.execute("VACUUM")
    finally:
        con.close()
    data = gzip.compress(db.read_bytes(), compresslevel=9, mtime=0)
    path.write_bytes(data)
    install(path, db)
    installed = db.stat().st_size
    db.unlink()
    return {
        "products": total,
        "incomplete": len(incomplete),
        "bytes": len(data),
        "installedBytes": installed,
        "md5": hashlib.md5(data).hexdigest(),
    }
