"""Business logic for sending each alert once through each of the user's channels."""

from collections.abc import Callable
from datetime import UTC, datetime
from logging import getLogger

from cumplo_common.models import ChannelConfiguration, Delivery, FundingRequest, PublicEvent, User

from cumplo_herald.ports import (
    Channel,
    ChannelRejectedError,
    ChannelUnavailableError,
    ChannelUncertainError,
    DeliveryStore,
    Receipt,
)

logger = getLogger(__name__)

type ChannelFactory = Callable[[User, ChannelConfiguration], Channel]


class NotificationError(Exception):
    """Raised when some channel couldn't be notified and should be tried again."""


class NotificationService:
    """Sends alerts and records what happened to them."""

    def __init__(self, deliveries: DeliveryStore, build_channel: ChannelFactory) -> None:
        self._deliveries = deliveries
        self._build_channel = build_channel

    def notify(self, user: User, event: PublicEvent, content: FundingRequest) -> None:
        """
        Send an alert through every channel of the user that hasn't received it.

        Args:
            user (User): The user to be notified
            event (PublicEvent): The event to notify about
            content (FundingRequest): The content of the event

        Raises:
            NotificationError: When some channel should be tried again. The others are not affected

        """
        configurations = [x for x in user.channels.values() if x.enabled and x.event_enabled(event)]
        pending = [x for x in configurations if not self._notify_channel(user, x, event, content)]
        if pending:
            channels = ", ".join(x.type_ for x in pending)
            raise NotificationError(f"Couldn't notify user {user.id} about {event}-{content.id} through {channels}")

    def _notify_channel(
        self, user: User, configuration: ChannelConfiguration, event: PublicEvent, content: FundingRequest
    ) -> bool:
        """
        Send an alert through a channel.

        Returns whether it's settled, that is, needs no immediate retry.

        """
        id_user = str(user.id)
        delivery = self._deliveries.claim(id_user, Delivery.new(event, content.id, str(configuration.id)))
        if not delivery:
            return True

        label = f"{delivery.id} of user {id_user} through {configuration.type_}, attempt {delivery.attempts}"
        try:
            channel = self._build_channel(user, configuration)
            provider_id = channel.notify(event, content, Receipt(id_user, delivery.id, delivery.attempts))

        except ChannelRejectedError as error:
            code = error.code
            logger.warning(f"Delivery failed for good: {label}, code {code}")
            self._deliveries.update(id_user, delivery.id, lambda x: x.fail(datetime.now(UTC), delivery.attempts, code))
            return True

        except ChannelUncertainError as error:
            # NOTE: The claim is kept. The provider's report settles it, or it's tried again when the claim expires
            logger.warning(f"Delivery may have been sent: {label}: {error}")
            return True

        except Exception as error:
            if isinstance(error, ChannelUnavailableError):
                logger.warning(f"Delivery couldn't be sent: {label}: {error}")
            else:
                logger.exception(f"Delivery couldn't be sent: {label}")
            self._deliveries.update(id_user, delivery.id, lambda x: x.release(datetime.now(UTC)))
            return False

        self._deliveries.update(id_user, delivery.id, lambda x: x.accept(datetime.now(UTC), provider_id))
        logger.info(f"Delivery sent: {label}")
        return True
