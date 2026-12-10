"""Only bounces of DealWren's own emails count toward the bounce-rate kill switch.

A mailbox on a warmup service sends warmup mail too, and its bounces land in
the same inbox. They say nothing about DealWren's list, so they mustn't pause
sending. A delay notice isn't a bounce at all: the server is still retrying.
"""

from datetime import datetime, timezone

import pytest
from dealwren.integrations.mail_provider import InboundMessage
from tests.test_outbox_native import (  # noqa: F401  (state is a fixture)
    FakeProvider, make_handler, seed_prospect, state,
)


def _now_iso():
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


async def _sent(state, email="jane@example.com", message_id="<m1@x>"):
    pid = await seed_prospect(state, email=email, status="contacted")
    item = await state.add_outbox_item(prospect_id=pid, to_email=email, subject="s", body="b",
                                       send_at=_now_iso(), status="approved", campaign_id="c1", step=1)
    await state.update_outbox_item(item, status="sent", message_id=message_id, sent_at=_now_iso())
    return pid


def _dsn(kind, in_reply_to, pid="b1"):
    return InboundMessage(provider_id=pid, from_email="mailer-daemon@googlemail.com",
                          subject=f"Delivery Status Notification ({kind})", body="x",
                          in_reply_to=in_reply_to, is_bounce=True)


async def _count(state):
    return int(await state.get_setting("bounce_count") or 0)


@pytest.mark.asyncio
async def test_bounce_of_our_email_counts(state):
    await _sent(state)
    provider = FakeProvider()
    provider.inbound = [_dsn("Failure", "<m1@x>")]
    await make_handler(state, provider)._run_native()
    assert await _count(state) == 1
    assert await state.is_suppressed("jane@example.com") == "bounced"


@pytest.mark.asyncio
async def test_unmatched_bounce_does_not_count(state):
    await _sent(state)
    provider = FakeProvider()
    provider.inbound = [_dsn("Failure", "<warmup-123@example.net>")]
    await make_handler(state, provider)._run_native()
    assert await _count(state) == 0
    assert not await state.get_setting("sending_paused")


@pytest.mark.asyncio
async def test_delay_notice_is_not_a_bounce(state):
    await _sent(state)
    provider = FakeProvider()
    provider.inbound = [_dsn("Delay", "<m1@x>")]
    await make_handler(state, provider)._run_native()
    assert await _count(state) == 0
    assert await state.is_suppressed("jane@example.com") is None
