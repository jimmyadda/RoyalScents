import requests
from flask import current_app


def send(recipient, subject, content):
    cfg = current_app.config
    signature = "\n\n—\nRoyal Scents\nבשמים בהשראה, בניחוח יוקרתי\nhttps://royalscents.net"
    content = content.rstrip() + signature
    if cfg["DEMO"]:
        current_app.logger.warning("Demo mail to %s | %s | %s", recipient, subject, content)
        return
    response = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {cfg['RESEND_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={"from": cfg["RESEND_FROM"], "to": [recipient], "subject": subject, "text": content},
        timeout=8,
    )
    response.raise_for_status()

