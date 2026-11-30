import os
import secrets
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from authlib.integrations.flask_client import OAuth
from flask import Flask, abort, request, session

from .commands import register_commands
from .routes import pages


def create_app(config=None):
    app = Flask(__name__)
    demo = os.getenv("ORI_DEMO") == "1"
    app.config.update(
        DEMO=demo, SECRET_KEY=os.getenv("SECRET_KEY") or (secrets.token_hex(32) if demo else None),
        DATABASE=os.getenv("DATABASE") or str(Path(app.instance_path) / "ori.sqlite3"),
        PUBLIC_URL=os.getenv("PUBLIC_URL", "http://127.0.0.1:5000").rstrip("/"),
        SMTP_HOST=os.getenv("SMTP_HOST"), SMTP_PORT=int(os.getenv("SMTP_PORT", "587")),
        SMTP_FROM=os.getenv("SMTP_FROM"), SMTP_USER=os.getenv("SMTP_USER"),
        SMTP_PASSWORD=os.getenv("SMTP_PASSWORD"), SMTP_SSL=os.getenv("SMTP_SSL") == "1",
        ADMIN_EMAILS=frozenset(email.strip().lower() for email in os.getenv("ADMIN_EMAILS", "").split(",") if email.strip()),
        ORDER_ALERT_EMAIL=os.getenv("ORDER_ALERT_EMAIL", "").strip(),
        TELEGRAM_BOT_USERNAME=os.getenv("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@"),
        TELEGRAM_SERVICE_URL=os.getenv("TELEGRAM_SERVICE_URL", "").rstrip("/"),
        TELEGRAM_ADMIN_ALERTS=os.getenv("TELEGRAM_ADMIN_ALERTS") == "1",
        INTERNAL_API_SECRET=os.getenv("INTERNAL_API_SECRET", "").strip(),
        COURIER_API_KEY=os.getenv("COURIER_API_KEY", ""),
        GEOCODING_URL=os.getenv("GEOCODING_URL", "").strip(),
        ROUTING_URL=os.getenv("ROUTING_URL", "").rstrip("/"),
        GOOGLE_CLIENT_ID=os.getenv("GOOGLE_CLIENT_ID"), GOOGLE_CLIENT_SECRET=os.getenv("GOOGLE_CLIENT_SECRET"),
        SESSION_COOKIE_SECURE=not demo, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12), MAX_CONTENT_LENGTH=32_768,
    )
    if config:
        app.config.update(config)
    if not app.config["DEMO"] and (
        not app.secret_key or len(app.secret_key) < 32 or urlparse(app.config["PUBLIC_URL"]).scheme != "https"
        or not app.config["SMTP_HOST"] or not app.config["SMTP_FROM"]
    ):
        raise RuntimeError("Set SECRET_KEY (32+ characters), HTTPS PUBLIC_URL, SMTP_HOST and SMTP_FROM, or enable local demo.")
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    oauth = OAuth(app)
    if app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"]:
        oauth.register("google", server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
                       client_id=app.config["GOOGLE_CLIENT_ID"], client_secret=app.config["GOOGLE_CLIENT_SECRET"],
                       client_kwargs={"scope": "openid email", "code_challenge_method": "S256"})
    app.register_blueprint(pages)
    register_commands(app)

    @app.before_request
    def protect_forms():
        if request.endpoint == "static":
            return
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        if request.method == "POST" and request.endpoint != "pages.courier" and not request.path.startswith("/internal/telegram/"):
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
            if not secrets.compare_digest(token.encode(), session["csrf"].encode()):
                abort(400, "יש לרענן את הדף ולנסות שוב.")

    @app.after_request
    def headers(response):
        response.headers["Referrer-Policy"] = "strict-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
