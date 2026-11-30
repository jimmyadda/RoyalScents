import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app


@contextmanager
def connection(write=False, *, foreign_keys=True):
    db = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON" if foreign_keys else "PRAGMA foreign_keys=OFF")
        if write:
            db.execute("BEGIN IMMEDIATE")
        with db:
            yield db
    finally:
        db.close()


def initialize():
    with connection() as db:
        db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))

    migrate_order_status()

    with connection(write=True) as db:
        additions = {
            "items": {"gender": "TEXT NOT NULL DEFAULT ''", "inspired_name": "TEXT NOT NULL DEFAULT ''",
                      "inspired_brand": "TEXT NOT NULL DEFAULT ''",
                      "inspired_brand_id": "TEXT REFERENCES brands(id)",
                      "fragrance_source_id": "TEXT",
                      "fragrance_source_data": "TEXT",
                      "size_pending": "INTEGER NOT NULL DEFAULT 0 CHECK(size_pending IN (0,1))"},
            "orders": {"driver_id": "INTEGER REFERENCES drivers(id)",
                       "driver_token": "TEXT",
                       "bundle_discount": "INTEGER NOT NULL DEFAULT 0",
                       "fulfillment_method": "TEXT NOT NULL DEFAULT 'delivery' CHECK(fulfillment_method IN ('pickup','delivery'))",
                       "delivery_fee": "INTEGER NOT NULL DEFAULT 0 CHECK(delivery_fee >= 0)"},
            "email_outbox": {"admin_email_sent_at": "TEXT", "telegram_sent_at": "TEXT"},
        }
        for table, columns in additions.items():
            existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                    if table == "email_outbox":
                        db.execute(f"UPDATE {table} SET {column}='disabled'")

        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS orders_driver_token ON orders(driver_token)")
        db.execute("CREATE INDEX IF NOT EXISTS orders_driver_id ON orders(driver_id)")
        db.execute("CREATE INDEX IF NOT EXISTS orders_client_id ON orders(client_id,id)")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS items_fragrance_source ON items(fragrance_source_id)")
        from .reference import migrate_fragrances
        migrate_fragrances(db)


def migrate_order_status():
    old_checks = (
        "CHECK(status IN ('received','packing','out_for_delivery','delivered'))",
        "CHECK(status IN ('received','packing','warehouse_departed','out_for_delivery','delivered'))",
    )
    new = "CHECK(status IN ('received','packing','warehouse_departed','out_for_delivery','delivered','cancelled'))"
    with connection(write=True, foreign_keys=False) as db:
        declaration = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='orders'").fetchone()[0]
        old = next((check for check in old_checks if check in declaration), None)
        if old is None:
            return

        # Rebuild the table to widen the CHECK constraint without changing existing status values.
        definitions = db.execute("""SELECT sql FROM sqlite_master
            WHERE tbl_name='orders' AND type IN ('index','trigger') AND sql IS NOT NULL""").fetchall()
        columns = ", ".join('"' + row["name"].replace('"', '""') + '"' for row in db.execute("PRAGMA table_info(orders)"))
        definition = declaration[declaration.index("("):].replace(old, new, 1)
        db.execute("CREATE TABLE orders_status_upgrade " + definition)
        db.execute(f"INSERT INTO orders_status_upgrade ({columns}) SELECT {columns} FROM orders")
        db.execute("DROP TABLE orders")
        db.execute("ALTER TABLE orders_status_upgrade RENAME TO orders")
        for row in definitions:
            db.execute(row["sql"])
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise sqlite3.IntegrityError("Order status migration would leave invalid foreign keys")
