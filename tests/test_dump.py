import datetime
import json
from pathlib import Path

import pytest

from foodfiles.dump import DumpError, DumpStats, dump_date, nutriments, read_products, reduced
from foodfiles.mapping import map_product

# Every nutrient the build maps, under the dump's names (as the aggregated set writes them) and the API's keys.
SEVEN = {name: i + 1.5 for i, name in enumerate(["energy-kcal", "proteins", "carbohydrates", "fat", "fiber", "sugars", "salt"])}
LEGACY = {f"{name}_100g": value for name, value in SEVEN.items()}


def aggregated(per="100g", preparation="as_sold", values=SEVEN):
    nutrients = {name: {"value": v, "unit": "g", "source": "packaging"} for name, v in values.items()}
    return {"aggregated_set": {"per": per, "preparation": preparation, "nutrients": nutrients}, "input_sets": []}


def line(**fields):
    return json.dumps({"code": "4001234567890", "product_name": "Skyr", **fields})


def one(text):
    [p] = read_products([text])
    return p


# --- the nutrients: the converter's rule ---


def test_before_schema_1003_the_legacy_nutriments_count():
    assert nutriments({"schema_version": 1002, "nutriments": LEGACY, "nutrition": aggregated(values={})}) == LEGACY


def test_from_schema_1003_the_aggregated_sets_values_count_and_the_legacy_ones_not():
    legacy = {key: 99 for key in LEGACY}
    assert nutriments({"schema_version": 1004, "nutriments": legacy, "nutrition": aggregated()}) == LEGACY
    assert nutriments({"schema_version": 1003, "nutrition": aggregated(per="100ml")}) == LEGACY


def test_a_schema_that_is_no_whole_number_counts_as_before_1003():
    for schema in (None, "1004", 1003.5, True):
        assert nutriments({"schema_version": schema, "nutriments": LEGACY, "nutrition": aggregated()}) == LEGACY
    assert nutriments({"nutriments": LEGACY}) == LEGACY
    assert nutriments({"schema_version": 1004.0, "nutriments": {}, "nutrition": aggregated()}) == LEGACY


def none():
    return {key: None for key in LEGACY}


def test_a_prepared_set_or_one_per_serving_gives_no_nutrients():
    assert nutriments({"schema_version": 1004, "nutriments": LEGACY, "nutrition": aggregated(preparation="prepared")}) == none()
    assert nutriments({"schema_version": 1004, "nutriments": LEGACY, "nutrition": aggregated(per="serving")}) == none()


def test_a_missing_nutrition_or_set_gives_none_and_no_error():
    assert nutriments({"schema_version": 1004, "nutriments": LEGACY}) == none()
    assert nutriments({"schema_version": 1004, "nutrition": {"input_sets": []}}) == none()
    assert nutriments({"schema_version": 1004, "nutrition": None}) == none()
    assert nutriments({"schema_version": 1002}) == none()
    assert nutriments({"schema_version": 1002, "nutriments": None}) == none()


def test_a_nutrient_without_a_value_gives_none_for_it_alone():
    nutrition = aggregated()
    del nutrition["aggregated_set"]["nutrients"]["fat"]["value"]
    del nutrition["aggregated_set"]["nutrients"]["salt"]
    assert nutriments({"schema_version": 1004, "nutrition": nutrition}) == {**LEGACY, "fat_100g": None, "salt_100g": None}


def test_the_other_nutrients_of_the_set_are_left_out():
    nutrition = aggregated(values={**SEVEN, "energy-kj": 2524, "cocoa": 17.5})
    assert nutriments({"schema_version": 1004, "nutrition": nutrition}) == LEGACY


# --- the products ---


# The keys the Parquet reader's products had: the mapping's fields and the countries.
KEYS = [
    "code", "product_name", "product_name_en", "product_name_de", "brands", "nutriments", "product_quantity",
    "product_quantity_unit", "quantity", "serving_quantity", "countries_tags", "unique_scans_n",
]


def test_a_product_has_the_keys_the_parquets_have_and_its_tags():
    p = one(line(schema_version=1004, nutrition=aggregated(), countries_tags=["en:germany"], unique_scans_n=7,
                 brands="Arla", product_quantity="500", product_quantity_unit="g", quantity="500 g",
                 serving_quantity=150, packaging="plastic"))
    assert sorted(p) == sorted(KEYS)
    assert p["nutriments"] == LEGACY
    assert (p["countries_tags"], p["unique_scans_n"], p["brands"], p["product_quantity"]) == (["en:germany"], 7, "Arla", "500")


def test_a_missing_field_comes_as_none():
    p = one(json.dumps({"code": "4001234567890"}))
    assert p["product_name"] is None and p["countries_tags"] is None and p["nutriments"] == none()


def test_the_names_come_as_written_and_product_name_is_the_main_one():
    p = one(line(product_name="Haferflocken", product_name_en="Oat flakes", product_name_de="Haferflocken zart"))
    assert (p["product_name"], p["product_name_en"], p["product_name_de"]) == ("Haferflocken", "Oat flakes", "Haferflocken zart")


def test_a_numeric_code_comes_as_its_digits():
    assert one('{"code": 4001234567890}')["code"] == "4001234567890"
    assert one('{"code": "0012345678905"}')["code"] == "0012345678905"


# --- the lines ---


def test_bytes_and_text_lines_read_the_same():
    text = [line(schema_version=1004, nutrition=aggregated(), product_name="Müsli") + "\n", line(code="42") + "\n"]
    assert list(read_products(t.encode() for t in text)) == list(read_products(text))


def test_an_empty_line_is_skipped():
    assert [p["code"] for p in read_products([line(code="1"), "", "\n", b"  \n", line(code="2")])] == ["1", "2"]


def test_a_line_cut_in_the_middle_names_its_line():
    lines = [line(code="1"), "", line(code="3")[:20]]
    with pytest.raises(DumpError, match=r"\bline 3\b"):
        list(read_products(lines))


def test_a_line_that_is_no_object_names_its_line():
    for bad in ('["a"]', '"text"', "7", "null"):
        with pytest.raises(DumpError, match=r"\bline 2\b"):
            list(read_products([line(), bad]))
    with pytest.raises(DumpError, match=r"\bline 1\b"):
        list(read_products([b"\xff\xfe{}"]))


# --- the dump's count and date ---


def test_the_stats_count_the_products_and_keep_the_newest_change():
    stats = DumpStats()
    lines = [
        line(last_modified_t=1_700_000_000),
        line(last_modified_t=1_794_920_366.879959),
        "",
        line(last_modified_t="1794920400"),
        line(),
        line(last_modified_t=None),
        line(last_modified_t="not a time"),
        line(last_modified_t=1_600_000_000),
    ]
    assert len(list(read_products(lines, stats))) == 7
    assert stats.products == 7
    assert stats.newest == 1_794_920_400


def test_a_fraction_counts_as_its_second():
    stats = DumpStats()
    list(read_products([line(last_modified_t=1_794_920_366.879959)], stats))
    assert stats.newest == 1_794_920_366
    assert dump_date(stats) == "2026-11-17"


def test_the_dumps_date_is_the_utc_day_of_its_newest_change():
    stats = DumpStats()
    # 2 Dec 2026, 23:30 UTC: 3 Dec in Berlin, 2 Dec in UTC.
    newest = int(datetime.datetime(2026, 12, 2, 23, 30, tzinfo=datetime.UTC).timestamp())
    list(read_products([line(last_modified_t=newest - 86_400 * 3), line(), line(last_modified_t=newest)], stats))
    assert dump_date(stats) == "2026-12-02"


def test_no_stats_without_a_change_time():
    stats = DumpStats()
    list(read_products([line()], stats))
    assert (stats.products, stats.newest) == (1, None)


# --- the reduced copy ---


def test_a_reduced_product_reads_as_the_whole_one():
    whole = [
        json.loads(line(schema_version=1004, nutrition=aggregated(values={**SEVEN, "cocoa": 17.5}), nutriments={"fat_100g": 9, "iron_100g": 1},
                        product_name_en="Skyr", product_name_fr="Skyr nature", countries_tags=["en:germany"], images={"1": {}},
                        last_modified_t=1_794_920_366.5, brands="Arla", unique_scans_n=3)),
        json.loads(line(schema_version=1002, nutriments=LEGACY, code=4001234567890, quantity="1 l", product_quantity_unit="ml")),
        json.loads(line(schema_version=1004, nutrition=aggregated(preparation="prepared"))),
        {"code": "1"},
    ]
    small = [reduced(p) for p in whole]
    assert "images" not in small[0] and "product_name_fr" not in small[0]
    assert small[0]["nutriments"] == {"fat_100g": 9}
    texts = [json.dumps(p) for p in whole], [json.dumps(p) for p in small]
    stats = DumpStats(), DumpStats()
    assert list(read_products(texts[0], stats[0])) == list(read_products(texts[1], stats[1]))
    assert (stats[0].products, stats[0].newest) == (stats[1].products, stats[1].newest) == (4, 1_794_920_366)


# --- the slice of the real dump ---

SLICE = Path(__file__).parent / "fixtures" / "slice.jsonl"


def test_the_slice_reads_through_the_rule_and_the_mapping():
    with SLICE.open("rb") as lines:
        rows = [map_product(p) for p in read_products(lines)]
    assert len(rows) == 315
    assert sum(r is not None and r["complete"] for r in rows) == 297
    assert sum(r is not None and not r["complete"] for r in rows) == 12
    [pommersche] = [r for r in rows if r and r["barcode"] == "4000405002360"]
    assert (pommersche["kcal"], pommersche["protein"], pommersche["carbs"], pommersche["fat"]) == (221, 7.2, 7.3, 17)
