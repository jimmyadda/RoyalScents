import secrets
import time

from .db import connection

STEPS = {
    "received": "ההזמנה התקבלה",
    "packing": "ההזמנה בהכנה",
    "warehouse_departed": "יצאה מהמחסן",
    "out_for_delivery": "יצאה לשילוח",
    "delivered": "נמסרה",
}
CANCELLED = "ההזמנה בוטלה"
STATUSES = {**STEPS, "cancelled": CANCELLED}


OPTIONS = {
    "pickup": ("איסוף עצמי מהחנות בעתלית", 0),
    "delivery": ("משלוח עד הבית", 2500),
}


def order_steps(method):
    if method == "pickup":
        return {"received": STEPS["received"], "packing": STEPS["packing"],
                "out_for_delivery": "מוכנה לאיסוף", "delivered": "נאספה"}
    return STEPS


def status_label(method, status):
    if status == "cancelled":
        return CANCELLED
    return order_steps(method)[status]


def parse_destination(latitude, longitude):
    if latitude == "" and longitude == "":
        return None
    try:
        lat, lon = float(latitude), float(longitude)
    except (TypeError, ValueError):
        raise ValueError("יש להזין שתי קואורדינטות תקינות.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("יש להזין שתי קואורדינטות תקינות.")
    return lat, lon


def tracking(token):
    with connection() as db:
        return db.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone()


def advance(order_id, status, destination):
    with connection(write=True) as db:
        row = db.execute("SELECT status, fulfillment_method FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            raise ValueError("ההזמנה לא נמצאה.")
        steps = list(order_steps(row["fulfillment_method"]))
        if status not in steps:
            raise ValueError("השלב לא מתאים לסוג ההזמנה.")
        if steps.index(status) - steps.index(row["status"]) not in (0, 1):
            raise ValueError("אפשר להתקדם שלב אחד בכל פעם.")
        db.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
        if destination and row["fulfillment_method"] == "delivery":
            db.execute("UPDATE orders SET destination_lat=?,destination_lon=? WHERE id=?", (*destination, order_id))
        if status == "delivered":
            db.execute("UPDATE orders SET courier_lat=NULL,courier_lon=NULL,courier_at=NULL WHERE id=?", (order_id,))


def update_position(order_id, latitude, longitude):
    with connection(write=True) as db:
        result = db.execute("""UPDATE orders SET courier_lat=?,courier_lon=?,courier_at=?
                               WHERE id=? AND status='out_for_delivery' AND fulfillment_method='delivery' AND driver_id IS NULL""",
                            (latitude, longitude, int(time.time()), order_id))
        return result.rowcount == 1


def can_manage(client_id, allowed_emails):
    if not client_id or not allowed_emails:
        return False
    with connection() as db:
        client = db.execute("SELECT email FROM clients WHERE id=?", (client_id,)).fetchone()
    return bool(client and client["email"] in allowed_emails)


def orders_for_admin(status, search, page, limit=25):
    condition = """WHERE (? = '' OR o.status=?)
        AND (? = '' OR instr(lower(o.name),lower(?)) > 0 OR instr(lower(c.email),lower(?)) > 0
             OR instr(o.phone,?) > 0 OR CAST(o.id AS TEXT)=?)"""
    args = (status, status, search, search, search, search, search.removeprefix("#"))
    source = " FROM orders o JOIN clients c ON c.id=o.client_id " + condition
    with connection() as db:
        total = db.execute("SELECT count(*)" + source, args).fetchone()[0]
        rows = db.execute("SELECT o.id,o.name,o.status,o.total,o.created_at,o.fulfillment_method,c.email" + source
                          + " ORDER BY o.id DESC LIMIT ? OFFSET ?", (*args, limit, (page - 1) * limit)).fetchall()
    return rows, (total + limit - 1) // limit


def order_for_admin(order_id):
    with connection() as db:
        row = db.execute("""SELECT o.*,d.name AS driver_name,c.email,e.sent_at,e.admin_email_sent_at,e.telegram_sent_at FROM orders o
            JOIN clients c ON c.id=o.client_id LEFT JOIN drivers d ON d.id=o.driver_id LEFT JOIN email_outbox e ON e.order_id=o.id WHERE o.id=?""",
                         (order_id,)).fetchone()
        lines = db.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY item_id", (order_id,)).fetchall()
    return row, lines


def customer_orders(client_id):
    with connection() as db:
        return db.execute("""SELECT id,status,total,created_at,fulfillment_method FROM orders
            WHERE client_id=? ORDER BY id DESC""", (client_id,)).fetchall()


def customer_order(client_id, order_id):
    with connection() as db:
        return db.execute("SELECT * FROM orders WHERE id=? AND client_id=?", (order_id, client_id)).fetchone()


def cancel_customer_order(client_id, order_id):
    with connection(write=True) as db:
        order = db.execute("SELECT status FROM orders WHERE id=? AND client_id=?", (order_id, client_id)).fetchone()
        if not order:
            raise LookupError
        if order["status"] != "received":
            raise ValueError("אפשר לבטל הזמנה רק לפני שהחלה הכנתה.")
        lines = db.execute("SELECT item_id,quantity FROM order_items WHERE order_id=?", (order_id,)).fetchall()
        for line in lines:
            db.execute("UPDATE inventory SET quantity=quantity+? WHERE item_id=?", (line["quantity"], line["item_id"]))
        db.execute("""UPDATE orders SET status='cancelled',driver_id=NULL,driver_token=NULL,
            courier_lat=NULL,courier_lon=NULL,courier_at=NULL WHERE id=?""", (order_id,))


def drivers():
    with connection() as db:
        return db.execute("SELECT id,name,phone FROM drivers WHERE active=1 ORDER BY name,id").fetchall()


def add_driver(name, phone):
    with connection(write=True) as db:
        db.execute("INSERT INTO drivers(name,phone) VALUES (?,?)", (name, phone))


def remove_driver(driver_id):
    with connection(write=True) as db:
        db.execute("UPDATE drivers SET active=0 WHERE id=?", (driver_id,))
        db.execute("""UPDATE orders SET driver_id=NULL,driver_token=NULL,
            courier_lat=NULL,courier_lon=NULL,courier_at=NULL
            WHERE driver_id=? AND status<>'delivered'""", (driver_id,))


def assign_driver(order_id, driver_id):
    with connection(write=True) as db:
        order = db.execute("SELECT driver_id,status,fulfillment_method FROM orders WHERE id=?", (order_id,)).fetchone()
        if not order or order["fulfillment_method"] != "delivery" or order["status"] in ("delivered", "cancelled"):
            raise ValueError("אפשר לשייך נהג רק למשלוח פתוח.")
        if driver_id is not None and not db.execute("SELECT 1 FROM drivers WHERE id=? AND active=1", (driver_id,)).fetchone():
            raise ValueError("הנהג אינו פעיל.")
        if driver_id != order["driver_id"]:
            db.execute("""UPDATE orders SET driver_id=?,driver_token=?,
                courier_lat=NULL,courier_lon=NULL,courier_at=NULL WHERE id=?""",
                (driver_id, secrets.token_urlsafe(32) if driver_id is not None else None, order_id))


def driver_order(token):
    with connection() as db:
        return db.execute("""SELECT o.id,o.status FROM orders o JOIN drivers d ON d.id=o.driver_id
            WHERE o.driver_token=? AND d.active=1 AND o.status NOT IN ('delivered','cancelled')""", (token,)).fetchone()


def driver_position(token, latitude, longitude):
    with connection(write=True) as db:
        result = db.execute("""UPDATE orders SET courier_lat=?,courier_lon=?,courier_at=?
            WHERE driver_token=? AND status='out_for_delivery' AND fulfillment_method='delivery'
            AND EXISTS (SELECT 1 FROM drivers WHERE drivers.id=orders.driver_id AND drivers.active=1)""",
            (latitude, longitude, int(time.time()) if latitude is not None else None, token))
        return result.rowcount == 1
