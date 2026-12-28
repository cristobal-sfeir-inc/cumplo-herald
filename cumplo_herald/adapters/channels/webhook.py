"""Webhook channel adapter for forwarding events to arbitrary HTTP endpoints."""

from typing import ClassVar, override

from cumplo_common.integrations.cloud_tasks import CloudTasks
from cumplo_common.models import ChannelType, PublicEvent, WebhookConfiguration
from cumplo_common.models.base_model import BaseModel

from cumplo_herald.ports import Channel, Message, Receipt, Writer
from cumplo_herald.utils.constants import WEBHOOK_QUEUE


class WebhookMessage(Message):
    """Pydantic message payload for webhook deliveries."""

    event: PublicEvent
    data: dict


def build_writer(event: PublicEvent) -> Writer:
    """Build the writer of an event, which sends its whole content."""

    def write(content: BaseModel) -> WebhookMessage:
        return WebhookMessage(event=event, data=content.json())

    return write


class Webhook(Channel[WebhookConfiguration]):
    """Channel adapter that posts event payloads to a user-configured HTTP endpoint."""

    type_ = ChannelType.WEBHOOK
    writers: ClassVar = {event: build_writer(event) for event in PublicEvent}

    @override
    def send(self, event: PublicEvent, message: Message, receipt: Receipt) -> str | None:
        """Send the message to the user."""
        task = CloudTasks.create_task(
            url=self.configuration.url,
            queue=WEBHOOK_QUEUE,
            payload=message.model_dump(),
            task_id="WEBHOOK-WEBHOOK",
            is_internal=False,
        )
        return task.name
