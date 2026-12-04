import json
import random
from pathlib import Path

import pytest

from foodfiles.countries import countries_by_tag
from foodfiles.dump import read_products
from foodfiles.mapping import map_product
from foodfiles.stage import Stage

FIXTURES = Path(__file__).parent / "fixtures"
COUNTRIES = countries_by_tag(json.loads((FIXTURES / "countries.json").read_text()))
DE, AT, FR = ["en:germany"], ["en:austria"], ["en:france"]


def row(barcode, name="Haferflocken", scans=5, complete=True, **changes):
    """A row as `map_product` gives one."""
    four = {} if complete else {"kcal": None, "protein": None, "carbs": None, "fat": None}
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
        "complete": complete,
        **four,
        **changes,
    }


@pytest.fixture
def stage(tmp_path):
    s = Stage(tmp_path / "stage.sqlite")
    yield s
    s.close()


def staged(stage, *added):
    """Adds each (row, tags), places them and gives every country's (complete, incomplete) rows."""
    for r, tags in added:
        stage.add(r, tags)
    stage.place(COUNTRIES)
    codes = {c["code"] for c in COUNTRIES.values()}
    return {code: stage.rows(code) for code in sorted(codes) if stage.rows(code) != ([], [])}


def barcodes(rows):
    return sorted(r["barcode"] for r in rows)


# --- one barcode twice ---

def test_a_complete_row_beats_an_incomplete_one_whatever_the_scans(tmp_path):
    complete = row("4000000000017", "Vollmilch", scans=1)
    incomplete = row("4000000000017", "Vollmilch", scans=900, complete=False)
    for order in ([(incomplete, DE), (complete, DE)], [(complete, DE), (incomplete, DE)]):
        s = Stage(tmp_path / "stage.sqlite")
        out = staged(s, *order)
        s.close()
        assert out["de"] == ([complete], [])


def test_of_two_complete_rows_the_more_scanned_stays_with_its_own_tags(tmp_path):
    more = row("4000000000017", "Vollmilch", scans=50)
    fewer = row("4000000000017", "Milch", scans=5)
    for order in ([(more, AT), (fewer, FR)], [(fewer, FR), (more, AT)]):
        s = Stage(tmp_path / "stage.sqlite")
        out = staged(s, *order)
        s.close()
        # Austria by its tag, Germany by the prefix; France was the other row's tag.
        assert out == {"at": ([more], []), "de": ([more], [])}


def test_two_rows_equal_in_rank_end_the_same_in_either_order(tmp_path):
    a = row("3000000000017", "Lait", scans=5, brand="Lactel")
    b = row("3000000000017", "Lait", scans=5, brand="Candia")
    results = []
    for order in ([(a, FR), (b, FR)], [(b, FR), (a, FR)]):
        s = Stage(tmp_path / "stage.sqlite")
        results.append(staged(s, *order))
        s.close()
    assert results[0] == results[1]
    assert len(results[0]["fr"][0]) == 1


def test_one_row_equal_in_content_with_other_tags_ends_the_same_in_either_order(tmp_path):
    a = row("0000000000017", "Milk")
    results = []
    for order in ([(a, AT), (dict(a), FR)], [(dict(a), FR), (a, AT)]):
        s = Stage(tmp_path / "stage.sqlite")
        results.append(staged(s, *order))
        s.close()
    assert results[0] == results[1]
    assert len(results[0]) == 1


def test_shuffled_rows_give_the_same_rows_for_every_country(tmp_path):
    with (FIXTURES / "slice.jsonl").open("rb") as lines:
        added = [(r, p["countries_tags"] or []) for p in read_products(lines) if (r := map_product(p))]
    results = []
    for seed in (1, 2, 3):
        random.Random(seed).shuffle(added)
        s = Stage(tmp_path / "stage.sqlite")
        results.append(staged(s, *added))
        s.close()
    assert results[0] == results[1] == results[2]
    assert len(results[0]["de"][0]) > 100


# --- tags ---

def test_a_row_tagged_germany_and_austria_is_in_both(stage):
    r = row("0000000000017")
    assert staged(stage, (r, ["en:germany", "en:austria"])) == {"at": ([r], []), "de": ([r], [])}


def test_a_tag_the_taxonomy_doesnt_hold_puts_a_row_nowhere(stage):
    assert staged(stage, (row("0000000000017"), ["en:atlantis", "fr:allemagne"])) == {}


def test_a_row_with_no_tag_and_no_prefix_country_is_in_no_file(stage):
    assert staged(stage, (row("0000000000017"), [])) == {}


# --- prefixes ---

def test_a_complete_400_row_tagged_france_only_is_in_france_and_germany(stage):
    r = row("4000000000017")
    assert staged(stage, (r, FR)) == {"de": ([r], []), "fr": ([r], [])}


def test_the_same_400_row_incomplete_is_in_france_only(stage):
    r = row("4000000000017", complete=False)
    assert staged(stage, (r, FR)) == {"fr": ([], [r])}


def test_a_complete_400_row_tagged_for_no_country_is_in_germany(stage):
    r = row("4000000000017")
    assert staged(stage, (r, [])) == {"de": ([r], [])}


def test_a_complete_us_or_canada_prefix_row_tagged_germany_is_in_germany_only(stage):
    us, ca = row("0012000000017"), row("0600000000017")
    assert staged(stage, (us, DE), (ca, DE)) == {"de": ([us, ca], [])}


def test_a_complete_12_digit_code_starting_400_follows_its_tags_alone(stage):
    r = row("400000000017")
    assert staged(stage, (r, FR)) == {"fr": ([r], [])}


def test_a_row_tagged_germany_with_a_german_prefix_is_in_germany_once(stage):
    r = row("4000000000017")
    assert staged(stage, (r, DE)) == {"de": ([r], [])}


def test_a_complete_row_whose_prefix_country_the_taxonomy_lacks_follows_its_tags_alone(stage):
    # 880 is South Korea's prefix; the fixture taxonomy has no Korea, so the build couldn't name its file.
    r = row("8800000000017")
    assert staged(stage, (r, FR)) == {"fr": ([r], [])}
    assert stage.countries() == ["fr"]
    assert stage.rows("kr") == ([], [])


# --- countries ---

def test_a_country_with_only_incomplete_rows_has_no_file_and_one_with_a_complete_row_has(stage):
    for r, tags in [(row("3000000000017", complete=False), FR), (row("9000000000017"), AT)]:
        stage.add(r, tags)
    stage.place(COUNTRIES)
    assert stage.countries() == ["at"]
    assert stage.rows("fr") == ([], [row("3000000000017", complete=False)])


def test_countries_are_sorted(stage):
    for r, tags in [(row("9000000000017"), []), (row("0000000000017"), FR), (row("0000000000024"), DE)]:
        stage.add(r, tags)
    stage.place(COUNTRIES)
    assert stage.countries() == ["at", "de", "fr"]


# --- the file ---

def test_close_leaves_no_file(tmp_path):
    path = tmp_path / "stage.sqlite"
    s = Stage(path)
    s.add(row("4000000000017"), DE)
    s.place(COUNTRIES)
    assert path.exists()
    s.close()
    assert list(tmp_path.iterdir()) == []


def test_a_stage_at_the_path_of_an_old_one_starts_empty(tmp_path):
    path = tmp_path / "stage.sqlite"
    old = Stage(path)
    old.add(row("4000000000017"), DE)
    old.place(COUNTRIES)
    old.con.close()  # the build died: the file stays
    assert path.exists()
    s = Stage(path)
    s.place(COUNTRIES)
    assert s.countries() == []
    assert s.rows("de") == ([], [])
    s.close()


# --- the slice of the real dump ---

def test_the_slice_germany_has_the_pommersche_the_prefixed_products_and_the_wagner_pizza(stage):
    with (FIXTURES / "slice.jsonl").open("rb") as lines:
        for p in read_products(lines):
            if r := map_product(p):
                stage.add(r, p["countries_tags"] or [])
    stage.place(COUNTRIES)
    complete, incomplete = stage.rows("de")
    codes = barcodes(complete)
    assert "4000405002360" in codes  # the Vegane Pommersche
    # 400-440 and tagged France only
    assert {"4056489007180", "4056489235798"} <= set(codes)
    assert "4009233006584" in barcodes(incomplete)  # the Wagner pizza
    assert "4009233006584" not in codes
    assert not set(codes) & set(barcodes(incomplete))
    fr = stage.rows("fr")[0]
    [salmon] = [r for r in fr if r["barcode"] == "3033610080541"]  # the code the dump holds twice
    assert (salmon["name"], salmon["scans"]) == ("Saumon fumé sauvage du pacifique", 32)
    assert "de" in stage.countries() and "fr" in stage.countries()
    assert set(stage.countries()) <= {c["code"] for c in COUNTRIES.values()}


def test_a_name_with_a_lone_surrogate_is_staged_as_it_came(stage):
    # The dump writes a few as escapes ("\ud83c"), and the mapping keeps them; SQLite takes no such text.
    [p] = read_products(['{"code":"4000000000017","product_name":"Erdbeer \\ud83c Joghurt","countries_tags":["en:germany"]}'])
    r = map_product(p)
    assert r["name"] == "Erdbeer \ud83c Joghurt"
    assert staged(stage, (r, p["countries_tags"])) == {"de": ([], [r])}
