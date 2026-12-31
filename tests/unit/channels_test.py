import json
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlsplit

import pytest
from cumplo_common.integrations.cloud_tasks import CloudTasks
from cumplo_common.models import CreatedInvestment, FundingRequest, MonthlySummary, PublicEvent, ReceivedPayment, User
from requests.exceptions import ConnectionError as BrokenConnectionError
from requests.exceptions import ConnectTimeout, ReadTimeout
from twilio.base.exceptions import TwilioRestException

from cumplo_herald.adapters.channels import build_channel, whatsapp
from cumplo_herald.adapters.channels.ifttt import IFTTT
from cumplo_herald.adapters.channels.webhook import Webhook
from cumplo_herald.ports import (
    Channel,
    ChannelRejectedError,
    ChannelUnavailableError,
    ChannelUncertainError,
    Receipt,
)
from tests.conftest import IFTTT_ID, WHATSAPP_ID, build_funding_request

EVENT = PublicEvent.FUNDING_REQUEST_PROMISING
RECEIPT = Receipt("user", "funding_request.promising-123-channel", 2)


@pytest.fixture
def create(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    client.messages.create.return_value.sid = "SM1"
    monkeypatch.setattr(whatsapp, "get_client", lambda: client)
    return client.messages.create


def send_whatsapp(user: User, funding_request: FundingRequest) -> str | None:
    return build_channel(user, user.channels[WHATSAPP_ID]).notify(EVENT, funding_request, RECEIPT)


class TestWhatsapp:
    def test_message(self, user: User, create: MagicMock, funding_request: FundingRequest) -> None:
        """Should fill the template and ask for a report about this attempt."""
        assert send_whatsapp(user, funding_request) == "SM1"
        arguments = create.call_args.kwargs
        assert arguments["to"] == "whatsapp:+56900000000"
        assert arguments["content_sid"] == "HX1"
        assert json.loads(arguments["content_variables"]) == {
            "borrower": "Empresa De Ejemplo",
            "duration": "45 days",
            "credit_type": "Factoring",
            "installments": "1",
            "payment_history": "90% (10)",
            "funding_request_id": "123",
            "monthly_profit_rate": "1.35",
        }
        url = urlsplit(arguments["status_callback"])
        assert f"{url.scheme}://{url.netloc}{url.path}" == "https://gateway.test/whatsapp/status"
        assert parse_qs(url.query) == {"id_user": ["user"], "id_delivery": [RECEIPT.id_delivery], "attempt": ["2"]}

    @pytest.mark.parametrize(
        ("on_time", "cured", "expected"),
        [(0, 0, "New"), (1, 0, "100% (1)"), (0, 3, "0% (3)"), (999, 1, "99% (1000)"), (2, 1, "66% (3)")],
    )
    def test_payment_history(self, user: User, create: MagicMock, on_time: int, cured: int, expected: str) -> None:
        """Should say 100% only when every credit was paid on time."""
        send_whatsapp(user, build_funding_request(on_time=on_time, cured=cured))
        assert json.loads(create.call_args.kwargs["content_variables"])["payment_history"] == expected

    def test_company_without_name(self, user: User, create: MagicMock, funding_request: FundingRequest) -> None:
        """Should use the debtor's name, or say that it's unknown."""
        funding_request.borrower.name = None
        send_whatsapp(user, funding_request)
        assert json.loads(create.call_args.kwargs["content_variables"])["borrower"] == "Unknown"

        data = funding_request.model_dump()
        debtor = {"share": 100, "name": "PAGADOR", "portfolio": data["borrower"]["portfolio"]}
        send_whatsapp(user, FundingRequest.model_validate({**data, "debtors": [debtor]}))
        assert json.loads(create.call_args.kwargs["content_variables"])["borrower"] == "Pagador"

    def test_payment(self, user: User, create: MagicMock, payment: ReceivedPayment) -> None:
        """Should use its own template, and write the amounts as in Chile."""
        channel = build_channel(user, user.channels[WHATSAPP_ID])
        assert channel.supports(PublicEvent.PAYMENT_RECEIVED)
        channel.notify(PublicEvent.PAYMENT_RECEIVED, payment, RECEIPT)
        assert create.call_args.kwargs["content_sid"] == "HX2"
        assert json.loads(create.call_args.kwargs["content_variables"]) == {
            "received": "$1.234.567",
            "borrower": "Empresa Spa",
            "profit": "-$1.500",
            "pending": "$900",
        }

    def test_investment(
        self, user: User, create: MagicMock, investment: CreatedInvestment, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Should wait until its template is set, and then fill every variable."""
        event = PublicEvent.INVESTMENT_CREATED
        channel = build_channel(user, user.channels[WHATSAPP_ID])
        assert not channel.supports(event)
        monkeypatch.setitem(whatsapp.TWILIO_CONTENT_SID, event, "HX4")
        assert channel.supports(event)
        channel.notify(event, investment, RECEIPT)
        assert create.call_args.kwargs["content_sid"] == "HX4"
        assert json.loads(create.call_args.kwargs["content_variables"]) == {
            "amount": "$500.000",
            "borrower": "Empresa Spa",
            "profit": "$27.350",
            "days": "90",
        }

    def test_summary(
        self, user: User, create: MagicMock, summary: MonthlySummary, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Should wait until its template is approved, and then show zeros properly."""
        event = PublicEvent.PORTFOLIO_MONTHLY_SUMMARY
        channel = build_channel(user, user.channels[WHATSAPP_ID])
        assert not channel.supports(event)
        monkeypatch.setitem(whatsapp.TWILIO_CONTENT_SID, event, "HX3")
        assert channel.supports(event)
        channel.notify(event, summary, RECEIPT)
        assert json.loads(create.call_args.kwargs["content_variables"]) == {
            "month": "December",
            "profit": "$0",
            "average": "New",
            "to_receive": "$4.567.890",
            "late": "$0",
        }

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (TwilioRestException(400, "", code=21211), ChannelRejectedError),
            (TwilioRestException(400, "", code=63024), ChannelRejectedError),
            (TwilioRestException(400, "", code=21655), ChannelUnavailableError),  # NOTE: Our template is wrong
            (TwilioRestException(401, "", code=20003), ChannelUnavailableError),
            (TwilioRestException(429, "", code=20429), ChannelUnavailableError),
            (TwilioRestException(503, ""), ChannelUncertainError),
            (ConnectTimeout(), ChannelUnavailableError),
            (ReadTimeout(), ChannelUncertainError),
            (BrokenConnectionError(), ChannelUncertainError),
        ],
    )
    def test_failures(
        self,
        user: User,
        create: MagicMock,
        funding_request: FundingRequest,
        error: Exception,
        expected: type[Exception],
    ) -> None:
        """Should tell apart what was not sent, what may have been sent, and what can't be sent."""
        create.side_effect = error
        with pytest.raises(expected):
            send_whatsapp(user, funding_request)

    def test_errors_hide_the_phone_number(self, user: User, create: MagicMock, funding_request: FundingRequest) -> None:
        """Should not leak personal data into the logs."""
        create.side_effect = TwilioRestException(400, "", msg="Bad number +56900000000", code=21655)
        with pytest.raises(ChannelUnavailableError) as error:
            send_whatsapp(user, funding_request)
        assert "+569" not in str(error.value)


class TestQueuedChannels:
    @pytest.fixture
    def create_task(self, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
        mock = MagicMock()
        mock.return_value.name = "task"
        monkeypatch.setattr(CloudTasks, "create_task", mock)
        return mock

    def test_ifttt(self, user: User, create_task: MagicMock, funding_request: FundingRequest) -> None:
        """Should show the payment history and a working link."""
        channel = build_channel(user, user.channels[IFTTT_ID])
        assert channel.notify(EVENT, funding_request, RECEIPT) == "task"
        assert create_task.call_args.kwargs["payload"] == {
            "value1": "💹 1.35% | ⏳ 45 days | 🤝 90% (10)",
            "value2": "N° 123 - Factoring",
            "value3": "https://example.com/simulador/123",
        }

    def test_ifttt_portfolio(
        self,
        user: User,
        create_task: MagicMock,
        payment: ReceivedPayment,
        summary: MonthlySummary,
        investment: CreatedInvestment,
    ) -> None:
        """Should say the most important in the title."""
        channel = build_channel(user, user.channels[IFTTT_ID])
        channel.notify(PublicEvent.PAYMENT_RECEIVED, payment, RECEIPT)
        assert create_task.call_args.kwargs["payload"] == {
            "value1": "💰 Profit -$1.500 | Pending $900",
            "value2": "$1.234.567 from Empresa Spa",
            "value3": "https://inversionistas.cumplo.cl",
        }
        channel.notify(PublicEvent.PORTFOLIO_MONTHLY_SUMMARY, summary, RECEIPT)
        assert (
            create_task.call_args.kwargs["payload"]["value1"] == "📈 Average New | 💰 To receive $4.567.890 | Late $0"
        )
        assert create_task.call_args.kwargs["payload"]["value2"] == "December profit: $0"
        channel.notify(PublicEvent.INVESTMENT_CREATED, investment, RECEIPT)
        assert create_task.call_args.kwargs["payload"] == {
            "value1": "💰 Profit $27.350 | ⏳ 90 days",
            "value2": "$500.000 invested in Empresa Spa",
            "value3": "https://inversionistas.cumplo.cl",
        }

    @pytest.mark.parametrize("type_", [IFTTT, Webhook])
    def test_every_event_has_a_writer(self, type_: type[Channel]) -> None:
        """Should not forget a new event."""
        assert set(type_.writers) == set(PublicEvent) == set(whatsapp.Whatsapp.writers)

    def test_webhook(self, user: User, create_task: MagicMock, funding_request: FundingRequest) -> None:
        """Should send the whole funding request, ready to be converted to JSON."""
        data: dict[str, Any] = user.model_dump()
        id_ = "01HNQVAV9GFV5NB80ZEVV9AWC2"
        data["channels"] = {id_: {"id": id_, "type_": "WEBHOOK", "url": "https://example.com", "enabled_events": "all"}}
        owner = User.model_validate(data)
        build_channel(owner, owner.channels[id_]).notify(EVENT, funding_request, RECEIPT)
        payload = json.loads(json.dumps(create_task.call_args.kwargs["payload"]))
        assert payload == {"event": "funding_request.promising", "data": funding_request.json()}
