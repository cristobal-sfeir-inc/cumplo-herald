"""Everything we need to know about Twilio, besides the content of the messages."""

from enum import StrEnum
from functools import lru_cache
from urllib.parse import urlencode

from twilio.http.http_client import TwilioHttpClient
from twilio.request_validator import RequestValidator
from twilio.rest import Client

from cumplo_herald.ports import Receipt
from cumplo_herald.utils.constants import TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_STATUS_URL

TIMEOUT_SECONDS = 15

# NOTE: Only codes about the recipient. A mistake of ours must not discard the alert, because it can be fixed
RECIPIENT_ERROR_CODES = frozenset({
    "21211",  # Invalid phone number
    "21610",  # The recipient unsubscribed
    "21614",  # Not a mobile number
    "63003",  # The number has no WhatsApp
    "63024",  # Invalid recipient
})


class MessageStatus(StrEnum):
    """
    Statuses that matter to us.

    Twilio reports others while the message is on its way.

    """

    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    UNDELIVERED = "undelivered"
    FAILED = "failed"


@lru_cache(maxsize=1)
def get_client() -> Client:
    """
    Get the client.

    It's shared because it holds the connections.

    """
    return Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, http_client=TwilioHttpClient(timeout=TIMEOUT_SECONDS))


def build_status_url(receipt: Receipt) -> str:
    """Build the URL where Twilio reports what happened to a message."""
    query = {"id_user": receipt.id_user, "id_delivery": receipt.id_delivery, "attempt": receipt.attempt}
    return f"{TWILIO_STATUS_URL}?{urlencode(query)}"


def is_authentic(receipt: Receipt, form: dict[str, str], signature: str) -> bool:
    """
    Check that a report was signed by Twilio.

    The URL is rebuilt instead of read from the request, because the gateway in between changes it.

    """
    return RequestValidator(TWILIO_AUTH_TOKEN).validate(build_status_url(receipt), form, signature)
