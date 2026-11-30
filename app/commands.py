import csv
from pathlib import Path
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

import click
from flask import current_app

from .handlers.db import connection, initialize
from .handlers.delivery import STEPS, advance
from .handlers.outbox import send_pending
from .handlers.reference import import_reference, link_items

DEMO = (
    ("ORI-01", "Ombre d’Ambre", "ענבר · וניל · ארז", 50, 28900, "ענברי", 24, "", "unisex", "Coco Mademoiselle", "Chanel"),
    ("ORI-02", "Rose Minérale", "ורד · מאסק · פלפל ורוד", 50, 25900, "פרחוני", 24, "", "women", "Miss Dior", "Dior"),
    ("ORI-03", "Santal Nuit", "אלגום · איריס · וטיבר", 50, 31900, "עצי", 24, "", "men", "Bleu de Chanel", "Chanel"),
    ("ORI-04", "Néroli Lumière", "נרולי · ברגמוט · תה לבן", 50, 24900, "רענן", 24, "", "unisex", "Neroli Portofino", "Tom Ford"),
)
REQUIRED = ("sku", "name", "notes", "size_ml", "price_ils", "category", "stock")
OPTIONAL = ("image_url", "gender", "inspired_name", "inspired_brand")
GENDERS = {"women": "נשים", "men": "גברים", "unisex": "יוניסקס"}


def save_products(products):
    with connection(write=True) as db:
        for sku, name, notes, size, price, category, stock, image, gender, inspired_name, inspired_brand in products:
            db.execute("INSERT OR IGNORE INTO items_cat(name) VALUES (?)", (category,))
            category_id = db.execute("SELECT id FROM items_cat WHERE name=?", (category,)).fetchone()[0]
            item_id = db.execute("""INSERT INTO items(sku,name,notes,size_ml,price,category_id,image,gender,inspired_name,inspired_brand)
                VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(sku) DO UPDATE SET
                name=excluded.name,notes=excluded.notes,size_ml=excluded.size_ml,price=excluded.price,
                category_id=excluded.category_id,image=excluded.image,gender=excluded.gender,inspired_name=excluded.inspired_name,
                inspired_brand=excluded.inspired_brand,active=1,size_pending=0 RETURNING id""",
                                 (sku, name, notes, size, price, category_id, image, gender, inspired_name, inspired_brand)).fetchone()[0]
            db.execute("INSERT INTO inventory VALUES (?,?) ON CONFLICT(item_id) DO UPDATE SET quantity=excluded.quantity",
                       (item_id, stock))
        link_items(db)


def parse_product(row):
    sku, name, notes, size, price, category, stock, image, gender, inspired_name, inspired_brand = row
    sku, name, notes, category, image = (str(v).strip() if v is not None else "" for v in (sku, name, notes, category, image))
    size, price, stock = (Decimal(str(v)) for v in (size, price, stock))
    price *= 100
    if not sku or not name or not category or any(not v.is_finite() or v != v.to_integral_value() or v > 10**9
                                                   for v in (size, price, stock)):
        raise ValueError
    if size < 1 or price < 0 or stock < 0 or (image and (urlparse(image).scheme != "https" or not urlparse(image).netloc)):
        raise ValueError
    gender = str(gender or "").strip().casefold()
    gender = {label: key for key, label in GENDERS.items()}.get(gender, gender)
    if gender and gender not in GENDERS:
        raise ValueError
    return (sku, name, notes, int(size), int(price), category, int(stock), image, gender,
            str(inspired_name or "").strip(), str(inspired_brand or "").strip())


def register_commands(app):
    @app.cli.command("init-db")
    @click.option("--demo-data", is_flag=True)
    def init_db(demo_data):
        initialize()
        if demo_data:
            if not current_app.config["DEMO"]:
                raise click.ClickException("Demo products require ORI_DEMO=1.")
            with connection() as db:
                empty = not db.execute("SELECT 1 FROM items LIMIT 1").fetchone()
            if empty:
                save_products(DEMO)
        data = Path(__file__).resolve().parent.parent / "data"
        load_reference(data / "brands.csv", data / "fragrances.csv")
        click.echo("Database ready.")

    def load_reference(brands, fragrances):
        try:
            supplied, inferred, count = import_reference(brands, fragrances)
        except (OSError, ValueError, csv.Error) as error:
            raise click.ClickException(str(error)) from error
        click.echo(f"Reference import: {supplied} supplied brands, {inferred} fragrance brand references, {count} fragrances merged into items.")

    @app.cli.command("import-reference")
    @click.argument("brands", type=click.Path(exists=True, dir_okay=False))
    @click.argument("fragrances", type=click.Path(exists=True, dir_okay=False))
    def import_reference_csv(brands, fragrances):
        load_reference(brands, fragrances)

    @app.cli.command("import-xlsx")
    @click.argument("path", type=click.Path(exists=True, dir_okay=False))
    def import_xlsx(path):
        from openpyxl import load_workbook
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = workbook.active.values
            header = [str(value).strip().lower() for value in next(rows, ())]
            if len(set(header)) != len(header) or any(field not in header for field in REQUIRED):
                raise click.ClickException("Required headers: " + ", ".join(REQUIRED) + ". Optional: " + ", ".join(OPTIONAL))
            products = []
            skus = set()
            for number, row in enumerate(rows, 2):
                if all(value is None for value in row):
                    continue
                try:
                    product = parse_product([row[header.index(field)] if field in header else None for field in REQUIRED + OPTIONAL])
                    if product[0] in skus:
                        raise ValueError
                    skus.add(product[0])
                    products.append(product)
                except (ValueError, InvalidOperation, IndexError):
                    raise click.ClickException(f"Row {number} is invalid or repeats a SKU.") from None
            save_products(products)
            click.echo(f"Imported {len(products)} products.")
        finally:
            workbook.close()

    @app.cli.command("order-status")
    @click.argument("order_id", type=click.IntRange(min=1))
    @click.argument("status", type=click.Choice(list(STEPS)))
    @click.option("--destination", type=(float, float), help="Delivery address latitude and longitude.")
    def order_status(order_id, status, destination):
        if destination and not (-90 <= destination[0] <= 90 and -180 <= destination[1] <= 180):
            raise click.ClickException("Invalid destination coordinates.")
        try:
            advance(order_id, status, destination)
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        click.echo("Order updated.")

    @app.cli.command("send-pending")
    def retry_mail():
        if send_pending():
            raise click.ClickException("Some confirmations are still pending.")
        click.echo("Outbox processed.")

    @app.cli.command("promotion")
    @click.argument("sku")
    @click.argument("percent", type=click.IntRange(1, 99))
    @click.argument("hours", type=click.IntRange(1, 8760))
    def promotion(sku, percent, hours):
        with connection(write=True) as db:
            item = db.execute("SELECT id FROM items WHERE sku=?", (sku,)).fetchone()
            if not item:
                raise click.ClickException("Unknown SKU.")
            db.execute("""INSERT INTO promotions VALUES (?, ?, unixepoch(), unixepoch()+?)
                ON CONFLICT(item_id) DO UPDATE SET percent=excluded.percent,starts_at=excluded.starts_at,ends_at=excluded.ends_at""",
                       (item["id"], percent, hours * 3600))
        click.echo("Promotion active.")

    @app.cli.command("orders")
    @click.option("--order-id", type=click.IntRange(min=1))
    def orders(order_id):
        with connection() as db:
            rows = db.execute("""SELECT o.id,o.status,o.total,o.created_at,o.name,o.address,o.phone,c.email
                FROM orders o JOIN clients c ON c.id=o.client_id
                WHERE (? IS NULL OR o.id=?) ORDER BY o.id DESC LIMIT 50""", (order_id, order_id)).fetchall()
        for row in rows:
            click.echo(f"#{row['id']}  {row['status']}  ₪{row['total'] / 100:.2f}  {row['created_at']} UTC")
            if order_id:
                click.echo(f"{row['name']} | {row['address']} | {row['phone']} | {row['email']}")
                with connection() as db:
                    for item in db.execute("SELECT name,quantity FROM order_items WHERE order_id=?", (order_id,)):
                        click.echo(f"  {item['quantity']} × {item['name']}")
        if not rows:
            click.echo("No orders found.")
