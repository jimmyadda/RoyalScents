import secrets

from .db import connection
from .delivery import OPTIONS
from .reference import FRAGRANCE_PRICE, PAIR_PRICE

PRODUCTS = """
SELECT i.id, i.sku, i.name, i.notes, i.size_ml, i.price, i.category_id, i.image, i.active,
       i.gender, i.inspired_name, i.size_pending, i.fragrance_source_id,
       COALESCE(b.name, i.inspired_brand) AS inspired_brand,
       cat.name AS category, inv.quantity AS stock,
       i.price * (100 - COALESCE(p.percent, 0)) / 100 AS unit_price
FROM items i JOIN items_cat cat ON cat.id=i.category_id
JOIN inventory inv ON inv.item_id=i.id
LEFT JOIN brands b ON b.id=i.inspired_brand_id
LEFT JOIN promotions p ON p.item_id=i.id AND unixepoch() BETWEEN p.starts_at AND p.ends_at
"""


def catalog():
    with connection() as db:
        return db.execute(PRODUCTS + " WHERE i.active=1 ORDER BY i.id").fetchall()


def cart_rows(db, cart):
    return db.execute(
        PRODUCTS + """ JOIN cart_items c ON c.item_id=i.id WHERE c.cart_id=?
        ORDER BY i.id""", (cart,)
    ).fetchall()


def read_cart(cart):
    with connection() as db:
        return _cart(db, cart)


def _cart(db, cart):
    rows = cart_rows(db, cart)
    quantities = dict(db.execute("SELECT item_id,quantity FROM cart_items WHERE cart_id=?", (cart,)).fetchall())
    return [dict(row, quantity=quantities[row["id"]]) for row in rows]


def change_cart(cart, client, item, delta):
    with connection(write=True) as db:
        if db.execute("SELECT 1 FROM orders WHERE cart_id=?", (cart,)).fetchone():
            raise ValueError("כבר בוצעה הזמנה מהסל הזה.")
        db.execute("INSERT OR IGNORE INTO carts VALUES (?,?)", (cart, client))
        product = db.execute(PRODUCTS + " WHERE i.id=?", (item,)).fetchone()
        if not product:
            raise ValueError("המוצר אינו זמין.")
        line = db.execute("SELECT quantity FROM cart_items WHERE cart_id=? AND item_id=?", (cart, item)).fetchone()
        quantity = (line["quantity"] if line else 0) + delta
        if delta > 0 and (not product["active"] or product["size_pending"] or quantity > min(product["stock"], 99)):
            raise ValueError("הכמות המבוקשת אינה זמינה.")
        if quantity <= 0:
            db.execute("DELETE FROM cart_items WHERE cart_id=? AND item_id=?", (cart, item))
        else:
            db.execute("""INSERT INTO cart_items VALUES (?,?,?)
                ON CONFLICT(cart_id,item_id) DO UPDATE SET quantity=excluded.quantity""", (cart, item, quantity))
        return sum(row["quantity"] for row in _cart(db, cart))


def cart_totals(lines):
    subtotal = sum(line["quantity"] * line["unit_price"] for line in lines)
    eligible = sum(line["quantity"] for line in lines
                   if line["fragrance_source_id"] and line["unit_price"] == FRAGRANCE_PRICE)
    discount = (eligible // 2) * (2 * FRAGRANCE_PRICE - PAIR_PRICE)
    return subtotal, discount


def place_order(cart, client, name, address, phone, admin_email=False, telegram=False, *, fulfillment_method, destination=None):
    with connection(write=True) as db:
        previous = db.execute("SELECT id,token FROM orders WHERE cart_id=? AND client_id=?", (cart, client)).fetchone()
        if previous:
            return previous["id"], previous["token"]
        if fulfillment_method not in OPTIONS:
            raise ValueError("יש לבחור אפשרות לקבלת ההזמנה.")
        delivery_fee = OPTIONS[fulfillment_method][1]
        if fulfillment_method == "pickup":
            address = ""
            destination = None
        elif not 5 <= len(address.strip()) <= 300:
            raise ValueError("יש להזין כתובת למשלוח.")
        lines = _cart(db, cart)
        if not lines:
            raise ValueError("סל הקניות ריק.")
        if any(not line["active"] or line["size_pending"] or line["stock"] < line["quantity"] for line in lines):
            raise ValueError("המלאי השתנה. יש לעדכן את הסל ולנסות שוב.")
        subtotal, discount = cart_totals(lines)
        total = subtotal - discount + delivery_fee
        token = secrets.token_urlsafe(32)
        db.execute("UPDATE carts SET client_id=? WHERE id=?", (client, cart))
        order_id = db.execute("""INSERT INTO orders(client_id,token,cart_id,name,address,phone,total,bundle_discount,fulfillment_method,delivery_fee,destination_lat,destination_lon)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (client, token, cart, name, address, phone, total, discount,
                                              fulfillment_method, delivery_fee, *(destination or (None, None)))).lastrowid
        for row in lines:
            db.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id=?", (row["quantity"], row["id"]))
            db.execute("INSERT INTO order_items VALUES (?,?,?,?,?)",
                       (order_id, row["id"], row["name"], row["quantity"], row["unit_price"]))
        db.execute("DELETE FROM cart_items WHERE cart_id=?", (cart,))
        db.execute("INSERT INTO email_outbox(order_id,admin_email_sent_at,telegram_sent_at) VALUES (?,?,?)",
                   (order_id, None if admin_email else "disabled", None if telegram else "disabled"))
        return order_id, token


def product_details(item_id):
    with connection() as db:
        product = db.execute(PRODUCTS + " WHERE i.id=? AND i.active=1", (item_id,)).fetchone()
        if product:
            source = db.execute("SELECT fragrance_source_data FROM items WHERE id=?", (item_id,)).fetchone()[0]
            return product, source
    return None, None


def inventory_items():
    with connection() as db:
        return db.execute("""SELECT i.id,i.name,i.sku,i.size_pending,i.size_ml,i.active,
                                    COALESCE(inv.quantity,0) AS stock
                             FROM items i LEFT JOIN inventory inv ON inv.item_id=i.id
                             ORDER BY i.name COLLATE NOCASE, i.id""").fetchall()


def add_inventory(item_id, quantity, size_ml):
    with connection(write=True) as db:
        item = db.execute("SELECT size_pending FROM items WHERE id=?", (item_id,)).fetchone()
        if not item:
            raise ValueError("המוצר לא נמצא.")
        if item["size_pending"]:
            if size_ml is None or not 1 <= size_ml <= 10000:
                raise ValueError("יש להזין את נפח הבקבוק במ״ל לפני הוספת מלאי.")
            db.execute("UPDATE items SET size_ml=?,size_pending=0 WHERE id=?", (size_ml, item_id))
        db.execute("""INSERT INTO inventory(item_id,quantity) VALUES (?,?)
            ON CONFLICT(item_id) DO UPDATE SET quantity=inventory.quantity+excluded.quantity""",
                   (item_id, quantity))
