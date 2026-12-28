from collections.abc import Callable
from datetime import timedelta

import pytest
from cumplo_common.models import ChannelConfiguration, DeliveryStatus, FundingRequest, PublicEvent, User
from cumplo_common.models.delivery import CLAIM_LEASE

from cumplo_herald.business.notifications import NotificationError, NotificationService
from cumplo_herald.ports import (
    ChannelRejectedError,
    ChannelUnavailableError,
    ChannelUncertainError,
    Receipt,
)
from tests.conftest import IFTTT_ID, WHATSAPP_ID, FakeDeliveries, build_funding_request

EVENT = PublicEvent.FUNDING_REQUEST_PROMISING


class FakeChannel:
    def __init__(self) -> None:
        self.sent: list[tuple[str, Receipt]] = []
        self.errors: dict[str, Exception] = {}
        self.unsupported: set[str] = set()

    def build(self, _user: User, configuration: ChannelConfiguration) -> "FakeChannel":
        self.id = str(configuration.id)
        return self

    def supports(self, _event: PublicEvent) -> bool:
        return self.id not in self.unsupported

    def notify(self, _event: PublicEvent, _content: FundingRequest, receipt: Receipt) -> str:
        if error := self.errors.get(self.id):
            raise error
        self.sent.append((self.id, receipt))
        return f"SM{len(self.sent)}"


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel()


@pytest.fixture
def notify(
    deliveries: FakeDeliveries, channel: FakeChannel, user: User, funding_request: FundingRequest
) -> Callable[[], None]:
    service = NotificationService(deliveries, channel.build)  # pyright: ignore[reportArgumentType]
    return lambda: service.notify(user, EVENT, funding_request)


class TestNotify:
    def test_sends_once_through_each_channel(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries
    ) -> None:
        """Should ignore the same event the second time."""
        notify()
        notify()
        assert [x for x, _ in channel.sent] == [IFTTT_ID, WHATSAPP_ID]
        assert deliveries.of_channel(WHATSAPP_ID).status == DeliveryStatus.SENT
        assert deliveries.of_channel(WHATSAPP_ID).provider_id == "SM2"

    def test_other_funding_requests_are_independent(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries, user: User
    ) -> None:
        """Should send an alert about each funding request."""
        notify()
        service = NotificationService(deliveries, channel.build)  # pyright: ignore[reportArgumentType]
        service.notify(user, EVENT, build_funding_request(id=456))
        assert len(channel.sent) == 4

    @pytest.mark.parametrize("change", [{"enabled": False}, {"disabled_events": {EVENT}}])
    def test_disabled_channels_are_skipped(
        self, notify: Callable[[], None], channel: FakeChannel, user: User, change: dict
    ) -> None:
        """Should respect the settings of the channel, and leave no record that would silence it later."""
        for name, value in change.items():
            setattr(user.channels[IFTTT_ID], name, value)
        notify()
        assert [x for x, _ in channel.sent] == [WHATSAPP_ID]

    def test_unsupported_event_is_skipped(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries
    ) -> None:
        """Should send it when the channel is able to, for example after Meta approves its template."""
        channel.unsupported = {WHATSAPP_ID}
        notify()
        assert [x for x, _ in channel.sent] == [IFTTT_ID]
        assert len(deliveries.records) == 1
        channel.unsupported.clear()
        notify()
        assert [x for x, _ in channel.sent] == [IFTTT_ID, WHATSAPP_ID]

    def test_user_without_channels(self, notify: Callable[[], None], channel: FakeChannel, user: User) -> None:
        """Should do nothing."""
        user.channels = {}
        notify()
        assert not channel.sent


class TestFailures:
    @pytest.mark.parametrize("error", [ChannelUnavailableError("Down"), RuntimeError("Bug")])
    def test_a_failure_does_not_affect_other_channels(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries, error: Exception
    ) -> None:
        """Should send the rest, ask for a retry, and then send only what is missing."""
        channel.errors[IFTTT_ID] = error
        with pytest.raises(NotificationError, match="IFTTT"):
            notify()
        assert [x for x, _ in channel.sent] == [WHATSAPP_ID]
        assert deliveries.of_channel(IFTTT_ID).status == DeliveryStatus.PENDING

        channel.errors.clear()
        notify()
        assert [x for x, _ in channel.sent] == [WHATSAPP_ID, IFTTT_ID]
        assert deliveries.of_channel(IFTTT_ID).attempts == 1

    def test_rejected_recipient_is_final(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries
    ) -> None:
        """Should record it and never try again."""
        channel.errors[WHATSAPP_ID] = ChannelRejectedError("21211")
        notify()
        channel.errors.clear()
        notify()
        assert [x for x, _ in channel.sent] == [IFTTT_ID]
        delivery = deliveries.of_channel(WHATSAPP_ID)
        assert (delivery.status, delivery.error_code) == (DeliveryStatus.FAILED, "21211")

    def test_uncertain_result_waits_for_the_claim_to_expire(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries, user: User
    ) -> None:
        """Should not risk repeating a message that may have been sent."""
        channel.errors[WHATSAPP_ID] = ChannelUncertainError("Timeout")
        notify()
        channel.errors.clear()
        notify()
        delivery = deliveries.of_channel(WHATSAPP_ID)
        assert delivery.status == DeliveryStatus.SENDING
        assert [x for x, _ in channel.sent] == [IFTTT_ID]

        expired = delivery.model_copy(update={"claimed_at": delivery.claimed_at - CLAIM_LEASE - timedelta(seconds=1)})
        deliveries.records[str(user.id), delivery.id] = expired
        notify()
        assert [x for x, _ in channel.sent] == [IFTTT_ID, WHATSAPP_ID]

    def test_retry_of_a_blocked_message_says_which_attempt_it_is(
        self, notify: Callable[[], None], channel: FakeChannel, deliveries: FakeDeliveries, user: User
    ) -> None:
        """Should identify each attempt, so late reports aren't mixed up."""
        notify()
        delivery = deliveries.of_channel(WHATSAPP_ID)
        past = delivery.claimed_at - timedelta(hours=2)
        deliveries.records[str(user.id), delivery.id] = delivery.block(past, 1, "63049")
        notify()
        assert [receipt.attempt for x, receipt in channel.sent if x == WHATSAPP_ID] == [1, 2]
