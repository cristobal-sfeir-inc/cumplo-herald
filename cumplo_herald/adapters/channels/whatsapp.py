"""WhatsApp channel adapter, through Twilio."""

from decimal import Decimal
from http import HTTPStatus
from typing import ClassVar, override

from cumplo_common.models import (
    ChannelType,
    CreatedInvestment,
    FundingRequest,
    MonthlySummary,
    PublicEvent,
    ReceivedPayment,
    WhatsappConfiguration,
)
from pydantic import Field
from requests.exceptions import ConnectTimeout, RequestException
from twilio.base.exceptions import TwilioRestException

from cumplo_herald.adapters.twilio import RECIPIENT_ERROR_CODES, build_status_url, get_client
from cumplo_herald.business.formatting import format_money, format_month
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


class OpportunityMessage(Message):
    """Variables of the template about an opportunity."""

    borrower: str = Field(min_length=1)
    duration: str = Field(min_length=1)
    credit_type: str = Field(min_length=1)
    installments: str = Field(min_length=1)
    payment_history: str = Field(min_length=1)
    funding_request_id: str = Field(min_length=1)
    monthly_profit_rate: Decimal  # NOTE: The net one. The name is the one that Meta approved


class PaymentMessage(Message):
    """Variables of the template about a received payment."""

    received: str
    borrower: str = Field(min_length=1)
    profit: str
    pending: str


class InvestmentMessage(Message):
    """Variables of the template about a new investment."""

    amount: str
    borrower: str = Field(min_length=1)
    profit: str
    days: str


class SummaryMessage(Message):
    """Variables of the template with the summary of a month."""

    month: str
    profit: str
    average: str
    to_receive: str
    late: str


def write_funding_request(content: FundingRequest) -> OpportunityMessage:
    """Write the alert about an opportunity."""
    if content.monthly_net_return is None:
        raise ValueError(f"The net return of funding request {content.id} is unknown")
    names = [content.borrower.name, *(debtor.name for debtor in content.debtors)]
    return OpportunityMessage(
        borrower=next((name for name in names if name), "unknown").title(),
        duration=str(content.duration),
        credit_type=content.credit_type.title(),
        installments=str(content.installments),
        payment_history=summarize_payment_history(content.borrower.portfolio),
        funding_request_id=str(content.id),
        monthly_profit_rate=round(content.monthly_net_return * 100, 2),
    )


def write_payment(content: ReceivedPayment) -> PaymentMessage:
    """Write the alert about a received payment."""
    return PaymentMessage(
        received=format_money(content.received),
        borrower=(content.borrower or "unknown").title(),
        profit=format_money(content.profit),
        pending=format_money(content.pending),
    )


def write_investment(content: CreatedInvestment) -> InvestmentMessage:
    """Write the alert about a new investment."""
    return InvestmentMessage(
        amount=format_money(content.amount),
        borrower=(content.borrower or "unknown").title(),
        profit=format_money(content.profit),
        days=str(content.days),
    )


def write_summary(content: MonthlySummary) -> SummaryMessage:
    """Write the summary of a month."""
    return SummaryMessage(
        month=format_month(content.month),
        profit=format_money(content.profit),
        average="New" if content.average is None else format_money(content.average),
        to_receive=format_money(content.to_receive),
        late=format_money(content.late),
    )


class Whatsapp(Channel[WhatsappConfiguration]):
    """Channel adapter that sends WhatsApp messages."""

    type_ = ChannelType.WHATSAPP
    writers: ClassVar = {
        PublicEvent.FUNDING_REQUEST_PROMISING: write_funding_request,
        PublicEvent.INVESTMENT_CREATED: write_investment,
        PublicEvent.PAYMENT_RECEIVED: write_payment,
        PublicEvent.PORTFOLIO_MONTHLY_SUMMARY: write_summary,
    }

    @override
    def supports(self, event: PublicEvent) -> bool:
        """Whether there's a message for this event, with a template approved by Meta."""
        return super().supports(event) and event in TWILIO_CONTENT_SID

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
