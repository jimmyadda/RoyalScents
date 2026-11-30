# TelegramBot service

Independent Telegram webhook and notification service. It does not open or write the store database. All account, order and driver data is requested from the web app through authenticated internal HTTP endpoints.

Copy `.env.example` to `.env`, install `requirements.txt`, then run locally on port 5001:

```cmd
py -m flask --app app run --port 5001
```

After the service has a public HTTPS domain, register its webhook:

```cmd
py -m flask --app app telegram-webhook
```
