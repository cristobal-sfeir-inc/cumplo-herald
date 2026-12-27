"""WhatsApp channel adapter, through Twilio."""

from decimal import Decimal
from http import HTTPStatus
from typing import override

from cumplo_common.models import ChannelType, FundingRequest, PublicEvent, WhatsappConfiguration
from pydantic import Field
from requests.exceptions import ConnectTimeout, RequestException
from twilio.base.exceptions import TwilioRestException

from cumplo_herald.adapters.twilio import RECIPIENT_ERROR_CODES, build_status_url, get_client
from cumplo_herald.business.payment_history import summarize_payment_history
from cumplo_herald.ports import (
    Channel,
    ChannelRejectedError,
    ChannelUnavailableError,
    ChannelUncertainError,
    Message,
    Receipt,
)
from cumplo_herald.utils.constants import TWILIO_CONTENT_SID, TWILIO_MESSAGING_SERVICE_SID, TWILIO_SENDER_PHONE_NUMBER


class WhatsappMessage(Message):
    """Variables of the template approved by Meta."""

    borrower: str = Field(min_length=1)
    duration: str = Field(min_length=1)
    credit_type: str = Field(min_length=1)
    installments: str = Field(min_length=1)
    payment_history: str = Field(min_length=1)
    funding_request_id: str = Field(min_length=1)
    monthly_profit_rate: Decimal = Field(ge=0, le=100)


class Whatsapp(Channel[WhatsappConfiguration]):
    """Channel adapter that sends WhatsApp messages."""

    type_ = ChannelType.WHATSAPP

    @override
    def send(self, event: PublicEvent, message: Message, receipt: Receipt) -> str | None:
        """Send the message to the user."""
        try:
            result = get_client().messages.create(
                content_sid=TWILIO_CONTENT_SID[event],
                from_=f"whatsapp:{TWILIO_SENDER_PHONE_NUMBER}",
                to=f"whatsapp:{self.configuration.phone_number}",
                content_variables=message.model_dump_json(),
                messaging_service_sid=TWILIO_MESSAGING_SERVICE_SID,
                status_callback=build_status_url(receipt),
            )
        except TwilioRestException as error:
            if str(error.code) in RECIPIENT_ERROR_CODES:
                raise ChannelRejectedError(str(error.code)) from error
            if error.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
                raise ChannelUncertainError(f"Twilio answered {error.status}") from error
            # NOTE: The message of the exception is left out because it includes the phone number
            raise ChannelUnavailableError(f"Twilio answered {error.status}, code {error.code}") from None
        except ConnectTimeout as error:
            raise ChannelUnavailableError("Couldn't connect to Twilio") from error
        except RequestException as error:
            raise ChannelUncertainError(f"Lost the connection to Twilio: {type(error).__name__}") from error

        return result.sid

    @override
    def _write_funding_request_promising(self, content: FundingRequest) -> WhatsappMessage:
        """Write the message for the funding_request.promising event."""
        names = [content.borrower.name, *(debtor.name for debtor in content.debtors)]
        return WhatsappMessage(
            borrower=next((name for name in names if name), "unknown").title(),
            duration=str(content.duration),
            credit_type=content.credit_type.title(),
            installments=str(content.installments),
            payment_history=summarize_payment_history(content.borrower.portfolio),
            funding_request_id=str(content.id),
            monthly_profit_rate=round(content.monthly_profit_rate * 100, 2),
        )
