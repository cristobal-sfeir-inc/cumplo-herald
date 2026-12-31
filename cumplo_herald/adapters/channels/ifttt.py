"""IFTTT channel adapter for sending notifications via IFTTT webhooks."""

from typing import ClassVar, override

from cumplo_common.integrations.cloud_tasks import CloudTasks
from cumplo_common.models import (
    ChannelType,
    CreatedInvestment,
    FundingRequest,
    IFTTTConfiguration,
    MonthlySummary,
    PublicEvent,
    ReceivedPayment,
)
from pydantic import Field

from cumplo_herald.business.formatting import format_money, format_month
from cumplo_herald.business.payment_history import summarize_payment_history
from cumplo_herald.ports import Channel, Message, Receipt
from cumplo_herald.utils.constants import CUMPLO_ACCOUNT_URL, IFTTT_QUEUE


class IFTTTMessage(Message):
    """Pydantic message payload for IFTTT triggers."""

    value1: str = Field(..., alias="message")
    value2: str = Field(..., alias="title")
    value3: str = Field(..., alias="url")


def write_funding_request(content: FundingRequest) -> IFTTTMessage:
    """Write the alert about an opportunity."""
    if content.monthly_net_return is None:
        raise ValueError(f"The net return of funding request {content.id} is unknown")
    monthly_net_return = round(content.monthly_net_return * 100, 2)
    history = summarize_payment_history(content.borrower.portfolio)
    return IFTTTMessage(
        message=f"💹 {monthly_net_return}% | ⏳ {content.duration} | 🤝 {history}",
        title=f"N° {content.id} - {content.credit_type.title()}",
        url=content.url,
    )


def write_payment(content: ReceivedPayment) -> IFTTTMessage:
    """Write the alert about a received payment."""
    return IFTTTMessage(
        message=f"💰 Profit {format_money(content.profit)} | Pending {format_money(content.pending)}",
        title=f"{format_money(content.received)} from {content.borrower.title()}",
        url=CUMPLO_ACCOUNT_URL,
    )


def write_investment(content: CreatedInvestment) -> IFTTTMessage:
    """Write the alert about a new investment."""
    return IFTTTMessage(
        message=f"💰 Profit {format_money(content.profit)} | ⏳ {content.days} days",
        title=f"{format_money(content.amount)} invested in {(content.borrower or 'unknown').title()}",
        url=CUMPLO_ACCOUNT_URL,
    )


def write_summary(content: MonthlySummary) -> IFTTTMessage:
    """Write the summary of a month."""
    average = "New" if content.average is None else format_money(content.average)
    to_receive, late = format_money(content.to_receive), format_money(content.late)
    return IFTTTMessage(
        message=f"📈 Average {average} | 💰 To receive {to_receive} | Late {late}",
        title=f"{format_month(content.month)} profit: {format_money(content.profit)}",
        url=CUMPLO_ACCOUNT_URL,
    )


class IFTTT(Channel[IFTTTConfiguration]):
    """Channel adapter that queues IFTTT webhook triggers via Cloud Tasks."""

    type_ = ChannelType.IFTTT
    writers: ClassVar = {
        PublicEvent.FUNDING_REQUEST_PROMISING: write_funding_request,
        PublicEvent.INVESTMENT_CREATED: write_investment,
        PublicEvent.PAYMENT_RECEIVED: write_payment,
        PublicEvent.PORTFOLIO_MONTHLY_SUMMARY: write_summary,
    }

    @property
    def url(self) -> str:
        """Builds the IFTTT trigger URL to send the message to."""
        return f"https://maker.ifttt.com/trigger/{self.configuration.event}/with/key/{self.configuration.key}"

    @override
    def send(self, event: PublicEvent, message: Message, receipt: Receipt) -> str | None:
        """Send the message to the user."""
        task = CloudTasks.create_task(
            url=self.url,
            queue=IFTTT_QUEUE,
            payload=message.model_dump(),
            task_id="IFTTT-WEBHOOK",
            is_internal=False,
        )
        return task.name
