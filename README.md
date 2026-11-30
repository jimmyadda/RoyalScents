# Royal Scents

The repository contains two independently deployable services:

| Folder | Railway service | Responsibility |
| --- | --- | --- |
| `webapp/` | Web app | Storefront, admin, customers and the only SQLite/database access |
| `TelegramBot/` | Telegram bot | Telegram webhook and messages; accesses store data only through the web app API |

Each folder has its own dependencies, environment example and Railway configuration. Set each Railway service's Root Directory to its matching folder.

The web catalog keeps search, gender and brand filters. Category buttons are intentionally not displayed because the imported item data does not provide a reliable category value.
