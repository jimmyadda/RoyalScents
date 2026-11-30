PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS items_cat (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY, sku TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  notes TEXT NOT NULL, size_ml INTEGER NOT NULL CHECK(size_ml > 0),
  price INTEGER NOT NULL CHECK(price >= 0), category_id INTEGER NOT NULL REFERENCES items_cat(id),
  image TEXT NOT NULL DEFAULT '', gender TEXT NOT NULL DEFAULT '',
  inspired_name TEXT NOT NULL DEFAULT '', inspired_brand TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS inventory (
  item_id INTEGER PRIMARY KEY REFERENCES items(id), quantity INTEGER NOT NULL CHECK(quantity >= 0)
);
CREATE TABLE IF NOT EXISTS promotions (
  item_id INTEGER PRIMARY KEY REFERENCES items(id),
  percent INTEGER NOT NULL CHECK(percent BETWEEN 1 AND 99),
  starts_at INTEGER NOT NULL, ends_at INTEGER NOT NULL CHECK(ends_at > starts_at)
);
CREATE TABLE IF NOT EXISTS clients (
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, google_sub TEXT UNIQUE, password_hash TEXT
);
CREATE TABLE IF NOT EXISTS carts (
  id TEXT PRIMARY KEY, client_id INTEGER REFERENCES clients(id)
);
CREATE TABLE IF NOT EXISTS cart_items (
  cart_id TEXT NOT NULL REFERENCES carts(id), item_id INTEGER NOT NULL REFERENCES items(id),
  quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 99), PRIMARY KEY(cart_id,item_id)
);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
  token TEXT UNIQUE NOT NULL, cart_id TEXT UNIQUE NOT NULL REFERENCES carts(id),
  name TEXT NOT NULL, address TEXT NOT NULL, phone TEXT NOT NULL,
  total INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status TEXT NOT NULL DEFAULT 'received' CHECK(status IN ('received','packing','warehouse_departed','out_for_delivery','delivered','cancelled')),
  destination_lat REAL, destination_lon REAL, courier_lat REAL, courier_lon REAL, courier_at INTEGER
);
CREATE TABLE IF NOT EXISTS order_items (
  order_id INTEGER NOT NULL REFERENCES orders(id), item_id INTEGER NOT NULL REFERENCES items(id),
  name TEXT NOT NULL, quantity INTEGER NOT NULL, unit_price INTEGER NOT NULL, PRIMARY KEY(order_id,item_id)
);
CREATE TABLE IF NOT EXISTS login_codes (
  id TEXT PRIMARY KEY, email TEXT NOT NULL, google_sub TEXT, password_hash TEXT, digest TEXT NOT NULL,
  expires INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, consumed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS login_codes_email ON login_codes(email,expires);
CREATE TABLE IF NOT EXISTS login_limits (
  identity TEXT PRIMARY KEY, window_start INTEGER NOT NULL, count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS email_outbox (
  order_id INTEGER PRIMARY KEY REFERENCES orders(id), sent_at TEXT, admin_email_sent_at TEXT, telegram_sent_at TEXT
);

CREATE TABLE IF NOT EXISTS brands (
  id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, country TEXT NOT NULL DEFAULT '',
  website TEXT NOT NULL DEFAULT '', source_data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS brands_name ON brands(name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS drivers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  phone TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS telegram_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  token_hash TEXT UNIQUE NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('client','driver')),
  target_id INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  used_at INTEGER
);
CREATE INDEX IF NOT EXISTS telegram_links_target ON telegram_links(role,target_id,expires_at);

CREATE TABLE IF NOT EXISTS telegram_accounts (
  telegram_user_id INTEGER PRIMARY KEY,
  chat_id INTEGER UNIQUE NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('client','driver')),
  target_id INTEGER NOT NULL,
  linked_at INTEGER NOT NULL,
  UNIQUE(role,target_id)
);
