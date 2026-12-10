"""A reply that comes from another address, and a bounce with no In-Reply-To.

People answer from a mailbox other than the one DealWren wrote to: the
company's site lists info@, and the owner answers from a personal Gmail.
The reply still names the email it answers (In-Reply-To), so it belongs to
the person that email went to: their follow-ups stop and an opt-out holds.

A delivery report has no In-Reply-To. It attaches the returned email, and
that email's Message-ID says which send bounced.
"""

from email.message import EmailMessage

import pytest
import pytest_asyncio

from dealwren.integrations.mail_provider import InboundMessage, returned_message_id
from dealwren.integrations.smtp_mail import SmtpImapProvider
from dealwren.state import StateManager
from tests.test_outbox_native import FakeProvider, _now_iso, make_handler, seed_prospect


@pytest_asyncio.fixture
async def state(tmp_path):
    s = StateManager(str(tmp_path / "r.db"))
    await s.init_db()
    return s


async def _sent_then_queued(state, pid):
    first = await state.add_outbox_item(
        prospect_id=pid, to_email="info@acme.example", subject="s1", body="b",
        send_at=_now_iso(), status="approved", campaign_id="c1", step=1,
    )
    await state.update_outbox_item(first, status="sent", message_id="<m1@x>", sent_at=_now_iso())
    await state.add_outbox_item(
        prospect_id=pid, to_email="info@acme.example", subject="s2", body="b",
        send_at=_now_iso(), status="approved", campaign_id="c1", step=2,
    )


@pytest.mark.asyncio
async def test_an_opt_out_from_another_address_stops_the_follow_ups(state):
    pid = await seed_prospect(state, email="info@acme.example", status="contacted")
    await _sent_then_queued(state, pid)
    provider = FakeProvider()
    provider.inbound = [InboundMessage(
        provider_id="in1", from_email="acme.owner@gmail.example",
        subject="Re: s1", body="unsubscribe please", in_reply_to="<m1@x>",
    )]
    await make_handler(state, provider)._run_native()

    assert (await state.get_prospect(pid)).status == "opted_out"
    assert len(await state.get_outbox(status="cancelled")) == 1


@pytest.mark.asyncio
async def test_a_stranger_answering_nothing_of_ours_matches_nobody(state):
    pid = await seed_prospect(state, email="info@acme.example", status="contacted")
    await _sent_then_queued(state, pid)
    provider = FakeProvider()
    provider.inbound = [InboundMessage(
        provider_id="in1", from_email="someone@else.example",
        subject="hello", body="unsubscribe please", in_reply_to="<not-ours@y>",
    )]
    await make_handler(state, provider)._run_native()

    assert (await state.get_prospect(pid)).status == "contacted"
    assert await state.get_outbox(status="cancelled") == []


def _bounce(returned: EmailMessage, whole: bool = True) -> bytes:
    report = EmailMessage()
    report["From"] = "MAILER-DAEMON@relay.example"
    report["To"] = "sender@x.example"
    report["Subject"] = "Undelivered Mail Returned to Sender"
    report.set_content("Mailbox full")
    if whole:
        report.add_attachment(returned)
    else:
        headers = "".join(f"{k}: {v}\n" for k, v in returned.items())
        report.add_attachment(headers, subtype="rfc822-headers")
    return report.as_bytes()


@pytest.mark.parametrize("whole", [True, False])
def test_a_bounce_names_the_email_it_returns(whole):
    returned = EmailMessage()
    returned["From"] = "sender@x.example"
    returned["To"] = "info@acme.example"
    returned["Subject"] = "s1"
    returned["Message-ID"] = "<m1@x>"
    returned.set_content("hello")

    msg = SmtpImapProvider._parse_rfc822(_bounce(returned, whole=whole))
    assert msg.is_bounce
    assert msg.in_reply_to == "<m1@x>"


def test_a_message_with_nothing_attached_names_nothing():
    plain = EmailMessage()
    plain.set_content("hi")
    assert returned_message_id(plain) == ""
