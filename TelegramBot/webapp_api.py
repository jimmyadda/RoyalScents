"""Authenticated internal API client. This service never accesses the web database."""

import requests
from flask import current_app


def _call(method, path, payload=None, missing_ok=False):
    cfg = current_app.config
    response = requests.request(method, cfg["WEBAPP_INTERNAL_URL"] + path, json=payload,
        headers={"Authorization": f"Bearer {cfg['INTERNAL_API_SECRET']}"}, timeout=8)
    if missing_ok and response.status_code == 404:
        return None
    if response.status_code == 400:
        raise ValueError((response.json() or {}).get("error", "Request rejected."))
    response.raise_for_status()
    return response.json() if response.content else None


def consume_link(token, telegram_user_id, chat_id):
    return _call("POST", "/internal/telegram/link/consume",
                 {"token": token, "telegram_user_id": telegram_user_id, "chat_id": chat_id})


def account(telegram_user_id):
    return _call("GET", f"/internal/telegram/account/{telegram_user_id}", missing_ok=True)


def customer_orders(telegram_user_id):
    return _call("GET", f"/internal/telegram/customers/{telegram_user_id}/orders")["orders"]


def driver_deliveries(telegram_user_id):
    return _call("GET", f"/internal/telegram/drivers/{telegram_user_id}/deliveries")["deliveries"]


def customer_notification(order_id):
    return _call("GET", f"/internal/telegram/orders/{order_id}/customer", missing_ok=True)


def driver_notification(order_id):
    return _call("GET", f"/internal/telegram/orders/{order_id}/driver", missing_ok=True)
