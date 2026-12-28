from html import escape

import httpx
from loguru import logger

from app.core.config import get_settings
from app.infrastructure.notifications.email.email_notifier_base import EmailNotifierBase

settings = get_settings()

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_SECONDS = 10.0

SUBJECT = "Twoje ogłoszenie zostało dodane"
TEXT = """Substytucja dodana! ✅

Dzień dobry,

Twoje ogłoszenie o zastępstwie procesowym zostało dodane na {website} 🎉

👉 Zarządzaj ogłoszeniem:
{url}

Pod tym linkiem sprawdzisz status ogłoszenia i możesz je wycofać. Zachowaj tę wiadomość i nie przekazuj linku innym.

Ogłoszenie widzą prawnicy i aplikanci z całej Polski, co zwiększa szanse na szybkie znalezienie zastępstwa.

Wszystkie ogłoszenia, z filtrowaniem po mieście i odległości: {offers_url}
Kolejne ogłoszenie dodasz z pomocą generatora postów: {add_url}

Zapraszam do korzystania!
Michał

Potrzebujesz pomocy? Napisz na adres {support}.
"""
HTML = """<!doctype html>
<html lang="pl"><body style="font-family:Arial,sans-serif;font-size:16px;line-height:1.5;color:#1f2937">
<h1 style="font-size:22px">Substytucja dodana! ✅</h1>
<p>Dzień dobry,</p>
<p>Twoje ogłoszenie o zastępstwie procesowym zostało dodane na {website} 🎉</p>
<p><a href="{url}" style="display:inline-block;padding:12px 20px;border-radius:6px;background:#008236;color:#ffffff;\
text-decoration:none;font-weight:bold">Zarządzaj ogłoszeniem</a></p>
<p>Pod tym linkiem sprawdzisz status ogłoszenia i możesz je wycofać. Zachowaj tę wiadomość i nie przekazuj linku innym.</p>
<p>Ogłoszenie widzą prawnicy i aplikanci z całej Polski, co zwiększa szanse na szybkie znalezienie zastępstwa.</p>
<p>Na stronie znajdziesz <a href="{offers_url}">wszystkie ogłoszenia</a> z filtrowaniem po mieście i odległości.
Kolejne dodasz z pomocą <a href="{add_url}">generatora postów</a>.</p>
<p>Zapraszam do korzystania!<br>Michał</p>
<p style="font-size:14px;color:#6b7280">Potrzebujesz pomocy? Napisz na adres {support}.</p>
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
        app_url = self.settings.APP_URL
        parts = {
            "url": f"{app_url}/manage/{offer_uuid}/{token}",
            "offers_url": f"{app_url}/substytucje-procesowe",
            "add_url": f"{app_url}/substytucje-procesowe/add",
            "support": self.settings.APP_ADMIN_MAIL,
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
