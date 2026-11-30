"""Telegram command handling. All application data comes from the webapp API."""

import requests
from flask import current_app

import telegram_api
import webapp_api


def process_update(update):
    if not isinstance(update, dict):
        return
    message = update.get("message")
    if not isinstance(message, dict) or message.get("chat", {}).get("type") != "private":
        return
    sender = message.get("from") or {}
    chat = message.get("chat") or {}
    user_id, chat_id = sender.get("id"), chat.get("id")
    text = str(message.get("text") or "").strip()
    if type(user_id) is not int or type(chat_id) is not int:
        return
    if text.startswith("/start "):
        token = text.split(maxsplit=1)[1]
        try:
            linked = webapp_api.consume_link(token, user_id, chat_id)
        except (requests.RequestException, ValueError):
            telegram_api.send_message(chat_id, "הקישור אינו תקין או שפג תוקפו. יש ליצור קישור חדש באתר.")
            return
        if linked["role"] == "client":
            telegram_api.send_message(chat_id, "החשבון חובר בהצלחה. מעכשיו אפשר לקבל עדכוני הזמנות כאן.",
                                      [("ההזמנות שלי", current_app.config["WEBAPP_PUBLIC_URL"] + "/my-orders")])
            send_customer_orders(user_id, chat_id)
        else:
            telegram_api.send_message(chat_id, "חשבון הנהג חובר בהצלחה. הקלד /deliveries לצפייה במשלוחים שלך.")
            send_driver_deliveries(user_id, chat_id)
        return
    account = webapp_api.account(user_id)
    if not account:
        telegram_api.send_message(chat_id, "יש לחבר את Telegram דרך קישור מאובטח באתר Royal Scents.")
    elif account["role"] == "client" and text in ("/start", "/orders"):
        send_customer_orders(user_id, chat_id)
    elif account["role"] == "driver" and text in ("/start", "/deliveries"):
        send_driver_deliveries(user_id, chat_id)
    else:
        command = "/orders" if account["role"] == "client" else "/deliveries"
        telegram_api.send_message(chat_id, f"הקלד {command} לצפייה בפרטים.")


def send_customer_orders(user_id, chat_id):
    orders = webapp_api.customer_orders(user_id)
    if not orders:
        telegram_api.send_message(chat_id, "אין כרגע הזמנות בחשבון.")
        return
    for order in orders:
        telegram_api.send_message(chat_id,
            f"הזמנה #{order['id']}\n{order['status']}\nסכום: {order['total']}",
            [("מעקב אחר ההזמנה", order["url"])])


def send_driver_deliveries(user_id, chat_id):
    deliveries = webapp_api.driver_deliveries(user_id)
    if not deliveries:
        telegram_api.send_message(chat_id, "אין כרגע משלוחים פעילים המשויכים אליך.")
        return
    for order in deliveries:
        telegram_api.send_message(chat_id,
            f"משלוח #{order['id']}\nלקוח: {order['name']}\nכתובת: {order['address']}",
            [("פתיחת משלוח ושיתוף מיקום", order["url"])])


def notify_customer(order_id):
    row = webapp_api.customer_notification(order_id)
    if not row:
        return False
    telegram_api.send_message(row["chat_id"], f"עדכון להזמנה #{row['id']}\n{row['status']}",
                              [("מעקב אחר ההזמנה", row["url"])])
    return True


def notify_driver(order_id):
    row = webapp_api.driver_notification(order_id)
    if not row:
        return False
    telegram_api.send_message(row["chat_id"],
        f"משלוח חדש #{row['id']}\nלקוח: {row['name']}\nכתובת: {row['address']}",
        [("פתיחת משלוח ושיתוף מיקום", row["url"])])
    return True
