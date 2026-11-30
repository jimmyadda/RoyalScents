"""Telegram Bot API transport. No database access belongs in this module."""

import requests
from flask import current_app


def configured():
    cfg = current_app.config
    return bool(cfg["TELEGRAM_BOT_TOKEN"] and cfg["TELEGRAM_BOT_USERNAME"] and cfg["TELEGRAM_WEBHOOK_SECRET"])


def bot_link(start_parameter):
    if not configured():
        raise ValueError("Telegram bot is not configured.")
    return f"https://t.me/{current_app.config['TELEGRAM_BOT_USERNAME']}?start={start_parameter}"


def _call(method, payload):
    token = current_app.config["TELEGRAM_BOT_TOKEN"]
    if not token:
        raise ValueError("Telegram bot token is not configured.")
    response = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=8)
    response.raise_for_status()
    body = response.json()
    if body.get("ok") is not True:
        raise ValueError("Telegram rejected the request.")
    return body.get("result")


def send_message(chat_id, text, buttons=None):
    payload = {"chat_id": chat_id, "text": text}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": [[{"text": label, "url": url}] for label, url in buttons]}
    return _call("sendMessage", payload)


def set_webhook():
    cfg = current_app.config
    secret = cfg["TELEGRAM_WEBHOOK_SECRET"]
    if not configured() or not secret:
        raise ValueError("Set TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME and TELEGRAM_WEBHOOK_SECRET.")
    return _call("setWebhook", {
        "url": cfg["BOT_PUBLIC_URL"] + "/webhook",
        "secret_token": secret,
        "allowed_updates": ["message"],
        "drop_pending_updates": False,
    })


def delete_webhook():
    return _call("deleteWebhook", {"drop_pending_updates": False})
