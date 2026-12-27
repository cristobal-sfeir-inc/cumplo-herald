"""Port through which the deliveries are recorded."""

from collections.abc import Callable
from typing import Protocol

from cumplo_common.models import Delivery


class DeliveryStore(Protocol):
    """Record of the alerts sent to each user."""

    def claim(self, id_user: str, delivery: Delivery) -> Delivery | None:
        """Claim a delivery, or return None when there is nothing to send."""
        ...

    def update(self, id_user: str, id_delivery: str, change: Callable[[Delivery], Delivery]) -> Delivery | None:
        """Apply a change atomically, or return None when the delivery doesn't exist."""
        ...
