from loguru import logger

from app.common.text_utils import generate_offer_management_token
from app.database.models.enums import SourceType
from app.database.models.models import Offer
from app.infrastructure.notifications.email.email_notifier_base import EmailNotifierBase
from app.infrastructure.notifications.slack.slack_notifier_base import SlackNotifierBase


class OfferNotificationService:
    def __init__(
        self,
        slack_notifier: SlackNotifierBase,
        email_notifier: EmailNotifierBase,
    ) -> None:
        self.slack_notifier = slack_notifier
        self.email_notifier = email_notifier

    async def notify_new_offer_slack(self, offer_add, offer_uuid: str) -> None:
        if offer_add.source != SourceType.BOT:
            await self.slack_notifier.send_new_offer_notification(
                author=offer_add.author,
                email=offer_add.email,
                description=offer_add.description,
                offer_uuid=offer_uuid
            )

    async def send_user_offer_created_email(self, offer: Offer) -> bool:
        """Send the management link of a newly created user offer. Returns whether it was sent."""
        recipient_email = offer.email
        recipient_name = offer.author or "User"
        offer_uuid_str = str(offer.uuid)

        token = generate_offer_management_token(offer_uuid_str, offer.created_at)
        if token is None:
            logger.error("APP_SECRET_KEY is not configured: management links cannot be sent")
            return False

        success = await self.email_notifier.send_user_offer_created_email(
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            offer_uuid=offer_uuid_str,
            offer_text=offer.description or "",
            token=token
        )

        if success:
            logger.info(f"Creation email sent successfully for offer {offer_uuid_str}")
        else:
            logger.warning(f"Failed to send creation email for offer {offer_uuid_str}")
        return success
