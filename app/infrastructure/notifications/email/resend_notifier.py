from html import escape

import httpx
from loguru import logger

from app.core.config import get_settings
from app.infrastructure.notifications.email.email_notifier_base import EmailNotifierBase

settings = get_settings()

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_SECONDS = 10.0

SUBJECT = "Twoje ogłoszenie zostało dodane"
TEXT = """Dzień dobry,

Twoje ogłoszenie o zastępstwie jest już na {website}.

Tutaj sprawdzisz jego status, a gdy znajdziesz zastępcę, możesz je wycofać:
{url}

Nie przekazuj tego linku dalej: kto go ma, może wycofać ogłoszenie.

W razie pytań po prostu odpisz na tę wiadomość.

Michał
{website}
"""
HTML = """<!doctype html>
<html lang="pl"><body style="font-family:Arial,sans-serif;font-size:16px;line-height:1.5;color:#1f2937">
<p>Dzień dobry,</p>
<p>Twoje ogłoszenie o zastępstwie jest już na {website}.</p>
<p>Tutaj sprawdzisz jego status, a gdy znajdziesz zastępcę, możesz je wycofać:</p>
<p><a href="{url}">Zarządzaj ogłoszeniem</a></p>
<p>Nie przekazuj tego linku dalej: kto go ma, może wycofać ogłoszenie.</p>
<p>W razie pytań po prostu odpisz na tę wiadomość.</p>
<p>Michał<br>{website}</p>
</body></html>
"""


class ResendNotifier(EmailNotifierBase):
    """Resend (https://resend.com) implementation of email notification service"""
    settings = settings

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    async def send_user_offer_created_email(
            self,
            recipient_email: str,
            recipient_name: str,
            offer_uuid: str,
            offer_text: str,
            token: str,
            **kwargs
    ) -> bool:
        """Send notification email for a newly created user offer"""
        parts = {
            "url": f"{self.settings.APP_URL}/manage/{offer_uuid}/{token}",
            "website": self.settings.APP_DOMAIN,
        }
        email: dict[str, str | list[str]] = {
            "from": f"{self.settings.APP_DOMAIN} <{self.settings.APP_ADMIN_MAIL}>",
            "to": [recipient_email],
            "subject": SUBJECT,
            "text": TEXT.format(**parts),
            "html": HTML.format(**{name: escape(value) for name, value in parts.items()}),
        }

        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self.transport) as client:
                response = await client.post(
                    RESEND_URL,
                    json=email,
                    headers={"Authorization": f"Bearer {self.settings.API_KEY_RESEND}"},
                )
                response.raise_for_status()
        except httpx.HTTPError as e:
            # Resend's answer can quote the recipient, so log only the error type and status.
            status = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
            logger.error(f"Failed to send email: {type(e).__name__} (status {status})")
            return False
        logger.info("Email sent successfully")
        return True
