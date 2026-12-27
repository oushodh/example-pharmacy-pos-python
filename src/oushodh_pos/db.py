"""The shop's own tables. They hold the medicine uuid beside SKU, price and stock, never an API answer."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price REAL NOT NULL,
    stock INTEGER NOT NULL,
    oushodh_uuid TEXT
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sold_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS sale_lines (
    sale_id INTEGER NOT NULL REFERENCES sales(id),
    sku TEXT NOT NULL,
    oushodh_uuid TEXT,
    name_as_sold TEXT NOT NULL,
    price_charged REAL NOT NULL,
    qty INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL
);
"""

# Own names and prices. The shop bag is not a medicine, so it has no uuid.
SEED = [
    ("1001", "Napa 500 mg tablet", 1.50, 200, "01a1ba6f-f4d6-7143-ac84-9376f520eef8"),
    ("1007", "Seclo 20 mg capsule", 7.00, 60, "01a1ba6f-f71d-74e9-9b5d-7078fe508a55"),
    ("1008", "Ace 500 mg tablet", 1.00, 150, "01a1ba6f-f258-7524-8967-572db5b736fc"),
    ("1011", "Maxpro 20 mg tablet", 7.00, 40, "01a1ba6f-f482-76e9-9ee6-8d884e8d77a5"),
    ("1019", "Shop bag", 5.00, 100, None),
]


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def create(path):
    """Makes the tables and the first items. Safe to run at every start."""
    db = connect(path)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
        with db:
            db.executemany("INSERT INTO items VALUES (?, ?, ?, ?, ?)", SEED)
    return db


def find_item(db, sku):
    return db.execute("SELECT * FROM items WHERE sku = ?", (sku,)).fetchone()


def add_item(db, *item):
    """False when the SKU is taken."""
    with db:
        added = db.execute("INSERT INTO items VALUES (?, ?, ?, ?, ?) ON CONFLICT (sku) DO NOTHING", item)
    return added.rowcount == 1


def save_uuid(db, sku, uuid):
    with db:
        db.execute("UPDATE items SET oushodh_uuid = ? WHERE sku = ?", (uuid, sku))
