"""Optional SMTP email notifications for ShopAssist AI.

Configure these environment variables to enable real email delivery:
SHOPASSIST_SMTP_HOST, SHOPASSIST_SMTP_PORT, SHOPASSIST_SMTP_USER,
SHOPASSIST_SMTP_PASSWORD, SHOPASSIST_FROM_EMAIL.
"""
import os
import smtplib
from email.message import EmailMessage


def email_is_configured():
    required = [
        "SHOPASSIST_SMTP_HOST",
        "SHOPASSIST_SMTP_PORT",
        "SHOPASSIST_SMTP_USER",
        "SHOPASSIST_SMTP_PASSWORD",
        "SHOPASSIST_FROM_EMAIL",
    ]
    return all(os.getenv(key, "").strip() for key in required)


def send_order_notification(recipient, order_id, status):
    """Send a simple order-status email. Never raises to the calling app."""
    recipient = str(recipient or "").strip()
    order_id = str(order_id or "").strip()
    status = str(status or "").strip()

    if not recipient or not order_id or not status:
        return False, "Email not sent: recipient or order details are missing."

    if not email_is_configured():
        return False, "Email not sent: SMTP settings are not configured yet."

    subject_by_status = {
        "Placed": "Your ShopAssist order has been placed",
        "Confirmed": "Your ShopAssist order is confirmed",
        "Processing": "Your ShopAssist order is being processed",
        "Shipped": "Your ShopAssist order has been shipped",
        "Delivered": "Your ShopAssist order has been delivered",
        "Cancelled": "Your ShopAssist order has been cancelled",
    }
    subject = subject_by_status.get(status, f"ShopAssist order update: {status}")
    body = (
        "Hello,\n\n"
        f"There is an update to your ShopAssist AI order.\n\n"
        f"Order reference: {order_id}\n"
        f"Current status: {status}\n\n"
        "You can sign in to ShopAssist AI to view your order details.\n\n"
        "This is an automated demonstration notification.\n"
        "ShopAssist AI Customer Support"
    )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = os.environ["SHOPASSIST_FROM_EMAIL"]
    message["To"] = recipient
    message.set_content(body)

    try:
        host = os.environ["SHOPASSIST_SMTP_HOST"]
        port = int(os.environ["SHOPASSIST_SMTP_PORT"])
        username = os.environ["SHOPASSIST_SMTP_USER"]
        password = os.environ["SHOPASSIST_SMTP_PASSWORD"]
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(username, password)
            server.send_message(message)
        return True, f"Email notification sent to {recipient}."
    except Exception as error:
        # Do not expose credentials or interrupt order processing.
        print("ShopAssist email notification failed:", type(error).__name__, str(error))
        return False, "Email could not be sent. Check your SMTP settings and connection."