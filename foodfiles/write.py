"""One country's file (format 1, `schema.sql`), its MD5 and its sizes."""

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


def write_country(path, country, built_at, rows, limit=None):
    path = Path(path)
    ranked = sorted(rows, key=rank_key)[:limit]
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        con.executemany(
            f"INSERT INTO products (id, {', '.join(COLUMNS)}) VALUES (?, {', '.join('?' * len(COLUMNS))})",
            ((i, *(r[c] for c in COLUMNS)) for i, r in enumerate(ranked, 1)),
        )
        con.execute("INSERT INTO products_fts(products_fts) VALUES('rebuild')")
        con.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [("format", "1"), ("country", country), ("built_at", built_at), ("products", str(len(ranked)))],
        )
        con.commit()
        con.execute("VACUUM")
    finally:
        con.close()
    data = path.read_bytes()
    return {
        "products": len(ranked),
        "bytes": len(data),
        "installedBytes": len(data),
        "md5": hashlib.md5(data).hexdigest(),
    }
