# Ori Perfumes

A mobile-first Flask storefront with a fragrance catalog, bag, verified checkout and order tracking. It uses SQLite and has no payment integration. All custom styling is in `app/static/main.css`.

## Open in VS Code

Unzip the archive and open the **OriPerfumes** folder. Use Python 3.11+ with SQLite 3.38+.

### Windows PowerShell

```powershell
py -3 -m venv .venv
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app.server init-db --demo-data
.\.venv\Scripts\python.exe -m flask --app app.server run
```

### macOS and Linux

```bash
python3 -m venv .venv
cp .env.example .env
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app app.server init-db --demo-data
.venv/bin/python -m flask --app app.server run
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Add a sample fragrance, open the bag and enter a test email and a password of at least 12 characters. The verification code and confirmation email appear in the Flask terminal in demo mode. Keep demo mode local and use fictional customer details. For a home-screen icon on iOS, use Safari’s Share → Add to Home Screen on the deployed HTTPS address.

The storefront and admin interface are Hebrew RTL, and prices are in ILS. Sample product names and inspiration pairings are illustrative. The product illustration is a placeholder for catalog entries without an image.

## Import your Excel catalog

Use a fresh database when switching from the sample catalog. The importer reads the active sheet of an `.xlsx` workbook and expects these headers:

| sku | name | notes | size_ml | price_ils | category | stock | image_url |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ORI-101 | Amber Rose | Amber · Rose | 50 | 289.00 | Warm | 24 | |

Use a stable SKU and numeric cells for size, price and stock. HTTPS product image URLs are optional. The storefront can also read these optional headers:

| Header | Example |
| --- | --- |
| `gender` | `women`, `men`, `unisex` (or נשים, גברים, יוניסקס) |
| `inspired_name` | Bleu de Chanel |
| `inspired_brand` | Chanel |

The same search field matches product names, inspiration names, brands and notes. Gender and brand filters can be combined. An item without a gender or brand appears in the unfiltered catalog. Prices are in shekels in Excel and stored in agorot. The import validates all rows before writing, upserts by SKU and sets inventory to the supplied stock count. Run stock imports while checkout is paused so a spreadsheet snapshot does not overwrite stock changes from orders. SKUs omitted from the file remain as they were.

```bash
python -m flask --app app.server init-db
python -m flask --app app.server import-xlsx perfumes.xlsx
python -m flask --app app.server promotion ORI-101 15 48
```

## Connect live services

- Set `ORI_DEMO=0`, a permanent random `SECRET_KEY` of at least 32 characters and the HTTPS `PUBLIC_URL`. Use a production WSGI host and persistent storage for `DATABASE`. Run `init-db` once for the live database. Protect the database file and back it up using SQLite-aware backups.
- Set the SMTP variables in `.env`. Port 587 uses STARTTLS. Set `SMTP_SSL=1` for implicit TLS, commonly on port 465. The SMTP sender must be accepted by your mail provider. Orders survive mail errors. Schedule `python -m flask --app app.server send-pending` to retry pending confirmations. A retry can duplicate an email if SMTP accepted it before the app could record success.
- For Google, create a web OAuth client and set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Register the exact callback `PUBLIC_URL/login/google/callback`, for example `https://shop.example.com/login/google/callback`. See [Google’s OAuth setup](https://developers.google.com/identity/protocols/oauth2/web-server). Google sign-in requires a follow-up email code. Using the same Google mailbox for that code adds a verification step but does not provide a separate factor if the mailbox session is already accessible. The password option uses a password plus an emailed code. Telegram in this starter is used for administrator order alerts. Password recovery is outside this starter.
- Use `/admin/orders` or the CLI to view and fulfill orders. The customer receives a private tracking link. Anyone with the link can see status and, during delivery, the courier and destination coordinates. Treat the link as confidential.
- Configure a private OSRM-compatible routing base URL using `ROUTING_URL` to draw the driving route. Map tiles use OpenStreetMap; review its [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and configure a suitable provider as traffic grows. Set `GEOCODING_URL` to the full HTTPS `/search` endpoint of a private Nominatim-compatible service to resolve Israeli delivery addresses at checkout. Use a service authorized to receive customer addresses. The public OpenStreetMap Nominatim endpoint is excluded. For an existing order without coordinates, use the address lookup button in admin. If the address is ambiguous or the service is unavailable, the order still goes through and the administrator can enter the destination manually.

```bash
python -m flask --app app.server orders
python -m flask --app app.server orders --order-id 1
python -m flask --app app.server order-status 1 packing
python -m flask --app app.server order-status 1 out_for_delivery --destination 32.6850 34.9420
python -m flask --app app.server order-status 1 delivered
```

### Courier integration

The starter accepts position updates from an authenticated courier backend. Keep `COURIER_API_KEY` on the courier backend or adapter. A provider that only exposes a pull API will need an adapter to fetch its coordinates and send this payload.

```http
POST /api/courier/position
Authorization: Bearer <COURIER_API_KEY>
Content-Type: application/json

{"order_id":1,"latitude":32.6912,"longitude":34.9387}
```

The endpoint returns `204` when accepted. Send updates while the order is out for delivery. The tracking page polls every 15 seconds, hides positions after five minutes without updates and stops showing the map when delivered. Without destination coordinates or a routing service, the page can still show a courier marker. Live Google, SMTP, courier and routing behavior depends on the service configuration.

## Project layout

| Path | Purpose |
| --- | --- |
| `app/server.py` | Flask factory, configuration and request protection |
| `app/routes.py` | HTTP routes and checkout orchestration |
| `app/handlers/db.py` and `schema.sql` | SQLite connection and schema |
| `app/handlers/shop.py` | Catalog, cart and transactional stock/order writes |
| `app/handlers/auth.py` | Login challenges, password verification and rate limits |
| `app/handlers/delivery.py` | Order status and courier position storage |
| `app/mail.py` and `app/handlers/outbox.py` | SMTP and confirmation retries |
| `app/commands.py` | Database setup, Excel import and operator commands |
| `app/templates/` | Server-rendered storefront and checkout |
| `app/static/` | Main CSS, JavaScript, artwork and web app manifest |

## Admin access and order alerts

Set these in `.env` and restart Flask:

| Setting | Purpose |
| --- | --- |
| `ADMIN_EMAILS` | Comma-separated email addresses permitted to manage orders |
| `ORDER_ALERT_EMAIL` | Recipient for administrator email alerts |
| `TELEGRAM_BOT_USERNAME` | Bot username without the leading `@` |
| `TELEGRAM_SERVICE_URL` | Private URL of the separately deployed TelegramBot service |
| `INTERNAL_API_SECRET` | Shared secret, identical in both Railway services |
| `TELEGRAM_ADMIN_ALERTS` | Set to `1` to forward new-order alerts through TelegramBot |

## Telegram customers and drivers

Email remains the primary account identity. Telegram accounts are linked with single-use, 15-minute deep links created only after a customer signs in or an administrator selects a driver. Telegram usernames, typed email addresses and phone numbers are never used as identity proof.

The Telegram bot is deployed separately from `../TelegramBot` and never connects directly to SQLite. Set these variables in the web service:

| Setting | Purpose |
| --- | --- |
| `TELEGRAM_BOT_USERNAME` | Bot username without the leading `@` |
| `TELEGRAM_SERVICE_URL` | Private URL of the TelegramBot service |
| `INTERNAL_API_SECRET` | Shared random secret used for internal API requests |

Initialize the database in this service. Register the webhook from the TelegramBot service after both services are deployed:

```bash
python -m flask --app app.server init-db
```

Customers connect from **My Orders** and can use `/orders` in the bot. Administrators create a driver invitation from **Admin Panel → Drivers**. Drivers can use `/deliveries`; each assigned delivery opens the existing secure driver web page, where browser geolocation performs the actual location sharing. Reassigning, removing or completing a delivery invalidates or disables the previous driver flow. Use `telegram-webhook --remove` before changing bots or permanently disabling the integration.

Account-link persistence and all database access stay in `app/handlers/telegram_links.py`. `app/handlers/bot_service.py` communicates with the TelegramBot service over the authenticated internal API.

## Accessibility toolbar

The site includes a built-in, site-wide accessibility toolbar with text enlargement, high contrast, grayscale, highlighted links and a readable font. Preferences remain in the visitor's browser. The toolbar supplements semantic HTML and keyboard support; it does not replace accessibility testing or an accessibility statement.

Open `/admin/orders` and sign in with an allowlisted address, including the email verification step. The screen lets you search and filter orders, view items and delivery details, advance fulfillment status, set destination coordinates and retry pending notifications.

At checkout the customer confirmation and each configured administrator notification are queued independently. Admin alerts include an order number and a protected dashboard link. Email, Telegram or both can be enabled for new orders. To use Telegram, start a chat with the bot or add it to the destination chat and grant it permission to send messages. See the [Telegram Bot API](https://core.telegram.org/bots/api#sendmessage). Demo mode writes email and Telegram alerts to the Flask terminal.

## Upgrade from the first ZIP

Back up your SQLite database and keep your existing `.env`. Copy the updated application files, add the new environment settings, and run `python -m flask --app app.server init-db` before restarting the app. This adds the new fields while retaining existing orders and products. Existing products have empty inspiration metadata until you reimport updated rows. Existing orders are excluded from newly enabled administrator alerts.

## Brand and fragrance CSV import

`init-db` imports the bundled pipe-delimited `data/brands.csv` and `data/fragrances.csv`. Brands are stored in `brands`. Perfumes are stored directly in `items`, linked to the brand by ID, with the original fragrance fields retained as JSON. Upgrading moves any records from the previous `fragrances` table into `items` and removes that table.

New CSV items start at **₪79.99**. They have zero stock and show the price in the storefront. The CSV has no bottle sizes, so the size is hidden and checkout is disabled for those items. Use `import-xlsx` with the item's `FRAG-<id>` SKU to supply its real size, price and stock when ready. A collision with an existing SKU is handled by adding a `-CSV` suffix. CSV reimports preserve product edits, stock and order history. Each pair of eligible bottles costs ₪149 (four cost ₪298). The offer applies to imported fragrances priced at ₪79.99 and does not stack with a product discount that changes the unit price.

To merge additional files with the same format, run:

```bash
python -m flask --app app.server import-reference path/to/brands.csv path/to/fragrances.csv
```

## Pickup and delivery

Checkout offers free pickup from the store in Atlit or home delivery for ₪25. Pickup requires a name and phone. Delivery also requires an address. The fee is added after product discounts and saved with the order. Pickup orders use pickup status labels and have no courier map. Existing orders keep their original totals when you upgrade. Run `init-db` to apply the database migration.

## Inventory and product details

Sign in as an admin and open `/admin/inventory` from the orders page. Select a perfume and enter the number of units to add. If the perfume has no bottle size yet, enter its volume in mL. The page shows the updated stock after saving.

Click any catalog card to see the perfume details and, when stocked, add it to the cart. Each product also has a direct detail page.

## Drivers and customer order tracking

Run `init-db` to upgrade the database. Customers sign in and open `/my-orders` to view their own orders and track their status. Existing tracking links in confirmation emails continue to work. Admins enter order management from the admin-only link within My Orders or directly at `/admin/orders`.

Add drivers at `/admin/drivers`, then select a driver on the relevant order and send the generated order-specific link to the driver. Set the order status to out for delivery. The driver opens the link on their phone, grants location access and keeps the page open while sharing. Use HTTPS in production. The customer tracking map uses the driver's device coordinates and hides stale positions. Changing the assignment or removing a driver revokes their previous link. Delivered orders stop accepting location updates.

## Delivery pins on Railway

Customers can optionally mark their delivery entrance in checkout or use their phone location. Admins can add or correct the pin on the order page, then save the update. The point is stored in the existing destination columns; this feature requires no schema migration. If the customer skips the pin, staff can set it later.

In Railway Variables, remove or leave `GEOCODING_URL` empty to keep address lookup disabled. Remove or leave `ROUTING_URL` empty to show driver and destination markers without sending their coordinates to a route provider. The map loads OpenStreetMap tiles for the area being viewed. `PUBLIC_URL` should be your public HTTPS shop URL. The phone location button is offered in secure browser contexts.

## Order status steps

For delivery, use Received → Packing → Left warehouse → Out for delivery → Delivered. Driver location sharing starts at Out for delivery. Pickup orders continue to use Ready for pickup after Packing. Run `init-db` once to enable the new warehouse status in an existing SQLite database.
