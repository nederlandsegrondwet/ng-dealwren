"""Gmail rate limits are retried; permission errors and sends are not.

Gmail answers a client reading too fast with 429, a 5xx, or a 403 whose body
says the per-user quota is spent. Before this, any of those ended the request
at once, which aborted the whole 7-day inbox read — and a read that cannot
finish blocks the heartbeat's send phase for that cycle.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from dealwren.integrations import gmail as gmail_mod
from dealwren.integrations.gmail import GmailProvider

QUOTA_BODY = (
    '{"error": {"code": 403, "message": "Quota exceeded for quota metric '
    "'Total Query Cost' and limit 'Units per minute per user'\", "
    '"errors": [{"reason": "rateLimitExceeded"}]}}'
)
FORBIDDEN_BODY = (
    '{"error": {"code": 403, "message": "Request had insufficient '
    'authentication scopes.", "errors": [{"reason": "insufficientPermissions"}]}}'
)


def provider(responses, monkeypatch):
    """A provider whose transport replays ``responses``, with no real waiting."""
    monkeypatch.setattr(gmail_mod, "_retry_delay", lambda *a, **k: 0.0)
    calls = []

    def handler(request):
        calls.append(request)
        return responses[min(len(calls) - 1, len(responses) - 1)]

    p = GmailProvider(SimpleNamespace(), SimpleNamespace(),
                      transport=httpx.MockTransport(handler))
    p._token = AsyncMock(return_value="synthetic-token")   # never a real sign-in
    return p, calls


def ok(payload=None):
    return httpx.Response(200, json=payload if payload is not None else {"id": "m1"})


@pytest.mark.asyncio
@pytest.mark.parametrize("first", [
    httpx.Response(403, text=QUOTA_BODY),
    httpx.Response(429, text="slow down"),
    httpx.Response(503, text="backend error"),
])
async def test_rate_limit_is_retried_then_succeeds(first, monkeypatch):
    p, calls = provider([first, ok({"id": "m1"})], monkeypatch)
    assert await p._request("GET", "/messages/m1") == {"id": "m1"}
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_permission_error_is_not_retried(monkeypatch):
    """A 403 that is a real refusal must fail at once, not retry four times."""
    p, calls = provider([httpx.Response(403, text=FORBIDDEN_BODY)], monkeypatch)
    assert await p._request("GET", "/messages/m1") is None
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_retries_are_bounded(monkeypatch):
    p, calls = provider([httpx.Response(429, text="slow down")], monkeypatch)
    assert await p._request("GET", "/messages/m1") is None
    assert len(calls) == gmail_mod.MAX_RETRIES + 1


@pytest.mark.asyncio
async def test_a_send_is_never_retried(monkeypatch):
    """A rate-limited send stays one failed send: retrying risks two emails."""
    p, calls = provider([httpx.Response(429, text="slow down"), ok()], monkeypatch)
    assert await p._request("POST", "/messages/send", sending=True) is None
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_transport_error_is_retried_but_not_when_sending(monkeypatch):
    monkeypatch.setattr(gmail_mod, "_retry_delay", lambda *a, **k: 0.0)
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("connection reset")
        return ok({"id": "m1"})

    p = GmailProvider(SimpleNamespace(), SimpleNamespace(),
                      transport=httpx.MockTransport(handler))
    p._token = AsyncMock(return_value="synthetic-token")
    assert await p._request("GET", "/messages/m1") == {"id": "m1"}
    assert len(calls) == 2

    calls.clear()
    with pytest.raises(RuntimeError):
        await p._request("POST", "/messages/send", sending=True)
    assert len(calls) == 1


def test_retry_after_header_wins_over_backoff():
    assert gmail_mod._retry_delay(0, "7") == 7.0
    assert gmail_mod._retry_delay(0, "not-a-number") <= gmail_mod.MAX_BACKOFF


def test_backoff_never_exceeds_its_cap():
    """The jitter must be inside the cap, not multiplied over it.

    Sampled, because the jitter is random: capping before multiplying let
    a wait reach 1.5x MAX_BACKOFF about half the time.
    """
    assert max(gmail_mod._retry_delay(a) for a in range(12)
               for _ in range(500)) <= gmail_mod.MAX_BACKOFF
