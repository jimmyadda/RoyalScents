import requests
from flask import current_app

from ..mail import send
from .db import connection
from .delivery import OPTIONS
from .bot_service import notify_admin


def send_telegram(content):
    if not notify_admin(content):
        raise OSError("Telegram service unavailable.")


def send_pending(order_id=None):
    config = current_app.config
    admin_recipients = set(config["ADMIN_EMAILS"])
    if config["ORDER_ALERT_EMAIL"]:
        admin_recipients.add(config["ORDER_ALERT_EMAIL"].lower())
    admin_recipients = sorted(admin_recipients)
    telegram = bool(config["TELEGRAM_ADMIN_ALERTS"] and config["TELEGRAM_SERVICE_URL"])
    with connection() as db:
        orders = db.execute("""SELECT o.id,o.token,o.fulfillment_method,o.delivery_fee,o.total,
            o.name,o.phone,o.address,c.email FROM email_outbox e
            JOIN orders o ON e.order_id=o.id JOIN clients c ON c.id=o.client_id
            WHERE (e.sent_at IS NULL OR (? AND e.admin_email_sent_at IS NULL)
                   OR (? AND e.telegram_sent_at IS NULL))
            AND (? IS NULL OR o.id=?)""", (bool(admin_recipients), telegram, order_id, order_id)).fetchall()
    failures = 0
    for order in orders:
        number = order["id"]
        base = config["PUBLIC_URL"]
        title = f"📦 הזמנה חדשה #{number} | Royal Scents"
        method = OPTIONS[order["fulfillment_method"]][0]
        fee = f"₪{order['delivery_fee'] / 100:g}" if order["delivery_fee"] else "ללא תשלום"
        destination = f"\nכתובת: {order['address']}" if order["address"] else ""
        alert = (f"התקבלה הזמנה חדשה #{number}.\n"
                 f"לקוח: {order['name']}\nטלפון: {order['phone']}\n"
                 f"אופן קבלה: {method}{destination}\n"
                 f"סך הכול: ₪{order['total'] / 100:,.2f}\n"
                 f"לניהול ההזמנה: {base}/admin/orders/{number}")
        tracking = (f"תודה על ההזמנה!\n{method} · {fee}\n"
                    f"סך הכול: ₪{order['total'] / 100:,.2f}\n"
                    f"למעקב: {base}/track/{order['token']}")
        channels = [("sent_at", send, (order["email"], f"📦 הזמנה #{number} | Royal Scents", tracking))]
        if admin_recipients:
            channels.append(("admin_email_sent_at", send, (admin_recipients, title, alert)))
        if telegram:
            channels.append(("telegram_sent_at", send_telegram, (alert,)))
        for column, sender, arguments in channels:
            try:
                with connection(write=True) as db:
                    if db.execute(f"SELECT {column} FROM email_outbox WHERE order_id=?", (number,)).fetchone()[0]:
                        continue
                    sender(*arguments)
                    db.execute(f"UPDATE email_outbox SET {column}=CURRENT_TIMESTAMP WHERE order_id=?", (number,))
            except (OSError, requests.RequestException, ValueError):
                failures += 1
                # Avoid logging provider URLs, bot credentials or customer addresses.
                current_app.logger.warning("Order notification pending: order=%s channel=%s", number, column)
    return failures
