"""Admin-only maintenance operations for disposable test data."""

from .db import connection


def test_data_counts():
    with connection() as db:
        return {
            "orders": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            "items": db.execute("SELECT COUNT(*) FROM items").fetchone()[0],
            "drivers": db.execute("SELECT COUNT(*) FROM drivers").fetchone()[0],
        }


def clear_test_data():
    counts = test_data_counts()
    with connection(write=True) as db:
        # Preserve clients, administrators, brands, categories and login configuration.
        db.execute("DELETE FROM email_outbox")
        db.execute("DELETE FROM order_items")
        db.execute("DELETE FROM orders")
        db.execute("DELETE FROM cart_items")
        db.execute("DELETE FROM carts")
        db.execute("DELETE FROM telegram_links WHERE role='driver'")
        db.execute("DELETE FROM telegram_accounts WHERE role='driver'")
        db.execute("DELETE FROM promotions")
        db.execute("DELETE FROM inventory")
        db.execute("DELETE FROM items")
        db.execute("DELETE FROM drivers")
        db.execute("DELETE FROM sqlite_sequence WHERE name='drivers'")
    return {"הזמנות": counts["orders"], "פריטים": counts["items"], "נהגים": counts["drivers"]}
