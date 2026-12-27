"""
Dependencies injected into the routers.

This is where the ports get their adapters.

"""

from typing import Annotated

from cumplo_common.database import firestore
from fastapi import Depends

from cumplo_herald.adapters.channels import build_channel
from cumplo_herald.business.notifications import NotificationService
from cumplo_herald.ports import DeliveryStore


def get_deliveries() -> DeliveryStore:
    """Get the record of deliveries."""
    return firestore.client.deliveries


Deliveries = Annotated[DeliveryStore, Depends(get_deliveries)]


def get_notification_service(deliveries: Deliveries) -> NotificationService:
    """Get the service that sends the alerts."""
    return NotificationService(deliveries, build_channel)


Notifications = Annotated[NotificationService, Depends(get_notification_service)]
