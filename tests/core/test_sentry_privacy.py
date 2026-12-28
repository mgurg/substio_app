from app.core.sentry_privacy import mask_secrets

WEBHOOK = "https://hooks.slack.com/services/T000/B000/secret"
MASKED = "https://hooks.slack.com/[webhook]"


def test_masks_webhook_in_nested_values():
    span = {"name": f"POST {WEBHOOK}", "attributes": {"url.full": WEBHOOK, "status": 200}, "items": [WEBHOOK, None]}

    assert mask_secrets(span) == {
        "name": f"POST {MASKED}",
        "attributes": {"url.full": MASKED, "status": 200},
        "items": [MASKED, None],
    }


def test_masks_webhook_in_error_text():
    assert mask_secrets(f"Client error '404 Not Found' for url '{WEBHOOK}'") == f"Client error '404 Not Found' for url '{MASKED}'"


def test_keeps_other_addresses():
    assert mask_secrets("POST https://api.resend.com/emails") == "POST https://api.resend.com/emails"
