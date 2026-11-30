"""Persistence and authorization for Telegram links. No Bot API calls belong here."""

import hashlib
import secrets
import time

from .db import connection


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create(role, target_id, ttl=900):
    if role not in ("client", "driver") or not 0 < target_id < 2**63:
        raise ValueError("Invalid Telegram link target.")
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    with connection(write=True) as db:
        table = "clients" if role == "client" else "drivers"
        condition = "id=?" if role == "client" else "id=? AND active=1"
        if not db.execute(f"SELECT 1 FROM {table} WHERE {condition}", (target_id,)).fetchone():
            raise LookupError
        db.execute("DELETE FROM telegram_links WHERE role=? AND target_id=? AND used_at IS NULL", (role, target_id))
        db.execute("INSERT INTO telegram_links(token_hash,role,target_id,expires_at) VALUES (?,?,?,?)",
                   (_digest(token), role, target_id, now + ttl))
    return token


def consume(token, telegram_user_id, chat_id):
    if not token or type(telegram_user_id) is not int or type(chat_id) is not int:
        raise ValueError("Invalid Telegram link.")
    now = int(time.time())
    with connection(write=True) as db:
        link = db.execute("""SELECT id,role,target_id FROM telegram_links
            WHERE token_hash=? AND used_at IS NULL AND expires_at>=?""", (_digest(token), now)).fetchone()
        if not link:
            raise ValueError("The link is invalid or expired.")
        if link["role"] == "driver" and not db.execute(
                "SELECT 1 FROM drivers WHERE id=? AND active=1", (link["target_id"],)).fetchone():
            raise ValueError("The driver invitation is no longer active.")
        db.execute("DELETE FROM telegram_accounts WHERE telegram_user_id=? OR (role=? AND target_id=?)",
                   (telegram_user_id, link["role"], link["target_id"]))
        db.execute("INSERT INTO telegram_accounts VALUES (?,?,?,?,?)",
                   (telegram_user_id, chat_id, link["role"], link["target_id"], now))
        db.execute("UPDATE telegram_links SET used_at=? WHERE id=?", (now, link["id"]))
        return link["role"], link["target_id"]


def client_account(client_id):
    with connection() as db:
        return db.execute("SELECT telegram_user_id,chat_id,linked_at FROM telegram_accounts WHERE role='client' AND target_id=?",
                          (client_id,)).fetchone()


def disconnect_client(client_id):
    with connection(write=True) as db:
        db.execute("DELETE FROM telegram_accounts WHERE role='client' AND target_id=?", (client_id,))
        db.execute("DELETE FROM telegram_links WHERE role='client' AND target_id=? AND used_at IS NULL", (client_id,))


def driver_rows():
    with connection() as db:
        return db.execute("""SELECT d.id,d.name,d.phone,a.telegram_user_id,a.linked_at
            FROM drivers d LEFT JOIN telegram_accounts a ON a.role='driver' AND a.target_id=d.id
            WHERE d.active=1 ORDER BY d.name,d.id""").fetchall()


def disconnect_driver(driver_id):
    with connection(write=True) as db:
        db.execute("DELETE FROM telegram_accounts WHERE role='driver' AND target_id=?", (driver_id,))
        db.execute("DELETE FROM telegram_links WHERE role='driver' AND target_id=? AND used_at IS NULL", (driver_id,))


def account_by_telegram_user(telegram_user_id):
    with connection() as db:
        return db.execute("SELECT role,target_id,chat_id FROM telegram_accounts WHERE telegram_user_id=?",
                          (telegram_user_id,)).fetchone()


def customer_orders(telegram_user_id, limit=8):
    with connection() as db:
        return db.execute("""SELECT o.id,o.status,o.total,o.token,o.fulfillment_method
            FROM telegram_accounts a JOIN orders o ON o.client_id=a.target_id
            WHERE a.telegram_user_id=? AND a.role='client' ORDER BY o.id DESC LIMIT ?""",
            (telegram_user_id, limit)).fetchall()


def driver_deliveries(telegram_user_id, limit=8):
    with connection() as db:
        return db.execute("""SELECT o.id,o.status,o.driver_token,o.name,o.address
            FROM telegram_accounts a JOIN drivers d ON d.id=a.target_id AND d.active=1
            JOIN orders o ON o.driver_id=d.id
            WHERE a.telegram_user_id=? AND a.role='driver' AND o.status NOT IN ('delivered','cancelled')
            ORDER BY o.id DESC LIMIT ?""", (telegram_user_id, limit)).fetchall()


def customer_notification(order_id):
    with connection() as db:
        return db.execute("""SELECT a.chat_id,o.id,o.status,o.token,o.fulfillment_method
            FROM orders o JOIN telegram_accounts a ON a.role='client' AND a.target_id=o.client_id
            WHERE o.id=?""", (order_id,)).fetchone()


def driver_notification(order_id):
    with connection() as db:
        return db.execute("""SELECT a.chat_id,o.id,o.status,o.driver_token,o.name,o.address
            FROM orders o JOIN drivers d ON d.id=o.driver_id AND d.active=1
            JOIN telegram_accounts a ON a.role='driver' AND a.target_id=d.id
            WHERE o.id=?""", (order_id,)).fetchone()
