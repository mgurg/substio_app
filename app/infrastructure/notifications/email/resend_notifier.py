from html import escape
from random import randint

import httpx
from loguru import logger

from app.core.config import get_settings
from app.infrastructure.notifications.email.email_notifier_base import EmailNotifierBase

settings = get_settings()

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_SECONDS = 10.0

TEXT = """Dzień dobry,

{message}

{button}: {url}

Pytania: {support}
{website}
"""
HTML = """<!doctype html>
<html lang="pl"><body style="font-family:Arial,sans-serif;font-size:16px;line-height:1.5;color:#1f2937">
<p>Dzień dobry,</p>
<p>{message}</p>
<p><a href="{url}">{button}</a></p>
<p style="font-size:14px;color:#6b7280">Pytania: {support}<br>{website}</p>
</body></html>
"""


class ResendNotifier(EmailNotifierBase):
    """Resend (https://resend.com) implementation of email notification service"""
    settings = settings
    randint = staticmethod(randint)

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
        return await self._send(
            recipient_email=recipient_email,
            subject="Twoje ogłoszenie zostało dodane",
            message="Twoje ogłoszenie o zastępstwie zostało dodane. "
                    "Pod poniższym linkiem możesz nim zarządzać; nie udostępniaj go innym.",
            button="Zarządzaj ogłoszeniem",
            url=f"{self.settings.APP_URL}/substytucje-procesowe/manage-{offer_uuid}?token={token}",
        )

    async def send_offer_imported_email(
            self,
            recipient_email: str,
            recipient_name: str,
            offer_uuid: str,
            **kwargs
    ) -> bool:
        """Send offer imported notification email"""
        return await self._send(
            recipient_email=recipient_email,
            subject="Substytucja - Twoje ogłoszenie zostało zaimportowane",
            message="Twoje ogłoszenie o zastępstwie zostało zaimportowane do naszego serwisu.",
            button="Zobacz ogłoszenie",
            url=f"{self.settings.APP_URL}/substytucje-procesowe/review-{offer_uuid}",
        )

    async def _send(self, recipient_email: str, subject: str, message: str, button: str, url: str) -> bool:
        parts = {
            "message": message,
            "button": button,
            "url": url,
            "support": self.settings.APP_ADMIN_MAIL,
            "website": self.settings.APP_DOMAIN,
        }
        email: dict[str, str | list[str]] = {
            "from": f"{self.settings.APP_DOMAIN} <{self.settings.APP_ADMIN_MAIL}>",
            "to": [recipient_email],
            "subject": subject,
            "text": TEXT.format(**parts),
            "html": HTML.format(**{name: escape(value) for name, value in parts.items()}),
        }
        if self.randint(1, 10) == 1:  # Add BCC with 10% probability
            email["bcc"] = [self.settings.APP_ADMIN_MAIL]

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
