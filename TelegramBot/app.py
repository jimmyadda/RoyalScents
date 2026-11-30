import os
import secrets

import click
import requests
from flask import Flask, abort, current_app, request

import bot
import telegram_api


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        TELEGRAM_BOT_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        TELEGRAM_BOT_USERNAME=os.getenv("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@"),
        TELEGRAM_WEBHOOK_SECRET=os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip(),
        TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        BOT_PUBLIC_URL=os.getenv("BOT_PUBLIC_URL", "").rstrip("/"),
        WEBAPP_INTERNAL_URL=os.getenv("WEBAPP_INTERNAL_URL", "").rstrip("/"),
        WEBAPP_PUBLIC_URL=os.getenv("WEBAPP_PUBLIC_URL", "").rstrip("/"),
        INTERNAL_API_SECRET=os.getenv("INTERNAL_API_SECRET", "").strip(),
    )
    if config:
        app.config.update(config)
    required = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_USERNAME", "TELEGRAM_WEBHOOK_SECRET",
                "BOT_PUBLIC_URL", "WEBAPP_INTERNAL_URL", "WEBAPP_PUBLIC_URL", "INTERNAL_API_SECRET")
    if any(not app.config[key] for key in required):
        raise RuntimeError("TelegramBot environment is incomplete: " + ", ".join(required))

    def internal_authorized():
        header = request.headers.get("Authorization", "")
        return secrets.compare_digest(header.encode(), f"Bearer {app.config['INTERNAL_API_SECRET']}".encode())

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/webhook")
    def webhook():
        received = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not secrets.compare_digest(received.encode(), app.config["TELEGRAM_WEBHOOK_SECRET"].encode()):
            abort(401)
        try:
            bot.process_update(request.get_json(silent=True))
        except (OSError, requests.RequestException, ValueError):
            current_app.logger.exception("Telegram webhook processing failed")
        return "", 204

    @app.post("/internal/notify/customer/<int:order_id>")
    def notify_customer(order_id):
        if not internal_authorized():
            abort(401)
        try:
            bot.notify_customer(order_id)
        except (OSError, requests.RequestException, ValueError):
            current_app.logger.exception("Customer Telegram notification failed")
            abort(503)
        return "", 204

    @app.post("/internal/notify/driver/<int:order_id>")
    def notify_driver(order_id):
        if not internal_authorized():
            abort(401)
        try:
            bot.notify_driver(order_id)
        except (OSError, requests.RequestException, ValueError):
            current_app.logger.exception("Driver Telegram notification failed")
            abort(503)
        return "", 204

    @app.post("/internal/notify/admin")
    def notify_admin():
        if not internal_authorized():
            abort(401)
        chat_id = app.config["TELEGRAM_CHAT_ID"]
        text = str((request.get_json(silent=True) or {}).get("text", ""))[:4000]
        if chat_id and text:
            try:
                telegram_api.send_message(chat_id, text)
            except (OSError, requests.RequestException, ValueError):
                current_app.logger.exception("Administrator Telegram notification failed")
                abort(503)
        return "", 204

    @app.cli.command("telegram-webhook")
    @click.option("--remove", is_flag=True)
    def telegram_webhook(remove):
        telegram_api.delete_webhook() if remove else telegram_api.set_webhook()
        click.echo("Telegram webhook removed." if remove else "Telegram webhook configured.")

    return app
