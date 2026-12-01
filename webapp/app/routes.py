import json
import re
import secrets
import time
from functools import wraps


import requests
from authlib.integrations.base_client import OAuthError
from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)

from .commands import GENDERS
from .handlers import auth, bot_service, delivery, geocoding, maintenance, shop, telegram_links
from .handlers.outbox import send_pending
from .mail import send
from .perfume_descriptions import DESCRIPTIONS

pages = Blueprint("pages", __name__)


def cart_id():
    if "cart" not in session:
        session["cart"] = secrets.token_urlsafe(24)
    return session["cart"]


@pages.app_context_processor
def admin_navigation():
    return {"can_manage_orders": delivery.can_manage(session.get("client"), current_app.config["ADMIN_EMAILS"])}


@pages.app_template_filter("ils")
def ils(cents):
    return f"₪{cents / 100:,.2f}".removesuffix(".00")


@pages.get("/")
def home():
    rows = shop.catalog()
    return render_template("home.html", products=rows,
                           genders=GENDERS, brands=sorted({row["inspired_brand"] for row in rows if row["inspired_brand"]}, key=str.casefold),
                           fragrance_price=shop.FRAGRANCE_PRICE, pair_price=shop.PAIR_PRICE,
                           count=sum(row["quantity"] for row in shop.read_cart(cart_id())))


@pages.get("/perfume/<int:item_id>")
def perfume(item_id):
    if not 0 < item_id < 2**63:
        abort(404)
    product, source = shop.product_details(item_id)
    if product is None:
        abort(404)
    metadata = json.loads(source) if source else {}
    description = DESCRIPTIONS.get(product["fragrance_source_id"] or product["sku"], ())
    return render_template("perfume.html", product=product, description=description,
                           year=metadata.get("year"), gender_label=GENDERS.get(product["gender"]),
                           fragrance_price=shop.FRAGRANCE_PRICE, pair_price=shop.PAIR_PRICE,
                           count=sum(line["quantity"] for line in shop.read_cart(cart_id())))


@pages.get("/bag")
def bag():
    lines = shop.read_cart(cart_id())
    subtotal, discount = shop.cart_totals(lines)
    return render_template("bag.html", lines=lines, google=bool(google_client()),
                           subtotal=subtotal, discount=discount, total=subtotal - discount, pair_price=shop.PAIR_PRICE,
                           fulfillment_options=delivery.OPTIONS, count=sum(row["quantity"] for row in lines))


@pages.post("/bag/change")
def change():
    item = request.form.get("item", type=int)
    delta = request.form.get("delta", type=int)
    if not item or delta not in (-1, 1):
        abort(400)
    ajax = request.headers.get("X-Requested-With") == "RoyalScents"
    try:
        count = shop.change_cart(cart_id(), session.get("client"), item, delta)
    except ValueError as error:
        if ajax:
            return jsonify(error=str(error)), 409
        flash(str(error))
    else:
        if ajax:
            return jsonify(count=count)
        flash("סל הקניות עודכן.")
    if request.form.get("detail") == "1":
        return redirect(url_for("pages.perfume", item_id=item), 303)
    return redirect(url_for("pages.bag" if request.form.get("bag") else "pages.home"), 303)


def google_client():
    return current_app.extensions["authlib.integrations.flask_client"].create_client("google")


@pages.get("/login")
def login():
    if session.get("client"):
        return redirect(session.pop("admin_next", None) or url_for("pages.bag"))
    return render_template("login.html", google=bool(google_client()), challenge=session.get("challenge"))


def start_code(email, subject=None, password=None):
    try:
        issued = auth.issue(email, request.remote_addr, subject, password)
        if issued is None:
            session.pop("challenge", None)
            flash("אם הפרטים תואמים, קוד אימות יישלח למייל.")
            return redirect(url_for("pages.login"), 303)
        challenge, code = issued
        send(email, "👤 קוד האימות שלך | Royal Scents", f"קוד האימות: {code}. הקוד תקף ל־10 דקות.")
    except ValueError as error:
        flash(str(error))
    except (OSError, requests.RequestException):
        current_app.logger.exception("Verification email unavailable")
        flash("שליחת המייל אינה זמינה כרגע.")
    else:
        session["challenge"] = challenge
        flash("קוד אימות נשלח למייל." + (" במצב הדגמה הקוד מופיע במסוף Flask." if current_app.config["DEMO"] else ""))
    return redirect(url_for("pages.login"), 303)


@pages.post("/login/code")
def request_code():
    email = request.form.get("email", "").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", email):
        flash("יש להזין כתובת מייל תקינה.")
        return redirect(url_for("pages.login"), 303)
    password = request.form.get("password", "")
    if not 12 <= len(password) <= 128:
        flash("יש לבחור סיסמה באורך 12 עד 128 תווים.")
        return redirect(url_for("pages.login"), 303)
    return start_code(email, password=password)


@pages.post("/login/verify")
def verify():
    code = request.form.get("code", "").strip()
    client = auth.verify(session.get("challenge"), code) if re.fullmatch(r"[0-9]{6}", code) else None
    if not client:
        flash("הקוד שגוי או פג תוקף. אפשר לבקש קוד חדש.")
        return redirect(url_for("pages.login"), 303)
    cart = cart_id()
    destination = session.get("admin_next") or url_for("pages.bag")
    session.clear()
    session.update(client=client, cart=cart, permanent=True)
    return redirect(destination, 303)


@pages.get("/login/google")
def google():
    provider = google_client()
    if not provider:
        abort(404)
    return provider.authorize_redirect(current_app.config["PUBLIC_URL"] + url_for("pages.google_callback"))


@pages.get("/login/google/callback")
def google_callback():
    provider = google_client()
    if not provider:
        abort(404)
    try:
        info = provider.authorize_access_token()["userinfo"]
        if info.get("email_verified") is True and info.get("email") and info.get("sub"):
            return start_code(info["email"].strip().lower(), info["sub"])
    except (OAuthError, requests.RequestException, KeyError, ValueError):
        current_app.logger.warning("Google sign-in failed")
    flash("לא הצלחנו לאמת את הכניסה דרך Google.")
    return redirect(url_for("pages.login"))


@pages.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("pages.home"), 303)


@pages.post("/order")
def order():
    if not session.get("client"):
        return redirect(url_for("pages.login"), 303)
    name, address, phone = (request.form.get(field, "").strip() for field in ("name", "address", "phone"))
    method = request.form.get("fulfillment_method", "")
    if not (2 <= len(name) <= 100 and re.fullmatch(r"[+()0-9 .-]{7,30}", phone)
            and sum(char.isdigit() for char in phone) >= 7):
        flash("יש לבדוק את פרטי המשלוח ולנסות שוב.")
        return redirect(url_for("pages.bag"), 303)
    try:
        cfg = current_app.config
        destination = None
        if method == "delivery":
            destination = delivery.parse_destination(request.form.get("latitude", ""), request.form.get("longitude", ""))
        order_id, token = shop.place_order(
            cart_id(), session["client"], name, address, phone,
            bool(cfg["ORDER_ALERT_EMAIL"] or cfg["ADMIN_EMAILS"]),
            bool(cfg["TELEGRAM_ADMIN_ALERTS"] and cfg["TELEGRAM_SERVICE_URL"]), fulfillment_method=method, destination=destination
        )
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("pages.bag"), 303)
    session.pop("cart", None)
    if method == "delivery" and destination is None and cfg["GEOCODING_URL"]:
        geocoding.fill_destination(order_id)
    send_pending(order_id)
    bot_service.notify_customer(order_id)
    flash("ההזמנה התקבלה.")
    return redirect(url_for("pages.track", token=token), 303)


@pages.get("/track/<token>")
def track(token):
    row = delivery.tracking(token)
    if not row:
        abort(404)
    method = row["fulfillment_method"]
    return render_template("track.html", order=row, status=row["status"], steps=delivery.order_steps(method),
                           token=token, method_label=delivery.OPTIONS[method][0])


@pages.get("/track/<token>/position")
def position(token):
    row = delivery.tracking(token)
    if not row:
        abort(404)
    payload = {"status": row["status"], "courier": None, "destination": None, "route": None}
    max_age = 45 if row["driver_id"] is not None else 300
    if row["fulfillment_method"] == "pickup" or row["status"] != "out_for_delivery" or not row["courier_at"] or row["courier_at"] < time.time() - max_age:
        return jsonify(payload)
    payload["courier"] = [row["courier_lat"], row["courier_lon"]]
    if row["destination_lat"] is not None:
        payload["destination"] = [row["destination_lat"], row["destination_lon"]]
        routing = current_app.config["ROUTING_URL"]
        if routing:
            start, end = payload["courier"], payload["destination"]
            url = f"{routing}/route/v1/driving/{start[1]},{start[0]};{end[1]},{end[0]}"
            try:
                resp = requests.get(url, params={"overview": "simplified", "geometries": "geojson"}, timeout=3)
                resp.raise_for_status()
                payload["route"] = resp.json()["routes"][0]["geometry"]
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
                current_app.logger.warning("Delivery route temporarily unavailable")
    return jsonify(payload)


@pages.post("/api/courier/position")
def courier():
    key = current_app.config["COURIER_API_KEY"]
    header = request.headers.get("Authorization", "")
    if not key or not secrets.compare_digest(header.encode(), f"Bearer {key}".encode()):
        abort(401)
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    order_id, lat, lon = (data.get(field) for field in ("order_id", "latitude", "longitude"))
    if type(order_id) is not int or not 0 < order_id < 2**63:
        abort(400)
    if type(lat) not in (int, float) or type(lon) not in (int, float) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        abort(400)
    if not delivery.update_position(order_id, lat, lon):
        abort(409, "Order is not out for delivery.")
    return "", 204


def internal_required(view):
    @wraps(view)
    def protected(*args, **kwargs):
        secret = current_app.config["INTERNAL_API_SECRET"]
        header = request.headers.get("Authorization", "")
        if not secret or not secrets.compare_digest(header.encode(), f"Bearer {secret}".encode()):
            abort(401)
        return view(*args, **kwargs)
    return protected


@pages.post("/internal/telegram/link/consume")
@internal_required
def telegram_internal_consume():
    data = request.get_json(silent=True) or {}
    try:
        role, target_id = telegram_links.consume(data.get("token", ""), data.get("telegram_user_id"), data.get("chat_id"))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(role=role, target_id=target_id)


@pages.get("/internal/telegram/account/<int:telegram_user_id>")
@internal_required
def telegram_internal_account(telegram_user_id):
    account = telegram_links.account_by_telegram_user(telegram_user_id)
    return (jsonify(role=account["role"], target_id=account["target_id"]) if account else ("", 404))


@pages.get("/internal/telegram/customers/<int:telegram_user_id>/orders")
@internal_required
def telegram_internal_customer_orders(telegram_user_id):
    base = current_app.config["PUBLIC_URL"]
    rows = [{"id": row["id"], "status": delivery.status_label(row["fulfillment_method"], row["status"]),
             "total": ils(row["total"]), "url": f"{base}/track/{row['token']}"}
            for row in telegram_links.customer_orders(telegram_user_id)]
    return jsonify(orders=rows)


@pages.get("/internal/telegram/drivers/<int:telegram_user_id>/deliveries")
@internal_required
def telegram_internal_driver_deliveries(telegram_user_id):
    base = current_app.config["PUBLIC_URL"]
    rows = [{"id": row["id"], "name": row["name"], "address": row["address"],
             "url": f"{base}/driver/{row['driver_token']}"}
            for row in telegram_links.driver_deliveries(telegram_user_id)]
    return jsonify(deliveries=rows)


@pages.get("/internal/telegram/orders/<int:order_id>/customer")
@internal_required
def telegram_internal_customer_notification(order_id):
    row = telegram_links.customer_notification(order_id)
    if not row:
        return "", 404
    return jsonify(chat_id=row["chat_id"], id=row["id"],
                   status=delivery.status_label(row["fulfillment_method"], row["status"]),
                   url=f"{current_app.config['PUBLIC_URL']}/track/{row['token']}")


@pages.get("/internal/telegram/orders/<int:order_id>/driver")
@internal_required
def telegram_internal_driver_notification(order_id):
    row = telegram_links.driver_notification(order_id)
    if not row:
        return "", 404
    return jsonify(chat_id=row["chat_id"], id=row["id"], name=row["name"], address=row["address"],
                   url=f"{current_app.config['PUBLIC_URL']}/driver/{row['driver_token']}")


def admin_required(view):
    @wraps(view)
    def protected(*args, **kwargs):
        client = session.get("client")
        if not client:
            if request.method == "GET":
                session["admin_next"] = request.path
            return redirect(url_for("pages.login"), 303)
        if not delivery.can_manage(client, current_app.config["ADMIN_EMAILS"]):
            abort(403)
        return view(*args, **kwargs)
    return protected


@pages.get("/admin")
@admin_required
def admin_dashboard():
    return render_template("admin_dashboard.html")


@pages.route("/admin/test-data", methods=["GET", "POST"])
@admin_required
def admin_test_data():
    if request.method == "POST":
        if request.form.get("confirmation", "").strip() != "DELETE":
            flash("יש להקליד DELETE כדי לאשר את מחיקת נתוני הבדיקה.")
        else:
            deleted = maintenance.clear_test_data()
            session.pop("cart", None)
            flash("נתוני הבדיקה נמחקו: " + ", ".join(f"{label} {count}" for label, count in deleted.items()) + ".")
            return redirect(url_for("pages.admin_test_data"), 303)
    return render_template("admin_test_data.html", counts=maintenance.test_data_counts())


@pages.get("/admin/orders")
@admin_required
def admin_orders():
    status = request.args.get("status", "")
    if status not in delivery.STATUSES:
        status = ""
    search = request.args.get("q", "").strip()[:120]
    page = min(max(1, request.args.get("page", 1, type=int)), 100_000_000)
    rows, pages_count = delivery.orders_for_admin(status, search, page)
    if page > max(1, pages_count):
        return redirect(url_for("pages.admin_orders", status=status, q=search, page=max(1, pages_count)))
    return render_template("admin_orders.html", orders=rows, statuses=delivery.STATUSES,
                           pickup_steps=delivery.order_steps("pickup"), status_label=delivery.status_label, status=status,
                           search=search, page=page, pages_count=pages_count)


@pages.get("/admin/orders/<int:order_id>")
@admin_required
def admin_order(order_id):
    row, lines = delivery.order_for_admin(order_id)
    if not row:
        abort(404)
    labels = delivery.order_steps(row["fulfillment_method"])
    steps = list(labels)
    index = steps.index(row["status"]) if row["status"] in steps else -1
    following = steps[index + 1] if index >= 0 and index + 1 < len(steps) else None
    return render_template("admin_order.html", order=row, lines=lines, steps=labels,
                           following=following, status_label=delivery.status_label(row["fulfillment_method"], row["status"]),
                           method_label=delivery.OPTIONS[row["fulfillment_method"]][0],
                           drivers=delivery.drivers(), public_url=current_app.config["PUBLIC_URL"],
                           geocoding_configured=bool(current_app.config["GEOCODING_URL"]))


@pages.post("/admin/orders/<int:order_id>")
@admin_required
def admin_update(order_id):
    status = request.form.get("status", "")
    try:
        if status not in delivery.STEPS:
            raise ValueError("יש לבחור שלב תקין.")
        destination = delivery.parse_destination(request.form.get("latitude", ""), request.form.get("longitude", ""))
        delivery.advance(order_id, status, destination)
    except ValueError as error:
        flash(str(error))
    else:
        flash("ההזמנה עודכנה.")
        bot_service.notify_customer(order_id)
    return redirect(url_for("pages.admin_order", order_id=order_id), 303)


@pages.post("/admin/orders/<int:order_id>/destination")
@admin_required
def admin_destination(order_id):
    if not 0 < order_id < 2**63:
        abort(404)
    result = geocoding.fill_destination(order_id)
    messages = {
        "updated": "נקודת היעד עודכנה לפי כתובת הלקוח.",
        "existing": "נקודת יעד כבר שמורה להזמנה.",
        "not_applicable": "אין כתובת משלוח להזמנה זו.",
        "unconfigured": "שירות איתור כתובות טרם הוגדר בשרת.",
        "unavailable": "שירות איתור הכתובות אינו זמין כרגע. אפשר לנסות שוב או להזין יעד ידנית.",
        "no_match": "לא נמצא יעד חד־משמעי לכתובת. יש לבדוק את הכתובת ולהזין יעד ידנית במידת הצורך.",
    }
    flash(messages[result])
    return redirect(url_for("pages.admin_order", order_id=order_id), 303)


@pages.post("/admin/orders/<int:order_id>/notifications")
@admin_required
def admin_retry(order_id):
    if not delivery.order_for_admin(order_id)[0]:
        abort(404)
    flash("חלק מההתראות עדיין ממתינות לשליחה." if send_pending(order_id) else "בדיקת ההתראות הסתיימה.")
    return redirect(url_for("pages.admin_order", order_id=order_id), 303)


@pages.route("/admin/inventory", methods=["GET", "POST"])
@admin_required
def admin_inventory():
    item_id = request.values.get("item", type=int)
    if request.method == "POST":
        item_id = request.form.get("item", type=int)
        quantity = request.form.get("quantity", type=int)
        size_ml = request.form.get("size_ml", type=int)
        if item_id is None or not 0 < item_id < 2**63 or quantity is None or not 1 <= quantity <= 100000:
            flash("יש לבחור בושם ולהזין כמות בין 1 ל־100,000.")
        else:
            try:
                shop.add_inventory(item_id, quantity, size_ml)
            except ValueError as error:
                flash(str(error))
            else:
                flash(f"נוספו {quantity} יחידות למלאי.")
        return redirect(url_for("pages.admin_inventory", item=item_id), 303)
    return render_template("admin_inventory.html", products=shop.inventory_items(), selected=item_id)


@pages.get("/my-orders")
def my_orders():
    client = session.get("client")
    if not client:
        session["admin_next"] = url_for("pages.my_orders")
        return redirect(url_for("pages.login"), 303)
    return render_template("my_orders.html", orders=delivery.customer_orders(client),
                           status_label=delivery.status_label,
                           telegram_account=telegram_links.client_account(client),
                           telegram_configured=bot_service.configured())


@pages.post("/my-orders/telegram/connect")
def connect_customer_telegram():
    client = session.get("client")
    if not client:
        return redirect(url_for("pages.login"), 303)
    if not bot_service.configured():
        flash("חיבור Telegram עדיין לא הוגדר בחנות.")
        return redirect(url_for("pages.my_orders"), 303)
    token = telegram_links.create("client", client)
    return redirect(bot_service.bot_link(token), 303)


@pages.post("/my-orders/telegram/disconnect")
def disconnect_customer_telegram():
    client = session.get("client")
    if not client:
        return redirect(url_for("pages.login"), 303)
    telegram_links.disconnect_client(client)
    flash("החיבור ל־Telegram נותק.")
    return redirect(url_for("pages.my_orders"), 303)


@pages.get("/my-orders/<int:order_id>")
def my_order(order_id):
    client = session.get("client")
    if not client:
        session["admin_next"] = url_for("pages.my_order", order_id=order_id)
        return redirect(url_for("pages.login"), 303)
    row = delivery.customer_order(client, order_id) if 0 < order_id < 2**63 else None
    if not row:
        abort(404)
    return redirect(url_for("pages.track", token=row["token"]))


@pages.post("/my-orders/<int:order_id>/cancel")
def cancel_my_order(order_id):
    client = session.get("client")
    if not client:
        session["admin_next"] = url_for("pages.my_orders")
        return redirect(url_for("pages.login"), 303)
    if not 0 < order_id < 2**63:
        abort(404)
    try:
        delivery.cancel_customer_order(client, order_id)
    except LookupError:
        abort(404)
    except ValueError as error:
        flash(str(error))
    else:
        flash("ההזמנה בוטלה והמלאי עודכן.")
        bot_service.notify_customer(order_id)
    return redirect(url_for("pages.my_orders"), 303)


@pages.route("/admin/drivers", methods=["GET", "POST"])
@admin_required
def admin_drivers():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        if 2 <= len(name) <= 100 and re.fullmatch(r"[+()0-9 .-]{7,30}", phone) and sum(c.isdigit() for c in phone) >= 7:
            delivery.add_driver(name, phone)
            flash("הנהג נוסף.")
        else:
            flash("יש להזין שם ומספר טלפון תקינים.")
        return redirect(url_for("pages.admin_drivers"), 303)
    return render_template("admin_drivers.html", drivers=telegram_links.driver_rows(),
                           telegram_configured=bot_service.configured())


@pages.post("/admin/drivers/<int:driver_id>/telegram-invite")
@admin_required
def admin_driver_telegram_invite(driver_id):
    if not bot_service.configured():
        flash("יש להגדיר תחילה את בוט Telegram.")
        return redirect(url_for("pages.admin_drivers"), 303)
    try:
        token = telegram_links.create("driver", driver_id)
    except LookupError:
        abort(404)
    return render_template("telegram_driver_invite.html", invite_url=bot_service.bot_link(token))


@pages.post("/admin/drivers/<int:driver_id>/telegram-disconnect")
@admin_required
def admin_driver_telegram_disconnect(driver_id):
    telegram_links.disconnect_driver(driver_id)
    flash("חיבור הנהג ל־Telegram נותק.")
    return redirect(url_for("pages.admin_drivers"), 303)


@pages.post("/admin/drivers/<int:driver_id>/remove")
@admin_required
def admin_remove_driver(driver_id):
    if not 0 < driver_id < 2**63:
        abort(404)
    telegram_links.disconnect_driver(driver_id)
    delivery.remove_driver(driver_id)
    flash("הנהג הוסר. קישורי השיתוף שלו בוטלו.")
    return redirect(url_for("pages.admin_drivers"), 303)


@pages.post("/admin/orders/<int:order_id>/driver")
@admin_required
def admin_assign_driver(order_id):
    value = request.form.get("driver_id")
    driver_id = request.form.get("driver_id", type=int)
    if not 0 < order_id < 2**63:
        abort(404)
    if value != "" and (driver_id is None or not 0 < driver_id < 2**63):
        abort(400)
    try:
        delivery.assign_driver(order_id, driver_id)
    except ValueError as error:
        flash(str(error))
    else:
        flash("שיוך הנהג עודכן.")
        if driver_id is not None:
            bot_service.notify_driver(order_id)
    return redirect(url_for("pages.admin_order", order_id=order_id), 303)


@pages.get("/driver/<token>")
def driver_share(token):
    row = delivery.driver_order(token)
    if not row:
        abort(404)
    return render_template("driver_share.html", order=row, token=token)


@pages.post("/api/driver/<token>/position")
def driver_position(token):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    if data.get("stop") is True:
        delivery.driver_position(token, None, None)
        return "", 204
    lat, lon = data.get("latitude"), data.get("longitude")
    if type(lat) not in (int, float) or type(lon) not in (int, float) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        abort(400)
    if not delivery.driver_position(token, lat, lon):
        abort(409)
    return "", 204
