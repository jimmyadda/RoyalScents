import smtplib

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
    email = config["ORDER_ALERT_EMAIL"]
    telegram = bool(config["TELEGRAM_ADMIN_ALERTS"] and config["TELEGRAM_SERVICE_URL"])
    with connection() as db:
        orders = db.execute("""SELECT o.id,o.token,o.fulfillment_method,o.delivery_fee,o.total,c.email FROM email_outbox e
            JOIN orders o ON e.order_id=o.id JOIN clients c ON c.id=o.client_id
            WHERE (e.sent_at IS NULL OR (? AND e.admin_email_sent_at IS NULL)
                   OR (? AND e.telegram_sent_at IS NULL))
            AND (? IS NULL OR o.id=?)""", (bool(email), telegram, order_id, order_id)).fetchall()
    failures = 0
    for order in orders:
        number = order["id"]
        base = config["PUBLIC_URL"]
        title = f"הזמנה חדשה #{number} | אורי בשמים"
        alert = f"{title}\nלפרטי ההזמנה: {base}/admin/orders/{number}"
        method = OPTIONS[order["fulfillment_method"]][0]
        fee = f"₪{order['delivery_fee'] / 100:g}" if order["delivery_fee"] else "ללא תשלום"
        tracking = (f"תודה על ההזמנה!\n{method} · {fee}\n"
                    f"סך הכול: ₪{order['total'] / 100:,.2f}\n"
                    f"למעקב: {base}/track/{order['token']}")
        channels = [("sent_at", send, (order["email"], f"הזמנה #{number} | אורי בשמים", tracking))]
        if email:
            channels.append(("admin_email_sent_at", send, (email, title, alert)))
        if telegram:
            channels.append(("telegram_sent_at", send_telegram, (alert,)))
        for column, sender, arguments in channels:
            try:
                with connection(write=True) as db:
                    if db.execute(f"SELECT {column} FROM email_outbox WHERE order_id=?", (number,)).fetchone()[0]:
                        continue
                    sender(*arguments)
                    db.execute(f"UPDATE email_outbox SET {column}=CURRENT_TIMESTAMP WHERE order_id=?", (number,))
            except (OSError, smtplib.SMTPException, requests.RequestException, ValueError):
                failures += 1
                # Avoid logging provider URLs, bot credentials or customer addresses.
                current_app.logger.warning("Order notification pending: order=%s channel=%s", number, column)
    return failures
