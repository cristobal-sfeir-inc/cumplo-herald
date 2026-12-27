"""Reports from Twilio about the WhatsApp messages."""

from datetime import UTC, datetime
from http import HTTPStatus
from logging import getLogger
from typing import Annotated

from cumplo_common.models import Delivery
from fastapi import APIRouter, Depends, Header, HTTPException, Request

from cumplo_herald.adapters.twilio import RECIPIENT_ERROR_CODES, MessageStatus, is_authentic
from cumplo_herald.dependencies import Deliveries
from cumplo_herald.ports import Receipt

logger = getLogger(__name__)

router = APIRouter(prefix="/whatsapp")


async def read_form(request: Request) -> dict[str, str]:
    """Read every field of the form, because the signature covers them all."""
    return {key: str(value) for key, value in (await request.form()).items()}


@router.post("/status", status_code=HTTPStatus.NO_CONTENT)
def _update_status(
    receipt: Annotated[Receipt, Depends()],
    deliveries: Deliveries,
    form: Annotated[dict[str, str], Depends(read_form)],
    x_twilio_signature: Annotated[str, Header()] = "",
) -> None:
    """
    Record what happened to a message.

    Raises:
        HTTPException: If the report wasn't signed by Twilio

    """
    if not is_authentic(receipt, form, x_twilio_signature):
        logger.warning("Rejected a report that wasn't signed by Twilio")
        raise HTTPException(HTTPStatus.UNAUTHORIZED)

    status, code = form.get("MessageStatus", ""), form.get("ErrorCode", "")

    def apply(delivery: Delivery) -> Delivery:
        now = datetime.now(UTC)
        match status:
            case MessageStatus.SENT:
                return delivery.accept(now, form.get("MessageSid"))
            case MessageStatus.DELIVERED | MessageStatus.READ:
                return delivery.deliver(now)
            case MessageStatus.UNDELIVERED | MessageStatus.FAILED if code in RECIPIENT_ERROR_CODES:
                return delivery.fail(now, receipt.attempt, code)
            case MessageStatus.UNDELIVERED | MessageStatus.FAILED:
                return delivery.block(now, receipt.attempt, code)
            case _:
                return delivery

    if not (delivery := deliveries.update(receipt.id_user, receipt.id_delivery, apply)):
        logger.warning(f"Received a report about an unknown delivery {receipt.id_delivery} of user {receipt.id_user}")
        return

    logger.info(
        f"Delivery reported as {status} {code}: {receipt.id_delivery} of user {receipt.id_user}, now {delivery.status}"
    )
