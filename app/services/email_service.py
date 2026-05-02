"""
Async OTP email sender.

If SMTP_HOST is blank (dev mode), the OTP is printed to the server log
instead of being emailed — no mail server needed for local development.
"""

import logging
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

logger = logging.getLogger(__name__)

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@cropadvisor.ai")


async def send_otp_email(to_email: str, code: str) -> None:
    """Send a 6-digit OTP to the given email address."""
    if not SMTP_HOST:
        # Dev fallback — visible in server logs
        logger.info("[DEV OTP] Email: %s  Code: %s", to_email, code)
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Your AI Crop Advisor verification code"
    msg["From"] = SMTP_FROM
    msg["To"] = to_email

    plain = f"Your verification code is: {code}\n\nThis code expires in 10 minutes."
    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto">
      <h2 style="color:#2e7d32">AI Crop Advisor</h2>
      <p>Your verification code is:</p>
      <div style="font-size:36px;font-weight:bold;letter-spacing:8px;color:#2e7d32;padding:16px 0">
        {code}
      </div>
      <p style="color:#666;font-size:13px">This code expires in 10 minutes. Do not share it with anyone.</p>
    </div>
    """

    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))

    await aiosmtplib.send(
        msg,
        hostname=SMTP_HOST,
        port=SMTP_PORT,
        username=SMTP_USER or None,
        password=SMTP_PASSWORD or None,
        start_tls=SMTP_PORT == 587,
    )
    logger.info("OTP email sent to %s", to_email)
