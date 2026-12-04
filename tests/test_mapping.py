# A port of the app's mapping tests: src/food-data/off-client.test.ts (mapOffProduct, mapOffPackSize and
# the mapping cases of its lookup and search tests) and src/food-data/names.test.ts. The file's row holds
# the product's own name plus its English and German names where they differ, so `nameEn`/`nameDe`
# become `name`/`name_en`/`name_de`; and a product without all four of kcal, protein, carbs and fat is a row
# marked incomplete, where the app dropped one without kcal or protein and made missing carbs and fat 0.
from pathlib import Path

import pytest

from foodfiles.dump import read_products
from foodfiles.mapping import map_pack_size, map_product, title_case_if_shouting

PRODUCT = {
    "code": "4001234567890",
    "product_name": "Skyr natur",
    "product_name_en": "Plain skyr",
    "product_name_de": "Skyr Natur",
    "brands": " Arla , Other Brand",
    "product_quantity_unit": "g",
    "serving_quantity": 150,
    "unique_scans_n": 12,
    "nutriments": {
        "energy-kcal_100g": 63,
        "proteins_100g": 11,
        "carbohydrates_100g": 4,
        "fat_100g": 0.2,
        "fiber_100g": 0,
        "sugars_100g": 3.9,
        "salt_100g": 0.1,
    },
}


def product(**changes):
    return {**PRODUCT, **changes}


def without(nutrient):
    return {k: v for k, v in PRODUCT["nutriments"].items() if k != nutrient}


# --- titleCaseIfShouting (names.test.ts) ---


def test_title_cases_only_names_in_capitals():
    assert title_case_if_shouting("FLOCONS D'AVOINE") == "Flocons D'avoine"
    assert title_case_if_shouting("HAFERFLOCKEN MIT ÄPFELN") == "Haferflocken Mit Äpfeln"
    assert title_case_if_shouting("Kölln Oats") == "Kölln Oats"
    assert title_case_if_shouting("1000") == "1000"
    assert title_case_if_shouting("QUAKER-OATS") == "Quaker-Oats"


def test_counts_a_german_sharp_s_as_part_of_a_name_in_capitals():
    assert title_case_if_shouting("WEIßE BOHNEN") == "Weiße Bohnen"


# --- mapOffProduct ---


def test_maps_per_100_values_brand_names_serving_and_scans():
    assert map_product(PRODUCT) == {
        "barcode": "4001234567890",
        "name": "Skyr natur",
        "name_en": "Plain skyr",
        "name_de": "Skyr Natur",
        "brand": "Arla",
        "basis": "100g",
        "kcal": 63,
        "protein": 11,
        "carbs": 4,
        "fat": 0.2,
        "fiber": 0,
        "sugar": 3.9,
        "salt": 0.1,
        "serving_amount": 150,
        "pack_size": None,
        "scans": 12,
        "complete": True,
    }


def test_stores_the_pack_size_on_the_row():
    assert map_product(product(product_quantity="500"))["pack_size"] == 500
    assert map_product(product(quantity="1,5 l"))["pack_size"] == 1500


def test_uses_100ml_when_product_quantity_unit_is_ml():
    assert map_product(product(product_quantity_unit="ml"))["basis"] == "100ml"


def test_without_energy_kcal_100g_the_row_is_incomplete():
    row = map_product(product(nutriments=without("energy-kcal_100g")))
    assert (row["complete"], row["kcal"], row["protein"], row["carbs"], row["fat"]) == (False, None, 11, 4, 0.2)


def test_without_proteins_100g_the_row_is_incomplete():
    row = map_product(product(nutriments=without("proteins_100g")))
    assert (row["complete"], row["kcal"], row["protein"], row["carbs"], row["fat"]) == (False, 63, None, 4, 0.2)


def test_kcal_that_is_not_a_finite_number_counts_as_missing():
    for bad in ["n/a", "Infinity", "NaN", float("inf"), float("nan")]:
        nutriments = {**PRODUCT["nutriments"], "energy-kcal_100g": bad}
        row = map_product(product(nutriments=nutriments))
        assert (row["complete"], row["kcal"]) == (False, None)


def test_no_row_when_there_is_no_usable_name():
    assert map_product(product(product_name="", product_name_en="", product_name_de="")) is None
    assert map_product(product(product_name="  ", product_name_en=None, product_name_de=None)) is None
    bare = {k: v for k, v in PRODUCT.items() if not k.startswith("product_name")}
    assert map_product(bare) is None


def test_without_localised_names_the_row_has_only_its_own_name():
    # off-client: "falls back from the English name to product_name, and nameDe to null". In the file the
    # English name falls back to `name` when the app reads it, so `name_en` stays empty.
    row = map_product(product(product_name_en=None, product_name_de=None))
    assert row["name"] == "Skyr natur"
    assert row["name_en"] is None
    assert row["name_de"] is None


def test_without_carbs_or_without_fat_the_row_is_incomplete_with_none_not_0():
    # A difference from the app's mapping, which made missing carbs and fat 0 (spec §7.2).
    no_carbs = map_product(product(nutriments=without("carbohydrates_100g")))
    assert (no_carbs["complete"], no_carbs["carbs"], no_carbs["fat"]) == (False, None, 0.2)
    no_fat = map_product(product(nutriments=without("fat_100g")))
    assert (no_fat["complete"], no_fat["carbs"], no_fat["fat"]) == (False, 4, None)
    text_fat = map_product(product(nutriments={**PRODUCT["nutriments"], "fat_100g": "x"}))
    assert (text_fat["complete"], text_fat["fat"]) == (False, None)


def test_maps_missing_fiber_sugars_and_salt_to_none():
    row = map_product(
        product(nutriments={"energy-kcal_100g": 63, "proteins_100g": 11, "carbohydrates_100g": 4, "fat_100g": 0.2})
    )
    assert (row["fiber"], row["sugar"], row["salt"]) == (None, None, None)


def test_coerces_string_typed_nutriment_numbers():
    row = map_product(
        product(
            serving_quantity="30",
            nutriments={
                "energy-kcal_100g": "63",
                "proteins_100g": "11.5",
                "carbohydrates_100g": "4",
                "fat_100g": "0.2",
                "fiber_100g": "1",
                "sugars_100g": "x",
                "salt_100g": "0.1",
            },
        )
    )
    assert (row["kcal"], row["protein"], row["carbs"], row["fat"]) == (63, 11.5, 4, 0.2)
    assert (row["fiber"], row["sugar"], row["salt"]) == (1, None, 0.1)
    assert row["serving_amount"] == 30


def test_serving_amount_is_none_unless_serving_quantity_is_a_positive_number():
    for serving in [0, -5, "abc", None]:
        assert map_product(product(serving_quantity=serving))["serving_amount"] is None


def test_maps_an_empty_or_missing_brand_to_none():
    assert map_product(product(brands=""))["brand"] is None
    assert map_product(product(brands=" , x"))["brand"] is None
    assert map_product(product(brands=None))["brand"] is None


# --- mapOffPackSize ---


def test_pack_size_from_product_quantity_number_or_string():
    assert map_pack_size(product(product_quantity=500)) == 500
    assert map_pack_size(product(product_quantity="1000")) == 1000
    assert map_pack_size(product(product_quantity=750, product_quantity_unit="ml")) == 750


def test_pack_size_falls_back_to_the_free_text_quantity():
    assert map_pack_size(product(quantity="500 g")) == 500
    assert map_pack_size(product(quantity="1,5 l")) == 1500
    assert map_pack_size(product(quantity="1.5 L")) == 1500
    assert map_pack_size(product(quantity=" 2 kg")) == 2000
    assert map_pack_size(product(quantity="400G")) == 400
    assert map_pack_size(product(quantity="250 ml")) == 250
    assert map_pack_size(product(product_quantity="", quantity="500 g")) == 500
    # As JavaScript's \s and \b read them: a no-break space is a space, and é ends the unit.
    assert map_pack_size(product(quantity="500\u00a0g")) == 500
    assert map_pack_size(product(quantity="500 gé")) == 500


def test_pack_size_is_none_for_a_quantity_it_cannot_read_as_one_size():
    assert map_pack_size(product(quantity="6 x 330 ml")) is None
    assert map_pack_size(product(quantity="3 pieces")) is None
    assert map_pack_size(product(quantity="500 grams")) is None
    assert map_pack_size(product(quantity="0 g")) is None
    assert map_pack_size(product(quantity=500)) is None


def test_pack_size_prefers_product_quantity_over_quantity():
    assert map_pack_size(product(product_quantity=400, quantity="500 g")) == 400


def test_pack_size_is_none_when_missing_unparseable_or_not_above_zero():
    assert map_pack_size(PRODUCT) is None
    assert map_pack_size(product(product_quantity="")) is None
    assert map_pack_size(product(product_quantity="a pack")) is None
    assert map_pack_size(product(product_quantity=0)) is None
    assert map_pack_size(product(product_quantity=-5)) is None


# --- the mapping cases of lookupBarcode, searchProducts and "language and country" ---


@pytest.mark.parametrize(
    "code", ["", "abc", "1234567", "123456789012345", "4001234 567890", "../etc/passwd", "４００１２３４５"]
)
def test_no_row_for_an_invalid_barcode(code):
    # lookupBarcode made no request for these; the file holds codes of 8 to 14 digits only.
    assert map_product(product(code=code)) is None


def test_keeps_codes_of_8_to_14_digits():
    assert map_product(product(code="12345678"))["barcode"] == "12345678"
    assert map_product(product(code=" 12345678901234 "))["barcode"] == "12345678901234"


def test_a_product_with_protein_alone_is_an_incomplete_row():
    row = map_product(product(nutriments={"proteins_100g": 11}))
    assert (row["complete"], row["kcal"], row["protein"], row["carbs"], row["fat"]) == (False, None, 11, None, None)


def test_keeps_the_localised_names_beside_the_own_name():
    # "prefers the localised product name": the app shows name_de, or name where that is empty.
    row = map_product(product(product_name_en=None))
    assert (row["name"], row["name_en"], row["name_de"]) == ("Skyr natur", None, "Skyr Natur")
    plain = map_product(product(product_name="Skyr Vanille", product_name_en=None, product_name_de=None))
    assert (plain["name"], plain["name_de"]) == ("Skyr Vanille", None)


def test_title_cases_names_that_arrive_in_capitals_before_they_are_stored():
    row = map_product(
        product(product_name="AVOINE", product_name_en="FLOCONS D'AVOINE", product_name_de="HAFERFLOCKEN MIT ÄPFELN")
    )
    assert row["name"] == "Avoine"
    assert row["name_en"] == "Flocons D'avoine"
    assert row["name_de"] == "Haferflocken Mit Äpfeln"


# --- the file's own cases ---


def test_name_en_and_name_de_are_empty_where_they_equal_name():
    row = map_product(product(product_name="Skyr", product_name_en="Skyr", product_name_de="SKYR"))
    assert (row["name"], row["name_en"], row["name_de"]) == ("Skyr", None, None)


def test_without_product_name_the_first_localised_name_is_the_name():
    row = map_product(product(product_name=None))
    assert (row["name"], row["name_en"], row["name_de"]) == ("Plain skyr", None, "Skyr Natur")
    de_only = map_product(product(product_name="", product_name_en=None))
    assert (de_only["name"], de_only["name_en"], de_only["name_de"]) == ("Skyr Natur", None, None)


def test_a_missing_scan_count_is_zero():
    bare = {k: v for k, v in PRODUCT.items() if k != "unique_scans_n"}
    assert map_product(bare)["scans"] == 0
    assert map_product(product(unique_scans_n=None))["scans"] == 0


# --- what the real export broke (Step 5): spaces and invisible characters in names, found by the search ---


@pytest.mark.parametrize(
    "sent, stored",
    [
        ("Erdnussbutter  creamy", "Erdnussbutter creamy"),  # 4056489150527, one of 1,409 in Germany's file
        ("Entdecker Kekse\nKakao", "Entdecker Kekse Kakao"),  # 4016249153786
        ("Sliced ​​Brioche", "Sliced Brioche"),  # 3284230006408
        ("Kirsch­tomaten & Chili", "Kirschtomaten & Chili"),  # 4000400008602
        ("Crema con « aceto»", "Crema con « aceto»"),  # 4056489441007
        ("‏ايورفيدا", "ايورفيدا"),  # 4260703371982
        ("Sternenglanz ‎- Rooibostee", "Sternenglanz - Rooibostee"),  # 4002221025035
        ("Muller Napã\x93j", "Muller Napãj"),  # 42177814
        ("﻿Hafer⁠flocken ", "Haferflocken"),
        ("می‌خواهم", "می‌خواهم"),  # a zero-width non-joiner is part of the spelling
        ("\u202aApfel\u202c\u202bsaft\u202d\u202e", "Apfelsaft"),  # the embeddings and overrides, U+202A to U+202E
        ("Saft \u2066Bio\u2069 \u2067Mango\u2068", "Saft Bio Mango"),  # the isolates, U+2066 to U+2069
    ],
)
def test_names_lose_invisible_characters_and_doubled_spaces(sent, stored):
    assert map_product(product(product_name=sent))["name"] == stored


def test_the_localised_names_and_the_brand_are_cleaned_too():
    row = map_product(product(product_name_en="Plain\tskyr", product_name_de="Skyr  Natur", brands="2 g\t47%  Omega, x"))
    assert (row["name_en"], row["name_de"], row["brand"]) == ("Plain skyr", "Skyr Natur", "2 g 47% Omega")


def test_a_name_of_only_invisible_characters_is_no_name():
    assert map_product(product(product_name="​­", product_name_en=None, product_name_de=None)) is None


def test_a_name_equal_to_name_once_cleaned_is_empty():
    row = map_product(product(product_name="Skyr Natur", product_name_de="Skyr  Natur"))
    assert row["name_de"] is None


# --- a product with a name and not all four of kcal, protein, carbs and fat: a row marked incomplete ---


def test_a_name_and_none_of_the_four_is_an_incomplete_row():
    row = map_product(product(nutriments={}))
    assert row["name"] == "Skyr natur"
    assert (row["complete"], row["kcal"], row["protein"], row["carbs"], row["fat"]) == (False, None, None, None, None)
    assert map_product(product(nutriments=None))["complete"] is False


def test_a_name_with_kcal_and_protein_only_keeps_those_two():
    row = map_product(product(nutriments={"energy-kcal_100g": 63, "proteins_100g": 11}))
    assert (row["complete"], row["kcal"], row["protein"], row["carbs"], row["fat"]) == (False, 63, 11, None, None)


def test_an_incomplete_row_maps_everything_else_as_a_complete_row():
    full = product(product_quantity="500", product_quantity_unit="ml")
    partial = {**full, "nutriments": {k: v for k, v in full["nutriments"].items() if k != "fat_100g"}}
    complete, incomplete = map_product(full), map_product(partial)
    assert (complete["complete"], incomplete["complete"]) == (True, False)
    assert incomplete == {**complete, "fat": None, "complete": False}
    assert (incomplete["fiber"], incomplete["sugar"], incomplete["salt"]) == (0, 3.9, 0.1)
    assert (incomplete["serving_amount"], incomplete["pack_size"], incomplete["basis"], incomplete["brand"]) == (150, 500, "100ml", "Arla")


def test_a_figure_that_is_text_no_number_reads_counts_as_missing():
    row = map_product(product(nutriments={**PRODUCT["nutriments"], "proteins_100g": "abc"}))
    assert (row["complete"], row["protein"], row["kcal"]) == (False, None, 63)


def test_nutrients_and_no_name_is_still_no_row():
    assert map_product(product(product_name=None, product_name_en=None, product_name_de=None)) is None


def test_a_bad_barcode_is_still_no_row_even_without_nutrients():
    assert map_product(product(code="1234567", nutriments={})) is None
    assert map_product(product(code="abc")) is None


def test_a_product_with_all_four_is_complete():
    assert map_product(PRODUCT)["complete"] is True
    zeros = {"energy-kcal_100g": 0, "proteins_100g": 0, "carbohydrates_100g": 0, "fat_100g": 0}
    assert map_product(product(nutriments=zeros))["complete"] is True


SLICE = Path(__file__).parent / "fixtures" / "slice.jsonl"


def test_on_the_slice_the_wagner_product_without_nutrients_is_an_incomplete_row_with_its_name():
    # 4009233006584, Original Wagner: the plan's "Wagner pizza"; in the dump of 4 Dec a name and no nutrients.
    with SLICE.open("rb") as lines:
        [wagner] = [map_product(p) for p in read_products(lines) if p["code"] == "4009233006584"]
    assert wagner["name"] == "Thunfisch mit Zwiebeln und Kräutern"
    assert wagner["brand"] == "Original Wagner"
    assert (wagner["complete"], wagner["kcal"], wagner["protein"], wagner["carbs"], wagner["fat"]) == (False, None, None, None, None)
