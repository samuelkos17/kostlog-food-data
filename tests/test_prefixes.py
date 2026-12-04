import re

import pytest

from foodfiles.prefixes import OMITTED, PREFIXES, country_of


def test_the_two_tables_cover_000_to_999_with_each_prefix_once():
    seen = []
    for first, last, _ in PREFIXES + OMITTED:
        assert 0 <= first <= last <= 999
        seen.extend(range(first, last + 1))
    assert sorted(seen) == list(range(1000))


def test_every_omitted_range_has_a_reason():
    for _, _, reason in OMITTED:
        assert reason.strip()


def test_every_country_code_is_two_lower_case_letters():
    for _, _, code in PREFIXES:
        assert re.fullmatch(r"[a-z]{2}", code)


@pytest.mark.parametrize(
    ("barcode", "country"),
    [
        ("4000405002360", "de"),
        ("4409999999999", "de"),
        ("9000000000000", "at"),
        ("9199999999999", "at"),
        ("3000000000000", "fr"),
        ("3799999999999", "fr"),
        ("5000000000000", "gb"),
        ("5099999999999", "gb"),
    ],
)
def test_a_prefix_of_one_country_gives_its_code(barcode, country):
    assert country_of(barcode) == country


@pytest.mark.parametrize(
    "barcode",
    [
        "0000000000000",  # the United States and Canada, 000-139
        "0123456789012",
        "1399999999999",
        "2000000000000",  # in-store codes, 200-299
        "2999999999999",
        "9770000000000",  # periodicals, 977
        "9780000000000",  # books, 978-979
        "9799999999999",
        "9900000000000",  # coupons, 990-999
        "9810000000000",  # coupons for common currency areas, 981-983
        "5400000000000",  # Belgium and Luxembourg, 540-549
    ],
)
def test_an_omitted_prefix_gives_none(barcode):
    assert country_of(barcode) is None


@pytest.mark.parametrize("barcode", ["400040500236", "40004050", "40004050023600", "", "400"])
def test_a_barcode_that_is_not_13_digits_gives_none(barcode):
    assert country_of(barcode) is None


@pytest.mark.parametrize("barcode", ["400040500236x", "abcdefghijklm", "4000405 02360", "４０００４０５００２３６０"])
def test_text_that_is_not_digits_gives_none(barcode):
    assert country_of(barcode) is None
