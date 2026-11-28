import datetime
import json
import re
from pathlib import Path

import duckdb
import pytest

from foodfiles.countries import countries_by_tag
from foodfiles.export import export_date, read_products, usable_by_country

FIXTURES = Path(__file__).parent / "fixtures"

TAXONOMY = {
    "en:germany": {"name": {"en": "Germany", "de": "Deutschland", "fr": "Allemagne"}, "country_code_2": {"en": "DE"}},
    "en:austria": {"name": {"en": "Austria", "de": "Österreich"}, "country_code_2": {"en": "AT"}},
    "en:world": {"name": {"en": "World", "de": "Welt"}, "country_code_2": {"en": "world"}},
    "en:european-union": {"name": {"en": "European Union", "de": "Europäische Union"}},
    "en:tuvalu": {"name": {"en": "Tuvalu"}, "country_code_2": {"en": "TV"}},
}


def test_countries_come_from_the_taxonomys_two_letter_codes():
    assert countries_by_tag(TAXONOMY) == {
        "en:germany": {"code": "de", "nameEn": "Germany", "nameDe": "Deutschland"},
        "en:austria": {"code": "at", "nameEn": "Austria", "nameDe": "Österreich"},
        "en:tuvalu": {"code": "tv", "nameEn": "Tuvalu", "nameDe": "Tuvalu"},
    }


def test_the_united_kingdom_is_gb_as_iso_and_the_phone_say():
    # Step 5: the taxonomy gives it "UK", so the full build wrote uk.sqlite, which no phone's region finds.
    taxonomy = {"en:united-kingdom": {"name": {"en": "United Kingdom", "de": "Vereinigtes Königreich"}, "country_code_2": {"en": "UK"}}}
    assert countries_by_tag(taxonomy)["en:united-kingdom"]["code"] == "gb"


def test_the_fixture_is_the_taxonomys_shape():
    fixture = json.loads((FIXTURES / "countries.json").read_text())
    assert countries_by_tag(fixture)["en:germany"] == {"code": "de", "nameEn": "Germany", "nameDe": "Deutschland"}


# --- the export, read from the slice of the real one ---

SLICE = str(FIXTURES / "slice.parquet")
COUNTRIES = countries_by_tag(json.loads((FIXTURES / "countries.json").read_text()))


def raw(sql):
    """Rows of the slice itself, to find the cases the slice was cut for."""
    return duckdb.sql(sql.replace("slice", f"read_parquet('{SLICE}')")).fetchall()


@pytest.fixture(scope="module")
def by_country():
    return usable_by_country(read_products(SLICE), COUNTRIES)


def barcodes(rows):
    return {r["barcode"] for r in rows}


def every_barcode(by_country):
    return set().union(*(barcodes(rows) for rows in by_country.values()))


def test_a_7_digit_code_is_left_out(by_country):
    seven = {c for (c,) in raw("SELECT code FROM slice WHERE length(code) = 7")}
    assert seven
    assert not seven & every_barcode(by_country)


def test_a_code_over_14_digits_is_left_out(by_country):
    long = {c for (c,) in raw("SELECT code FROM slice WHERE length(code) > 14")}
    assert long
    assert not long & every_barcode(by_country)


def test_of_two_rows_with_one_code_the_more_scanned_stays(by_country):
    [(code, most)] = raw(
        "SELECT code, max(unique_scans_n) FROM slice GROUP BY code HAVING count(*) > 1"
    )
    found = [r for rows in by_country.values() for r in rows if r["barcode"] == code]
    assert found and all(r["scans"] == most for r in found)
    for rows in by_country.values():
        assert len(barcodes(rows)) == len(rows)


def test_a_product_tagged_germany_and_austria_is_in_both(by_country):
    both = {
        c
        for (c,) in raw(
            "SELECT code FROM slice WHERE list_contains(countries_tags, 'en:germany') "
            "AND list_contains(countries_tags, 'en:austria')"
        )
    }
    in_both = both & barcodes(by_country["de"]) & barcodes(by_country["at"])
    assert in_both


def test_a_product_with_only_an_unknown_tag_is_in_none(by_country):
    unknown = {
        c
        for (c, tags) in raw("SELECT code, countries_tags FROM slice")
        if tags and not any(t in COUNTRIES for t in tags)
    }
    assert unknown
    assert not unknown & every_barcode(by_country)
    assert set(by_country) <= {c["code"] for c in COUNTRIES.values()}


def test_a_missing_scan_count_counts_as_0(by_country):
    unscanned = {c for (c,) in raw("SELECT code FROM slice WHERE unique_scans_n IS NULL")}
    rows = [r for r in by_country["de"] if r["barcode"] in unscanned]
    assert rows and all(r["scans"] == 0 for r in rows)


def test_names_and_brands_are_stored_as_shown(by_country):
    # Step 5: the real export's names hold doubled spaces, line breaks, soft hyphens, zero-width spaces...
    messy = re.compile("  |[\t\n\u00a0\u00ad\u200b\u200e\u200f\x93]")
    sent = [t for (names, brands) in raw("SELECT product_name, brands FROM slice") for t in [brands, *(n["text"] for n in names)] if t]
    assert any(messy.search(t) for t in sent)
    for rows in by_country.values():
        for r in rows:
            for text in (r["name"], r["name_en"], r["name_de"], r["brand"]):
                assert text is None or not messy.search(text), text


def test_the_nutrients_are_the_exports_decimals():
    # The export stores them as 32-bit floats: 0.3 would arrive as 0.30000001192092896. Read as the
    # shortest text of the 32-bit float, a value has at most 9 significant digits.
    values = [v for p in read_products(SLICE) for v in p["nutriments"].values() if v is not None]
    assert "0.3" in values
    for value in values:
        digits = value.lstrip("-").split("e")[0].replace(".", "").strip("0")
        assert len(digits) <= 9, value


def test_some_countries_get_what_a_build_of_all_gives_them(by_country):
    selected = {t: c for t, c in COUNTRIES.items() if c["code"] in ("at", "fr")}
    some = usable_by_country(read_products(SLICE, list(selected)), selected)
    assert set(some) == {"at", "fr"}
    for code in some:
        assert sorted(some[code], key=lambda r: r["barcode"]) == sorted(by_country[code], key=lambda r: r["barcode"])


def test_the_exports_date_is_its_newest_change():
    [(newest,)] = raw("SELECT max(last_modified_t) FROM slice")
    assert export_date(SLICE) == datetime.datetime.fromtimestamp(newest, datetime.UTC).strftime("%Y-%m-%d")
