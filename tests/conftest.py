"""Shared test configuration."""

import os
from collections.abc import Callable
from datetime import date
from typing import Any

# NOTE: Must be set before the application is imported
os.environ |= {
    "IS_TESTING": "1",
    "CUMPLO_BASE_URL": "https://example.com/simulador",
    "TWILIO_AUTH_TOKEN": "token",
    "TWILIO_ACCOUNT_SID": "AC1",
    "TWILIO_SENDER_PHONE_NUMBER": "+10000000000",
    "TWILIO_MESSAGING_SERVICE_SID": "MG1",
    "TWILIO_CONTENT_SID": '{"funding_request.promising": "HX1", "payment.received": "HX2"}',
    "TWILIO_STATUS_URL": "https://gateway.test/whatsapp/status",
}

import pytest
import ulid
from cumplo_common.models import CreatedInvestment, Delivery, FundingRequest, MonthlySummary, ReceivedPayment, User

WHATSAPP_ID = "01HNQV9YFK3JZW69Z0CT3QK1QB"
IFTTT_ID = "01HNQVAV9GFV5NB80ZEVV9AWC1"
WEBHOOK_ID = "01HNQVAV9GFV5NB80ZEVV9AWC2"


class FakeDeliveries:
    """Record of deliveries kept in memory, with the same rules as the real one."""

    def __init__(self) -> None:
        self.records: dict[tuple[str, str], Delivery] = {}

    def claim(self, id_user: str, delivery: Delivery) -> Delivery | None:
        """Claim a delivery."""
        existing = self.records.get((id_user, delivery.id))
        if existing and not existing.is_claimable(delivery.claimed_at):
            return None
        claimed = existing.claim(delivery.claimed_at) if existing else delivery
        self.records[id_user, delivery.id] = claimed
        return claimed

    def update(self, id_user: str, id_delivery: str, change: Callable[[Delivery], Delivery]) -> Delivery | None:
        """Change a delivery."""
        if not (existing := self.records.get((id_user, id_delivery))):
            return None
        self.records[id_user, id_delivery] = change(existing)
        return self.records[id_user, id_delivery]

    def of_channel(self, id_channel: str) -> Delivery:
        """Get the only delivery of a channel."""
        [delivery] = [x for x in self.records.values() if x.channel_id == id_channel]
        return delivery


def build_funding_request(on_time: int = 9, cured: int = 1, installments: int = 1, **changes: Any) -> FundingRequest:
    """Build a funding request whose borrower has the given history."""
    counts = {"on_time": on_time, "cured": cured, "active": 3, "overdue": 0, "delinquent": 0}
    amount = 1_020_000 / installments
    installment = {"amount": amount, "capital": 1, "exit_fee": 0, "interest": 0, "date": "2027-01-01T00:00:00Z"}
    data = {
        "id": 123,
        "amount": 1000,
        "irr": "18.44",
        "due_date": "2027-01-01",
        "raised_amount": 0,
        "maximum_investment": 1000,
        "investors": 0,
        "raised_percentage": 0,
        "credit_type": "FACTORING",
        "currency": "CLP",
        "duration": {"unit": "DAY", "value": 45},
        "simulation": {"exit_fee": 0, "upfront_fee": 0, "net_returns": 0, "installments": [installment] * installments},
        "borrower": {
            "name": "EMPRESA DE EJEMPLO",
            "portfolio": {k: {"count": v, "amount": v} for k, v in counts.items()},
        },
    }
    return FundingRequest.model_validate(data | changes)


@pytest.fixture
def deliveries() -> FakeDeliveries:
    """Provide an empty record of deliveries."""
    return FakeDeliveries()


@pytest.fixture
def funding_request() -> FundingRequest:
    """Provide an ordinary funding request."""
    return build_funding_request()


@pytest.fixture
def payment() -> ReceivedPayment:
    """Provide a payment that leaves part of the credit pending."""
    return ReceivedPayment(
        id=7, id_credit=1, borrower="EMPRESA SPA", date=date(2027, 1, 4), received=1_234_567, profit=-1_500, pending=900
    )


@pytest.fixture
def investment() -> CreatedInvestment:
    """Provide a new investment."""
    return CreatedInvestment(id=8, borrower="EMPRESA SPA", amount=500_000, profit=27_350, days=90)


@pytest.fixture
def summary() -> MonthlySummary:
    """Provide the summary of somebody's first month, with nothing earned."""
    return MonthlySummary(id=202612, profit=0, average=None, to_receive=4_567_890, late=0)


@pytest.fixture
def user() -> User:
    """Provide a user with WhatsApp and IFTTT."""
    return User.model_validate({
        "id": str(ulid.new()),
        "api_key": "key",
        "email": "user@example.com",
        "name": "User",
        "channels": {
            IFTTT_ID: {"id": IFTTT_ID, "type_": "IFTTT", "key": "abc", "event": "alert"},
            WHATSAPP_ID: {"id": WHATSAPP_ID, "type_": "WHATSAPP", "phone_number": "+56900000000"},
        },
    })
