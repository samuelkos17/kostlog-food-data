import gzip
import hashlib
import sqlite3

import pytest

from foodfiles.write import install, write_country


def row(barcode, name, scans, **changes):
    return {
        "barcode": barcode,
        "name": name,
        "name_en": None,
        "name_de": None,
        "brand": None,
        "basis": "100g",
        "kcal": 100,
        "protein": 5,
        "carbs": 10,
        "fat": 2,
        "fiber": None,
        "sugar": None,
        "salt": None,
        "serving_amount": None,
        "pack_size": None,
        "scans": scans,
        **changes,
    }


ROWS = [
    row("40000003", "Haferflocken", 5),
    row("40000001", "Erdbeerjoghurt", 50, brand="Ehrmann"),
    row("40000004", "Müsli", 5),
    row("40000002", "Vollmilch", 50, name_en="Whole milk"),
    row("40000005", "Apfel", 0),
]


def installed(path):
    """The file as the phone leaves it: inflated, its index built."""
    db = path.with_name(path.name.removesuffix(".gz") + ".installed")
    install(path, db)
    return sqlite3.connect(db)


@pytest.fixture
def written(tmp_path):
    path = tmp_path / "de.sqlite.gz"
    stats = write_country(path, "de", "2026-11-28", ROWS)
    con = installed(path)
    yield path, stats, con
    con.close()


def test_the_sqlite_in_use_is_3_45_or_later():
    # The trigram tokenizer's remove_diacritics option came with SQLite 3.45.
    assert sqlite3.sqlite_version_info >= (3, 45, 0)


def test_user_version_is_1(written):
    _, _, con = written
    assert con.execute("PRAGMA user_version").fetchone() == (1,)


def test_meta_holds_format_country_built_at_and_products(written):
    _, _, con = written
    assert dict(con.execute("SELECT key, value FROM meta")) == {
        "format": "1",
        "country": "de",
        "built_at": "2026-11-28",
        "products": "5",
    }


def test_id_is_the_rank_most_scanned_then_shorter_name_then_barcode(written):
    _, _, con = written
    assert con.execute("SELECT id, name FROM products ORDER BY id").fetchall() == [
        (1, "Vollmilch"),  # 50 scans, 9 letters
        (2, "Erdbeerjoghurt"),  # 50 scans, 14 letters
        (3, "Müsli"),  # 5 scans, 5 letters
        (4, "Haferflocken"),
        (5, "Apfel"),
    ]
    # Same scans, same length: the barcode decides.
    path = written[0].with_name("tie.sqlite.gz")
    write_country(path, "de", "2026-11-28", [row("40000009", "Kakao", 1), row("40000008", "Kakao", 1)])
    tie = installed(path)
    assert tie.execute("SELECT barcode FROM products ORDER BY id").fetchall() == [("40000008",), ("40000009",)]
    tie.close()


def test_a_row_holds_every_field(written):
    _, _, con = written
    con.row_factory = sqlite3.Row
    milk = dict(con.execute("SELECT * FROM products WHERE barcode = '40000002'").fetchone())
    assert milk == {"id": 1, **row("40000002", "Vollmilch", 50, name_en="Whole milk")}


def test_limit_keeps_the_most_scanned(tmp_path):
    path = tmp_path / "de.sqlite.gz"
    stats = write_country(path, "de", "2026-11-28", ROWS, limit=3)
    con = installed(path)
    assert [b for (b,) in con.execute("SELECT barcode FROM products ORDER BY id")] == ["40000002", "40000001", "40000004"]
    assert con.execute("SELECT value FROM meta WHERE key = 'products'").fetchone() == ("3",)
    assert stats["products"] == 3
    con.close()


def match(con, query):
    return [
        name
        for (name,) in con.execute(
            "SELECT p.name FROM products_fts JOIN products p ON p.id = products_fts.rowid "
            "WHERE products_fts MATCH ? ORDER BY p.id",
            (query,),
        )
    ]


def test_the_index_finds_a_substring_of_the_name(written):
    _, _, con = written
    assert con.execute(
        "SELECT rowid FROM products_fts WHERE products_fts MATCH '{name brand} : \"jog\"'"
    ).fetchall() == [(2,)]


def test_the_index_folds_capitals_and_accents(written):
    _, _, con = written
    assert match(con, '{name brand} : "MUSLI"') == ["Müsli"]
    assert match(con, '{name brand} : "JOGHURT"') == ["Erdbeerjoghurt"]


def test_the_index_holds_the_brand_and_the_names_by_column(written):
    _, _, con = written
    assert match(con, '{name brand} : "ehrm"') == ["Erdbeerjoghurt"]
    assert match(con, '{name brand} : "whole"') == []
    assert match(con, '{name_en brand} : "whole"') == ["Vollmilch"]


def test_the_file_travels_gzipped_and_the_phone_builds_its_index(tmp_path):
    # The smallest download: the phone inflates it and builds products_fts with 'rebuild'.
    path = tmp_path / "de.sqlite.gz"
    write_country(path, "de", "2026-11-28", ROWS)
    assert [p.name for p in tmp_path.iterdir()] == ["de.sqlite.gz"]
    unpacked = tmp_path / "unpacked.sqlite"
    unpacked.write_bytes(gzip.decompress(path.read_bytes()))
    con = sqlite3.connect(unpacked)
    assert con.execute("SELECT count(*) FROM products").fetchone() == (5,)
    assert match(con, '{name brand} : "jog"') == []
    con.execute("INSERT INTO products_fts(products_fts) VALUES('rebuild')")
    assert match(con, '{name brand} : "jog"') == ["Erdbeerjoghurt"]
    con.close()


def test_the_same_rows_give_the_same_bytes(tmp_path):
    # No time in the gzip header, so a build that changed nothing keeps its MD5.
    first, second = tmp_path / "a.sqlite.gz", tmp_path / "b.sqlite.gz"
    write_country(first, "de", "2026-11-28", ROWS)
    write_country(second, "de", "2026-11-28", ROWS)
    assert first.read_bytes() == second.read_bytes()


def test_returns_the_count_the_sizes_and_the_files_md5(written):
    path, stats, _ = written
    data = path.read_bytes()
    assert stats == {
        "products": 5,
        "bytes": len(data),
        "installedBytes": path.with_name("de.sqlite.installed").stat().st_size,
        "md5": hashlib.md5(data).hexdigest(),
    }


def test_writes_over_an_older_file(tmp_path):
    path = tmp_path / "de.sqlite.gz"
    write_country(path, "de", "2026-11-01", ROWS)
    write_country(path, "de", "2026-11-28", ROWS[:2])
    con = installed(path)
    assert con.execute("SELECT count(*) FROM products").fetchone() == (2,)
    assert con.execute("SELECT value FROM meta WHERE key = 'built_at'").fetchone() == ("2026-11-28",)
    con.close()
