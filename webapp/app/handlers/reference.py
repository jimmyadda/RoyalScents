import csv
import json

from .db import connection

FRAGRANCE_PRICE = 7999
PAIR_PRICE = 14900

GENDERS = {
    "gender_for_women": "women",
    "gender_for_men": "men",
    "gender_for_women_and_men": "unisex",
}


def read_rows(path, key, required):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="|", strict=True)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not {key, "name", *required}.issubset(fields):
            raise ValueError(f"{path}: invalid reference CSV headers.")
        seen = set()
        rows = []
        for row in reader:
            identifier = (row.get(key) or "").strip()
            if None in row or None in row.values() or not identifier or not (row.get("name") or "").strip():
                raise ValueError(f"{path}:{reader.line_num}: incomplete reference row.")
            if identifier in seen:
                raise ValueError(f"{path}:{reader.line_num}: duplicate ID {identifier}.")
            seen.add(identifier)
            rows.append(row)
        return rows


def link_items(db):
    db.execute("""
        UPDATE items SET inspired_brand_id=(
            SELECT CASE WHEN count(*)=1 THEN min(b.id) END
            FROM brands b WHERE b.name = trim(items.inspired_brand) COLLATE NOCASE
        ) WHERE fragrance_source_id IS NULL
    """)



def import_reference(brands_path, fragrances_path):
    brands = {}
    for row in read_rows(brands_path, "id", ("country", "website")):
        brands[row["id"].strip()] = (
            row["name"].strip(), row["country"].strip(), row["website"].strip(),
            json.dumps(row, ensure_ascii=False),
        )
    fragrances = []
    extra = {}
    for row in read_rows(fragrances_path, "pid", ("brand", "gender", "year", "main_photo")):
        name, separator, brand_id = (value.strip() for value in row["brand"].rpartition(";"))
        if not separator or not brand_id or not name:
            raise ValueError(f"Fragrance {row['pid']} has no valid brand reference.")
        if brand_id not in brands:
            if brand_id in extra and extra[brand_id] != name:
                raise ValueError(f"Conflicting names for brand {brand_id}.")
            extra[brand_id] = name
        try:
            year = int(row["year"]) if row["year"].strip() else None
        except ValueError:
            raise ValueError(f"Fragrance {row['pid']} has an invalid year.") from None
        fragrances.append((
            row["pid"].strip(), brand_id, row["name"].strip(), year,
            GENDERS.get(row["gender"].strip(), ""), row["main_photo"].strip(),
            json.dumps(row, ensure_ascii=False),
        ))

    with connection(write=True) as db:
        db.executemany("""INSERT INTO brands(id,name,country,website,source_data) VALUES (?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name,country=excluded.country,
            website=excluded.website,source_data=excluded.source_data""",
                       ((identifier, *values) for identifier, values in brands.items()))
        db.executemany("INSERT INTO brands(id,name) VALUES (?,?) ON CONFLICT(id) DO NOTHING", extra.items())
        save_fragrances(db, fragrances)
        link_items(db)
    return len(brands), len(extra), len(fragrances)


def save_fragrances(db, fragrances):
    if not fragrances:
        return
    category = "בשמים"
    db.execute("INSERT OR IGNORE INTO items_cat(name) VALUES (?)", (category,))
    category_id = db.execute("SELECT id FROM items_cat WHERE name=?", (category,)).fetchone()[0]
    for source_id, brand_id, name, _year, gender, image, data in fragrances:
        brand = db.execute("SELECT name FROM brands WHERE id=?", (brand_id,)).fetchone()["name"]
        existing = db.execute("SELECT id FROM items WHERE fragrance_source_id=?", (source_id,)).fetchone()
        if existing:
            db.execute("UPDATE items SET fragrance_source_data=? WHERE id=?", (data, existing["id"]))
            continue
        sku = f"FRAG-{source_id}"
        while db.execute("SELECT 1 FROM items WHERE sku=?", (sku,)).fetchone():
            sku += "-CSV"
        # Existing SQLite schemas require a positive size. Hide the placeholder until a real size is supplied.
        item_id = db.execute("""INSERT INTO items
            (sku,name,notes,size_ml,price,category_id,image,gender,inspired_brand,inspired_brand_id,
             fragrance_source_id,fragrance_source_data,size_pending)
            VALUES (?,?,'',1,?,?,?,?,?,?,?,?,1)""",
            (sku, name, FRAGRANCE_PRICE, category_id, image if image.startswith("https://") else "", gender, brand,
             brand_id, source_id, data)).lastrowid
        db.execute("INSERT INTO inventory(item_id,quantity) VALUES (?,0)", (item_id,))


def migrate_fragrances(db):
    legacy = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fragrances'").fetchone()
    if not legacy:
        return
    rows = db.execute("SELECT id,brand_id,name,year,gender,image_url,source_data FROM fragrances").fetchall()
    save_fragrances(db, rows)
    if any(row["name"] == "inspired_fragrance_id" for row in db.execute("PRAGMA table_info(items)")):
        db.execute("ALTER TABLE items DROP COLUMN inspired_fragrance_id")
    db.execute("DROP TABLE fragrances")
