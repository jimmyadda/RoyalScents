# Royal Scents deployment checklist

## Recommended public addresses

- Store: `https://www.royalscents.net`
- Root domain: forward `https://royalscents.net` to `https://www.royalscents.net`
- Telegram service: `https://bot.royalscents.net`
- Resend sending domain: `mail.royalscents.net`

GoDaddy DNS does not support the root-domain CNAME flattening required by Railway. Keep DNS at GoDaddy by connecting `www` to Railway and using GoDaddy forwarding for the root domain. Alternatively, move the nameservers to Cloudflare and connect the apex directly.

## Railway: webapp service

In **Settings → Networking → Public Networking**, add `www.royalscents.net`. Railway will show a routing `CNAME` and an ownership-verification `TXT`. Add both records in GoDaddy exactly as Railway displays them.

Set these Variables:

```env
PUBLIC_URL=https://www.royalscents.net
RESEND_FROM=Royal Scents <orders@mail.royalscents.net>
TELEGRAM_BOT_USERNAME=RoyalScentsBot
TELEGRAM_SERVICE_URL=http://royalscents-bot.railway.internal:8080
```

Keep the existing values of `SECRET_KEY`, `INTERNAL_API_SECRET`, `DATABASE`, `ADMIN_EMAILS`, `ORDER_ALERT_EMAIL`, `RESEND_API_KEY`, Google credentials and optional map-provider variables. `INTERNAL_API_SECRET` must be identical in both services.

## Railway: TelegramBot service

In **Settings → Networking → Public Networking**, add `bot.royalscents.net`. Add the `CNAME` and verification `TXT` shown by Railway to GoDaddy.

Set these Variables:

```env
BOT_PUBLIC_URL=https://bot.royalscents.net
WEBAPP_PUBLIC_URL=https://www.royalscents.net
WEBAPP_INTERNAL_URL=http://royalscents-web.railway.internal:8080
TELEGRAM_BOT_USERNAME=RoyalScentsBot
```

Keep the existing `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_CHAT_ID` and `INTERNAL_API_SECRET` values. After the domain and deployment are active, register the webhook again:

```powershell
python -m flask --app app telegram-webhook
```

## GoDaddy DNS

Delete only conflicting records for the exact same host before adding the new record. Do not delete unrelated MX, TXT or verification records.

| Purpose | Type | Name | Value |
| --- | --- | --- | --- |
| Website | CNAME | `www` | Exact Railway routing target |
| Website verification | TXT | Exact host Railway provides | Exact Railway verification value |
| Bot | CNAME | `bot` | Exact Railway routing target |
| Bot verification | TXT | Exact host Railway provides | Exact Railway verification value |

In GoDaddy **Forwarding**, forward `royalscents.net` permanently (301) to `https://www.royalscents.net`, with forwarding only and no masking.

## Resend email DNS

Add `mail.royalscents.net` as a domain in Resend. Resend will generate the authoritative values. Copy each generated record exactly into GoDaddy; normally this includes:

- DKIM `TXT` record under the `mail` sending domain.
- SPF `TXT` record on Resend's return-path subdomain.
- Return-path `MX` record on that same subdomain.

Add a recommended DMARC record:

| Type | Name | Value |
| --- | --- | --- |
| TXT | `_dmarc.mail` | `v=DMARC1; p=none; rua=mailto:dmarc@royalscents.net` |

Do not invent or reuse DKIM, SPF or MX values from the previous domain: they are generated specifically for `mail.royalscents.net`. Wait until Resend reports the domain as **Verified** before changing `RESEND_FROM`.

## After deployment

1. Confirm `https://www.royalscents.net` loads and shows a valid certificate.
2. Confirm `https://bot.royalscents.net` is reachable.
3. Send one login-code email and one order confirmation.
4. Open the Telegram bot and test `/start` and `/orders`.
5. Add the store to an iPhone home screen and confirm the Royal Scents icon appears.
