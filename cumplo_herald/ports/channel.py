"""Port through which alerts reach a user."""

from abc import ABC, abstractmethod
from typing import Any, Generic, NamedTuple, TypeVar, final

from cumplo_common.models import ChannelConfiguration, ChannelType, FundingRequest, PublicEvent, User
from overrides import EnforceOverrides
from pydantic import BaseModel

TConfig = TypeVar("TConfig", bound=ChannelConfiguration)


class ChannelUnavailableError(Exception):
    """Raised when the message was certainly not sent, but trying again may work."""


class ChannelUncertainError(Exception):
    """Raised when the message may have been sent, so trying again right away could repeat it."""


class ChannelRejectedError(Exception):
    """
    Raised when the message can't be delivered to this recipient.

    Trying again won't work.

    """

    def __init__(self, code: str) -> None:
        super().__init__(f"Rejected with code {code}")
        self.code = code


class Message(BaseModel):
    """Base class for messages to be sent through channels."""


class Receipt(NamedTuple):
    """Identifies an attempt, so that the provider can report on it later."""

    id_user: str
    id_delivery: str
    attempt: int


class Channel(EnforceOverrides, ABC, Generic[TConfig]):
    """Abstract base class for notification channel adapters."""

    configuration: TConfig
    type_: ChannelType
    user: User

    def __init__(self, user: User, configuration: TConfig) -> None:
        self.configuration = configuration
        self.user = user

    @final
    def notify(self, event: PublicEvent, content: Any, receipt: Receipt) -> str | None:
        """Send the given content and return the ID that the provider gave to the message, if any."""
        return self.send(event, self.write(event, content), receipt)

    @final
    def write(self, event: PublicEvent, content: Any) -> Message:
        """Write the given event with the given payload."""
        match event:
            case PublicEvent.FUNDING_REQUEST_PROMISING:
                return self._write_funding_request_promising(content)

        raise NotImplementedError(f"Event {event} not implemented")

    @abstractmethod
    def send(self, event: PublicEvent, message: Message, receipt: Receipt) -> str | None:
        """
        Send the message.

        Failures are reported with the errors of this module.

        """

    @abstractmethod
    def _write_funding_request_promising(self, content: FundingRequest) -> Message: ...
