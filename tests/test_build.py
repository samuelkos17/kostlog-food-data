import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from foodfiles.build import main
from foodfiles.countries import countries_by_tag
from foodfiles.export import export_date, read_products, usable_by_country
from foodfiles.write import install

FIXTURES = Path(__file__).parent / "fixtures"
SLICE = str(FIXTURES / "slice.parquet")
TAXONOMY = str(FIXTURES / "countries.json")
BASE = "http://127.0.0.1:8090"


def build(out, *extra):
    main(["--export", SLICE, "--out", str(out), "--base-url", BASE, "--taxonomy", TAXONOMY, *extra])
    return json.loads((out / "index.json").read_text())


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    build(out)
    return out


@pytest.fixture(scope="module")
def index(out):
    return json.loads((out / "index.json").read_text())


def test_the_index_has_format_1_and_the_exports_date(index):
    assert index["format"] == 1
    assert index["builtAt"] == export_date(SLICE)


def installed(gz, tmp_path):
    """A connection to the file as the phone leaves it: inflated, its index built."""
    db = tmp_path / gz.name.removesuffix(".gz")
    install(gz, db)
    return sqlite3.connect(db)


def test_each_country_has_its_names_count_address_sizes_and_md5(out, index, tmp_path):
    de = index["countries"]["de"]
    assert set(de) == {"nameEn", "nameDe", "products", "file", "bytes", "installedBytes", "md5"}
    assert (de["nameEn"], de["nameDe"]) == ("Germany", "Deutschland")
    assert de["file"] == "http://127.0.0.1:8090/de.sqlite.gz"
    data = (out / "de.sqlite.gz").read_bytes()
    assert de["bytes"] == len(data)
    assert de["md5"] == hashlib.md5(data).hexdigest()
    con = installed(out / "de.sqlite.gz", tmp_path)
    assert de["installedBytes"] == (tmp_path / "de.sqlite").stat().st_size
    assert con.execute("SELECT count(*) FROM products").fetchone() == (de["products"],)
    assert dict(con.execute("SELECT key, value FROM meta"))["built_at"] == index["builtAt"]
    con.close()


def test_every_country_with_a_usable_product_has_an_entry_and_a_file(out, index):
    usable = usable_by_country(read_products(SLICE), countries_by_tag(json.loads(Path(TAXONOMY).read_text())))
    assert set(index["countries"]) == set(usable)
    assert {p.name for p in out.iterdir()} == {f"{cc}.sqlite.gz" for cc in usable} | {"index.json", "RELEASE.md"}
    for cc, entry in index["countries"].items():
        assert entry["products"] == len(usable[cc]) > 0
        assert entry["file"] == f"{BASE}/{cc}.sqlite.gz"


def test_the_united_kingdoms_file_is_gb(out, index):
    assert "gb" in index["countries"] and "uk" not in index["countries"]
    assert index["countries"]["gb"]["nameEn"] == "United Kingdom"
    assert (out / "gb.sqlite.gz").exists()


def test_a_country_with_no_usable_product_has_no_entry(tmp_path):
    taxonomy = json.loads(Path(TAXONOMY).read_text())
    taxonomy["en:tuvalu"] = {"name": {"en": "Tuvalu"}, "country_code_2": {"en": "TV"}}
    path = tmp_path / "countries.json"
    path.write_text(json.dumps(taxonomy))
    out = tmp_path / "out"
    main(["--export", SLICE, "--out", str(out), "--base-url", BASE, "--taxonomy", str(path)])
    index = json.loads((out / "index.json").read_text())
    assert "tv" not in index["countries"]
    assert not (out / "tv.sqlite.gz").exists()


def test_the_release_notes_name_the_licence_the_source_and_the_date(out, index):
    notes = (out / "RELEASE.md").read_text()
    assert "ODbL 1.0" in notes
    assert "Open Food Facts" in notes
    assert index["builtAt"] in notes


def test_countries_builds_only_those(tmp_path):
    index = build(tmp_path, "--countries", "de,at")
    assert set(index["countries"]) == {"de", "at"}
    assert {p.name for p in tmp_path.glob("*.sqlite.gz")} == {"de.sqlite.gz", "at.sqlite.gz"}


def test_limit_keeps_the_most_scanned(tmp_path, out):
    capped = build(tmp_path / "capped", "--countries", "de", "--limit", "3")
    assert capped["countries"]["de"]["products"] == 3
    query = "SELECT barcode FROM products WHERE id <= 3 ORDER BY id"
    (tmp_path / "full").mkdir()
    con = installed(tmp_path / "capped" / "de.sqlite.gz", tmp_path)
    full = installed(out / "de.sqlite.gz", tmp_path / "full")
    assert con.execute("SELECT count(*) FROM products").fetchone() == (3,)
    assert con.execute(query).fetchall() == full.execute(query).fetchall()
    con.close()
    full.close()


def test_a_trailing_slash_on_the_base_url_is_not_doubled(tmp_path):
    main(["--export", SLICE, "--out", str(tmp_path), "--base-url", BASE + "/", "--taxonomy", TAXONOMY, "--countries", "at"])
    index = json.loads((tmp_path / "index.json").read_text())
    assert index["countries"]["at"]["file"] == f"{BASE}/at.sqlite.gz"


def test_an_unknown_code_in_countries_stops_the_build(tmp_path):
    with pytest.raises(SystemExit) as stop:
        build(tmp_path, "--countries", "de,xx")
    assert stop.value.code not in (0, None)
    assert "xx" in str(stop.value.code)
    assert not (tmp_path / "index.json").exists()


def test_the_release_notes_of_one_country_say_country(tmp_path):
    build(tmp_path, "--countries", "at")
    notes = (tmp_path / "RELEASE.md").read_text()
    assert "1 country," in notes
    assert "1 countries" not in notes
