"""End-to-end: the real heartbeat, agents, Brain and Codex adapter, driven
through the scripted Codex CLI (tests/fake_codex.py).

Everything outside DealWren is a fixture: a disposable database and config,
a capturing mail transport (nothing is ever sent over the network), a
stubbed Scout and profiler (they would reach the internet), and a fake
ChatGPT login. These tests check what an operator would see across whole
heartbeat cycles: what is queued or sent, what is consumed, what is
counted, and what happens when Codex can't be used.
"""

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

import dealwren.brain as brain_mod
import dealwren.codex as hc
import dealwren.integrations.quota as quota_mod

# The Codex provider supports macOS and Linux only (see dealwren.codex).
pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="the Codex provider isn't supported on Windows")
import dealwren.main as main_mod
from dealwren.config import EnvConfig, DealWrenConfig
from dealwren.integrations.mail_provider import InboundMessage
from dealwren.models.conversation import Conversation, Message
from dealwren.state import StateManager
from tests.test_codex import _write_login
from tests.test_outbox_native import FakeProvider, _now_iso, seed_prospect

FAKE = str(Path(__file__).with_name("fake_codex.py"))
FIXTURES = Path(__file__).with_name("fixtures")

BASE = {
    "persona": {"name": "DealWren", "company": "Acme Tools", "role": "BD",
                "email": "dealwren@acme.example", "linkedin": "", "tone": "direct"},
    "product": {"name": "Widget", "description": "Widgets for teams", "pricing": "$10",
                "key_benefits": ["fast"], "objection_responses": {}},
    "icp": {"industries": ["software"], "company_size": "10-50", "titles": ["VP"],
            "geography": ["US"]},
    "channels": {"email": {"provider": "smtp", "require_approval": True}},
}

FAKE_CLAUDE = (
    "import json, sys; sys.stdin.read() if not sys.stdin.isatty() else None; "
    "print(json.dumps({'type': 'result', 'result': 'question', 'session_id': 's',"
    " 'usage': {'input_tokens': 3, 'output_tokens': 1}}))"
)


class Harness:
    """One disposable DealWren install wired to fixtures."""

    def __init__(self, monkeypatch, tmp_path, provider="codex", model="gpt-5.5", db=None):
        self.tmp = tmp_path
        self.monkeypatch = monkeypatch
        self.log = tmp_path / "codex.log"
        self.scenario = "smart"
        self.native = tmp_path / "native-codex"
        self.native.mkdir(exist_ok=True)
        _write_login(self.native)
        self.state = StateManager(str(db or tmp_path / "dealwren.db"))
        self.mail = FakeProvider()
        self.cycles = 0
        self.stop_after = 1
        self.between = {}
        self.scout_runs = 0
        self.set_config(provider, model)

        runtimes = tmp_path / "runtimes"
        runtimes.mkdir(exist_ok=True)
        monkeypatch.setattr(tempfile, "tempdir", str(runtimes))
        monkeypatch.setattr(hc, "find_codex", lambda: "codex")
        monkeypatch.setattr(hc, "native_codex_home", lambda: self.native)
        monkeypatch.setattr(brain_mod, "RETRY_BASE_DELAY", 0)
        # Never this machine's real Claude login: its live quota would decide
        # whether the Claude cycles run. No login means DealWren's call count.
        monkeypatch.setattr(quota_mod, "get_oauth_token", lambda: None)
        real_exec = asyncio.create_subprocess_exec

        async def exec_routed(program, *args, **kwargs):
            if program == "codex":
                return await real_exec(sys.executable, FAKE, self.scenario, str(self.log),
                                       *args, **kwargs)
            if program == "claude":
                return await real_exec(sys.executable, "-c", FAKE_CLAUDE, **kwargs)
            raise AssertionError(f"unexpected subprocess {program!r}")

        monkeypatch.setattr(asyncio, "create_subprocess_exec", exec_routed)

        import dealwren.agents.handler as handler_mod
        import dealwren.agents.scout as scout_mod
        import dealwren.agents.sender as sender_mod

        monkeypatch.setattr(handler_mod, "get_mail_provider", lambda c, e: self.mail)
        monkeypatch.setattr(sender_mod, "get_mail_provider", lambda c, e: self.mail)

        async def scout_run(_self):
            self.scout_runs += 1

        async def no_profile(state, limit=25, **_):
            return None

        monkeypatch.setattr(scout_mod.Scout, "run", scout_run)
        monkeypatch.setattr(main_mod, "run_profile_stage", no_profile)
        monkeypatch.setattr(main_mod, "load_config", lambda: self.config)
        monkeypatch.setattr(main_mod, "load_env", lambda: EnvConfig())
        monkeypatch.setattr(main_mod, "StateManager", lambda: self.state)
        monkeypatch.setattr(main_mod, "in_quiet_hours", lambda config: False)

        async def one_cycle_sleep(seconds, stop_event):
            self.cycles += 1
            step = self.between.get(self.cycles)
            if step is not None:
                result = step()
                if asyncio.iscoroutine(result):
                    await result
            return self.cycles >= self.stop_after

        monkeypatch.setattr(main_mod, "_interruptible_sleep", one_cycle_sleep)
        # Sender: no inter-send pacing sleeps.
        real_init = sender_mod.Sender.__init__

        def init_no_pacing(s, *a, **k):
            real_init(s, *a, **k)
            s.send_pacing = False

        monkeypatch.setattr(sender_mod.Sender, "__init__", init_no_pacing)

    def set_config(self, provider, model=""):
        brain = {"provider": provider}
        if model:
            brain["model"] = model
        self.config = DealWrenConfig(**BASE, brain=brain)

    async def run_cycles(self, n=1, between=None):
        """Run one heartbeat (one DealWren process) for ``n`` cycles.
        ``between[k]`` runs after cycle k, inside the same process."""
        self.cycles = 0
        self.stop_after = n
        self.between = between or {}
        await asyncio.wait_for(main_mod.heartbeat(asyncio.Event()), 120)

    def entries(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def count(self, key, value):
        return sum(1 for e in self.entries() if e.get(key) == value)

    async def status(self):
        return brain_mod.parse_brain_status(await self.state.get_setting(brain_mod.BRAIN_STATUS_KEY))

    def fail_from_call(self, n, scenario="hooks"):
        """Switch the CLI to ``scenario`` at the n-th model call (preflight
        checks aren't model calls), e.g. to fail the reply draft only. It
        stays failing until ``recover()``."""
        real_run = hc.CodexClient.run
        calls = {"n": 0}

        async def run(client, prompt, timeout, skip_if=None):
            calls["n"] += 1
            if calls["n"] == n:
                self.scenario = scenario
            return await real_run(client, prompt, timeout, skip_if=skip_if)

        self.monkeypatch.setattr(hc.CodexClient, "run", run)
        return calls

    def recover(self):
        """The operator fixes Codex; the paused Brain re-checks next cycle."""
        self.scenario = "smart"
        self.monkeypatch.setattr(brain_mod, "PROVIDER_RECHECK_SECONDS", 0)


@pytest.fixture
def dealwren(monkeypatch, tmp_path):
    return Harness(monkeypatch, tmp_path)


async def _open_thread(state, email="jane@acme.com"):
    pid = await seed_prospect(state, email=email, status="contacted")
    convo = Conversation(id="", prospect_id=pid, channel="email",
                         thread=[Message(sender="dealwren", content="Hi Jane, quick question?")])
    convo.id = await state.add_conversation(convo)
    return pid, convo.id


def _reply(body, provider_id="in-1", email="jane@acme.com"):
    return InboundMessage(provider_id=provider_id, from_email=email,
                          subject="Re: quick question", body=body, message_id=f"<{provider_id}@x>")


async def _approved_item(state, email="bob@beta.com"):
    pid = await seed_prospect(state, email=email, status="contacted")
    return await state.add_outbox_item(
        prospect_id=pid, to_email=email, subject="following up",
        body="Hi Bob, any thoughts on this?", send_at=_now_iso(), status="approved",
        campaign_id="c-1", step=2,
    )


# ── healthy operation ──


@pytest.mark.asyncio
async def test_reply_is_classified_answered_for_review_and_never_reprocessed(dealwren):
    await dealwren.state.init_db()
    pid, convo_id = await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Thanks. Could you share pricing details?")]

    await dealwren.run_cycles(2)  # the second cycle sees the same inbound message

    convo = await dealwren.state.get_conversation(convo_id)
    assert convo.intent == "interested"
    assert [m.sender for m in convo.thread] == ["dealwren", "prospect"]
    replies = await dealwren.state.get_outbox(status="pending_review")
    assert len(replies) == 1 and replies[0]["kind"] == "reply"
    assert replies[0]["body"].startswith("Happy to help")
    assert dealwren.mail.sent == []  # approval required: nothing leaves
    assert await dealwren.state.is_reply_processed("in-1")
    # Exactly two model calls (classify + draft), counted once, on Codex only.
    assert dealwren.count("cmd", "app-server") >= 2
    assert sum(1 for e in dealwren.entries() if "prompt_chars" in e) == 2
    assert await dealwren.state.get_usage_today("codex") == 2
    assert await dealwren.state.get_usage_today("claude") == 0
    rows = await dealwren.state.usage_by_provider(days=1)
    assert [(r["provider"], r["calls"]) for r in rows] == [("codex", 2)]
    assert (await dealwren.status()) == {}  # never paused


@pytest.mark.asyncio
async def test_approved_email_is_delivered_once_across_cycles(dealwren):
    await dealwren.state.init_db()
    await _approved_item(dealwren.state)
    await dealwren.run_cycles(3)
    assert [m["to"] for m in dealwren.mail.sent] == ["bob@beta.com"]
    assert len(await dealwren.state.get_outbox(status="sent")) == 1
    assert await dealwren.state.get_usage_today("codex") == 0  # sending needs no model


@pytest.mark.asyncio
async def test_writer_drafts_through_codex_and_waits_for_approval(dealwren):
    await dealwren.state.init_db()
    await seed_prospect(dealwren.state, email="jane@acme.com", status="new")
    # One cycle: the writer drafts, then (send phase, after it) the sender
    # stages the drafts for approval. Nothing is sent.
    await dealwren.run_cycles(1)
    drafts = await dealwren.state.get_outbox(status="pending_review")
    assert drafts and all(d["to_email"] == "jane@acme.com" for d in drafts)
    assert dealwren.mail.sent == []
    assert await dealwren.state.get_usage_today("codex") >= 1
    assert dealwren.scout_runs == 0


# ── the provider can't be used: pause, touch nothing, recover ──


@pytest.mark.asyncio
async def test_expired_login_pauses_everything_and_recovers_after_renewal(dealwren):
    await dealwren.state.init_db()
    _write_login(dealwren.native, expires_in=-60)
    auth = dealwren.native / "auth.json"
    _, convo_id = await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    await _approved_item(dealwren.state)

    await dealwren.run_cycles(2)
    # Paused before any agent ran: no reply consumed, no email sent, no
    # runtime started, and the reason is recorded for `dealwren status`.
    assert not await dealwren.state.is_reply_processed("in-1")
    assert dealwren.mail.sent == []
    assert dealwren.count("cmd", "app-server") == 0
    status = await dealwren.status()
    assert status["status"] == "paused" and "expired" in status["reason"]
    assert len((await dealwren.state.get_conversation(convo_id)).thread) == 1

    before = auth.read_bytes()
    _write_login(dealwren.native)  # the operator runs `codex login`
    renewed = auth.read_bytes()
    await dealwren.run_cycles(1)
    assert await dealwren.state.is_reply_processed("in-1")
    assert [m["to"] for m in dealwren.mail.sent] == ["bob@beta.com"]
    assert (await dealwren.status())["status"] == "ok"
    assert renewed != before and auth.read_bytes() == renewed  # DealWren never wrote it


@pytest.mark.asyncio
async def test_renewed_login_is_picked_up_without_a_restart(dealwren):
    await dealwren.state.init_db()
    _write_login(dealwren.native, refreshed_ago=9 * 86400)  # due for renewal
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    seen = {}

    async def still_paused():
        seen["processed"] = await dealwren.state.is_reply_processed("in-1")
        seen["launched"] = dealwren.count("cmd", "app-server")

    def renew():
        _write_login(dealwren.native)  # `codex login`, or the operator using Codex

    await dealwren.run_cycles(3, between={1: still_paused, 2: renew})
    assert seen == {"processed": False, "launched": 0}
    assert await dealwren.state.is_reply_processed("in-1")
    assert (await dealwren.status())["status"] == "ok"


@pytest.mark.asyncio
async def test_isolation_failure_mid_cycle_leaves_the_reply_for_later(dealwren, monkeypatch):
    await dealwren.state.init_db()
    _, convo_id = await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?"),
                           _reply("Another question", provider_id="in-2")]
    dealwren.scenario = "hooks"  # credential-free checks pass; the call's checks don't
    seen = {}

    def after_first():
        seen["launched"] = dealwren.count("cmd", "app-server")

    def after_second():
        seen["launched_after_second"] = dealwren.count("cmd", "app-server")
        # The operator fixes the Codex config; the periodic re-check resumes.
        dealwren.scenario = "smart"
        monkeypatch.setattr(brain_mod, "PROVIDER_RECHECK_SECONDS", 0)

    async def check_paused():
        assert not await dealwren.state.is_reply_processed("in-1")
        assert not await dealwren.state.is_reply_processed("in-2")
        convo = await dealwren.state.get_conversation(convo_id)
        assert convo.status == "open" and len(convo.thread) == 1  # not escalated
        assert await dealwren.state.get_outbox() == []
        assert (await dealwren.status())["status"] == "paused"
        assert "turn/start" not in [e.get("method") for e in dealwren.entries()]
        after_first()

    await dealwren.run_cycles(3, between={1: check_paused, 2: after_second})
    # Cycle 2 stayed paused without starting a runtime.
    assert seen["launched_after_second"] == seen["launched"]
    # Cycle 3 resumed and handled both replies exactly once.
    assert await dealwren.state.is_reply_processed("in-1")
    assert await dealwren.state.is_reply_processed("in-2")
    assert (await dealwren.status())["status"] == "ok"


@pytest.mark.asyncio
async def test_rejected_model_pauses_with_an_actionable_reason(monkeypatch, tmp_path):
    dealwren = Harness(monkeypatch, tmp_path, model="missing-model")  # absent from catalog
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    await dealwren.run_cycles(1)
    status = await dealwren.status()
    assert status["status"] == "paused" and "missing-model" in status["reason"]
    assert not await dealwren.state.is_reply_processed("in-1")
    assert sum(1 for e in dealwren.entries() if "prompt_chars" in e) == 0


@pytest.mark.asyncio
async def test_usage_limit_stops_calls_and_closes_the_budget(dealwren):
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.scenario = "usage_limit"
    turns = {}

    def after_first():
        turns["first"] = sum(1 for e in dealwren.entries() if e.get("method") == "turn/start")

    await dealwren.run_cycles(3, between={1: after_first})
    assert turns["first"] == 1  # one refused turn, not one per reply or retry
    # The next cycles in the same process keep the budget gate closed.
    assert sum(1 for e in dealwren.entries() if e.get("method") == "turn/start") == 1
    assert not await dealwren.state.is_reply_processed("in-1")


@pytest.mark.asyncio
async def test_restart_clears_a_stale_paused_status(dealwren):
    """A pause recorded before a restart must not keep showing once healthy."""
    await dealwren.state.init_db()
    await dealwren.state.set_setting(brain_mod.BRAIN_STATUS_KEY, json.dumps(
        {"provider": "codex", "status": "paused", "reason": "old", "since": "x"}))
    await dealwren.run_cycles(1)
    assert (await dealwren.status())["status"] == "ok"


@pytest.mark.asyncio
async def test_transient_failure_skips_a_cycle_then_recovers(dealwren):
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.scenario = "crash"  # the CLI dies mid-protocol
    await dealwren.run_cycles(1)
    assert not await dealwren.state.is_reply_processed("in-1")
    assert (await dealwren.status()) == {}  # transient: not recorded as paused

    dealwren.scenario = "smart"
    await dealwren.run_cycles(1)
    assert await dealwren.state.is_reply_processed("in-1")
    assert len(await dealwren.state.get_outbox(status="pending_review")) == 1


@pytest.mark.asyncio
async def test_no_final_answer_escalates_to_a_human_without_replying(dealwren):
    """A healthy provider that returns no usable answer is the existing
    Handler contract: flag for a human, never auto-reply blind."""
    await dealwren.state.init_db()
    _, convo_id = await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.scenario = "commentary_only"
    await dealwren.run_cycles(1)
    convo = await dealwren.state.get_conversation(convo_id)
    assert convo.status == "needs_human"
    assert await dealwren.state.get_outbox() == [] and dealwren.mail.sent == []
    assert await dealwren.state.get_usage_today("codex") == 0  # failed calls aren't counted


# ── existing installs and switching providers ──


def _load_pre_codex_db(path: Path):
    """A database written by DealWren 0.2.1 (before the Codex provider)."""
    con = sqlite3.connect(path)
    con.executescript((FIXTURES / "pre_codex_harvey_0_2_1.sql").read_text())
    con.close()


@pytest.mark.asyncio
async def test_pre_codex_database_migrates_and_runs_on_codex(monkeypatch, tmp_path):
    db = tmp_path / "old.db"
    _load_pre_codex_db(db)
    dealwren = Harness(monkeypatch, tmp_path, db=db)
    await dealwren.state.init_db()

    rows = await dealwren.state.usage_by_provider(days=36500)
    assert [(r["provider"], r["calls"]) for r in rows] == [("claude", 1)]
    old_prospect = await dealwren.state.get_prospect_by_email("old@legacy.com")
    assert old_prospect is not None and old_prospect.status == "contacted"

    _, convo_id = await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    await dealwren.run_cycles(1)
    assert await dealwren.state.is_reply_processed("in-1")
    rows = {r["provider"]: r["calls"] for r in await dealwren.state.usage_by_provider(days=36500)}
    assert rows == {"claude": 1, "codex": 2}


@pytest.mark.asyncio
async def test_switching_providers_keeps_counters_and_budgets_separate(monkeypatch, tmp_path):
    dealwren = Harness(monkeypatch, tmp_path, provider="claude", model="")
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    await dealwren.run_cycles(1)
    # Claude default path: no Codex process at all, counted as Claude.
    assert dealwren.entries() == []
    assert await dealwren.state.get_usage_today("claude") >= 1
    assert await dealwren.state.get_usage_today("codex") == 0
    claude_calls = await dealwren.state.get_usage_today("claude")

    dealwren.set_config("codex", "gpt-5.5")
    dealwren.mail.inbound = [_reply("Could you share pricing details?", provider_id="in-2")]
    await dealwren.run_cycles(1)
    assert await dealwren.state.get_usage_today("codex") == 2
    assert await dealwren.state.get_usage_today("claude") == claude_calls

    # The Codex budget counts Codex calls only.
    from dealwren.brain import Brain
    brain = Brain(dealwren.state, dealwren.config.brain)
    brain.quota.get_utilization = _none
    assert await brain.is_within_budget(3, max_percent=None) is True
    assert await brain.is_within_budget(2, max_percent=None) is False


async def _none():
    return None


@pytest.mark.asyncio
async def test_fixture_transport_is_the_only_mail_path(dealwren):
    """Guard for the tests above: no real SMTP/IMAP/API client is built."""
    await dealwren.state.init_db()
    import smtplib
    import imaplib

    def refuse(*a, **k):
        raise AssertionError("a real mail connection was attempted")

    dealwren.monkeypatch.setattr(smtplib, "SMTP", refuse)
    dealwren.monkeypatch.setattr(smtplib, "SMTP_SSL", refuse)
    dealwren.monkeypatch.setattr(imaplib, "IMAP4_SSL", refuse)
    await _approved_item(dealwren.state)
    await dealwren.run_cycles(1)
    assert len(dealwren.mail.sent) == 1


class _DownBrain:
    """A brain whose provider just became unusable mid-cycle."""
    paused_reason = "Your Codex login has expired or is due for renewal."

    def load_skills_for_agent(self, *_):
        return ""

    def load_prompt(self, *_a, **_k):
        return ""

    async def think(self, *a, **k):
        return ""


@pytest.mark.asyncio
async def test_instantly_path_leaves_the_reply_unprocessed_when_the_brain_is_down(tmp_path):
    """Legacy Instantly replies get the same protection as native ones."""
    from dealwren.agents.handler import Handler
    from dealwren.brain import BrainUnavailable
    from dealwren.models.campaign import Campaign

    state = StateManager(str(tmp_path / "i.db"))
    await state.init_db()
    _, convo_id = await _open_thread(state)
    config = DealWrenConfig(**{**BASE, "channels": {"email": {"provider": "instantly"}}})
    handler = Handler(brain=_DownBrain(), state=state, config=config, env=EnvConfig())
    campaign = Campaign(id="c1", name="c", channel="email", sequence=[], prospect_ids=[],
                        status="active", instantly_campaign_id="ic-1")

    class Instantly:
        async def get_replies(self, campaign_id):
            return [{"uuid": "r-1", "lead_email": "jane@acme.com",
                     "body": "Could you share pricing details?"}]

        async def send_reply(self, *a):
            raise AssertionError("must not reply")

    handler.instantly = Instantly()
    with pytest.raises(BrainUnavailable):
        await handler._handle_reply({"uuid": "r-1", "lead_email": "jane@acme.com",
                                     "body": "Could you share pricing details?"}, campaign)
    assert not await state.is_reply_processed("r-1")
    convo = await state.get_conversation(convo_id)
    assert convo.status == "open" and len(convo.thread) == 1

    async def active(status):
        return [campaign]

    state.get_campaigns_by_status = active
    await handler.run()  # the loop stops cleanly instead of escalating
    assert not await state.is_reply_processed("r-1")


# ── outages part-way through a reply, and sends waiting on replies ──


@pytest.mark.asyncio
async def test_outage_while_drafting_the_reply_loses_nothing_and_duplicates_nothing(dealwren):
    """Classification succeeds, the provider fails before the reply draft:
    nothing about the reply may be stored, and the retry after recovery
    must leave exactly one inbound message, one stage change, one reply."""
    await dealwren.state.init_db()
    _, convo_id = await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.fail_from_call(2)
    seen = {}

    async def after_outage():
        convo = await dealwren.state.get_conversation(convo_id)
        seen.update(processed=await dealwren.state.is_reply_processed("in-1"),
                    thread=[m.sender for m in convo.thread], stage=convo.stage,
                    status=convo.status, outbox=len(await dealwren.state.get_outbox()),
                    brain=(await dealwren.status()).get("kind"))
        dealwren.recover()

    await dealwren.run_cycles(3, between={1: after_outage})
    assert seen == {"processed": False, "thread": ["dealwren"], "stage": "initial_outreach",
                    "status": "open", "outbox": 0, "brain": "isolation"}
    convo = await dealwren.state.get_conversation(convo_id)
    assert [m.sender for m in convo.thread] == ["dealwren", "prospect"]
    assert convo.stage == "engaged" and convo.intent == "interested"
    replies = await dealwren.state.get_outbox(status="pending_review")
    assert len(replies) == 1 and replies[0]["kind"] == "reply"
    assert await dealwren.state.is_reply_processed("in-1")
    assert (await dealwren.status())["status"] == "ok"


@pytest.mark.asyncio
async def test_instantly_reply_survives_an_outage_while_drafting(dealwren):
    """Legacy Instantly path: same guarantee, and the reply is sent once."""
    from dealwren.agents.handler import Handler
    from dealwren.brain import Brain
    from dealwren.models.campaign import Campaign

    await dealwren.state.init_db()
    _, convo_id = await _open_thread(dealwren.state)
    config = DealWrenConfig(**{**BASE, "channels": {"email": {
                                "provider": "instantly", "require_approval": False}},
                             "brain": {"provider": "codex", "model": "gpt-5.5"}})
    brain = Brain(dealwren.state, config.brain)
    handler = Handler(brain=brain, state=dealwren.state, config=config, env=EnvConfig())
    campaign = Campaign(id="c1", name="c", channel="email", sequence=[], prospect_ids=[],
                        status="active", instantly_campaign_id="ic-1")
    sent = []

    class Instantly:
        async def get_replies(self, campaign_id):
            return [{"uuid": "r-1", "lead_email": "jane@acme.com",
                     "body": "Could you share pricing details?"}]

        async def send_reply(self, reply_uuid, body):
            sent.append((reply_uuid, body))
            return {"ok": True}

    async def active(status):
        return [campaign]

    handler.instantly = Instantly()
    dealwren.state.get_campaigns_by_status = active
    dealwren.fail_from_call(2)
    assert await brain.preflight() == ""
    await handler.run()
    convo = await dealwren.state.get_conversation(convo_id)
    assert (sent, len(convo.thread), convo.stage) == ([], 1, "initial_outreach")
    assert not await dealwren.state.is_reply_processed("r-1")

    dealwren.recover()
    assert await brain.preflight() == ""
    await handler.run()
    await handler.run()  # already processed: no second reply
    convo = await dealwren.state.get_conversation(convo_id)
    assert [m.sender for m in convo.thread] == ["dealwren", "prospect", "dealwren"]
    assert convo.stage == "engaged" and len(sent) == 1 and sent[0][0] == "r-1"


@pytest.mark.asyncio
async def test_rejected_model_never_sends_queued_mail(monkeypatch, tmp_path):
    dealwren = Harness(monkeypatch, tmp_path, model="missing-model")  # absent from catalog
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    await _approved_item(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    await dealwren.run_cycles(1)
    assert dealwren.mail.sent == []
    status = await dealwren.status()
    assert status["status"] == "paused" and status["kind"] == "isolation"
    assert "missing-model" in status["reason"]
    assert not await dealwren.state.is_reply_processed("in-1")
    assert not [e for e in dealwren.entries() if "prompt_chars" in e]
    # Caught by the heartbeat preflight, before any agent ran: the mailbox
    # wasn't even read (the prospect isn't marked as having replied).
    jane = await dealwren.state.get_prospect_by_email("jane@acme.com")
    assert jane.status == "contacted"


@pytest.mark.asyncio
async def test_outage_during_the_handler_holds_queued_sends_until_recovery(dealwren):
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    await _approved_item(dealwren.state)  # due to bob
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.fail_from_call(1)  # preflight passes; the classification call fails
    seen = {}

    async def after_outage():
        seen["sent"] = list(dealwren.mail.sent)
        seen["processed"] = await dealwren.state.is_reply_processed("in-1")
        dealwren.recover()

    await dealwren.run_cycles(3, between={1: after_outage})
    assert seen == {"sent": [], "processed": False}
    assert [m["to"] for m in dealwren.mail.sent] == ["bob@beta.com"]  # once, after recovery
    assert await dealwren.state.is_reply_processed("in-1")


@pytest.mark.asyncio
async def test_a_reply_cancels_its_due_follow_up_before_the_send_phase(dealwren):
    """Stop-on-reply beats the outbox drain in the same cycle, even when the
    reply starts a new conversation (none was open before)."""
    await dealwren.state.init_db()
    pid = await seed_prospect(dealwren.state, email="jane@acme.com", status="contacted")
    await dealwren.state.add_outbox_item(
        prospect_id=pid, to_email="jane@acme.com", subject="following up",
        body="Hi Jane, any thoughts?", send_at=_now_iso(), status="approved",
        campaign_id="c-1", step=2)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    await dealwren.run_cycles(1)
    assert dealwren.mail.sent == []
    assert len(await dealwren.state.get_outbox(status="cancelled")) == 1
    assert len(await dealwren.state.get_outbox(status="pending_review")) == 1  # DealWren's answer
    assert await dealwren.state.is_reply_processed("in-1")


# ── status truthfulness ──


@pytest.mark.asyncio
async def test_usage_limit_pause_is_recorded_survives_restart_and_clears(dealwren, monkeypatch):
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.scenario = "usage_limit"
    await dealwren.run_cycles(1)
    status = await dealwren.status()
    assert status["status"] == "paused" and status["kind"] == "usage_limit"
    assert status["until"] > __import__("time").time()

    # Restart inside the pause: no new turn, still paused.
    turns = sum(1 for e in dealwren.entries() if e.get("method") == "turn/start")
    dealwren.scenario = "smart"
    await dealwren.run_cycles(1)
    assert sum(1 for e in dealwren.entries() if e.get("method") == "turn/start") == turns
    assert (await dealwren.status())["kind"] == "usage_limit"
    assert not await dealwren.state.is_reply_processed("in-1")

    # The pause runs out: recorded as recovered, and the reply is handled.
    stored = await dealwren.status()
    stored["until"] = __import__("time").time() - 1
    await dealwren.state.set_setting(brain_mod.BRAIN_STATUS_KEY, json.dumps(stored))
    await dealwren.run_cycles(1)
    assert (await dealwren.status())["status"] == "ok"
    assert await dealwren.state.is_reply_processed("in-1")


@pytest.mark.asyncio
async def test_usage_limit_pause_expiry_is_recorded_in_process(dealwren, monkeypatch):
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    dealwren.scenario = "usage_limit"
    monkeypatch.setattr(brain_mod, "USAGE_LIMIT_PAUSE_SECONDS", 0.2)
    seen = {}

    async def after_limit():
        seen["kind"] = (await dealwren.status()).get("kind")
        dealwren.scenario = "smart"
        await asyncio.sleep(0.3)

    await dealwren.run_cycles(2, between={1: after_limit})
    assert seen["kind"] == "usage_limit"
    assert (await dealwren.status())["status"] == "ok"
    assert await dealwren.state.is_reply_processed("in-1")


# ── sending waits for a completed mailbox phase (both providers) ──


@pytest.mark.asyncio
@pytest.mark.parametrize("provider, model", [("codex", "gpt-5.5"), ("claude", "")])
async def test_mailbox_error_holds_sends_until_replies_can_be_read(monkeypatch, tmp_path,
                                                                   provider, model):
    dealwren = Harness(monkeypatch, tmp_path, provider=provider, model=model)
    await dealwren.state.init_db()
    await _approved_item(dealwren.state)
    real_get_replies = dealwren.mail.get_replies

    async def mailbox_down(limit=50):
        raise OSError("synthetic mailbox unavailable")

    dealwren.mail.get_replies = mailbox_down
    seen = {}

    def after_failure():
        seen["sent"] = list(dealwren.mail.sent)
        dealwren.mail.get_replies = real_get_replies  # the mailbox is back

    await dealwren.run_cycles(3, between={1: after_failure})
    assert seen["sent"] == []
    assert [m["to"] for m in dealwren.mail.sent] == ["bob@beta.com"]  # once, after recovery
    assert len(await dealwren.state.get_outbox(status="sent")) == 1


@pytest.mark.asyncio
async def test_timed_out_reply_handling_holds_sends(dealwren, monkeypatch):
    await dealwren.state.init_db()
    await _approved_item(dealwren.state)
    real_get_replies = dealwren.mail.get_replies

    async def mailbox_hangs(limit=50):
        await asyncio.sleep(30)
        return []

    dealwren.mail.get_replies = mailbox_hangs
    monkeypatch.setattr(main_mod, "CYCLE_TIMEOUT_SECONDS", 0.5)
    seen = {}

    def after_timeout():
        seen["sent"] = list(dealwren.mail.sent)
        dealwren.mail.get_replies = real_get_replies
        monkeypatch.setattr(main_mod, "CYCLE_TIMEOUT_SECONDS", 600)

    await dealwren.run_cycles(2, between={1: after_timeout})
    assert seen["sent"] == []
    assert [m["to"] for m in dealwren.mail.sent] == ["bob@beta.com"]


@pytest.mark.asyncio
async def test_a_message_that_fails_to_process_holds_that_cycles_sends(dealwren, monkeypatch):
    """An error handling one reply (here: storing it) means stop-on-reply may
    not have run for it; the cycle sends nothing, the next one does."""
    await dealwren.state.init_db()
    await _open_thread(dealwren.state)
    await _approved_item(dealwren.state)
    dealwren.mail.inbound = [_reply("Could you share pricing details?")]
    real_update = dealwren.state.update_conversation
    calls = {"n": 0}

    async def flaky_update(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("synthetic database hiccup")
        return await real_update(*a, **k)

    dealwren.state.update_conversation = flaky_update
    seen = {}

    def after_first():
        seen["sent"] = list(dealwren.mail.sent)

    await dealwren.run_cycles(2, between={1: after_first})
    assert seen["sent"] == []
    assert [m["to"] for m in dealwren.mail.sent] == ["bob@beta.com"]
