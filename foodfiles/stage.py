"""The build's staging file: every mapped row of the dump, one per barcode, and then each country's rows.

The rows of the whole world don't fit in memory with room to spare (about 4.7 million with the incomplete
ones), so they go into a SQLite file on disk as the dump streams past, and each country's are read from it
one at a time. The file is the build's alone: no journal, deleted by `close`.
"""

import json
import sqlite3
from pathlib import Path

from foodfiles.prefixes import country_of
from foodfiles.write import rank_key

SCHEMA = """
CREATE TABLE rows (
  barcode TEXT PRIMARY KEY,
  incomplete INTEGER NOT NULL,
  minus_scans INTEGER NOT NULL,
  name_length INTEGER NOT NULL,
  data TEXT NOT NULL,
  tags TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE placed (
  code TEXT NOT NULL,
  barcode TEXT NOT NULL,
  complete INTEGER NOT NULL,
  PRIMARY KEY (code, barcode)
) WITHOUT ROWID;
"""

# Of two rows with one barcode the one that sorts first stays: the complete one, then the better `rank_key`
# (its barcode is the same for both), then the row's content and its tags, so the order of arrival never
# decides.
ADD = """
INSERT INTO rows (barcode, incomplete, minus_scans, name_length, data, tags) VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT (barcode) DO UPDATE SET
  incomplete = excluded.incomplete, minus_scans = excluded.minus_scans, name_length = excluded.name_length,
  data = excluded.data, tags = excluded.tags
WHERE (excluded.incomplete, excluded.minus_scans, excluded.name_length, excluded.data, excluded.tags)
    < (rows.incomplete, rows.minus_scans, rows.name_length, rows.data, rows.tags)
"""


class Stage:
    def __init__(self, path):
        """A new staging file at `path`; one already there (a build that died) is replaced."""
        self.path = Path(path)
        self.path.unlink(missing_ok=True)
        self.con = sqlite3.connect(self.path)
        self.con.execute("PRAGMA journal_mode = OFF")
        self.con.execute("PRAGMA synchronous = OFF")
        self.con.executescript(SCHEMA)

    def add(self, row, tags):
        """One row as `map_product` gives it, with its product's `countries_tags`."""
        minus_scans, name_length, _ = rank_key(row)
        tags = sorted({t for t in tags if isinstance(t, str)}) if isinstance(tags, list) else []
        self.con.execute(
            ADD,
            (
                row["barcode"],
                0 if row["complete"] else 1,
                minus_scans,
                name_length,
                # As escapes, so a lone surrogate the dump holds survives (SQLite takes UTF-8 alone).
                json.dumps(row, sort_keys=True),
                json.dumps(tags),
            ),
        )

    def place(self, countries):
        """After the last `add`: each row to every country one of its tags names (`countries` maps a tag to
        its country, as `countries_by_tag` gives it), and a complete row with a 13-digit barcode also to the
        country of its GS1 prefix, tagged for it or not, if `countries` holds that country (the build names
        each file from it). An incomplete row goes by its tags alone."""
        known = {c["code"] for c in countries.values()}

        def placements():
            for barcode, incomplete, tags in self.con.execute("SELECT barcode, incomplete, tags FROM rows"):
                codes = {countries[t]["code"] for t in json.loads(tags) if t in countries}
                if not incomplete and (own := country_of(barcode)) in known:
                    codes.add(own)
                for code in codes:
                    yield code, barcode, 0 if incomplete else 1

        self.con.executemany("INSERT INTO placed (code, barcode, complete) VALUES (?, ?, ?)", placements())
        self.con.commit()

    def countries(self):
        """The codes of the countries with at least one complete row, sorted: one with only incomplete rows
        gets no file."""
        return [code for (code,) in self.con.execute("SELECT DISTINCT code FROM placed WHERE complete ORDER BY code")]

    def rows(self, code):
        """The country's complete rows and its incomplete rows, each by barcode."""
        complete, incomplete = [], []
        for data, is_complete in self.con.execute(
            "SELECT rows.data, placed.complete FROM placed JOIN rows USING (barcode) WHERE placed.code = ? "
            "ORDER BY placed.barcode",
            (code,),
        ):
            (complete if is_complete else incomplete).append(json.loads(data))
        return complete, incomplete

    def close(self):
        """Closes the file and deletes it."""
        self.con.close()
        self.path.unlink(missing_ok=True)
