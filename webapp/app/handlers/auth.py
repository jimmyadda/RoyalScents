import hashlib
import hmac
import secrets
import time

from flask import current_app
from werkzeug.security import check_password_hash, generate_password_hash

from .db import connection


def _digest(challenge, code):
    return hmac.new(current_app.secret_key.encode(), (challenge + code).encode(), hashlib.sha256).hexdigest()


def issue(email, ip, subject=None, password=None):
    now = int(time.time())
    challenge, code = secrets.token_urlsafe(24), f"{secrets.randbelow(1000000):06d}"
    with connection(write=True) as db:
        for identity, limit in [(f"email:{email}", 5), (f"ip:{ip}", 20)]:
            row = db.execute("SELECT * FROM login_limits WHERE identity=?", (identity,)).fetchone()
            count = row["count"] if row and row["window_start"] > now - 900 else 0
            if count >= limit:
                raise ValueError("יותר מדי בקשות. אפשר לנסות שוב בעוד 15 דקות.")
            start = row["window_start"] if count else now
            db.execute("INSERT OR REPLACE INTO login_limits VALUES (?,?,?)", (identity, start, count + 1))
        db.execute("DELETE FROM login_codes WHERE expires < ?", (now,))
    password_hash = None
    if subject is None:
        with connection() as db:
            account = db.execute("SELECT password_hash FROM clients WHERE email=?", (email,)).fetchone()
        if account and (not account["password_hash"] or not check_password_hash(account["password_hash"], password)):
            return None
        password_hash = account["password_hash"] if account else generate_password_hash(password)
    with connection(write=True) as db:
        db.execute("INSERT INTO login_codes(id,email,google_sub,password_hash,digest,expires) VALUES (?,?,?,?,?,?)",
                   (challenge, email, subject, password_hash, _digest(challenge, code), now + 600))
    return challenge, code


def verify(challenge, code):
    with connection(write=True) as db:
        row = db.execute("SELECT * FROM login_codes WHERE id=?", (challenge,)).fetchone()
        if not row or row["consumed"] or row["expires"] < time.time() or row["attempts"] >= 5:
            return None
        db.execute("UPDATE login_codes SET attempts=attempts+1 WHERE id=?", (challenge,))
        if not hmac.compare_digest(row["digest"], _digest(challenge, code)):
            return None
        db.execute("UPDATE login_codes SET consumed=1 WHERE id=?", (challenge,))
        existing = db.execute("SELECT * FROM clients WHERE email=?", (row["email"],)).fetchone()
        if row["google_sub"]:
            linked = db.execute("SELECT email FROM clients WHERE google_sub=?", (row["google_sub"],)).fetchone()
            if (linked and linked["email"] != row["email"]) or (
                existing and existing["google_sub"] not in (None, row["google_sub"])
            ):
                return None
        if not row["google_sub"] and existing and existing["password_hash"] != row["password_hash"]:
            return None
        db.execute("""INSERT INTO clients(email,google_sub,password_hash) VALUES (?,?,?)
            ON CONFLICT(email) DO UPDATE SET google_sub=COALESCE(clients.google_sub,excluded.google_sub)""",
                   (row["email"], row["google_sub"], row["password_hash"]))
        return db.execute("SELECT id FROM clients WHERE email=?", (row["email"],)).fetchone()["id"]
