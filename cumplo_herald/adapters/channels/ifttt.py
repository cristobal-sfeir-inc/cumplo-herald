"""IFTTT channel adapter for sending notifications via IFTTT webhooks."""

from typing import override

from cumplo_common.integrations.cloud_tasks import CloudTasks
from cumplo_common.models import ChannelType, FundingRequest, IFTTTConfiguration, PublicEvent
from pydantic import Field

from cumplo_herald.business.payment_history import summarize_payment_history
from cumplo_herald.ports import Channel, Message, Receipt
from cumplo_herald.utils.constants import IFTTT_QUEUE


class IFTTTMessage(Message):
    """Pydantic message payload for IFTTT triggers."""

    value1: str = Field(..., alias="message")
    value2: str = Field(..., alias="title")
    value3: str = Field(..., alias="url")


class IFTTT(Channel[IFTTTConfiguration]):
    """Channel adapter that queues IFTTT webhook triggers via Cloud Tasks."""

    type_ = ChannelType.IFTTT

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

    @override
    def _write_funding_request_promising(self, content: FundingRequest) -> IFTTTMessage:
        """Write the message for the funding_request.promising event."""
        monthly_profit_rate = round(content.monthly_profit_rate * 100, 2)
        history = summarize_payment_history(content.borrower.portfolio)
        return IFTTTMessage(
            message=f"💹 {monthly_profit_rate}% | ⏳ {content.duration} | 🤝 {history}",
            title=f"N° {content.id} - {content.credit_type.title()}",
            url=content.url,
        )
