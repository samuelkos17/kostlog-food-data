import datetime
import gzip
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from foodfiles.build import main
from foodfiles.write import install

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SLICE = FIXTURES / "slice.jsonl"
TAXONOMY = str(FIXTURES / "countries.json")
BASE = "http://127.0.0.1:8090"
LINES = SLICE.read_bytes().splitlines(keepends=True)
PRODUCTS = sum(1 for line in LINES if line.strip())
NEWEST = datetime.datetime.fromtimestamp(
    max(json.loads(line)["last_modified_t"] for line in LINES), datetime.UTC
).strftime("%Y-%m-%d")


def build(out, *extra, dump=SLICE, min_products=PRODUCTS):
    main(["--dump", str(dump), "--out", str(out), "--base-url", BASE, "--taxonomy", TAXONOMY,
          "--min-products", str(min_products), *extra])
    return json.loads((out / "index-v2.json").read_text())


def files(out):
    return {p.name: p.read_bytes() for p in out.iterdir()}


def refused(out, *extra, **kwargs):
    """The build's exit message, after checking it exited non-zero and left nothing in `out`."""
    with pytest.raises(SystemExit) as stop:
        build(out, *extra, **kwargs)
    assert stop.value.code not in (0, None)
    assert not out.exists() or list(out.iterdir()) == []
    return stop.value.code


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    build(out)
    return out


@pytest.fixture(scope="module")
def index(out):
    return json.loads((out / "index-v2.json").read_text())


def installed(gz, tmp_path):
    """A connection to the file as the phone leaves it: inflated, its index built."""
    db = tmp_path / gz.name.removesuffix(".gz")
    install(gz, db)
    return sqlite3.connect(db)


# --- the stream ---

def test_the_same_lines_on_stdin_write_the_same_files(out, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(SLICE.read_bytes())))
    build(tmp_path, dump="-")
    assert files(tmp_path) == files(out)


def test_a_gzipped_slice_reads_the_same(out, tmp_path):
    gz = tmp_path / "slice.jsonl.gz"
    gz.write_bytes(gzip.compress(SLICE.read_bytes()))
    build(tmp_path / "out", dump=gz)
    assert files(tmp_path / "out") == files(out)


def test_the_command_reads_stdin_and_exits_0(out, tmp_path):
    run = subprocess.run(
        [sys.executable, "-I", "-m", "foodfiles.build", "--dump", "-", "--out", str(tmp_path), "--base-url", BASE,
         "--taxonomy", TAXONOMY, "--min-products", str(PRODUCTS), "--countries", "de"],
        input=SLICE.read_bytes(), capture_output=True, cwd=ROOT,
    )
    assert run.returncode == 0, run.stderr
    assert files(tmp_path)["de.sqlite.gz"] == files(out)["de.sqlite.gz"]


# --- a dump that looks cut ---

def test_fewer_products_than_min_products_writes_nothing(tmp_path):
    message = refused(tmp_path, min_products=PRODUCTS + 1)
    assert f"{PRODUCTS:,}" in message


def test_min_products_is_4_000_000_by_default(tmp_path):
    with pytest.raises(SystemExit) as stop:
        main(["--dump", str(SLICE), "--out", str(tmp_path), "--base-url", BASE, "--taxonomy", TAXONOMY])
    assert "4,000,000" in stop.value.code
    assert list(tmp_path.iterdir()) == []


def test_a_last_line_cut_in_half_writes_nothing_and_names_the_line(tmp_path):
    cut = tmp_path / "cut.jsonl"
    cut.write_bytes(b"".join(LINES[:-1]) + LINES[-1][: len(LINES[-1]) // 2])
    message = refused(tmp_path / "out", dump=cut, min_products=1)
    assert f"line {len(LINES)}" in message


def test_a_cut_gzip_writes_nothing(tmp_path):
    data = gzip.compress(SLICE.read_bytes())
    cut = tmp_path / "cut.jsonl.gz"
    cut.write_bytes(data[: len(data) // 2])
    refused(tmp_path / "out", dump=cut, min_products=1)


def test_a_stream_with_no_last_modified_t_writes_nothing(tmp_path):
    lines = []
    for line in LINES:
        p = json.loads(line)
        del p["last_modified_t"]
        lines.append(json.dumps(p) + "\n")
    dump = tmp_path / "undated.jsonl"
    dump.write_text("".join(lines))
    message = refused(tmp_path / "out", dump=dump, min_products=1)
    assert "last_modified_t" in message


def test_the_command_refuses_a_cut_stream_with_a_message_on_stderr_and_a_non_zero_exit(tmp_path):
    run = subprocess.run(
        [sys.executable, "-I", "-m", "foodfiles.build", "--dump", "-", "--out", str(tmp_path), "--base-url", BASE,
         "--taxonomy", TAXONOMY, "--min-products", "1"],
        input=b"".join(LINES[:-1]) + LINES[-1][:40], capture_output=True, cwd=ROOT,
    )
    assert run.returncode != 0
    assert f"line {len(LINES)}" in run.stderr.decode()
    assert list(tmp_path.iterdir()) == []


def test_limit_is_an_unknown_option(tmp_path):
    with pytest.raises(SystemExit) as stop:
        build(tmp_path, "--countries", "de", "--limit", "3")
    assert stop.value.code not in (0, None)
    assert not (tmp_path / "index-v2.json").exists()


def test_export_is_an_unknown_option(tmp_path):
    with pytest.raises(SystemExit) as stop:
        main(["--export", str(SLICE), "--out", str(tmp_path), "--base-url", BASE, "--taxonomy", TAXONOMY])
    assert stop.value.code not in (0, None)


# --- what it writes ---

def test_the_index_is_index_v2_format_2_dated_by_the_newest_change(out, index):
    assert index["format"] == 2
    assert index["builtAt"] == NEWEST
    assert not (out / "index.json").exists()


def test_a_build_that_succeeds_leaves_its_files_and_no_staging_file(out, index):
    assert set(files(out)) == {f"{cc}.sqlite.gz" for cc in index["countries"]} | {"index-v2.json", "RELEASE.md"}
    assert {"de", "at", "fr", "us"} <= set(index["countries"])


def test_each_country_has_its_names_count_address_sizes_and_md5(out, index, tmp_path):
    de = index["countries"]["de"]
    assert set(de) == {"nameEn", "nameDe", "products", "incomplete", "file", "bytes", "installedBytes", "md5"}
    assert (de["nameEn"], de["nameDe"]) == ("Germany", "Deutschland")
    assert de["file"] == "http://127.0.0.1:8090/de.sqlite.gz"
    data = (out / "de.sqlite.gz").read_bytes()
    assert de["bytes"] == len(data)
    assert de["md5"] == hashlib.md5(data).hexdigest()
    installed(out / "de.sqlite.gz", tmp_path).close()
    assert de["installedBytes"] == (tmp_path / "de.sqlite").stat().st_size


def test_each_entrys_products_and_incomplete_match_its_files_meta_and_tables(out, index, tmp_path):
    for cc, entry in index["countries"].items():
        (tmp_path / cc).mkdir()
        con = installed(out / f"{cc}.sqlite.gz", tmp_path / cc)
        meta = dict(con.execute("SELECT key, value FROM meta"))
        assert (meta["format"], meta["country"], meta["built_at"]) == ("2", cc, NEWEST)
        assert (meta["products"], meta["incomplete"]) == (str(entry["products"]), str(entry["incomplete"]))
        (complete,) = con.execute("SELECT count(*) FROM products").fetchone()
        (incomplete,) = con.execute("SELECT count(*) FROM incomplete").fetchone()
        assert (complete + incomplete, incomplete) == (entry["products"], entry["incomplete"])
        assert complete > 0
        con.close()
    assert index["countries"]["de"]["incomplete"] > 0


def test_germany_holds_the_prefixed_products_and_the_wagner_pizza_in_incomplete(out, tmp_path):
    con = installed(out / "de.sqlite.gz", tmp_path)
    products = {b for (b,) in con.execute("SELECT barcode FROM products")}
    incomplete = {b for (b,) in con.execute("SELECT barcode FROM incomplete")}
    con.close()
    assert "4000405002360" in products  # the Vegane Pommersche
    assert {"4056489007180", "4056489235798"} <= products  # 400-440, tagged France only
    assert "4009233006584" in incomplete  # the Wagner pizza
    assert not products & incomplete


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
    main(["--dump", str(SLICE), "--out", str(out), "--base-url", BASE, "--taxonomy", str(path), "--min-products", "1"])
    index = json.loads((out / "index-v2.json").read_text())
    assert "tv" not in index["countries"]
    assert not (out / "tv.sqlite.gz").exists()


def test_the_release_notes_name_the_licence_the_source_the_dumps_date_and_the_format(out, index):
    notes = (out / "RELEASE.md").read_text()
    assert "ODbL 1.0" in notes
    assert "Open Food Facts" in notes and "JSONL dump" in notes
    assert NEWEST in notes
    assert "format 2" in notes and "`index-v2.json`" in notes


def test_it_prints_each_country_and_the_total(tmp_path, capsys):
    index = build(tmp_path)
    printed = capsys.readouterr().out.splitlines()
    de = index["countries"]["de"]
    assert (
        f"de: {de['products']:,} products ({de['incomplete']:,} incomplete), {de['bytes']:,} bytes to download, "
        f"{de['installedBytes']:,} installed"
    ) in printed
    products = sum(c["products"] for c in index["countries"].values())
    assert any(line.startswith(f"{len(index['countries'])} countries, {products:,} products") for line in printed)


def test_it_names_on_stderr_the_prefix_countries_the_taxonomy_lacks(tmp_path, capsys):
    build(tmp_path, "--countries", "at")
    err = capsys.readouterr().err.splitlines()
    [line] = [line for line in err if "prefix" in line]
    named = set(line.rsplit(": ", 1)[1].split(", "))
    assert {"kr", "cn", "xk"} <= named
    assert not {"de", "fr", "at", "gb"} & named


# --- --countries ---

def test_countries_writes_only_those_with_the_same_bytes(out, tmp_path):
    index = build(tmp_path, "--countries", "de")
    assert set(index["countries"]) == {"de"}
    assert set(files(tmp_path)) == {"de.sqlite.gz", "index-v2.json", "RELEASE.md"}
    assert files(tmp_path)["de.sqlite.gz"] == files(out)["de.sqlite.gz"]


def test_a_trailing_slash_on_the_base_url_is_not_doubled(tmp_path):
    main(["--dump", str(SLICE), "--out", str(tmp_path), "--base-url", BASE + "/", "--taxonomy", TAXONOMY,
          "--min-products", "1", "--countries", "at"])
    index = json.loads((tmp_path / "index-v2.json").read_text())
    assert index["countries"]["at"]["file"] == f"{BASE}/at.sqlite.gz"


def test_an_unknown_code_in_countries_stops_the_build(tmp_path):
    with pytest.raises(SystemExit) as stop:
        build(tmp_path, "--countries", "de,xx")
    assert stop.value.code not in (0, None)
    assert "xx" in str(stop.value.code)
    assert not (tmp_path / "index-v2.json").exists()


def test_the_release_notes_of_one_country_say_country(tmp_path):
    build(tmp_path, "--countries", "at")
    notes = (tmp_path / "RELEASE.md").read_text()
    assert "1 country," in notes
    assert "1 countries" not in notes
