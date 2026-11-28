"""One country's file (format 1, `schema.sql`), its MD5 and its sizes.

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


def rank_key(row):
    """The most scanned first, then the shorter name, then the barcode: the order of `id`."""
    return (-row["scans"], len(row["name"]), row["barcode"])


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


def write_country(path, country, built_at, rows, limit=None):
    """Writes `path` (`<cc>.sqlite.gz`). `installedBytes` is the file's size once the phone has installed it."""
    path = Path(path)
    ranked = sorted(rows, key=rank_key)[:limit]
    db = path.with_name(path.name.removesuffix(".gz"))
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA)
        con.executemany(
            f"INSERT INTO products (id, {', '.join(COLUMNS)}) VALUES (?, {', '.join('?' * len(COLUMNS))})",
            ((i, *(r[c] for c in COLUMNS)) for i, r in enumerate(ranked, 1)),
        )
        con.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [("format", "1"), ("country", country), ("built_at", built_at), ("products", str(len(ranked)))],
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
        "products": len(ranked),
        "bytes": len(data),
        "installedBytes": installed,
        "md5": hashlib.md5(data).hexdigest(),
    }
