"""Client for the independent TelegramBot Railway service."""

import requests
from flask import current_app


def configured():
    cfg = current_app.config
    return bool(cfg["TELEGRAM_BOT_USERNAME"] and cfg["TELEGRAM_SERVICE_URL"] and cfg["INTERNAL_API_SECRET"])


def bot_link(start_parameter):
    if not configured():
        raise ValueError("Telegram service is not configured.")
    return f"https://t.me/{current_app.config['TELEGRAM_BOT_USERNAME']}?start={start_parameter}"


def _post(path, payload=None):
    if not configured():
        return False
    cfg = current_app.config
    try:
        response = requests.post(cfg["TELEGRAM_SERVICE_URL"] + path, json=payload or {},
                                 headers={"Authorization": f"Bearer {cfg['INTERNAL_API_SECRET']}"}, timeout=5)
        response.raise_for_status()
        return True
    except requests.RequestException:
        current_app.logger.warning("Telegram service request failed: path=%s", path)
        return False


def notify_customer(order_id):
    return _post(f"/internal/notify/customer/{order_id}")


def notify_driver(order_id):
    return _post(f"/internal/notify/driver/{order_id}")


def notify_admin(content):
    return _post("/internal/notify/admin", {"text": content})
