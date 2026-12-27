import json
from base64 import b64encode
from collections.abc import Generator
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import pytest
from cumplo_common.database import firestore
from cumplo_common.models import Delivery, DeliveryStatus, FundingRequest, PublicEvent, User
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from cumplo_herald.adapters.channels import whatsapp
from cumplo_herald.adapters.twilio import build_status_url
from cumplo_herald.dependencies import get_deliveries
from cumplo_herald.main import app
from cumplo_herald.ports import Receipt
from tests.conftest import IFTTT_ID, WHATSAPP_ID, FakeDeliveries

EVENT = PublicEvent.FUNDING_REQUEST_PROMISING


@pytest.fixture
def api(deliveries: FakeDeliveries, user: User, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    users = MagicMock()
    users.get.return_value = user
    monkeypatch.setitem(firestore.client.__dict__, "users", users)
    app.dependency_overrides[get_deliveries] = lambda: deliveries
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def create(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    client.messages.create.return_value.sid = "SM1"
    monkeypatch.setattr(whatsapp, "get_client", lambda: client)
    return client.messages.create


class TestNotify:
    @staticmethod
    def push(api: TestClient, funding_request: FundingRequest) -> int:
        data = b64encode(json.dumps(funding_request.json()).encode()).decode()
        message = {"data": data, "messageId": "1", "attributes": {"id_user": "x"}}
        return api.post(f"/{EVENT}/notify", json={"message": message, "subscription": "x"}).status_code

    def test_repeated_event_is_acknowledged(
        self, api: TestClient, create: MagicMock, user: User, funding_request: FundingRequest
    ) -> None:
        """
        Should answer 204 both times.

        Pub/Sub takes any other answer as a failure.

        """
        del user.channels[IFTTT_ID]
        assert [self.push(api, funding_request) for _ in range(3)] == [204, 204, 204]
        create.assert_called_once()

    def test_failure_asks_for_a_retry(
        self, api: TestClient, create: MagicMock, user: User, funding_request: FundingRequest
    ) -> None:
        """Should answer an error, and send the alert when it's retried."""
        del user.channels[IFTTT_ID]
        create.side_effect = [RuntimeError("Down"), MagicMock(sid="SM1")]
        assert [self.push(api, funding_request) for _ in range(3)] == [502, 204, 204]

    def test_requires_authentication(self, api: TestClient) -> None:
        """Should reject anonymous requests."""
        assert api.post(f"/{EVENT}/notify", json={}).status_code == 401


def sign(token: str, receipt: Receipt, form: dict[str, str]) -> str:
    return RequestValidator(token).compute_signature(build_status_url(receipt), form)


class TestStatus:
    @pytest.fixture
    def delivery(self, deliveries: FakeDeliveries) -> Delivery:
        delivery = Delivery.new(EVENT, 123, WHATSAPP_ID)
        deliveries.records["user", delivery.id] = delivery
        return delivery

    @staticmethod
    def post(api: TestClient, delivery: Delivery, form: dict[str, str], signature: str, attempt: int = 1) -> int:
        query = urlsplit(build_status_url(Receipt("user", delivery.id, attempt))).query
        headers = {"X-Twilio-Signature": signature}
        return api.post(f"/whatsapp/status?{query}", data=form, headers=headers).status_code

    def report(self, api: TestClient, delivery: Delivery, status: str, code: str = "", attempt: int = 1) -> int:
        form = {"MessageSid": "SM1", "MessageStatus": status, "ErrorCode": code, "SomethingNew": "x"}
        signature = sign("token", Receipt("user", delivery.id, attempt), form)
        return self.post(api, delivery, form, signature, attempt)

    @pytest.mark.parametrize(
        ("report", "expected"),
        [
            (("queued", ""), DeliveryStatus.SENDING),
            (("sent", ""), DeliveryStatus.SENT),
            (("delivered", ""), DeliveryStatus.DELIVERED),
            (("read", ""), DeliveryStatus.DELIVERED),
            (("undelivered", "63049"), DeliveryStatus.BLOCKED),
            (("failed", "63049"), DeliveryStatus.BLOCKED),
            (("undelivered", "30008"), DeliveryStatus.BLOCKED),
            (("undelivered", "63024"), DeliveryStatus.FAILED),
        ],
    )
    def test_reports(
        self,
        api: TestClient,
        deliveries: FakeDeliveries,
        delivery: Delivery,
        report: tuple[str, str],
        expected: DeliveryStatus,
    ) -> None:
        """Should record what each report means."""
        assert self.report(api, delivery, *report) == 204
        assert deliveries.of_channel(WHATSAPP_ID).status == expected

    def test_out_of_order_and_repeated(self, api: TestClient, deliveries: FakeDeliveries, delivery: Delivery) -> None:
        """Should stay delivered."""
        for status in ("delivered", "sent", "delivered", "undelivered"):
            assert self.report(api, delivery, status) == 204
        assert deliveries.of_channel(WHATSAPP_ID).status == DeliveryStatus.DELIVERED

    def test_report_of_a_previous_attempt(
        self, api: TestClient, deliveries: FakeDeliveries, delivery: Delivery
    ) -> None:
        """Should not block the current attempt."""
        deliveries.records["user", delivery.id] = delivery.model_copy(update={"attempts": 2})
        self.report(api, delivery, "undelivered", "63049", attempt=1)
        assert deliveries.of_channel(WHATSAPP_ID).status == DeliveryStatus.SENDING

    def test_unknown_delivery_is_acknowledged(self, api: TestClient) -> None:
        """Should not make Twilio insist."""
        assert self.report(api, Delivery.new(EVENT, 999, "other"), "delivered") == 204

    def test_wrong_signature(self, api: TestClient, deliveries: FakeDeliveries, delivery: Delivery) -> None:
        """Should reject what Twilio didn't sign, and change nothing."""
        form = {"MessageStatus": "delivered"}
        for signature in ("", "invalid", sign("other", Receipt("user", delivery.id, 1), form)):
            assert self.post(api, delivery, form, signature) == 401
        assert deliveries.of_channel(WHATSAPP_ID).status == DeliveryStatus.SENDING

    def test_signature_covers_the_delivery(
        self, api: TestClient, deliveries: FakeDeliveries, delivery: Delivery
    ) -> None:
        """Should not let a valid signature be used for another delivery."""
        form = {"MessageStatus": "delivered"}
        assert self.post(api, delivery, form, sign("token", Receipt("user", "another", 1), form)) == 401
        assert deliveries.of_channel(WHATSAPP_ID).status == DeliveryStatus.SENDING
