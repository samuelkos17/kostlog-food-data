PRAGMA user_version = 2;
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- format, country (ISO 3166-1 alpha-2, lower case), built_at (the export's date, YYYY-MM-DD), products (every product of the file, both tables), incomplete (how many of them are in incomplete)
CREATE TABLE products (
  id INTEGER PRIMARY KEY,            -- 1 is the most scanned
  barcode TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL, name_en TEXT, name_de TEXT, brand TEXT,
  basis TEXT NOT NULL,               -- '100g' or '100ml'
  kcal REAL NOT NULL, protein REAL NOT NULL, carbs REAL NOT NULL, fat REAL NOT NULL,
  fiber REAL, sugar REAL, salt REAL, serving_amount REAL, pack_size REAL,
  scans INTEGER NOT NULL
);
CREATE VIRTUAL TABLE products_fts USING fts5(name, name_en, name_de, brand,
  content='products', content_rowid='id', tokenize='trigram remove_diacritics 1');
-- The products with a name and not all four of kcal, protein, carbs and fat: for the scanner alone,
-- outside the search index. A figure the product doesn't have is NULL.
CREATE TABLE incomplete (
  barcode TEXT PRIMARY KEY,
  name TEXT NOT NULL, name_en TEXT, name_de TEXT, brand TEXT,
  basis TEXT NOT NULL,
  kcal REAL, protein REAL, carbs REAL, fat REAL,
  fiber REAL, sugar REAL, salt REAL, serving_amount REAL, pack_size REAL
) WITHOUT ROWID;
