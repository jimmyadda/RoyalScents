import requests
from markupsafe import escape
from flask import current_app


def send(recipient, subject, content):
    cfg = current_app.config
    recipients = [recipient] if isinstance(recipient, str) else list(dict.fromkeys(recipient))
    if not recipients:
        raise ValueError("At least one email recipient is required.")
    signature = "\n\n—\nRoyal Scents\nבשמים בהשראה, בניחוח יוקרתי\nhttps://royalscents.net"
    content = content.rstrip() + signature
    icon = "👤" if "אימות" in subject else ("📦" if "הזמנה" in subject else "✦")
    logo_url = cfg["PUBLIC_URL"] + "/static/royal-scents-icon.png"
    html_content = """<!doctype html>
<html lang="he" dir="rtl"><body style="margin:0;background:#f6f1eb;color:#291c22;font-family:Arial,sans-serif">
<table role="presentation" width="100%%" cellspacing="0" cellpadding="0" style="background:#f6f1eb;padding:24px 12px"><tr><td align="center">
<table role="presentation" width="100%%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#fffaf6;border:1px solid #e0d3cc;border-radius:18px;overflow:hidden">
<tr><td style="background:#5b0018;padding:20px;text-align:center;color:#f5cf69">
<img src="%s" width="64" height="64" alt="Royal Scents" style="display:block;margin:0 auto 10px;border-radius:14px">
<strong style="font-family:Georgia,serif;font-size:24px;letter-spacing:2px">Royal Scents</strong></td></tr>
<tr><td style="padding:28px"><div style="width:48px;height:48px;line-height:48px;text-align:center;border-radius:50%%;background:#f3e3dc;font-size:24px;margin-bottom:16px">%s</div>
<h1 style="font-family:Georgia,serif;font-size:24px;font-weight:400;margin:0 0 16px">%s</h1>
<div style="font-size:16px;line-height:1.7;white-space:pre-line">%s</div></td></tr>
</table></td></tr></table></body></html>""" % (logo_url, icon, escape(subject), escape(content))
    if cfg["DEMO"]:
        current_app.logger.warning("Demo mail to %s | %s | %s", recipients, subject, content)
        return
    response = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {cfg['RESEND_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={"from": cfg["RESEND_FROM"], "to": recipients, "subject": subject,
              "text": content, "html": html_content},
        timeout=8,
    )
    response.raise_for_status()

