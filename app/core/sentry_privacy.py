import re
from typing import Any

# The address of a Slack webhook is a credential: whoever knows it can post to the channel.
_SLACK_WEBHOOK = re.compile(r"https://hooks\.slack\.com/[^\s\"'?]*")


def mask_secrets(value: Any, _hint: Any = None) -> Any:
    """Mask credentials in every text of a Sentry event, span or breadcrumb."""
    if isinstance(value, str):
        return _SLACK_WEBHOOK.sub("https://hooks.slack.com/[webhook]", value)
    if isinstance(value, dict):
        return {key: mask_secrets(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(mask_secrets(item) for item in value)
    return value
