"""Port through which alerts reach a user."""

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from typing import Any, ClassVar, Generic, NamedTuple, TypeVar, final

from cumplo_common.models import ChannelConfiguration, ChannelType, PublicEvent, User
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


# NOTE: Each writer receives the model that its event declares
type Writer = Callable[[Any], Message]


class Channel(EnforceOverrides, ABC, Generic[TConfig]):
    """
    Abstract base class for notification channel adapters.

    Each one declares who writes the message of each event. An event without a writer isn't sent.

    """

    writers: ClassVar[Mapping[PublicEvent, Writer]]

    configuration: TConfig
    type_: ChannelType
    user: User

    def __init__(self, user: User, configuration: TConfig) -> None:
        self.configuration = configuration
        self.user = user

    def supports(self, event: PublicEvent) -> bool:
        """Whether this channel can send an event."""
        return event in self.writers

    @final
    def notify(self, event: PublicEvent, content: Any, receipt: Receipt) -> str | None:
        """Send the given content and return the ID that the provider gave to the message, if any."""
        return self.send(event, self.writers[event](content), receipt)

    @abstractmethod
    def send(self, event: PublicEvent, message: Message, receipt: Receipt) -> str | None:
        """
        Send the message.

        Failures are reported with the errors of this module.

        """
