"""Alerts requested by the system."""

from http import HTTPStatus
from typing import cast

from cumplo_common.models import PublicEvent, User
from fastapi import APIRouter, Request

from cumplo_herald.dependencies import Notifications

router = APIRouter()


@router.post("/{event}/notify", status_code=HTTPStatus.NO_CONTENT)
def _notify_event(request: Request, event: PublicEvent, payload: dict, notifications: Notifications) -> None:
    """Notify the user about an event, unless that was done before."""
    user = cast(User, request.state.user)
    notifications.notify(user, event, event.model.model_validate(payload))  # pyright: ignore[reportArgumentType]
